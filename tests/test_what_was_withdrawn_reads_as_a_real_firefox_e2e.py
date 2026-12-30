"""Readings that were once filed as differences and are not: each is read here on our browser and on a real Firefox 162 of the same run, so that the day one becomes a difference the case is red.

ONE ROAD ON BOTH SIDES. A command of the client is compared with the gesture of a person who means the same: the button of the toolbar for ``go_back``, the address bar for ``goto``, the mouse of the system
for ``page.mouse``, a browser nobody drives for a prompt the client accepts. The server is told by the page itself (``sendBeacon``), so no case waits for a fixed time.

WHAT IS ASKED OF A READING WITH TWO ANSWERS. Where retail itself does not always read the same, ours is read a fixed number of times, never again, and each of its readings has to be among those retail gave in
this run; retail is read until it has given each of ours, within a fixed number of readings."""
from __future__ import annotations

import contextlib
import json
import socket
import statistics
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import urlsplit

import _reference_profile
import pytest
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _stock_twin import stock_client
from _waits import wait_until
from _window_origin import DEADLINE_S, launch_case
from _x_window_frame import a_window_manager

#: Alone on the machine: one case reads durations, two drive the mouse of the system, and the retail references read the focus of a desktop.
pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

CASE = "1920x1080-dpr1.0"
WINDOWS = sys.platform == "win32"


# ------------------------------------------------------------------------------------------------ the server

#: In every page that tells something after its load: one round trip first, so that the load is over when the test goes on, then a beacon, which holds nothing back from the back-forward cache.
TELL = "const tell = async what => { await (await fetch('/before')).text(); navigator.sendBeacon('/report', JSON.stringify(what)); };"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *args: Any) -> None:
        pass

    def _send(self, status: int, body: bytes = b"", headers: Any = ()) -> None:
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle(self) -> None:
        try:
            super().handle()
        except OSError:                     # a browser that ends resets its connections
            pass
        finally:
            self.server.connections(-1)     # type: ignore[attr-defined]

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        page = self.server.pages.get(url.path)      # type: ignore[attr-defined]
        if url.path == "/before":
            self._send(200, b"", [("Content-Type", "text/plain")])
        elif page is None:
            self._send(404)
        else:
            kind = "text/javascript" if url.path.endswith(".js") else "text/html; charset=utf-8"
            no_store = [("Cache-Control", "no-store")] if "n=1" in url.query.split("&") else []
            self._send(200, page.encode("utf-8"), [("Content-Type", kind)] + no_store)

    def do_POST(self) -> None:
        said = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "null")
        self.server.told(said)              # type: ignore[attr-defined]
        self._send(204)


class _Pages(LocalServer):
    """One origin of its own (its port): the pages, and what they told."""

    def __init__(self, pages: dict[str, str]):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.pages, self.reports, self._open, self._changed = pages, [], 0, threading.Condition()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def process_request(self, request: Any, client_address: Any) -> None:
        self.connections(1)                 # counted where connections are accepted, one after the other
        super().process_request(request, client_address)

    def url(self, path: str) -> str:
        return "http://127.0.0.1:%d%s" % (self.server_address[1], path)

    def told(self, said: Any) -> None:
        with self._changed:
            self.reports.append(said)
            self._changed.notify_all()

    def connections(self, more: int) -> None:
        with self._changed:
            self._open += more
            self._changed.notify_all()

    def wait(self, count: int) -> list:
        with self._changed:
            assert self._changed.wait_for(lambda: len(self.reports) >= count, DEADLINE_S), "blocked: %d reports of %d: %s" % (len(self.reports), count, self.reports)
            return list(self.reports)

    def until(self, found: Callable[[list], Any], what: str) -> None:
        """Returns once ``found`` is true of what was told."""
        with self._changed:
            assert self._changed.wait_for(lambda: found(self.reports), DEADLINE_S), "blocked: %s: %s" % (what, self.reports)

    def wait_for(self, key: str) -> Any:
        """The first report that has ``key``: a dictionary that holds it, or a list that begins with it."""
        def found() -> list:
            return [r for r in self.reports if (isinstance(r, dict) and key in r) or (isinstance(r, list) and r[:1] == [key])]

        with self._changed:
            assert self._changed.wait_for(found, DEADLINE_S), "blocked: no report with %r: %s" % (key, self.reports)
            return found()[0]

    def drain(self) -> list:
        """What was told once every connection of a browser that has ended is read: ours is accepted after theirs, and then none is open."""
        with socket.create_connection(("127.0.0.1", self.server_address[1]), DEADLINE_S) as last:
            last.sendall(b"GET /before HTTP/1.1\r\nHost: a\r\nConnection: close\r\n\r\n")
            while last.recv(4096):
                pass
        with self._changed:
            assert self._changed.wait_for(lambda: self._open == 0, DEADLINE_S), "blocked: %d connections of an ended browser stay open" % self._open
            return list(self.reports)


