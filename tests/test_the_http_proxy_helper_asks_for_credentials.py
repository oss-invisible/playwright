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

from _doh_servers import DOH_BOOTSTRAP, DOH_HOST, DOH_PATH, FakeDoh, QTYPE_A, declared_forms_problems, encode_query, road_form_problems, wait_until
from _http_proxy import HttpProxy, basic, page_road_problems, road_evidence
from _socks_servers import EXIT, declare_exit, forget_exit
from _servers import LISTEN_QUEUE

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
    listener.listen(LISTEN_QUEUE)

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
    listener.listen(LISTEN_QUEUE)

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
    listener.listen(LISTEN_QUEUE)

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
# The road of a plain-text page behind an http proxy is the one the engine chooses from what the core put on the wire for that proxy
# (`forms.port_80`, `_doh_servers.plain_http_road`). Where the proxy accepts the CONNECT to port 80 the browser asks the DoH for the name THROUGH the proxy,
# then CONNECTs to the ADDRESS the DoH answered (or to the NAME, on a road that is not measured); anywhere else it sends a GET in absolute form that names
# the page and the proxy resolves it. `page_road_problems` judges the page by the road; each test below drives a real HttpProxy and a real FakeDoh with
# raw sockets, as a client that took one road or another would.

def _ask_doh(proxy, name, authorization=None):
    """The DoH query of `name` through the proxy: CONNECT to the DoH address, TLS, one POST. True when it was answered."""
    s, status, _h = _connect_raw(proxy, "%s:443" % DOH_BOOTSTRAP, authorization)
    if status.split()[1] != "200":
        s.close()
        return False
    return _post_the_query(s, name)


def _post_the_query(s, name):
    """One DoH query of `name` on a socket that reaches the FakeDoh (through a tunnel, or direct), over TLS. True when it was answered."""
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

    def say(self, proxy, lab, wire, port_80="accepted"):
        """``lab``: ``"address"`` when the lab answers the exit echoes of ``proxy``, ``"name"`` when it answers none. ``wire``: ``"address"``
        for the road the core declares for a proxy whose echoes answered (``name`` and ``address`` ``accepted``), ``"name"`` for one it could not measure
        (``name`` and ``address`` ``unmeasured``); ``port_80`` is the third form of the road (``accepted``: the engine tunnels a plain-text page, anything
        else: it sends the absolute form). The REAL ``context_proxy_command`` of the core builds it, and the spy of the lab records it."""
        import dataclasses

        from _lab_egress import an_exit
        from invisible_core import _udp_exit
        from invisible_core._exit import ACCEPTED, UNMEASURED, Forms

        if lab == "address":
            declare_exit(proxy.server, EXIT)
            self.declared.append(proxy.server)
        exit = dataclasses.replace(an_exit(), forms=Forms(ACCEPTED, ACCEPTED, port_80) if wire == "address" else Forms(UNMEASURED, UNMEASURED, port_80))
        _udp_exit.context_proxy_command(proxy.proxy, exit)

    def address(self, proxy):
        """The road that tunnels, by address."""
        self.say(proxy, "address", "address")

    def name(self, proxy):
        """The road that tunnels, by name: not measured, the engine names the origin after its own lookup of it."""
        self.say(proxy, "name", "name")

    def absolute(self, proxy, port_80="refused", lab="name"):
        """A road that does not accept the CONNECT to port 80 (``refused``, ``unmeasured``): the engine sends the absolute form."""
        self.say(proxy, lab, lab, port_80)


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


# --- the road that is not a tunnel: the GET in absolute form that names the page ---------------------------------------------------------
# Where the road the core put on the wire for the proxy does not say `forms.port_80` `accepted`, the engine sends the plain-text page as a GET in the absolute form of
# Mozilla and the proxy resolves the name (the zone of the FakeDoh): the check requires no CONNECT that names the page and no DoH question outside the proxy.

