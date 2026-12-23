"""Probe branch only. The cost of one message a turn: the same machine, the two transports in alternate processes."""
import asyncio
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROUNDS = 6


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self.path.startswith("/page"):
            kind, body = "text/html", ("<!doctype html>" + "".join(f"<script src=/s{i}.js></script>" for i in range(299))).encode()
        else:
            kind, body = "text/javascript", b"void 0"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def old_emit(self, message):
    if not self._stopped.is_set():
        self._loop.call_soon_threadsafe(self.on_message, message)


async def measure(mode, url):
    from invisible_playwright._juggler import transport
    from invisible_playwright.async_api import InvisiblePlaywright

    if mode == "before":
        transport.InProcessTransport.emit_message = old_emit
    async with InvisiblePlaywright(seed=42, headless=True) as browser:
        page = await browser.new_page()
        await page.goto(url + "/page")
        for _ in range(300):
            await page.evaluate("1")
        start = time.perf_counter()
        for _ in range(5000):
            await page.evaluate("1")
        evaluate = time.perf_counter() - start
        seen = []
        for event in ("request", "response", "requestfinished"):
            page.on(event, lambda item: seen.append(item))
        loads = []
        for n in range(15):
            del seen[:]
            start = time.perf_counter()
            await page.goto(url + f"/page?{n}")
            loads.append(time.perf_counter() - start)
            assert len(seen) >= 2 * 299, len(seen)
    return {"evaluate_5000": evaluate, "page_300": statistics.median(loads[3:])}


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    got = {"before": [], "after": []}
    for round_ in range(ROUNDS):
        for mode in (("before", "after") if round_ % 2 == 0 else ("after", "before")):
            out = subprocess.run([sys.executable, __file__, mode, url], capture_output=True, text=True, timeout=600)
            if out.returncode:
                print(out.stdout, out.stderr)
                raise SystemExit(1)
            got[mode].append(json.loads(out.stdout.strip().splitlines()[-1]))
            print(round_, mode, got[mode][-1], flush=True)
    for key in ("evaluate_5000", "page_300"):
        before, after = (statistics.median(r[key] for r in got[m]) for m in ("before", "after"))
        print(f"RESULT {key} before {before:.4f}s after {after:.4f}s change {100 * (after / before - 1):+.1f}%", flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(asyncio.run(measure(*sys.argv[1:]))))
    else:
        main()
