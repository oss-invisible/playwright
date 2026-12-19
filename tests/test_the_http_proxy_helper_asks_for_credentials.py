"""The HTTP proxy of the DoH e2e (`_http_proxy.py`) refuses without credentials, serves with them, and records headers.

Tested with raw sockets and `http.client`: the e2e asserts on what this proxy recorded (the preemptive
`Proxy-Authorization` of the DoH CONNECT), so what it records has to be what the wire carried.
"""
from __future__ import annotations

import base64
import http.client
import socket
import ssl
import threading

import pytest

from _doh_servers import DOH_BOOTSTRAP, DOH_HOST, DOH_PATH, FakeDoh, QTYPE_A, declared_forms_problems, encode_query, wait_until
from _http_proxy import HttpProxy, basic, page_road_problems, road_evidence
from _socks_servers import EXIT, declare_exit, forget_exit

pytestmark = pytest.mark.unit

USER, PASSWORD = "ferd:user", "pässword"      # a colon in the name and a non-ASCII password: UTF-8, as RFC 7617 says
NAMES = {"page-a.test": "127.0.0.1"}


@pytest.fixture
def doh():
    with FakeDoh(NAMES) as server:
        yield server


def _connect_raw(proxy, target, authorization=None):
    """CONNECT on a raw socket: (socket, status line, headers)."""
    s = socket.create_connection(("127.0.0.1", proxy.port), timeout=10)
    head = "CONNECT %s HTTP/1.1\r\nHost: %s\r\n" % (target, target)
    if authorization:
        head += "Proxy-Authorization: %s\r\n" % authorization
    s.sendall((head + "\r\n").encode())
    # One byte at a time, so that not a byte of what follows the head is taken from the tunnel: a relay that sends the
    # 200 and the first bytes of the far side together (a server that writes and closes at once) would otherwise lose them here.
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = s.recv(1)
        if not chunk:
            break
        data += chunk
    lines = data.decode().split("\r\n\r\n")[0].split("\r\n")
    headers = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in lines[1:])}
    return s, lines[0], headers


