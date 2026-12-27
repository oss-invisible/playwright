"""What Firefox asks for a page of a context is written on the wire as retail Firefox writes it: the page and an image of it, its icon,
and the picture Firefox takes of a visited page. A context that is offline sends none of it.

Retail Firefox and then ours load the same page of a site on this host, each behind a SOCKS5 proxy of its own, so what the server
hears is what each browser wrote. The page of ours is in a context with a user agent and a language of its own. Both browsers are then
asked, from their own scope, for the picture of the page (``BackgroundPageThumbs``, what the new tab does some minutes after a visit).
The method and the names and order of the header lines of each request of ours are those of retail, and so is every value but the two
that are each browser's own: the user agent and the language, which in ours are the context's, on a request that leaves by the context's
proxy. Then the context goes offline: the page changes its icon and asks for a file, a picture is asked for, and the server hears nothing;
online again, the same road carries a request.

The document, its image and its icon are the control. Seen on firefox-79 (run 52143377941): those three are already as they must be; the
document of the picture and its image went direct, with the browser's user agent and language, and left a context that was offline.
"""
from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler

import pytest

import _dualstack_cells as cells
import _marionette
import _proxy_lab as lab_of
import _retail_reference as retail
from _servers import LocalServer
from _socks_servers import EXIT, Gateway
from _stock_twin import Chrome
from _waits import wait_until

pytestmark = pytest.mark.e2e

SITE = "127.0.1.1"
# The loopback address each browser's proxy leaves from: the server tells by it which road a request took.
ROADS = {"retail": "127.7.0.4", "ours": "127.7.0.2"}
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfTheContext"
LOCALE = "fr-FR"
# What a browser needs to send a loopback address to its proxy, and the retail value of a pref that, written true, stops every picture.
PREFS = {
    "network.proxy.allow_hijacking_localhost": True,
    "network.proxy.no_proxies_on": "",
    "browser.pagethumbnails.capturing_disabled": False,
}
PICTURE_JS = """
const { BackgroundPageThumbs } = ChromeUtils.importESModule("resource://gre/modules/BackgroundPageThumbs.sys.mjs");
BackgroundPageThumbs.capture(arguments[0]);
return JSON.stringify(true);
"""
# The pictures still waiting or being taken.
PICTURES_JS = """
const { BackgroundPageThumbs } = ChromeUtils.importESModule("resource://gre/modules/BackgroundPageThumbs.sys.mjs");
return JSON.stringify((BackgroundPageThumbs._captureQueue || []).length);
"""
# The page starts the load of the document itself, so that it is a navigation of the content in both browsers.
START = b"<!doctype html><title>start</title><script>onload = () => setTimeout(() => location.assign('/doc'))</script>"
# The image is hidden on purpose. Firefox raises the priority of an image when the frame of the image is built (imgRequest::BoostPriority),
# which races with the request leaving, so retail itself writes a shown one as u=4 or as u=5 (ten visits, run 52142738789: five and five
# on Windows, eight and two on Linux). A hidden one has no frame: u=5 in ten visits of ten, in both.
DOC = b'<!doctype html><title>doc</title><link rel="icon" href="/icon.png"><img hidden src="/sub.png">'
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201a5f645400000000049454e44ae426082")
# What each request is called in a finding, and its path: of the visit, and of the picture asked for after it.
VISITED = {"document": "/doc", "image of the page": "/sub.png", "icon": "/icon.png"}
PICTURED = {"document of the picture": "/doc", "image of the picture": "/sub.png"}
# A window in which nothing more must go out from a context that is offline.
QUIET_MS = 15_000


