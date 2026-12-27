"""The server of the recording pages and the movement both browsers are given. Stdlib only."""
from __future__ import annotations

import http.server
import json
import threading
import time
from pathlib import Path

HERE = Path(__file__).parent
#: CSS px of the content area: where the pointer rests and where it goes, one walk after the other.
REST = (100.0, 100.0)
TARGETS = [(620.0, 420.0), (140.0, 380.0), (560.0, 120.0), (320.0, 300.0)]
CASES = ("document", "frame-of-another-site", "pointer-lock")


class Recorder:
    def __init__(self) -> None:
        self.ready = None
        self.posts = []
        recorder = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/top"):
                    body = ("<!doctype html><meta charset=utf-8><body style='margin:0'><iframe src='http://localhost:%d/?frame' "
                            "style='position:fixed;left:0;top:0;width:100%%;height:100%%;border:0'></iframe>"
                            % self.server.server_address[1]).encode()
                elif self.path.startswith("/times"):
                    body = (HERE / "times.html").read_bytes()
                else:
                    body = (HERE / "record.html").read_bytes()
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
                    recorder.posts.append(data)
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, case: str) -> str:
        base = "http://127.0.0.1:%d/" % self.port
        return {"document": base, "frame-of-another-site": base + "top", "pointer-lock": base + "?lock"}[case]

    def wait_ready(self, pump=time.sleep, timeout: float = 90.0) -> dict:
        end = time.time() + timeout
        while self.ready is None:
            if time.time() > end:
                raise SystemExit("blocked: the page never reported ready")
            pump(0.2)
        return self.ready

    def segment(self, action, pump=time.sleep) -> dict:
        """Run `action` after the page has been quiet, and give back the events it posted afterwards."""
        pump(1.5)
        before = len(self.posts)
        action()
        pump(2.0)
        got = self.posts[before:]
        return {"events": [e for p in got for e in p["events"]], "ticks": got[-1]["ticks"] if got else []}


def minimum_jerk(rate: int, a, b, duration_ms: float = 600.0) -> list:
    """The positions a device of `rate` Hz reports along a minimum jerk from a to b."""
    n = int(duration_ms * rate / 1000)
    out = []
    for i in range(1, n + 1):
        s = i / n
        s = 10 * s**3 - 15 * s**4 + 6 * s**5
        out.append((a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s))
    return out
