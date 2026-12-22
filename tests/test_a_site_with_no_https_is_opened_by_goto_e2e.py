"""E2E: ``goto`` of an ``http://`` address whose ``https`` does not answer gives the ``http`` page, as the browser does.

Firefox (``dom.security.https_first``, on in retail and left on by the product) upgrades the navigation to ``https``; when that fails, or answers 4xx or 5xx, it ends that navigation
(``NS_BINDING_ABORTED``) and starts another one for the ``http`` address (``DocumentLoadListener::MaybeHandleLoadErrorWithURIFixup``). The client has to follow the second one: ``goto`` answers with
its response, and a click that navigates ends after it committed.

The lab: an HTTP proxy of the lab that serves the plain pages itself, refuses the tunnel to port 443 (or carries it to a TLS site that answers 404), and refuses the tunnel to port 80, so a plain
request goes in the absolute form. Nothing leaves the loopback. Each case proves the upgrade was tried: a run where it was not says nothing.
"""
from __future__ import annotations

import http.server
import socket
import ssl
import threading

import pytest

from _doh_servers import DOH_PROVIDER_PREFS, relay
from _http_proxy import HttpProxy
from _lab_pki import LabCa
from _servers import LocalServer
from _session_end import EndingPlaywright
from _socks_servers import EXIT, declare_exit, forget_exit

pytestmark = pytest.mark.e2e

#: Names of the zone of the FakeDoh of the lab (``_doh_support.ZONE``), all on the loopback.
SITES = ("page-a.test", "page-b.test")
PREFS = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS}


class SiteProxy(HttpProxy):
    """The lab's HTTP proxy with the sites behind it: ``tls_port`` None means port 443 of a site refuses."""

    def __init__(self, doh, tls_port=None):
        self.tls_port = tls_port
        super().__init__("sites", doh, tunnels_port_80=False)

    def _connect(self, conn, host, port, authorization):
        if port != 443 or host not in SITES:
            return super()._connect(conn, host, port, authorization)
        if self.tls_port is None:
            self._record("CONNECT", host, port, authorization, 502)
            self._answer(conn, 502)
            return
        with socket.create_connection(("127.0.0.1", self.tls_port), timeout=30) as upstream:
            self._record("CONNECT", host, port, authorization, 200)
            self._answer(conn, 200)
            relay(conn, upstream)

    def _forward(self, conn, host, port, authorization, split, headers, rest):
        if port != 80 or host not in SITES:
            return super()._forward(conn, host, port, authorization, split, headers, rest)
        self._record("GET", host, port, authorization, 200)
        body = ("<!doctype html><link rel=icon href=data:,><title>plain %s</title>" % host).encode("ascii")
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (len(body), body))

    @property
    def upgrades_tried(self):
        return [s for s in self.seen if s.method == "CONNECT" and s.port == 443]


class _NotFound(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = b"<!doctype html><title>no https here</title>"
        self.send_response(404)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(params=["refused", "answers-404"])
def proxy(request, doh, tmp_path):
    tls = None
    if request.param == "answers-404":
        cert, key = LabCa(tmp_path).leaf("sites", SITES, [], None)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cert), str(key))
        tls = LocalServer(("127.0.0.1", 0), _NotFound)
        tls.socket = context.wrap_socket(tls.socket, server_side=True)
        threading.Thread(target=tls.serve_forever, daemon=True).start()
    made = SiteProxy(doh, tls.server_address[1] if tls else None)
    declare_exit(made.server, EXIT)
    try:
        yield made
    finally:
        forget_exit(made.server)
        made.close()
        if tls:
            tls.shutdown()
            tls.server_close()


def _page(browser):
    return browser.new_context(ignore_https_errors=True).new_page()


def _launch(binary, proxy):
    return EndingPlaywright(seed=42, binary_path=binary, proxy=proxy.proxy, extra_prefs=dict(PREFS), headless=True, timezone="America/New_York", locale="en-US")


def test_goto_of_a_site_with_no_https_answers_with_the_http_page(firefox_binary, proxy):
    with _launch(firefox_binary, proxy) as browser:
        page = _page(browser)
        response = page.goto("http://page-a.test/", wait_until="load", timeout=30000)
        assert proxy.upgrades_tried, "no tunnel to 443: the browser did not upgrade, the case says nothing: %r" % proxy.seen
        assert response is not None and (response.status, response.url) == (200, "http://page-a.test/")
        assert (page.url, page.title()) == ("http://page-a.test/", "plain page-a.test")


def test_a_click_on_a_link_to_a_site_with_no_https_ends_on_the_http_page(firefox_binary, proxy):
    with _launch(firefox_binary, proxy) as browser:
        page = _page(browser)
        page.set_content('<a href="http://page-b.test/">go</a>')
        page.click("a", timeout=30000)
        assert proxy.upgrades_tried, "no tunnel to 443: the browser did not upgrade, the case says nothing: %r" % proxy.seen
        assert (page.url, page.title()) == ("http://page-b.test/", "plain page-b.test")
