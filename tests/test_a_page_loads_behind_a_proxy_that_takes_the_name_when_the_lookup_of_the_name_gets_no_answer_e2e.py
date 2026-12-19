"""E2E: behind a proxy that takes the NAME of a site, a page loads when the browser's own lookup of that name gets no answer, as it does on retail Firefox behind the same proxy.

The class the double models: a class seen on a closed-world gate of a downstream pipeline, every name tunnelled to one page server, the host of the DNS-over-HTTPS provider left without an answer.

The environment. A provider whose endpoint carries names only and is closed to the rest of the protocol (``NameTunnelProxy`` of ``_dualstack_proxies``):

* it takes a CONNECT whose destination is a NAME and tunnels it, whatever the name and the port, to a server of the lab; the lab has no resolver, so a name that only the proxy knows loads there;
* it refuses a CONNECT to an IPv4 or IPv6 address, UDP ASSOCIATE, BIND and any other command (SOCKS5: reply 7 with address type 1 and 0.0.0.0:0; HTTP: 403 for an address, 405 for a method);
* the host of a DNS-over-HTTPS provider is a name like another to it: its CONNECT ends at a server that does not speak TLS, so a browser that asks that provider for the address of the site through the proxy gets no answer.

The page is ``a-name-only-the-proxy-knows.example``: a name that no resolver knows. A page that loads has the status 200, a marker in its text, and its style sheet, its script and its image served. Retail Firefox sends
the name to the proxy and loads it; it does no lookup of its own behind a proxy that takes the name. A browser that looks the name up first, with its own DNS-over-HTTPS client through the proxy, and fails the page when that lookup
gets no answer, never sends the name, and the page is not loaded.

The cells. Each runs retail Firefox 159 first, then ours, behind a proxy of its own of the same class, on the same servers of the lab:

* SOCKS5, a page of ``http`` on port 80: ours is launched as the product launches it, with the proxy and its username and password given and no zone and no language, and the core measures the road and discovers the exit through the
  proxy: its echo questions go to the proxy by name and end at the echoes of the lab (``EchoServer`` of ``_dualstack_services``: HTTPS under an authority of the lab that the core is given, the answer a public address of the lab's
  GeoIP database), its UDP and its address tunnels end at the refusals above; the proxy offers only the method 2 (username and password) to ours and accepts any login;
* HTTP, a page of ``https`` on port 443 (a request of ``http`` through an HTTP proxy is not held by the engine, so only a tunnel reaches the code that holds the connection while the name is looked up): the proxy answers 407 to a
  CONNECT that has no Basic credentials and accepts any; the name of the page ends at a TLS server whose certificate the lab's authority signed, and both browsers start on a profile that trusts that authority. The echo names
  of the core end at the echoes of the lab, as in the SOCKS5 cell; every other name ends at a server that does not speak TLS.

Retail Firefox is given no credentials: it has no preference for them (``nsSOCKSIOLayer.cpp``, ``WriteV5AuthRequest``, offers the method 0 only without a username, and a proxy password is asked in a dialog), so the retail
arm runs behind a proxy of the same class that does not demand them. The credentials are no part of what the cell is about, and ours is given them and uses them.

The verdict is the outcome. The control comes first: retail loads the page, or the lab is broken (``BrokenControl``, no finding about ours). Then ours must load it too, its exit must have been discovered through the proxy (the proxy tunnelled
an echo name and the echo of the lab was asked), the proxy must have been sent the name of the page, and the only credentials the proxy was given must be the ones ours was given.
"""
from __future__ import annotations

import contextlib
import os
import ssl
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Iterator, List, Optional, Sequence, Tuple
from unittest import mock

import pytest

import _dualstack_cells as cells
import _dualstack_proxies as dsp
import _dualstack_services as services
import _lab_egress
import _lab_pki
import _retail_reference as retail
from _proxy_lab import RETAIL_PREFS
from _session_end import EndingPlaywright
from _stock_twin import BrokenControl
from invisible_playwright.sync_api import TimeoutError as PlaywrightTimeout

pytestmark = pytest.mark.e2e

