"""F537: the share of new pages whose first script reads history.length 2, by four roads, turn by turn.

The arms, one browser each, each giving one new window per turn:
- ours: the newer engine, a new page of the client and a goto;
- typed: retail, a new window by Firefox's own OpenBrowserWindow and the address typed in its bar, as the test of the package does;
- loaded: retail, the same new window, navigated from the chrome by the call Playwright's driver makes for a goto;
- hand: our newer engine with the preferences and variables of the package, driven as retail is in ``typed``.
Retail's share was seen to rise while its session ages, so every row carries its turn.

Only rows that start with TRIAL leave the machine: numbers and names of arms.

usage: f537.py run <tests of the package> <rounds> <exe> <seal>
"""
from __future__ import annotations

import contextlib
import itertools
import json
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

ARMS = ("ours", "typed", "loaded", "hand")
IDLE = "const done = arguments[arguments.length - 1]; Services.tm.idleDispatchToMainThread(() => done(true));"
LOAD = ("win.gBrowser.selectedBrowser.browsingContext.loadURI(Services.io.newURI(arguments[0]), {"
        " triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(), loadFlags: Ci.nsIWebNavigation.LOAD_FLAGS_IS_LINK,"
        " referrerInfo: null, hasValidUserGestureActivation: true }); return true;")
OWN_DISPLAY = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")


def _the_test(tests: str):
    sys.path.insert(0, tests)
    import test_what_was_withdrawn_reads_as_a_real_firefox_e2e as module
    return module


def child(tests: str, exe: str) -> None:
    w = _the_test(tests)
    from _window_origin import launch_case

    with launch_case(exe, w.CASE) as browser:
        print("R ready", flush=True)
        for line in sys.stdin:
            if line.strip() != "tab":
                break
            with w._serving(w.FIRST) as server, w._client_page(browser) as page:
                page.goto(server.url("/first"))
                print("R %s" % json.dumps(server.wait(1)[0]), flush=True)


