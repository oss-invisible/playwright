"""Probe: d = declared origin of the page area minus the real one, per window, scale and display. Asserts nothing; prints one GEO line per reading."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from _fission_frames import Sites
from _stock_twin import MARIONETTE_ARGS, Chrome
from _window_origin import CASES

pytestmark = pytest.mark.e2e

HEADED = os.environ.get("GEO_HEADED", "1") == "1"
LABEL = os.environ.get("GEO_LABEL", "?")
PAGE = """<!doctype html><meta charset=utf-8><title>%s</title><body style=margin:0>
<button id=b style="width:160px;height:40px" onclick="window.open('/pop','_blank','width=420,height=320')">open</button>"""
DECL = """() => ({s: devicePixelRatio, x: screenX, y: screenY, mx: mozInnerScreenX, my: mozInnerScreenY, ow: outerWidth, oh: outerHeight,
  iw: innerWidth, ih: innerHeight, sw: screen.width, sh: screen.height})"""
CHROME = r"""
const out = [];
for (const win of Services.wm.getEnumerator("navigator:browser")) {
  const b = win.gBrowser.selectedBrowser;
  const scale = win.devicePixelRatio;
  const r = b.browsingContext.stealthScreenRectToReal(new win.DOMRect(0, 0, 1, 1));
  const br = b.getBoundingClientRect();
  out.push({url: b.currentURI.spec, scale, d: [Math.round(-r.x * scale), Math.round(-r.y * scale)],
            chromeTop: br.top * scale, chromeLeft: br.left * scale, mode: win.windowState,
            cx: win.screenX, cy: win.screenY, cmx: win.mozInnerScreenX, cmy: win.mozInnerScreenY, ow: win.outerWidth, oh: win.outerHeight,
            iw: win.innerWidth, ih: win.innerHeight});
}
return JSON.stringify(out);
"""
ACT = r"""
const win = Services.wm.getMostRecentWindow("navigator:browser");
win[arguments[0]]();
return JSON.stringify(1);
"""


def os_windows():
    """The real rectangles of the browser windows, as the display or the system answers."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            u = ctypes.windll.user32
            u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            out = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def one(h, _):
                cls = ctypes.create_unicode_buffer(64)
                u.GetClassNameW(h, cls, 64)
                if cls.value == "MozillaWindowClass" and u.IsWindowVisible(h):
                    w, c, p = wintypes.RECT(), wintypes.RECT(), wintypes.POINT(0, 0)
                    u.GetWindowRect(h, ctypes.byref(w))
                    u.GetClientRect(h, ctypes.byref(c))
                    u.ClientToScreen(h, ctypes.byref(p))
                    out.append([[w.left, w.top, w.right - w.left, w.bottom - w.top], [p.x, p.y, c.right, c.bottom]])
                return True

            u.EnumWindows(one, 0)
            return {"win": out, "screen": [u.GetSystemMetrics(0), u.GetSystemMetrics(1)]}
        text = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True, timeout=30).stdout
        return {"x": [line.split()[-2:] for line in text.splitlines() if "Navigator" in line]}
    except Exception as error:  # a probe says what it could not read
        return {"error": str(error)[:120]}


def report(case, step, pages, chrome):
    for p in pages:
        p.wait_for_timeout(1500)
    print("GEO " + json.dumps({"env": LABEL, "headed": HEADED, "case": case, "step": step,
                               "page": [p.evaluate(DECL) for p in pages], "chrome": chrome.script(CHROME), "os": os_windows()}), flush=True)


@pytest.mark.parametrize("case", list(CASES))
def test_geometry(firefox_binary, monkeypatch, case):
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    dpr, panel = CASES[case]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    launcher = InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=not HEADED, humanize=False,
                                   extra_args=MARIONETTE_ARGS, extra_prefs={"marionette.port": 0})
    with Sites() as sites, launcher as browser:
        for name in ("one", "two", "pop"):
            sites.route("A", "/" + name, PAGE % name)
        context = browser.new_context(no_viewport=True)
        page = context.new_page()
        page.goto(sites.url("A", "/one"))
        chrome = Chrome(page)
        report(case, "main", [page], chrome)
        page.goto(sites.url("A", "/two"))
        report(case, "after-navigation", [page], chrome)
        chrome.script(ACT, ("maximize",))
        report(case, "maximized", [page], chrome)
        chrome.script(ACT, ("restore",))
        report(case, "restored", [page], chrome)
        chrome.script(ACT, ("minimize",))
        page.wait_for_timeout(1000)
        chrome.script(ACT, ("restore",))
        report(case, "after-minimize", [page], chrome)
        with page.expect_popup() as info:
            page.click("#b")
        popup = info.value
        popup.wait_for_load_state()
        report(case, "popup", [page, popup], chrome)
        chrome.close()