#: A name that no resolver knows: only the proxy takes it.
HOST = "a-name-only-the-proxy-knows.example"
#: The text of the page, and what the cell looks for in it.
MARKER = "the-page-behind-the-proxy-was-served"
#: The login ours is given. The proxy accepts any, and the cell asks that these are the only ones it was given.
USER, PASSWORD = "a-user-of-the-proxy", "a-password-of-the-proxy"
#: What a page that loaded has fetched: the page, its script, its image and its style sheet.
FILES = ["/", "/app.js", "/pixel.png", "/style.css"]
#: What the page says of itself, read the same way in both browsers: the status of its response, its text, and whether its script ran.
READ = "({status: performance.getEntriesByType('navigation')[0].responseStatus, text: document.body.innerText, script: document.documentElement.getAttribute('data-ran') === '1'})"
#: The guard of a navigation of ours, in milliseconds: an anti-block guard and nothing else. A navigation that does not end within it is the declared red ``NavigationBlocked``, never an outcome of the comparison.
NAVIGATION_GUARD_MS = 60000


class NavigationBlocked(AssertionError):
    """BLOCKED: the navigation of ours did not end within its guard (``NAVIGATION_GUARD_MS``). The test is red under this name, and what the browser would have read is not an outcome of the cell."""


def _read(sites: Sequence[dsp.PageSite], go: Callable[[], Any], evaluate: Callable[[str], Any]) -> Dict[str, Any]:
    """What a browser made of the page: ``error`` (its words, None when the navigation ended), ``status``, ``text`` and ``script`` as the page reads them, and ``files``, what the sites of the lab served for the name of the page since
    this call began."""
    marks = [len(site.requests) for site in sites]
    error: Optional[str] = None
    reading: Dict[str, Any] = {}
    try:
        go()
        reading = evaluate(READ) or {}
    except NavigationBlocked:      # the guard ended the wait: the declared red, never the words of a browser
        raise
    except Exception as failure:      # the words of a browser that could not load the page are the outcome
        text = str(failure).strip()
        error = "%s: %s" % (type(failure).__name__, text.splitlines()[0] if text else "")
    files = sorted({r["path"] for site, mark in zip(sites, marks) for r in site.requests[mark:] if r["host"].split(":")[0] == HOST})
    return {"error": error, "status": reading.get("status"), "text": reading.get("text"), "script": reading.get("script"), "files": files}


def _loaded(arm: Dict[str, Any]) -> bool:
    return arm["error"] is None and arm["status"] == 200 and MARKER in (arm["text"] or "") and arm["script"] is True and set(FILES) <= set(arm["files"])


def _said(arm: Dict[str, Any]) -> str:
    if arm["error"] is not None:
        return "no page, the browser said %r (the sites served %s for the name)" % (arm["error"], arm["files"])
    return "status %s, marker %s, script %s, the sites served %s" % (arm["status"], "found" if MARKER in (arm["text"] or "") else "not found", arm["script"], arm["files"])


@contextlib.contextmanager
def _proxy(kind: str, route: Callable[[str, int], Tuple[str, int]], demand_credentials: bool) -> Iterator[dsp.NameTunnelProxy]:
    proxy = dsp.NameTunnelProxy(dsp.ProxyConfig(name="a-proxy-that-carries-names", kind=kind, host="127.0.0.1", udp=dsp.UDP_NONE), route, demand_credentials)
    proxy.start()
    try:
        yield proxy
    finally:
        proxy.stop()


class Echoes:
    """The echoes of the lab as a launch of ours meets them: ``hosts`` (the names the core asks where it leaves from), ``port`` (where they listen, on loopback), ``bundle`` (the authority the core is given to trust them),
    ``records`` (one dict for each question an echo answered) and ``failures`` (a connection an echo could not serve: a client that refused its certificate)."""

    def __init__(self, hosts: FrozenSet[str], bundle: Path) -> None:
        self.hosts, self.bundle = hosts, bundle
        self.port = 0
        self.records: List[Dict[str, Any]] = []
        self.failures: List[str] = []


@contextlib.contextmanager
def _echoes(directory: Path) -> Iterator[Echoes]:
    """The service the dual-stack lab runs for the question of the exit (``EchoServer``), on loopback: HTTPS for every echo host the installed core asks (``echo_hosts``), under an authority of the lab, and the answer is the
    public address every direct launch of the tests declares (``_lab_egress.LAB_EGRESS_IP``), which the lab's GeoIP database maps to New York and en-US. The proxy of a cell ends the CONNECT of an echo name here."""
    hosts, _literals = services.echo_hosts()
    authority = services.LabAuthority(directory / "echo-authority")
    certificate, key = authority.issue("echoes", sorted(hosts), [])
    found = Echoes(frozenset(hosts), authority.bundle)
    server = services.EchoServer(services.open_sockets(("127.0.0.1",), ("tcp",), 0), certificate, key, found.records.append,
                                 lambda service, failure: found.failures.append("%s: %s: %s" % (service, type(failure).__name__, failure)), services.parse_declared_exits(_lab_egress.LAB_EGRESS_IP))
    found.port = server.port
    server.start()
    try:
        yield found
    finally:
        server.stop()


