"""The helpers of the DoH e2e (`_doh_servers.py`) do what the e2e relies on, tested with plain Python clients.

The e2e tests of `test_doh_through_the_proxy_e2e.py` are written against a contract no engine in this tree has yet, so
what can be proven now is that the TOOLS are right: the DNS codec, the DoH server over HTTP/1.1 and over h2, and the
SOCKS5 gateway that hands a CONNECT to the DoH address to the DoH server, tagged with its own name. A helper that
answers wrongly would turn the e2e red or green for no reason, and nobody would know which.
"""
from __future__ import annotations

import base64
import socket
import ssl
import struct
import threading

import pytest

import _doh_servers as ds
from _recorded_sleeps import recorded_sleeps
from _doh_servers import (DOH_BOOTSTRAP, DOH_HOST, DOH_PATH, DohGateway, FakeDoh, QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS,
                          encode_query, parse_query)
from _servers import LISTEN_QUEUE

pytestmark = pytest.mark.unit

NAMES = {"page-a.test": "127.0.0.1", "other.test": "127.0.0.2"}


# ------------------------------------------------------------------ a tiny parser, independent of the server's
def read_response(message: bytes):
    """(id, flags, rcode, question name, [(type, ttl, rdata)]) read the way a client reads it."""
    ident, flags, qd, an, ns, ar = struct.unpack("!6H", message[:12])
    assert (qd, ns, ar) == (1, 0, 0), (qd, ns, ar)
    i, labels = 12, []
    while message[i]:
        labels.append(message[i + 1:i + 1 + message[i]].decode())
        i += 1 + message[i]
    i += 1 + 4  # the root label, QTYPE, QCLASS
    answers = []
    for _ in range(an):
        assert message[i:i + 2] == b"\xc0\x0c", "the owner name is a pointer to the question"
        rtype, rclass, ttl, rdlength = struct.unpack("!HHIH", message[i + 2:i + 12])
        assert rclass == 1
        answers.append((rtype, ttl, message[i + 12:i + 12 + rdlength]))
        i += 12 + rdlength
    assert i == len(message), "no trailing bytes"
    return ident, flags, flags & 0xF, ".".join(labels), answers


def _tls(host_port, *, alpn):
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.set_alpn_protocols(alpn)
    raw = socket.create_connection(host_port, timeout=10)
    return context.wrap_socket(raw, server_hostname=DOH_HOST)


def _h1_request(tls, method, target, body=b"", content_type=None, close=False):
    head = "%s %s HTTP/1.1\r\nHost: %s\r\nAccept: application/dns-message\r\n" % (method, target, DOH_HOST)
    if content_type:
        head += "Content-Type: %s\r\n" % content_type
    if method == "POST":
        head += "Content-Length: %d\r\n" % len(body)
    if close:
        head += "Connection: close\r\n"
    tls.sendall(head.encode() + b"\r\n" + body)
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = tls.recv(65536)
        assert chunk, "the server closed without answering"
        data += chunk
    header, _, rest = data.partition(b"\r\n\r\n")
    lines = header.decode().split("\r\n")
    status = int(lines[0].split()[1])
    headers = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in lines[1:])}
    length = int(headers["content-length"])
    while len(rest) < length:
        rest += tls.recv(65536)
    return status, headers, rest


def _get_target(message):
    return "%s?dns=%s" % (DOH_PATH, base64.urlsafe_b64encode(message).rstrip(b"=").decode())


@pytest.fixture
def doh():
    with FakeDoh(NAMES) as server:
        yield server


@pytest.fixture
def doh_h1_only():
    with FakeDoh(NAMES, h2=False) as server:
        yield server


# -------------------------------------------------------------------------------------------------- the codec
def test_a_query_is_parsed_from_its_labels():
    q = parse_query(encode_query("Page-A.test.", QTYPE_AAAA, ident=7))
    assert (q.ident, q.name, q.qtype, q.qclass) == (7, "page-a.test", QTYPE_AAAA, 1)


@pytest.mark.parametrize("junk", [b"", b"\x00" * 5, b"\x00" * 12, encode_query("a.test")[:-2],
                                  encode_query("a.test")[:12] + b"\xc0\x0c" + b"\x00\x01\x00\x01"])
