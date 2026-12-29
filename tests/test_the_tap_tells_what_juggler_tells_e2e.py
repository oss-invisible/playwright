"""What the tap of the engine records of a request is what JavaScript tells the client of it, text for text and in the same place.

The network of a page reaches the client on two roads: the tap (C++, juggler/nettap/ of the engine) for the documents and the
sub-resources of a page with no route, and JavaScript (juggler/NetworkObserver.js) for the pages with a route. With the pref
``juggler.nettap.shadowFile`` JavaScript does everything and the engine writes down both, and ``_nettap_shadow.compare`` puts the
records of the tap in place of JavaScript's messages of the same requests: the two lists have to be one. One scenario for each
family of requests a page makes; only the parts of a ``multipart/x-mixed-replace`` response are left out of the comparison (F474).

Nothing here waits for a time: a server holds an answer until the test lets it go, and ``settle`` waits until every request the client
heard has its end.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import os
import re
import socket
import threading
from collections import Counter
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

import _nettap_shadow
from _servers import LocalServer
from _waits import open_by_key, wait_until

pytestmark = pytest.mark.e2e

SEED = 4261
#: Far beyond what a healthy run needs: the only clock of a wait.
DEADLINE = 30.0
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")

#: The pages: HERE is the site the test goes to, OTHER the same server under another site.
PAGES = {
    "frames": '<iframe src="OTHER/page/frame"></iframe><img src="/img.png">'
              '<button id="open" onclick="window.open(\'/page/popup\')">open</button>',
    "frame": '<img src="/img.png?of=frame"><script src="/script.js"></script><script>fetch("/leaf?of=frame");'
             'fetch("HERE/leaf?of=frame-cross")</script><iframe src="HERE/page/inner"></iframe>',
    "inner": '<img src="/img.png?of=inner"><script>fetch("/leaf?of=inner")</script>',
    "popup": '<img src="/img.png?of=popup"><script>fetch("/leaf?of=popup")</script>',
    "held": '<img src="/hold?gate=frame">',
    "download": '<a id="attach" href="/download">attached</a><a id="named" href="/file.bin" download>named</a>'
                '<img src="/img.png">',
    "cache": '<link rel="stylesheet" href="/cache/style.css"><script src="/cache/script.js"></script>'
             '<img src="/cache/img.png">',
}

SERVICE_WORKER = """importScripts('/sw-lib.js');
addEventListener('install', e => e.waitUntil(skipWaiting()));
addEventListener('activate', e => e.waitUntil(clients.claim()));
addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  const answer = {
    '/sw/synthetic': () => new Response('from the worker', {headers: {'content-type': 'text/plain', 'x-worker': 'yes'}}),
    '/sw/pass': () => fetch(e.request),
    '/sw/other': () => fetch('/leaf?of=worker'),
    '/sw/error': () => Response.error(),
    '/sw/redirect': () => Response.redirect('/leaf?of=worker-redirect', 302),
    '/sw/opaque': () => fetch('OTHER/leaf?of=opaque', {mode: 'no-cors'}),
    '/sw/404': () => new Response('none', {status: 404}),
  }[u.pathname];
  if (answer) e.respondWith(answer());
});
"""


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

    def log_message(self, *a):
        pass

    def handle(self):
        # The browser resets the connection of a request the page took back.
        try:
            super().handle()
        except (ConnectionError, BrokenPipeError):
            pass

    def _answer(self, body=b"", status=200, ctype="text/plain", headers=(), cache="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if cache:
            self.send_header("Cache-Control", cache)
        self.send_header("Access-Control-Allow-Origin", "*")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _page(self, name):
        here = "http://127.0.0.1:%d" % self.server.server_port
        other = "http://localhost:%d" % self.server.server_port
        body = PAGES.get(name, "").replace("HERE", here).replace("OTHER", other)
        self._answer(('<!doctype html><link rel="icon" href="data:,"><title>%s</title><body>%s' % (name, body)).encode(),
                     ctype="text/html; charset=utf-8")

    def do_OPTIONS(self):
        self.server.heard[urlsplit(self.path).path] += 1
        if self.path.startswith("/preflight-no"):
            self._answer(b"no", status=403)
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "x-ask")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.do_GET()

    do_PUT = do_DELETE = do_POST

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path)
        path, query = url.path, {k: v[0] for k, v in parse_qs(url.query).items()}
        self.server.heard[path] += 1
        other = "http://localhost:%d" % self.server.server_port
        if path.startswith("/page/"):
            self._page(path[len("/page/"):])
        elif path in ("/img.png", "/favicon.ico"):
            self._answer(PNG, ctype="image/png")
        elif path == "/script.js":
            self._answer(b"window.scripts = (window.scripts || 0) + 1", ctype="application/javascript")
        elif path == "/redirect":
            self._answer(b"moved", status=int(query["code"]), headers=[("Location", query["to"])])
        elif path == "/loop":
            self._answer(b"again", status=302, headers=[("Location", "/loop")])
        elif path == "/cache/maxage":
            self._answer(b"kept", cache="max-age=3600")
        elif path == "/cache/script.js":
            self._answer(b"window.kept = 1", ctype="application/javascript", cache="max-age=3600")
        elif path == "/cache/style.css":
            self._answer(b"body { color: black }", ctype="text/css", cache="max-age=3600")
        elif path == "/cache/img.png":
            self._answer(PNG, ctype="image/png", cache="max-age=3600")
        elif path == "/cache/etag":
            if self.headers.get("If-None-Match") == '"one"':
                self.send_response(304)
                self.send_header("ETag", '"one"')
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
            else:
                self._answer(b"tagged", headers=[("ETag", '"one"')], cache="no-cache")
        elif path == "/cache/swr":
            self._answer(b"stale", cache="max-age=0, stale-while-revalidate=60")
        elif path == "/size":
            self._answer(b"x" * int(query["n"]), ctype="application/octet-stream")
        elif path == "/gzip":
            self._answer(gzip.compress(b"squeezed " * 4096, mtime=0), headers=[("Content-Encoding", "gzip")])
        elif path == "/chunked":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            for chunk in (b"one", b"two", b"three"):
                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
            self.wfile.write(b"0\r\n\r\n")
        elif path == "/hold":
            self._hold(query)
        elif path == "/truncated":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "1000")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b"only ten b")
            self.close_connection = True
        elif path == "/sw.js":
            self._answer(SERVICE_WORKER.replace("OTHER", other).encode(), ctype="application/javascript")
        elif path == "/sw-lib.js":
            self._answer(b"self.lib = 1", ctype="application/javascript")
        elif path == "/worker.js":
            self._answer(b"fetch('/leaf?of=dedicated').then(r => r.text()).then(t => postMessage(t))",
                         ctype="application/javascript")
        elif path == "/ws":
            self._websocket()
        elif path == "/download":
            self._answer(b"attached bytes", ctype="application/octet-stream",
                         headers=[("Content-Disposition", 'attachment; filename="attached.bin"')])
        elif path == "/file.bin":
            self._answer(b"named bytes", ctype="application/octet-stream")
        elif path == "/auth":
            wanted = "Basic " + base64.b64encode(b"%s:lab" % query.get("who", "lab").encode()).decode()
            if self.headers.get("Authorization") == wanted:
                self._answer(b"let in")
            else:
                self._answer(b"who", status=401, headers=[("WWW-Authenticate", 'Basic realm="lab"')])
        elif path == "/cookies":
            self._answer(b"set", headers=[("Set-Cookie", "a=1; Path=/"), ("Set-Cookie", "b=2; Path=/")])
        elif path == "/headers":
            self._answer(b"said", headers=[("X-Latin", "caf\xe9"), ("X-Empty", ""), ("X-Twice", "1"), ("X-Twice", "2")])
        elif path == "/events":
            self._answer(b"data: one\n\n", ctype="text/event-stream")
        elif path == "/range":
            if self.headers.get("Range"):
                self._answer(b"2345", status=206, headers=[("Content-Range", "bytes 2-5/10")])
            else:
                self._answer(b"0123456789")
        elif path == "/multipart":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            for _ in range(2):
                self.wfile.write(b"--frame\r\nContent-Type: image/png\r\nContent-Length: %d\r\n\r\n%s\r\n" % (len(PNG), PNG))
            self.wfile.write(b"--frame--\r\n")
            self.close_connection = True
        else:
            self._answer(b"leaf")

    def _hold(self, query):
        """An answer the test holds: before the head, or (``partial``) after the head and the first bytes."""
        name = query["gate"]
        partial = "partial" in query
        if partial:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "65540")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b"a" * 65536)
            self.wfile.flush()
        self.server.arrived[name].set()
        self.server.gates[name].wait(DEADLINE)
        if partial:
            self.wfile.write(b"done")
        else:
            self._answer(b"released")

    def _websocket(self):
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.wfile.write(b"\x81\x02hi")
        self.wfile.flush()
        self.rfile.read1(1024)  # the close frame of the page
        self.wfile.write(b"\x88\x00")
        self.close_connection = True


class _Gates(dict):
    def __missing__(self, name):
        return self.setdefault(name, threading.Event())


@pytest.fixture
def site():
    srv = LocalServer(("127.0.0.1", 0), _Handler)
    srv.heard, srv.arrived, srv.gates = Counter(), _Gates(), _Gates()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield SimpleNamespace(url="http://127.0.0.1:%d" % srv.server_address[1],
                              other="http://localhost:%d" % srv.server_address[1],
                              heard=srv.heard, arrived=srv.arrived, gates=srv.gates)
    finally:
        for gate in list(srv.gates.values()):
            gate.set()
        srv.shutdown()
        srv.server_close()


@pytest.fixture
def shadow_file(request, tmp_path):
    directory = Path(os.environ.get("NETTAP_SHADOW_DIR") or tmp_path)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (re.sub(r"[^A-Za-z0-9]+", "-", request.node.name).strip("-") + ".txt")
    path.unlink(missing_ok=True)
    return path


class _Heard:
    """The requests the client heard of and has no end of."""

    def __init__(self, context):
        self.open = set()
        # A lambda each: the client keeps its wrapper on the handler, and a method of a set takes no attribute.
        context.on("request", lambda request: self.open.add(request))
        context.on("requestfinished", lambda request: self.open.discard(request))
        context.on("requestfailed", lambda request: self.open.discard(request))

    def settle(self, page):
        """One more request, and then no request without its end. The events of the requests asked before it are
        heard before its own. A request that never ends is left for the comparison to show."""
        page.evaluate("() => fetch('/leaf?settle').then(r => r.text())")
        wait_until(lambda: not self.open, DEADLINE, lambda: page.wait_for_timeout(50))


@contextmanager
def _browser(firefox_binary, shadow_file, **context_options):
    """The browser in the shadow mode when ``shadow_file`` is given, else with the tap that works."""
    from invisible_playwright import InvisiblePlaywright

    prefs = {"juggler.nettap.shadowFile": str(shadow_file)} if shadow_file else {}
    with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, extra_prefs=prefs) as browser:
        context = browser.new_context(**context_options)
        yield context, _Heard(context)
        context.close()


def _judge(shadow_file, heard, at_least, routed=lambda url: False):
    text = shadow_file.read_text(encoding="utf-8", errors="backslashreplace")
    report = _nettap_shadow.compare(text, routed=routed)
    print(str(report))
    never = sorted(request.url for request in heard.open)
    assert not report.problems, "%s\nrequests the client has no end of: %r" % (report, never)
    assert report.tapped >= at_least, "the scenario makes at least %d requests of the tap: %s\n%r" % (at_least, report, report.urls)
    return report


def _wait(page, condition):
    assert wait_until(condition, DEADLINE, lambda: page.wait_for_timeout(50)), "the scenario did not get there"


def test_redirects(firefox_binary, site, shadow_file):
    with _browser(firefox_binary, shadow_file) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/redirects")
        page.evaluate("""async ({here, other}) => {
          const get = u => fetch(u).then(r => r.text(), e => String(e));
          const post = u => fetch(u, {method: 'POST', body: 'posted'}).then(r => r.text(), e => String(e));
          const to = (code, address) => `/redirect?code=${code}&to=${encodeURIComponent(address)}`;
          for (const code of [301, 302, 303, 307, 308]) {
            await get(to(code, '/leaf?get=' + code));
            await post(to(code, '/leaf?post=' + code));
          }
          await get(to(302, to(307, to(301, '/leaf?chain'))));
          await get(to(302, other + '/leaf?away'));
          await get(other + to(307, here + '/leaf?back'));
          await get('/loop');
          await get(to(302, 'data:text/plain,hi'));
          await new Promise(done => {
            const i = new Image();
            i.onload = i.onerror = done;
            i.src = to(302, '/img.png');
            document.body.appendChild(i);
          });
        }""", {"here": site.url, "other": site.other})
        page.goto(site.url + "/redirect?code=302&to=/page/arrived")
        heard.settle(page)
    _judge(shadow_file, heard, at_least=25)


def test_the_cache(firefox_binary, site, shadow_file):
    with _browser(firefox_binary, shadow_file) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/cache")
        page.reload()
        page.goto(site.url + "/page/arrived")
        page.goto(site.url + "/page/cache")
        page.evaluate("""async () => {
          const get = (u, options) => fetch(u, options).then(r => r.text(), e => String(e));
          for (const u of ['/cache/maxage', '/cache/etag', '/leaf?nostore', '/cache/swr']) {
            await get(u);
            await get(u);
          }
          for (const cache of ['reload', 'force-cache', 'no-cache', 'no-store'])
            await get('/cache/maxage', {cache});
          await get('/cache/maxage', {cache: 'only-if-cached', mode: 'same-origin'});
          await get('/cache/never', {cache: 'only-if-cached', mode: 'same-origin'});
        }""")
        _wait(page, lambda: site.heard["/cache/swr"] >= 2)  # the revalidation of the stale answer
        heard.settle(page)
    _judge(shadow_file, heard, at_least=15)


def test_large_bodies(firefox_binary, site, shadow_file):
    with _browser(firefox_binary, shadow_file) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/bodies")
        length = "u => fetch(u).then(r => r.arrayBuffer()).then(b => b.byteLength)"
        for n in (0, 1, 12 << 20, 101 << 20):
            assert page.evaluate(length, "/size?n=%d" % n) == n
        with page.expect_response(lambda r: r.url.endswith("/size?n=1")) as one:
            page.evaluate(length, "/size?n=1")
        assert one.value.body() == b"x"
        with page.expect_response(lambda r: r.url.endswith("/gzip")) as squeezed:
            page.evaluate(length, "/gzip")
        assert squeezed.value.body() == b"squeezed " * 4096
        assert page.evaluate(length, "/chunked") == 11
        heard.settle(page)
    _judge(shadow_file, heard, at_least=7)


def test_requests_that_are_cancelled_or_fail(firefox_binary, site, shadow_file):
    refused = socket.socket()
    refused.bind(("127.0.0.1", 0))  # bound and not listening: a connect is refused
    try:
        with _browser(firefox_binary, shadow_file) as (context, heard):
            page = context.new_page()
            page.goto(site.url + "/page/cancel")
            page.evaluate("""() => {
              window.one = new AbortController();
              window.first = fetch('/hold?gate=head', {signal: one.signal}).catch(e => e.name);
            }""")
            _wait(page, site.arrived["head"].is_set)
            assert page.evaluate("() => { one.abort(); return first; }") == "AbortError"
            assert page.evaluate("""async () => {
              const two = new AbortController();
              const r = await fetch('/hold?gate=body&partial=1', {signal: two.signal});
              const reader = r.body.getReader();
              await reader.read();
              two.abort();
              return reader.read().then(() => 'read', e => e.name);
            }""") == "AbortError"
            page.evaluate("""async refused => {
              const get = u => fetch(u).then(r => r.text()).then(() => 'read', e => e.name);
              await get('/truncated');
              await get(refused);
              await get('http://127.0.0.1:1/');
              await get('http://nettap.invalid/');
            }""", "http://127.0.0.1:%d/" % refused.getsockname()[1])
            page.evaluate("() => { window.image = new Image(); image.src = '/hold?gate=image'; }")
            _wait(page, site.arrived["image"].is_set)
            page.evaluate("() => { image.src = ''; }")
            page.evaluate("() => { fetch('/hold?gate=away').catch(() => 0); }")
            _wait(page, site.arrived["away"].is_set)
            page.goto(site.url + "/page/arrived")
            for gate in ("head", "body", "image", "away"):
                site.gates[gate].set()
            heard.settle(page)
    finally:
        refused.close()
    _judge(shadow_file, heard, at_least=7)


def test_a_service_worker(firefox_binary, site, shadow_file):
    ask = """async () => {
      for (const u of ['/sw/synthetic', '/sw/pass', '/sw/other', '/sw/error', '/sw/redirect', '/sw/opaque', '/sw/404', '/leaf?not-taken'])
        await fetch(u, u === '/sw/opaque' ? {mode: 'no-cors'} : {}).then(r => r.text(), e => String(e));
      await new Promise(done => {
        const i = new Image();
        i.onload = i.onerror = done;
        i.src = '/sw/pass?image';
      });
    }"""
    with _browser(firefox_binary, shadow_file) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/worker")
        page.evaluate("""async () => {
          await navigator.serviceWorker.register('/sw.js');
          await navigator.serviceWorker.ready;
          if (!navigator.serviceWorker.controller)
            await new Promise(r => navigator.serviceWorker.addEventListener('controllerchange', r, {once: true}));
        }""")
        page.evaluate(ask)
        page.reload()
        page.evaluate(ask)
        heard.settle(page)
    _judge(shadow_file, heard, at_least=10)


def test_websockets(firefox_binary, site, shadow_file):
    with _browser(firefox_binary, shadow_file) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/sockets")
        said = page.evaluate("""async () => {
          const heard = [];
          for (const path of ['/ws', '/leaf?not-a-socket']) {
            const socket = new WebSocket('ws://' + location.host + path);
            const closed = new Promise(r => socket.onclose = r);
            heard.push(await new Promise(r => { socket.onmessage = e => r(e.data); socket.onerror = () => r('error'); }));
            socket.close();
            await closed;
          }
          await fetch('/leaf?after-sockets').then(r => r.text());
          return heard;
        }""")
        assert said == ["hi", "error"]
        heard.settle(page)
    _judge(shadow_file, heard, at_least=2)


def test_downloads(firefox_binary, site, shadow_file):
    with _browser(firefox_binary, shadow_file) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/download")
        for link in ("#attach", "#named"):
            with page.expect_download() as download:
                page.click(link)
            assert Path(download.value.path()).read_bytes().endswith(b"bytes")
        page.evaluate("() => fetch('/download').then(r => r.text())")
        heard.settle(page)
    _judge(shadow_file, heard, at_least=3)


def test_frames_of_another_site(firefox_binary, site, shadow_file):
    with _browser(firefox_binary, shadow_file) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/frames")
        page.evaluate("""other => {
          window.frame = document.createElement('iframe');
          frame.src = other + '/page/held';
          document.body.appendChild(frame);
        }""", site.other)
        _wait(page, site.arrived["frame"].is_set)
        page.evaluate("() => frame.remove()")
        site.gates["frame"].set()
        with context.expect_page() as popup:
            open_by_key(page, "#open")
        popup.value.wait_for_load_state("load")
        popup.value.close()
        page.goto(site.url + "/page/arrived")
        page.go_back()
        page.go_forward()
        heard.settle(page)
    _judge(shadow_file, heard, at_least=10)


def test_interception_turned_on_and_off(firefox_binary, site, shadow_file):
    def goes_on(route):
        route.continue_()

    with _browser(firefox_binary, shadow_file) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/interception")
        page.evaluate("() => { window.before = fetch('/hold?gate=before').then(r => r.text()); }")
        _wait(page, site.arrived["before"].is_set)
        get = "u => fetch(u).then(r => r.text(), e => String(e))"

        page.route("**/*", goes_on)
        page.evaluate(get, "/leaf?routed=1")
        page.evaluate(get, "/redirect?routed=2&code=302&to=/leaf%3Frouted%3D2b")
        page.evaluate("u => fetch(u, {headers: {'x-ask': '1'}}).then(r => r.text())", site.other + "/leaf?routed=3")
        site.gates["before"].set()
        assert page.evaluate("() => before") == "released"
        page.goto(site.url + "/page/interception?routed=document")
        page.evaluate(get, "/leaf?routed=4")
        page.unroute("**/*")
        page.evaluate(get, "/leaf?free=1")

        context.route("**/*", goes_on)
        page.evaluate(get, "/leaf?routed=5")
        context.unroute("**/*")
        page.evaluate(get, "/leaf?free=2")

        page.route("**/made*", lambda route: route.fulfill(body="made", content_type="text/plain"))
        page.route("**/dropped*", lambda route: route.abort())
        page.evaluate(get, "/made?routed=6")
        page.evaluate(get, "/dropped?routed=7")
        page.unroute("**/made*")
        page.unroute("**/dropped*")
        page.evaluate(get, "/leaf?free=3")

        held = []
        page.route("**/parked*", lambda route: held.append(route))
        page.evaluate("() => { fetch('/parked?routed=8').then(r => r.text(), e => String(e)).then(t => { window.parked = t; }); }")
        _wait(page, lambda: held)
        page.unroute("**/parked*")  # the last route goes: the engine lets go what it holds
        _wait(page, lambda: page.evaluate("() => window.parked || ''"))
        assert page.evaluate("() => window.parked") == "leaf"
        page.evaluate(get, "/leaf?free=4")
        heard.settle(page)
    report = _judge(shadow_file, heard, at_least=5, routed=lambda url: "routed=" in url)
    for free in ("?free=1", "?free=2", "?free=3", "?free=4", "?gate=before"):
        assert any(url.endswith(free) for url in report.urls), "the tap did not take the request %s back: %r" % (free, report.urls)


def test_a_request_held_when_the_last_route_goes_is_told_once(firefox_binary, site):
    """The road of a held request is chosen when it is asked: the engine sends it on again when the route goes, and the tap
    that works (no shadow file here) leaves it to JavaScript. Two roads would be two requests for the client."""
    held, told = [], Counter()

    def count(name):
        return lambda event: told.update([(name, event.url)])

    with _browser(firefox_binary, None) as (context, heard):
        for name in ("request", "response", "requestfinished", "requestfailed"):
            context.on(name, count(name))
        page = context.new_page()
        page.goto(site.url + "/page/interception")
        page.route("**/parked*", lambda route: held.append(route))
        page.evaluate("() => { fetch('/parked?held=1').then(r => r.text(), e => String(e)).then(t => { window.parked = t; }); }")
        _wait(page, lambda: held)
        page.unroute("**/parked*")
        _wait(page, lambda: page.evaluate("() => window.parked || ''"))
        assert page.evaluate("() => window.parked") == "leaf"
        heard.settle(page)
    of_it = {name: count for (name, url), count in told.items() if url.endswith("?held=1")}
    assert of_it == {"request": 1, "response": 1, "requestfinished": 1}, of_it


def test_bodies_auth_preflights_and_the_rest(firefox_binary, site, shadow_file):
    with _browser(firefox_binary, shadow_file, http_credentials={"username": "lab", "password": "lab"}) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/rest")
        page.evaluate("""async other => {
          const get = (u, options) => fetch(u, options).then(r => r.text(), e => String(e));
          const form = new FormData();
          form.append('name', 'value');
          form.append('file', new Blob(['bytes']), 'a.txt');
          for (const body of ['posted', new URLSearchParams({a: '1'}), form, '', 'y'.repeat(11 << 20)])
            await get('/leaf?post', {method: 'POST', body});
          for (const method of ['HEAD', 'PUT', 'DELETE', 'OPTIONS'])
            await get('/leaf?method=' + method, {method});
          await get('/leaf?keepalive', {keepalive: true});
          await get(other + '/preflight-ok', {headers: {'x-ask': '1'}});
          await get(other + '/preflight-no', {headers: {'x-ask': '1'}});
          await get('/auth');
          await get('/auth?who=another');
          await get('/cookies');
          await get('/leaf?with-cookies');
          await get('/headers');
          await get('/range', {headers: {Range: 'bytes=2-5'}});
          await new Promise(done => {
            const events = new EventSource('/events');
            events.onmessage = events.onerror = () => { events.close(); done(); };
          });
          const xhr = new XMLHttpRequest();
          xhr.open('GET', '/leaf?sync', false);
          xhr.send();
          await new Promise(done => {
            const later = new XMLHttpRequest();
            later.onloadend = done;
            later.open('GET', '/leaf?xhr');
            later.send();
          });
          await new Promise(done => new Worker('/worker.js').onmessage = done);
          navigator.sendBeacon('/beacon', 'x');
        }""", site.other)
        _wait(page, lambda: site.heard["/beacon"] >= 1)
        heard.settle(page)
    _judge(shadow_file, heard, at_least=20)


def test_a_multipart_response_is_the_declared_difference(firefox_binary, site, shadow_file):
    with _browser(firefox_binary, shadow_file) as (context, heard):
        page = context.new_page()
        page.goto(site.url + "/page/parts")
        page.evaluate("""async () => {
          await new Promise(done => {
            const i = new Image();
            i.onload = i.onerror = done;
            i.src = '/multipart?image';
            document.body.appendChild(i);
          });
          await fetch('/multipart?fetch').then(r => r.arrayBuffer());
          await fetch('/leaf?after-parts').then(r => r.text());
        }""")
        heard.settle(page)
    report = _judge(shadow_file, heard, at_least=1)
    assert report.multipart >= 1, "no response of the scenario was multipart: %s" % report

