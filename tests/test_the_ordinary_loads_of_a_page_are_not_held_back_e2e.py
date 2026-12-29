"""The loads a page of a context makes are on the road of that context, and none of them is held back for its context.

Juggler's proxy filter keeps off the network a request whose principals or BrowsingContext name another context than the one of its
channel, and writes one line (``juggler/NetworkObserver.js``); ``tests/conftest.py`` fails a test whose browser wrote it, and a load
that was kept off the network never reaches its server. Two contexts of one browser, each with a user agent, a language and a SOCKS5
proxy of its own, both made before the first visit and visited in turn, make the loads a page can make: popups with and without an
opener, navigations, a page restored from the back-forward cache, a service worker, downloads, ``blob:`` and ``data:`` documents,
sandboxed frames, navigations that change process, what a page sends as it goes away, sockets, a shared worker that outlives the page
that started it, hints and the subresources of a document. Each proxy leaves from a loopback address of its own, so the server of a
context tells which road a request took: every request it gets comes from that road, with the user agent of the context.

A case also asserts that its loads arrived, so that a load that did not happen cannot pass for a load that was not held back.
"""
from __future__ import annotations

import base64
import hashlib
import threading
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

import pytest

from _bfcache_evidence import (HOST_HELD_STILL, decide_outcome, leave_by_its_own_navigation, read_after_go_back, record_protocol_events,
                               wait_cacheable)
from _servers import LocalServer
from _socks_servers import EXIT, Gateway
from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e

AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfTheContext"
OTHER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0 OfAnotherContext"
# The name of a side, the loopback address its proxy leaves from, the user agent and the language it declares.
SIDES = (("first", "127.7.0.2", AGENT, "de-DE"), ("second", "127.7.0.3", OTHER, "fr-FR"))
# Loopback goes through the proxy of a context too: the servers of the test are on it. The other names hold the back-forward cache still.
PREFS = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **HOST_HELD_STILL}

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201a5f645400000000049454e44ae426082")