class Ours:
    def __init__(self, tests: str, exe: str, seal: str):
        self.process = subprocess.Popen([sys.executable, os.path.abspath(__file__), "child", tests, exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, env=dict(os.environ, INVISIBLE_SEAL_FILE=seal))
        self.said()                                     # ready

    def said(self):
        while True:
            line = self.process.stdout.readline()
            if not line:
                raise RuntimeError("the process of one of our browsers ended, exit %s" % self.process.wait())
            if line.startswith("R "):
                word = line[2:].strip()
                return word if word == "ready" else json.loads(word)

    def tab(self):
        self.process.stdin.write("tab\n")
        self.process.stdin.flush()
        return self.said()

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.stdin.write("end\n")
            self.process.stdin.close()
            self.process.wait(120)


def of_the_package(exe: str):
    """The preferences in ``user.js`` of the browser ``ours`` runs, and what its environment has more than ours. Neither is ever printed."""
    import psutil

    under = os.path.normcase(os.path.realpath(Path(exe).parent)) + os.sep
    for process in psutil.process_iter(["exe", "cmdline"]):
        found, line = process.info["exe"], process.info["cmdline"] or []
        if (found and os.path.normcase(os.path.realpath(found)).startswith(under) and "-contentproc" not in line
                and "-profile" in line[:-1]):
            text = Path(line[line.index("-profile") + 1], "user.js").read_text("utf-8")
            prefs = dict(json.loads("[%s]" % inner) for inner in re.findall(r"^user_pref\((.*)\);\r?$", text, re.M))
            variables = {name: value for name, value in process.environ().items()
                         if os.environ.get(name) != value and name not in OWN_DISPLAY}
            return prefs, variables
    raise RuntimeError("the browser of ours was not found")


@contextlib.contextmanager
def with_variables(variables):
    before = {name: os.environ.get(name) for name in variables}
    os.environ.update(variables)
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _tree(session) -> set:
    """The processes of one session, found by the profile on their command line."""
    import psutil

    profile = os.path.normcase(session._profile)
    pids = set()
    for process in psutil.process_iter(["cmdline"]):
        if any(os.path.normcase(part) == profile for part in process.info["cmdline"] or []):
            pids.add(process.pid)
            pids.update(found.pid for found in process.children(recursive=True))
    assert pids, "a session without a process"
    return pids


def _user32():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowExW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    return user32


def _owner(window) -> int:
    import ctypes
    from ctypes import wintypes

    owner = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(window, ctypes.byref(owner))
    return owner.value


def _window_of(pids: set) -> int:
    """The first visible Firefox window of those processes."""
    user32 = _user32()
    window = user32.FindWindowExW(None, None, "MozillaWindowClass", None)
    while window:
        if _owner(window) in pids and user32.IsWindowVisible(window):
            return window
        window = user32.FindWindowExW(None, window, "MozillaWindowClass", None)
    return 0


def _road(w, side: dict, url: str, typed: bool) -> int:
    """The road of the test of the package up to the keys; the session is brought to the front first, as it is alone on the desktop in the test.
    Returns 1 if a window of the session was in front when the address was given."""
    from _foreign_window import take_the_front

    session, first, pids = side["session"], side["first"], side["pids"]
    w._switch_to(session, first)
    w._chrome(session, "for (const other of [...Services.wm.getEnumerator('navigator:browser')].slice(1)) other.close(); return true;")
    w._wait_chrome(session, "return [...Services.wm.getEnumerator('navigator:browser')].length === 1;")
    window = _window_of(pids)
    assert window and take_the_front(window), "blocked: the session did not get the front"
    before = set(w._windows(session))
    w._chrome(session, "win.OpenBrowserWindow(); return true;")
    assert w.wait_until(lambda: len(set(w._windows(session)) - before) == 1, w.DEADLINE_S, lambda: time.sleep(0.05)), "blocked: no new window"
    w._switch_to(session, (set(w._windows(session)) - before).pop())
    w._wait_chrome(session, "return !!win.gBrowserInit && win.gBrowserInit.delayedStartupFinished && win.gBrowser.tabs.length === 1"
                            " && !win.gBrowser.selectedTab.hasAttribute('busy') && win.gBrowser.selectedBrowser.currentURI.spec === 'about:blank';")
    session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": IDLE, "args": []})
    front = int(_owner(_user32().GetForegroundWindow()) in pids)
    if typed:
        w._chrome(session, "win.gURLBar.focus(); return true;")
        keys = [{"type": kind, "value": key} for key in [*url, w.ENTER] for kind in ("keyDown", "keyUp")]
        session.call("chrome", "WebDriver:PerformActions", {"actions": [{"type": "key", "id": "keyboard", "actions": keys}]})
    else:
        w._chrome(session, LOAD, url)
    return front


def _side(w, session) -> dict:
    return {"session": session, "first": w._windows(session)[0], "pids": _tree(session)}


def run(tests: str, rounds: int, exe: str, seal: str) -> None:
    w = _the_test(tests)
    from _retail_reference import RetailSession

    ours = None
    sessions = []
    counts = {arm: {} for arm in ARMS}
    fronts = {arm: 0 for arm in ARMS if arm != "ours"}
    began = time.monotonic()
    try:
        ours = Ours(tests, exe, seal)
        prefs, variables = of_the_package(exe)          # while the browser of ours is the only one of this copy
        print("TRIAL " + json.dumps({"cpu": platform.processor(), "cpus": os.cpu_count(), "preferences": len(prefs), "variables": len(variables)}), flush=True)
        sides = {}
        for arm in ("typed", "loaded"):
            opened = w._retail_interface()
            sides[arm] = _side(w, opened.__enter__())
            sessions.append(opened)
        hand = RetailSession(exe, 1.0, prefs={**prefs, **w.BLANK_PREFS}, reads_focus=True)
        hand.warm = True
        with with_variables(variables):
            hand.__enter__()
        sessions.append(hand)
        sides["hand"] = _side(w, hand)
        orders = list(itertools.permutations(ARMS))
        for turn in range(rounds):
            row = {}
            for arm in orders[turn % len(orders)]:
                if arm == "ours":
                    value = ours.tab()
                else:
                    with w._serving(w.FIRST) as server:
                        front = _road(w, sides[arm], server.url("/first"), typed=arm != "loaded")
                        value = server.wait(1)[0]
                    row[arm + " front"] = front
                    fronts[arm] += front
                row[arm] = value
                counts[arm][value] = counts[arm].get(value, 0) + 1
            print("TRIAL " + json.dumps({"turn": turn, **row}), flush=True)
    finally:
        print("TRIAL " + json.dumps({"total": {arm: {str(k): v for k, v in counts[arm].items()} for arm in ARMS},
                                     "front": fronts, "seconds": round(time.monotonic() - began)}), flush=True)
        for session in reversed(sessions):
            with contextlib.suppress(Exception):        # the rows are out; a session that does not end dies with the machine
                session.__exit__(None, None, None)
        if ours is not None:
            ours.close()


if __name__ == "__main__":
    if sys.argv[1] == "child":
        child(sys.argv[2], sys.argv[3])
    else:
        run(os.path.abspath(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5])
