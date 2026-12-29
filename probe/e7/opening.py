"""Probe: what a page reads of the time a new tab takes to open, on a click.

A measurement, not a test, never merged. On one machine five browsers take turns, a fresh one in each block and in a Williams
square: ``16`` (the package with the engine under test and the head of its driver), ``16b`` (the head with one change in it),
``16ba`` (``16b`` with the announcement of a new page put off),
``bare`` (the head with no page actors) and ``retail`` (Mozilla's release, nothing driving it). In every block the opener opens a
new tab with ``window.open`` on a click of the system's mouse, and then a link with ``target=_blank``, in turn.

What is read, all by the pages: ``origin`` = ``performance.timeOrigin`` of the new document minus the time of the click
(``performance.timeOrigin + event.timeStamp`` of the opener); ``dcl`` = ``domContentLoadedEventStart`` of the new document (from its
time origin); ``click_dcl`` = the two summed; ``request`` = the arrival of the request on the server's clock minus ``Date.now()`` of
the click; ``req_start`` and ``res_start`` = ``requestStart`` and ``responseStart`` of the new document.

Rows: ``TRIAL {json}``, numbers and names of arms only. Times in ms. ``--smoke``: one short block per arm, to see that every
arm works; its numbers are not a measure.
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

WINDOWS = sys.platform == "win32"
LEG = "win" if WINDOWS else "linux"
ARMS = ("16", "16b", "16ba", "bare", "retail")
#: arm -> the copy of the engine it runs (probe/e2/variants.py)
COPY = {"16": "ours", "16b": "b", "16ba": "ba", "bare": "bare"}
#: a Williams design of the five arms: every arm in every place, and after every other arm, as often
SQUARE = tuple(tuple((x + i) % 5 for x in first) for first in ((0, 1, 4, 2, 3), (3, 2, 4, 1, 0)) for i in range(5))
FORMS = ("tab", "link")
ROUNDS = 10
PER_FORM = 16  # openings of each way that count, in a block
WARMUP = 4  # openings of a block that do not count
READINGS = ("origin", "dcl", "click_dcl", "request", "req_start", "res_start")
PIN = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
SCREEN = (1920, 1080)
ARRIVAL_S, READY_S, REFOCUS_S, HOLD_S = 20.0, 90.0, 8.0, 0.05
HANDOVER_S = 8.0  # Windows: from the start of retail to the handover of the address, once the running browser listens for it
SMOKE = False

OPENER = b"""<!doctype html><meta charset=utf-8><title>opener</title><body style="margin:0">
<button id=b style="width:120px;height:40px">open</button> <a id=a href="#" target="_blank" style="display:inline-block;width:120px;height:40px">link</a>
<script>
const RUN = new URLSearchParams(location.search).get('run');
const FORMS = ['tab', 'link'];
const b = document.getElementById('b'), a = document.getElementById('a');
let seq = 0, armed = false, waiting = false;
const front = () => document.hasFocus() && document.visibilityState === 'visible';
const report = (path, data) => navigator.sendBeacon(path, JSON.stringify(data));
function arm() {
  if (!front()) { setTimeout(arm, 20); return; }
  requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => {
    if (!front()) return arm();
    armed = true;
    const box = (FORMS[seq % FORMS.length] === 'link' ? a : b).getBoundingClientRect();
    report('/ready', {run: RUN, seq, shape: [screenX, screenY, outerWidth, outerHeight],
                      at: [Math.round(mozInnerScreenX + box.x + box.width / 2), Math.round(mozInnerScreenY + box.y + box.height / 2)]});
  }, 200)));
}
function clicked(e) {
  if (!armed || e.currentTarget !== (FORMS[seq % FORMS.length] === 'link' ? a : b)) { e.preventDefault(); return; }
  const at = performance.timeOrigin + e.timeStamp;
  const wall = Date.now() - (performance.now() - e.timeStamp);
  const url = 'p?run=' + RUN + '&seq=' + seq + '&at=' + at + '&wall=' + wall;
  armed = false; waiting = true;
  if (e.currentTarget === a) a.href = url;
  else window.open(url, '_blank');
}
b.addEventListener('click', clicked);
a.addEventListener('click', clicked);
new BroadcastChannel('opening').onmessage = e => {
  if (e.data === seq && waiting) { waiting = false; seq++; arm(); }
};
arm();
</script>
"""

PAGE = b"""<!doctype html><meta charset=utf-8><title>page</title><body>page
<script>
const q = new URLSearchParams(location.search);
addEventListener('load', () => setTimeout(() => {
  const n = performance.getEntriesByType('navigation')[0];
  navigator.sendBeacon('/page', JSON.stringify({run: q.get('run'), seq: +q.get('seq'), origin: performance.timeOrigin,
      dcl: n.domContentLoadedEventStart, req_start: n.requestStart, res_start: n.responseStart}));
  new BroadcastChannel('opening').postMessage(+q.get('seq'));
  setTimeout(() => window.close(), 30);
}, 30));
</script>
"""

READY: dict = {}
ARRIVED: dict = {}
PAGES: dict = {}

if WINDOWS:
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32")

    def now() -> float:
        """Milliseconds since 1970 on the precise clock of the system, the one ``Date.now()`` reads."""
        stamp = wintypes.FILETIME()
        _kernel32.GetSystemTimePreciseAsFileTime(ctypes.byref(stamp))
        return (((stamp.dwHighDateTime << 32) | stamp.dwLowDateTime) - 116444736000000000) / 10000.0
else:
    def now() -> float:
        return time.time_ns() / 1e6


def row(**values):
    values["leg"] = LEG
    print("TRIAL " + json.dumps(values, separators=(",", ":")), flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True  # headers and body are two sends: no wait for the client's ACK

    def log_message(self, *args):
        pass

    def _answer(self, status, body=b""):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        at = now()
        url = urlsplit(self.path)
        if url.path == "/p":
            query = {key: value[0] for key, value in parse_qs(url.query).items()}
            ARRIVED.setdefault((query["run"], int(query["seq"])), (at, float(query["at"]), float(query["wall"])))
            self._answer(200, PAGE)
        elif url.path == "/o":
            self._answer(200, OPENER)
        else:
            self._answer(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/ready":
            READY[(data["run"], data["seq"])] = data
        elif self.path == "/page":
            PAGES[(data["run"], data["seq"])] = data
        self._answer(204)


class WindowsMouse:
    """The system's click, through ``SendInput``."""

    def __init__(self):
        from _system_input import SystemInput

        self.system = SystemInput()

    async def click(self, x=SCREEN[0] // 2, y=SCREEN[1] // 2):
        self.system.move(x, y)
        self.system.button(("down", "left"))
        await asyncio.sleep(HOLD_S)
        self.system.button(("up", "left"))


class XMouse:
    """The system's click, through XTEST on the display of the measure."""

    def __init__(self):
        self.x11 = ctypes.CDLL("libX11.so.6")
        self.xtst = ctypes.CDLL("libXtst.so.6")
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XFlush.argtypes = [ctypes.c_void_p]
        self.x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.xtst.XTestFakeMotionEvent.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.display = self.x11.XOpenDisplay(None)
        assert self.display, "XOpenDisplay failed"

    async def click(self, x=SCREEN[0] // 2, y=SCREEN[1] // 2):
        self.xtst.XTestFakeMotionEvent(self.display, -1, x, y, 0)
        self.xtst.XTestFakeButtonEvent(self.display, 1, 1, 0)
        self.x11.XFlush(self.display)
        await asyncio.sleep(HOLD_S)
        self.xtst.XTestFakeButtonEvent(self.display, 1, 0, 0)
        self.x11.XFlush(self.display)

    def close(self):
        self.x11.XCloseDisplay(self.display)


class Retail:
    """Mozilla's Firefox on a fresh profile, sent to the opener by its command line or, on Windows, by the handover of the
    address, and nothing that drives it. ``shape`` is where its window goes: screenX, screenY, outerWidth, outerHeight."""

    def __init__(self, url, shape):
        self.url, self.shape, self.process, self.profile = url, shape, None, None

    async def __aenter__(self):
        from _retail_reference import PROFILE_PREFS, retail_executable
        from _waits import GESTURE_NEVER_EXPIRES

        self.profile = tempfile.mkdtemp(prefix="opening-retail-")
        prefs = dict(PROFILE_PREFS, **GESTURE_NEVER_EXPIRES, **{"widget.windows.window_occlusion_tracking.enabled": False})
        prefs.pop("marionette.port")
        if WINDOWS:
            prefs["browser.link.open_newwindow.override.external"] = 1  # the handed address takes the tab of the start page
        Path(self.profile, "user.js").write_text(
            "".join("user_pref(%s, %s);\n" % (json.dumps(n), json.dumps(v)) for n, v in sorted(prefs.items())), encoding="utf-8")
        window = {"screenX": str(self.shape[0]), "screenY": str(self.shape[1]), "width": str(self.shape[2]),
                  "height": str(self.shape[3]), "sizemode": "normal"}
        Path(self.profile, "xulstore.json").write_text(
            json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": window}}), encoding="utf-8")
        env = dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1")
        firefox = [retail_executable(), "-profile", self.profile]
        start = firefox if WINDOWS else [retail_executable(), "-no-remote", "-profile", self.profile, self.url]
        self.process = subprocess.Popen(start, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        start_new_session=not WINDOWS)
        if WINDOWS:
            await asyncio.sleep(HANDOVER_S)
            subprocess.run([*firefox, "-url", self.url], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        return self

    async def __aexit__(self, *exc):
        from _retail_reference import end_session_processes

        alive = end_session_processes(self.process.pid, self.profile)
        shutil.rmtree(self.profile, ignore_errors=True)
        assert not alive, "the retail browser is still running"

    async def raise_window(self, mouse):
        await mouse.click()


class Ours:
    """The product with one copy of the engine. ``bare`` has no page actors, so its client has no page: the opener is on the
    command line, in a window of the shape of ``16``."""

    def __init__(self, url, arm, shape):
        self.url, self.arm, self.shape, self.session, self.page = url, arm, shape, None, None

    async def __aenter__(self):
        from invisible_playwright.async_api import InvisiblePlaywright

        from _waits import GESTURE_NEVER_EXPIRES

        copies = Path(os.environ["VARIANTS_DIR"])
        os.environ["INVISIBLE_SEAL_FILE"] = str(copies / (COPY[self.arm] + ".seal.json"))  # read by the launch
        binary = str(copies / COPY[self.arm] / ("firefox.exe" if WINDOWS else "firefox"))
        extra = {}
        if self.arm == "bare":
            extra["extra_args"] = ["--new-window=" + self.url, "--width=%d" % self.shape[2], "--height=%d" % self.shape[3],
                                   "--left=%d" % self.shape[0], "--top=%d" % self.shape[1]]
        self.session = InvisiblePlaywright(seed=42, pin=PIN, binary_path=binary, humanize=False, headless=False,
                                           extra_prefs=GESTURE_NEVER_EXPIRES, **extra)
        browser = await self.session.__aenter__()
        if self.arm != "bare":
            context = await browser.new_context()
            self.page = await context.new_page()
            await self.page.goto(self.url)
        return self

    async def __aexit__(self, *exc):
        await self.session.__aexit__(*exc)

    async def raise_window(self, mouse):
        if self.page is not None:
            await self.page.bring_to_front()
        await mouse.click()


async def until(condition, seconds):
    deadline = time.monotonic() + seconds
    while True:
        value = condition()
        if value or time.monotonic() >= deadline:
            return value
        await asyncio.sleep(0.004)


async def ready(browser, mouse, run, seq):
    deadline = time.monotonic() + READY_S
    while time.monotonic() < deadline:
        report = await until(lambda: READY.get((run, seq)), REFOCUS_S)
        if report:
            return report
        await browser.raise_window(mouse)
    raise AssertionError("the opener was never ready")


def middle(values):
    values = sorted(values)
    cut = len(values) // 4
    return statistics.fmean(values[cut:len(values) - cut])


async def block(browser, mouse, run):
    """The readings of one block, by way of opening; where the window of the opener was; openings with no request."""
    times = {form: {reading: [] for reading in READINGS} for form in FORMS}
    shape, lost = None, 0
    per_form, warmup = (2, 2) if SMOKE else (PER_FORM, WARMUP)
    async with browser:
        for seq in range(warmup + per_form * len(FORMS)):
            report = await ready(browser, mouse, run, seq)
            shape = report["shape"]
            for _ in range(4):
                await mouse.click(*report["at"])
                if await until(lambda: ARRIVED.get((run, seq)) or READY.get((run, seq + 1)), ARRIVAL_S):
                    break
                await browser.raise_window(mouse)
            if (run, seq) not in ARRIVED or not await until(lambda: PAGES.get((run, seq)), ARRIVAL_S):
                lost += 1
                assert lost <= 3, "openings with no request or no report"
                continue
            if seq < warmup:
                continue
            arrived, at, wall = ARRIVED[(run, seq)]
            page = PAGES[(run, seq)]
            got = times[FORMS[seq % len(FORMS)]]
            got["origin"].append(page["origin"] - at)
            got["dcl"].append(page["dcl"])
            got["click_dcl"].append(page["origin"] - at + page["dcl"])
            got["request"].append(arrived - wall)
            got["req_start"].append(page["req_start"])
            got["res_start"].append(page["res_start"])
    return times, shape, lost


def told(error):
    """Only the type and the lines of this repository: a text of the driver must not leave the machine."""
    here = ["%s:%d" % (Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)]
    return "%s at %s" % (type(error).__name__, " ".join(here[-6:]))


async def measure(machine, mouse):
    from _servers import LocalServer

    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/o?run=" % server.server_address[1]
    got = {arm: 0 for arm in ARMS}
    shape = None
    rounds = 1 if SMOKE else ROUNDS
    try:
        for index in range(rounds):
            line = SQUARE[(index + machine - 1) % len(SQUARE)]
            order = [ARMS[i] for i in line]
            if shape is None:  # the window of 16 gives the shape of the windows of bare and retail
                order.sort(key=lambda arm: arm != "16")
            for arm in order:
                for attempt in (1, 2):
                    run = "%s-%d-%d" % (arm, index, attempt)
                    try:
                        browser = Retail(url + run, shape) if arm == "retail" else Ours(url + run, arm, shape)
                        times, window, lost = await block(browser, mouse, run)
                    except Exception as error:  # noqa: BLE001
                        row(kind="error", machine=machine, round=index, arm=arm, attempt=attempt, error=told(error))
                        continue
                    if arm == "16" and shape is None:
                        shape = window
                    got[arm] += 1
                    row(kind="note", machine=machine, round=index, arm=arm, window=window, lost=lost)
                    for form, readings in times.items():
                        row(kind="block", machine=machine, round=index, arm=arm, form=form, n=len(readings["origin"]),
                            **{reading: round(middle(values), 3) for reading, values in readings.items()})
                    break
            assert shape is not None, "no window of 16: the other arms have no shape"
    finally:
        server.shutdown()
        server.server_close()
    return got


# --- the table ----------------------------------------------------------------------------------------------------

#: two-sided 95% of Student's t, by the number of machines
T95 = {2: 12.71, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571, 7: 2.447, 8: 2.365}


def spread(values):
    mean = statistics.fmean(values)
    if len(values) < 2:
        return mean, float("nan")
    return mean, T95.get(len(values), 2.0) * statistics.stdev(values) / len(values) ** 0.5


def report(folder):
    cells, others = {}, []
    for path in sorted(Path(folder).rglob("probe.log")):
        for line in path.read_text("utf-8", "replace").splitlines():
            if not line.startswith("TRIAL "):
                continue
            item = json.loads(line[6:])
            if item["kind"] == "block":
                for reading in READINGS:
                    cells.setdefault((item["leg"], item["form"], reading), {}).setdefault(item["machine"], {}).setdefault(
                        item["arm"], []).append(item[reading])
            elif item["kind"] == "error" or (item["kind"] == "note" and item.get("lost")):
                others.append(item)
    for key, machines in sorted(cells.items()):
        means = {m: {arm: statistics.fmean(v) for arm, v in arms.items()} for m, arms in sorted(machines.items())}
        print("== %s %s %s" % key)
        for arm in ARMS:
            values = [m[arm] for m in means.values() if arm in m]
            if values:
                mean, half = spread(values)
                print("   ARM  %-7s %8.2f +- %5.2f ms  (machines %d)" % (arm, mean, half, len(values)))
        for a, b in (("16", "retail"), ("16b", "retail"), ("bare", "retail"), ("16b", "16"), ("16", "bare"), ("16b", "bare"),
                     ("16ba", "16b"), ("16ba", "16"), ("16ba", "retail"), ("16ba", "bare")):
            pairs = [m[a] - m[b] for m in means.values() if a in m and b in m]
            if pairs:
                mean, half = spread(pairs)
                base = statistics.fmean([m[b] for m in means.values() if a in m and b in m])
                print("   DIFF %-16s %+8.2f +- %5.2f ms  %+6.1f%%  (machines %s)" % (
                    a + " - " + b, mean, half, 100 * mean / base, " ".join("%+.2f" % v for v in pairs)))
    for item in others:
        print(json.dumps(item, separators=(",", ":"))[:400])


def main():
    global SMOKE
    parser = argparse.ArgumentParser()
    parser.add_argument("--machine", type=int, default=1)
    parser.add_argument("--report", default="")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.report:
        report(args.report)
        return
    SMOKE = args.smoke
    wrapper = Path(os.environ.get("WRAPPER_DIR") or "wrapper").resolve()
    sys.path[:0] = [str(wrapper / "tests"), str(wrapper / "scripts")]
    got = {}
    try:
        if WINDOWS:
            got = asyncio.run(measure(args.machine, WindowsMouse()))
        else:
            import pytest
            from _os_focus import a_display_of_its_own
            from _x_window_frame import a_window_manager

            with pytest.MonkeyPatch.context() as patch, a_display_of_its_own(patch, "%dx%dx24" % SCREEN) as display, \
                    a_window_manager(display):
                mouse = XMouse()
                try:
                    got = asyncio.run(measure(args.machine, mouse))
                finally:
                    mouse.close()
    except BaseException as error:  # noqa: BLE001
        row(kind="error", machine=args.machine, arm="all", error=told(error))
    wanted = 1 if SMOKE else ROUNDS
    short = [arm for arm in ARMS if got.get(arm, 0) < wanted]
    row(kind="note", machine=args.machine, blocks=got, arms_short=short)
    sys.stdout.flush()
    os._exit(1 if short else 0)


if __name__ == "__main__":
    main()