# %PORT% is the port of the server of the side that asks. The page of a case says it is done with window.done.
PAGES = {
    "/openers": """<!doctype html><title>openers</title>
<button id=with onclick="window.open('/popup?in=with')">with</button>
<button id=without onclick="window.open('/popup?in=without', '_blank', 'noopener')">without</button>
<a id=link target=_blank href="/popup?in=link">link</a>
<a id=kept target=_blank rel=opener href="/popup?in=kept">kept</a>
<button id=away onclick="window.open('http://localhost:%PORT%/popup?in=away')">away</button>""",
    "/popup": """<!doctype html><title>popup</title><script>
const name = new URLSearchParams(location.search).get('in');
new Image().src = '/from-popup-' + name + '.png';
fetch('/from-popup-' + name).then(() => { window.done = true; });
</script>""",
    "/plain": """<!doctype html><title>plain</title><link rel=stylesheet href=/style.css>
<img src=/from-plain.png><script src=/script.js></script>""",
    "/history-first": """<!doctype html><title>first</title><script>window.__shown = [];
addEventListener('pageshow', (e) => { window.__shown.push(e.persisted); if (e.persisted) fetch('/after-restore'); });</script><p>kept""",
    "/history-second": "<!doctype html><title>second</title><p>other",
    "/sw-page": """<!doctype html><title>service worker</title><script>
(async () => {
  const controlled = () => new Promise((ok) => navigator.serviceWorker.addEventListener('controllerchange', ok, {once: true}));
  const first = controlled();
  await navigator.serviceWorker.register('/sw.js');
  await first;
  await fetch('/through-sw/fetch');
  const registration = await navigator.serviceWorker.getRegistration();
  const next = controlled();
  await registration.update();
  await next;
  await fetch('/through-sw/after-update');
  window.done = true;
})();
</script>""",
    "/through-sw/page": "<!doctype html><title>through</title><img src=/through-sw/image.png>",
    "/downloads": """<!doctype html><title>downloads</title>
<a id=attribute href=/file-attribute.bin download>attribute</a>
<a id=disposition href=/file-disposition.bin>disposition</a>""",
    "/blob": """<!doctype html><title>blob</title><button id=open>open</button><script>
new Worker(URL.createObjectURL(new Blob(["fetch(location.origin + '/from-blob-worker')"])));
document.getElementById('open').onclick = () => {
  const made = "<!doctype html><scr" + "ipt>fetch(location.origin + '/from-blob-page').then(() => { window.done = true; })</scr" + "ipt>";
  window.open(URL.createObjectURL(new Blob([made], {type: 'text/html'})));
};
</script>""",
    "/data": """<!doctype html><title>data</title>
<iframe src="data:text/html,<img src='http://127.0.0.1:%PORT%/from-data-frame.png'>"></iframe>
<script>new Worker('data:text/javascript,fetch("http://127.0.0.1:%PORT%/from-data-worker",{mode:"no-cors"})');</script>""",
    "/sandbox": """<!doctype html><title>sandbox</title>
<iframe sandbox=allow-scripts src=/sandboxed></iframe>
<iframe sandbox=allow-scripts srcdoc="<img src='http://127.0.0.1:%PORT%/from-srcdoc.png'>"></iframe>
<iframe sandbox src="http://localhost:%PORT%/sandboxed-away"></iframe>""",
    "/sandboxed": """<!doctype html><img src=/from-sandbox.png>
<script>fetch('http://127.0.0.1:%PORT%/from-sandbox-fetch', {mode: 'no-cors'})</script>""",
    "/sandboxed-away": "<!doctype html><img src=/from-sandbox-away.png>",
    "/switch": """<!doctype html><title>switch</title><a id=away href="http://localhost:%PORT%/switch">away</a>
<iframe src="http://localhost:%PORT%/inside"></iframe>
<script>fetch('/from-switch');</script>""",
    "/inside": "<!doctype html><script>fetch('/from-inside')</script>",
    "/coop": "<!doctype html><title>coop</title><script>fetch('/from-coop').then(() => { window.done = true; });</script>",
    "/leaving": """<!doctype html><title>leaving</title><a id=next href=/left>next</a><script>
const tag = new URLSearchParams(location.search).get('tag');
addEventListener('pagehide', () => {
  navigator.sendBeacon('/beacon-' + tag, 'x');
  fetch('/keepalive-' + tag, {method: 'POST', body: 'x', keepalive: true});
});
window.done = true;
</script>""",
    "/left": "<!doctype html><title>left</title>",
    "/sockets": """<!doctype html><title>sockets</title><script>
const open = (url) => new Promise((ok, no) => { const s = new WebSocket(url); s.onopen = () => { s.close(); ok(); }; s.onerror = no; });
(async () => {
  await open('ws://127.0.0.1:%PORT%/socket-window');
  await open('ws://localhost:%PORT%/socket-away');
  await new Promise((ok) => { new Worker('/socket-worker.js').onmessage = ok; });
  await new Promise((ok) => { new SharedWorker('/socket-shared.js').port.onmessage = ok; });
  window.done = true;
})();
</script>""",
    "/talk": """<!doctype html><title>talk</title><script>
const talker = new SharedWorker('/talker.js');
const ask = (name) => new Promise((ok) => { talker.port.onmessage = ok; talker.port.postMessage(name); });
ask(new URLSearchParams(location.search).get('name')).then(() => { window.done = true; });
</script>""",
    "/hints": """<!doctype html><title>hints</title>
<link rel=preconnect href="http://localhost:%PORT%"><link rel=dns-prefetch href="//localhost">
<link rel=prefetch href=/prefetched><link rel=preload as=script href=/preloaded.js>
<link rel=modulepreload href=/module.mjs><link rel=icon href=/icon.png><link rel=manifest href=/site.webmanifest>
<script src=/preloaded.js></script><script type=module src=/module.mjs></script>
<script>addEventListener('load', () => { window.done = true; });</script>""",
    "/others": """<!doctype html><title>others</title>
<style>@font-face { font-family: lab; src: url('/font.woff2'); } body { font-family: lab; background-image: url('/background.png'); }</style>
<p>text</p><audio src=/sound.wav preload=auto></audio>
<form id=form method=post action=/posted><input type=hidden name=a value=1></form>
<script>
(async () => {
  await import('/imported.mjs');
  await new Promise((ok) => { const s = new EventSource('/events'); s.onmessage = () => { s.close(); ok(); }; });
  await fetch('/redirect');
  window.done = true;
})();
</script>""",
    "/posted": "<!doctype html><title>posted</title>",
    "/refresh": "<!doctype html><meta http-equiv=refresh content=\"0; url=/refreshed\">",
    "/refreshed": "<!doctype html><title>refreshed</title>",
    "/route": "<!doctype html><title>route</title>",
}

