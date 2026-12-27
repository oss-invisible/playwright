"""Nothing but the declared toolbars stands above the page of a window with no notification bar.

The engine reports every window a page can read (maximized, restored, popup) from the heights the core declares in ``zoom.stealth.screen.*``, and it takes any
height of the real toolbars beyond the declared ones for a notification bar, which moves the page down. A Firefox with a toolbar one pixel taller or shorter
than declared would report a bar that is not there, or miss the start of one, in every window. This file reads the real chrome of the browser under test, in
chrome scope through Marionette, and compares it with the declared values on panels and scales that hold each kind of window and both densities of the toolbar.
"""
from __future__ import annotations

import pytest

from invisible_playwright import InvisiblePlaywright

import _marionette
from _stock_twin import PRODUCT_FOCUS_PREFS, Chrome
from _waits import GESTURE_NEVER_EXPIRES
from _window_origin import DEADLINE_S, settled, wait_for

pytestmark = pytest.mark.e2e

#: (scale, panel in device pixels, headless, whether a restored window of the normal density fits on the panel)
PANELS = [
    (1.0, (2560, 1440), True, True),
    (1.25, (1366, 768), True, False),
    (1.25, (2560, 1440), True, True),
    (1.25, (2560, 1440), False, True),
    (1.5, (1920, 1080), True, False),
    (1.5, (2560, 1440), True, True),
    (1.75, (2560, 1440), True, True),
    (2.0, (3840, 2160), True, True),
]

#: Restored windows: the viewport the client asks, and whether the window it makes has the compact density of the toolbar.
RESTORED = {"compact": ({"width": 800, "height": 420}, True), "normal": ({"width": 900, "height": 680}, False)}

OPENER = ("data:text/html,<body style='margin:0'><button id=b "
          "onclick=\"window.open('about:blank','_blank','width=420,height=320')\">open</button>")

CHROME = """
const [popup] = arguments;
const win = [...Services.wm.getEnumerator("navigator:browser")].find(w => w.toolbar.visible !== popup);
const doc = win.document;
const pref = name => Services.prefs.getIntPref("zoom.stealth.screen." + name);
return JSON.stringify({
  above: win.gBrowser.selectedBrowser.getBoundingClientRect().y * win.devicePixelRatio,
  compact: doc.documentElement.getAttribute("uidensity") === "compact",
  maximized: pref("maximized_ui"), normal: pref("normal_ui"), compactUi: pref("compact_ui"),
  popup: pref("popup_ui"), popupClientTop: pref("popup_client_top"),
});
"""


def _assert_declared(page, chrome: Chrome, kind: str, compact=None, popup: bool = False) -> None:
    """The real height above the page of the window of ``kind`` is the declared one, both in device pixels."""
    read = lambda: chrome.script(CHROME, (popup,))
    if compact is not None:
        assert wait_for(page, lambda: read()["compact"] == compact, DEADLINE_S), "%s: the density of the toolbar is not the expected one: %r" % (kind, read())
    seen = settled(page, read)
    if popup:
        declared = seen["popup"] - seen["popupClientTop"]
    elif compact is None:
        declared = seen["maximized"]
    else:
        declared = seen["compactUi"] if seen["compact"] else seen["normal"]
    assert round(seen["above"]) == declared, "%s: the toolbars are %r device pixels high, the core declares %d: %r" % (kind, seen["above"], declared, seen)


@pytest.mark.parametrize("scale,panel,headless,normal_fits", PANELS,
                         ids=["%dx%d@%s-%s" % (w, h, s, "headless" if hl else "headed") for s, (w, h), hl, _ in PANELS])
def test_the_chrome_above_the_page_is_the_declared_one(scale, panel, headless, normal_fits, firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": scale}
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=headless, humanize=False,
                             **_marionette.launch({**PRODUCT_FOCUS_PREFS, **GESTURE_NEVER_EXPIRES})) as browser:
        page = browser.new_page()       # first: the window Marionette waits for
        chrome = Chrome(page)
        try:
            page.goto(OPENER)
            _assert_declared(page, chrome, "maximized")
            with page.expect_popup() as info:
                page.click("#b")
            _assert_declared(info.value, chrome, "popup", popup=True)
            info.value.close()
            for name, (viewport, compact) in RESTORED.items():
                if name == "normal" and not normal_fits:
                    continue
                page.set_viewport_size(viewport)
                assert wait_for(page, lambda height=viewport["height"]: page.evaluate("innerHeight") == height, DEADLINE_S), "%s: the viewport was never applied" % name
                _assert_declared(page, chrome, "restored " + name, compact=compact)
        finally:
            chrome.close()