def _in_absolute_form(proxy, pages, authorization=None):
    """What the browser does on the road that is not a tunnel: ``GET http://page-a.test:port/`` to the proxy. The body of the answer, "" for a 407."""
    conn = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=10)
    headers = {"Host": "page-a.test:%d" % pages.port}
    if authorization:
        headers["Proxy-Authorization"] = authorization
    try:
        conn.request("GET", "http://page-a.test:%d/" % pages.port, headers=headers)
        response = conn.getresponse()
        body = response.read().decode()
        return body if response.status == 200 else ""
    finally:
        conn.close()


@pytest.mark.parametrize("port_80,lab", [("refused", "name"), ("unmeasured", "name"), ("refused", "address"), ("unmeasured", "address")])
def test_a_page_got_by_the_get_in_absolute_form_on_a_road_that_does_not_accept_port_80_has_no_problem(doh, pages, road_of, port_80, lab):
    with HttpProxy("http1", doh) as proxy:
        road_of.absolute(proxy, port_80, lab)
        text = _in_absolute_form(proxy, pages)
        assert "HOST=page-a.test:%d" % pages.port in text
        assert page_road_problems(proxy, doh, "page-a.test", pages.port, text) == [], road_evidence(proxy, doh)
        assert page_road_problems(proxy, doh, "page-a.test", pages.port, text, road="absolute") == []


def test_a_road_with_no_declaration_at_all_is_the_absolute_form_too(doh, pages):
    """No road on the wire: the engine has no flag to tunnel with (``tunnelFlagFor``), so the page is judged as a GET in absolute form."""
    with HttpProxy("http1", doh) as proxy:
        text = _in_absolute_form(proxy, pages)
        assert page_road_problems(proxy, doh, "page-a.test", pages.port, text) == []


def test_a_page_tunnelled_on_a_road_that_does_not_accept_port_80_is_red(doh, pages, road_of):
    """The engine that ignores the form the core declared (the old contract: every request a tunnel): the page loads, and it is no absolute-form GET."""
    with HttpProxy("http1", doh) as proxy:
        road_of.absolute(proxy, "refused")
        text = _by_name_through_the_proxy(proxy, pages)
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert _say(problems, "not reached by an absolute-form GET", "tunnelled on a road whose forms.port_80") == [
            "not reached by an absolute-form GET", "tunnelled on a road whose forms.port_80"], problems
        assert any("declared: refused" in p for p in problems), problems
        assert not _say(problems, "did not load"), problems


def test_a_page_asked_by_name_in_an_absolute_get_is_red_on_a_road_that_tunnels(doh, pages, road_of):
    """The mirror: the core declared ``forms.port_80`` ``accepted`` and the engine sent the absolute form anyway."""
    with HttpProxy("http1", doh) as proxy:
        road_of.name(proxy)
        text = _in_absolute_form(proxy, pages)
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert _say(problems, "NAME reached the proxy as the host of a GET", "not reached by name", "not asked to the DoH", "no DoH CONNECT") == [
            "NAME reached the proxy as the host of a GET", "not reached by name", "not asked to the DoH", "no DoH CONNECT"], problems


def test_a_name_asked_to_the_doh_without_the_proxy_is_red_on_the_absolute_road_and_a_name_not_asked_at_all_is_not(doh, pages, road_of):
    """The check asks for no DoH question on this road, so none is missing; one that reached the FakeDoh direct, outside the proxy, is a leak of the road."""
    with HttpProxy("http1", doh) as proxy:
        road_of.absolute(proxy)
        text = _in_absolute_form(proxy, pages)
        assert doh.queries_for("page-a.test") == [] and page_road_problems(proxy, doh, "page-a.test", pages.port, text) == []
        direct = socket.create_connection(("127.0.0.1", doh.port), timeout=10)
        assert _post_the_query(direct, "page-a.test")
        assert page_road_problems(proxy, doh, "page-a.test", pages.port, text) == ["the name was asked to the DoH without the proxy"]