SCRIPTS = {
    "/script.js": "window.loaded = 1;",
    "/preloaded.js": "window.preloaded = 1;",
    "/module.mjs": "window.module = 1;",
    "/imported.mjs": "export const imported = 1;",
    "/socket-worker.js": """const s = new WebSocket('ws://' + location.host + '/socket-worker');
s.onopen = () => { s.close(); postMessage(1); };""",
    "/socket-shared.js": """onconnect = (e) => {
  const s = new WebSocket('ws://' + location.host + '/socket-shared');
  s.onopen = () => { s.close(); e.ports[0].postMessage(1); };
};""",
    "/talker.js": """onconnect = (e) => {
  e.ports[0].onmessage = async (m) => { await fetch('/from-talker-' + m.data); e.ports[0].postMessage(1); };
};""",
}

# %VERSION% changes on the second time the script is asked, so update() installs a new service worker.
SERVICE_WORKER = """const VERSION = %VERSION%;
addEventListener('install', (e) => e.waitUntil(fetch('/from-install-' + VERSION).then(() => self.skipWaiting())));
addEventListener('activate', (e) => e.waitUntil((async () => {
  await self.registration.navigationPreload.enable();
  await self.clients.claim();
})()));
addEventListener('fetch', (e) => {
  if (!new URL(e.request.url).pathname.startsWith('/through-sw')) return;
  e.respondWith((async () => (await e.preloadResponse) || fetch(e.request))());
});
"""


