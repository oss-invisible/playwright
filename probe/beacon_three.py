"""Diagnostic only (never merged): the three beacons of a page that is left, on our browser and on retail Firefox 159.

Scenes, 200 pages each:
  a   loaded page, then a navigation it starts itself to another site
  b   the same to the same site
  c   location.replace to another site and, a few milliseconds after its response, a goto (the case of the test)
  c10 scene c with a server that closes after each response (HTTP/1.0), as the server of the test does
Usage: python probe/beacon_three.py ours|retail
"""
import collections, json, os, pathlib, socketserver, sys, threading, time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))

N = int(os.environ.get("PROBE_PAGES", "200"))
EVENTS = ("pagehide", "visibilitychange", "unload")
DELAYS = (None, 0, 1, 2, 5, 10)

LEAVING = """<!doctype html><title>leaving</title><script>
const n = new URLSearchParams(location.search).get('n');
addEventListener('pagehide', () => navigator.sendBeacon('/pagehide?n=' + n));
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') navigator.sendBeacon('/visibilitychange?n=' + n);
});
addEventListener('unload', () => navigator.sendBeacon('/unload?n=' + n));
%s</script>"""


class Log:
    def __init__(self):
        self.lock = threading.Lock()
        self.connections = []
        self.hits = collections.defaultdict(list)  # (path, n) -> [(connection, index on it)]


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    request_queue_size = 256
    allow_reuse_address = False


def serve(log, version):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = version
        timeout = 30

        def setup(self):
            super().setup()
            self.record = {"requests": [], "end": None, "partial": None}
            with log.lock:
                self.number = len(log.connections)
                log.connections.append(self.record)

        def handle(self):
            try:
                super().handle()
                self.record["end"] = self.record["end"] or "closed"
            except OSError as e:
                self.record["end"] = "%s %s" % (type(e).__name__, getattr(e, "winerror", None) or e.errno)

        def parse_request(self):
            ok = super().parse_request()
            if not ok:
                self.record["partial"] = repr(self.raw_requestline[:120])
            return ok

        def log_message(self, *args):
            pass

        def log_error(self, fmt, *args):
            if "timed out" in fmt % args:
                self.record["end"] = "idle timeout"

        def answer(self, status, body=b""):
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def note(self):
            url = urlsplit(self.path)
            n = parse_qs(url.query).get("n", ["-"])[0]
            with log.lock:
                self.record["requests"].append("%s %s" % (self.command, self.path))
                log.hits[(url.path, n)].append((self.number, len(self.record["requests"]) - 1, time.monotonic()))
            return url.path

        def do_GET(self):
            path = self.note()
            if path == "/leaving":
                body = LEAVING % ""
            elif path == "/moved":
                body = LEAVING % "navigator.sendBeacon('/ran?n=' + n);\n"
            else:
                body = "<!doctype html><title>%s</title><p>plain" % path
            self.answer(200, body.encode())

        def do_POST(self):
            self.note()
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.answer(204)

    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def until(condition, what, seconds=30):
    end = time.monotonic() + seconds
    while True:
        try:
            if condition():
                return True
        except Exception:  # the document a script runs in goes away under it
            pass
        if time.monotonic() > end:
            print("WAIT", what, flush=True)
            return False
        time.sleep(0.005)


class Ours:
    def __enter__(self):
        from invisible_playwright import InvisiblePlaywright

        self.manager = InvisiblePlaywright(seed=42, binary_path=os.environ["INVPW_BINARY_PATH"], humanize=False, headless=True)
        self.page = self.manager.__enter__().new_context().new_page()
        return self

    def __exit__(self, *exc):
        self.manager.__exit__(*exc)

    def goto(self, url):
        self.page.goto(url)

    def start(self, script, url):
        self.page.evaluate("([s, u]) => { setTimeout(() => s === 'replace' ? location.replace(u) : location.assign(u), 0); }", [script, url])

    def loaded(self, url):
        until(lambda: self.page.evaluate("[location.href, document.readyState]") == [url, "complete"], "load " + url)


