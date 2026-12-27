"""Temporary probe of F515, never merged.

A page takes, at every frame, one number each of requestAnimationFrame, setTimeout, setInterval and requestIdleCallback and posts them to its own
server. In a Firefox used by a person the numbers go up by one per call, because each counter belongs to the document and only the page calls it. An
extra number means somebody else called on the page's window. The driver names the action it is doing; the server stamps each record with it.

``python counters.py ours``   drives the product (the installed invisible_playwright, or the tree's one) through the client's commands.
``python counters.py retail`` drives the retail Firefox of INVPW_RETAIL_FIREFOX with xdotool, as a person would (Linux, inside xvfb).
"""
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"""<!doctype html><meta charset=utf-8><title>counters</title>
<style>body{margin:0;height:4000px;font:16px sans-serif} #b,#i,#h,#far{position:absolute;left:40px;width:300px;height:60px}
#b{top:40px} #i{top:140px} #h{top:240px;background:#ccc} #far{top:3000px}</style>
<button id=b>button</button><input id=i><div id=h>hover me</div><button id=far>far</button>
<script>
let n = 0;
// what the page saw of the input: the control of the arm, a click that never landed says nothing. Listeners take no number.
const seen = {mousedown: 0, mouseup: 0, click: 0, keydown: 0, wheel: 0};
for (const type in seen) addEventListener(type, () => seen[type]++, true);
function frame() {
  const r = requestAnimationFrame(frame);
  const t = setTimeout(function () {}, 60000); clearTimeout(t);
  const v = setInterval(function () {}, 60000); clearInterval(v);
  const d = requestIdleCallback(function () {}); cancelIdleCallback(d);
  fetch("/log", {method: "POST", body: JSON.stringify([n++, r, t, v, d, window.mozInnerScreenX, window.mozInnerScreenY, devicePixelRatio, Object.values(seen)])});
}
requestAnimationFrame(frame);
</script>
"""

