"""Study only (F420, F421): the same pages and the same three notches on retail Firefox 159 (SendInput) and on ours. No verdict.

F420: a wheel on a tall page, a pause, then a page that cancels the wheel: how far does the second page scroll?
F421: a page that is busy from its load, the wheel right after the load: how many notches arrive?
"""
import collections
import ctypes
import http.server
import json
import os
import random
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = int(os.environ.get("N", "20"))
MODE = os.environ.get("MODE", "headed")
ARM = os.environ["ARM"]
PART = os.environ["PART"]
CENTRE = (300, 250)

TALL = "<!doctype html><meta charset=utf-8><body style='margin:0'><div style='height:6000px'></div>"
SEEN = ("<script>window.seen=[];addEventListener('wheel',e=>seen.push([Math.round(e.timeStamp),e.cancelable,"
        "e.defaultPrevented,Math.round(e.deltaY)]),{passive:true})</script>")
PAGES = {
    "/tall": TALL + SEEN,
    "/held": TALL + "<script>addEventListener('wheel',e=>e.preventDefault(),{passive:false})</script>" + SEEN,
    "/busy": TALL + "<script>(function b(){const t=performance.now();while(performance.now()-t<40);requestAnimationFrame(b)})()</script>" + SEEN,
}
# F420: the two pages of the first sighting (selenium, probe 51799380651), cacheable as there ("plain") or "no-store" ("ns").
PLAIN_TALL = "<!doctype html><div style='height:4000px'></div>"
PLAIN_HELD = PLAIN_TALL + "<script>addEventListener('wheel', e => e.preventDefault(), {passive: false})</script>"
for _kind in ("plain", "ns"):
    PAGES["/%s-tall" % _kind] = PLAIN_TALL
    PAGES["/%s-held" % _kind] = PLAIN_HELD
READ = "return JSON.stringify({y: scrollY, seen: window.seen, now: performance.now()});"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path.split("?")[0])
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if not self.path.startswith("/plain"):
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len((body or "").encode("utf-8"))))
        self.end_headers()
        self.wfile.write((body or "").encode("utf-8"))

    def log_message(self, *args):
        pass


def serve():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % server.server_address[1]


