"""Study only: what one notch of the mouse wheel is for a page, on the retail Firefox with real system input (SendInput, WHEEL 120), and what page.mouse.wheel of the published browser of ours is. No verdict.

A tall page and a box that scrolls. The page reads each wheel event in two orders (deltaY before deltaMode, and after), because Firefox answers
deltaY in pixels to a page that has not read deltaMode. The positions of the scroll are sampled at each animation frame.
"""
import ctypes
from ctypes import wintypes
import http.server
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ime_retail_measure import INPUT, MOUSEINPUT, UNION, mouse_click, send, user32  # noqa: E402
from _retail_reference import RetailDriver, RetailSession, retail_executable  # noqa: E402

PAGE = """<!doctype html><meta charset=utf-8><title>wheel</title><body style="margin:0;height:8000px">
<div id=box style="position:absolute;left:20px;top:20px;width:300px;height:250px;overflow:auto;background:#ddd"><div style="height:8000px">box</div></div>
<script>
window.__order = 'delta';
window.__log = [];
window.__frames = [];
window.__scrolls = 0;
window.__moves = [];
addEventListener('mousemove', e => window.__moves.push([e.clientX, e.clientY, e.screenX, e.screenY]), {capture: true});
const box = document.getElementById('box');
function wheel(e) {
  const r = {type: e.type, t: e.timeStamp, target: e.target === box || box.contains(e.target) ? 'box' : 'root'};
  if (window.__order === 'mode') r.deltaMode = e.deltaMode;
  r.deltaY = e.deltaY; r.deltaX = e.deltaX; r.deltaZ = e.deltaZ;
  r.deltaMode = e.deltaMode;
  r.deltaYAfterMode = e.deltaY;
  r.wheelDelta = e.wheelDelta; r.wheelDeltaY = e.wheelDeltaY; r.wheelDeltaX = e.wheelDeltaX;
  r.detail = e.detail; r.cancelable = e.cancelable;
  window.__log.push(r);
}
for (const type of ['wheel', 'mousewheel']) addEventListener(type, wheel, {capture: true, passive: true});
addEventListener('DOMMouseScroll', e => window.__log.push({type: e.type, t: e.timeStamp, detail: e.detail, axis: e.axis}), {capture: true, passive: true});
addEventListener('scroll', () => window.__scrolls++, {capture: true, passive: true});
function frame(t) {
  const last = window.__frames[window.__frames.length - 1];
  if (!last || last[1] !== window.scrollY || last[2] !== box.scrollTop) window.__frames.push([t, window.scrollY, box.scrollTop]);
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
window.__reset = order => { window.__order = order; scrollTo({top: 0, behavior: 'instant'}); box.scrollTop = 0; };
window.__clear = () => { window.__log = []; window.__frames = []; window.__scrolls = 0; };
window.__seen = () => JSON.stringify({moves: window.__moves.length, last: window.__moves[window.__moves.length - 1] || null, focus: document.hasFocus(), screen: [screen.width, screen.height]});
window.__read = () => JSON.stringify({events: window.__log, frames: window.__frames, scrolls: window.__scrolls, rootY: window.scrollY, boxY: box.scrollTop, dpr: devicePixelRatio});
</script>
"""

TARGETS = {"root": (600, 350), "box": (150, 120)}
ORDERS = ("delta", "mode")
SPINS = (("one notch", 1, 0.0), ("ten notches at once", 10, 0.0), ("ten notches 50 ms apart", 10, 0.05))
REPEATS = 3

SPI_GETCLIENTAREAANIMATION, SPI_SETCLIENTAREAANIMATION, SPI_GETWHEELSCROLLLINES = 0x1042, 0x1043, 0x0068


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode("utf-8"))

    def log_message(self, *args):
        pass


def serve():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % server.server_address[1]


def system(action):
    value = ctypes.c_int(0)
    assert user32.SystemParametersInfoW(action, 0, ctypes.byref(value), 0), "SystemParametersInfo %x" % action
    return value.value


def summary(out):
    events = [e for e in out["events"] if e["type"] == "wheel"]
    first = events[0] if events else {}
    return "%d wheel, first %s, rootY %s boxY %s, %d positions, %d scroll events" % (
        len(events), {k: first.get(k) for k in ("deltaY", "deltaMode", "deltaYAfterMode", "wheelDeltaY")}, out["rootY"], out["boxY"],
        len(out["frames"]), out["scrolls"])


def script(session, text):
    return session.call("content", "WebDriver:ExecuteScript", {"script": text, "args": []}).get("value")


def move(x, y):
    width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    send(INPUT(0, UNION(mi=MOUSEINPUT(round(x * 65535 / (width - 1)), round(y * 65535 / (height - 1)), 0, 0x8001, 0, 0))))


def notch():
    send(INPUT(0, UNION(mi=MOUSEINPUT(0, 0, -120, 0x0800, 0, 0))))  # MOUSEEVENTF_WHEEL, one notch towards the user