def test_a_message_that_is_not_a_query_is_refused(junk):
    with pytest.raises(ValueError):
        parse_query(junk)


def test_the_response_codec_round_trips_through_the_independent_parser():
    q = parse_query(encode_query("page-a.test", QTYPE_A, ident=9))
    ident, flags, rcode, name, answers = read_response(ds.answer_for(NAMES, q))
    assert (ident, rcode, name) == (9, 0, "page-a.test")
    assert flags & 0x8000 and flags & 0x0100, "QR set, RD copied"
    assert answers == [(QTYPE_A, ds.DOH_TTL, socket.inet_aton("127.0.0.1"))]


# ------------------------------------------------------------------------------------------- HTTP/1.1, POST and GET
@pytest.mark.parametrize("how", ["POST", "GET"])
def test_an_a_query_for_a_known_name_is_answered_over_http1(doh_h1_only, how):
    tls = _tls(("127.0.0.1", doh_h1_only.port), alpn=["http/1.1"])
    try:
        message = encode_query("page-a.test", QTYPE_A, ident=0)
        if how == "POST":
            status, headers, body = _h1_request(tls, "POST", DOH_PATH, message, "application/dns-message")
        else:
            status, headers, body = _h1_request(tls, "GET", _get_target(message))
        assert status == 200 and headers["content-type"] == "application/dns-message"
        _ident, _flags, rcode, name, answers = read_response(body)
        assert (rcode, name) == (0, "page-a.test")
        assert answers == [(QTYPE_A, 30, bytes([127, 0, 0, 1]))]
    finally:
        tls.close()
    assert [(q.name, q.qtype, q.via) for q in doh_h1_only.queries] == [("page-a.test", QTYPE_A, "direct")]
    assert doh_h1_only.alpn_of("direct") == {"http/1.1"}


def test_an_unknown_name_is_nxdomain_over_http1(doh_h1_only):
    tls = _tls(("127.0.0.1", doh_h1_only.port), alpn=["http/1.1"])
    try:
        status, _h, body = _h1_request(tls, "POST", DOH_PATH, encode_query("nobody.test"), "application/dns-message")
    finally:
        tls.close()
    assert status == 200, "a name that does not exist is a DNS answer, not an HTTP error"
    _i, _f, rcode, name, answers = read_response(body)
    assert (rcode, name, answers) == (3, "nobody.test", [])
    assert doh_h1_only.queries_for("nobody.test"), "the miss is recorded too"


def test_an_aaaa_query_for_a_known_name_is_empty_noerror_over_http1(doh_h1_only):
    tls = _tls(("127.0.0.1", doh_h1_only.port), alpn=["http/1.1"])
    try:
        _s, _h, body = _h1_request(tls, "POST", DOH_PATH, encode_query("page-a.test", QTYPE_AAAA),
                                   "application/dns-message")
    finally:
        tls.close()
    _i, _f, rcode, _n, answers = read_response(body)
    assert (rcode, answers) == (0, [])


def test_http1_keeps_the_connection_for_the_next_query(doh_h1_only):
    tls = _tls(("127.0.0.1", doh_h1_only.port), alpn=["http/1.1"])
    try:
        for name in ("page-a.test", "other.test"):
            status, _h, body = _h1_request(tls, "POST", DOH_PATH, encode_query(name), "application/dns-message")
            assert status == 200 and read_response(body)[4]
    finally:
        tls.close()
    assert len(doh_h1_only.connections) == 1 and len(doh_h1_only.queries) == 2



# ---------------------------------------------------------------------------------------------- an HTTPS record with data
HTTPS_RDATA = b"\x00\x01\x00\x00\x01\x00\x06\x02h3\x02h2"      # "1 . alpn=h3,h2"


def _ask_h1(server, name, qtype):
    tls = _tls(("127.0.0.1", server.port), alpn=["http/1.1"])
    try:
        status, _h, body = _h1_request(tls, "POST", DOH_PATH, encode_query(name, qtype), "application/dns-message")
    finally:
        tls.close()
    assert status == 200
    return read_response(body)


