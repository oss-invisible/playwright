"""Study: which error does a `goto` give when an older navigation commits after it, and does its own navigation go on?

The server orders the events: it holds the older document's response until the test releases it, then the test sends the
next `goto` after a delay that sweeps the window between "response delivered" and "document committed". Run with our
client and with stock Playwright on its Firefox.

usage: probe.py ours|stock <label> [binary]
"""
import asyncio
import collections
import http.server
import json
import multiprocessing
import os
import sys
import threading
import time

DELAYS_MS = [0, 1, 2, 3, 5, 10]
REPEATS = 8

GATES = collections.defaultdict(threading.Event)
ARRIVED = collections.defaultdict(threading.Event)
SEEN = []
WIRE = []          # the Juggler wire of the current trial (ours only)
KEPT = collections.Counter()


def tap():
    from invisible_core.juggler import connection
    deliver, write = connection.Connection._deliver, connection.Connection._write

    def log(direction, message):
        if isinstance(message, (bytes, bytearray)):
            text = bytes(message).decode("utf-8", "replace")
        else:
            text = json.dumps(message, default=str)
        WIRE.append(json.dumps({"m": round(time.perf_counter(), 6), "dir": direction, "msg": text[:2000]}))

    def d(self, raw):
        log("in", raw)
        return deliver(self, raw)

    def w(self, msg):
        log("out", msg)
        return write(self, msg)

    connection.Connection._deliver, connection.Connection._write = d, w


def keep(label, key, r):
    """The wire of the first two trials of each failing kind, per arm."""
    kind = None
    if r["next"].startswith("TRIAL"):
        kind = "timeout"
    elif "NS_BINDING_ABORTED" in r["next"]:
        kind = "aborted"
    if kind and KEPT[(label, key.split("-")[0], kind)] < 2:
        KEPT[(label, key.split("-")[0], kind)] += 1
        os.makedirs("wire", exist_ok=True)
        with open("wire/%s-%s-%s.jsonl" % (label, kind, key), "w", encoding="utf-8") as f:
            f.write("\n".join(WIRE) + "\n")
        print("FULL %s %s %s" % (label, key, r["next"]), flush=True)


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN.append(self.path)
        kind, _, key = self.path.partition("?i=")
        if kind in ("/landed", "/held"):
            ARRIVED[key + kind].set()
            GATES[key + kind].wait(30)
        body = b"<!doctype html><p>" + kind.encode()
        if kind == "/a":
            body = (b"<!doctype html><p>a<script>addEventListener('load', () => location.replace("
                    b"location.origin.replace('127.0.0.1','localhost') + '/landed' + location.search))</script>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, *a):
        pass


async def settle(task_or_coro):
    try:
        await task_or_coro
        return "ok"
    except Exception as e:  # noqa: BLE001 - the text of the error is the measure
        return str(e).split("\n")[0]


def short(text, base):
    return text.replace(base.replace("127.0.0.1", "localhost"), "L").replace(base, "")


async def trial(context, base, key, variant, delay):
    page = await context.new_page()
    try:
        kw = {"wait_until": "domcontentloaded", "timeout": 20_000}
        if variant == "content":
            # the older navigation is the page's own location.replace
            await page.goto("%s/a?i=%s" % (base, key), **kw)
            older = None
            gate = key + "/landed"
        else:
            # the older navigation is a previous goto, still waiting for its response
            await page.goto("%s/x?i=%s" % (base, key), **kw)
            older = asyncio.ensure_future(settle(page.goto("%s/held?i=%s" % (base, key), **kw)))
            gate = key + "/held"
        for _ in range(1000):
            if ARRIVED[gate].is_set():
                break
            await asyncio.sleep(0.01)
        GATES[gate].set()
        if delay:
            await asyncio.sleep(delay / 1000)
        ours = await settle(page.goto("%s/next?i=%s" % (base, key), **kw))
        older_result = await older if older else None
        await asyncio.sleep(1.0)
        return {"next": short(ours, base), "older": short(older_result or "-", base),
                "final": short(page.url, base).split("?")[0],
                "next_requested": ("/next?i=%s" % key) in SEEN}
    finally:
        await page.close()


async def run(kind, label, binary, context):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    for variant in ("content", "goto"):
        counts = collections.Counter()
        for delay in DELAYS_MS:
            for n in range(REPEATS):
                key = "%s-%d-%d" % (variant, delay, n)
                WIRE.clear()
                try:
                    r = await trial(context, base, key, variant, delay)
                except Exception as e:  # noqa: BLE001
                    r = {"next": "TRIAL " + str(e).split("\n")[0], "older": "-", "final": "-", "next_requested": False}
                keep(label, key, r)
                if r["next"] != "ok":
                    print("FAIL %s %s at=%.6f %s" % (label, key, time.time(), r["next"]), flush=True)
                if "interrupted" in r["next"]:
                    other = r["next"].split('navigation to')[-1].split("?")[0].strip(' "')
                    what = "interrupted by " + other
                else:
                    what = r["next"][:60]
                counts[(delay, what, r["final"], r["next_requested"])] += 1
        for (delay, what, final, requested), n in sorted(counts.items()):
            print("ROW %s %s delay=%dms next=[%s] final=%s next_requested=%s n=%d"
                  % (label, variant, delay, what, final, requested, n), flush=True)
    srv.shutdown()


async def main():
    kind, label = sys.argv[1], sys.argv[2]
    burners = [multiprocessing.Process(target=spin, daemon=True) for _ in range(int(label.rsplit("load", 1)[1]))]
    for b in burners:
        b.start()
    if kind == "stock":
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            browser = await p.firefox.launch(headless=True)
            print("VERSION", label, browser.version, flush=True)
            await run(kind, label, None, await browser.new_context())
            await browser.close()
    else:
        tap()
        from invisible_playwright.async_api import InvisiblePlaywright
        async with InvisiblePlaywright(seed=4321, binary_path=sys.argv[3], headless=True) as browser:
            print("VERSION", label, browser.version, flush=True)
            await run(kind, label, sys.argv[3], await browser.new_context())
    for b in burners:
        b.kill()
    print("DONE", label, flush=True)


def spin():
    while True:
        pass


if __name__ == "__main__":
    asyncio.run(main())