def test_what_follows_the_head_of_a_connect_answer_is_left_for_the_caller():
    """The answer and the first bytes of the tunnel can reach the socket in one segment (the far side writes and
    closes at once): the caller reads them after the head, none was swallowed with it."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def serve():
        c, _ = listener.accept()
        while b"\r\n\r\n" not in c.recv(4096):
            pass
        c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\nhello")
        c.close()

    threading.Thread(target=serve, daemon=True).start()

    class Stub:
        port = listener.getsockname()[1]

    s, status, _h = _connect_raw(Stub, "198.51.100.1:443")
    try:
        assert status.split()[1] == "200"
        assert s.recv(10) == b"hello"
    finally:
        s.close()
        listener.close()


def test_basic_is_base64_of_utf8_user_colon_password():
    assert basic(USER, PASSWORD) == "Basic " + base64.b64encode("ferd:user:pässword".encode("utf-8")).decode()


def test_a_connect_without_credentials_gets_407_with_a_basic_challenge(doh):
    with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
        s, status, headers = _connect_raw(proxy, "%s:443" % DOH_BOOTSTRAP)
        s.close()
        assert status.split()[1] == "407"
        assert headers["proxy-authenticate"].lower().startswith("basic")
        assert proxy.connects == []
        assert [(r.method, r.authorization, r.status) for r in proxy.refused_for_credentials] == [("CONNECT", None, 407)]


def test_a_connect_with_the_wrong_credentials_gets_407_and_the_header_is_recorded(doh):
    with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
        wrong = basic(USER, "not-it")
        s, status, _h = _connect_raw(proxy, "%s:443" % DOH_BOOTSTRAP, wrong)
        s.close()
        assert status.split()[1] == "407"
        assert proxy.authorizations_for(DOH_BOOTSTRAP, 443) == [wrong]


def test_a_connect_with_the_right_credentials_is_accepted_and_the_header_is_recorded(doh):
    with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
        s, status, _h = _connect_raw(proxy, "%s:443" % DOH_BOOTSTRAP, basic(USER, PASSWORD))
        assert status.split()[1] == "200"
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        context.set_alpn_protocols(["http/1.1"])
        tls = context.wrap_socket(s, server_hostname=DOH_HOST)
        message = encode_query("page-a.test", QTYPE_A)
        tls.sendall(("POST %s HTTP/1.1\r\nHost: %s\r\nContent-Type: application/dns-message\r\n"
                     "Content-Length: %d\r\nConnection: close\r\n\r\n" % (DOH_PATH, DOH_HOST, len(message))).encode()
                    + message)
        reply = b""
        while True:
            chunk = tls.recv(65536)
            if not chunk:
                break
            reply += chunk
        tls.close()
        assert reply.startswith(b"HTTP/1.1 200")
        assert proxy.doh_authorizations() == [basic(USER, PASSWORD)]
        assert proxy.doh_connects() == [(DOH_BOOTSTRAP, 443)]
    assert doh.vias_of("page-a.test") == {"http1"}


def test_a_proxy_without_credentials_asks_for_none(doh):
    with HttpProxy("http1", doh) as proxy:
        s, status, _h = _connect_raw(proxy, "%s:443" % DOH_HOST)
        s.close()
        assert status.split()[1] == "200"
        assert proxy.doh_authorizations() == [None]
        assert proxy.proxy == {"server": proxy.server}


def test_the_endpoint_dict_carries_the_credentials(doh):
    with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
        assert proxy.proxy == {"server": "http://127.0.0.1:%d" % proxy.port, "username": USER, "password": PASSWORD}


def test_a_connect_to_loopback_is_relayed_and_one_that_would_leave_it_is_refused(doh):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def serve():
        c, _ = listener.accept()
        c.sendall(b"hello")
        c.close()

    threading.Thread(target=serve, daemon=True).start()
    with HttpProxy("http1", doh) as proxy:
        s, status, _h = _connect_raw(proxy, "127.0.0.1:%d" % listener.getsockname()[1])
        assert status.split()[1] == "200"
        assert s.recv(10) == b"hello"
        s.close()
        s, status, _h = _connect_raw(proxy, "198.51.100.77:443")
        s.close()
        assert status.split()[1] == "403"
        s, status, _h = _connect_raw(proxy, "unknown.test:443")
        s.close()
        assert status.split()[1] == "502", "a name the zone does not know is not resolved by anything else"
        assert wait_until(lambda: len(proxy.seen) == 3, 5)
    listener.close()


def test_a_connect_to_a_name_of_the_zone_is_resolved_by_the_zone_and_the_tunnel_works(doh):
    """What a real proxy does with ``CONNECT name:port``: it resolves the name (here with the zone of the FakeDoh, the one table of names of
    the lab) and tunnels to the address. The request is recorded with the name as it was received; a name the zone does not know is 502."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def serve():
        c, _ = listener.accept()
        c.sendall(c.recv(100).upper())
        c.close()

    threading.Thread(target=serve, daemon=True).start()
    port = listener.getsockname()[1]
    with HttpProxy("http1", doh) as proxy:
        s, status, _h = _connect_raw(proxy, "page-a.test:%d" % port)
        assert status.split()[1] == "200"
        s.sendall(b"ping")
        assert s.recv(10) == b"PING"
        s.close()
        s, status, _h = _connect_raw(proxy, "not-in-the-zone.test:%d" % port)
        s.close()
        assert status.split()[1] == "502"
        assert wait_until(lambda: len(proxy.seen) == 2, 5)
        assert proxy.connects == [("page-a.test", port)]
        assert [(h, p) for _event, h, p in proxy.connect_events] == [("page-a.test", port), ("not-in-the-zone.test", port)]
        assert proxy.connect_events[0][0] < proxy.connect_events[1][0], "the events of the lab are in the order the requests came"
    listener.close()