@pytest.mark.parametrize("name", ["page-a.test", "only-https.test"])
def test_a_name_in_https_records_gets_that_record_with_those_bytes(name):
    with FakeDoh(NAMES, h2=False) as server:
        server.https_records["only-https.test"] = HTTPS_RDATA
        server.https_records["page-a.test"] = HTTPS_RDATA
        _i, _f, rcode, asked, answers = _ask_h1(server, name, QTYPE_HTTPS)
        assert (rcode, asked, answers) == (0, name, [(QTYPE_HTTPS, ds.DOH_TTL, HTTPS_RDATA)]), "NOERROR with the one record, whether or not the name is in names"
        assert server.https_served == [name]
        # the same name asked for its address is answered as before
        _i, _f, rcode, _n, answers = _ask_h1(server, name, QTYPE_A)
        assert (rcode, answers) == ((0, [(QTYPE_A, 30, bytes([127, 0, 0, 1]))]) if name in NAMES else (3, []))


def test_a_name_not_in_https_records_gets_the_old_answer_for_a_type_65_question():
    with FakeDoh(NAMES, h2=False) as server:
        server.https_records["other-name.test"] = HTTPS_RDATA
        _i, _f, rcode, _n, answers = _ask_h1(server, "page-a.test", QTYPE_HTTPS)
        assert (rcode, answers) == (0, []), "a known name: NOERROR with no answer, as it was"
        _i, _f, rcode, _n, answers = _ask_h1(server, "nobody.test", QTYPE_HTTPS)
        assert (rcode, answers) == (3, []), "an unknown name: NXDOMAIN, as it was"
        assert server.https_served == []


def test_a_server_with_no_https_records_serves_none():
    with FakeDoh(NAMES, h2=False) as server:
        assert server.https_records == {}
        _ask_h1(server, "page-a.test", QTYPE_HTTPS)
        assert server.https_served == []


@pytest.mark.parametrize("request_, status", [
    (("POST", DOH_PATH, b"junk", "application/dns-message"), 400),
    (("POST", DOH_PATH, b"", "text/plain"), 415),
    (("GET", DOH_PATH, b"", None), 400),
    (("GET", "/elsewhere", b"", None), 404),
    (("PUT", DOH_PATH, b"", None), 405),
])
def test_what_is_not_a_doh_query_is_an_http_error_and_not_a_query(doh_h1_only, request_, status):
    method, target, body, content_type = request_
    tls = _tls(("127.0.0.1", doh_h1_only.port), alpn=["http/1.1"])
    try:
        got, _h, _b = _h1_request(tls, method, target, body, content_type, close=True)
    finally:
        tls.close()
    assert got == status
    assert doh_h1_only.queries == []
    assert doh_h1_only.bad_requests[-1][3] == status


def test_the_certificate_covers_the_doh_host_and_loopback(doh):
    """A client that VERIFIES (trusting the certificate file) accepts both names the DoH may be reached by."""
    for server_name in (DOH_HOST, "127.0.0.1"):
        context = ssl.create_default_context(cafile=str(doh.certificate_path))
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        raw = socket.create_connection(("127.0.0.1", doh.port), timeout=10)
        tls = context.wrap_socket(raw, server_hostname=server_name)
        tls.close()
    context = ssl.create_default_context(cafile=str(doh.certificate_path))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    raw = socket.create_connection(("127.0.0.1", doh.port), timeout=10)
    with pytest.raises(ssl.SSLCertVerificationError):
        context.wrap_socket(raw, server_hostname="some-other-host.test")
    raw.close()


def test_a_client_that_refuses_the_certificate_is_listed_as_a_tls_failure(doh):
    context = ssl.create_default_context()  # verifies, and does not trust the self-signed certificate
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    ds.refused_handshake(("127.0.0.1", doh.port), context, DOH_HOST)
    assert ds.wait_until(lambda: doh.tls_failures, 5), "the failed handshake is recorded"
    assert ds.wait_until(lambda: doh.unknown_ca, 5) and doh.unknown_ca[0][1] == "direct", "and as a refusal for an unknown CA: %s" % doh.tls_failures