class _Site:
    """``heard``: ``(source address, method, path, [(name, value), ...])`` of every request, in order."""

    def __init__(self) -> None:
        self.heard = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                site.heard.append((self.client_address[0], self.command, self.path, list(self.headers.items())))
                if self.path in ("/start", "/doc"):
                    body, kind = (START if self.path == "/start" else DOC), "text/html"
                elif self.path.split("?")[0].endswith(".png"):
                    body, kind = PNG, "image/png"
                else:
                    body, kind = b"heard", "text/plain"
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass  # The browser let go of the request.

        self._server = LocalServer((SITE, 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def url(self, path: str) -> str:
        return "http://%s:%d%s" % (SITE, self._server.server_address[1], path)

    def paths(self, since: int) -> set:
        return {path for _source, _method, path, _headers in self.heard[since:]}

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def _visit_and_picture(site: _Site, goto, script, pause) -> dict:
    """``{kind: [requests]}`` of one browser: it loads the page, and then a picture of it is asked for."""
    began = len(site.heard)
    goto(site.url("/start"))
    wait_until(lambda: site.paths(began) >= set(VISITED.values()), 60, pause)
    mark = len(site.heard)
    made = {kind: [request for request in site.heard[began:mark] if request[2] == path] for kind, path in VISITED.items()}
    # A picture of ours is taken for the context the history names for the address, and the history is written after the load:
    # asked before that, no picture is taken, so it is asked again.
    for _ in range(6):
        script(PICTURE_JS, (site.url("/doc"),))
        if wait_until(lambda: "/doc" in site.paths(mark), 10, pause):
            break
    wait_until(lambda: script(PICTURES_JS) == 0, 90, pause)
    made.update({kind: [request for request in site.heard[mark:] if request[2] == path] for kind, path in PICTURED.items()})
    return made


def _as_written(method: str, headers: list) -> tuple:
    """The method and the header lines, with the value of each browser's own two (user agent, language) left out; names and order stay."""
    return method, [(name, "(own)" if name.lower() in ("user-agent", "accept-language") else value) for name, value in headers]


def _findings(ours: dict, reference: dict) -> list:
    """What in the requests of ours is not as the context declares or as retail writes it, each finding once."""
    found = []
    for kind, requests in reference.items():
        if not requests:
            if ours[kind]:
                found.append("%s: ours asked for it and retail did not: %r" % (kind, ours[kind]))
            continue
        _source, method, _path, headers = requests[0]
        model = _as_written(method, headers)
        if not ours[kind]:
            found.append("%s: ours never asked for it" % kind)
        for source, our_method, _our_path, our_headers in ours[kind]:
            said = {name.lower(): value for name, value in our_headers}
            if source != ROADS["ours"]:
                found.append("%s: not by the context's proxy, from %s" % (kind, source))
            agent, language = said.get("user-agent"), said.get("accept-language", "").split(",")[0]
            if (agent, language) != (AGENT, LOCALE):
                found.append("%s: not the context's user agent and language: %r, %r" % (kind, agent, language))
            if _as_written(our_method, our_headers) != model:
                found.append("%s: not written as retail writes it:\n    ours   %r\n    retail %r"
                             % (kind, _as_written(our_method, our_headers), model))
    return list(dict.fromkeys(found))


def _gateway(name: str) -> Gateway:
    return Gateway(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT, exit_host=ROADS[name], tcp_from_exit=True)


def _of_retail(site: _Site) -> dict:
    with _gateway("retail") as road:
        prefs = dict(lab_of.RETAIL_PREFS, **cells.retail_road_prefs({"kind": "socks5", "host": "127.0.0.1", "port": road.port}))
        with retail.RetailSession(retail.retail_executable(), 1.0, dict(prefs, **PREFS)) as session:
            def goto(url):
                session.call("content", "WebDriver:Navigate", {"url": url})

            made = _visit_and_picture(site, goto, retail.RetailChrome(session).script, lambda: time.sleep(0.1))
    missing = [kind for kind in [*VISITED, "document of the picture"] if not made[kind]]
    assert not missing, "MISSING REFERENCE, no finding about ours: retail never asked for %s: %r" % (missing, site.heard)
    sources = {source for requests in made.values() for source, _method, _path, _headers in requests}
    assert sources == {ROADS["retail"]}, "MISSING REFERENCE, no finding about ours: retail did not go by its proxy: %s" % sources
    return made


def test_what_is_asked_for_a_page_of_a_context_is_the_context_s_and_written_as_retail(firefox_binary, monkeypatch):
    from invisible_playwright import InvisiblePlaywright

    site = _Site()
    try:
        reference = _of_retail(site)
        monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
        with _gateway("ours") as road, InvisiblePlaywright(
                seed=5151, binary_path=firefox_binary, headless=True, humanize=False, timezone="UTC",
                **_marionette.launch(PREFS)) as browser:
            context = browser.new_context(user_agent=AGENT, locale=LOCALE, proxy=road.proxy)
            page = context.new_page()
            chrome = Chrome(page)
            try:
                def pause():
                    page.wait_for_timeout(100)

                ours = _visit_and_picture(site, page.goto, chrome.script, pause)
                for name, made in (("retail", reference), ("ours", ours)):
                    for kind, requests in made.items():
                        print(name, kind, requests)
                found = _findings(ours, reference)

                context.set_offline(True)
                mark = len(site.heard)
                fetched = page.evaluate("""() => {
                    document.querySelector('link').href = '/icon.png?offline';
                    return fetch('/offline').then(() => 'answered', () => 'refused');
                }""")
                chrome.script(PICTURE_JS, (site.url("/doc"),))
                page.wait_for_timeout(QUIET_MS)
                left = site.heard[mark:]
                if left or fetched != "refused":
                    found.append("offline: the fetch of the page was %s and the server heard %r"
                                 % (fetched, [(source, path) for source, _method, path, _headers in left]))
                context.set_offline(False)
                mark = len(site.heard)
                page.evaluate("() => fetch('/online').then(response => response.text())")
                assert (ROADS["ours"], "/online") in [(source, path) for source, _method, path, _headers in site.heard[mark:]], \
                    "the control: the road of the context carries nothing after the offline window: %r" % site.heard[mark:]
            finally:
                chrome.close()
        assert not found, "\n".join(found)
    finally:
        site.close()
