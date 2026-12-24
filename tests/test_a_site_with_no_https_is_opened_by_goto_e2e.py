"""E2E: ``goto`` of an ``http://`` address whose ``https`` does not answer gives the ``http`` page, as the browser does.

Firefox (``dom.security.https_first``, on in retail and left on by the product) upgrades the navigation to ``https`` and goes back to ``http`` when that fails or answers 4xx or 5xx. The client has to follow:
``goto`` answers with the ``http`` response, whatever ``wait_until`` says, and a click that navigates ends after it committed.

Three roads to the site, all on the loopback:

* ``direct``: no proxy. The name resolves by ``network.dns.localDomains`` and the sockets of ports 80 and 443 go to the lab's ports by ``network.socket.forcePort``, so the URL keeps the default port, which is what
  HTTPS-First upgrades. No root, no hosts file.
* ``socks5``: a SOCKS5 gateway of the lab (UDP refused) that carries port 80 to the plain pages and port 443 to the lab's https port.
* ``proxy``: an HTTP proxy of the lab that serves the plain pages itself, takes no tunnel to port 80 (a plain request goes in the absolute form) and answers the tunnel to port 443.

Behind the proxy and the gateway the browser resolves the name itself, by DoH: the FakeDoh of this file holds both names of the site, at an address of its own, and the proxy and the gateway take the site by name or by that address.
The DoH's certificate is signed by a CA of the lab that the profile of these two roads trusts: a lookup of a context does not ignore certificate errors (that would also accept the site's wrong certificate).

And six kinds of 443: refused, reset after the connect, taken and never answered, a server that speaks no TLS, a certificate of another name, an ``https`` that answers 404.
A name under an unknown suffix (``.test``) is not upgraded at all and answers with the ``http`` page at once. Each case writes the navigation events Juggler sent, with their ids, in a warning, which the log
of a run shows for the cases that pass too.

The proof that the browser did upgrade is read on the server's side: a CONNECT to 443 at the proxy or the gateway, a connection to the lab's https port on the direct road. A refused port counts nothing, so the direct
``refused`` case has no such proof; the other three cases of the same road, with the same launch, prove that the upgrade is on.
"""
from __future__ import annotations

import re
import os
import contextlib
import http.server
import shutil
import socket
import ssl
import struct
import sys
import threading
import time
import warnings

import pytest

from _doh_servers import DOH_HOST, DOH_PROVIDER_PREFS, DohGateway, FakeDoh, relay
from _http_proxy import HttpProxy
from _lab_pki import LabCa, add_ca_to_profile, launch_on_profile
from _servers import LocalServer
from _session_end import EndingPlaywright
from _socks_servers import EXIT, declare_exit, forget_exit
from invisible_core.juggler.lifecycle import Lifecycle
from invisible_playwright.sync_api import Error

pytestmark = pytest.mark.e2e

#: A name under a public suffix: HTTPS-First does not upgrade a name under an unknown one, such as ``.test``
#: (``dom.security.https_first_for_unknown_suffixes`` is false). It never leaves the machine: ``localDomains`` on the direct road, the lab proxy on the other.
SITE = "page-a.example.com"
UNKNOWN_SUFFIX = "page-a.test"
#: The address both names have in this file's zone: the site's own, so a connection to it can only be for the site. Nothing listens there: the proxy and the gateway carry it to the lab's ports.
SITE_ADDRESS = "127.0.0.90"
# ``allow-rfc1918``: the zone answers a loopback address, which the DoH client drops without it.
PROXY_PREFS = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", "network.trr.allow-rfc1918": True, **DOH_PROVIDER_PREFS}
ROADS = ("direct", "proxy", "socks5")
HTTPS = ("refused", "reset", "mute", "no-tls", "wrong-name", "answers-404")


def _page_of(status, title):
    body = ("<!doctype html><link rel=icon href=data:,><title>%s</title>" % title).encode("ascii")
    return b"HTTP/1.1 %d X\r\nContent-Type: text/html\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (status, len(body), body)