def windows_seen():
    """What the system says is under the pointer and in the foreground: where a wheel message goes."""
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND

    def name(hwnd):
        text = ctypes.create_unicode_buffer(128)
        pid = wintypes.DWORD()
        user32.GetClassNameW(wintypes.HWND(hwnd), text, 128)
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return [text.value, pid.value]

    routing = wintypes.DWORD()
    user32.SystemParametersInfoW(0x201C, 0, ctypes.byref(routing), 0)  # SPI_GETMOUSEWHEELROUTING
    return {"cursor": [point.x, point.y], "under": name(user32.WindowFromPoint(point)),
            "foreground": name(user32.GetForegroundWindow()), "wheelRouting": routing.value}


def clear_the_desktop():
    """The runner's console covers the browser and takes the wheel: minimise it. Only on a CI runner."""
    assert os.environ.get("GITHUB_ACTIONS") == "true", "this minimises windows: a CI runner only"
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        text = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(wintypes.HWND(hwnd), text, 128)
        if text.value in ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"):
            user32.ShowWindow(wintypes.HWND(hwnd), 6)  # SW_MINIMIZE
        return True

    user32.EnumWindows(proc(each), 0)
    time.sleep(1)


def retail(url, label):
    report = {"clientAreaAnimation": system(SPI_GETCLIENTAREAANIMATION), "wheelScrollLines": system(SPI_GETWHEELSCROLLLINES), "cases": {}}
    print("retail, %s: clientAreaAnimation %d, wheelScrollLines %d" % (label, report["clientAreaAnimation"], report["wheelScrollLines"]))
    with RetailSession(retail_executable(), 1.0) as session:
        session.set_inner_size((800, 500))
        driver = RetailDriver(session)
        driver.goto(url)
        origin = driver.chrome.script("""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.focus();
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return JSON.stringify({x: win.mozInnerScreenX + b.left, y: win.mozInnerScreenY + b.top, dpr: win.devicePixelRatio});
""")
        dpr = origin["dpr"]
        clear_the_desktop()
        mouse_click((origin["x"] + 700) * dpr, (origin["y"] + 450) * dpr)
        time.sleep(1)
        report["origin"] = origin
        move((origin["x"] + 600) * dpr, (origin["y"] + 350) * dpr)
        time.sleep(0.5)
        report["seen"] = {"page": json.loads(script(session, "return window.__seen();")), "windows": windows_seen()}
        print("retail, %s: origin %s seen %s" % (label, origin, report["seen"]))
        for target, (x, y) in TARGETS.items():
            for order in ORDERS:
                for name, count, apart in SPINS:
                    runs = report["cases"]["%s, %s first, %s" % (target, order, name)] = []
                    for _ in range(REPEATS):
                        script(session, "window.__reset('%s');" % order)
                        move((origin["x"] + x) * dpr, (origin["y"] + y) * dpr)
                        time.sleep(0.1)
                        move((origin["x"] + x + 2) * dpr, (origin["y"] + y) * dpr)
                        time.sleep(1.6)  # past the transaction of the wheel of the run before
                        script(session, "window.__clear();")
                        for _n in range(count):
                            notch()
                            time.sleep(apart)
                        time.sleep(2.0)
                        runs.append(json.loads(script(session, "return window.__read();")))
                    print("  %s, %s first, %s: %s" % (target, order, name, summary(runs[0])))
                    sys.stdout.flush()
    return report


def ours(url, humanize):
    from invisible_playwright import InvisiblePlaywright

    report = {"cases": {}}
    print("ours, humanize=%s" % humanize)
    with InvisiblePlaywright(headless=True, humanize=humanize) as browser:
        page = browser.new_context().new_page()
        page.goto(url, wait_until="load")
        for target, (x, y) in TARGETS.items():
            for order in ORDERS:
                for pixels in (100, 1000):
                    runs = report["cases"]["%s, %s first, wheel(0, %d)" % (target, order, pixels)] = []
                    for _ in range(REPEATS):
                        page.evaluate("order => window.__reset(order)", order)
                        page.mouse.move(x, y)
                        page.wait_for_timeout(1600)
                        page.evaluate("() => window.__clear()")
                        page.mouse.wheel(0, pixels)
                        page.wait_for_timeout(2500)
                        runs.append(json.loads(page.evaluate("() => window.__read()")))
                    print("  %s, %s first, wheel(0, %d): %s" % (target, order, pixels, summary(runs[0])))
                    sys.stdout.flush()
    return report


def save(report):
    with open("wheel-measure.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh)


def main():
    url = serve()
    user32.SetProcessDPIAware()
    report = {}
    runs = [("retail, system as found", lambda: retail(url, "system as found"))]

    def animated():
        assert user32.SystemParametersInfoW(SPI_SETCLIENTAREAANIMATION, 0, ctypes.c_void_p(1), 2), "SystemParametersInfo set"
        time.sleep(1)
        return retail(url, "animations on")

    runs.append(("retail, animations on", animated))
    runs += [("ours, humanize=%s" % h, lambda h=h: ours(url, h)) for h in (False, True)]
    for name, run in runs:
        try:
            report[name] = run()
        except Exception as error:  # a study: the leg says why it could not be made, the others are made
            report[name] = {"error": "%s: %s" % (type(error).__name__, error)}
            print("%s: %s" % (name, report[name]["error"]))
        save(report)


if __name__ == "__main__":
    main()
