"""F537: how often the first script of a new page reads history.length 2, on our newer engine and on retail by three roads, in one run.

Our road is newPage, which opens a WINDOW on about:blank and then navigates. The arms:
- ours: the newer engine, a new page of the client;
- tab: retail, a new blank TAB and the address typed in the bar (what the test compared with so far);
- window: retail, a new WINDOW by Firefox's own OpenBrowserWindow (Ctrl+N, blank home page) and the address typed in its bar;
- args: retail, a new window opened with the very arguments our driver passes to openWindow, the address typed in its bar.
The pages, the server and the helpers are those of the test of the package. One page at a time, the order of the arms turning.
For retail the parent's count of session history entries is read just before the address is typed.

Only rows that start with TRIAL leave the machine: numbers and names of arms.

usage: f537.py run <tests of the package> <rounds> <exe> <seal>
"""
from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
import time

ARMS = ("ours", "tab", "window", "args")

#: Firefox's own way to a new window: the command of Ctrl+N ends here, with no argument given.
CTRL_N = "win.OpenBrowserWindow(); return true;"
#: The arguments of TargetRegistry._newPageInternal of our driver, the default user context.
OURS_ARGS = """
const args = Cc['@mozilla.org/array;1'].createInstance(Ci.nsIMutableArray);
const url = Cc['@mozilla.org/supports-string;1'].createInstance(Ci.nsISupportsString);
url.data = 'about:blank';
args.appendElement(url);
args.appendElement(undefined);
args.appendElement(undefined);
args.appendElement(undefined);
args.appendElement(undefined);
const context = Cc['@mozilla.org/supports-PRUint32;1'].createInstance(Ci.nsISupportsPRUint32);
context.data = 0;
args.appendElement(context);
args.appendElement(undefined);
args.appendElement(undefined);
args.appendElement(Services.scriptSecurityManager.getSystemPrincipal());
Services.ww.openWindow(null, 'chrome://browser/content/browser.xhtml', '_blank', 'chrome,dialog=no,all', args);
return true;
"""
IDLE = "const done = arguments[arguments.length - 1]; Services.tm.idleDispatchToMainThread(() => done(true));"
HELD = "const h = win.gBrowser.selectedBrowser.browsingContext.sessionHistory; return h ? h.count : -1;"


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
        with_end = self.process
        if with_end.poll() is None:
            with_end.stdin.write("end\n")
            with_end.stdin.close()
            with_end.wait(120)


def _handles(session) -> list:
    reply = session.call("chrome", "WebDriver:GetWindowHandles", {})
    return reply["value"] if isinstance(reply, dict) else reply


def _switch(session, handle: str) -> None:
    session.call("chrome", "WebDriver:SwitchToWindow", {"handle": handle, "name": handle, "focus": True})


def _one_window(w, session, first: str) -> None:
    """The window the session began with, alone and in front."""
    _switch(session, first)
    w._chrome(session, "const all = [...Services.wm.getEnumerator('navigator:browser')]; for (const other of all.slice(1)) other.close(); all[0].focus(); return true;")
    w._wait_chrome(session, "return [...Services.wm.getEnumerator('navigator:browser')].length === 1;")


def _held(w, session) -> int:
    return w._chrome(session, HELD)


def _in_a_tab(w, session, first: str, url: str) -> int:
    """The road of the test: w._typed, with the parent's history read before the keys."""
    _one_window(w, session, first)
    w._new_tab(session)
    return _keys(w, session, url)


def _in_a_window(w, session, first: str, url: str, opening: str) -> int:
    _one_window(w, session, first)
    before = set(_handles(session))
    w._chrome(session, opening)
    assert w.wait_until(lambda: len(set(_handles(session)) - before) == 1, w.DEADLINE_S, lambda: time.sleep(0.05)), "blocked: no new window"
    _switch(session, (set(_handles(session)) - before).pop())
    w._wait_chrome(session, "return !!win.gBrowserInit && win.gBrowserInit.delayedStartupFinished && win.gBrowser.tabs.length === 1"
                            " && !win.gBrowser.selectedTab.hasAttribute('busy') && win.gBrowser.selectedBrowser.currentURI.spec === 'about:blank';")
    session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": IDLE, "args": []})
    return _keys(w, session, url)


def _keys(w, session, url: str) -> int:
    held = _held(w, session)
    w._chrome(session, "win.gURLBar.focus(); return true;")
    keys = [{"type": kind, "value": key} for key in [*url, w.ENTER] for kind in ("keyDown", "keyUp")]
    session.call("chrome", "WebDriver:PerformActions", {"actions": [{"type": "key", "id": "keyboard", "actions": keys}]})
    return held


def run(tests: str, rounds: int, exe: str, seal: str) -> None:
    w = _the_test(tests)
    ours = None
    counts = {arm: {} for arm in ARMS}
    held = {arm: {} for arm in ARMS if arm != "ours"}
    began = time.monotonic()
    try:
        ours = Ours(tests, exe, seal)
        with w._retail_interface() as session:
            first = _handles(session)[0]
            _switch(session, first)
            said = w._chrome(session, "return [Cc['@mozilla.org/browser/clh;1'].getService(Ci.nsIBrowserHandler).defaultArgs, Services.prefs.getIntPref('browser.startup.page')];")
            print("TRIAL " + json.dumps({"a new window of retail is given": said[0], "startup page": said[1]}), flush=True)
            orders = list(itertools.permutations(ARMS))
            for turn in range(rounds):
                row = {}
                for arm in orders[turn % len(orders)]:
                    if arm == "ours":
                        value = ours.tab()
                    else:
                        with w._serving(w.FIRST) as server:
                            url = server.url("/first")
                            if arm == "tab":
                                before = _in_a_tab(w, session, first, url)
                            else:
                                before = _in_a_window(w, session, first, url, CTRL_N if arm == "window" else OURS_ARGS)
                            value = server.wait(1)[0]
                        row[arm + " held"] = before
                        held[arm][before] = held[arm].get(before, 0) + 1
                    row[arm] = value
                    counts[arm][value] = counts[arm].get(value, 0) + 1
                print("TRIAL " + json.dumps({"turn": turn, **row}), flush=True)
    finally:
        print("TRIAL " + json.dumps({"total": {arm: {str(k): v for k, v in counts[arm].items()} for arm in ARMS},
                                     "held": {arm: {str(k): v for k, v in held[arm].items()} for arm in held}, "seconds": round(time.monotonic() - began)}), flush=True)
        if ours is not None:
            ours.close()


if __name__ == "__main__":
    if sys.argv[1] == "child":
        child(sys.argv[2], sys.argv[3])
    else:
        run(os.path.abspath(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5])