ROWS = []
MISSING = []
PHASE = ["load"]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        body = PAGE if self.path == "/" else b""
        self.send_response(200 if self.path == "/" else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        row = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ROWS.append((PHASE[0], row))
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % server.server_address[1]


def step(name, action):
    """One phase: a quiet gap, the action, and what it leaves for 0.6 s after it returned."""
    PHASE[0] = "gap before " + name
    time.sleep(0.4)
    PHASE[0] = name
    try:
        action()
    except Exception as exc:  # the action is only the stimulus; what it moved is read from the page
        print("action %s raised %s: %s" % (name, type(exc).__name__, str(exc).splitlines()[0][:150]))
    time.sleep(0.6)


def wait_rows(minimum, limit=60):
    end = time.monotonic() + limit
    while len(ROWS) < minimum:
        if time.monotonic() > end:
            raise SystemExit("BROKEN: the page posted %d records in %d s" % (len(ROWS), limit))
        time.sleep(0.1)


def explain(directory):
    """Who took the missing timer numbers: the engine's own log of each setTimeout, by number, delay and process."""
    made = re.compile(r"Set(Timeout|Interval)\(TimeoutManager=(\S+), timeout=\S+, delay=(-?\d+),.*returned timeout ID (\d+)")
    entries, names = [], sorted(os.listdir(directory))
    for name in names:
        with open(os.path.join(directory, name), encoding="utf-8", errors="replace") as handle:
            for line in handle:
                found = made.search(line)
                if found:
                    entries.append((name, line[:30]) + found.groups())
    print("LOG %d files, %d timers made" % (len(names), len(entries)))
    managers = collections.Counter((entry[0], entry[3]) for entry in entries if entry[4] == "60000")
    for manager, count in managers.most_common(1):
        print("LOG the page's manager %s made %d" % (manager, count))
        mine = {int(e[5]): e for e in entries if (e[0], e[3]) == manager}
        for phase, number in MISSING[:40]:
            entry = mine.get(number)
            print("LOG %-24s id %-7d %s" % (phase, number, "not in the log" if entry is None else "delay %s Set%s at %s" % (entry[4], entry[2], entry[1])))
    for entry in entries:
        if entry[4] == "200":
            print("LOG a 200 ms timer, number %s of %s, at %s" % (entry[5], entry[3], entry[1]))
    other = collections.Counter(entry[4] for entry in entries if entry[4] != "60000")
    print("LOG delays of every other timer: %s" % other.most_common(12))


def report(arm):
    rows = sorted(ROWS, key=lambda item: item[1][0])
    numbers = [row[0] for _, row in rows]
    lost = (numbers[-1] - numbers[0] + 1) - len(numbers)
    last, extra, order, frames = {}, {}, [], {}
    got, before = {}, [0, 0, 0, 0, 0]
    for phase, row in rows:
        if phase not in order:
            order.append(phase)
            extra[phase] = {"raf": 0, "timer": 0, "ric": 0}
        frames[phase] = frames.get(phase, 0) + 1
        got.setdefault(phase, [0, 0, 0, 0, 0])
        got[phase] = [total + now - then for total, now, then in zip(got[phase], row[8], before)]
        before = row[8]
        for kind, value in (("raf", row[1]), ("timer", row[2]), ("timer", row[3]), ("ric", row[4])):
            if kind in last:
                extra[phase][kind] += value - last[kind] - 1
                if kind == "timer":
                    MISSING.extend((phase, number) for number in range(last[kind] + 1, value))
            last[kind] = value
    print("ARM %s: %d records, %d lost" % (arm, len(rows), lost))
    marked = []
    for phase in order:
        e = extra[phase]
        print("  %-34s frames=%-4d extra raf=%-5d timer=%-5d ric=%-3d down/up/click/key/wheel=%s" % (phase, frames[phase], e["raf"], e["timer"], e["ric"], got[phase]))
        if any(e.values()):
            marked.append(phase)
    if lost:
        raise SystemExit("BROKEN: %d records lost, the extras cannot be read" % lost)
    if not got.get("click", [0, 0, 0])[2]:
        raise SystemExit("BROKEN: the page saw no click in the click phase, so this arm proves nothing")
    print("ARM %s: %s" % (arm, "MARKED by " + ", ".join(marked) if marked else "NO extra number"))
    return 1 if marked else 0


def ours(url):
    from invisible_playwright import InvisiblePlaywright

    binary = os.environ["INVPW_BINARY_PATH"] if os.environ.get("INVISIBLE_SEAL_FILE") else None  # the candidate is a local seal
    trace = tempfile.mkdtemp(prefix="mozlog-")
    os.environ.update(MOZ_LOG="Timeout:4,timestamp", MOZ_LOG_FILE=os.path.join(trace, "t"))
    with InvisiblePlaywright(seed=42, headless=False, binary_path=binary) as browser:
        page = browser.new_page()
        page.goto(url)
        wait_rows(60)
        step("idle", lambda: time.sleep(2))
        step("evaluate value", lambda: page.evaluate("1+1"))
        step("evaluate with setTimeout", lambda: page.evaluate("() => new Promise(r => setTimeout(r, 30))"))
        step("evaluate with rAF", lambda: page.evaluate("() => new Promise(r => requestAnimationFrame(() => r()))"))
        step("evaluate with rIC", lambda: page.evaluate("() => new Promise(r => requestIdleCallback(() => r(), {timeout: 200}))"))
        step("queries", lambda: (page.locator("#b").bounding_box(), page.locator("#h").is_visible(),
                                 page.locator("#i").get_attribute("id"), page.locator("div").count(), page.locator("#h").text_content()))
        step("wait_for visible", lambda: page.locator("#h").wait_for(state="visible"))
        step("wait_for never", lambda: page.locator("#never").wait_for(timeout=1000))
        step("wait_for_selector", lambda: page.wait_for_selector("#h"))
        step("wait_for_function", lambda: page.wait_for_function("() => document.title === 'counters'"))
        step("hover", lambda: page.locator("#h").hover())
        step("click", lambda: page.locator("#b").click())
        step("click again", lambda: page.locator("#b").click())
        step("fill", lambda: page.locator("#i").fill("hello"))
        step("keyboard.type", lambda: page.keyboard.type("abc", delay=20))
        step("press_sequentially", lambda: page.locator("#i").press_sequentially("ab"))
        step("mouse.move and click", lambda: (page.mouse.move(10, 10), page.mouse.click(190, 70)))
        step("mouse.wheel", lambda: page.mouse.wheel(0, 300))
        step("scroll_into_view_if_needed", lambda: page.locator("#far").scroll_into_view_if_needed())
        step("click far", lambda: page.locator("#far").click())
        step("screenshot", lambda: page.screenshot())
        step("element screenshot", lambda: page.locator("#far").screenshot())
        step("idle after", lambda: time.sleep(2))
        PHASE[0] = "end"
        sys.stdout.flush()
    status = report("ours")
    explain(trace)
    return status


def retail(url):
    firefox = os.environ["INVPW_RETAIL_FIREFOX"]
    profile = tempfile.mkdtemp(prefix="counters-")
    prefs = {
        "browser.shell.checkDefaultBrowser": False, "browser.startup.homepage_override.mstone": "ignore",
        "browser.aboutwelcome.enabled": False, "trailhead.firstrun.didSeeAboutWelcome": True,
        "datareporting.policy.dataSubmissionEnabled": False, "toolkit.telemetry.reportingpolicy.firstRun": False,
        "app.update.disabledForTesting": True, "startup.homepage_welcome_url": "about:blank",
        "startup.homepage_welcome_url.additional": "", "browser.startup.firstrunSkipsHomepage": True,
        # A fresh official build opens a terms-of-use dialog over the page, and xdotool's input never reaches it.
        "termsofuse.bypassNotification": True, "browser.preonboarding.enabled": False,
        "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    }
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as handle:
        for name, value in prefs.items():
            handle.write("user_pref(%s, %s);\n" % (json.dumps(name), json.dumps(value)))
    trace = tempfile.mkdtemp(prefix="mozlog-")
    log_env = dict(os.environ, MOZ_LOG="Timeout:4,timestamp,sync", MOZ_LOG_FILE=os.path.join(trace, "t"))
    wm = subprocess.Popen(["openbox"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = None
    try:
        browser = subprocess.Popen([firefox, "-no-remote", "-profile", profile, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=log_env)
        wait_rows(60)

        def xdo(*args):
            subprocess.run(["xdotool"] + [str(a) for a in args], check=True, timeout=30)

        def point(x, y):
            row = ROWS[-1][1]
            return int(round((row[5] + x) * row[7])), int(round((row[6] + y) * row[7]))

        xdo("search", "--sync", "--onlyvisible", "--name", "counters", "windowactivate", "--sync")
        time.sleep(1)
        step("idle", lambda: time.sleep(2))
        step("hover", lambda: xdo("mousemove", "--sync", *point(190, 270)))
        step("click", lambda: (xdo("mousemove", "--sync", *point(190, 70)), xdo("click", 1)))
        step("type", lambda: (xdo("mousemove", "--sync", *point(190, 170)), xdo("click", 1), xdo("type", "--delay", "50", "hello")))
        step("key Tab", lambda: xdo("key", "Tab"))
        step("wheel down", lambda: (xdo("mousemove", "--sync", *point(400, 200)), xdo("click", "--repeat", 3, "--delay", 120, 5)))
        step("wheel up", lambda: xdo("click", "--repeat", 6, "--delay", 120, 4))
        step("idle after", lambda: time.sleep(2))
        PHASE[0] = "end"
        status = report("retail")
        explain(trace)
        return status
    finally:
        if browser is not None:
            browser.terminate()
            try:
                browser.wait(30)
            except subprocess.TimeoutExpired:
                browser.kill()
        wm.terminate()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    address = serve()
    sys.exit(ours(address) if sys.argv[1] == "ours" else retail(address))
