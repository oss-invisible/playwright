"""The window of a low screen is framed as retail Firefox 162 frames it on a screen really set to that resolution and scale (Windows only).

Under 720 CSS pixels of height Firefox draws its toolbars compact (``browser/base/content/browser.js``, ``36 / height > browser.compactmode.auto.threshold``), so the
height above the page is one number on a tall screen and another on a low one, and a page reads it in ``mozInnerScreenY`` and ``outerHeight - innerHeight``. The engine
decides it from the DECLARED screen; retail from the real one. Here retail runs on the runner's display set to the resolution and the scale of the case (no forced
``devPixelsPerPx``: the scale is the display's own) and ours declares the same screen on that same display; every reading of the maximized window must be equal. No
number of retail is written in this file.

Ours is read with and without a visible window. The display is put back as it was found. A scale or a resolution the runner does not give, or a retail browser that does
not read the asked screen, is a red BROKEN CONTROL, never a skip. The display helper is the core's (``scripts/retail/window_geometry/display.py``), which
``.github/actions/retail-firefox`` checks out next to the sources.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, Iterator

import pytest

from _fission_frames import Sites
from _retail_reference import MissingReference, RetailSession, retail_executable
from _stock_twin import BrokenControl

pytestmark = pytest.mark.e2e

DISPLAY_TOOLS = Path(__file__).resolve().parent.parent / "core" / "scripts" / "retail" / "window_geometry"

#: width and height of the screen in device pixels, its scale. Two low screens (compact toolbars) and one that is not.
CASES = [(1920, 1080, 1.5), (1366, 768, 1.25), (1920, 1080, 1.25)]

PAGE = "<!doctype html><meta charset=utf-8><title>screen</title><body>x"

#: What a page reads of the frame of its window.
READ = ("({mozInnerScreenX, mozInnerScreenY, outerWidth, outerHeight, innerWidth, innerHeight, screenX, screenY, width: screen.width, height: screen.height,"
        " availWidth: screen.availWidth, availHeight: screen.availHeight, devicePixelRatio})")

SETTLE_DEADLINE_S = 20.0


@lru_cache(maxsize=None)
def _display_tools() -> Any:
    source = DISPLAY_TOOLS / "display.py"
    if not source.is_file():
        raise MissingReference("MISSING REFERENCE, no finding about ours: %s holds no display.py (the core's retail scripts, checked out by .github/actions/retail-firefox)" % DISPLAY_TOOLS)
    # loaded from this file and no other; the folder is on the path only while it runs, for the sibling module it imports
    spec = importlib.util.spec_from_file_location("display_of_the_core", source)
    display = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(DISPLAY_TOOLS))
    try:
        spec.loader.exec_module(display)
    finally:
        sys.path.remove(str(DISPLAY_TOOLS))
    return display


@contextmanager
def _screen(width: int, height: int, scale: float) -> Iterator[None]:
    """The runner's display at this resolution and scale for the block, then as it was."""
    display = _display_tools()
    display.enable_dpi_awareness()
    before_size, before_dpi = display.current_resolution(), display.effective_dpi()
    try:
        state = display.apply(scale, (width, height))
        if not state["dpi_reached"] or state["resolution_now"] != [width, height]:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the runner did not give %dx%d at %s: %s" % (width, height, scale, state))
        yield
    finally:
        display.apply(before_dpi / 96, tuple(before_size))


def _settled(read: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
    """The reading once five in a row are the same; red when it never is."""
    deadline, last, same = time.monotonic() + SETTLE_DEADLINE_S, None, 0
    while time.monotonic() < deadline:
        now = read()
        same = same + 1 if now == last else 0
        last = now
        if same >= 4:
            return {name: round(value, 3) for name, value in now.items()}
        time.sleep(0.25)
    raise AssertionError("the reading of the window did not stop changing in %s s: %s" % (SETTLE_DEADLINE_S, last))


class _SystemScale(RetailSession):
    """Retail with no forced scale: the scale it reads is the display's own."""

    def _profile_prefs(self, prefs: Dict[str, Any]) -> Dict[str, Any]:
        return {name: value for name, value in prefs.items() if name != "layout.css.devPixelsPerPx"}


def _retail(executable: str, url: str, scale: float) -> Dict[str, Any]:
    with _SystemScale(executable, scale) as browser:
        browser.call("content", "WebDriver:Navigate", {"url": url})
        browser.call("content", "WebDriver:MaximizeWindow", {})
        script = {"script": "return JSON.stringify(%s);" % READ, "args": []}
        return _settled(lambda: json.loads(browser.call("content", "WebDriver:ExecuteScript", script)["value"]))


def _ours(binary: str, url: str, width: int, height: int, scale: float, headless: bool) -> Dict[str, Any]:
    from invisible_playwright import InvisiblePlaywright

    pin = {"screen.width": width, "screen.height": height, "screen.dpr": scale}
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=headless, humanize=False) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=30000)
        return _settled(lambda: page.evaluate("() => " + READ))


@pytest.mark.parametrize("width,height,scale", CASES, ids=["%dx%d-%d" % (w, h, round(s * 100)) for w, h, s in CASES])
def test_a_low_screen_frames_its_window_as_retail(firefox_binary, width, height, scale):
    executable = retail_executable()
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        url = sites.url("A", "/page")
        with _screen(width, height, scale):
            retail = _retail(executable, url, scale)
            if round(retail["width"] * retail["devicePixelRatio"]) != width or abs(retail["devicePixelRatio"] - scale) > 0.001:
                raise BrokenControl("BROKEN CONTROL, no finding about ours: retail on %dx%d at %s reads %s" % (width, height, scale, retail))
            ours = {"headless=%s" % headless: _ours(firefox_binary, url, width, height, scale, headless) for headless in (True, False)}
    differences = {
        how: {name: {"ours": reading[name], "retail": retail[name]} for name in retail if reading[name] != retail[name]}
        for how, reading in ours.items()
    }
    assert not any(differences.values()), "%dx%d at %s: %s" % (width, height, scale, differences)
