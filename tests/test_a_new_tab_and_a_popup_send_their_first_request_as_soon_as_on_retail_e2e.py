"""The first request of a popup, of a new tab and of a link's window leaves as soon as on retail.

A page reads this: it opens a window on a key or a click, and its server sees when the request of the new document comes in.

What is measured, on both browsers alike: the time on the clock of the server when the request of the new document arrives, minus ``Date.now()`` of the opener in the handler of the key. Both clocks are those of the machine of the test.

The three ways a site opens a new browsing context, in turn: a popup (``window.open`` with a size), a new tab (``window.open`` without features) and a link with ``target=_blank``. The tab a client opens with ``new_page()`` and ``goto()`` has no
gesture on any page, so no site can read when its request started: the tab of this test is the one a site opens.

The key of the gesture is the system's (SendInput on Windows, XTEST on Linux), on both browsers, so the input path of the client is not in the measure. Both browsers run with a gesture that does not expire (``GESTURE_NEVER_EXPIRES``), so an
opening is judged by its time and never by that clock. Retail is Mozilla's Firefox with nothing that drives it, on a fresh profile, with the window where
the product's one is. The opener is on its command line on Linux; on Windows its address is handed to the running browser, as a click on a link in another program does, because a Firefox started there with the address on its command line sometimes
never asks for it (one start in sixty on a GitHub runner, none in sixty by this road). The two browsers take turns in blocks (ours, retail, retail, ours, ...) on the same machine, each block a fresh browser. The number of a block is the mean of the middle half of its openings,
the ratio of ours to retail is taken for each pair of blocks next in time, and the median of the ratios is judged: ours is late when it is over retail by more than 10% and by more than 10 ms
(``RETAIL_SHARE`` and ``RETAIL_MS``, scripts/ci_two_looks.py: at most that, two whole times beside retail are the same).
"""
from __future__ import annotations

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
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from _retail_reference import PROFILE_PREFS, end_session_processes, retail_executable
from _servers import LocalServer
from _waits import GESTURE_NEVER_EXPIRES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ci_two_looks import RETAIL_MS, RETAIL_SHARE  # noqa: E402

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

WINDOWS = sys.platform == "win32"
FORMS = ("popup", "tab", "link")
PAIRS = 6  # blocks of each browser
PER_FORM = 12  # openings of each way that count, in a block
WARMUP = 3  # openings of a block that do not count
MARGIN = 1 + RETAIL_SHARE  # read on 4 processors, the standard runner here: with fewer, the client and the rest of the run take time from the window being born
PIN = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
SCREEN = (1920, 1080)
ARRIVAL_S, READY_S, REFOCUS_S, HOLD_S = 20.0, 90.0, 8.0, 0.05
HANDOVER_S = 8.0  # Windows: from the start of retail to the handover of the address, once the running browser listens for it

OPENER = b"""<!doctype html><meta charset=utf-8><title>opener</title><body style="margin:0">
<button id=b>open</button> <a id=a href="#" target="_blank">link</a>
<script>
const RUN = new URLSearchParams(location.search).get('run');
const FORMS = ['popup', 'tab', 'link'];
const b = document.getElementById('b'), a = document.getElementById('a');
let seq = 0, armed = false, waiting = false, down = 0;
const front = () => document.hasFocus() && document.visibilityState === 'visible';
const report = (path, data) => navigator.sendBeacon(path, JSON.stringify(data));
function arm() {
  if (!front()) { setTimeout(arm, 20); return; }
  (FORMS[seq % FORMS.length] === 'link' ? a : b).focus();
  requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => {
    if (!front()) return arm();
    armed = true;
    report('/ready', {run: RUN, seq, shape: [screenX, screenY, outerWidth, outerHeight]});
  }, 200)));
}
const url = (form, at) => 'p?run=' + RUN + '&seq=' + seq + '&form=' + form + '&down=' + at;
function key(e) {
  if (e.key !== 'Enter' || e.repeat || !armed) return;
  const form = FORMS[seq % FORMS.length];
  down = Date.now(); armed = false; waiting = true;
  if (form === 'link') return;
  e.preventDefault();
  if (form === 'popup') window.open(url(form, down), '_blank', 'width=300,height=200');
  else window.open(url(form, down), '_blank');
}
b.addEventListener('keydown', key);
a.addEventListener('keydown', key);
a.addEventListener('click', () => { a.href = url('link', down); });
addEventListener('click', e => {
  if (e.target !== a && e.target !== b) (FORMS[seq % FORMS.length] === 'link' ? a : b).focus();
});
new BroadcastChannel('opening').onmessage = e => {
  if (e.data === seq && waiting) { waiting = false; seq++; arm(); }
};
arm();
</script>
"""

PAGE = b"""<!doctype html><meta charset=utf-8><title>page</title><body>page
<script>
const seq = +new URLSearchParams(location.search).get('seq');
addEventListener('load', () => setTimeout(() => {
  new BroadcastChannel('opening').postMessage(seq);
  setTimeout(() => window.close(), 30);
}, 30));
</script>
"""

