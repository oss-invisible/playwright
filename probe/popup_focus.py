"""PROBE, never merged: stock Firefox only, no window manager: how often the parent never resolves firstContentWindowPaintPromise of a new popup window
(browser-init.js), opened by a script (``open``) or by a held key (``keys``), under load. From the probe of the branch probe/80-popup-focus.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from _servers import LocalServer  # noqa: E402
from _waits import wait_until  # noqa: E402
import test_a_key_let_go_reaches_what_was_in_front_at_that_instant_e2e as T  # noqa: E402

FEATURES = T.FEATURES["window"]
HOLD_MS = 400
SAID_S, LAST_S, SAMPLE_S = 5.0, 15.0, 8.0
_OPEN = b"const popup = window.open(window.__url, '_blank', window.__features);"
assert T.PAGE.count(_OPEN) == 1
#: The page of the test, which also keeps the popup it opened (to ask it ``hasFocus()`` when it says nothing).
PAGE = T.PAGE.replace(_OPEN, b"const popup = window.__popup = window.open(window.__url, '_blank', window.__features);")

#: Observers in the chrome of the parent, one note per step of the way a new browser window gives its page the focus (browser-init.js _setInitialFocus).
OBSERVE = """
if (!globalThis.invpwNotes) {
  globalThis.invpwNotes = [];
  globalThis.invpwCount = 0;
  globalThis.invpwObserver = { observe(win) {
    let href = "";
    try { href = String(win.location.href); } catch (e) { return; }
    if (href !== "chrome://browser/content/browser.xhtml") return;
    const n = ++globalThis.invpwCount;
    const note = (what, extra) => {
      let focused = null;
      try { focused = win.document.commandDispatcher.focusedElement?.localName ?? null; } catch (e) {}
      globalThis.invpwNotes.push([n, what, Date.now(), extra ?? null, focused]);
      if (globalThis.invpwNotes.length > 6000) globalThis.invpwNotes.splice(0, 3000);
    };
    note("global");
    const root = win.windowRoot;
    root.addEventListener("DOMContentLoaded", e => { if (e.target === win.document) note("DOMContentLoaded"); }, true);
    root.addEventListener("MozLayerTreeReady", e => note("MozLayerTreeReady", e.target.localName), true);
    root.addEventListener("MozLayerTreeCleared", e => note("MozLayerTreeCleared", e.target.localName), true);
    root.addEventListener("MozAfterPaint", e => note("MozAfterPaint", e.transactionId), true);
    root.addEventListener("activate", e => { if (e.target === win) note("activate"); }, true);
    root.addEventListener("deactivate", e => { if (e.target === win) note("deactivate"); }, true);
    root.addEventListener("focus", e => note("focus", e.target === win ? "window" : (e.target.localName || e.target.nodeName)), true);
    win.addEventListener("load", () => {
      note("load");
      try { win.gBrowserInit.firstContentWindowPaintPromise.then(() => note("paintPromise")); } catch (e) { note("noPromise", String(e)); }
    }, { once: true });
  } };
  Services.obs.addObserver(globalThis.invpwObserver, "chrome-document-global-created");
}
return "ok";
"""

#: Where the newest browser window stands on that way (``n`` counts the windows seen since the observer was installed).
POPUP = """
const n = globalThis.invpwCount || 0;
const mine = (globalThis.invpwNotes || []).filter(x => x[0] === n);
const i = mine.findIndex(x => x[1] === "MozLayerTreeReady");
return JSON.stringify({
  n,
  load: mine.some(x => x[1] === "load"),
  ready: i >= 0,
  paint_after_ready: i >= 0 && mine.slice(i + 1).some(x => x[1] === "MozAfterPaint"),
  promise: mine.some(x => x[1] === "paintPromise"),
  browser: mine.some(x => x[1] === "focus" && x[3] === "browser"),
});
"""

#: What the parent holds of each window and who has the focus there.
STATE = """
const read = f => { try { return f(); } catch (e) { return "error: " + e; } };
const windows = [];
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  const b = w.gBrowser.selectedBrowser;
  windows.push({
    chromehidden: w.document.documentElement.getAttribute("chromehidden"),
    active: Services.focus.activeWindow === w,
    focusedElement: read(() => w.document.commandDispatcher.focusedElement?.localName ?? null),
    activeElement: read(() => w.document.activeElement?.localName ?? null),
    browserIsActiveElement: read(() => w.document.activeElement === b),
    docShellIsActive: read(() => b.docShellIsActive),
    renderLayers: read(() => b.renderLayers),
    hasLayers: read(() => b.hasLayers),
    remote: read(() => b.isRemoteBrowser),
    spec: read(() => b.currentURI.spec),
  });
}
return JSON.stringify({
  windows,
  focusedElement: read(() => Services.focus.focusedElement?.localName ?? null),
  notes: (globalThis.invpwNotes || []).slice(-120),
});
"""


class _Handler(T._Handler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


class Stock:
    """Mozilla's Firefox through Marionette, a window manager on its display, keys by XTEST."""

    def __init__(self, site: str, wm: bool, opens: bool) -> None:
        self.site, self.with_wm, self.opens, self._wm = site, wm, opens, None

    def __enter__(self):
        from _retail_reference import RetailSession
        from _x_window_frame import a_window_manager

        _restore_display()
        self._session = RetailSession(os.environ["INVPW_RETAIL_FIREFOX"], 1.0, reads_focus=True,
                                      prefs={"dom.disable_open_during_load": False} if self.opens else None)
        self._session.__enter__()
        try:
            self.env = self._session._display.environ()
            os.environ.update({k: self.env[k] for k in ("DISPLAY", "XAUTHORITY") if k in self.env})
            if self.with_wm:
                self._wm = a_window_manager(self.env["DISPLAY"])
                self._wm.__enter__()
            self._run("chrome", OBSERVE)
            self._session.call("content", "WebDriver:Navigate", {"url": self.site})
        except BaseException:
            self._session.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc):
        try:
            if self._wm is not None:
                self._wm.__exit__(None, None, None)
        finally:
            self._session.__exit__(*exc)

    def _run(self, context, script, args=()):
        answer = self._session.call(context, "WebDriver:ExecuteScript", {"script": script, "args": list(args), "sandbox": "probe", "newSandbox": False})
        return answer["value"]

    def state(self):
        return json.loads(self._run("chrome", STATE))

    def popup(self):
        return json.loads(self._run("chrome", POPUP))

    def ready_to_open(self):
        self._run("chrome", "const w = Services.wm.getMostRecentWindow('navigator:browser'); w.focus(); w.gBrowser.selectedBrowser.focus(); return 1;")

    def open_popup(self):
        return self._run("content", "window.wrappedJSObject.__popup = window.wrappedJSObject.open('', '_blank', arguments[0]); return !!window.wrappedJSObject.__popup;", (FEATURES,))

    def ready(self):
        # What the client's bring_to_front does for ours, and the content out of the URL bar (the selected one at start-up).
        self._run("chrome", "const w = Services.wm.getMostRecentWindow('navigator:browser'); w.focus(); w.gBrowser.selectedBrowser.focus(); return 1;")
        if not wait_until(lambda: self._run("content", "return document.hasFocus();"), LAST_S, lambda: time.sleep(0.05)):
            raise RuntimeError("the opener never had the focus back: %s" % json.dumps(self.state())[:2000])
        self._run("content", "window.wrappedJSObject.__features = arguments[0]; document.getElementById('b').focus(); window.wrappedJSObject.__keys.splice(0); return 1;", (FEATURES,))

    def press(self):
        subprocess.run(["xdotool", "keydown", "Return", "sleep", str(HOLD_MS / 1000), "keyup", "Return"], env=self.env, check=True, timeout=60)

    def keys(self):
        return json.loads(self._run("content", "return JSON.stringify(window.wrappedJSObject.__keys);"))

    def has_focus(self):
        return json.loads(self._run("content", "return JSON.stringify([window.wrappedJSObject.__popup.document.hasFocus(), document.hasFocus()]);"))

    def pause(self, ms):
        time.sleep(ms / 1000)

    def close_popup(self):
        self._run("content", "if (window.wrappedJSObject.__popup) window.wrappedJSObject.__popup.close(); return 1;")
        count = "let n = 0; for (const w of Services.wm.getEnumerator('navigator:browser')) n++; return n;"
        if not wait_until(lambda: self._run("chrome", count) == 1, LAST_S, lambda: time.sleep(0.05)):
            raise RuntimeError("the popup did not close")