@contextlib.contextmanager
def _retail_page(prefs: Dict[str, Any], trust_model: Optional[Path]) -> Iterator[Tuple[Callable[[str], Any], Callable[[str], Any]]]:
    """Retail Firefox 159 given the proxy by its preferences, as a user's settings write them: ``(goto, evaluate)``."""
    given = dict(RETAIL_PREFS, **prefs)
    with cells.CellRetailSession(retail.retail_executable(), given, {}, trust_model=trust_model, marionette_recommended=True) as session:
        driver = retail.RetailDriver(session)
        yield driver.goto, driver.eval


@contextlib.contextmanager
def _ours_page(proxy: Dict[str, str], trust_model: Optional[Path], directory: Path, echoes: Echoes) -> Iterator[Tuple[Callable[[str], Any], Callable[[str], Any]]]:
    """Ours launched as the product launches it, with the proxy given to the core and the road and the exit measured through it: ``(goto, evaluate)``. No zone and no language are given: the core asks where it leaves from
    through the proxy, and the authority of the echoes is the one it is given for that question (``REQUESTS_CA_BUNDLE``, as the dual-stack lab gives it), for the length of the session."""
    profile = cells.copy_trust_model(trust_model, directory / "profile-ours") if trust_model is not None else None
    session = EndingPlaywright(42, headless=True, proxy=proxy, humanize=False, show_cursor=False,
                               binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=profile)
    with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(echoes.bundle)}), session as launched:
        # a persistent launch (a profile that trusts the lab CA) gives back its default context: the pages are made by the browser that owns it, whose defaults the session patches; a launch with no profile gives back the browser, patched already
        root = launched
        if profile is not None:
            root = launched.browser
            session._patch_new_context_defaults(root)
        page = root.new_page(ignore_https_errors=True)

        def goto(url: str) -> None:
            try:
                page.goto(url, wait_until="load", timeout=NAVIGATION_GUARD_MS)
            except PlaywrightTimeout as expired:      # the only error of this goto that is the guard: any other is what the browser made of the navigation
                raise NavigationBlocked("BLOCKED, no outcome of the comparison: the navigation of ours to %s did not end within the guard of %d ms (NAVIGATION_GUARD_MS, an anti-block guard): %s"
                                        % (url, NAVIGATION_GUARD_MS, str(expired).strip().splitlines()[0] if str(expired).strip() else "no words")) from expired

        yield goto, (lambda expression: page.evaluate("() => (%s)" % expression))


def _judge(road: str, retail_arm: Dict[str, Any], ours_arm: Dict[str, Any], proxy: dsp.NameTunnelProxy, echoes: Echoes) -> None:
    """The control, then the four assertions of the cell."""
    if not _loaded(retail_arm):
        raise BrokenControl("BROKEN CONTROL, no finding about ours, lab failure: retail Firefox 159 behind the %s proxy that takes the name does not load %s: %s" % (road, HOST, _said(retail_arm)))
    carried = proxy.names_carried()
    assert _loaded(ours_arm), ("ours behind the %s proxy that takes the name does not load the page as retail Firefox 159 behind the same proxy does: retail: %s; ours: %s; the proxy tunnelled the names %s and was refused "
                               "or closed the rest (records: %s)" % (road, _said(retail_arm), _said(ours_arm), carried, [(r.get("command"), r.get("target_kind"), r.get("target"), r.get("port"), r.get("outcome")) for r in proxy.records if r.get("command")]))
    discovered = sorted(set(carried) & echoes.hosts)
    assert discovered and echoes.records, ("ours behind the %s proxy that takes the name did not discover its exit through the proxy: the proxy tunnelled the names %s, of which the echo names of the core are %s, and the echoes of the lab "
                                           "answered %d question(s) (connections they could not serve: %s)" % (road, carried, discovered, len(echoes.records), echoes.failures))
    assert HOST in carried, "ours loaded the page behind the %s proxy but the proxy was never sent the name %s: it tunnelled %s" % (road, HOST, carried)
    assert set(proxy.credentials) == {(USER, PASSWORD)}, ("the logins the %s proxy accepted from ours are not only the login ours was given: %d login(s), %d distinct, the given one among them: %s"
                                                          % (road, len(proxy.credentials), len(set(proxy.credentials)), (USER, PASSWORD) in proxy.credentials))


