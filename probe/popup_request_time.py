"""Temporary probe of the branch probe/80-popup-request-time, never merged.

Question: does the request of a page opened by a gesture leave our browser later than it leaves Mozilla's Firefox 159.0, and by how much.

One opener page, one server, one key (Enter). The page stamps the key and the call with ``Date.now()`` and puts them in the URL it opens; the
server stamps the arrival of the request with the system's precise clock; the two clocks are one. The page reports everything by itself, so no
automation talks to the retail browser at all: it is started on a fresh profile with the page on its command line.

Forms, in turn: ``popup`` (window.open with a size), ``tab`` (window.open without features), ``link`` (target=_blank), ``assign``
(location.assign in the same tab). Arms: ``retail`` and ``retail2`` (two identical copies: their difference is the noise of the method),
``ours-sys`` (the product as a user launches it, the system's key), ``ours-nv`` (the same with ``no_viewport=True``, the system's key),
``ours-cli`` (the product, ``page.keyboard``). The system's key is ``SendInput`` on Windows and ``XTestFakeKeyEvent`` on Linux.
With ``--load busy`` two busy processes per CPU run while the pages are opened, not while the browsers start.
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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from _servers import LocalServer  # noqa: E402

import ablate  # noqa: E402

WINDOWS = sys.platform == "win32"
ARMS = ("retail", "retail2", "ours-sys", "ours-nv", "ours-cli")
# Diagnostic arms (--arms): retail with the product's prefs; the product's engine started as retail is, with no automation at all, with its
# own prefs and environment (engine-prefs) or with neither (engine-bare).
PRODUCT: dict = {}
# Ablation arms (abl-*): the product on a copy of its engine with one piece of Juggler taken out (probe/ablate.py).
ENGINES: dict = {}
# Bisection arms (engine-only-<f>, engine-minus-<f>): the engine with the product's environment and the prefs of family f alone, or all but them.
FAMILIES = {"zoom": "zoom", "ui": "ui", "gfx": "gfx layout font webgl widget", "net": "network privacy security services",
            "app": "app browser startup termsofuse devtools toolkit extensions datareporting", "media": "media invisible juggler intl"}
PIN = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
# Arms that end in "-prof" (engine-prefs-prof, engine-bare-prof, ours-sys-prof) start the Gecko profiler in the browser; the profile is written
# when the browser quits, in OUT/profiles/<arm>.json.
PROFILES: dict = {}
QUIT_S = 150.0


def profiler_env(arm):
    return {"MOZ_PROFILER_STARTUP": "1", "MOZ_PROFILER_STARTUP_INTERVAL": "1", "MOZ_PROFILER_STARTUP_ENTRIES": str(1 << 24),
            "MOZ_PROFILER_STARTUP_FEATURES": "js,ipcmessages,cpu,stackwalk",
            "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain,Socket Thread,Compositor,Renderer,WR,SwComposite",
            "MOZ_PROFILER_SHUTDOWN": str(PROFILES["dir"] / (arm + ".json"))}
ARRIVAL_S, READY_S, REFOCUS_S, HOLD_S = 20.0, 90.0, 8.0, 0.05

OPENER = b"""<!doctype html><meta charset=utf-8><title>opener</title><body style="margin:0">
<button id=b>open</button> <a id=a href="#" target="_blank">link</a>
<script>
const RUN = new URLSearchParams(location.search).get('run');
const FORMS = ['popup', 'tab', 'popup', 'tab', 'link', 'assign'];
const b = document.getElementById('b'), a = document.getElementById('a');
let seq = +(sessionStorage.getItem('seq') || 0);
let prev = JSON.parse(sessionStorage.getItem('prev') || 'null');
sessionStorage.removeItem('prev');
let armed = false, waiting = false, down = 0;
const front = () => document.hasFocus() && document.visibilityState === 'visible';
const report = (path, data) => navigator.sendBeacon(path, JSON.stringify(data));
let misses = 0;
function arm() {
  if (!front()) { if (++misses % 100 === 1) report('/state', {run: RUN, focus: document.hasFocus(), vis: document.visibilityState, at: [screenX, screenY, outerWidth, outerHeight, screen.width, screen.height, devicePixelRatio]}); setTimeout(arm, 20); return; }
  (FORMS[seq % FORMS.length] === 'link' ? a : b).focus();
  requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => {
    if (!front()) return arm();
    armed = true;
    report('/ready', {run: RUN, seq, form: FORMS[seq % FORMS.length], prev,
                      win: [outerWidth, outerHeight, innerWidth, innerHeight, devicePixelRatio, screen.width, screen.height]});
    prev = null;
  }, 200)));
}
const url = (form, at, call) => 'p?run=' + RUN + '&seq=' + seq + '&form=' + form + '&down=' + at + '&call=' + call;
function key(e) {
  if (e.key !== 'Enter' || e.repeat || !armed) return;
  const now = Date.now(), form = FORMS[seq % FORMS.length];
  down = now; armed = false; waiting = true;
  prev = {seq, form, stamp: performance.timeOrigin + e.timeStamp,
          win: [outerWidth, outerHeight, innerWidth, innerHeight, devicePixelRatio]};
  if (form === 'link') return;
  e.preventDefault();
  const call = Date.now();
  if (form === 'assign') {
    prev.ret = null;
    sessionStorage.setItem('prev', JSON.stringify(prev));
    location.assign(url(form, now, call));
    return;
  }
  const w = form === 'popup' ? window.open(url(form, now, call), '_blank', 'width=300,height=200') : window.open(url(form, now, call), '_blank');
  prev.ret = Date.now() - call;
  if (!w) { prev.blocked = true; waiting = false; seq++; sessionStorage.setItem('seq', seq); arm(); }
}
b.addEventListener('keydown', key);
a.addEventListener('keydown', key);
a.addEventListener('click', () => { a.href = url('link', down, Date.now()); });
addEventListener('click', e => {
  if (e.target !== a && e.target !== b) (FORMS[seq % FORMS.length] === 'link' ? a : b).focus();
});
new BroadcastChannel('probe').onmessage = e => {
  if (e.data === seq && waiting) { waiting = false; seq++; sessionStorage.setItem('seq', seq); arm(); }
};
arm();
</script>
"""

PAGE = b"""<!doctype html><meta charset=utf-8><title>page</title><body>page
<script>
const q = new URLSearchParams(location.search), seq = +q.get('seq');
addEventListener('load', () => {
  const n = performance.getEntriesByType('navigation')[0], o = performance.timeOrigin;
  navigator.sendBeacon('/nav', JSON.stringify({run: q.get('run'), seq, origin: o, fetchStart: o + n.fetchStart,
                                               requestStart: o + n.requestStart, responseStart: o + n.responseStart, load: Date.now(),
                                               reduce: matchMedia('(prefers-reduced-motion: reduce)').matches}));
  setTimeout(() => {
    if (q.get('form') === 'assign') {
      sessionStorage.setItem('seq', seq + 1);
      location.replace('o?run=' + q.get('run'));
      return;
    }
    new BroadcastChannel('probe').postMessage(seq);
    setTimeout(() => window.close(), 30);
  }, 30);
});
</script>
"""

READY: dict = {}
ARRIVED: dict = {}
NAV: dict = {}


if WINDOWS:
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32")

    def now() -> float:
        stamp = wintypes.FILETIME()
        _kernel32.GetSystemTimePreciseAsFileTime(ctypes.byref(stamp))
        return (((stamp.dwHighDateTime << 32) | stamp.dwLowDateTime) - 116444736000000000) / 10000.0
else:
    def now() -> float:
        return time.time_ns() / 1e6


STATE = {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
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
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            ARRIVED.setdefault((query["run"], int(query["seq"])), (at, query))
            self._answer(200, PAGE)
        elif url.path == "/o":
            STATE.setdefault(parse_qs(url.query).get("run", [""])[0], "fetched")
            self._answer(200, OPENER)
        else:
            self._answer(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/state":
            STATE[data["run"]] = data
        else:
            table = READY if self.path == "/ready" else NAV
            table[(data["run"], data["seq"])] = data
        self._answer(204)


class Windows:
    """The system's key and the browser windows, through user32."""

    def __init__(self):
        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t)]

        class UNION(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", UNION)]

        self.MOUSEINPUT, self.KEYBDINPUT, self.UNION, self.INPUT = MOUSEINPUT, KEYBDINPUT, UNION, INPUT
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.SetProcessDPIAware()
        self.user32.GetForegroundWindow.restype = wintypes.HWND

    def _send(self, event):
        if self.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) != 1:
            raise RuntimeError("SendInput refused: error %d" % ctypes.get_last_error())

    def key(self, up=False):
        self._send(self.INPUT(1, self.UNION(ki=self.KEYBDINPUT(0, 0x1C, 0x0008 | (0x0002 if up else 0), 0, 0))))

    def windows(self):
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            name = ctypes.create_unicode_buffer(64)
            self.user32.GetClassNameW(hwnd, name, 64)
            if name.value == "MozillaWindowClass" and self.user32.IsWindowVisible(hwnd):
                rect = self.rect(hwnd)
                if rect[2] > 0 and rect[3] > 0:
                    found.append(hwnd)
            return True

        self.user32.EnumWindows(each, 0)
        return found

    def rect(self, hwnd):
        rect = wintypes.RECT()
        self.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
        return [rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top]

    def main_window(self):
        found = self.windows()
        return found[0] if len(found) == 1 else None

    def shape(self, hwnd):
        return {"rect": self.rect(hwnd), "zoomed": bool(self.user32.IsZoomed(wintypes.HWND(hwnd)))}

    def set_shape(self, hwnd, shape):
        handle = wintypes.HWND(hwnd)
        if shape["zoomed"]:
            self.user32.ShowWindow(handle, 3)
            return
        self.user32.ShowWindow(handle, 9)
        x, y, w, h = shape["rect"]
        self.user32.SetWindowPos(handle, None, x, y, w, h, 0x0004)

    def close(self, hwnd):
        self.user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)

    def raise_window(self, hwnd):
        x, y, w, h = self.rect(hwnd)
        width, height = self.user32.GetSystemMetrics(0), self.user32.GetSystemMetrics(1)
        px, py = x + w // 2, min(y + h // 2 + 60, height - 80)
        for flags in (0x8001, 0x0002, 0x0004):
            self._send(self.INPUT(0, self.UNION(mi=self.MOUSEINPUT(round(px * 65535 / (width - 1)), round(py * 65535 / (height - 1)), 0, flags, 0, 0))))
            time.sleep(0.05)


