"""F537: the share of new pages whose first script reads history.length 2, by four roads, turn by turn.

The arms, one browser each, each giving one new window per turn; every browser is on the FIRST launch of its profile and all four are new every block:
- ours: the newer engine, a new page of the client and a goto;
- typed: retail, a new window by Firefox's own OpenBrowserWindow and the address typed in its bar, as the test of the package does;
- loaded: retail, the same new window, navigated from the chrome by the call Playwright's driver makes for a goto;
- hand: our newer engine with the preferences and variables of the package, driven as retail is in ``typed``.
Retail's share was seen to rise while its session ages, so every row carries its turn and the age of its browsers.
Of the three arms driven from the chrome a row also says what the new window was when the address was given: initial document, uncommitted initial document,
loading (three digits), then the entries of the session history. Ours is not reachable there: after the measured turns one more browser of ours, on the first
launch of its profile and with the engine's trace on, says how long before the request of the page its first page was shown (a negative number: it was not).

Only rows that start with TRIAL leave the machine: numbers and names of arms.

usage: f537.py run <tests of the package> <rounds> <block> <exe> <seal>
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
import tempfile
import time
from pathlib import Path

ARMS = ("ours", "typed", "loaded", "hand")
IDLE = "const done = arguments[arguments.length - 1]; Services.tm.idleDispatchToMainThread(() => done(true));"
STATE = ("const b = win.gBrowser.selectedBrowser, c = b.browsingContext, g = c.currentWindowGlobal;"
         " const state = [g?.isInitialDocument, g?.isUncommittedInitialDocument, b.webProgress.isLoadingDocument]"
         ".map(v => v === undefined ? '-' : Number(v)).join('') + '/' + (c.sessionHistory ? c.sessionHistory.count : -1); ")
LOAD = ("win.gBrowser.selectedBrowser.browsingContext.loadURI(Services.io.newURI(arguments[0]), {"
        " triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(), loadFlags: Ci.nsIWebNavigation.LOAD_FLAGS_IS_LINK,"
        " referrerInfo: null, hasValidUserGestureActivation: true }); return state;")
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
    def __init__(self, tests: str, exe: str, seal: str, **variables: str):
        self.process = subprocess.Popen([sys.executable, os.path.abspath(__file__), "child", tests, exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, env=dict(os.environ, INVISIBLE_SEAL_FILE=seal, **variables))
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


def _road(w, side: dict, url: str, typed: bool):
    """The road of the test of the package up to the keys; the session is brought to the front first, as it is alone on the desktop in the test.
    Returns 1 if a window of the session was in front when the address was given, and what the new window was then."""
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
        state = w._chrome(session, STATE + "win.gURLBar.focus(); return state;")
        keys = [{"type": kind, "value": key} for key in [*url, w.ENTER] for kind in ("keyDown", "keyUp")]
        session.call("chrome", "WebDriver:PerformActions", {"actions": [{"type": "key", "id": "keyboard", "actions": keys}]})
    else:
        state = w._chrome(session, STATE + LOAD, url)
    return front, state


def _side(w, session) -> dict:
    return {"session": session, "first": w._windows(session)[0], "pids": _tree(session)}


def _block(w, tests: str, exe: str, seal: str, package: list, turns: range, age_from: int, counts: dict, fronts: dict) -> None:
    """Four new browsers, each on the first launch of its profile, and the turns they give."""
    from _retail_reference import RetailSession, retail_executable

    ours = None
    sessions = []
    try:
        ours = Ours(tests, exe, seal)
        if not package:
            package.extend(of_the_package(exe))          # while the browser of ours is the only one of this copy
            print("TRIAL " + json.dumps({"cpu": platform.processor(), "cpus": os.cpu_count(), "preferences": len(package[0]), "variables": len(package[1])}), flush=True)
        prefs, variables = package
        sides = {}
        for arm in ("typed", "loaded"):
            session = RetailSession(retail_executable(), 1.0, prefs=w.BLANK_PREFS, reads_focus=True)
            session.__enter__()
            sessions.append(session)
            sides[arm] = _side(w, session)
        hand = RetailSession(exe, 1.0, prefs={**prefs, **w.BLANK_PREFS}, reads_focus=True)
        with with_variables(variables):
            hand.__enter__()
        sessions.append(hand)
        sides["hand"] = _side(w, hand)
        orders = list(itertools.permutations(ARMS))
        for turn in turns:
            row = {}
            for arm in orders[turn % len(orders)]:
                if arm == "ours":
                    value = ours.tab()
                else:
                    with w._serving(w.FIRST) as server:
                        front, state = _road(w, sides[arm], server.url("/first"), typed=arm != "loaded")
                        value = server.wait(1)[0]
                    row[arm + " front"] = front
                    row[arm + " state"] = state
                    fronts[arm] += front
                row[arm] = value
                counts[arm][value] = counts[arm].get(value, 0) + 1
            print("TRIAL " + json.dumps({"turn": turn, "age": turn - age_from, **row}, separators=(",", ":")), flush=True)
    finally:
        for session in reversed(sessions):
            with contextlib.suppress(Exception):        # the rows are out; a session that does not end dies with the machine
                session.__exit__(None, None, None)
        if ours is not None:
            ours.close()


def traced(tests: str, exe: str, seal: str, turns: int) -> None:
    """One browser of ours with the engine's trace on: per turn, how long before the request of the page the first page of the new tab was shown, and committed."""
    folder = tempfile.mkdtemp(prefix="f537-trace-")
    ours = Ours(tests, exe, seal, INVISIBLE_JUGGLER_TRACE_DIR=folder)
    try:
        read = 0
        for turn in range(turns):
            value = ours.tab()
            time.sleep(3)                                # the content lines arrive, and the tabs are apart as in the measured turns
            lines = []
            for file in sorted(Path(folder).glob("*.jsonl")):
                for line in file.read_text("utf-8", "replace").splitlines():
                    with contextlib.suppress(ValueError):
                        lines.append(json.loads(line))
            new, read = lines[read:], len(lines)

            def first(where: str, what: str, wanted, new=new) -> float | None:
                found = [line["t"] for line in new
                         if line.get("where") == where and line.get("what") == what and wanted(line.get("detail") or {})]
                return min(found) if found else None

            asked = first("navigations", "onDocumentRequest", lambda d: str(d.get("url", "")).endswith("/first"))
            shown = first("frame-child", "handleEvent", lambda d: d.get("type") == "pageshow" and d.get("isDocument"))
            committed = first("frame-tree", "_commit", lambda d: d.get("url") == "about:blank")
            print("TRIAL " + json.dumps({"traced": turn, "value": value, "lines": len(new),
                                         "shown before": None if asked is None or shown is None else round(asked - shown),
                                         "committed before": None if asked is None or committed is None else round(asked - committed)}), flush=True)
    finally:
        ours.close()


def run(tests: str, rounds: int, block: int, exe: str, seal: str) -> None:
    w = _the_test(tests)

    package: list = []
    counts = {arm: {} for arm in ARMS}
    fronts = {arm: 0 for arm in ARMS if arm != "ours"}
    began = time.monotonic()
    try:
        for start in range(0, rounds, block):
            _block(w, tests, exe, seal, package, range(start, min(start + block, rounds)), start, counts, fronts)
    finally:
        print("TRIAL " + json.dumps({"total": {arm: {str(k): v for k, v in counts[arm].items()} for arm in ARMS},
                                     "front": fronts, "seconds": round(time.monotonic() - began)}), flush=True)
    traced(tests, exe, seal, block)


if __name__ == "__main__":
    if sys.argv[1] == "child":
        child(sys.argv[2], sys.argv[3])
    else:
        run(os.path.abspath(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5], sys.argv[6])