def test_a_plain_get_in_the_absolute_form_is_forwarded_by_the_zone_of_the_doh(doh):
    """The form a browser sends to an HTTP proxy for an http page: the name travels to the proxy, which resolves it."""
    import http.server

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = ("host=%s path=%s via=%s" % (self.headers["Host"], self.path,
                                                self.headers.get("Proxy-Authorization"))).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
            conn = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=10)
            conn.request("GET", "http://page-a.test:%d/x?y=1" % port, headers={"Host": "page-a.test:%d" % port})
            assert conn.getresponse().status == 407
            conn.close()
            conn = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=10)
            conn.request("GET", "http://page-a.test:%d/x?y=1" % port,
                         headers={"Host": "page-a.test:%d" % port, "Proxy-Authorization": basic(USER, PASSWORD)})
            response = conn.getresponse()
            body = response.read().decode()
            conn.close()
            assert response.status == 200
            assert body == "host=page-a.test:%d path=/x?y=1 via=None" % port, "the proxy's header is not passed on"
            conn = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=10)
            conn.request("GET", "http://not-in-the-zone.test:%d/" % port,
                         headers={"Proxy-Authorization": basic(USER, PASSWORD)})
            assert conn.getresponse().status == 502
            conn.close()
            assert [s.status for s in proxy.seen] == [407, 200, 502]
    finally:
        server.shutdown()
        server.server_close()


# --- page_road_problems: the proof the e2e of the page behind an http proxy rests on ---------------------------------
# The browser of engine 75 tunnels every request behind an http proxy: it asks the DoH for the name THROUGH the proxy, then
# CONNECTs to the ADDRESS the DoH answered. `page_road_problems` is green only on that road; each test below drives a real
# HttpProxy and a real FakeDoh with raw sockets, as a client that took one road or another would.

def _ask_doh(proxy, name, authorization=None):
    """The DoH query of `name` through the proxy: CONNECT to the DoH address, TLS, one POST. True when it was answered."""
    s, status, _h = _connect_raw(proxy, "%s:443" % DOH_BOOTSTRAP, authorization)
    if status.split()[1] != "200":
        s.close()
        return False
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.set_alpn_protocols(["http/1.1"])
    tls = context.wrap_socket(s, server_hostname=DOH_HOST)
    message = encode_query(name, QTYPE_A)
    tls.sendall(("POST %s HTTP/1.1\r\nHost: %s\r\nContent-Type: application/dns-message\r\n"
                 "Content-Length: %d\r\nConnection: close\r\n\r\n" % (DOH_PATH, DOH_HOST, len(message))).encode() + message)
    reply = b""
    while True:
        chunk = tls.recv(65536)
        if not chunk:
            break
        reply += chunk
    tls.close()
    return reply.startswith(b"HTTP/1.1 200")


