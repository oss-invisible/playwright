# Temporary, never merged: event.timeStamp against performance.now() in the top document and in a frame of another site, ours and retail 159.
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, "tests")

from _fission_frames import Sites, assert_other_process  # noqa: E402
from _retail_reference import RetailSession, retail_executable  # noqa: E402

TYPES = ["mousemove", "mousedown", "mouseup", "click", "keydown", "keyup", "wheel"]
LISTEN = ("<script>window.__r=[];for(const t of %s)addEventListener(t,e=>{const now=performance.now();"
          "window.__r.push([t,e.timeStamp,now,performance.timeOrigin,Date.now(),e.isTrusted]);},{capture:true,passive:true});</script>") % json.dumps(TYPES)
STYLE = "<!doctype html><meta charset=utf-8><style>html,body{margin:0;padding:0;width:100%;height:100%;overflow:hidden}iframe{position:absolute;left:0;top:0;width:300px;height:220px;border:0}</style>"
PLACES = ("main", "frame")


def point(place, i):
    x0, y0 = (340, 40) if place == "main" else (40, 40)
    return x0 + (i % 20) * 7, y0 + (i % 9) * 11


def run_cycles(arm, cycles):
    """The same acts for every arm; the records of both documents, in the order of the acts."""
    out = []
    for i in range(cycles):
        for place in PLACES:
            x, y = point(place, i)
            arm.move(x, y)
            arm.click(x, y)
            arm.key()
            arm.wheel(x, y)
            got = []
            other = "frame" if place == "main" else "main"
            end = time.monotonic() + 3.0
            while True:
                for doc in (other, place):      # a pointer on its way leaves the other document first
                    got += [[doc, place, i] + r for r in arm.take(doc)]
                if any(r[3] == "wheel" for r in got) or time.monotonic() > end:
                    break
                time.sleep(0.01)
            out += got
    return out


class Ours:
    def __init__(self, page, frame):
        self.page, self.frame = page, frame

    def move(self, x, y):
        self.page.mouse.move(x, y)

    def click(self, x, y):
        self.page.mouse.down()
        self.page.mouse.up()

    def key(self):
        self.page.keyboard.press("a")

    def wheel(self, x, y):
        self.page.mouse.wheel(0, 10)

    def take(self, doc):
        return (self.page.main_frame if doc == "main" else self.frame).evaluate("() => window.__r.splice(0)")