def open_round(browser):
    """(status, record) of one popup opened by a script: ``resolved``, ``stuck_no_paint``, ``stuck_no_ready``, ``stuck_other``, ``noload``."""
    browser.ready_to_open()
    before = browser.popup()["n"]
    if not browser.open_popup():
        return "noload", {"blocked": True}

    def mine(key):
        popup = browser.popup()
        return popup["n"] > before and popup[key]

    if not wait_until(lambda: mine("load"), LAST_S, lambda: browser.pause(20)):
        return "noload", {"popup": browser.popup(), "state": browser.state()}
    if wait_until(lambda: mine("promise"), SAID_S, lambda: browser.pause(20)):
        return "resolved", {"popup": browser.popup()}
    popup = browser.popup()
    status = "stuck_no_ready" if not popup["ready"] else ("stuck_no_paint" if not popup["paint_after_ready"] else "stuck_other")
    return status, {"popup": popup, "state": browser.state()}


def paint_round(browser):
    """(status, record) of one popup opened by the held key, reading only the paint promise: without a window
    manager stock's popup is never the active window, so its focus event says nothing there."""
    browser.ready()
    before = browser.popup()["n"]
    browser.press()

    def mine(key):
        popup = browser.popup()
        return popup["n"] > before and popup[key]

    if not wait_until(lambda: mine("load"), SAID_S, lambda: browser.pause(20)):
        return "noload", {"popup": browser.popup(), "state": browser.state(), "keys": browser.keys()}
    if wait_until(lambda: mine("promise"), SAID_S, lambda: browser.pause(20)):
        return "resolved", {"popup": browser.popup()}
    popup = browser.popup()
    status = "stuck_no_ready" if not popup["ready"] else ("stuck_no_paint" if not popup["paint_after_ready"] else "stuck_other")
    return status, {"popup": popup, "state": browser.state(), "keys": browser.keys()}


