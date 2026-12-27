"""TEMPORARY probe, never merged: where the longest gap between two setTimeout(0) turns (F372) comes from. Every arm opens a new WINDOW of the same content size, loads the same
page and reads the same numbers; the arms differ in one thing from the arm before.

    python scripts/tt/gap.py <engine> <engine preloaded> <engine preloaded, no actor> <engine preloaded, no agents> <out.json>
"""
import ctypes
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run                                              # noqa: E402 - the page, its server and the Marionette client of the F372 probe
from _retail_reference import RetailSession, retail_executable          # noqa: E402
from _stock_twin import RETAIL_FOCUS_PREFS              # noqa: E402

from invisible_playwright import InvisiblePlaywright    # noqa: E402

ROUNDS = int(os.environ.get("ROUNDS", "40"))
SIZE = (1280, 720)
READ = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {dcl: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd, gap: window.probe.gap,
          long_tasks: window.probe.longTasks.reduce((a, b) => a + b, 0), reduce: matchMedia('(prefers-reduced-motion: reduce)').matches,
          inner: [innerWidth, innerHeight], outer: [outerWidth, outerHeight], screen: [screen.width, screen.height], dpr: devicePixelRatio,
          visibility: document.visibilityState, focus: document.hasFocus()}; })()"""
RESIZE = """const [w, h] = arguments;
const windows = Array.from(Services.wm.getEnumerator("navigator:browser"));
const win = windows[windows.length - 1];
if (win.windowState !== win.STATE_NORMAL) win.restore();
win.focus();
win.moveTo(0, 0);
const box = win.gBrowser.selectedBrowser;
win.resizeBy(w - box.clientWidth, h - box.clientHeight);"""


def real_window():
    """The size and class of the window Windows has in front: what the screen really holds, next to what the page reads."""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    rect, cls = wintypes.RECT(), ctypes.create_unicode_buffer(64)
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    user32.GetClassNameW(hwnd, cls, 64)
    return [rect.right - rect.left, rect.bottom - rect.top, cls.value]


def resize(call):
    for _ in range(2):          # the second pass corrects what the first one could not know
        call("chrome", "WebDriver:ExecuteScript", {"script": RESIZE, "args": list(SIZE)})
        time.sleep(0.25)


def caller(marionette):
    """``call(context, command, params)`` on a Marionette connection, as RetailSession has it."""
    said = []

    def call(context, command, params):
        if said[-1:] != [context]:
            marionette.call("Marionette:SetContext", {"value": context})
            said.append(context)
        return marionette.call(command, params)
    return call


class Marionette:
    """A new window opened and navigated by Marionette (retail, or ours where nothing of the client is in the page)."""

    def __init__(self, call):
        self.call, self.handle = call, None
        self.first = call("content", "WebDriver:GetWindowHandle", {})["value"]

    def switch(self, handle):
        self.call("content", "WebDriver:SwitchToWindow", {"handle": handle, "name": handle, "focus": True})

    def open(self, url):
        self.handle = self.call("content", "WebDriver:NewWindow", {"type": "window", "focus": True})["handle"]
        self.switch(self.handle)
        resize(self.call)
        self.call("content", "WebDriver:Navigate", {"url": url})

    def read(self):
        self.switch(self.handle)
        row = json.loads(self.call("content", "WebDriver:ExecuteScript", {"script": "return JSON.stringify(%s);" % READ, "args": []})["value"])
        row["real"] = real_window()
        return row

    def close(self):
        self.switch(self.handle)
        self.call("content", "WebDriver:CloseWindow", {})
        self.switch(self.first)


class Worker:
    """The product in its own process (gap_worker.py), with a Marionette connection to it."""

    def __init__(self, binary, port, desktop):
        env = dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1")
        self.p = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "gap_worker.py"), binary, str(port), desktop],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        assert self.reply() == "ready"
        marionette = run.webfont_probe._Marionette(port)
        marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
        self.call = caller(marionette)

    def reply(self):
        line = self.p.stdout.readline()
        assert line, "the worker ended, exit %r" % self.p.poll()
        return json.loads(line)

    def send(self, **cmd):
        self.p.stdin.write(json.dumps(cmd) + "\n")
        self.p.stdin.flush()
        return self.reply()

    def quit(self):
        self.p.stdin.write(json.dumps({"do": "quit"}) + "\n")
        self.p.stdin.flush()
        self.p.wait(timeout=60)


class Client:
    """A new page of the product's own client."""

    def __init__(self, worker):
        self.w = worker

    def open(self, url):
        self.w.send(do="new")
        resize(self.w.call)
        self.w.send(do="goto", url=url)

    def read(self):
        return self.w.send(do="read", read=READ)

    def close(self):
        self.w.send(do="close")


