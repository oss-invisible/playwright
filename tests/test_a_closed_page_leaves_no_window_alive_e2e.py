"""A closed page leaves no window of the browser alive.

A request that had gone over a kept-alive HTTP/2 connection was held by its channel after it ended, and through the channel's
listener the closed page's browsing context and its window stayed in the parent process for as long as the connection did. The
windows are counted through weak references taken in chrome scope (Marionette), after a forced GC and cycle collection: no page
of ours reads any of this. Local server only; every page loads from names of its own, so each one opens its own connections.
"""
from __future__ import annotations

import base64
import contextlib
import socketserver
import ssl
import threading
import time

import pytest
from _lab_pki import LabCa
from _servers import LocalServer
from _stock_twin import MARIONETTE_ARGS, Chrome

pytestmark = pytest.mark.e2e

PAGES = 10
SUBRESOURCES = 10
# The window of a closed page goes once the last reference to it is let go, which the browser does on its own time: four
# browsers on one machine had windows left right after the collections 32 times in 32, and none five seconds later. A window
# held by its connection stays as long as the connection, which is open for longer than this.
RELEASE_SECONDS = 30
NAMES = [["p%d%s.closed.test" % (page, letter) for letter in "abc"] for page in range(PAGES)]
# A 1x1 GIF. An image that does not decode is asked for twice (by the parser's preload and again by the element), and then
# the count of the requests below would not be that of the page's resources.
GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")

TRUST = """Cc["@mozilla.org/security/x509certdb;1"].getService(Ci.nsIX509CertDB).addCertFromBase64(arguments[0], "C,,");
globalThis.seen = new WeakSet(Services.wm.getEnumerator("navigator:browser"));
globalThis.refs = [];"""

# A weak reference to every browser window that is new since the last look.
TAKE = """let fresh = 0;
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  if (!globalThis.seen.has(w)) { globalThis.seen.add(w); globalThis.refs.push(Cu.getWeakReference(w)); fresh++; }
}
return fresh;"""

CLOSED = """const resolve = arguments[arguments.length - 1];
Promise.all(globalThis.refs.map(r => { const w = r.get(); return !w || w.closed ? null :
  new Promise(done => w.addEventListener("unload", done, { once: true })); })).then(() => resolve(true));"""

COLLECT = """const resolve = arguments[arguments.length - 1];
Services.tm.dispatchToMainThread(() => { Cu.forceGC(); Cu.forceCC(); Services.tm.dispatchToMainThread(() => resolve(true)); });"""

COUNT = "return [globalThis.refs.length, globalThis.refs.filter(r => r.get()).length];"


class _H2(socketserver.BaseRequestHandler):
    def handle(self):
        import h2.config
        import h2.connection
        import h2.events

        try:
            sock = self.server.tls.wrap_socket(self.request, server_side=True)
            conn = h2.connection.H2Connection(h2.config.H2Configuration(client_side=False))
            conn.initiate_connection()
            sock.sendall(conn.data_to_send())
            while True:
                data = sock.recv(65536)
                if not data:
                    return
                for event in conn.receive_data(data):
                    if isinstance(event, h2.events.RequestReceived):
                        self.server.used.add(self)
                        self.server.answer(conn, event.stream_id, dict((k.decode(), v.decode()) for k, v in event.headers))
                sock.sendall(conn.data_to_send())
        except OSError:
            return  # the browser closed the connection
        finally:
            self.server.ended.add(self)


class _Site(LocalServer):
    """One certificate per name, so that no connection is coalesced."""

    def __init__(self, ca: LabCa) -> None:
        super().__init__(("127.0.0.1", 0), _H2)
        contexts = {}
        for number, name in enumerate(name for names in NAMES for name in names):
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*ca.leaf("closed-%d" % number, [name], [], None))
            context.set_alpn_protocols(["h2"])
            contexts[name] = context
        self.tls = contexts[NAMES[0][0]]
        self.tls.sni_callback = lambda sock, name, _: setattr(sock, "context", contexts[name]) if name in contexts else None
        self.paths = []
        self.used, self.ended = set(), set()  # connections that carried a request, connections that are over

    def url(self, page: int, letter: int, path: str) -> str:
        return "https://%s:%d%s" % (NAMES[page][letter], self.server_port, path)

    def answer(self, conn, stream: int, headers) -> None:
        path = headers[":path"]
        self.paths.append(path)
        kind, extra, body, status = "text/javascript", [], b"0;", 200
        if path.startswith("/page/"):
            page = int(path.rsplit("/", 1)[1])
            tags = "".join('<script src="%s"></script>' % self.url(page, i % 3, "/r.js?i=%d" % i) for i in range(SUBRESOURCES))
            body = ('<!doctype html><link rel="icon" href="data:,">%s<img src="%s">' % (tags, self.url(page, 0, "/redirect/%d" % page))).encode()
            kind = "text/html"
        elif path.startswith("/r.js?after="):
            kind, body = "image/gif", GIF
        elif path.startswith("/redirect/"):
            page = int(path.rsplit("/", 1)[1])
            status, body, extra = 302, b"", [("location", self.url(page, 1, "/r.js?after=1"))]
        conn.send_headers(stream, [(":status", str(status)), ("content-type", kind), ("cache-control", "no-store")] + extra)
        conn.send_data(stream, body, end_stream=True)


@contextlib.contextmanager
def _site(ca: LabCa):
    with _Site(ca) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()


def _chrome(chrome: Chrome, script: str, *args, asynchronous: bool = False):
    """One chrome script in the sandbox that keeps the references between scripts."""
    command = "WebDriver:ExecuteAsyncScript" if asynchronous else "WebDriver:ExecuteScript"
    return chrome._m.call(command, {"script": script, "args": list(args), "newSandbox": False, "sandbox": "default"}).get("value")


def test_a_closed_page_leaves_no_window_alive(firefox_binary, monkeypatch, tmp_path):
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")  # the chrome-scope reads
    ca = LabCa(tmp_path, "closed pages CA")
    prefs = {"marionette.port": 0, "remote.prefs.recommended": False, "network.trr.mode": 5,
             "network.dns.localDomains": ",".join(name for names in NAMES for name in names)}
    with _site(ca) as site, InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False,
                                                extra_args=MARIONETTE_ARGS, extra_prefs=prefs) as browser:
        context = browser.new_context()
        keeper = context.new_page()
        chrome = Chrome(keeper)
        try:
            _chrome(chrome, TRUST, ca.ca_b64)
            for number in range(PAGES):
                page = context.new_page()
                page.goto(site.url(number, 0, "/page/%d" % number), wait_until="load")
                assert _chrome(chrome, TAKE) == 1, "page %d did not open exactly one new window" % number
                page.close()
            _chrome(chrome, CLOSED, asynchronous=True)
            deadline = time.monotonic() + RELEASE_SECONDS
            while True:
                for _ in range(3):
                    _chrome(chrome, COLLECT, asynchronous=True)
                counted = _chrome(chrome, COUNT)
                over = len(site.used & site.ended)
                if counted == [PAGES, 0] or time.monotonic() > deadline:
                    break
                time.sleep(0.5)
        finally:
            chrome.close()
    assert len([p for p in site.paths if p.startswith("/r.js")]) == PAGES * (SUBRESOURCES + 1), site.paths
    assert counted == [PAGES, 0], "[windows opened, windows still alive] = %r" % counted
    assert over == 0, "%d connections ended before the windows were counted: a window held by one would be gone" % over