class _Plain(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.wfile.write(_page_of(200, "plain"))

    def log_message(self, *args):
        pass


class _NotFound(_Plain):
    def do_GET(self):  # noqa: N802
        self.wfile.write(_page_of(404, "no https here"))


class _Counting(LocalServer):
    """Counts the connections that reach it: what says the browser tried ``https``."""

    accepted = 0

    def get_request(self):
        self.accepted += 1
        return super().get_request()


class _Resetting(_Counting):
    """Takes the connection and answers it with a RST."""

    def get_request(self):
        conn = super().get_request()[0]
        # SO_LINGER on with no time: the close sends a RST. `struct linger` is two shorts on Windows, two ints elsewhere.
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH" if sys.platform == "win32" else "ii", 1, 0))
        conn.close()
        raise OSError("reset")


class _Mute(_Counting):
    """Takes the connection, keeps it open and says nothing."""

    def get_request(self):
        self.held = getattr(self, "held", [])
        self.held.append(super().get_request()[0])
        raise OSError("held")

    def server_close(self):
        for conn in getattr(self, "held", ()):
            conn.close()
        super().server_close()


class SiteGateway(DohGateway):
    """The lab's SOCKS5 gateway with the site behind it: ``tls_port`` is where its port 443 goes, open or not."""

    def __init__(self, doh, site, plain_port, tls_port):
        self.ports = {(host, 80): plain_port for host in (site, SITE_ADDRESS)}
        self.ports.update({(host, 443): tls_port for host in (site, SITE_ADDRESS)})
        super().__init__("sites", doh)

    def _connect(self, c, host, port):
        if (host, port) not in self.ports:
            return super()._connect(c, host, port)
        self.connects.append((host, port))
        try:
            upstream = socket.create_connection(("127.0.0.1", self.ports[(host, port)]), timeout=30)
        except OSError:
            self._send(c, self._reply(5))
            return
        with upstream:
            self._send(c, self._reply(0))
            relay(c, upstream)


class SiteProxy(HttpProxy):
    """The lab's HTTP proxy with the site behind it: ``tls_port`` None means port 443 of the site refuses."""

    def __init__(self, doh, tls_port, site):
        self.tls_port, self.site = tls_port, site
        super().__init__("sites", doh, tunnels_port_80=False)

    def _connect(self, conn, host, port, authorization):
        if port != 443 or host not in (self.site, SITE_ADDRESS):
            return super()._connect(conn, host, port, authorization)
        if self.tls_port is None:
            self._record("CONNECT", host, port, authorization, 502)
            self._answer(conn, 502)
            return
        _f316("CONNECT %s:%s arrived" % (host, port))
        try:
            upstream_of = socket.create_connection(("127.0.0.1", self.tls_port), timeout=30)
        except OSError as failure:
            _f316("LAB connect to the https port of the site failed: %s %s" % (type(failure).__name__, failure))
            raise
        with upstream_of as upstream:
            self._record("CONNECT", host, port, authorization, 200)
            self._answer(conn, 200)
            relay(conn, upstream)

    def _forward(self, conn, host, port, authorization, split, headers, rest):
        if port != 80 or host != self.site:
            return super()._forward(conn, host, port, authorization, split, headers, rest)
        self._record("GET", host, port, authorization, 200)
        conn.sendall(_page_of(200, "plain"))


def _serve(handler, context=None, server_class=LocalServer):
    server = server_class(("127.0.0.1", 0), handler)
    if context is not None:
        server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def site_doh():
    server = FakeDoh({SITE: SITE_ADDRESS, UNKNOWN_SUFFIX: SITE_ADDRESS})
    yield server
    server.close()


@pytest.fixture
def events(monkeypatch, request):
    """The navigation events Juggler sends while the test runs, in order, with the time from the first one."""
    seen = []
    apply = Lifecycle._apply

    def spy(self, method, p):
        if method in ("Page.navigationStarted", "Page.navigationAborted", "Page.navigationCommitted"):
            seen.append((time.monotonic(), method[len("Page.navigation"):], p.get("navigationId"), p.get("errorText") or p.get("url")))
        return apply(self, method, p)

    monkeypatch.setattr(Lifecycle, "_apply", spy)
    yield seen
    warnings.warn("F166 %s: %s" % (request.node.name, " | ".join("+%.3f %s id=%s %s" % (t - seen[0][0], kind, nav, what) for t, kind, nav, what in seen)))


def _f316(text):
    with open(os.path.join(os.environ.get("RUNNER_TEMP", "."), "f316.log"), "a", encoding="utf8") as out:
        out.write("%.4f %d %s\n" % (time.perf_counter(), os.getpid(), text))


@pytest.fixture(scope="module")
def trust(firefox_binary, tmp_path_factory):
    """The lab's CA, and a profile that trusts it, made once: each case launches on a copy."""
    directory = tmp_path_factory.mktemp("trust")
    ca = LabCa(directory)
    add_ca_to_profile(firefox_binary, directory / "profile", ca.ca_b64, directory / "xpcshell")
    return ca, directory / "profile"


class _Lab:
    def __init__(self, road, https, doh, trust, tmp_path, site=SITE):
        self.road, self.https, self.site = road, https, site
        self.closers = []
        ca, model = trust
        self.profile = None
        if road != "direct":
            doh.use_certificate(*ca.leaf("doh", [DOH_HOST], ["127.0.0.1"], None))
            self.profile = tmp_path / "profile"
            shutil.copytree(model, self.profile)
        tls = None
        if https == "reset":
            tls = _serve(_Plain, server_class=_Resetting)
        elif https == "mute":
            tls = _serve(_Plain, server_class=_Mute)
        elif https == "no-tls":
            tls = _serve(_Plain, server_class=_Counting)
        elif https != "refused":
            cert, key = ca.leaf("site", [site if https == "answers-404" else "other.test"], [], None)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(str(cert), str(key))
            tls = _serve(_NotFound, context, _Counting)
        if tls:
            self.closers.append(lambda: (tls.shutdown(), tls.server_close()))
        self.tls = tls
        tls_port = tls.server_address[1] if tls else None
        self.proxy = self.gateway = None
        if road == "proxy":
            self.proxy = SiteProxy(doh, tls_port, site)
            declare_exit(self.proxy.server, EXIT)
            self.closers.append(lambda: (forget_exit(self.proxy.server), self.proxy.close()))
            self.launch = {"proxy": self.proxy.proxy, "extra_prefs": dict(PROXY_PREFS)}
            return
        plain = _serve(_Plain)
        self.closers.append(lambda: (plain.shutdown(), plain.server_close()))
        if tls_port is None:
            # Bound and not listening: a connect to it is refused, and nothing else can take the port.
            refused = socket.socket()
            refused.bind(("127.0.0.1", 0))
            tls_port = refused.getsockname()[1]
            self.closers.append(refused.close)
        if road == "socks5":
            self.gateway = SiteGateway(doh, site, plain.server_address[1], tls_port)
            declare_exit(self.gateway.server, EXIT)
            self.closers.append(lambda: (forget_exit(self.gateway.server), self.gateway.close()))
            self.launch = {"proxy": self.gateway.proxy, "extra_prefs": dict(PROXY_PREFS)}
            return
        # Every other name resolves to a name that does not exist (RFC 6761), so the browser's own services fail at once: with forcePort alone they sent a SYN nobody answered, and new_page waited 30 s for it.
        # A name in localDomains is taken first, so the site is not touched.
        self.launch = {"extra_prefs": {"network.dns.localDomains": site, "network.dns.forceResolve": "nx.invalid",
                                       "network.socket.forcePort": "80=%d;443=%d" % (plain.server_address[1], tls_port)}}

    @contextlib.contextmanager
    def browser(self, binary):
        on_profile = launch_on_profile(self.profile) if self.profile else contextlib.nullcontext()
        with on_profile, EndingPlaywright(seed=42, binary_path=binary, headless=True, timezone="America/New_York", locale="en-US", **self.launch) as browser:
            yield browser

    def page(self, browser):
        # A certificate error is what the "wrong-name" case is about; only the 404 case takes the lab's certificate.
        page = browser.new_context(ignore_https_errors=self.https == "answers-404").new_page()
        self.responses = []
        page.on("response", lambda r: self.responses.append((r.status, r.url)))
        return page

    def check_the_upgrade_was_tried(self):
        if self.proxy is not None:
            assert [t for t in self.proxy.seen if t.method == "CONNECT" and t.port == 443 and t.host in (self.site, SITE_ADDRESS)], "no tunnel to 443: the browser did not upgrade, the case says nothing: %r" % self.proxy.seen
        elif self.gateway is not None:
            assert {(self.site, 443), (SITE_ADDRESS, 443)} & set(self.gateway.connects), "no tunnel to 443: the browser did not upgrade, the case says nothing: %r" % self.gateway.connects
        elif self.tls is not None:
            assert self.tls.accepted, "no connection to the https port: the browser did not upgrade, the case says nothing: %r" % self.responses

    def close(self):
        for close in reversed(self.closers):
            close()


@pytest.fixture
def lab(request, site_doh, trust, tmp_path):
    made = _Lab(*request.param, site_doh, trust, tmp_path)
    try:
        yield made
    finally:
        made.close()


def _goto_and_read(firefox_binary, lab, wait_until):
    url = "http://%s/" % lab.site
    with lab.browser(firefox_binary) as browser:
        page = lab.page(browser)
        response = page.goto(url, wait_until=wait_until, timeout=30000)
        if lab.site == SITE:
            lab.check_the_upgrade_was_tried()
        assert response is not None and (response.status, response.url) == (200, url)
        page.wait_for_load_state("load")
        assert (page.url, page.title()) == (url, "plain")


@pytest.mark.parametrize("lab", [(road, https) for road in ROADS for https in HTTPS], indirect=True, ids="-".join)
def test_goto_of_a_site_with_no_https_answers_with_the_http_page(firefox_binary, lab, events):
    _goto_and_read(firefox_binary, lab, "load")


@pytest.mark.parametrize("wait_until", ("commit", "domcontentloaded"))
@pytest.mark.parametrize("lab", [(road, "refused") for road in ROADS], indirect=True, ids="-".join)
def test_goto_of_a_site_with_no_https_follows_it_at_every_wait(firefox_binary, lab, events, wait_until):
    _goto_and_read(firefox_binary, lab, wait_until)


@pytest.mark.parametrize("road", ROADS)
def test_goto_of_a_name_the_browser_does_not_upgrade_answers_with_the_http_page(firefox_binary, road, site_doh, trust, tmp_path, events):
    made = _Lab(road, "refused", site_doh, trust, tmp_path, site=UNKNOWN_SUFFIX)
    try:
        _goto_and_read(firefox_binary, made, "load")
    finally:
        made.close()


@pytest.mark.parametrize("lab", [(road, https) for road in ROADS for https in ("refused", "reset")], indirect=True, ids="-".join)
def test_a_click_on_a_link_to_a_site_with_no_https_ends_on_the_http_page(firefox_binary, lab, events):
    with lab.browser(firefox_binary) as browser:
        page = lab.page(browser)
        page.set_content('<a href="http://%s/">go</a>' % SITE)
        page.click("a", timeout=30000)
        assert (page.url, page.title()) == ("http://%s/" % SITE, "plain")
        lab.check_the_upgrade_was_tried()


@pytest.mark.parametrize("lab", [(road, https) for road in ROADS for https in ("refused", "mute", "answers-404")], indirect=True, ids="-".join)
def test_wait_for_url_reload_and_back_follow_the_fall_back(firefox_binary, lab, events):
    url = "http://%s/" % SITE
    with lab.browser(firefox_binary) as browser:
        page = lab.page(browser)
        page.set_content("<title>before</title>")
        page.evaluate("u => { location.href = u }", url)
        page.wait_for_url(url, timeout=30000)
        assert page.title() == "plain"
        response = page.reload(timeout=30000)
        assert response is not None and (response.status, response.url) == (200, url)
        page.goto(url + "two", timeout=30000)
        page.go_back(timeout=30000)
        assert (page.url, page.title()) == (url, "plain")


def _goto_while_the_page_navigates(page, goto_url, away_url, by):
    """``goto(goto_url)`` while the page navigates to ``away_url``, by ``location.href`` or by a click on a link, once goto's own request has left."""
    page.set_content('<a href="%s">go</a>' % away_url)
    away = "location.href = u" if by == "location" else "document.querySelector('a').click()"
    left = []
    # The page leaves only once goto has started its own navigation: the request event is the sign, never a delay.
    page.once("request", lambda request: (left.append(request.url), page.evaluate("u => { %s }" % away, away_url)))
    try:
        return page.goto(goto_url, timeout=30000)
    finally:
        assert left, "goto asked for nothing: the page never navigated, the case says nothing"


@pytest.mark.parametrize("by", ("location", "link"))
@pytest.mark.parametrize("lab", [(road, "mute") for road in ROADS], indirect=True, ids="-".join)
def test_a_navigation_of_the_page_does_not_beat_the_fall_back_of_an_upgraded_goto(firefox_binary, lab, events, by):
    """A load that HTTPS-First upgraded and a navigation of the page cancels falls back to ``http``, and the fall back cancels that navigation: ``goto`` succeeds, as in retail.

    Source, Firefox: ``nsDocShell::InternalLoad`` stops the network of the docshell (``StopInternal(STOP_NETWORK)``, docshell/base/nsDocShell.cpp:8961), which cancels the DocumentChannel of the ``goto`` with
    ``NS_BINDING_ABORTED`` (``SendCancel``, netwerk/ipc/DocumentChannelChild.cpp:498); in the parent ``DoOnStartRequest`` calls ``MaybeHandleLoadErrorWithURIFixup`` (netwerk/ipc/DocumentLoadListener.cpp:3086, 2891-2944);
    ``PotentiallyDowngradeHttpsFirstRequest`` goes back to ``http`` for every error that ``HttpsUpgradeUnrelatedErrorCode`` does not list (dom/security/nsHTTPSOnlyUtils.cpp:805-815), and ``NS_BINDING_ABORTED`` is not listed.
    """
    url = "http://%s/" % SITE
    with lab.browser(firefox_binary) as browser:
        page = lab.page(browser)
        response = _goto_while_the_page_navigates(page, url, url + "elsewhere", by)
        assert response is not None and (response.status, response.url) == (200, url)
        assert (page.url, page.title()) == (url, "plain")


@pytest.mark.parametrize("away", ("elsewhere", "the-http-address"))
@pytest.mark.parametrize("by", ("location", "link"))
@pytest.mark.parametrize("lab", [(road, "mute") for road in ROADS], indirect=True, ids="-".join)
def test_a_navigation_of_the_page_interrupts_a_goto_of_an_https_address(firefox_binary, lab, events, by, away):
    """An ``https`` address the client writes is not upgraded, so it has no fall back: a navigation of the page interrupts the ``goto``, even one to the same address in ``http``.

    The client must not take the page's navigation for the fall back. The page's own ``http`` navigation is upgraded and falls back by itself, and the page ends on it.
    """
    target = "http://%s/" % SITE + ("elsewhere" if away == "elsewhere" else "")
    with lab.browser(firefox_binary) as browser:
        page = lab.page(browser)
        with pytest.raises(Error, match="NS_BINDING_ABORTED|interrupted"):
            _goto_while_the_page_navigates(page, "https://%s/" % SITE, target, by)
        page.wait_for_url(target, timeout=30000)
        assert page.title() == "plain"


@pytest.mark.parametrize("rep", range(60))
@pytest.mark.parametrize("lab", [("proxy", "reset")], indirect=True, ids="-".join)
def test_f316_repeat(firefox_binary, lab, site_doh, events, rep, tmp_path, monkeypatch):
    monkeypatch.setenv("MOZ_LOG", "timestamp,sync,nsHostResolver:4,nsSocketTransport:5")
    monkeypatch.setenv("MOZ_LOG_FILE", str(tmp_path / "moz"))
    started = time.perf_counter()
    try:
        _goto_and_read(firefox_binary, lab, "load")
    except BaseException as failure:
        _f316("REP %d RED %s" % (rep, str(failure)[:300]))
        _f316("connect heads %r" % [(e, h, p) for e, h, p in lab.proxy.connect_events if h != "192.0.2.53"])
        _f316("seen %r" % [(t.host, t.port, t.status) for t in lab.proxy.seen])
        _f316("doh queries %r" % [(q.name, q.qtype) for q in site_doh.queries])
        _f316("doh sent %r" % [(n, t, o, round(at - started, 4)) for n, t, o, at in site_doh.sent])
        _f316("events %r" % [(round(t - events[0][0], 3), k, n, w) for t, k, n, w in events])
        for f in sorted(tmp_path.glob("moz*")):
            for line in f.read_text(errors="replace").splitlines():
                if re.search(r"page-a|OnSocketDetached|ErrorAccordingToNSPR|RecoverFromError", line):
                    _f316("moz %s %s" % (f.name, line[:260]))
        raise
    _f316("REP %d ok" % rep)