class Retail:
    def __enter__(self):
        import _retail_reference as rr

        self.session = rr.RetailSession(rr.retail_executable(), 1.0).__enter__()
        self.driver = rr.RetailDriver(self.session)
        print("retail fission", self.session.call("chrome", "WebDriver:ExecuteScript", {
            "script": "return [Services.appinfo.version, Services.appinfo.fissionAutostart];", "args": []})["value"], flush=True)
        return self

    def __exit__(self, *exc):
        self.session.__exit__(None, None, None)

    def goto(self, url):
        self.driver.goto(url)

    def start(self, script, url):
        self.driver.eval("(setTimeout(() => location.%s(%s), 0), 0)" % (script, json.dumps(url)))

    def loaded(self, url):
        until(lambda: self.driver.eval("[location.href, document.readyState]") == [url, "complete"], "load " + url)


def scene(name, browser):
    log = Log()
    server = serve(log, "HTTP/1.0" if name == "c10" else "HTTP/1.1")
    port = server.server_address[1]
    here, there = "http://127.0.0.1:%d" % port, "http://localhost:%d" % port
    failures = []
    for i in range(N):
        try:
            if name in ("a", "b"):
                browser.goto("%s/leaving?n=%d" % (here, i))
                target = "%s/next?n=%d" % (there if name == "a" else here, i)
                browser.start("assign", target)
                until(lambda: log.hits.get(("/next", str(i))), "request of next")
                browser.loaded(target)
            else:
                delay = DELAYS[i % len(DELAYS)]
                browser.goto("%s/start?n=%d" % (here, i))
                moved = "%s/moved?n=%d" % (there, i)
                browser.start("replace", moved)
                until(lambda: log.hits.get(("/moved", str(i))), "request of moved")
                if delay is None:
                    browser.loaded(moved)
                else:
                    time.sleep(delay / 1000)
                browser.goto("%s/next?n=%d" % (here, i))
        except Exception as e:
            failures.append("%d %s: %s" % (i, type(e).__name__, str(e).splitlines()[0][:200]))
    time.sleep(10)  # no event tells that a beacon will not come
    server.shutdown()
    with log.lock:
        connections = [dict(c, requests=list(c["requests"])) for c in log.connections]
        hits = dict(log.hits)
    ran = [str(i) for i in range(N) if name in ("a", "b") or ("/ran", str(i)) in hits]
    got = {n: [e for e in EVENTS if ("/" + e, n) in hits] for n in ran}
    missing = {e: sum(e not in g for g in got.values()) for e in EVENTS}
    empty = [c for c in connections if not c["requests"]]
    on = collections.Counter("%s %s" % (e, "new connection" if hits[("/" + e, n)][0][1] == 0 else "reused connection")
                             for n in ran for e in got[n])
    ends = collections.Counter("%s, %d requests%s" % (c["end"], min(len(c["requests"]), 2), ", partial " + c["partial"][:40] if c["partial"] else "")
                               for c in connections)
    print("RESULT", sys.argv[1], name, "pages", N, "ran", len(ran), "short", sum(len(g) < 3 for g in got.values()),
          "missing", json.dumps(missing), "goto failures", len(failures), flush=True)
    print("RESULT", sys.argv[1], name, "arrived", json.dumps(on), flush=True)
    print("RESULT", sys.argv[1], name, "connections", len(connections), "without request", len(empty),
          "ends", json.dumps(ends.most_common(8)), flush=True)
    if name == "a":
        life = {}
        for n in ran:
            if got[n] and ("/next", n) in hits:
                life[n] = round(1000 * (max(hits[("/" + e, n)][0][2] for e in got[n]) - hits[("/next", n)][0][2]), 2)
        v = sorted(life.values()) or [0]
        print("RESULT", sys.argv[1], name, "ms from the next request to the last beacon: pages", len(life),
              "p10 %s p50 %s p90 %s p99 %s max %s" % tuple(v[int(q * (len(v) - 1))] for q in (0.1, 0.5, 0.9, 0.99, 1)), flush=True)
        (pathlib.Path(os.environ.get("RUNNER_TEMP", ".")) / ("life-%s.json" % sys.argv[1])).write_text(json.dumps(life))
    for line in failures[:3]:
        print("FAILURE", name, line, flush=True)
    out = pathlib.Path(os.environ.get("RUNNER_TEMP", ".")) / "invpw-evidence"
    out.mkdir(parents=True, exist_ok=True)
    (out / ("%s-%s.json" % (sys.argv[1], name))).write_text(json.dumps(
        {"connections": connections, "got": got, "failures": failures}), encoding="utf-8")


if __name__ == "__main__":
    with {"ours": Ours, "retail": Retail}[sys.argv[1]]() as browser:
        for name in os.environ.get("PROBE_SCENES", "a b c c10").split():
            scene(name, browser)