def make(arm, site, mode):
    return Stock(site, wm=False, opens=mode == "open")


_DISPLAY = {name: os.environ.get(name) for name in ("DISPLAY", "XAUTHORITY")}


def _restore_display():
    """The stock arms put their own display in the environment; every launch starts from the job's."""
    for name, value in _DISPLAY.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def run_arm(arm, site, seconds, per_browser, out, mode):
    play = paint_round if mode == "keys" else open_round
    counts = {"rounds": 0, "errors": 0, "browsers": 0, "first_round_reds": 0}
    records, detail = 0, {}
    errors = []
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and counts["errors"] < 10:
        counts["browsers"] += 1
        name = "%s-%d" % (arm, counts["browsers"])
        try:
            with make(arm, site, mode) as browser:
                for index in range(per_browser):
                    if time.monotonic() >= deadline:
                        break
                    status, record = play(browser)
                    counts["rounds"] += 1
                    counts[status] = counts.get(status, 0) + 1
                    key = "%s/browser=%d" % (status, record.get("popup", {}).get("browser", False))
                    detail[key] = detail.get(key, 0) + 1
                    if status != "resolved":
                        counts["first_round_reds"] += index == 0
                        records += 1
                        if records <= 12:
                            record.update(arm=arm, browser=name, round=index, at=time.time())
                            (out / ("red-%s-%s-%d.json" % (arm, name, index))).write_text(json.dumps(record, indent=1), encoding="utf-8")
                            print("RED %s %s round %d" % (status, name, index), flush=True)
                    browser.close_popup()
        except Exception:  # noqa: BLE001 - a broken browser is counted and the next one starts
            counts["errors"] += 1
            errors.append(traceback.format_exc())
            (out / ("error-%s.txt" % name)).write_text(errors[-1], encoding="utf-8")
            print("ERROR %s: %s" % (name, errors[-1][-1500:]), flush=True)
    counts.update(detail=detail)
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--arms", nargs="+", choices=["stock-nowm"], required=True)
    parser.add_argument("--mode", choices=["keys", "open"], default="keys")
    parser.add_argument("--busy", type=int, default=2, help="busy processes per CPU")
    parser.add_argument("--seconds", type=float, required=True, help="per arm")
    parser.add_argument("--per-browser", type=int, default=30)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    server = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = "http://127.0.0.1:%d/" % server.server_address[1]
    busy = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(args.busy * os.cpu_count())]
    summary = {"cpus": os.cpu_count(), "busy": len(busy), "mode": args.mode, "arms": {}}
    try:
        for arm in args.arms:
            start = time.monotonic()
            summary["arms"][arm] = run_arm(arm, site, args.seconds, args.per_browser, args.out, args.mode)
            summary["arms"][arm]["seconds"] = round(time.monotonic() - start)
            print("SUMMARY %s mode=%s busy=%d %s" % (arm, args.mode, len(busy), json.dumps(summary["arms"][arm])), flush=True)
    finally:
        for process in busy:
            process.kill()
            process.wait()
        server.shutdown()
        (args.out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    broken = [arm for arm, counts in summary["arms"].items() if not counts["rounds"]]
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