def test_a_page_that_did_not_load_on_the_absolute_road_is_red(doh, pages, road_of):
    with HttpProxy("http1", doh) as proxy:
        road_of.absolute(proxy)
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, "")
        assert _say(problems, "did not load through the proxy", "not reached by an absolute-form GET") == [
            "did not load through the proxy", "not reached by an absolute-form GET"], problems


def test_the_road_the_test_names_is_the_road_the_core_put_on_the_wire_or_the_page_is_not_judged(doh, pages, road_of):
    """``road=`` is what the lab must have produced: another one on the wire is the one problem, said in the words of the road, and nothing else is judged."""
    with HttpProxy("http1", doh) as proxy:
        road_of.absolute(proxy, "unmeasured")
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, "", road="tunnel")
        assert len(problems) == 1 and "is absolute on the wire" in problems[0] and "'unmeasured'" in problems[0] and "the test says tunnel" in problems[0], problems
    with HttpProxy("http1", doh) as proxy:
        road_of.address(proxy)
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, "", road="absolute")
        assert len(problems) == 1 and "is tunnel on the wire" in problems[0] and "'accepted'" in problems[0], problems


def test_with_credentials_a_407_followed_by_the_get_with_them_has_no_problem_on_the_absolute_road(doh, pages, road_of):
    """The round of a retail Firefox: the first GET goes without credentials and is answered 407, the second carries them. Only the accepted GET is judged."""
    with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
        road_of.absolute(proxy)
        assert _in_absolute_form(proxy, pages) == ""
        text = _in_absolute_form(proxy, pages, basic(USER, PASSWORD))
        assert "HOST=page-a.test:%d" % pages.port in text
        assert [s.status for s in proxy.seen] == [407, 200]
        assert page_road_problems(proxy, doh, "page-a.test", pages.port, text) == [], road_evidence(proxy, doh)


@pytest.mark.parametrize("authorization", [None, basic(USER, "not-it")])
def test_with_credentials_a_get_that_offers_none_or_wrong_ones_is_red_on_the_absolute_road(doh, pages, road_of, authorization):
    with HttpProxy("http1", doh, user=USER, password=PASSWORD) as proxy:
        road_of.absolute(proxy)
        text = _in_absolute_form(proxy, pages, authorization)
        assert text == ""
        problems = page_road_problems(proxy, doh, "page-a.test", pages.port, text)
        assert _say(problems, "did not load", "not reached by an absolute-form GET", "GET to the page was not accepted with the configured credentials",
                    "never offered") == ["did not load", "not reached by an absolute-form GET", "GET to the page was not accepted with the configured credentials",
                                         "never offered"], problems


def test_a_get_accepted_with_other_credentials_than_the_configured_ones_is_red_on_the_absolute_road(doh, pages, road_of):
    """An accepted GET must carry the configured credentials: one accepted without them (a proxy that did not ask) is not the proxy of the test."""
    with HttpProxy("http1", doh) as proxy:
        road_of.absolute(proxy)
        text = _in_absolute_form(proxy, pages)
    other = HttpProxy("http1", doh, user=USER, password=PASSWORD)
    try:
        other.seen.extend(proxy.seen)         # what an unauthenticated proxy accepted, shown to the judge of the authenticated one
        road_of.absolute(other)
        problems = page_road_problems(other, doh, "page-a.test", pages.port, text)
        assert _say(problems, "GET to the page was not accepted with the configured credentials", "never offered") == [
            "GET to the page was not accepted with the configured credentials", "never offered"], problems
    finally:
        other.close()


