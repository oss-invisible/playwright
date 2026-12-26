"""Probe (branch only): one local site, one script of requests that each arm runs step by step, and every message the client receives while it runs.

The messages are kept as they arrive (``Connection._deliver``), with a mark ``["#", step]`` before each step; the runs of the arms are compared afterwards.
"""
import base64
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

SCRIPTS = 100
HEAD = '<!doctype html><meta charset=utf-8><link rel=icon href="data:,">'
PAGES = {
    "/id/page": HEAD + "<title>one</title><body>one</body>",
    "/id/page2": HEAD + "<title>two</title><body>two</body>",
    "/id/scripts": HEAD + "<title>scripts</title><body><script>window.ran = 0</script>" + "".join('<script src="/id/s/%d.js"></script>' % i for i in range(SCRIPTS)),
    "/id/sw/page": HEAD + "<title>worker</title><body>worker</body>",
}
WORKER = """self.addEventListener('install', event => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(clients.claim()));
self.addEventListener('fetch', event => {
  if (event.request.url.endsWith('/id/sw/data'))
    event.respondWith(new Response('from the worker', {headers: {'x-worker': '1'}}));
});
"""
WEBSOCKET_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def answer(self, status, ctype, body, **headers):
        try:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", headers.pop("cache", "no-store"))
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in PAGES:
            self.answer(200, "text/html; charset=utf-8", PAGES[path].encode())
        elif path.startswith("/id/s/"):
            self.answer(200, "text/javascript", b"window.ran++;/*" + b"x" * 1000 + b"*/")
        elif path == "/id/redirect":
            self.answer(302, "text/plain", b"", Location="/id/final")
        elif path == "/id/cached":
            self.answer(200, "text/plain", b"kept", cache="max-age=3600")
        elif path == "/id/reval":
            if self.headers.get("If-None-Match") == '"v1"':
                self.send_response(304)
                self.send_header("ETag", '"v1"')
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
            else:
                self.answer(200, "text/plain", b"checked", cache="no-cache", ETag='"v1"')
        elif path == "/id/auth":
            if self.headers.get("Authorization"):
                self.answer(200, "text/plain", b"let in")
            else:
                self.answer(401, "text/plain", b"", WWW_Authenticate='Basic realm="id"')
        elif path == "/id/sw/sw.js":
            self.answer(200, "text/javascript", WORKER.encode())
        elif path == "/id/broken":
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", "100000")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(b"x" * 1000)
                self.wfile.flush()
            except OSError:
                pass
            self.close_connection = True
        elif path == "/id/ws":
            self.websocket()
        else:
            self.answer(200, "text/plain", ("answer of " + path).encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.answer(200, "text/plain", b"got " + body)

    def websocket(self):
        key = self.headers["Sec-WebSocket-Key"]
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1((key + WEBSOCKET_GUID).encode()).digest()).decode())
        self.end_headers()
        self.wfile.flush()
        try:
            head = self.rfile.read(2)
            self.rfile.read(4 + (head[1] & 127))
            self.wfile.write(b"\x81\x04pong")
            self.wfile.flush()
            head = self.rfile.read(2)
            if len(head) == 2:
                self.rfile.read(4 + (head[1] & 127))
                self.wfile.write(b"\x88\x00")
        except (OSError, IndexError):
            pass
        self.close_connection = True


class Site:
    def __enter__(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.server.server_address[1], path)


class Recorder:
    """Every message of the browser, as the client reads it."""

    def __init__(self):
        from invisible_core.juggler import connection

        self.on, self.rows = False, []
        original = connection.Connection._deliver

        def deliver(client, raw):
            if self.on:
                self.rows.append(raw)
            return original(client, raw)

        connection.Connection._deliver = deliver

    def mark(self, step):
        self.rows.append(json.dumps(["#", step]).encode())

    def take(self):
        rows, self.rows = self.rows, []
        return [json.loads(raw) for raw in rows]


def scenario(browser, base, recorder):
    context = browser.new_context(http_credentials={"username": "u", "password": "p"})
    try:
        page = context.new_page()

        def step(name):
            page.wait_for_timeout(500)          # what is still on its way belongs to the step that asked for it
            recorder.mark(name)

        def read(path, init="{}"):
            return page.evaluate("async ([path, init]) => { try { return await (await fetch(path, init)).text(); } catch (e) { return 'failed: ' + e.name; } }",
                                 [path, json.loads(init)])

        recorder.on = True
        recorder.mark("open")
        page.goto(base + "/id/page")
        step("scripts")
        page.goto(base + "/id/scripts")
        page.wait_for_function("window.ran === %d" % SCRIPTS)
        step("redirect")
        answers = [read("/id/redirect")]
        step("cache")
        answers += [read("/id/cached"), read("/id/cached")]
        step("revalidation")
        answers += [read("/id/reval"), read("/id/reval")]
        step("auth")
        answers.append(read("/id/auth"))
        step("post")
        answers.append(read("/id/post", '{"method": "POST", "body": "abc"}'))

        def held(route):
            kind = route.request.url.rsplit("/", 1)[1]
            if kind == "fulfill":
                route.fulfill(status=200, body="from the client", headers={"x-client": "1"})
            elif kind == "continue":
                route.continue_(headers=dict(route.request.headers, **{"x-client": "2"}))
            else:
                route.abort()

        step("route")
        page.route("**/id/route/*", held)
        answers += [read("/id/route/fulfill"), read("/id/route/continue"), read("/id/route/abort")]
        page.unroute("**/id/route/*")
        step("broken")
        answers.append(read("/id/broken"))
        step("websocket")
        answers.append(page.evaluate("""() => new Promise(done => { const socket = new WebSocket('ws://' + location.host + '/id/ws');
            socket.onopen = () => socket.send('ping'); socket.onmessage = event => { socket.onclose = () => done(event.data); socket.close(); };
            socket.onerror = () => done('error'); })"""))
        step("worker-register")
        page.goto(base + "/id/sw/page")
        page.evaluate("""async () => { await navigator.serviceWorker.register('/id/sw/sw.js'); await navigator.serviceWorker.ready;
            if (!navigator.serviceWorker.controller) await new Promise(done => navigator.serviceWorker.addEventListener('controllerchange', done, {once: true})); }""")
        step("worker-fetch")
        answers += [read("/id/sw/data"), read("/id/sw/pass")]
        step("navigate")
        page.goto(base + "/id/page2")
        step("end")
        recorder.on = False
        return answers
    finally:
        recorder.on = False
        context.close()
