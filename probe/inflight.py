"""Diagnostic only (never merged): a goto while a navigation of the page is still unanswered and its process is busy.

The page starts location.replace to another site and keeps its process busy; the client's goto starts in the parent
while the response of the replace (500 ms) has not come, and its own response comes later (1500 ms).
Usage: python probe/inflight.py asis|fixed
"""
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

seen = {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlsplit(self.path)
        n = parse_qs(url.query).get("n", ["-"])[0]
        seen.setdefault((url.path, n), time.monotonic())
        time.sleep({"/moved": 0.5, "/next": 1.5}.get(url.path, 0))
        body = ("<!doctype html><title>%s</title>" % url.path).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass


def main():
    from invisible_playwright import InvisiblePlaywright

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    here, there = "http://127.0.0.1:%d" % port, "http://localhost:%d" % port
    failed = []
    with InvisiblePlaywright(seed=42, binary_path=os.environ["INVPW_BINARY_PATH"], humanize=False, headless=True) as browser:
        page = browser.new_context().new_page()
        for i in range(20):
            busy = 3000 if i < 10 else 0
            page.goto("%s/start?n=%d" % (here, i))
            page.evaluate("""([u, busy]) => { setTimeout(() => {
                setTimeout(() => { const end = Date.now() + busy; while (Date.now() < end) {} }, 50);
                location.replace(u); }, 0); }""", ["%s/moved?n=%d" % (there, i), busy])
            end = time.monotonic() + 20
            while ("/moved", str(i)) not in seen and time.monotonic() < end:
                time.sleep(0.005)
            time.sleep(0.1)
            try:
                page.goto("%s/next?n=%d" % (here, i))
                time.sleep(0.7)
                if page.url != "%s/next?n=%d" % (here, i):
                    failed.append((i, busy, "url " + page.url))
            except Exception as e:
                failed.append((i, busy, str(e).splitlines()[0][:200]))
    print("RESULT inflight", sys.argv[1], "goto", 20, "failed", len(failed), "with busy process",
          sum(1 for f in failed if f[1]), "without", sum(1 for f in failed if not f[1]), flush=True)
    for line in failed[:4]:
        print("FAILURE", json.dumps(line), flush=True)


main()
