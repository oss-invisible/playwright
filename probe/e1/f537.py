"""F537 and F556: what the first script of a new page reads of history, with and without the address ``newPage`` gives the new window.

The arms, one browser each, each giving one new window per turn; every browser is on the FIRST launch of its profile and all are new every block:
- ours: the newer engine, a new page of the client and a goto;
- nouri: the same engine with one line of its driver changed (the new window is given no address), driven the same way;
- typed: retail, a new window by Firefox's own OpenBrowserWindow and the address typed in its bar, as the test of the package does;
- loaded: retail, the same new window, navigated from the chrome by the call Playwright's driver makes for a goto.
A value is ``history.length`` and the type of the navigation entry, as the first script reads them. Of the two arms of ours a row also says the milliseconds
of ``new_page`` and of ``goto``; of the two driven from the chrome, what the new window was when the address was given: initial document, uncommitted initial
document, loading (three digits), then the entries of the session history.

``premise`` asks, before the measure, whether a new page of the copy opens at all, and reads in retail what a window opened the way the driver opens one is,
with and without the address.

Only rows that start with TRIAL leave the machine: numbers and names of arms.

usage: f537.py copy <engine folder> <folder of the copy>
       f537.py premise <tests of the package> <exe> <seal> <exe of the copy> <seal of the copy>
       f537.py run <tests of the package> <rounds> <block> <exe> <seal> <exe of the copy> <seal of the copy>
       f537.py outcomes <name of the engine> <junit report>
"""
from __future__ import annotations

import contextlib
import itertools
import json
import os
import platform
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

ARMS = ("ours", "nouri", "typed", "loaded")
OURS = ("ours", "nouri")
WINDOWS = os.name == "nt"
#: The Enter key of WebDriver.
ENTER = "\ue007"
IDLE = "const done = arguments[arguments.length - 1]; Services.tm.idleDispatchToMainThread(() => done(true));"
STATE = ("const b = win.gBrowser.selectedBrowser, c = b.browsingContext, g = c.currentWindowGlobal;"
         " const state = [g?.isInitialDocument, g?.isUncommittedInitialDocument, b.webProgress.isLoadingDocument]"
         ".map(v => v === undefined ? '-' : Number(v)).join('') + '/' + (c.sessionHistory ? c.sessionHistory.count : -1); ")
LOAD = ("win.gBrowser.selectedBrowser.browsingContext.loadURI(Services.io.newURI(arguments[0]), {"
        " triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(), loadFlags: Ci.nsIWebNavigation.LOAD_FLAGS_IS_LINK,"
        " referrerInfo: null, hasValidUserGestureActivation: true }); return state;")
#: A browser window as the driver's ``newPage`` opens one; the argument says whether it is given the address.
OPEN = ("const a = Cc['@mozilla.org/array;1'].createInstance(Ci.nsIMutableArray);"
        " if (arguments[0]) { const s = Cc['@mozilla.org/supports-string;1'].createInstance(Ci.nsISupportsString); s.data = 'about:blank'; a.appendElement(s); }"
        " else a.appendElement(null);"
        " for (let i = 1; i < 5; i++) a.appendElement(null);"
        " const u = Cc['@mozilla.org/supports-PRUint32;1'].createInstance(Ci.nsISupportsPRUint32); u.data = 0; a.appendElement(u);"
        " a.appendElement(null); a.appendElement(null); a.appendElement(Services.scriptSecurityManager.getSystemPrincipal());"
        " Services.ww.openWindow(null, 'chrome://browser/content/browser.xhtml', '_blank', 'chrome,dialog=no,all', a); return true;")


def _the_test(tests: str):
    sys.path.insert(0, tests)
    import test_what_was_withdrawn_reads_as_a_real_firefox_e2e as module
    return module


def _first_page(w) -> dict:
    return {"/first": "<!doctype html><meta charset=utf-8><title>f</title><script>"
                      "const seen = history.length + ' ' + performance.getEntriesByType('navigation')[0].type;\n" + w.TELL
                      + "\naddEventListener('load', () => tell(seen));</script>"}


def _windows(session) -> list:
    reply = session.call("chrome", "WebDriver:GetWindowHandles", {})
    return reply["value"] if isinstance(reply, dict) else reply


def _switch_to(session, window: str) -> None:
    session.call("chrome", "WebDriver:SwitchToWindow", {"handle": window, "name": window, "focus": True})


def _a_desktop():
    """On Linux a real window manager on the display, so that a new window is in front as on a desktop."""
    if WINDOWS:
        return contextlib.nullcontext()
    from _x_window_frame import a_window_manager

    return a_window_manager(os.environ["DISPLAY"])


def child(tests: str, exe: str) -> None:
    w = _the_test(tests)
    from _window_origin import launch_case

    with launch_case(exe, w.CASE) as browser:
        print("R ready", flush=True)
        for line in sys.stdin:
            if line.strip() != "tab":
                break
            began = time.monotonic()
            with w._serving(_first_page(w)) as server, w._client_page(browser) as page:
                opened = time.monotonic()
                url = page.url
                print("R opened", flush=True)
                asked = time.monotonic()
                page.goto(server.url("/first"))
                done = time.monotonic()
                print("R {}".format(json.dumps({"value": server.wait(1)[0], "url": url, "new": round((opened - began) * 1000), "goto": round((done - asked) * 1000)})),
                      flush=True)