def test_a_proxy_that_does_not_tunnel_port_80_refuses_every_connect_to_it_and_carries_every_other_port(doh, pages):
    """``tunnels_port_80=False``: the 403 of a proxy that allows the CONNECT only to 443, recorded in ``seen``; the DoH and the pages are not on port 80 and are served."""
    with HttpProxy("http1", doh, tunnels_port_80=False) as proxy:
        for target in ("127.0.0.1:80", "page-a.test:80", "198.51.100.1:80"):
            s, status, _h = _connect_raw(proxy, target)
            s.close()
            assert status.split()[1] == "403", (target, status)
        s, status, _h = _connect_raw(proxy, "127.0.0.1:%d" % pages.port)
        s.close()
        assert status.split()[1] == "200"
        assert [(x.method, x.host, x.port, x.status) for x in proxy.seen] == [
            ("CONNECT", "127.0.0.1", 80, 403), ("CONNECT", "page-a.test", 80, 403), ("CONNECT", "198.51.100.1", 80, 403), ("CONNECT", "127.0.0.1", pages.port, 200)]
        assert _ask_doh(proxy, "page-a.test")


def test_the_lab_saying_name_while_the_road_on_the_wire_says_address_is_a_problem_that_names_both(doh, road_of):
    with HttpProxy("http1", doh) as proxy:
        road_of.say(proxy, "name", "address")
        problems = declared_forms_problems(proxy)
        assert len(problems) == 1 and "by name" in problems[0] and "'address': 'accepted'" in problems[0], problems


class _Double:
    """What ``road_form_problems`` reads of a proxy of the lab: its server, its name, its endpoint, and the CONNECTs it recorded (with the event of each)."""

    name = "double"
    server = "http://127.0.0.1:61998"
    proxy = {"server": server}

    def __init__(self, *targets):
        self.connects = list(targets)
        self.connect_events = [(n, host, port) for n, (host, port) in enumerate(targets)]


def _echo_host():
    from urllib.parse import urlsplit

    from _lab_egress import echo_tables

    return next(urlsplit(urls[0]).hostname for urls in echo_tables()[0].values())


@pytest.fixture
def road_that_accepts_addresses(monkeypatch):
    """The lab says the road of ``_Double`` accepts addresses (it declared an exit) and the core put the same on the wire."""
    import _udp_line

    declare_exit(_Double.server, EXIT)
    monkeypatch.setitem(_udp_line.DECLARED_ROADS, ("127.0.0.1", 61998), [{"forms": {"address": "accepted"}, "exit": {"v4": EXIT}}])
    yield
    forget_exit(_Double.server)


def test_the_connect_of_the_question_of_the_exit_is_not_a_name_on_the_road_of_the_site(doh, road_that_accepts_addresses):
    """The measurement of the exit asks the echoes of the core THROUGH the proxy, by name too: that CONNECT is the lab's and no form of the road of a site, so a road that accepts
    addresses does not read it as a NAME nor as a CONNECT besides the DoH; a CONNECT to a name of a site on the same road is still red."""
    from _lab_echo import is_destination

    host = _echo_host()
    assert is_destination(host, 443) and not is_destination("page-a.test", 443)
    assert road_form_problems(_Double((host, 443), (host, 80)), doh) == []
    problems = road_form_problems(_Double((host, 443), ("page-a.test", 443)), doh)
    assert any("was sent a NAME in a CONNECT on a road that accepts addresses: ['page-a.test']" in p for p in problems), problems
    assert not any(host in p for p in problems), problems


def test_a_connect_to_the_echo_on_a_port_that_is_not_the_echoes_is_still_a_name_on_the_road_of_the_site(doh, road_that_accepts_addresses):
    host = _echo_host()
    problems = road_form_problems(_Double((host, 8443)), doh)
    assert any("a NAME in a CONNECT" in p and host in p for p in problems), problems


def test_the_connect_of_the_question_of_the_exit_is_not_a_connect_besides_the_doh_when_no_road_was_declared(doh):
    """With no road declared the double must have carried nothing but the DoH: the question of the exit (the proxy of a launch is measured before any road) is the lab's."""
    host = _echo_host()
    assert declared_forms_problems(_Double((host, 443))) == []
    problems = declared_forms_problems(_Double((host, 443), ("page-a.test", 443)))
    assert len(problems) == 1 and "page-a.test" in problems[0] and host not in problems[0], problems


