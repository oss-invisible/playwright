"""A user of the core alone who asks for a page size gets a screen that holds it (row 547 of the past errors, F72).

The documented use without ``InvisiblePlaywright`` is ``get_default_stealth_prefs(seed=...)`` plus the client's own
``firefox.launch``. The window is drawn on the hidden surface, as ``headless=True`` does in the wrapper
(``_session._plan_headless``): the native headless mode of Firefox is not a road of the product (core decision core-10). A page reads the size it was given as ``innerWidth`` and ``innerHeight``, on a screen whose available area
holds it. ``viewport=`` draws the screen among the ones whose content area holds the page.

A viewport the client chooses leaves the browser window restored, as in retail: the page reads where a restored window of
retail sits and the outer size a restored one has around a page of that size (``ci/retail-restored-window.json``, read from
the retail capture; ``_restored_window_sizes.py``).

Known-bad: a core whose ``get_default_stealth_prefs`` takes no ``viewport`` (the call is a TypeError), the screen the
seed draws without it, which is too low for the page (the precondition below says so), and a plain launch that composes a
second machine at random under these prefs: the viewport is then refused against a screen nobody asked for, or the page
reads that other screen.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from _restored_window_sizes import outer_sizes, round_half_up
from invisible_core import make_virtual_display
from invisible_core._fpforge import generate_profile

from invisible_playwright import get_default_stealth_prefs
from invisible_playwright._pw.sync_api import sync_playwright

pytestmark = pytest.mark.e2e

ASKED = {"width": 1280, "height": 720}

RETAIL = json.loads((Path(__file__).resolve().parent.parent / "ci" / "retail-restored-window.json").read_text(encoding="utf-8"))
#: The bar of a window 720 CSS px high or more is the normal one (browser.js gUIDensity): the tallest of the capture.
NORMAL_BAR = max(row["bar"] for rows in RETAIL["scales"].values() for row in rows.values())

_READ = ("() => ({inner: [innerWidth, innerHeight], outer: [outerWidth, outerHeight],"
         " avail: [screen.availWidth, screen.availHeight], at: [screenX, screenY], dpr: devicePixelRatio,"
         " vv: [visualViewport.width, visualViewport.height]})")


def _too_low(seed):
    return generate_profile(seed).screen.viewport[1] < ASKED["height"]


def test_a_page_asked_of_the_core_alone_is_not_bigger_than_its_screen(firefox_binary):
    seed = next(s for s in range(1, 500) if _too_low(s))
    prefs = get_default_stealth_prefs(seed=seed, viewport=ASKED, locale="en-US", timezone="UTC", virtual_display=True)
    display = make_virtual_display()
    display.start()
    try:
        env = dict(os.environ)
        for name, value in display.launch_env().items():
            if value is None:
                env.pop(name, None)
            else:
                env[name] = value
        with sync_playwright() as p:
            browser = p.firefox.launch(executable_path=firefox_binary, firefox_user_prefs=prefs, headless=False, env=env)
            try:
                page = browser.new_context(viewport=ASKED).new_page()
                read = page.evaluate(_READ)
            finally:
                browser.close()
    finally:
        display.stop()
    assert read["inner"] == [ASKED["width"], ASKED["height"]], read
    assert read["avail"][0] >= ASKED["width"] and read["avail"][1] >= ASKED["height"], (
        "seed %d: the screen a page reads does not hold the page it asked for: %r" % (seed, read))
    assert read["outer"][0] >= read["inner"][0] and read["outer"][1] >= read["inner"][1], (
        "seed %d: the window a page reads is smaller than its page: %r" % (seed, read))
    rows = next(rows for rows in RETAIL["scales"].values() if rows["restore"]["dpr"] == pytest.approx(read["dpr"]))
    row = next((row for row in rows.values() if row["bar"] == NORMAL_BAR), None)
    assert row, "seed %d: the capture has no window with the normal bar at this scale: %r" % (seed, read)
    assert [round_half_up(side) for side in read["vv"]] == read["inner"], "seed %d: visualViewport is not the page's size: %r" % (seed, read)
    widths, heights = outer_sizes(rows, row, content=read["vv"])
    assert read["at"] == [row["sx"], row["sy"]], "seed %d: not where retail puts a restored window: %r" % (seed, read)
    assert read["outer"][0] in widths and read["outer"][1] in heights, (
        "seed %d: the outer size is none of %r x %r, those of a restored retail window around this page: %r" % (seed, sorted(widths), sorted(heights), read))