class Ours:
    def __init__(self, tests: str, exe: str, seal: str):
        self.process = subprocess.Popen([sys.executable, os.path.abspath(__file__), "child", tests, exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, env=dict(os.environ, INVISIBLE_SEAL_FILE=seal))
        self.lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.said(120)                                   # ready

    def _read(self) -> None:
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def said(self, seconds: float):
        deadline = time.monotonic() + seconds
        while True:
            try:
                line = self.lines.get(timeout=max(deadline - time.monotonic(), 0.1))
            except queue.Empty:
                raise TimeoutError("no answer") from None
            if line is None:
                raise RuntimeError(f"the process of one of our browsers ended, exit {self.process.wait()}")
            if line.startswith("R "):
                word = line[2:].strip()
                return word if word in ("ready", "opened") else json.loads(word)

    def tab(self, seconds: float = 60):
        self.process.stdin.write("tab\n")
        self.process.stdin.flush()
        self.said(seconds)                               # opened
        return self.said(seconds)

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.stdin.write("end\n")
            self.process.stdin.close()
            self.process.wait(120)

    def kill(self) -> None:
        import psutil

        with contextlib.suppress(psutil.NoSuchProcess):
            root = psutil.Process(self.process.pid)
            for process in [*root.children(recursive=True), root]:
                with contextlib.suppress(psutil.NoSuchProcess):
                    process.kill()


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


def _one_window(w, side: dict) -> None:
    session = side["session"]
    _switch_to(session, side["first"])
    w._chrome(session, "for (const other of [...Services.wm.getEnumerator('navigator:browser')].slice(1)) other.close(); return true;")
    w._wait_chrome(session, "return [...Services.wm.getEnumerator('navigator:browser')].length === 1;")


def _new_window(w, session, script: str, *args) -> None:
    before = set(_windows(session))
    w._chrome(session, script, *args)
    assert w.wait_until(lambda: len(set(_windows(session)) - before) == 1, w.DEADLINE_S, lambda: time.sleep(0.05)), "blocked: no new window"
    _switch_to(session, (set(_windows(session)) - before).pop())


def _road(w, side: dict, url: str, typed: bool):
    """The road of the test of the package up to the keys; on Windows the session is brought to the front first, as it is alone on the desktop in the
    test. Returns 1 if a window of the session was in front when the address was given (-1 where it is not asked), and what the new window was then."""
    session = side["session"]
    _one_window(w, side)
    if WINDOWS:
        from _foreign_window import take_the_front

        window = _window_of(side["pids"])
        assert window and take_the_front(window), "blocked: the session did not get the front"
    _new_window(w, session, "win.OpenBrowserWindow(); return true;")
    w._wait_chrome(session, "return !!win.gBrowserInit && win.gBrowserInit.delayedStartupFinished && win.gBrowser.tabs.length === 1"
                            " && !win.gBrowser.selectedTab.hasAttribute('busy') && win.gBrowser.selectedBrowser.currentURI.spec === 'about:blank';")
    session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": IDLE, "args": []})
    front = int(_owner(_user32().GetForegroundWindow()) in side["pids"]) if WINDOWS else -1
    if typed:
        state = w._chrome(session, STATE + "win.gURLBar.focus(); return state;")
        keys = [{"type": kind, "value": key} for key in [*url, ENTER] for kind in ("keyDown", "keyUp")]
        session.call("chrome", "WebDriver:PerformActions", {"actions": [{"type": "key", "id": "keyboard", "actions": keys}]})
    else:
        state = w._chrome(session, STATE + LOAD, url)
    return front, state


def _side(w, session) -> dict:
    return {"session": session, "first": _windows(session)[0], "pids": _tree(session) if WINDOWS else set()}


def _retail(w):
    from _retail_reference import RetailSession, retail_executable

    session = RetailSession(retail_executable(), 1.0, prefs=w.BLANK_PREFS, reads_focus=True)
    session.__enter__()
    return session


def premise(tests: str, exe: str, seal: str, copy_exe: str, copy_seal: str) -> int:
    w = _the_test(tests)
    with _a_desktop():
        return _premise(w, tests, exe, seal, copy_exe, copy_seal)


def _premise(w, tests: str, exe: str, seal: str, copy_exe: str, copy_seal: str) -> int:
    session = _retail(w)
    try:
        side = _side(w, session)
        for given in (True, False, True, False):
            _one_window(w, side)
            _new_window(w, session, OPEN, given)
            w._wait_chrome(session, "return !!win.gBrowserInit && win.gBrowserInit.delayedStartupFinished;")
            session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": IDLE, "args": []})
            time.sleep(2)                                # whatever the window loads of itself has ended
            said = w._chrome(session, STATE + "return [b.remoteType, state, b.currentURI.spec, !!win.gURLBar.focused];")
            print("TRIAL " + json.dumps({"retail window given the address": given, "process, state, address, bar focused": said}), flush=True)
    finally:
        with contextlib.suppress(Exception):
            session.__exit__(None, None, None)
    code = 0
    for arm, program, sealed in (("ours", exe, seal), ("nouri", copy_exe, copy_seal)):
        browser = Ours(tests, program, sealed)
        try:
            for turn in range(3):
                print("TRIAL " + json.dumps({"premise": arm, "turn": turn, **browser.tab()}), flush=True)
            browser.close()
        except (TimeoutError, RuntimeError) as failure:
            print("TRIAL " + json.dumps({"premise": arm, "new_page or goto": type(failure).__name__}), flush=True)
            code = code or (3 if arm == "nouri" else 1)
        finally:
            browser.kill()
    return code


def _block(w, tests: str, programs: dict, arms: tuple, turns: range, age_from: int, counts: dict, fronts: dict) -> None:
    """New browsers, each on the first launch of its profile, and the turns they give."""
    ours: dict = {}
    sessions = []
    try:
        for arm in arms:
            if arm in OURS:
                ours[arm] = Ours(tests, *programs[arm])
        sides = {}
        for arm in ("typed", "loaded"):
            sessions.append(_retail(w))
            sides[arm] = _side(w, sessions[-1])
        orders = list(itertools.permutations(arms))
        for turn in turns:
            row = {}
            for arm in orders[turn % len(orders)]:
                if arm in OURS:
                    said = ours[arm].tab()
                    value = said["value"]
                    row[arm + " ms"] = [said["new"], said["goto"]]
                    if said["url"] != "about:blank":
                        row[arm + " url"] = said["url"][:40]
                else:
                    with w._serving(_first_page(w)) as server:
                        front, state = _road(w, sides[arm], server.url("/first"), typed=arm == "typed")
                        value = server.wait(1)[0]
                    row[arm + " front"] = front
                    row[arm + " state"] = state
                    fronts[arm] += max(front, 0)
                row[arm] = value
                counts[arm][value] = counts[arm].get(value, 0) + 1
            print("TRIAL " + json.dumps({"turn": turn, "age": turn - age_from, **row}, separators=(",", ":")), flush=True)
    finally:
        for session in reversed(sessions):
            with contextlib.suppress(Exception):        # the rows are out; a session that does not end dies with the machine
                session.__exit__(None, None, None)
        for browser in ours.values():
            with contextlib.suppress(Exception):
                browser.close()
            browser.kill()


def run(tests: str, rounds: int, block: int, exe: str, seal: str, copy_exe: str, copy_seal: str) -> None:
    w = _the_test(tests)
    arms = tuple(arm for arm in ARMS if arm != "nouri" or os.environ.get("NOURI") != "0")
    programs = {"ours": (exe, seal), "nouri": (copy_exe, copy_seal)}
    counts = {arm: {} for arm in arms}
    fronts = {arm: 0 for arm in arms if arm not in OURS}
    began = time.monotonic()
    print("TRIAL " + json.dumps({"cpu": platform.processor(), "cpus": os.cpu_count(), "arms": arms}), flush=True)
    try:
        with _a_desktop():
            for start in range(0, rounds, block):
                _block(w, tests, programs, arms, range(start, min(start + block, rounds)), start, counts, fronts)
    finally:
        print("TRIAL " + json.dumps({"total": counts, "front": fronts, "seconds": round(time.monotonic() - began)}), flush=True)


def copy(engine: str, folder: str) -> int:
    """The copy of the engine under test with the edits of the arm ``nouri``, whose texts are in the file named by ``VARIANTS_FILE``."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "e2"))
    import variants

    edits = json.loads(Path(os.environ["VARIANTS_FILE"]).read_text("utf-8"))["nouri"]
    archives, found = variants.copy_with(Path(engine), Path(folder), edits, True)
    good = archives == 1 and all(found.get((file, text), 0) == times for file, text, _, times in edits)
    print("TRIAL " + json.dumps({"copy": "nouri", "counts": "ok" if good else "differ"}), flush=True)
    return 0 if good else 1


def outcomes(engine: str, report: str) -> int:
    """One row for every test of a junit report: its name and how it ended; red if the report has no test."""
    from xml.etree import ElementTree

    rows = 0
    for case in ElementTree.parse(report).getroot().iter("testcase"):
        ended = next((child.tag for child in case if child.tag in ("failure", "error", "skipped")), "passed")
        print("TRIAL e2e {} {} {}::{}".format(engine, ended, case.get("classname", "").rsplit(".", 1)[-1], case.get("name")))
        rows += 1
    return 0 if rows else 1


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    if what == "child":
        child(rest[0], rest[1])
    elif what == "copy":
        sys.exit(copy(rest[0], rest[1]))
    elif what == "outcomes":
        sys.exit(outcomes(*rest))
    elif what == "premise":
        sys.exit(premise(os.path.abspath(rest[0]), *rest[1:]))
    else:
        run(os.path.abspath(rest[0]), int(rest[1]), int(rest[2]), *rest[3:])