def test_a_client_that_refuses_the_certificate_ends_the_connection_in_order(doh):
    """The server of the lab records a refusal of its CA from the alert it reads; a reset that reaches it first discards
    the alert. So the server here reads the connection to its end, whenever it gets to it, and the end is a FIN."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(LISTEN_QUEUE)
    ending = []

    def serve():
        conn, _ = listener.accept()
        conn.settimeout(30)
        incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        tls = doh._context.wrap_bio(incoming, outgoing, server_side=True)
        try:
            try:
                while True:
                    try:
                        tls.do_handshake()
                        break
                    except ssl.SSLWantReadError:
                        conn.sendall(outgoing.read())      # the whole flight in one send
                        incoming.write(conn.recv(65536))
            except ssl.SSLError as exc:
                ending.append(str(exc))
            while conn.recv(65536):
                pass
            ending.append("closed in order")
        except ConnectionError as exc:
            ending.append(type(exc).__name__)
        finally:
            conn.close()

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        ds.refused_handshake(listener.getsockname(), context, DOH_HOST)
        server.join(30)
    finally:
        listener.close()
    assert ending[-1:] == ["closed in order"] and "UNKNOWN_CA" in ending[0].upper(), ending


def test_a_client_that_drops_the_handshake_is_no_refusal_of_the_ca(doh):
    raw = socket.create_connection(("127.0.0.1", doh.port), timeout=10)
    raw.sendall(b"not a handshake\r\n\r\n")
    raw.close()
    assert ds.wait_until(lambda: doh.tls_failures, 5), "the failed handshake is recorded"
    assert doh.unknown_ca == []


# ------------------------------------------------------------------------------------------------------- h2
def _h2_query(doh, method, message, raw=None):
    """One DoH query over h2, on `raw` (a connected socket, e.g. a tunnel) or straight to the server."""
    h2_config = pytest.importorskip("h2.config")
    h2_connection = pytest.importorskip("h2.connection")
    h2_events = pytest.importorskip("h2.events")
    if raw is None:
        tls = _tls(("127.0.0.1", doh.port), alpn=["h2", "http/1.1"])
    else:
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        context.set_alpn_protocols(["h2", "http/1.1"])
        tls = context.wrap_socket(raw, server_hostname=DOH_HOST)
    assert tls.selected_alpn_protocol() == "h2"
    conn = h2_connection.H2Connection(config=h2_config.H2Configuration(client_side=True, header_encoding="utf-8"))
    conn.initiate_connection()
    headers = [(":method", method), (":scheme", "https"), (":authority", DOH_HOST),
               (":path", DOH_PATH if method == "POST" else _get_target(message)), ("accept", "application/dns-message")]
    if method == "POST":
        headers += [("content-type", "application/dns-message"), ("content-length", str(len(message)))]
        conn.send_headers(1, headers)
        conn.send_data(1, message, end_stream=True)
    else:
        conn.send_headers(1, headers, end_stream=True)
    tls.sendall(conn.data_to_send())
    status, body, ended = None, b"", False
    while not ended:
        data = tls.recv(65536)
        assert data, "the server closed without answering"
        for event in conn.receive_data(data):
            if isinstance(event, h2_events.ResponseReceived):
                status = dict(event.headers)[":status"]
            elif isinstance(event, h2_events.DataReceived):
                body += event.data
                conn.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
            elif isinstance(event, h2_events.StreamEnded):
                ended = True
        tls.sendall(conn.data_to_send())
    tls.close()
    return status, body


@pytest.mark.parametrize("how", ["POST", "GET"])
def test_an_a_query_is_answered_over_h2(doh, how):
    status, body = _h2_query(doh, how, encode_query("page-a.test", QTYPE_A))
    assert status == "200"
    _i, _f, rcode, name, answers = read_response(body)
    assert (rcode, name, answers) == (0, "page-a.test", [(QTYPE_A, 30, bytes([127, 0, 0, 1]))])
    assert doh.alpn_of("direct") == {"h2"}


def test_a_miss_and_an_aaaa_are_answered_over_h2(doh):
    _s, body = _h2_query(doh, "POST", encode_query("nobody.test"))
    assert read_response(body)[2:] == (3, "nobody.test", [])
    _s, body = _h2_query(doh, "GET", encode_query("page-a.test", QTYPE_AAAA))
    assert (read_response(body)[2], read_response(body)[4]) == (0, [])
    assert [(q.name, q.qtype) for q in doh.queries] == [("nobody.test", 1), ("page-a.test", QTYPE_AAAA)]


def test_a_server_that_does_not_offer_h2_selects_http1_for_a_client_that_asks_for_both(doh_h1_only):
    tls = _tls(("127.0.0.1", doh_h1_only.port), alpn=["h2", "http/1.1"])
    try:
        assert tls.selected_alpn_protocol() == "http/1.1"
    finally:
        tls.close()


# ---------------------------------------------------------------------------------------- the gateway (H2)
def _socks_connect(gateway_port, host, port, *, credentials=None, by_name=False):
    """A plain SOCKS5 client: returns (socket, reply code)."""
    s = socket.create_connection(("127.0.0.1", gateway_port), timeout=10)
    if credentials:
        s.sendall(b"\x05\x01\x02")
        assert s.recv(2) == b"\x05\x02"
        u, p = (c.encode() for c in credentials)
        s.sendall(b"\x01" + bytes([len(u)]) + u + bytes([len(p)]) + p)
        assert s.recv(2) == b"\x01\x00"
    else:
        s.sendall(b"\x05\x01\x00")
        assert s.recv(2) == b"\x05\x00"
    if by_name:
        target = b"\x03" + bytes([len(host)]) + host.encode()
    else:
        target = b"\x01" + socket.inet_aton(host)
    s.sendall(b"\x05\x01\x00" + target + struct.pack("!H", port))
    reply = b""
    while len(reply) < 10:
        chunk = s.recv(10 - len(reply))
        if not chunk:
            break
        reply += chunk
    return s, (reply[1] if len(reply) > 1 else None)


def _query_through(sock, name, qtype=QTYPE_A):
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.set_alpn_protocols(["http/1.1"])
    tls = context.wrap_socket(sock, server_hostname=DOH_HOST)
    try:
        status, _h, body = _h1_request(tls, "POST", DOH_PATH, encode_query(name, qtype), "application/dns-message",
                                       close=True)
    finally:
        tls.close()
    return status, body


@pytest.mark.parametrize("by_name", [False, True])
def test_a_connect_to_the_doh_address_reaches_the_doh_and_is_tagged_with_the_gateway(doh, by_name):
    with DohGateway("gw1", doh) as gw:
        target = DOH_HOST if by_name else DOH_BOOTSTRAP
        s, code = _socks_connect(gw.port, target, 443, by_name=by_name)
        assert code == 0
        status, body = _query_through(s, "page-a.test")
        assert status == 200 and read_response(body)[4][0][0] == QTYPE_A
        assert gw.connects == [(target, 443)]
        assert gw.doh_connects() == [(target, 443)]
    assert [(q.name, q.qtype, q.via) for q in doh.queries] == [("page-a.test", QTYPE_A, "gw1")]
    assert doh.vias_of("page-a.test") == {"gw1"}


def test_two_gateways_tag_their_own_queries(doh):
    with DohGateway("gw1", doh) as one, DohGateway("gw2", doh) as two:
        for gateway, name in ((one, "page-a.test"), (two, "other.test")):
            s, code = _socks_connect(gateway.port, DOH_BOOTSTRAP, 443)
            assert code == 0
            assert _query_through(s, name)[0] == 200
    assert doh.vias_of("page-a.test") == {"gw1"}
    assert doh.vias_of("other.test") == {"gw2"}


def test_the_doh_road_works_over_h2_through_the_gateway(doh):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip
    with DohGateway("gw1", doh) as gw:
        s, code = _socks_connect(gw.port, DOH_BOOTSTRAP, 443)
        assert code == 0
        status, body = _h2_query(doh, "POST", encode_query("page-a.test"), raw=s)
    assert status == "200" and read_response(body)[4]
    assert doh.alpn_of("gw1") == {"h2"}
    assert doh.vias_of("page-a.test") == {"gw1"}


def test_a_gateway_with_credentials_records_what_it_was_offered_and_serves_only_the_right_ones(doh):
    with DohGateway("gw1", doh, user="alice", password="pw-1") as gw:
        try:
            _socks_connect(gw.port, DOH_BOOTSTRAP, 443, credentials=("alice", "bad"))
        except AssertionError:
            pass  # the refusal of the auth reply is what the client helper asserts on
        s, code = _socks_connect(gw.port, DOH_BOOTSTRAP, 443, credentials=("alice", "pw-1"))
        assert code == 0
        assert _query_through(s, "page-a.test")[0] == 200
        assert gw.credentials_seen == [("alice", "bad"), ("alice", "pw-1")]
    assert doh.vias_of("page-a.test") == {"gw1"}


def test_a_connect_to_a_loopback_address_is_relayed_for_real_and_recorded(doh):
    echo = socket.socket()
    echo.bind(("127.0.0.1", 0))
    echo.listen(LISTEN_QUEUE)

    def serve():
        c, _ = echo.accept()
        c.sendall(c.recv(100).upper())
        c.close()

    threading.Thread(target=serve, daemon=True).start()
    with DohGateway("gw1", doh) as gw:
        s, code = _socks_connect(gw.port, "127.0.0.1", echo.getsockname()[1])
        assert code == 0
        s.sendall(b"ping")
        assert s.recv(10) == b"PING"
        s.close()
        assert gw.connects == [("127.0.0.1", echo.getsockname()[1])]
    echo.close()
    assert doh.queries == []


def test_a_connect_that_would_leave_the_loopback_is_refused_and_so_is_a_name_the_zone_does_not_know(doh):
    with DohGateway("gw1", doh) as gw:
        s, code = _socks_connect(gw.port, "198.51.100.77", 80)
        assert code == 2
        s.close()
        s, code = _socks_connect(gw.port, "unknown.test", 80, by_name=True)
        assert code == 4, "a name the zone does not know is host unreachable, as a real proxy answers when its resolver has no answer"
        s.close()
        assert gw.refused == [("198.51.100.77", 80), ("unknown.test", 80)]
        assert ("unknown.test", 80) in gw.connects, "a CONNECT by name is visible to a test that forbids it"
        assert [h for _event, h, _p in gw.connect_events] == ["198.51.100.77", "unknown.test"]
        assert [r["reason"] for r in gw.guard.records][1] == "a name the resolver of the lab does not know"


def test_a_connect_by_name_is_resolved_with_the_zone_and_relayed_when_it_maps_to_loopback_and_refused_when_it_maps_past_it(doh):
    doh.names["far.test"] = "198.51.100.5"
    echo = socket.socket()
    echo.bind(("127.0.0.1", 0))
    echo.listen(LISTEN_QUEUE)

    def serve():
        c, _ = echo.accept()
        c.sendall(c.recv(100).upper())
        c.close()

    threading.Thread(target=serve, daemon=True).start()
    with DohGateway("gw1", doh) as gw:
        port = echo.getsockname()[1]
        s, code = _socks_connect(gw.port, "page-a.test", port, by_name=True)
        assert code == 0
        s.sendall(b"ping")
        assert s.recv(10) == b"PING"
        s.close()
        assert gw.connects == [("page-a.test", port)], "the name is kept as it was received"
        assert gw.refused == []
        s, code = _socks_connect(gw.port, "far.test", 80, by_name=True)
        assert code == 2
        s.close()
        assert gw.refused == [("far.test", 80)]
        assert "far.test" in gw.guard.records[0]["reason"] and "198.51.100.5" in gw.guard.records[0]["reason"]
    echo.close()
    assert doh.queries == [], "the gateway resolves with the zone, it never asks the DoH"


def test_the_first_connection_can_be_answered_late(doh, monkeypatch):
    import time
    slept = recorded_sleeps(monkeypatch, ds)
    with DohGateway("gw1", doh, first_connection_delay=0.6) as gw:
        started = time.monotonic()
        s, code = _socks_connect(gw.port, DOH_BOOTSTRAP, 443)
        assert code == 0 and time.monotonic() - started >= 0.55
        s.close()
        s, code = _socks_connect(gw.port, DOH_BOOTSTRAP, 443)
        assert code == 0 and slept == [0.6], "only the first one is late: %r" % slept
        s.close()


def test_a_killed_gateway_refuses_and_drops_its_open_tunnels(doh):
    gw = DohGateway("gw1", doh)
    port = gw.port
    s, code = _socks_connect(port, DOH_BOOTSTRAP, 443)
    assert code == 0
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.set_alpn_protocols(["http/1.1"])
    tls = context.wrap_socket(s, server_hostname=DOH_HOST)
    assert _h1_request(tls, "POST", DOH_PATH, encode_query("page-a.test"), "application/dns-message")[0] == 200
    gw.kill()
    with pytest.raises((OSError, AssertionError)):
        _h1_request(tls, "POST", DOH_PATH, encode_query("other.test"), "application/dns-message")
    tls.close()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=2)
    assert gw.killed and doh.vias_of("other.test") == set()


# ------------------------------------------------------------------ the events a test waits on: a query, a connection that ends, a held name
def test_a_query_takes_a_lab_event_and_the_event_of_its_connection_and_the_wait_for_the_names_returns_when_each_has_a_query(doh_h1_only):
    before_connection = ds.lab_event()
    tls = _tls(("127.0.0.1", doh_h1_only.port), alpn=["http/1.1"])
    try:
        assert _h1_request(tls, "POST", DOH_PATH, encode_query("page-a.test"), "application/dns-message")[0] == 200
        between = ds.lab_event()
        assert _h1_request(tls, "POST", DOH_PATH, encode_query("_8080._https.other.test", QTYPE_HTTPS), "application/dns-message")[0] == 200
    finally:
        tls.close()
    after = ds.lab_event()
    first, second = doh_h1_only.query_events
    assert [first[1:4], second[1:4]] == [("page-a.test", QTYPE_A, "direct"), ("_8080._https.other.test", QTYPE_HTTPS, "direct")]
    assert before_connection < first[4] < first[0] < between < second[0] < after, "the connection is opened before its first query, and the events of the queries fall between the moments the test took"
    assert second[4] == first[4], "two queries of one connection carry the event of the one connection"
    assert doh_h1_only.wait_for_names("direct", ["page-a.test", "other.test"], 30) is True, "a query for a name under `other.test` (its HTTPS record) is a query for it"
    assert doh_h1_only.wait_for_names("direct", ["page-a.test", "nobody.test"], 0.05) is False, "one name with no query keeps the wait"
    assert doh_h1_only.wait_for_names("direct", ["a.test"], 0.05) is False and doh_h1_only.wait_for_names("direct", ["er.test"], 0.05) is False, "a name is not a suffix of another name's text"
    assert doh_h1_only.wait_for_names("gw-other", ["page-a.test"], 0.05) is False, "a query of another road is not counted"
    assert [q[1] for q in doh_h1_only.queries_under("direct", "other.test")] == ["_8080._https.other.test"]
    second_connection = _tls(("127.0.0.1", doh_h1_only.port), alpn=["http/1.1"])
    try:
        assert _h1_request(second_connection, "POST", DOH_PATH, encode_query("page-a.test"), "application/dns-message")[0] == 200
    finally:
        second_connection.close()
    assert doh_h1_only.query_events[2][4] > doh_h1_only.query_events[1][0], "a connection opened after a query carries a later event than that query"


def test_an_open_connection_is_listed_and_the_wait_for_its_end_returns_with_the_event_of_the_end(doh):
    tls = _tls(("127.0.0.1", doh.port), alpn=["http/1.1"])
    try:
        assert _h1_request(tls, "POST", DOH_PATH, encode_query("page-a.test"), "application/dns-message")[0] == 200
        assert doh.open_connections("direct") == ["direct"]
        assert doh.wait_until_closed("direct", 0.05) is False, "a connection is open"
        assert doh.last_closed_event("direct") is None, "no connection has ended"
    finally:
        tls.close()
    assert doh.wait_until_closed("direct", 30) is True
    after = ds.lab_event()
    assert doh.open_connections("direct") == []
    assert [via for _e, via in doh.closed_connections] == ["direct"]
    assert doh.last_closed_event("direct") == doh.closed_connections[0][0] < after
    assert doh.wait_until_closed("gw-other", 0.05) is True, "a road with no connection is closed from the start"
    assert doh.last_closed_event("gw-other") is None
    # The server ends an h2 connection with nothing held after `idle_s`: the default is a minute, and a test that judges who ends a connection puts it out of reach.
    assert doh.idle_s == ds.SERVER_IDLE_S == 60.0
    doh.idle_s = 0.2
    import h2.connection  # noqa: F401  (a missing dependency is red, not a skip)
    idle = _tls(("127.0.0.1", doh.port), alpn=["h2"])
    try:
        assert idle.selected_alpn_protocol() == "h2"
        with doh._changed:
            assert doh._changed.wait_for(lambda: len(doh.closed_connections) == 2, 30), "the server ended the h2 connection that nobody used for idle_s, and the client never closed it"
        assert [via for _e, via in doh.closed_connections] == ["direct", "direct"] and doh.open_connections("direct") == []
    finally:
        idle.close()


def test_a_held_name_and_every_name_under_it_is_held_for_the_whole_day_and_no_other_name_is(doh):
    doh.held_names.add("held.test")
    assert doh._delay_of("held.test") == ds.HELD_FOR == 24 * 3600
    assert doh._delay_of("n1.held.test", QTYPE_A) == ds.HELD_FOR
    assert doh._delay_of("_8080._https.n1.held.test", QTYPE_HTTPS) == ds.HELD_FOR
    assert doh._delay_of("page-a.test") == 0.0
    assert doh._delay_of("notheld.test") == 0.0, "a name that only ends with the label's text is not under it"
    assert FakeDoh(NAMES, held_names={"Held.Test."}).held_names == {"held.test"}


def test_the_confirmation_of_a_proxied_context_is_the_one_question_admitted_outside_its_zone():
    """The questions of the DoH that no name of the test's zone explains are a leak, but the confirmation of the DoH that a context behind a proxy puts to it when it is made (the question of Mozilla, TRRService.cpp:875;
    ordine-doh-confirm-2.md, decision 6) is admitted: type NS, the name of ``network.trr.confirmationNS``, by a gateway of the test, twice at most for each gateway. Anything else stays listed, and ``direct`` stays forbidden."""
    q = ds.DohQuery
    zone = ["page-a.test"]
    ns = ds.confirmation_ns()
    assert ns == "example.com" == ds.FIREFOX_CONFIRMATION_NS, "the name of the confirmation is the one Firefox gives the pref (all.js:3274)"
    assert ds.confirmation_ns({ds.CONFIRMATION_NS_PREF: "Confirm.Example."}) == "confirm.example", "a test that sets the pref names its own confirmation, read from the prefs it launches with"
    assert ds.asked_outside([q("page-a.test", QTYPE_A, "gw"), q("_443._https.page-a.test", QTYPE_HTTPS, "gw")], zone) == []
    assert ds.asked_outside([q(ns, ds.QTYPE_NS, "gw"), q(ns, ds.QTYPE_NS, "gw")], zone, gateways=["gw"]) == [], "the confirmation and its second attempt"
    assert ds.asked_outside([q(ns, ds.QTYPE_NS, "gw")] * 3, zone, gateways=["gw"]) == [q(ns, ds.QTYPE_NS, "gw")], "a third confirmation by the same gateway is listed"
    assert ds.asked_outside([q(ns, ds.QTYPE_NS, "gw-a"), q(ns, ds.QTYPE_NS, "gw-b")] * 2, zone, gateways=["gw-a", "gw-b"]) == [], "two for each gateway of the test"
    assert ds.asked_outside([q(ns, ds.QTYPE_NS, "direct")], zone, gateways=["gw"]) == [q(ns, ds.QTYPE_NS, "direct")], "by the road of no gateway it is a leak"
    assert ds.asked_outside([q(ns, ds.QTYPE_NS, "gw-other")], zone, gateways=["gw"]) == [q(ns, ds.QTYPE_NS, "gw-other")], "by a gateway that is not the test's it is a leak"
    assert ds.asked_outside([q(ns, ds.QTYPE_NS, "gw")], zone) == [q(ns, ds.QTYPE_NS, "gw")], "with no gateway named nothing is admitted"
    others = [q(ns, QTYPE_A, "gw"), q(ns, QTYPE_HTTPS, "gw"), q("other.test", ds.QTYPE_NS, "gw"), q("background.test", QTYPE_A, "gw")]
    assert ds.asked_outside(others, zone, gateways=["gw"]) == others, "the same name with another type, and another name with the type NS, are leaks"
    assert ds.asked_outside([q("conf.test", ds.QTYPE_NS, "gw")], zone, gateways=["gw"], prefs={ds.CONFIRMATION_NS_PREF: "conf.test"}) == []
    assert ds.asked_outside([q(ns, ds.QTYPE_NS, "gw")], zone, gateways=["gw"], prefs={ds.CONFIRMATION_NS_PREF: "conf.test"}) == [q(ns, ds.QTYPE_NS, "gw")], "the name is the pref's, not example.com written by hand"