def test_the_telemetry_of_the_parent_may_be_named_only_on_the_road_of_the_launch(doh, road_that_accepts_addresses, monkeypatch):
    """``parent_telemetry``: the name, the port, and a proxy that a launch was given; the proxy of a context, another name or port are red."""
    import _doh_servers
    import _lab_pki

    telemetry = ("incoming.telemetry.mozilla.org", 443)
    double = _Double((_echo_host(), 443), telemetry, telemetry)      # two connections: the number depends on the moment

    def red():
        return any("was sent a NAME in a CONNECT on a road that accepts addresses" in p for p in road_form_problems(double, doh))

    monkeypatch.setattr(_lab_pki, "LAUNCH_ROADS", set())
    monkeypatch.setattr(_doh_servers, "LAUNCH_ROADS", _lab_pki.LAUNCH_ROADS)
    assert red()                                   # the proxy of a context: no launch was given it
    _lab_pki.LAUNCH_ROADS.add(double.server)
    assert not red()
    double = _Double((_echo_host(), 443), ("page-a.test", 443))
    assert red()                                   # another name stays red
    double = _Double((_echo_host(), 443), ("incoming.telemetry.mozilla.org", 80))
    assert red()                                   # and so does another port



@pytest.fixture
def background_of_a_launch(monkeypatch):
    """A launch registry empty for one test, a binary whose background hosts are ``ads.mozilla.org`` and ``push.services.mozilla.com`` (the lab reads them from the jars), and the events of that launch.

    The setup asks nothing of the lab that a lab without the rule does not have: there the test fails on its assertion, not in its setup, which is what the proof of its registry row needs."""
    import _doh_servers
    import _firefox_background_hosts
    import _lab_pki

    monkeypatch.setattr(_firefox_background_hosts, "measured_background_hosts", lambda binary: ["ads.mozilla.org"] if binary == "the-binary" else [])
    monkeypatch.setattr(_firefox_background_hosts, "codec_and_settings_hosts", lambda binary: ["push.services.mozilla.com"] if binary == "the-binary" else [])
    monkeypatch.setattr(_doh_servers, "_BACKGROUND_HOSTS", {}, raising=False)
    monkeypatch.setattr(_lab_pki, "LAUNCH_EVENTS", {}, raising=False)
    monkeypatch.setattr(_doh_servers, "LAUNCH_EVENTS", _lab_pki.LAUNCH_EVENTS, raising=False)

    def note(*event):
        getattr(_lab_pki, "note_on_the_road_of_a_launch", lambda *nothing: None)(*event)

    return note


def _named(double, doh):
    return [p for p in road_form_problems(double, doh) if "was sent a NAME in a CONNECT on a road that accepts addresses" in p]


def _after(*targets):
    """A ``_Double`` whose CONNECTs happen now (the events of the lab are taken here)."""
    from _doh_servers import lab_event

    double = _Double((_echo_host(), 443), *targets)
    double.connect_events = [(lab_event(), host, port) for host, port in double.connects]
    return double


def test_a_background_host_may_be_named_only_after_the_close_of_the_launch_began(doh, road_that_accepts_addresses, background_of_a_launch):
    """``background_at_close``: a host of the background services of the binary, port 443, the road of a launch whose close has begun. A browser alive, another host or port, the proxy of a context: red."""
    ads, push = ("ads.mozilla.org", 443), ("push.services.mozilla.com", 443)
    assert _named(_after(ads), doh)                                  # no launch was given this proxy: the proxy of a context
    background_of_a_launch(_Double.server, "launch", "the-binary")
    alive = _after(ads)
    assert _named(alive, doh)                                        # the browser is alive
    background_of_a_launch(_Double.server, "close")
    assert _named(alive, doh)                                        # a CONNECT of before the close stays red when it is judged after it
    assert not _named(_after(ads, push), doh), "after the close of its launch began, a background host of the binary is admitted by name"
    assert _named(_after(("page-a.test", 443)), doh)                 # the name of a page
    assert _named(_after(("ads.mozilla.org", 80)), doh)              # another port
    background_of_a_launch(_Double.server, "launch", "the-binary")
    assert _named(_after(ads), doh)                                  # a second launch on the same proxy is severe again
    background_of_a_launch(_Double.server, "close")
    assert not _named(_after(ads), doh)