READY: dict = {}
ARRIVED: dict = {}
OPENERS: set = set()  # the runs whose opener was asked of the server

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


def foreground():
    """The window that has the system's keyboard, for the message of an opener that never got it."""
    if not WINDOWS:
        return "foreground window not read on this system"
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    window = user32.GetForegroundWindow()
    title, kind = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200)
    user32.GetWindowTextW(window, title, 200)
    user32.GetClassNameW(window, kind, 200)
    return "foreground window: class %r, title %r" % (kind.value, title.value)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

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
            ARRIVED.setdefault((query["run"], int(query["seq"])), (at, float(query["down"])))
            self._answer(200, PAGE)
        elif url.path == "/o":
            OPENERS.add(parse_qs(url.query)["run"][0])
            self._answer(200, OPENER)
        else:
            self._answer(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/ready":
            READY[(data["run"], data["seq"])] = data
        self._answer(204)


class WindowsKeys:
    """The system's key and click, through ``SendInput``."""

    def __init__(self):
        from _system_input import SystemInput

        self.system = SystemInput()

    async def enter(self):
        self.system.key("enter")

    async def click(self):
        self.system.move(SCREEN[0] // 2, SCREEN[1] // 2)
        self.system.button(("down", "left"))
        await asyncio.sleep(HOLD_S)
        self.system.button(("up", "left"))


class XKeys:
    """The system's key and click, through XTEST on the display of the test."""

    def __init__(self):
        self.x11 = ctypes.CDLL("libX11.so.6")
        self.xtst = ctypes.CDLL("libXtst.so.6")
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XStringToKeysym.restype = ctypes.c_ulong
        self.x11.XKeysymToKeycode.restype = ctypes.c_ubyte
        self.x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x11.XFlush.argtypes = [ctypes.c_void_p]
        self.x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeMotionEvent.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.display = self.x11.XOpenDisplay(None)
        assert self.display, "XOpenDisplay failed"
        self.code = self.x11.XKeysymToKeycode(self.display, self.x11.XStringToKeysym(b"Return"))

    async def enter(self):
        self.xtst.XTestFakeKeyEvent(self.display, self.code, 1, 0)
        self.x11.XFlush(self.display)
        await asyncio.sleep(HOLD_S)
        self.xtst.XTestFakeKeyEvent(self.display, self.code, 0, 0)
        self.x11.XFlush(self.display)

    async def click(self):
        self.xtst.XTestFakeMotionEvent(self.display, -1, SCREEN[0] // 2, SCREEN[1] // 2, 0)
        self.xtst.XTestFakeButtonEvent(self.display, 1, 1, 0)
        self.x11.XFlush(self.display)
        await asyncio.sleep(HOLD_S)
        self.xtst.XTestFakeButtonEvent(self.display, 1, 0, 0)
        self.x11.XFlush(self.display)

    def close(self):
        self.x11.XCloseDisplay(self.display)


class Retail:
    """Mozilla's Firefox on a fresh profile, sent to the opener by its command line or, on Windows, by the handover of the address, and nothing that drives it. ``shape`` is where its window goes: screenX, screenY, outerWidth, outerHeight."""

    def __init__(self, url, shape):
        self.url, self.shape, self.process, self.profile = url, shape, None, None

    async def __aenter__(self):
        self.profile = tempfile.mkdtemp(prefix="opening-retail-")
        prefs = dict(PROFILE_PREFS, **GESTURE_NEVER_EXPIRES, **{"widget.windows.window_occlusion_tracking.enabled": False})
        prefs.pop("marionette.port")
        if WINDOWS:
            prefs["browser.link.open_newwindow.override.external"] = 1  # the handed address takes the tab of the start page: one tab, as from the command line
        Path(self.profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(name), json.dumps(value)) for name, value in sorted(prefs.items())), encoding="utf-8")
        window = {"screenX": str(self.shape[0]), "screenY": str(self.shape[1]), "width": str(self.shape[2]), "height": str(self.shape[3]), "sizemode": "normal"}
        Path(self.profile, "xulstore.json").write_text(json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": window}}), encoding="utf-8")
        env = dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1")
        firefox = [retail_executable(), "-profile", self.profile]
        start = firefox if WINDOWS else [retail_executable(), "-no-remote", "-profile", self.profile, self.url]
        self.process = subprocess.Popen(start, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=not WINDOWS)
        if WINDOWS:
            await asyncio.sleep(HANDOVER_S)
            subprocess.run([*firefox, "-url", self.url], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        return self

    async def __aexit__(self, *exc):
        alive = end_session_processes(self.process.pid, self.profile)
        shutil.rmtree(self.profile, ignore_errors=True)
        assert not alive, "the retail browser is still running: %s" % alive

    async def raise_window(self, keys):
        await keys.click()

    def state(self):
        return "browser exit code %s; %s" % (self.process.poll(), foreground())


class Ours:
    """The product, launched as a user launches it."""

    def __init__(self, url, binary):
        self.url, self.binary, self.session, self.page = url, binary, None, None

    async def __aenter__(self):
        from invisible_playwright.async_api import InvisiblePlaywright

        self.session = InvisiblePlaywright(seed=42, pin=PIN, binary_path=self.binary, humanize=False, headless=False,
                                           extra_prefs=GESTURE_NEVER_EXPIRES)
        browser = await self.session.__aenter__()
        context = await browser.new_context()
        self.page = await context.new_page()
        await self.page.goto(self.url)
        return self

    async def __aexit__(self, *exc):
        await self.session.__aexit__(*exc)

    async def raise_window(self, keys):
        await self.page.bring_to_front()
        await keys.click()

    def state(self):
        return foreground()


async def until(condition, seconds):
    deadline = time.monotonic() + seconds
    while True:
        value = condition()
        if value or time.monotonic() >= deadline:
            return value
        await asyncio.sleep(0.004)


async def ready(browser, keys, run, seq):
    deadline = time.monotonic() + READY_S
    while time.monotonic() < deadline:
        report = await until(lambda seq=seq: READY.get((run, seq)), REFOCUS_S)
        if report:
            return report
        await browser.raise_window(keys)
    raise AssertionError("%s: the opener was never ready for opening %d (opener asked of the server: %s; %s)" % (run, seq, run in OPENERS, browser.state()))


async def block(browser, keys, run):
    """The times of one block, by way of opening, and where the window of the opener was."""
    times, shape, lost = {form: [] for form in FORMS}, None, 0
    async with browser:
        for seq in range(WARMUP + PER_FORM * len(FORMS)):
            shape = (await ready(browser, keys, run, seq))["shape"]
            hit = None
            for _ in range(4):
                await keys.enter()
                hit = await until(lambda seq=seq: ARRIVED.get((run, seq)) or READY.get((run, seq + 1)), ARRIVAL_S)
                if hit:
                    break
                await browser.raise_window(keys)
            if (run, seq) not in ARRIVED:
                lost += 1
                assert lost <= 3, "%s: %d openings never sent a request" % (run, lost)
                continue
            arrived, down = ARRIVED[(run, seq)]
            if seq >= WARMUP:
                times[FORMS[seq % len(FORMS)]].append(arrived - down)
    return times, shape


def middle(values):
    values = sorted(values)
    cut = len(values) // 4
    return statistics.fmean(values[cut:len(values) - cut])


async def measure(binary, keys):
    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/o?run=" % server.server_address[1]
    pairs, shapes = [], {}
    try:
        for index in range(PAIRS):
            pair = {}
            for arm in ("ours", "retail") if index % 2 == 0 else ("retail", "ours"):
                run = "%s-%d" % (arm, index)
                browser = Ours(url + run, binary) if arm == "ours" else Retail(url + run, shapes["ours"])
                times, shapes[arm] = await block(browser, keys, run)
                pair[arm] = {form: middle(values) for form, values in times.items()}
            pairs.append(pair)
    finally:
        server.shutdown()
        server.server_close()
    return pairs, shapes


@pytest.fixture(scope="module")
def measured(firefox_binary):
    READY.clear()
    ARRIVED.clear()
    OPENERS.clear()
    if WINDOWS:
        return asyncio.run(measure(str(firefox_binary), WindowsKeys()))
    from _os_focus import a_display_of_its_own
    from _x_window_frame import a_window_manager

    with pytest.MonkeyPatch.context() as patch, a_display_of_its_own(patch, "%dx%dx24" % SCREEN) as display, a_window_manager(display):
        keys = XKeys()
        try:
            return asyncio.run(measure(str(firefox_binary), keys))
        finally:
            keys.close()


def leaves_too_late(ratio, difference_ms):
    """Whether ours is over retail by more than the margin and by more than ``RETAIL_MS``, the two limits included in what is the same."""
    return round(ratio, 9) > MARGIN and round(abs(difference_ms), 9) > RETAIL_MS


@pytest.mark.parametrize("form", FORMS)
def test_the_first_request_leaves_as_soon_as_on_retail(form, measured):
    pairs, shapes = measured
    ratios = [pair["ours"][form] / pair["retail"][form] for pair in pairs]
    ratio = statistics.median(ratios)
    difference = statistics.median(pair["ours"][form] - pair["retail"][form] for pair in pairs)
    report = "%s: ours/retail %.3f (margin %.2f); pairs of blocks, ms ours/retail: %s; window of the opener ours %s, retail %s" % (
        form, ratio, MARGIN, ", ".join("%.1f/%.1f" % (pair["ours"][form], pair["retail"][form]) for pair in pairs), shapes["ours"], shapes["retail"])
    print(report)
    assert not leaves_too_late(ratio, difference), report