@contextlib.contextmanager
def _serving(pages: dict[str, str]):
    server = _Pages(pages)
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


# ------------------------------------------------------------------------------------------------ retail

#: A Firefox whose new tab is the blank one.
BLANK_PREFS = {"remote.prefs.recommended": False, "browser.newtabpage.enabled": False}
WIN = "const win = Services.wm.getMostRecentWindow('navigator:browser');"


@contextlib.contextmanager
def _retail_interface():
    """Retail whose own toolbar is used, on the second launch of a profile."""
    session = RetailSession(retail_executable(), 1.0, prefs=BLANK_PREFS, reads_focus=True)
    session.warm = True
    with session:
        yield session


def _chrome(session: RetailSession, script: str, *args: Any) -> Any:
    return session.call("chrome", "WebDriver:ExecuteScript", {"script": WIN + script, "args": list(args)})["value"]


def _wait_chrome(session: RetailSession, script: str, *args: Any) -> None:
    assert wait_until(lambda: _chrome(session, script, *args), DEADLINE_S, lambda: time.sleep(0.05)), "blocked: the retail window never read true: %s" % script


def _new_tab(session: RetailSession) -> None:
    _chrome(session, "while (win.gBrowser.tabs.length > 1) win.gBrowser.removeTab(win.gBrowser.tabs[1]); win.BrowserCommands.openTab(); return true;")
    _wait_chrome(session, "return win.gBrowser.tabs.length === 2 && win.gBrowser.selectedTab === win.gBrowser.tabs[1] && !win.gBrowser.selectedTab.hasAttribute('busy')"
                          " && ['about:newtab', 'about:blank'].includes(win.gBrowser.selectedBrowser.currentURI.spec);")
    session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": "const done = arguments[arguments.length - 1]; Services.tm.idleDispatchToMainThread(() => done(true));", "args": []})


def _address_bar(session: RetailSession, url: str) -> None:
    _chrome(session, "win.gURLBar.focus(); win.gURLBar.value = arguments[0]; win.gURLBar.handleCommand(); return true;", url)


def _shown(session: RetailSession, url: str) -> None:
    """``url`` typed in the address bar, and its page loaded."""
    _address_bar(session, url)
    _wait_chrome(session, "return win.gBrowser.selectedBrowser.currentURI.spec === arguments[0] && !win.gBrowser.selectedTab.hasAttribute('busy');", url)


def _click_at(session: RetailSession, where: str, *args: Any) -> None:
    """A press and a release of the left button on the window, at the point ``where`` (JS that sets ``x`` and ``y``)."""
    _chrome(session, where + " for (const type of ['mousedown', 'mouseup']) win.synthesizeMouseEvent(type, x, y, {button: 0, clickCount: 1, modifiers: 0, inputSource: 1},"
                             " {isDOMEventSynthesized: true, isAsyncEnabled: true}); return true;", *args)


def _toolbar(session: RetailSession, button: str) -> None:
    _wait_chrome(session, "const b = win.document.getElementById(arguments[0]); return !!b && !b.disabled;", button)
    _click_at(session, "const r = win.document.getElementById(arguments[0]).getBoundingClientRect(); const x = r.left + r.width / 2, y = r.top + r.height / 2;", button)