class Linux:
    """The system's key through XTEST, the browser windows through xdotool."""

    def __init__(self):
        self.x11 = ctypes.CDLL("libX11.so.6")
        self.xtst = ctypes.CDLL("libXtst.so.6")
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XStringToKeysym.restype = ctypes.c_ulong
        self.x11.XKeysymToKeycode.restype = ctypes.c_ubyte
        self.x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x11.XFlush.argtypes = [ctypes.c_void_p]
        self.xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.display = self.x11.XOpenDisplay(None)
        self.code = self.x11.XKeysymToKeycode(self.display, self.x11.XStringToKeysym(b"Return"))

    def key(self, up=False):
        self.xtst.XTestFakeKeyEvent(self.display, self.code, 0 if up else 1, 0)
        self.x11.XFlush(self.display)

    def _tool(self, *args):
        return subprocess.run(["xdotool", *args], capture_output=True, text=True, timeout=30).stdout.strip()

    def main_window(self):
        return self._tool("getactivewindow") or None

    def shape(self, window):
        out = dict(line.split("=", 1) for line in self._tool("getwindowgeometry", "--shell", str(window)).splitlines() if "=" in line)
        return {"rect": [int(out["X"]), int(out["Y"]), int(out["WIDTH"]), int(out["HEIGHT"])], "zoomed": False}

    def set_shape(self, window, shape):
        x, y, w, h = shape["rect"]
        self._tool("windowsize", str(window), str(w), str(h))
        self._tool("windowmove", str(window), str(x), str(y))

    def raise_window(self, window):
        self._tool("windowactivate", "--sync", str(window))

    def close(self, window):
        self.raise_window(window)
        self._tool("key", "--clearmodifiers", "ctrl+q")


