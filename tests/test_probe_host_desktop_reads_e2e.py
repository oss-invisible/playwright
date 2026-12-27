"""PROBE (never merged): does a page read anything different when the host names a desktop (XDG_CURRENT_DESKTOP), on the main window and on a popup?"""
from __future__ import annotations

import json

import pytest
from _fission_frames import Sites
from _popup_geometry import PIN
from _waits import GESTURE_NEVER_EXPIRES, wait_until
from _x_window_frame import XFrame

pytestmark = pytest.mark.e2e

MAIN = """<!doctype html><title>probe-main</title><button id="open">open</button><button id="full">full</button><button id="hit">hit</button>
<script>
document.getElementById('open').onclick = () => window.open('%s', 'p', 'width=500,height=400');
document.getElementById('full').onclick = () => document.documentElement.requestFullscreen();
document.getElementById('hit').onclick = e => { window.__hit = {csx: e.screenX - e.clientX, csy: e.screenY - e.clientY}; };
</script>"""
POPUP = "<!doctype html><title>probe-popup</title>"
READ = """() => {
  const d = document.documentElement;
  const o = {iw: innerWidth, ih: innerHeight, ow: outerWidth, oh: outerHeight, sx: screenX, sy: screenY,
             mx: window.mozInnerScreenX, my: window.mozInnerScreenY, sw: screen.width, sh: screen.height,
             aw: screen.availWidth, ah: screen.availHeight, al: screen.availLeft, at: screen.availTop,
             cw: d.clientWidth, ch: d.clientHeight, vw: visualViewport.width, vh: visualViewport.height, dpr: devicePixelRatio};
  o.media = ['(prefers-color-scheme: dark)', '(prefers-reduced-motion: reduce)', '(prefers-contrast: more)', '(forced-colors: active)',
             '(inverted-colors: inverted)', '(pointer: fine)', '(hover: hover)', '(display-mode: fullscreen)'].filter(q => matchMedia(q).matches);
  const el = document.createElement('span'); d.appendChild(el);
  o.colors = ['Canvas', 'CanvasText', 'ButtonFace', 'ButtonText', 'Field', 'FieldText', 'Highlight', 'HighlightText', 'AccentColor', 'AccentColorText',
              'GrayText', 'LinkText', 'ActiveCaption', 'CaptionText', 'Menu', 'MenuText', 'Window', 'WindowText', 'WindowFrame', 'ThreeDFace',
              'Mark', 'SelectedItem'].map(n => { el.style.color = n; return n + '=' + getComputedStyle(el).color; }).join(';');
  el.style.font = 'menu'; o.menufont = getComputedStyle(el).font; el.style.font = 'caption'; o.capfont = getComputedStyle(el).font;
  el.remove();
  const s = document.createElement('div'); s.style.cssText = 'width:100px;height:100px;overflow:scroll'; d.appendChild(s);
  o.scrollbar = s.offsetWidth - s.clientWidth; s.remove();
  return o;
}"""
FRAMES = "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"


def _after(page, event, act):
    """``act()``, then the page's ``event`` (15 s; a missing event is a reading) and two frames."""
    page.evaluate("e => { window.__seen = false; addEventListener(e, () => { window.__seen = true; }, {once: true, capture: true}); }", event)
    act()
    try:
        page.wait_for_function("() => window.__seen", timeout=15000)
    except Exception:  # noqa: BLE001 - a probe records what did not come
        return False
    page.evaluate(FRAMES)
    return True


def _reads(binary, monkeypatch, desktop):
    from invisible_playwright import InvisiblePlaywright

    if desktop is None:
        monkeypatch.delenv("XDG_CURRENT_DESKTOP", raising=False)
    else:
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    out = {}
    with Sites() as sites:
        sites.route("A", "/popup", POPUP)
        sites.route("A", "/main", MAIN % sites.url("A", "/popup"))
        with InvisiblePlaywright(seed=42, pin=PIN, binary_path=binary, headless=True, humanize=False, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/main"), wait_until="load", timeout=30000)
            page.evaluate(FRAMES)
            out["main"] = page.evaluate(READ)
            page.click("#hit", timeout=30000)
            out["click"] = page.evaluate("() => window.__hit")
            with page.expect_popup(timeout=30000) as info:
                page.click("#open", timeout=30000)
            popup = info.value
            popup.wait_for_load_state("load", timeout=30000)
            popup.evaluate(FRAMES)
            out["popup"] = popup.evaluate(READ)
            out["popup_resize_event"] = _after(popup, "resize", lambda: popup.evaluate("() => resizeTo(600, 500)"))
            out["popup_resized"] = popup.evaluate(READ)
            popup.evaluate("() => moveTo(100, 80)")
            popup.evaluate(FRAMES)
            out["popup_moved"] = popup.evaluate(READ)
            popup.close()
            page.bring_to_front()
            out["fullscreen_event"] = _after(page, "fullscreenchange", lambda: page.click("#full", timeout=30000))
            out["fullscreen"] = page.evaluate(READ)
            out["exit_event"] = _after(page, "fullscreenchange", lambda: page.evaluate("() => document.exitFullscreen().catch(() => 0)"))
            out["after_fullscreen"] = page.evaluate(READ)
    return out


def _host_width(binary, monkeypatch, desktop):
    """Host only, context: the X width of the popup's toplevel less its innerWidth (does the name reach the engine at all)."""
    from invisible_playwright import InvisiblePlaywright

    if desktop is None:
        monkeypatch.delenv("XDG_CURRENT_DESKTOP", raising=False)
    else:
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    with Sites() as sites:
        sites.route("A", "/popup", POPUP)
        sites.route("A", "/main", MAIN % sites.url("A", "/popup"))
        session = InvisiblePlaywright(seed=42, pin=PIN, binary_path=binary, headless=True, humanize=False, extra_prefs=GESTURE_NEVER_EXPIRES)
        with session as browser:
            env = session._virtual_display.launch_env()
            monkeypatch.setenv("XAUTHORITY", env["XAUTHORITY"])
            x = XFrame(env["DISPLAY"])
            try:
                page = browser.new_page()
                page.goto(sites.url("A", "/main"), wait_until="load", timeout=30000)
                with page.expect_popup(timeout=30000) as info:
                    page.click("#open", timeout=30000)
                popup = info.value
                popup.wait_for_load_state("load", timeout=30000)
                wait_until(lambda: x.client_titled("probe-popup") is not None, 30, lambda: popup.wait_for_timeout(100))
                pop, main = x.client_titled("probe-popup"), x.client_titled("probe-main")
                return {"popup": [x.width_of(pop) if pop else None, popup.evaluate("() => innerWidth")],
                        "main": [x.width_of(main) if main else None, page.evaluate("() => innerWidth")]}
            finally:
                x.close()


def test_what_a_page_reads_when_the_host_names_a_desktop(firefox_binary, monkeypatch):
    record = {}
    for desktop in (None, "GNOME", "KDE"):
        record[str(desktop)] = _reads(firefox_binary, monkeypatch, desktop)
        record[str(desktop)]["host_width"] = _host_width(firefox_binary, monkeypatch, desktop)
    base = record["None"]
    differs = {d: {k: [base[k], record[d][k]] for k in base if record[d][k] != base[k]} for d in record if d != "None"}
    pytest.fail("PROBE DIFF " + json.dumps(differs) + "\nPROBE RECORD " + json.dumps(record))