def test_the_launches_of_the_lab_and_the_beginnings_of_their_closes_are_noted_in_order(monkeypatch):
    """``trust_on_proxied_launches``: a launch with a proxy and the first ``close`` of its browser go in ``LAUNCH_EVENTS``; a launch with no proxy and a second ``close`` do not."""
    import _lab_pki
    from invisible_playwright._juggler.server import BrowserDispatcher, BrowserTypeDispatcher

    monkeypatch.setattr(_lab_pki, "LAUNCH_EVENTS", {})
    monkeypatch.setattr(_lab_pki, "LAUNCH_ROADS", set())
    monkeypatch.setattr(BrowserTypeDispatcher, "op_launch", lambda self, params: params)
    monkeypatch.setattr(BrowserDispatcher, "op_close", lambda self, params: "closed")

    class _Browser:
        launch_proxy = {"server": _Double.server}

    class _NoProxy:
        launch_proxy = None

    with _lab_pki.trust_on_proxied_launches(lambda: None):
        BrowserTypeDispatcher.op_launch(None, {"proxy": {"server": _Double.server}, "executablePath": "the-binary"})
        BrowserTypeDispatcher.op_launch(None, {"executablePath": "the-binary"})
        browser = _Browser()
        assert BrowserDispatcher.op_close(browser, {}) == "closed"
        BrowserDispatcher.op_close(browser, {})
        BrowserDispatcher.op_close(_NoProxy(), {})
    events = _lab_pki.LAUNCH_EVENTS
    assert list(events) == [_Double.server], events
    assert [(what, binary) for _, what, binary in events[_Double.server]] == [("launch", "the-binary"), ("close", None)], events
    assert events[_Double.server][0][0] < events[_Double.server][1][0]


def test_a_demand_of_credentials_left_unanswered_is_found_and_the_first_start_group_is_not():
    """``demands_never_answered``: a destination asked again without the credentials and never with them is red; the group born before the first 407, a request abandoned once and one answered later are not."""
    from _dualstack_proxies import AUTH_FAILED, demands_never_answered

    def records(*asked):
        return [{"seq": n, "target": target, "port": 443, "outcome": AUTH_FAILED if not signed else "no_address"} for n, (target, signed) in enumerate(asked, 1)]

    assert demands_never_answered(records(("a.test", False), ("a.test", False), ("a.test", False))) == [1, 2]
    assert demands_never_answered(records(("a.test", True), ("a.test", False), ("a.test", False))) == [2]      # asked again after a success, never with them
    assert demands_never_answered(records(("a.test", False), ("b.test", False), ("a.test", True), ("a.test", False), ("a.test", True))) == []
    assert demands_never_answered(records(("a.test", False), ("b.test", True))) == []
    assert demands_never_answered(records((None, False), (None, False))) == [1]      # an address outside the lab


def test_the_page_of_the_lab_takes_at_most_one_request_without_credentials():
    """The two cells that judge the exchange with a proxy that asks the login read ``second_requests_without_credentials`` for the page of the lab: a second request without them is red, though a later one answers both."""
    from _dualstack_proxies import AUTH_FAILED, second_requests_without_credentials

    one, two, served = ({"seq": n, "outcome": outcome} for n, outcome in enumerate((AUTH_FAILED, AUTH_FAILED, "ok"), 1))
    assert second_requests_without_credentials([one, served]) == []
    assert second_requests_without_credentials([one, two, served]) == [1, 2]