def measure(driver, base):
    """driver: goto(path), move(dx, dy) pointer to the centre plus (dx, dy), notch(), read()."""
    def settle():
        driver.goto(base + "/tall")
        time.sleep(0.3)
        driver.move(3)
        time.sleep(0.15)
        driver.move(0)
        time.sleep(1.7)  # past mousewheel.transaction.timeout of the run before

    def spin(rng):
        for i in range(3):
            if i:
                time.sleep(rng.uniform(0.018, 0.045))
            driver.notch()

    def report(label, runs):
        med = lambda xs: sorted(xs)[len(xs) // 2] if xs else None
        row = {
            "mode": MODE, "arm": ARM, "case": label, "n": len(runs),
            "y": dict(collections.Counter(r["y"] for r in runs)),
            "events": dict(collections.Counter(len(r["seen"]) for r in runs)),
            "prevented_of_events": dict(collections.Counter("".join("P" if s[2] else ("c" if s[1] else "-") for s in r["seen"]) for r in runs)),
            "deltaY": dict(collections.Counter(s[3] for r in runs for s in r["seen"])),
            "ms_after_load_or_wheel_med": med([r["dt"] for r in runs]),
        }
        print("R " + json.dumps(row), flush=True)
        with open("wheel79-%s-%s-%s.jsonl" % (ARM, PART, MODE), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"row": row, "runs": runs}) + "\n")

    def spin_burst(rng):
        for _ in range(3):
            driver.notch()

    if PART == "f420p":
        driver.move(0)  # retail: the system pointer has to be on the page; ours: kept at the same place
        for label, kind, before in (("fresh, plain pages", "plain", False), ("after tall, plain pages", "plain", True),
                                    ("after tall, no-store pages", "ns", True), ("after tall, plain pages, again", "plain", True)):
            ys, gaps = [], []
            for rep in range(N):
                rng = random.Random(rep)
                time.sleep(2)
                last = time.perf_counter()
                if before:
                    driver.goto(base + "/%s-tall" % kind)
                    spin(rng)
                    last = time.perf_counter()
                    seen, y = None, -1
                    while seen != y:
                        time.sleep(0.1)
                        seen, y = y, json.loads(driver.read())["y"]
                driver.goto(base + "/%s-held" % kind)
                gaps.append(round((time.perf_counter() - last) * 1000))
                spin(rng)
                time.sleep(0.8)
                ys.append(json.loads(driver.read())["y"])
            row = {"mode": MODE, "arm": ARM, "case": label, "n": N, "y": dict(collections.Counter(ys)),
                   "ms_since_last_notch_med": sorted(gaps)[N // 2]}
            print("R " + json.dumps(row), flush=True)
            with open("wheel79-%s-%s-%s.jsonl" % (ARM, PART, MODE), "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"row": row, "ys": ys}) + "\n")
    elif PART == "f420v":
        # (label, wheel on the tall page first, pointer at the corner as Selenium's scroll_by_amount, no pause between notches,
        # wait for the tall page to stop then go at once)
        cases = (("fresh", False, False, False, False), ("paced centre", True, False, False, False),
                 ("burst centre", True, False, True, False), ("burst corner", True, True, True, False),
                 ("burst corner, go at scroll end", True, True, True, True))
        for label, before, corner, burst, at_end in cases:
            runs = []
            turn = spin_burst if burst else spin
            for rep in range(N):
                rng = random.Random(rep)
                settle()
                if corner:
                    driver.move(2 - CENTRE[0], 2 - CENTRE[1])
                    time.sleep(1.7)
                if before:
                    turn(rng)
                last = time.perf_counter()
                if at_end:
                    seen, y = None, -1
                    while seen != y:
                        time.sleep(0.1)
                        seen, y = y, json.loads(driver.read())["y"]
                else:
                    time.sleep(0.2)
                driver.goto(base + "/held")
                dt = round((time.perf_counter() - last) * 1000)
                turn(rng)
                time.sleep(1.2)
                got = json.loads(driver.read())
                got["dt"] = dt
                runs.append(got)
            report(label, runs)
    elif PART == "f420":
        for label, pause, wheel_before in (("fresh", 0.2, False), ("held pause 0.2", 0.2, True), ("held pause 1", 1.0, True),
                                           ("held pause 2", 2.0, True), ("held pause 5", 5.0, True)):
            runs = []
            for rep in range(N):
                rng = random.Random(rep)
                settle()
                if wheel_before:
                    spin(rng)
                last = time.perf_counter()
                time.sleep(pause)
                driver.goto(base + "/held")
                dt = round((time.perf_counter() - last) * 1000)
                spin(rng)
                time.sleep(1.2)
                got = json.loads(driver.read())
                got["dt"] = dt
                runs.append(got)
            report(label, runs)
    else:
        for label, wait in (("busy right after load", 0.0), ("busy 1 s after load", 1.0)):
            runs = []
            for rep in range(N):
                rng = random.Random(rep)
                settle()
                driver.goto(base + "/busy")
                loaded = time.perf_counter()
                time.sleep(wait)
                dt = round((time.perf_counter() - loaded) * 1000)
                spin(rng)
                time.sleep(2.5)
                got = json.loads(driver.read())
                got["dt"] = dt
                runs.append(got)
            report(label, runs)


def retail(base):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from ime_retail_measure import mouse_click, user32
    from wheel_retail_measure import clear_the_desktop, move, notch, script
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    user32.SetProcessDPIAware()
    with RetailSession(retail_executable(), 1.0) as session:
        session.set_inner_size((800, 500))
        marionette = RetailDriver(session)
        marionette.goto(base + "/tall")
        origin = marionette.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
""")
        dpr = origin["dpr"]
        clear_the_desktop()
        mouse_click((origin["x"] + 700) * dpr, (origin["y"] + 450) * dpr)
        time.sleep(1)

        class Driver:
            def goto(self, url):
                marionette.goto(url)

            def move(self, dx, dy=0):
                move((origin["x"] + CENTRE[0] + dx) * dpr, (origin["y"] + CENTRE[1] + dy) * dpr)

            def notch(self):
                notch()

            def read(self):
                return script(session, READ)

        measure(Driver(), base)


def ours(base):
    from invisible_playwright import InvisiblePlaywright

    binary = os.environ.get("INVPW_BINARY_PATH")
    kwargs = {"binary_path": binary} if binary else {}
    with InvisiblePlaywright(headless=MODE == "headless", humanize=False, **kwargs) as browser:
        context = browser.new_context(viewport={"width": 800, "height": 500})
        page = context.new_page()

        class Driver:
            def goto(self, url):
                page.goto(url, wait_until="load")

            def move(self, dx, dy=0):
                page.mouse.move(CENTRE[0] + dx, CENTRE[1] + dy)

            def notch(self):
                page.mouse.wheel(0, 100)

            def read(self):
                return page.evaluate("() => { %s }" % READ)

        print("BROWSER " + browser.version, flush=True)
        measure(Driver(), base)


if __name__ == "__main__":
    (retail if ARM == "retail" else ours)(serve())