def _get(sock, host_header):
    """A plain GET of / on an open socket (a tunnel, or a direct connection): the body of the answer."""
    sock.sendall(("GET / HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % host_header).encode())
    reply = b""
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            break
        reply += chunk
    return reply.partition(b"\r\n\r\n")[2].decode()


def _through_the_proxy(proxy, pages, authorization=None):
    """What the browser of engine 75 does: the name to the DoH through the proxy, then CONNECT to the address, then the page."""
    _ask_doh(proxy, "page-a.test", authorization)
    s, status, _h = _connect_raw(proxy, "127.0.0.1:%d" % pages.port, authorization)
    try:
        if status.split()[1] != "200":
            return ""
        return _get(s, "page-a.test:%d" % pages.port)
    finally:
        s.close()


class _Roads:
    """What the lab knows of a proxy and what the core puts on the wire for it, as a test of the form of the road sets them."""

    def __init__(self):
        self.declared = []

    def say(self, proxy, lab, wire):
        """``lab``: ``"address"`` when the lab answers the exit echoes of ``proxy``, ``"name"`` when it answers none. ``wire``: ``"address"``
        for the road the core declares for a proxy whose echoes answered (every form ``accepted``), ``"name"`` for one it could not measure
        (every form ``unmeasured``): the REAL ``context_proxy_command`` of the core builds it, and the spy of the lab records it."""
        import dataclasses

        from _lab_egress import an_exit
        from invisible_core import _udp_exit
        from invisible_core._exit import ACCEPTED, Forms

        if lab == "address":
            declare_exit(proxy.server, EXIT)
            self.declared.append(proxy.server)
        exit = an_exit()
        if wire == "address":
            exit = dataclasses.replace(exit, forms=Forms(ACCEPTED, ACCEPTED, ACCEPTED))
        _udp_exit.context_proxy_command(proxy.proxy, exit)

    def address(self, proxy):
        self.say(proxy, "address", "address")

    def name(self, proxy):
        self.say(proxy, "name", "name")


@pytest.fixture
def road_of():
    roads = _Roads()
    yield roads
    for server in roads.declared:
        forget_exit(server)


def _say(problems, *words):
    return [w for w in words if any(w in p for p in problems)]


def test_a_page_that_went_through_the_proxy_by_address_has_no_problem(doh, pages, road_of):
    with HttpProxy("http1", doh) as proxy:
        road_of.address(proxy)
        text = _through_the_proxy(proxy, pages)
        assert "HOST=page-a.test:%d" % pages.port in text
        assert page_road_problems(proxy, doh, "page-a.test", pages.port, text) == [], road_evidence(proxy, doh)


def test_a_page_fetched_without_the_proxy_is_red_on_the_address_and_on_the_name(doh, pages, road_of):
    """The defect the e2e guards: the browser went around the proxy. The page loads, and the proxy and the DoH never heard of it."""
    with HttpProxy("http1", doh) as proxy:
        road_of.address(proxy)
        direct = socket.create_connection(("127.0.0.1", pages.port), timeout=10)
        try:
            text = _get(direct, "page-a.test:%d" % pages.port)
        finally:
            direct.close()
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert "HOST=page-a.test:%d" % pages.port in text
        assert _say(problems, "not reached by address through the proxy", "not asked to the DoH through this proxy",
                    "no DoH CONNECT") == ["not reached by address through the proxy", "not asked to the DoH through this proxy",
                                          "no DoH CONNECT"], problems
        assert not _say(problems, "did not load", "NAME reached"), problems


def test_a_page_that_did_not_load_is_red(doh, pages, road_of):
    with HttpProxy("http1", doh) as proxy:
        road_of.address(proxy)
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, "")
        assert _say(problems, "did not load through the proxy") == ["did not load through the proxy"]


def test_a_name_asked_to_the_doh_by_another_road_is_red(doh, pages, road_of):
    """The proxy carried the page but the name was asked through another proxy: not this proxy's road."""
    with HttpProxy("http1", doh) as proxy, HttpProxy("http2", doh) as other:
        road_of.address(proxy)
        _ask_doh(other, "page-a.test")
        s, status, _h = _connect_raw(proxy, "127.0.0.1:%d" % pages.port)
        text = _get(s, "page-a.test:%d" % pages.port)
        s.close()
        assert status.split()[1] == "200"
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert _say(problems, "not asked to the DoH through this proxy", "no DoH CONNECT") == [
            "not asked to the DoH through this proxy", "no DoH CONNECT"], problems


@pytest.mark.parametrize("form", ["connect", "get"])
def test_the_name_reaching_the_proxy_is_red_even_when_the_address_road_was_taken_too(doh, pages, form, road_of):
    """The browser that took the right road and also handed the NAME to the proxy (a CONNECT page-a.test:port, or an
    absolute-URI GET) is red on that alone: the proxy is not the one that resolves."""
    with HttpProxy("http1", doh) as proxy:
        road_of.address(proxy)
        text = _through_the_proxy(proxy, pages)
        if form == "connect":
            s, _status, _h = _connect_raw(proxy, "page-a.test:%d" % pages.port)
            s.close()
        else:
            conn = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=10)
            conn.request("GET", "http://page-a.test:%d/" % pages.port, headers={"Host": "page-a.test:%d" % pages.port})
            assert conn.getresponse().status == 200
            conn.close()
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert len(problems) == 1 and "the NAME reached the proxy instead of the DoH answer" in problems[0], problems


def test_a_page_asked_by_name_in_an_absolute_get_is_red(doh, pages, road_of):
    """What a proxy that resolves the name serves: the page loads, and the proxy was never asked for the address or the DoH."""
    with HttpProxy("http1", doh) as proxy:
        road_of.address(proxy)
        conn = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=10)
        conn.request("GET", "http://page-a.test:%d/" % pages.port, headers={"Host": "page-a.test:%d" % pages.port})
        response = conn.getresponse()
        text = response.read().decode()
        conn.close()
        assert response.status == 200
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert _say(problems, "NAME reached", "not reached by address", "not asked to the DoH", "no DoH CONNECT") == [
            "NAME reached", "not reached by address", "not asked to the DoH", "no DoH CONNECT"], problems
        assert not _say(problems, "did not load"), problems


