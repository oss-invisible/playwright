"""Probe of this branch only: what the second click on the same button costs, step by step, ours (20 seeds) and retail driven by Marionette."""
import os
import statistics
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = (b"<!doctype html><button id=b style='margin:200px;width:160px;height:60px'>go</button><script>window.log=[];"
        b"for (const t of ['mousedown','mouseup','click']) b.addEventListener(t, e => log.push([t, e.timeStamp]));</script>")
SEEDS = range(1, 21)
OS = "windows" if sys.platform == "win32" else "linux"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


STEPS = {}
_SLEEP = time.sleep


def sleep(seconds):
    start = time.perf_counter()
    _SLEEP(seconds)
    if "Handler" not in threading.current_thread().name:
        at = sys._getframe(1)
        key = "sleep %s:%d %s" % (os.path.basename(at.f_code.co_filename), at.f_lineno, at.f_code.co_name)
        STEPS[key] = STEPS.get(key, 0.0) + (time.perf_counter() - start) * 1000


time.sleep = sleep


def timed(cls, name):
    real = getattr(cls, name)

    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        try:
            return real(*args, **kwargs)
        finally:
            key = name if name != "_mouse_event" else "mouse " + str(args[1])
            STEPS[key] = STEPS.get(key, 0.0) + (time.perf_counter() - start) * 1000

    setattr(cls, name, wrapper)


def report(arm, rows):
    for key in sorted({k for row in rows for k in row}):
        values = sorted(row.get(key, 0.0) for row in rows)
        print("CLICK %s %s %-24s n=%d median=%.1f min=%.1f max=%.1f" % (OS, arm, key, len(values), statistics.median(values), values[0], values[-1]), flush=True)


def ours(url):
    from invisible_core.juggler.actions import Actions
    from invisible_playwright import InvisiblePlaywright

    for name in ("_settle_before_press", "_approach", "_mouse_event", "_aim", "hit_target"):
        timed(Actions, name)
    from invisible_playwright._juggler import pointer

    def add(key, value):
        STEPS[key] = STEPS.get(key, 0.0) + value

    def planned(name, label):
        real = getattr(pointer, name)

        def wrapper(*args, **kwargs):
            steps = real(*args, **kwargs)
            add("plan %s ms" % label, sum(s.delay_ms for s in steps))
            add("plan %s steps" % label, len(steps))
            return steps

        setattr(pointer, name, wrapper)

    planned("plan_approach", "approach")
    planned("tail_within", "fidget")
    walk = Actions.walk

    def traced_walk(self, events, *args, **kwargs):
        evs = list(events)
        start = time.perf_counter()
        sent = walk(self, evs, *args, **kwargs)
        add("walk calls", 1)
        add("walk timeline ms", evs[-1].t_ms if evs else 0.0)
        add("walk real ms", (time.perf_counter() - start) * 1000)
        add("walk events", sent)
        return sent

    Actions.walk = traced_walk
    rows = []
    for seed in SEEDS:
        with InvisiblePlaywright(seed=seed, headless=False, binary_path=os.environ["INVPW_BINARY_PATH"]) as browser:
            page = browser.new_page()
            page.goto(url)
            page.click("#b")
            page.wait_for_timeout(1000)
            page.evaluate("() => { window.log.length = 0 }")
            STEPS.clear()
            start = time.perf_counter()
            page.click("#b")
            total = (time.perf_counter() - start) * 1000
            row = dict(STEPS)
            stamps = dict(page.evaluate("() => window.log"))
        row["total"] = total
        row["total minus sleeps"] = total - sum(v for k, v in row.items() if k.startswith("sleep "))
        row["total minus pause"] = total - row.get("_settle_before_press", 0.0)
        row["page mousedown to click"] = stamps["click"] - stamps["mousedown"]
        print("SEED %d %s" % (seed, {k: round(v, 1) for k, v in sorted(row.items())}), flush=True)
        rows.append(row)
    report("ours", rows)


def retail(url):
    from selenium import webdriver

    options = webdriver.FirefoxOptions()
    options.binary_location = os.environ["INVPW_RETAIL_FIREFOX"]
    driver = webdriver.Firefox(options=options)
    rows = []
    try:
        for _ in SEEDS:
            driver.get(url)
            button = driver.find_element("id", "b")
            button.click()
            time.sleep(1)
            driver.execute_script("window.log.length = 0")
            start = time.perf_counter()
            button.click()
            total = (time.perf_counter() - start) * 1000
            stamps = dict(driver.execute_script("return window.log"))
            rows.append({"total": total, "page mousedown to click": stamps["click"] - stamps["mousedown"]})
    finally:
        driver.quit()
    report("retail-marionette", rows)


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % server.server_address[1]
ours(URL)
retail(URL)
