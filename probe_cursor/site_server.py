"""PROBE, never merged: the site of the load test (tests/_load.py) in a process of its own, plus the beacon of the page's load event.

Every page of "/" and "/again" says when its load event fired (POST /loaded), and /wait answers as soon as one of the asked tags has said so:
the same clock and the same way for the arm with retail Firefox, which nothing drives through Playwright, and for ours.
"""
import json
import sys
import threading
import time
import urllib.parse

import _load
import _servers

BEACON = (b"<script>addEventListener('load', () => setTimeout(() => navigator.sendBeacon('/loaded?t=' +"
          b" new URLSearchParams(location.search).get('t') + '&p=' + location.pathname)))</script>")
seen, arrived = {}, threading.Condition()


class Beaconed(_load._Site):
    def do_GET(self):
        parts = urllib.parse.urlsplit(self.path)
        if parts.path == "/wait":
            query = dict(urllib.parse.parse_qsl(parts.query))
            keys = [(tag, query["p"]) for tag in query["t"].split(",")]
            deadline = time.monotonic() + float(query.get("s", "5"))
            with arrived:
                while True:
                    got = {tag: seen[(tag, path)] for tag, path in keys if (tag, path) in seen}
                    if got or time.monotonic() >= deadline:
                        break
                    arrived.wait(max(0.0, deadline - time.monotonic()))
            self.answer(200, json.dumps(got).encode(), "application/json")
        elif parts.path in ("/", "/again"):
            self.answer(200, _load.PAGE + BEACON, "text/html")
        else:
            super().do_GET()

    def do_POST(self):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
        with arrived:
            seen[(query.get("t"), query.get("p"))] = time.time()
            arrived.notify_all()
        self.answer(204, b"", "text/plain")

    def answer(self, status, body, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


server = _servers.LocalServer(("127.0.0.1", 0), Beaconed)
threading.Thread(target=server.serve_forever, daemon=True).start()
print("##PORT %d" % server.server_address[1], flush=True)
sys.stdin.readline()
server.shutdown()