class Side:
    """One context of the browser and the server only it visits: what arrives there is what that context sent."""

    def __init__(self, name: str, road: str, agent: str, locale: str) -> None:
        self.name, self.road, self.agent, self.locale = name, road, agent, locale
        self.context = None
        self.seen = []
        side = self
        versions = [0]

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

            def log_message(self, *args):
                pass

            def do_GET(self):
                self._answer()

            def do_POST(self):
                self._answer()

            def _answer(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                parts = urlsplit(self.path)
                path = parts.path
                side.seen.append((path, self.headers.get_all("User-Agent"), self.client_address[0]))
                key = self.headers.get("Sec-WebSocket-Key")
                if key:
                    accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
                    self.wfile.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                                     b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")
                    self.rfile.read(1)
                    self.close_connection = True
                    return
                status, kind, body, headers = 200, "text/plain", b"ok", [("Cache-Control", "no-store")]
                if path in PAGES:
                    kind, body = "text/html", PAGES[path].replace("%PORT%", str(side.port)).encode()
                    if path.startswith("/history-"):
                        headers = []
                    if path == "/coop":
                        headers.append(("Cross-Origin-Opener-Policy", "same-origin"))
                elif path in SCRIPTS:
                    kind, body = "text/javascript", SCRIPTS[path].encode()
                elif path == "/sw.js":
                    versions[0] += 1
                    kind, body = "text/javascript", SERVICE_WORKER.replace("%VERSION%", str(min(versions[0], 2))).encode()
                elif path == "/redirect":
                    status, body = 302, b""
                    headers.append(("Location", "/redirected"))
                elif path == "/events":
                    kind, body = "text/event-stream", b"data: 1\n\n"
                elif path.endswith(".png"):
                    kind, body = "image/png", PNG
                elif path.endswith(".css"):
                    kind, body = "text/css", b"body{}"
                elif path.endswith(".webmanifest"):
                    kind, body = "application/manifest+json", b"{}"
                elif path.startswith("/file-"):
                    kind, body = "application/octet-stream", b"payload"
                    if path == "/file-disposition.bin":
                        headers.append(("Content-Disposition", "attachment; filename=disposition.bin"))
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                for name_, value in headers:
                    self.send_header(name_, value)
                self.end_headers()
                self.wfile.write(body)

        self.server = LocalServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        self.base = "http://127.0.0.1:%d" % self.port
        self.away = "http://localhost:%d" % self.port

    def paths(self) -> list:
        return [path for path, _, _ in list(self.seen)]

    def wait_for(self, *paths, seconds: float = 30.0) -> None:
        """Until the server of the side got every one of ``paths``."""
        end = time.monotonic() + seconds
        while time.monotonic() < end and not set(paths) <= set(self.paths()):
            time.sleep(0.1)
        missing = sorted(set(paths) - set(self.paths()))
        assert not missing, "the %s context: requests that did not arrive %r; arrived %r" % (self.name, missing, self.paths())

    def check_road(self) -> None:
        """Every request the server got came by the road of the context, with its user agent."""
        wrong = sorted({(path, tuple(agents or ()), source) for path, agents, source in list(self.seen)
                        if agents != [self.agent] or source != self.road})
        assert not wrong, "the %s context: every request must come from %s with its user agent: %r" % (self.name, self.road, wrong)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def two(firefox_binary):
    """One browser, two contexts with a user agent, a language and a proxy of their own, each with a server of its own."""
    from invisible_playwright import InvisiblePlaywright

    sides = [Side(*side) for side in SIDES]
    try:
        gateways = [Gateway(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT, exit_host=side.road, tcp_from_exit=True) for side in sides]
        with gateways[0] as first_road, gateways[1] as second_road, InvisiblePlaywright(
                seed=5151, binary_path=firefox_binary, headless=True, humanize=False, timezone="UTC",
                extra_prefs={**PREFS, **GESTURE_NEVER_EXPIRES}) as browser:
            # Both are made before the first visit: the engine reads what one declares among what the other declares.
            for side, road in zip(sides, (first_road, second_road)):
                side.context = browser.new_context(user_agent=side.agent, locale=side.locale, proxy=road.proxy)
            yield sides
    finally:
        for side in sides:
            side.close()


def _done(page) -> None:
    page.wait_for_function("window.done === true", timeout=60_000)


def test_popups_with_and_without_an_opener(two):
    pages = [side.context.new_page() for side in two]
    for side, page in zip(two, pages):
        page.goto(side.base + "/openers")
    names = ("with", "without", "link", "kept", "away")
    for name in names:
        for side, page in zip(two, pages):
            with side.context.expect_page() as popup:
                page.click("#" + name)
            _done(popup.value)
    for side in two:
        side.wait_for(*["/from-popup-%s" % name for name in names], *["/from-popup-%s.png" % name for name in names])
        side.check_road()


def test_navigations_and_a_reload(two):
    pages = [side.context.new_page() for side in two]
    for side, page in zip(two, pages):
        page.goto(side.base + "/plain", referer=side.base + "/openers")
    for side, page in zip(two, pages):
        page.reload()
    for side in two:
        side.wait_for("/plain", "/style.css", "/from-plain.png", "/script.js")
        assert side.paths().count("/plain") >= 2, "the %s context: the reload did not ask again %r" % (side.name, side.paths())
        side.check_road()


def test_a_page_back_from_the_cache(two, monkeypatch):
    events = record_protocol_events(monkeypatch)
    for side in two:
        page = side.context.new_page()
        page.goto(side.base + "/history-first", wait_until="load")
        wait_cacheable(page)
        leave_by_its_own_navigation(page, side.base + "/history-second")
        start = len(events)
        page.go_back(wait_until="load")
        assert decide_outcome(read_after_go_back(page, events, start), may_reload=False) == "restored"
        side.wait_for("/after-restore")
    for side in two:
        side.check_road()


def test_a_service_worker_its_requests_and_its_update(two):
    pages = [side.context.new_page() for side in two]
    for side, page in zip(two, pages):
        page.goto(side.base + "/sw-page")
    for side, page in zip(two, pages):
        _done(page)
        page.goto(side.base + "/through-sw/page")
    for side in two:
        side.wait_for("/sw.js", "/from-install-1", "/from-install-2", "/through-sw/fetch", "/through-sw/after-update",
                      "/through-sw/page", "/through-sw/image.png")
        assert side.paths().count("/sw.js") >= 2, "the %s context: update() did not ask for the script %r" % (side.name, side.paths())
        side.check_road()


def test_downloads(two):
    pages = [side.context.new_page() for side in two]
    for side, page in zip(two, pages):
        page.goto(side.base + "/downloads")
    for name in ("attribute", "disposition"):
        for side, page in zip(two, pages):
            with page.expect_download() as download:
                page.click("#" + name)
            with open(download.value.path(), "rb") as file:
                assert file.read() == b"payload", "the %s context: download %s" % (side.name, name)
    for side in two:
        side.wait_for("/file-attribute.bin", "/file-disposition.bin")
        side.check_road()


def test_blob_documents_and_workers(two):
    pages = [side.context.new_page() for side in two]
    for side, page in zip(two, pages):
        page.goto(side.base + "/blob")
    for side, page in zip(two, pages):
        with side.context.expect_page() as popup:
            page.click("#open")
        _done(popup.value)
    for side in two:
        side.wait_for("/from-blob-worker", "/from-blob-page")
        side.check_road()


def test_data_documents_and_workers(two):
    for side in two:
        side.context.new_page().goto(side.base + "/data")
    for side in two:
        side.wait_for("/from-data-frame.png", "/from-data-worker")
        side.check_road()


def test_sandboxed_frames(two):
    for side in two:
        side.context.new_page().goto(side.base + "/sandbox")
    for side in two:
        side.wait_for("/sandboxed", "/from-sandbox.png", "/from-sandbox-fetch", "/from-srcdoc.png", "/sandboxed-away",
                      "/from-sandbox-away.png")
        side.check_road()


def test_navigations_that_change_process(two):
    pages = [side.context.new_page() for side in two]
    for side, page in zip(two, pages):
        page.goto(side.base + "/switch")
    for side, page in zip(two, pages):
        with page.expect_navigation(url=side.away + "/switch"):
            page.click("#away")
    for side, page in zip(two, pages):
        page.goto(side.base + "/coop")
        _done(page)
    for side, page in zip(two, pages):
        page.goto(side.away + "/switch")
        page.goto(side.base + "/switch")
    for side in two:
        side.wait_for("/switch", "/from-switch", "/inside", "/from-inside", "/coop", "/from-coop")
        side.check_road()


def test_what_a_page_sends_as_it_goes_away(two):
    for side in two:
        page = side.context.new_page()
        page.goto(side.base + "/leaving?tag=navigation")
        _done(page)
        with page.expect_navigation():
            page.click("#next")
    for side in two:
        page = side.context.new_page()
        page.goto(side.base + "/leaving?tag=close")
        _done(page)
        page.close()
    # The beacon of a page whose tab closes may be lost with its process, on the retail too: of a closed tab the keepalive is owed.
    for side in two:
        side.wait_for("/beacon-navigation", "/keepalive-navigation", "/keepalive-close")
        side.check_road()
    # A context that closes may drop what its pages send as they go: what arrives has the road of the context all the same.
    for side in two:
        page = side.context.new_page()
        page.goto(side.base + "/leaving?tag=context")
        _done(page)
        side.context.close()
    time.sleep(3)
    for side in two:
        side.check_road()


def test_sockets(two):
    pages = [side.context.new_page() for side in two]
    for side, page in zip(two, pages):
        page.goto(side.base + "/sockets")
    for side, page in zip(two, pages):
        _done(page)
    for side in two:
        side.wait_for("/socket-window", "/socket-away", "/socket-worker", "/socket-shared")
        side.check_road()


def test_a_shared_worker_after_the_page_that_started_it(two):
    firsts = [side.context.new_page() for side in two]
    seconds = [side.context.new_page() for side in two]
    for side, first, second in zip(two, firsts, seconds):
        first.goto(side.base + "/talk?name=first")
        _done(first)
        second.goto(side.base + "/talk?name=second")
        _done(second)
    for side, first, second in zip(two, firsts, seconds):
        first.close()
        second.evaluate("() => ask('third')")
    for side in two:
        side.wait_for("/from-talker-first", "/from-talker-second", "/from-talker-third")
        side.check_road()


def test_hints_and_the_preloaded_subresources(two):
    pages = [side.context.new_page() for side in two]
    for side, page in zip(two, pages):
        page.goto(side.base + "/hints")
    for side, page in zip(two, pages):
        _done(page)
    for side in two:
        side.wait_for("/preloaded.js", "/module.mjs", "/icon.png")
    time.sleep(2)  # A hint may or may not fetch: what it does ask for is checked with the rest.
    for side in two:
        side.check_road()


def test_the_other_loads_of_a_document(two):
    pages = [side.context.new_page() for side in two]
    for side, page in zip(two, pages):
        page.goto(side.base + "/others")
    for side, page in zip(two, pages):
        _done(page)
        with page.expect_navigation():
            page.evaluate("() => document.getElementById('form').submit()")
    for side, page in zip(two, pages):
        page.goto(side.base + "/refresh")
        page.wait_for_url("**/refreshed")
    for side, page in zip(two, pages):
        page.goto(side.base + "/route")
        page.route("**/routed", lambda route: route.continue_())
        assert page.evaluate("() => fetch('/routed').then((r) => r.status)") == 200
    for side in two:
        side.wait_for("/font.woff2", "/background.png", "/sound.wav", "/imported.mjs", "/events", "/redirect", "/redirected", "/posted",
                      "/refreshed", "/routed")
        side.check_road()