def test_with_credentials_the_right_ones_have_no_problem(doh, pages, road_of):
    with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
        road_of.address(proxy)
        text = _through_the_proxy(proxy, pages, basic(USER, PASSWORD))
        assert page_road_problems(proxy, doh, "page-a.test", pages.port, text) == [], road_evidence(proxy, doh)


@pytest.mark.parametrize("authorization", [None, basic(USER, "not-it")])
def test_with_credentials_a_client_that_offers_none_or_wrong_ones_is_red(doh, pages, authorization, road_of):
    """407 on the DoH and on the page: nothing loads, no CONNECT is accepted, and the configured credentials were never offered."""
    with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
        road_of.address(proxy)
        text = _through_the_proxy(proxy, pages, authorization)
        assert text == ""
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert _say(problems, "did not load", "not reached by address", "not accepted with the configured credentials",
                    "never offered") == ["did not load", "not reached by address", "not accepted with the configured credentials",
                                         "never offered"], problems


def test_the_credentials_offered_only_on_the_doh_are_red_on_the_page(doh, pages, road_of):
    """The configured credentials reached the proxy, but the CONNECT to the page was not accepted with them."""
    with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
        road_of.address(proxy)
        assert _ask_doh(proxy, "page-a.test", basic(USER, PASSWORD))
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, "")
        assert _say(problems, "not accepted with the configured credentials", "never offered") == [
            "not accepted with the configured credentials"], problems


# --- the road that is not measured: the engine names the destination, after the DoH answered it -----------------------------
# The lab answers the exit echoes of a proxy only when the proxy declared its exit. A proxy that declared none is a road the core could
# not measure (every form `unmeasured`): there the engine names the origin in the CONNECT, as a retail Firefox does, once its own lookup of
# the name through the proxy has finished.

def _by_name_through_the_proxy(proxy, pages, authorization=None, *, answered_first=True):
    """The browser on a road that is not measured: the name to the DoH through the proxy and CONNECT to the NAME, in that order (or in the other)."""
    if answered_first:
        _ask_doh(proxy, "page-a.test", authorization)
    s, status, _h = _connect_raw(proxy, "page-a.test:%d" % pages.port, authorization)
    try:
        text = _get(s, "page-a.test:%d" % pages.port) if status.split()[1] == "200" else ""
    finally:
        s.close()
    if not answered_first:
        _ask_doh(proxy, "page-a.test", authorization)
    return text


def test_a_page_named_to_the_proxy_after_the_doh_answered_on_a_road_that_is_not_measured_has_no_problem(doh, pages, road_of):
    with HttpProxy("http1", doh) as proxy:
        road_of.name(proxy)
        text = _by_name_through_the_proxy(proxy, pages)
        assert "HOST=page-a.test:%d" % pages.port in text
        assert page_road_problems(proxy, doh, "page-a.test", pages.port, text) == [], road_evidence(proxy, doh)


def test_a_page_named_to_the_proxy_before_the_doh_answered_is_red_on_the_order_alone(doh, pages, road_of):
    with HttpProxy("http1", doh) as proxy:
        road_of.name(proxy)
        text = _by_name_through_the_proxy(proxy, pages, answered_first=False)
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert len(problems) == 1 and "before the DoH answered it through this proxy" in problems[0], problems


def test_a_page_reached_by_address_on_a_road_that_is_not_measured_is_red(doh, pages, road_of):
    """The road gives the name to the engine; the CONNECT to the address of the page is what a road that accepts addresses carries."""
    with HttpProxy("http1", doh) as proxy:
        road_of.name(proxy)
        text = _through_the_proxy(proxy, pages)
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert _say(problems, "not reached by name", "reached by address through the proxy on a road that is not measured") == [
            "not reached by name", "reached by address through the proxy on a road that is not measured"], problems


def test_the_lab_saying_name_while_the_road_on_the_wire_says_address_is_a_problem_that_names_both(doh, road_of):
    with HttpProxy("http1", doh) as proxy:
        road_of.say(proxy, "name", "address")
        problems = declared_forms_problems(proxy)
        assert len(problems) == 1 and "by name" in problems[0] and "'address': 'accepted'" in problems[0], problems