def test_behind_a_socks5_proxy_that_takes_the_name_the_page_loads_when_the_lookup_of_the_name_gets_no_answer(tmp_path: Path) -> None:
    """The page ``http://a-name-only-the-proxy-knows.example/`` behind the SOCKS5 proxy that carries names only: retail Firefox 159 loads it, and so must ours, whose own lookup of the name goes to a DNS-over-HTTPS host whose
    CONNECT ends at a server that does not answer. Ours is given the username and password and the proxy offers it the method 2 only; retail runs behind a proxy of the same class that offers it the method 0."""
    site = dsp.PageSite(MARKER)
    try:
        with _echoes(tmp_path) as echoes:
            def route(name: str, port: int) -> Tuple[str, int]:
                return "127.0.0.1", echoes.port if name in echoes.hosts else site.port

            url = "http://%s/" % HOST
            with _proxy(dsp.SOCKS5, route, demand_credentials=False) as reference:
                prefs = {"network.proxy.type": 1, "network.proxy.socks": "127.0.0.1", "network.proxy.socks_port": reference.port, "network.proxy.socks_version": 5}
                with _retail_page(prefs, None) as (goto, evaluate):
                    retail_arm = _read([site], lambda: goto(url), evaluate)
            with _proxy(dsp.SOCKS5, route, demand_credentials=True) as proxy:
                with _ours_page({"server": "socks5://127.0.0.1:%d" % proxy.port, "username": USER, "password": PASSWORD}, None, tmp_path, echoes) as (goto, evaluate):
                    ours_arm = _read([site], lambda: goto(url), evaluate)
            _judge("socks5", retail_arm, ours_arm, proxy, echoes)
    finally:
        site.close()


def test_behind_an_http_proxy_that_takes_the_name_the_page_loads_when_the_lookup_of_the_name_gets_no_answer(tmp_path: Path) -> None:
    """The page ``https://a-name-only-the-proxy-knows.example/`` behind the HTTP proxy that carries names only and asks Basic credentials: retail Firefox 159 loads it, and so must ours, whose own lookup of the name goes to a
    DNS-over-HTTPS host whose CONNECT ends at a server that does not speak TLS. The name of the page ends at a TLS server with a certificate of the lab's authority, which both browsers' profiles trust; every other name ends
    at a server of plain HTTP. Ours is given the username and password; retail runs behind a proxy of the same class that does not demand them."""
    authority = _lab_pki.LabCa(tmp_path, "a CA of the lab")
    certificate, key = authority.leaf("page", [HOST], [], None)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(certificate), str(key))
    trust_model = cells.prepare_trust_model(retail.retail_executable(), str(authority.ca_pem), tmp_path / "trust-model")
    page_site, other_site = dsp.PageSite(MARKER, context), dsp.PageSite(MARKER)
    try:
        with _echoes(tmp_path) as echoes:
            def route(name: str, port: int) -> Tuple[str, int]:
                if name in echoes.hosts:
                    return "127.0.0.1", echoes.port
                return "127.0.0.1", page_site.port if name == HOST else other_site.port

            url = "https://%s/" % HOST
            with _proxy(dsp.HTTP, route, demand_credentials=False) as reference:
                prefs = {"network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": reference.port, "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": reference.port}
                with _retail_page(prefs, trust_model) as (goto, evaluate):
                    retail_arm = _read([page_site, other_site], lambda: goto(url), evaluate)
            with _proxy(dsp.HTTP, route, demand_credentials=True) as proxy:
                with _ours_page({"server": "http://127.0.0.1:%d" % proxy.port, "username": USER, "password": PASSWORD}, trust_model, tmp_path, echoes) as (goto, evaluate):
                    ours_arm = _read([page_site, other_site], lambda: goto(url), evaluate)
            _judge("http", retail_arm, ours_arm, proxy, echoes)
    finally:
        page_site.close()
        other_site.close()
