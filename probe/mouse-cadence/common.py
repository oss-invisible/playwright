"""The page server and the path both sides walk. Stdlib only."""
from __future__ import annotations

import http.server
import json
import threading
import time
from pathlib import Path

PAGE = Path(__file__).with_name("record.html")
#: CSS px of the content area: start and end of the main movement, and its duration.
START, END, DURATION_MS = (100.0, 200.0), (800.0, 450.0), 600.0
RATES = (125, 500, 1000)


class Recorder:
    def __init__(self) -> None:
        self.ready = None
        self.segment = None
        self.posts = []
        recorder = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = PAGE.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/ready":
                    recorder.ready = data
                else:
                    recorder.posts.append((recorder.segment, data))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def wait_ready(self, timeout: float = 90.0, pump=time.sleep) -> dict:
        end = time.time() + timeout
        while self.ready is None:
            if time.time() > end:
                raise SystemExit("blocked: the page never reported ready")
            pump(0.2)
        return self.ready

    def run(self, name: str, park, action, pump=time.sleep) -> list:
        """Park, let the page flush, then run `action` under the segment `name` and wait for its events."""
        self.segment = None
        park()
        pump(1.5)
        self.segment = name
        before = len(self.posts)
        sent = action()
        pump(2.0)
        events = [e for seg, data in self.posts[before:] if seg == name for e in data]
        print(f"{name}: {len(events)} events", flush=True)
        return {"name": name, "sent": sent, "events": events}


def minimum_jerk(rate: int, a, b, duration_ms: float = DURATION_MS) -> list:
    """The positions a device of `rate` Hz reports along a minimum jerk from a to b."""
    n = int(duration_ms * rate / 1000)
    out = []
    for i in range(1, n + 1):
        s = i / n
        s = 10 * s**3 - 15 * s**4 + 6 * s**5
        out.append((a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s))
    return out