class Retail:
    def __init__(self, session):
        self.s = session
        self.keys_in_frame = False
        self.place_x = 340

    def script(self, js, context="content"):
        return self.s.call(context, "WebDriver:ExecuteScript", {"script": js, "args": []})["value"]

    def in_frame(self, fn):
        found = self.s.call("content", "WebDriver:FindElement", {"using": "css selector", "value": "iframe"})["value"]
        self.s.call("content", "WebDriver:SwitchToFrame", {"id": found})
        try:
            return fn()
        finally:
            self.s.call("content", "WebDriver:SwitchToParentFrame", {})

    def act(self, source):
        self.s.call("content", "WebDriver:PerformActions", {"actions": [source]})

    def placed(self, fn):
        # Marionette gives a pointer action to the document of the current context only; the frame is at (0,0), so the point is the same number there
        return self.in_frame(fn) if self.place_x < 300 else fn()

    def pointer(self, actions):
        self.placed(lambda: self.act({"type": "pointer", "id": "m", "parameters": {"pointerType": "mouse"}, "actions": actions}))

    def move(self, x, y):
        self.place_x = x
        self.pointer([{"type": "pointerMove", "duration": 0, "x": x, "y": y, "origin": "viewport"}])

    def click(self, x, y):
        self.pointer([{"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0}])

    def key(self):
        press = lambda: self.act({"type": "key", "id": "k", "actions": [{"type": "keyDown", "value": "a"}, {"type": "keyUp", "value": "a"}]})
        if self.keys_in_frame and self.place_x < 300:
            self.in_frame(press)
        else:
            press()

    def wheel(self, x, y):
        self.placed(lambda: self.act({"type": "wheel", "id": "w", "actions": [{"type": "scroll", "x": x, "y": y, "deltaX": 0, "deltaY": 10, "duration": 0, "origin": "viewport"}]}))

    def take(self, doc):
        js = "const w = window.wrappedJSObject || window; return JSON.stringify(w.__r.splice(0));"
        value = self.script(js) if doc == "main" else self.in_frame(lambda: self.script(js))
        return json.loads(value)


def ours_arm(sites, cycles, humanize):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=os.environ["INVPW_BINARY_PATH"], humanize=humanize, headless=True) as browser:
        page = browser.new_page()
        page.set_default_timeout(30000)
        page.goto(sites.url("A", "/top"), wait_until="load")
        frame = page.frames[1]
        assert frame.url.startswith(sites.origin["B"]), frame.url
        assert_other_process(page.main_frame, frame)
        for doc in (page.main_frame, frame):
            doc.evaluate("() => window.__r.splice(0)")
        return run_cycles(Ours(page, frame), cycles)


def retail_arm(sites, cycles):
    with RetailSession(retail_executable(), 1.0) as session:
        arm = Retail(session)
        session.call("content", "WebDriver:Navigate", {"url": sites.url("A", "/top")})
        time.sleep(2.0)
        pids = arm.script("const b = gBrowser.selectedBrowser.browsingContext; return [b.currentWindowGlobal.osPid, b.children[0].currentWindowGlobal.osPid];", context="chrome")
        print("retail pids of the top document and of the frame:", pids)
        assert pids[0] != pids[1], pids
        arm.move(60, 60)
        arm.click(60, 60)
        arm.take("frame")
        arm.key()
        time.sleep(0.5)
        arm.keys_in_frame = not any(r[0] == "keydown" for r in arm.take("frame"))
        print("retail keys sent from the frame context:", arm.keys_in_frame)
        time.sleep(0.5)
        arm.take("main"), arm.take("frame")
        return run_cycles(arm, cycles)


def report(name, rows):
    # row: [doc, place, cycle, type, timeStamp, now, timeOrigin, Date.now, isTrusted]
    print("\n=== %s: %d events" % (name, len(rows)))
    stray = sum(1 for r in rows if r[0] != r[1])
    untrusted = sum(1 for r in rows if not r[8])
    print("events of the other document than the one acted on: %d; untrusted: %d" % (stray, untrusted))
    print("doc   type       n    d=now-ts median     min      max   d<0  ts<0")
    for doc in PLACES:
        for t in TYPES + ["all"]:
            sel = [r for r in rows if r[0] == doc and (t == "all" or r[3] == t)]
            if not sel:
                print("%-5s %-9s 0" % (doc, t))
                continue
            d = [r[5] - r[4] for r in sel]
            print("%-5s %-9s %4d  %14.3f %8.3f %8.3f %5d %5d" % (doc, t, len(sel), statistics.median(d), min(d), max(d),
                  sum(1 for v in d if v < 0), sum(1 for r in sel if r[4] < 0)))
    for doc in PLACES:
        sel = [r for r in rows if r[0] == doc]
        back = [(a[3], b[3], round(b[4] - a[4], 3)) for a, b in zip(sel, sel[1:]) if b[4] < a[4]]
        print("%s: timeStamp goes back inside the document %d times, worst %s" % (doc, len(back), sorted(back, key=lambda v: v[2])[:4]))
    cross = {}
    for a, b in zip(rows, rows[1:]):
        step = (b[6] + b[4]) - (a[6] + a[4])
        kind = "same doc" if a[0] == b[0] else "%s->%s" % (a[0], b[0])
        k = cross.setdefault(kind, [0, 0, 0.0, []])
        k[0] += 1
        if step < -0.05:
            k[1] += 1
            k[2] = min(k[2], step)
            k[3].append("%s>%s" % (a[3], b[3]))
    for kind, (n, bad, worst, pairs) in sorted(cross.items()):
        common = sorted({p: pairs.count(p) for p in pairs}.items(), key=lambda v: -v[1])[:4]
        print("order by timeOrigin+timeStamp, %s: %d pairs, %d go back (worst %.3f ms) %s" % (kind, n, bad, worst, common))
    wall = [r[7] - (r[6] + r[4]) for r in rows]
    for doc in PLACES:
        w = [v for v, r in zip(wall, rows) if r[0] == doc]
        if w:
            print("%s: Date.now() - (timeOrigin+timeStamp) median %.3f min %.3f max %.3f" % (doc, statistics.median(w), min(w), max(w)))


def main():
    out = Path("out")
    out.mkdir(exist_ok=True)
    with Sites() as sites:
        sites.route("A", "/top", STYLE + LISTEN + '<body><iframe src="%s"></iframe>' % sites.url("B", "/frame"))
        sites.route("B", "/frame", STYLE + LISTEN + "<body>")
        arms = [("retail", lambda: retail_arm(sites, 200))]
        failed = []
        for name, fn in arms:
            try:
                rows = fn()
                (out / (name + ".json")).write_text(json.dumps(rows), encoding="utf-8")
                report(name, rows)
            except Exception as error:
                failed.append(name)
                print("ARM FAILED", name, repr(error)[:2000])
            sys.stdout.flush()
        if failed:
            sys.exit(1)


if __name__ == "__main__":
    main()