def product_profile(binary):
    """The user.js of a profile the product made and the environment it starts its browser with. Only NAMES are printed."""
    profile = tempfile.mkdtemp(prefix="invpw-gap-")
    session = InvisiblePlaywright(seed=42, pin={"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}, binary_path=binary, headless=False, humanize=False,
                                  profile_dir=profile, extra_prefs=dict(RETAIL_FOCUS_PREFS))
    with session:
        env = dict(session._build_env(session._build_prefs()))
    prefs = {}
    for line in Path(profile, "user.js").read_text(encoding="utf-8").splitlines():
        if line.startswith("user_pref("):
            name, value = json.loads("[" + line[len("user_pref("):line.rindex(")")] + "]")
            prefs[name] = value
    prefs.pop("marionette.port", None)
    print("PRODUCT prefs %d; environment names it adds or changes: %s; drops: %s" % (
        len(prefs), sorted(k for k, v in env.items() if os.environ.get(k) != v), sorted(k for k in os.environ if k not in env)), flush=True)
    print("PREF NAMES %s" % " ".join(sorted(prefs)), flush=True)
    return prefs, env


def retail_like(executable, prefs, env=None):
    """A RetailSession of ``executable``; with ``env``, the browser is started in that environment."""
    saved = dict(os.environ)
    if env is not None:
        os.environ.clear()
        os.environ.update(env)
    try:
        return RetailSession(executable, 1.0, prefs=prefs).__enter__()
    finally:
        if env is not None:
            os.environ.clear()
            os.environ.update(saved)


def main():
    engine, preloaded, noactor, noagents, out = sys.argv[1:6]
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    product, product_env = product_profile(engine)
    both = dict(product, **RETAIL_FOCUS_PREFS)
    bare = dict(RETAIL_FOCUS_PREFS)
    wanted = {
        "1 retail": (retail_executable(), dict(RETAIL_FOCUS_PREFS), None),
        "3a ours, no pipe, product prefs, product env": (preloaded, both, product_env),
        "3c ours, no pipe, no product prefs, product env": (preloaded, bare, product_env),
        "3d ours, no pipe, product prefs, no env": (preloaded, both, None),
        "3e ours, no pipe, no product prefs, no env": (preloaded, bare, None),
    }
    sessions, drivers, workers = [], {}, []
    for arm, (executable, prefs, env) in wanted.items():
        try:
            session = retail_like(executable, prefs, env)
        except Exception as error:              # a combination our binary refuses to start in: said, and left out
            print("ARM NOT STARTED %s: %s" % (arm, type(error).__name__), flush=True)
            continue
        sessions.append(session)
        drivers[arm] = Marionette(session.call)
    assert "1 retail" in drivers and len(drivers) > 2, sorted(drivers)
    site = run.Site("127.0.0.1")
    rows, order = [], list(drivers)
    try:
        for n in range(1, ROUNDS + 1):
            for arm in order[n % len(order):] + order[:n % len(order)]:
                drivers[arm].open(site.url(n))
                time.sleep(2.3)
                row = drivers[arm].read()
                row.update(arm=arm, round=n)
                rows.append(row)
                print(json.dumps(row), flush=True)
                drivers[arm].close()
                time.sleep(1.0)
    finally:
        Path(out).write_text(json.dumps(rows, indent=1), encoding="utf-8")
        for worker in workers:
            worker.quit()
        for session in sessions:
            session.__exit__(None, None, None)
    print("TABLE arm | n | gap ms median | dcl ms | load ms | long tasks ms | inner | outer | screen | visibility | focus")
    for arm in order:
        mine = [r for r in rows if r["arm"] == arm]
        med = lambda k: round(statistics.median(r[k] for r in mine), 1)
        seen = lambda k: sorted({str(r[k]) for r in mine})
        print("TABLE %s | %d | %s | %s | %s | %s | %s | %s | %s | %s | %d" % (arm, len(mine), med("gap"), med("dcl"), med("load"), med("long_tasks"),
              seen("inner"), seen("outer"), seen("screen"), seen("visibility"), sum(r["focus"] for r in mine)))
    bad = {arm: sorted({str((r["inner"], r["reduce"], r["dpr"])) for r in rows if r["arm"] == arm}) for arm in order}
    if len({tuple(v) for v in bad.values()}) != 1:
        print("DIFFERENT inner size, motion or dpr between arms: %s" % bad, flush=True)
        sys.exit(1)
    print("SAME inner size, motion and dpr on every arm: %s" % bad[order[0]], flush=True)


if __name__ == "__main__":
    main()
