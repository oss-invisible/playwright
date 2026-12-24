"""Which reports one load of the /header page sends, and how long after the load each one arrives."""
import collections
import http.server
import json
import sys
import threading
import time

sys.path.insert(0, "probe")
from csp_page import PAGE, POLICY, EXTERNAL  # noqa: E402

from invisible_playwright import InvisiblePlaywright  # noqa: E402

LOG = []


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        LOG.append((time.monotonic(), "GET", self.path))
        if self.path == "/header":
            kind, body = "text/html", (PAGE % {"meta": ""}).encode()
        elif self.path in EXTERNAL:
            kind, body = EXTERNAL[self.path]
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        if self.path == "/header":
            self.send_header("Content-Security-Policy", POLICY)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        at = time.monotonic()
        r = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))["csp-report"]
        LOG.append((at, "REPORT", "%s %s:%s" % (r.get("effective-directive") or r.get("violated-directive"),
                                               r.get("blocked-uri"), r.get("line-number", ""))))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % server.server_address[1]
other = "http://127.0.0.1:1"

totals = collections.Counter()
with InvisiblePlaywright(seed=4245, binary_path=sys.argv[1], headless=True) as browser:
    for i in range(int(sys.argv[2])):
        for bypass in (False, True):
            del LOG[:]
            context = browser.new_context(bypass_csp=bypass)
            page = context.new_page()
            start = time.monotonic()
            page.goto(base + "/header", wait_until="load")
            print("page heard", page.evaluate("() => window.report()")["violations"])
            done = time.monotonic()
            time.sleep(8)
            seen = [(round((t - done) * 1000), kind, what) for t, kind, what in LOG]
            reports = [s for s in seen if s[1] == "REPORT"]
            totals[(bypass, len(reports))] += 1
            print("iter %d bypass=%s reports=%d load+report=%dms" % (i, bypass, len(reports), (done - start) * 1000))
            if i < 3 or len(reports) != 8 or max(r[0] for r in reports) > 400:
                for s in seen:
                    print("    %6d %s %s" % s)
            context.close()
print("totals (bypass, reports) -> loads:", dict(totals))