class Retail:
    """Mozilla's Firefox 159.0 on a fresh profile, with the page on its command line and nothing that drives it."""

    def __init__(self, url, executable=None, extra=None, env=None):
        self.url, self.process, self.profile, self.page = url, None, None, None
        self.executable, self.extra, self.env, self.closer = executable, extra or {}, env, None

    async def __aenter__(self):
        from _retail_reference import PROFILE_PREFS, retail_executable

        self.profile = tempfile.mkdtemp(prefix="popup-time-retail-")
        prefs = dict(PROFILE_PREFS, **{"widget.windows.window_occlusion_tracking.enabled": False})
        prefs.pop("marionette.port")
        prefs.update({k: str(v) if isinstance(v, float) else v for k, v in self.extra.items()})
        Path(self.profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in sorted(prefs.items())), encoding="utf-8")
        self.process = subprocess.Popen([self.executable or retail_executable(), "-no-remote", "-profile", self.profile, self.url],
                                        env=dict(self.env or os.environ, MOZ_CRASHREPORTER_DISABLE="1"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        start_new_session=not WINDOWS)
        return self

    async def __aexit__(self, *exc):
        import psutil

        if self.closer is not None:
            try:
                self.closer()
            except Exception:  # noqa: BLE001 - the kill below still runs
                traceback.print_exc()
            await asyncio.sleep(2.0)
            deadline = time.monotonic() + QUIT_S
            while time.monotonic() < deadline and any(self.profile in " ".join(p.info["cmdline"] or []) for p in psutil.process_iter(["cmdline"])):
                await asyncio.sleep(1.0)

        mine = [p for p in psutil.process_iter(["pid", "cmdline"]) if p.info["cmdline"] and any(self.profile in part for part in p.info["cmdline"])]
        for process in [psutil.Process(self.process.pid)] if self.process.poll() is None else []:
            mine.append(process)
        for process in list(mine):
            try:
                mine.extend(process.children(recursive=True))
            except psutil.Error:
                pass
        for process in mine:
            try:
                process.kill()
            except psutil.Error:
                pass
        psutil.wait_procs(mine, timeout=20)
        shutil.rmtree(self.profile, ignore_errors=True)


class OursDefault:
    """The product in its default container, the profile's own first tab, as retail is."""

    def __init__(self, url):
        self.url, self.session, self.page, self.profile = url, None, None, None

    async def __aenter__(self):
        from invisible_playwright.async_api import InvisiblePlaywright

        os.environ.pop("INVISIBLE_SEAL_FILE", None)
        self.profile = tempfile.mkdtemp(prefix="popup-time-ours-")
        self.session = InvisiblePlaywright(seed=42, pin=PIN, binary_path=os.environ["FF"], humanize=False, headless=False, profile_dir=self.profile)
        context = await self.session.__aenter__()
        self.page = context.pages[0] if context.pages else await context.new_page()
        await self.page.goto(self.url)
        return self

    async def __aexit__(self, *exc):
        try:
            await self.session.__aexit__(*exc)
        finally:
            shutil.rmtree(self.profile, ignore_errors=True)


class Ours:
    """The product, launched as a user launches it."""

    def __init__(self, url, no_viewport=False, extra_env=None, engine=None, show_cursor=None):
        self.url, self.no_viewport, self.session, self.page = url, no_viewport, None, None
        self.extra_env, self.engine, self.show_cursor = extra_env, engine, show_cursor

    async def __aenter__(self):
        from invisible_playwright.async_api import InvisiblePlaywright

        binary, seal = self.engine or (os.environ["FF"], None)
        os.environ.pop("INVISIBLE_SEAL_FILE", None)
        if seal:
            os.environ["INVISIBLE_SEAL_FILE"] = seal
        self.session = InvisiblePlaywright(seed=42, pin=PIN, binary_path=binary, humanize=False, headless=False, show_cursor=self.show_cursor)
        if self.extra_env:
            # the core drops every MOZ_* it does not list (`_engine_env.without_the_hosts`): the profiler's are listed here, in this probe only
            from invisible_core import environment

            environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(self.extra_env)
            built, extra = self.session._build_env, self.extra_env
            self.session._build_env = lambda prefs: {**built(prefs), **extra}
        browser = await self.session.__aenter__()
        context = await (browser.new_context(no_viewport=True) if self.no_viewport else browser.new_context())
        self.page = await context.new_page()
        await self.page.goto(self.url)
        return self

    async def __aexit__(self, *exc):
        try:
            await self.session.__aexit__(*exc)
        finally:
            os.environ.pop("INVISIBLE_SEAL_FILE", None)


def listen(said):
    """Count the lines the patched engine prints: the client keeps the browser's output and shows it to nobody."""
    from invisible_core.juggler import connection

    class Tee:
        def __init__(self, stream):
            self.stream = stream

        def readline(self):
            line = self.stream.readline()
            if line.startswith(b"ABLATE"):
                text = line.decode("utf-8", "replace").strip()
                said[text] = said.get(text, 0) + 1
            return line

        def close(self):
            self.stream.close()

    original = connection.ProcessOutput.__init__
    connection.ProcessOutput.__init__ = lambda self, stream: original(self, Tee(stream))


def family(name):
    head = name.split(".")[0]
    return next((key for key, heads in FAMILIES.items() if head in heads.split()), "rest")


# the declared machine (zoom.stealth.*) in parts: names after "zoom.stealth.", the first part that matches wins
ZOOM = {"zwin": "screen.popup_ui screen.popup_client_top screen.frame_border screen.normal_ui screen.maximized_ui screen.compact_ui screen.taskbar_px screen.min_track",
        "zscreen": "screen.", "zgpu": "webgl webgpu gfx.", "ztext": "text. fonts.", "zmedia": "audio. media. voices. hw_concurrency storage.",
        "zseed": "fpp.hw_seed", "zdisplay": "display.", "zfocus": "focus.", "zwidget": "widget.", "zlib": "libraries.", "zmisc": ""}


def zoom_part(name):
    if not name.startswith("zoom.stealth."):
        return None
    tail = name[len("zoom.stealth."):]
    return next(key for key, heads in ZOOM.items() if not heads or tail.startswith(tuple(heads.split())))


def kept_prefs(arm):
    """engine-only-<f>: the prefs of family f alone; engine-minus-<f>: every pref but those of family f."""
    wanted, key = arm.startswith("engine-only-"), arm.rsplit("-", 1)[1]
    part = zoom_part if key in ZOOM else family
    return {name: value for name, value in PRODUCT["prefs"].items() if (part(name) == key) == wanted}


def make(arm, url):
    if arm.endswith("-prof"):
        base = arm[: -len("-prof")]
        if base == "ours-sys":
            return Ours(url, extra_env=profiler_env(arm))
        if base.startswith("abl-"):
            return Ours(url, engine=ENGINES[base], extra_env=profiler_env(arm))
        quiet = {"browser.warnOnQuit": False, "browser.tabs.warnOnClose": False, "browser.warnOnQuitShortcut": False}
        if base.startswith("engine-minus-"):
            prefs, env = kept_prefs(base), PRODUCT["env"]
        elif base == "engine-prefs":
            prefs, env = PRODUCT["prefs"], PRODUCT["env"]
        else:
            prefs, env = {}, os.environ
        return Retail(url, executable=os.environ["FF"], extra=dict(prefs, **quiet), env=dict(env, **profiler_env(arm)))
    if arm.endswith("-nocursor"):
        # the same arm with the drawn pointer off (the public option show_cursor=False)
        return Ours(url, engine=ENGINES.get(arm[: -len("-nocursor")]), show_cursor=False)
    if arm.startswith("abl-"):
        return Ours(url, engine=ENGINES[arm])
    if arm == "engine-onlyprefs":
        return Retail(url, executable=os.environ["FF"], extra=PRODUCT["prefs"])
    if arm == "engine-onlyenv":
        return Retail(url, executable=os.environ["FF"], env=PRODUCT["env"])
    if arm.startswith(("engine-only-", "engine-minus-")):
        return Retail(url, executable=os.environ["FF"], extra=kept_prefs(arm), env=PRODUCT["env"])
    if arm == "retail-prefs":
        return Retail(url, extra=PRODUCT["prefs"])
    if arm == "engine-bare":
        return Retail(url, executable=os.environ["FF"])
    if arm == "engine-prefs":
        return Retail(url, executable=os.environ["FF"], extra=PRODUCT["prefs"], env=PRODUCT["env"])
    if arm == "engine-norestore":
        return Retail(url, executable=os.environ["FF"], extra=dict(PRODUCT["prefs"], **{"browser.restoreWindowState.disabled": True}), env=PRODUCT["env"])
    if arm == "engine-owned":
        return Retail(url, executable=os.environ["FF"], extra=dict(PRODUCT["prefs"], **{"zoom.stealth.display.core_owned": True}), env=PRODUCT["env"])
    if arm == "ours-def":
        return OursDefault(url)
    return Retail(url) if arm.startswith("retail") else Ours(url, no_viewport=arm == "ours-nv")


async def until(condition, seconds):
    deadline = time.monotonic() + seconds
    while True:
        value = condition()
        if value:
            return value
        if time.monotonic() >= deadline:
            return None
        await asyncio.sleep(0.004)


class Arm:
    def __init__(self, arm, system, browser, run):
        self.arm, self.system, self.browser, self.run = arm, system, browser, run
        self.window, self.refocused = None, 0

    async def raise_window(self):
        self.refocused += 1
        if self.browser.page is not None:
            await self.browser.page.bring_to_front()
        window = self.window or self.system.main_window()
        if window is not None:
            self.system.raise_window(window)

    async def ready(self, seq):
        deadline = time.monotonic() + READY_S
        while time.monotonic() < deadline:
            report = await until(lambda: READY.get((self.run, seq)), REFOCUS_S)
            if report:
                return report
            await self.raise_window()
        raise RuntimeError("%s: the opener never was ready for round %d, opener: %s" % (self.arm, seq, STATE.get(self.run, "never fetched")))

    async def press(self):
        if self.arm == "ours-cli":
            at = now()
            await self.browser.page.keyboard.down("Enter")
            await asyncio.sleep(HOLD_S)
            await self.browser.page.keyboard.up("Enter")
        else:
            at = now()
            self.system.key()
            await asyncio.sleep(HOLD_S)
            self.system.key(up=True)
        return at


async def measure(arm, system, url, rounds, load, shape, counts, out):
    run = "%s-%d" % (arm, int(time.time() * 1000))
    rows, busy = [], []
    async with make(arm, url + run) as browser:
        state = Arm(arm, system, browser, run)
        try:
            await state.ready(0)
            state.window = await until(system.main_window, 30)
            if state.window is None:
                raise RuntimeError("%s: no single browser window" % arm)
            if not arm.startswith(("ours", "abl-")):
                system.set_shape(state.window, shape)
                await asyncio.sleep(1.0)
                if arm.endswith("-prof"):
                    browser.closer = lambda: system.close(state.window)
            counts["shape"][arm] = system.shape(state.window)
            if load == "busy":
                busy.extend(subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(2 * os.cpu_count()))
            await asyncio.sleep(1.0)
            for seq in range(rounds):
                await state.ready(seq)
                retries, inject, arrived = 0, None, None
                while arrived is None and retries <= 3:
                    inject = await state.press()
                    hit = await until(lambda: ARRIVED.get((run, seq)) or READY.get((run, seq + 1)), ARRIVAL_S)
                    if hit is None:
                        retries += 1
                        await state.raise_window()
                        continue
                    arrived = ARRIVED.get((run, seq))
                    break
                if arrived is None:
                    counts["lost"][arm] = counts["lost"].get(arm, 0) + 1
                    continue
                at, query = arrived
                rows.append({"arm": arm, "load": load, "seq": seq, "form": query["form"], "inject": inject, "down": float(query["down"]),
                             "call": float(query["call"]), "arrive": at, "retries": retries})
            await state.ready(rounds)
        finally:
            for process in busy:
                process.kill()
            for process in busy:
                process.wait()
            counts["refocused"][arm] = state.refocused
            for row in rows:
                report = READY.get((run, row["seq"] + 1)) or {}
                prev = report.get("prev") or {}
                if prev.get("seq") == row["seq"]:
                    row.update(stamp=prev.get("stamp"), ret=prev.get("ret"), win=prev.get("win"))
                nav = NAV.get((run, row["seq"])) or {}
                row.update({k: nav.get(k) for k in ("origin", "fetchStart", "requestStart", "responseStart", "reduce")})
                row["loaded_at"] = nav.get("load")
            out.extend(rows)


def middle(rows, form, arm, late, early):
    values = [row[late] - row[early] for row in rows if row["arm"] == arm and row["form"] == form and row[late] is not None]
    return round(statistics.median(values), 1) if values else None


async def amain(args):
    system = Windows() if WINDOWS else Linux()
    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/o?run=" % server.server_address[1]
    counts = {"shape": {}, "lost": {}, "refocused": {}, "errors": {}}
    rows = []
    order = args.arms.split(",")
    PROFILES["dir"] = args.out.resolve() / "profiles"
    PROFILES["dir"].mkdir(parents=True, exist_ok=True)
    order = order[args.shard % len(order):] + order[:args.shard % len(order)]
    for arm in order:
        if arm.startswith("abl-"):
            base = arm.replace("-prof", "").replace("-nocursor", "")
            if base not in ENGINES:
                ENGINES[base] = ablate.engine(os.environ["FF"], base, tempfile.gettempdir())
    async with Ours(url + "shape") as browser:
        first = Arm("shape", system, browser, "shape")
        await first.ready(0)
        shape = system.shape(await until(system.main_window, 30))
        PRODUCT["prefs"] = browser.session._build_prefs()
        PRODUCT["env"] = browser.session._build_env(PRODUCT["prefs"])
    counts["shape"]["asked"] = shape
    for key in list(FAMILIES) + ["rest"]:
        if "engine-only-" + key in order or "engine-minus-" + key in order:
            # names only: the values of the product's prefs are never printed
            print("FAMILY %s %s" % (key, " ".join(sorted(n for n in PRODUCT["prefs"] if family(n) == key))), flush=True)
    for key in ZOOM:
        if "engine-minus-" + key in order:
            print("ZOOM %s %s" % (key, " ".join(sorted(n for n in PRODUCT["prefs"] if zoom_part(n) == key))), flush=True)
    said = {}
    listen(said)
    for arm in order:
        print("ARM %s" % arm, file=sys.stderr, flush=True)
        said.clear()
        try:
            await measure(arm, system, url, args.rounds, args.load, shape, counts, rows)
        except Exception:  # noqa: BLE001 - one arm that breaks leaves the others their rounds
            counts["errors"][arm] = traceback.format_exc()[-1500:]
            print("ERROR %s: %s" % (arm, counts["errors"][arm]), flush=True)
        counts.setdefault("said", {})[arm] = dict(said)
        print("SAID %s %s" % (arm, json.dumps(said)), flush=True)
    server.shutdown()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "rows.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    meta = {"platform": sys.platform, "load": args.load, "shard": args.shard, "cpus": os.cpu_count(), "rounds": args.rounds, "order": order, **counts}
    (args.out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("META " + json.dumps(meta), flush=True)
    for arm in order:
        line = {form: (middle(rows, form, arm, "arrive", "call"), middle(rows, form, arm, "arrive", "inject")) for form in args.forms.split(",")}
        print("MEDIAN %s n=%d (request-call, request-key) %s" % (arm, sum(1 for r in rows if r["arm"] == arm), json.dumps(line)), flush=True)
    motion = {arm: sorted({str(r.get("reduce")) for r in rows if r["arm"] == arm}) for arm in order}
    same = len({tuple(v) for v in motion.values()}) == 1 and "None" not in {x for v in motion.values() for x in v}
    print("MOTION prefers-reduced-motion reduce %s %s" % (json.dumps(motion), "same" if same else "DIFFERENT"), flush=True)
    return 1 if not same or counts["errors"] or len(rows) < 0.9 * args.rounds * len(order) else 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--load", choices=("idle", "busy"), required=True)
    parser.add_argument("--arms", default=",".join(ARMS))
    parser.add_argument("--shard", type=int, required=True)
    parser.add_argument("--rounds", type=int, default=30, help="openings per arm")
    parser.add_argument("--forms", default="popup,tab,link", help="forms of opening, in turn")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    global OPENER
    fixed = b"const FORMS = ['popup', 'tab', 'popup', 'tab', 'link', 'assign'];"
    assert OPENER.count(fixed) == 1
    OPENER = OPENER.replace(fixed, ("const FORMS = %s;" % json.dumps(args.forms.split(","))).encode())
    if WINDOWS:
        return asyncio.run(amain(args))
    from _x_window_frame import a_window_manager

    with a_window_manager(os.environ["DISPLAY"]):
        return asyncio.run(amain(args))


if __name__ == "__main__":
    sys.exit(main())