class _OpenedFromALink(RetailSession):
    """Retail as a person meets it: a profile used once before, nobody driving it, the address on its command line."""

    def __init__(self) -> None:
        super().__init__(retail_executable(), 1.0, prefs={"remote.prefs.recommended": False})
        self.warm = True
        self._used = False

    def _launch(self, env, extra=()) -> None:
        if not self._used:              # the first launch of the profile is driven and ends; the one that is read is not started here
            super()._launch(env, extra)
            self._used = True
        self._env = env

    def open(self, url: str) -> None:
        command = [self.executable, "-profile", self._profile, url]
        if WINDOWS:
            command.insert(1, "-wait-for-browser")
        self._process = subprocess.Popen(command, env=self._env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ------------------------------------------------------------------------------------------------ the hand of the system

class _Hand:
    """The mouse and the keys of the system: SendInput on Windows, XTEST on the display of the retail browser on Linux."""

    def __init__(self, display: str = ""):
        if WINDOWS:
            from _system_input import SystemInput

            self.system = SystemInput()
            return
        import ctypes

        self.x11, self.xtst = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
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
        self.display = self.x11.XOpenDisplay(display.encode())
        assert self.display, "XOpenDisplay failed"

    def move(self, x: float, y: float) -> None:
        if WINDOWS:
            self.system.move(x, y)
            return
        self.xtst.XTestFakeMotionEvent(self.display, -1, round(x), round(y), 0)
        self.x11.XFlush(self.display)

    def button(self, down: bool) -> None:
        if WINDOWS:
            self.system.button(("down" if down else "up", "left"))
            return
        self.xtst.XTestFakeButtonEvent(self.display, 1, int(down), 0)
        self.x11.XFlush(self.display)

    def key(self, name: str) -> None:
        """``name``: "f5" or "enter"."""
        if WINDOWS:
            code = {"f5": 0x74, "enter": 0x0D}[name]
            self.system._send_key(code, 0)
            self.system._send_key(code, self.system.KEYUP)
            return
        code = self.x11.XKeysymToKeycode(self.display, self.x11.XStringToKeysym({"f5": b"F5", "enter": b"Return"}[name]))
        for down in (1, 0):
            self.xtst.XTestFakeKeyEvent(self.display, code, down, 0)
        self.x11.XFlush(self.display)

    def close(self) -> None:
        if not WINDOWS:
            self.x11.XCloseDisplay(self.display)


@contextlib.contextmanager
def _hand_on(session: RetailSession, monkeypatch: pytest.MonkeyPatch):
    """The hand of the system where ``session`` shows its browser; on Linux with a window manager on that display."""
    if WINDOWS:
        yield _Hand()
        return
    env = session._display._display.launch_env()
    with monkeypatch.context() as patch:
        for name, value in env.items():
            if value is None:
                patch.delenv(name, raising=False)
            else:
                patch.setenv(name, value)
        with a_window_manager(env["DISPLAY"]):
            hand = _Hand(env["DISPLAY"])
            try:
                yield hand
            finally:
                hand.close()


def _to_the_front() -> None:
    if WINDOWS:
        from _foreign_window import browser_window, take_the_front

        assert wait_until(browser_window, DEADLINE_S, lambda: time.sleep(0.05)) and take_the_front(browser_window()), "blocked: the window of retail did not get the front of the desktop"


# ------------------------------------------------------------------------------------------------ the verdicts

def _among_retail(ours: Callable[[], str], retail: Callable[[], str], ours_times: int, at_least: int, at_most: int) -> None:
    mine = [ours() for _ in range(ours_times)]
    theirs: list[str] = []
    while len(theirs) < at_least or (len(theirs) < at_most and not set(mine) <= set(theirs)):
        theirs.append(retail())
    print("ours %s\nretail %s" % (mine, theirs))
    assert set(mine) <= set(theirs), "a reading of ours that retail Firefox 162 never gave:\n  ours: %s\n  retail, %d readings: %s" % (sorted(set(mine) - set(theirs)), len(theirs), sorted(set(theirs)))


@contextlib.contextmanager
def _client_page(browser: Any, **options: Any):
    context = browser.new_context(**options)
    try:
        yield context.new_page()
    finally:
        context.close()


# ------------------------------------------------------------------------------------------------ the first page of a browser

#: The frame of another site is appended while its page is still loading.
EARLY_FRAME = {
    "/top": """<!doctype html><meta charset=utf-8><body><script>
const f = document.createElement('iframe'), began = performance.now();
f.onload = () => navigator.sendBeacon('/report', JSON.stringify({ms: performance.now() - began}));
f.src = 'http://localhost:' + location.port + '/frame';
document.body.appendChild(f);
</script>""",
    "/frame": "<!doctype html><title>frame</title>",
}
#: The launches of each browser whose median is compared.
LAUNCHES = 7


def test_a_frame_of_another_site_on_the_first_page_loads_within_what_retail_takes_just_opened(firefox_binary):
    """Retail takes less once it has been open for a while and more when a link has just opened it: ours, just opened, is not slower than the second."""
    ours: list[float] = []
    retail: list[float] = []
    for _ in range(LAUNCHES):
        with _serving(EARLY_FRAME) as server, launch_case(firefox_binary, CASE) as browser:
            browser.new_page().goto(server.url("/top"))
            ours.append(server.wait_for("ms")["ms"])
        with _serving(EARLY_FRAME) as server, _OpenedFromALink() as linked:
            linked.open(server.url("/top"))
            retail.append(server.wait_for("ms")["ms"])
    mine, theirs = statistics.median(ours), statistics.median(retail)
    line = "append to load of a frame of another site, first page: ours %.0f ms %s, retail just opened %.0f ms %s" % (mine, sorted(map(round, ours)), theirs, sorted(map(round, retail)))
    print(line)
    assert mine <= theirs + max(10.0, 0.1 * theirs), line


# ------------------------------------------------------------------------------------------------ back, forward, reload

#: A new tab shows this before the pages that read ``history``: whether the blank page of its start still counts there for its first page is not of these readings,
#: and both browsers have it now one way and now the other.
START = {"/start": "<!doctype html><title>start</title>"}

CHAIN_PAGE = """<!doctype html><meta charset=utf-8><title>h</title><script>
""" + TELL + """
addEventListener('pageshow', e => {
  const entry = navigation.currentEntry;
  tell([location.pathname.slice(1), e.persisted ? 'bfcache' : 'load', history.length, performance.getEntriesByType('navigation')[0].type,
      entry ? entry.index : null]);
});
</script>"""
CHAIN = dict(START, **{path: CHAIN_PAGE for path in ("/a", "/b", "/c")})


def _walk(server: _Pages, steps: list[Callable[[], Any]]) -> str:
    for number, step in enumerate(steps, 1):
        step()
        server.wait(number)
    return json.dumps(server.wait(len(steps)))


def test_back_forward_and_reload_by_the_client_read_as_by_the_toolbar(firefox_binary):
    with launch_case(firefox_binary, CASE) as browser, _retail_interface() as session:
        def ours() -> str:
            with _serving(CHAIN) as server, _client_page(browser) as page:
                page.goto(server.url("/start"))
                return _walk(server, [lambda: page.goto(server.url("/a")), lambda: page.goto(server.url("/b")), lambda: page.goto(server.url("/c")),
                                      page.go_back, page.go_back, page.go_forward, page.reload])

        def retail() -> str:
            with _serving(CHAIN) as server:
                _new_tab(session)
                _shown(session, server.url("/start"))
                return _walk(server, [lambda: _address_bar(session, server.url("/a")), lambda: _address_bar(session, server.url("/b")),
                                      lambda: _address_bar(session, server.url("/c")), lambda: _toolbar(session, "back-button"),
                                      lambda: _toolbar(session, "back-button"), lambda: _toolbar(session, "forward-button"),
                                      lambda: _toolbar(session, "reload-button")])

        _among_retail(ours, retail, 3, 3, 12)


# ------------------------------------------------------------------------------------------------ the first page of a tab

# ------------------------------------------------------------------------------------------------ with a service worker

WORKER_PAGE = """<!doctype html><meta charset=utf-8><title>h</title><script>
""" + TELL + """
const log = x => sessionStorage.setItem('log', (sessionStorage.getItem('log') || '') + x + ' ');
const controlled = navigator.serviceWorker.register('/sw.js').then(() => navigator.serviceWorker.ready).then(() => navigator.serviceWorker.controller
    || new Promise(taken => navigator.serviceWorker.addEventListener('controllerchange', taken, {once: true})));
addEventListener('pagehide', e => log(location.pathname.slice(1) + ':pagehide=' + e.persisted));
addEventListener('pageshow', async e => {
  await controlled;
  const hidden = sessionStorage.getItem('log') || '';
  sessionStorage.removeItem('log');
  tell([location.pathname.slice(1), e.persisted ? 'bfcache' : 'load', performance.getEntriesByType('navigation')[0].type,
      !!navigator.serviceWorker.controller, hidden.trim()]);
});
</script>"""
WORKER = {"/a": WORKER_PAGE, "/b": WORKER_PAGE,
          "/sw.js": "addEventListener('fetch', e => e.respondWith(fetch(e.request))); addEventListener('activate', e => e.waitUntil(clients.claim()));"}


def test_back_and_forward_with_a_service_worker_read_as_by_the_toolbar(firefox_binary):
    with launch_case(firefox_binary, CASE) as browser, _retail_interface() as session:
        def ours() -> str:
            with _serving(WORKER) as server, _client_page(browser) as page:
                return _walk(server, [lambda: page.goto(server.url("/a?n=1")), lambda: page.goto(server.url("/b?n=1")),
                                      page.reload, page.go_back, page.go_forward])

        def retail() -> str:
            with _serving(WORKER) as server:
                _new_tab(session)
                return _walk(server, [lambda: _address_bar(session, server.url("/a?n=1")), lambda: _address_bar(session, server.url("/b?n=1")),
                                      lambda: _toolbar(session, "reload-button"), lambda: _toolbar(session, "back-button"),
                                      lambda: _toolbar(session, "forward-button")])

        _among_retail(ours, retail, 3, 3, 12)


# ------------------------------------------------------------------------------------------------ back over a frame

FRAME_PAGE = """<!doctype html><meta charset=utf-8><style>body{margin:0}a{display:block;width:200px;height:100px}</style><a href=/two>next</a><script>
""" + TELL + """
addEventListener('pageshow', e => requestAnimationFrame(() => requestAnimationFrame(() =>
    tell([location.pathname, history.length, performance.getEntriesByType('navigation')[0].type, e.persisted]))));
</script>"""
FRAMED = {
    "/top": """<!doctype html><meta charset=utf-8><style>body{margin:0}iframe{border:0;width:300px;height:200px}</style><body><script>
""" + TELL + """
const f = document.createElement('iframe');
f.src = 'http://localhost:' + location.port + '/one';
document.body.appendChild(f);
addEventListener('pageshow', () => tell(['top', history.length]));
</script>""",
    "/one": FRAME_PAGE, "/two": FRAME_PAGE, **START,
}
#: The centre of the link of the frame, in the content area.
LINK = (100, 50)


def _framed(server: _Pages, open_: Callable[[], Any], press: Callable[[], Any], back: Callable[[], str], forward: Callable[[], str]) -> dict[str, Any]:
    """What the pages told at each step, and what the step answered to the one who asked it."""
    answers = []
    open_()
    server.wait(2)
    press()
    server.wait(3)
    for count, travel in ((4, back), (5, forward)):
        answers.append(travel())
        server.wait(count)
    told = server.wait(5)
    return {"pages": json.dumps(sorted(told[:2], key=json.dumps) + told[2:]), "answers": answers}


def _framed_by_the_client(browser: Any) -> dict[str, Any]:
    def answered(call: Callable[[], Any]) -> str:
        try:
            call()
        except Exception as error:  # noqa: BLE001  the kind of the error is the reading
            return type(error).__name__
        return "no error"

    with _serving(FRAMED) as server, _client_page(browser) as page:
        page.goto(server.url("/start"))
        return _framed(server, lambda: page.goto(server.url("/top")), lambda: page.frame_locator("iframe").locator("a").click(),
                       lambda: answered(page.go_back), lambda: answered(page.go_forward))


def test_back_over_a_frame_of_another_site_reads_as_retail_and_answers_as_stock(firefox_binary):
    """The pages read what they read on retail. The client waits for a navigation of the top page and only the frame navigates: it answers what the client of Playwright answers on its own Firefox."""
    with launch_case(firefox_binary, CASE) as browser:
        mine = _framed_by_the_client(browser)
    with stock_client()() as playwright:
        stock = playwright.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
        try:
            theirs = _framed_by_the_client(stock)
        finally:
            stock.close()
    assert mine["answers"] == theirs["answers"], "go_back and go_forward answer %s, those of Playwright on its Firefox %s" % (mine["answers"], theirs["answers"])

    with _retail_interface() as session:
        def retail() -> str:
            def travel(button: str) -> Callable[[], str]:
                return lambda: _toolbar(session, button) or ""

            with _serving(FRAMED) as server:
                _new_tab(session)
                _shown(session, server.url("/start"))
                return _framed(server, lambda: _address_bar(session, server.url("/top")),
                               lambda: _click_at(session, "const r = win.gBrowser.selectedBrowser.getBoundingClientRect(); const x = r.left + arguments[0], y = r.top + arguments[1];", *LINK),
                               travel("back-button"), travel("forward-button"))["pages"]

        _among_retail(lambda: mine["pages"], retail, 1, 1, 4)


# ------------------------------------------------------------------------------------------------ a reload whose prompt is accepted

RELOAD_PAGE = {"/a": """<!doctype html><meta charset=utf-8><title>r</title>
<style>body{margin:0}button{position:fixed;left:40px;top:40px;width:200px;height:80px}</style><button id=b>b</button><script>
""" + TELL + """
const beacon = what => navigator.sendBeacon('/report', JSON.stringify(what));
const note = name => {
  const all = JSON.parse(sessionStorage.getItem('log') || '[]');
  all.push(name + '=' + +navigator.userActivation.isActive + +navigator.userActivation.hasBeenActive);
  sessionStorage.setItem('log', JSON.stringify(all));
};
addEventListener('pointerdown', () => note('pointerdown'), true);
addEventListener('pagehide', () => note('pagehide'));
addEventListener('beforeunload', e => { note('beforeunload'); e.preventDefault(); beacon({asked: 1}); });
b.addEventListener('mouseover', () => beacon({over: 1}), {once: true});
b.addEventListener('click', () => { note('click'); beacon({clicked: 1}); });
const load = +(sessionStorage.getItem('n') || 0) + 1;
sessionStorage.setItem('n', load);
addEventListener('pageshow', () => {
  note('pageshow' + load);
  const said = {log: JSON.parse(sessionStorage.getItem('log')), place: [window.mozInnerScreenX, window.mozInnerScreenY, devicePixelRatio]};
  requestAnimationFrame(() => requestAnimationFrame(() => tell({['load' + load]: said})));
});
</script>"""}
BUTTON = (140, 80)


def test_a_reload_whose_prompt_was_accepted_leaves_the_activation_a_person_leaves(firefox_binary, monkeypatch):
    """The reference is a Firefox nobody drives: a driven one accepts the prompt by itself, on the road that is under test."""
    def reading(server: _Pages) -> str:
        return " ".join(server.wait_for("load2")["load2"]["log"])

    with launch_case(firefox_binary, CASE) as browser:
        def ours() -> str:
            with _serving(RELOAD_PAGE) as server, _client_page(browser) as page:
                page.on("dialog", lambda dialog: dialog.accept())
                page.goto(server.url("/a"))
                server.wait_for("load1")
                page.mouse.click(*BUTTON)
                server.wait_for("clicked")
                page.reload()
                return reading(server)

        def retail() -> str:
            with _serving(RELOAD_PAGE) as server, _OpenedFromALink() as linked, _hand_on(linked, monkeypatch) as hand:
                linked.open(server.url("/a"))
                left, top, scale = server.wait_for("load1")["load1"]["place"]
                _to_the_front()
                hand.move((left + 700) * scale, (top + 500) * scale)
                hand.move((left + BUTTON[0]) * scale, (top + BUTTON[1]) * scale)
                server.wait_for("over")
                hand.button(True)
                hand.button(False)
                server.wait_for("clicked")
                hand.key("f5")
                server.wait_for("asked")

                def accepted() -> bool:     # the prompt takes no key in its first second
                    hand.key("enter")
                    return any("load2" in report for report in server.reports)

                assert wait_until(accepted, DEADLINE_S, lambda: time.sleep(0.5)), "blocked: the prompt of retail was never accepted: %s" % server.reports
                return reading(server)

        _among_retail(ours, retail, 3, 2, 5)


# ------------------------------------------------------------------------------------------------ a drag of small moves

#: Firefox drops what a person does to a document until it has drawn 3 frames since it began to load and 100 ms have passed (``nsPresContext::UserInputEventsAllowed``,
#: the prefs ``dom.input_events.security`` of StaticPrefList.yaml). No event of a page says so: the page waits for the two conditions itself and then tells.
DRAG_PAGE = {"/a": """<!doctype html><meta charset=utf-8><title>drag</title>
<style>body{margin:0}div{position:fixed;width:120px;height:80px;background:#ccc;user-select:none}
#src{left:40px;top:40px}#dst{left:400px;top:40px}</style>
<div id=src draggable=true>src</div><div id=dst>dst</div><script>
window.got = [];
for (const type of ['pointerdown', 'mousedown', 'pointermove', 'mousemove', 'pointerup', 'mouseup', 'click', 'dragstart', 'dragenter',
                    'dragleave', 'dragover', 'drop', 'dragend', 'pointercancel'])
  document.addEventListener(type, e => {
    if (type === 'dragstart') e.dataTransfer.setData('text/plain', 'x');
    if (type === 'drop' || type === 'dragenter' || type === 'dragover') e.preventDefault();
    const at = e.target.id || (e.target.parentNode && e.target.parentNode.id) || e.target.nodeName;
    if (!['pointermove', 'mousemove', 'dragover'].includes(type)) got.push(type + '@' + at);
    navigator.sendBeacon('/report', JSON.stringify([type, e.clientX]));
  }, true);
addEventListener('load', () => {
  const since = performance.getEntriesByType('navigation')[0].domInteractive;
  let frames = 0, ready = false;
  const draw = () => requestAnimationFrame(() => {
    if (ready) navigator.sendBeacon('/report', '["drew"]');
    else if (++frames >= 3 && performance.now() - since >= 100) ready = navigator.sendBeacon('/report', '["takes input"]');
    draw();
  });
  draw();
});
</script>"""}
FROM, TO, AWAY, STEP = (100, 80), (460, 80), (700, 500), 5
VIEWPORT = {"width": 1200, "height": 700}


def _drag(server: _Pages, move: Callable[[float, float], Any], press: Callable[[bool], Any], got: Callable[[], list]) -> str:
    """One road of moves, each made once, and the page has drawn a frame before the next; the first once the document takes input.

    The page says itself that it drew: while a drag of the system is on, a browser may answer nothing that is asked of it.

    Up to the birth of the drag the page hears every move. A drag of the system is born between two moves, and the one made while it is born reaches nobody: from there no
    move is waited for by itself, but the page has heard the drag at the end of the road before the button is let go."""
    def born(reports: list) -> bool:
        return any(told[0] == "dragstart" for told in reports)

    def drew(reports: list) -> int:
        return sum(told == ["drew"] for told in reports)

    def moved(x: float, y: float) -> None:
        before = len(server.reports)
        move(x, y)
        server.until(lambda reports: born(reports) or any(len(told) == 2 and abs(told[1] - x) <= 1 for told in reports[before:]), "no report of the move to %s" % ((x, y),))
        seen = drew(server.reports)         # one of the next may have left before the move reached the page: the third is of a frame after it
        server.until(lambda reports: drew(reports) >= seen + 3, "no frame drawn after the move to %s" % ((x, y),))

    server.wait_for("takes input")
    moved(*AWAY)
    moved(*FROM)
    press(True)
    server.wait_for("mousedown")
    for x in range(FROM[0] + STEP, TO[0] + 1, STEP):
        moved(x, FROM[1])
    server.until(lambda reports: any(told[0] in ("dragenter", "dragover") and abs(told[1] - TO[0]) <= 1 for told in reports), "the drag never reached %s" % (TO,))
    press(False)
    server.wait_for("dragend")
    return " ".join(got())


def test_a_drag_of_small_moves_enters_what_the_mouse_of_a_person_enters(firefox_binary, monkeypatch):
    with launch_case(firefox_binary, CASE) as browser:
        def ours() -> str:
            with _serving(DRAG_PAGE) as server, _client_page(browser, viewport=VIEWPORT) as page:
                page.goto(server.url("/a"))
                return _drag(server, page.mouse.move, lambda down: page.mouse.down() if down else page.mouse.up(),
                             lambda: page.evaluate("() => got"))

        mine = [ours() for _ in range(2)]

    session = RetailSession(retail_executable(), 1.0, reads_focus=True)
    session.warm = True
    with session, _hand_on(session, monkeypatch) as hand:
        session.set_inner_size((VIEWPORT["width"], VIEWPORT["height"]))
        driver = RetailDriver(session)

        def retail() -> str:
            with _serving(DRAG_PAGE) as server:
                driver.goto(server.url("/a"))
                left, top, scale = driver.eval("[window.mozInnerScreenX, window.mozInnerScreenY, devicePixelRatio]")
                _to_the_front()
                return _drag(server, lambda x, y: hand.move((left + x) * scale, (top + y) * scale), hand.button,
                             lambda: driver.eval("(window.wrappedJSObject || window).got"))

        readings = iter(mine)
        _among_retail(lambda: next(readings), retail, len(mine), 2, 5)
