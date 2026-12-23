"""A user of the core alone who asks for a page size gets a screen that holds it (row 547 of the past errors, F72).

The documented use without ``InvisiblePlaywright`` is ``get_default_stealth_prefs(seed=...)`` plus the client's own
``firefox.launch``. The window is drawn on the hidden surface, as ``headless=True`` does in the wrapper
(``_session._plan_headless``): the native headless mode of Firefox is not a road of the product (core decision core-10). A page reads the size it was given as ``innerWidth`` and ``innerHeight``, on a screen whose available area
holds it. ``viewport=`` draws the screen among the ones whose content area holds the page.

The window is maximized, and a retail maximized window at 125% reads ``screenX`` -7 and an outer size a frame bigger than
the available screen (the WindowMaximize capture of retail Firefox, which ``invisible_core.prefs`` and
``ci/retail-maximized-cells.json`` follow), so the outer size is not compared with the screen from above.

Known-bad: a core whose ``get_default_stealth_prefs`` takes no ``viewport`` (the call is a TypeError), the screen the
seed draws without it, which is too low for the page (the precondition below says so), and a plain launch that composes a
second machine at random under these prefs: the viewport is then refused against a screen nobody asked for, or the page
reads that other screen.
"""
from __future__ import annotations

import os

import pytest
from invisible_core import make_virtual_display
from invisible_core._fpforge import generate_profile

from invisible_playwright import get_default_stealth_prefs
from invisible_playwright._pw.sync_api import sync_playwright

pytestmark = pytest.mark.e2e

ASKED = {"width": 1280, "height": 720}

_READ = ("() => ({inner: [innerWidth, innerHeight], outer: [outerWidth, outerHeight],"
         " avail: [screen.availWidth, screen.availHeight], at: [screenX, screenY]})")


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
    for side in (0, 1):
        # retail maximized: outer = round((work + 2 frames) / scale) and screenX = round(-frame / scale), so they differ by the rounding only
        assert abs(read["outer"][side] - (read["avail"][side] - 2 * read["at"][side])) <= 1, (
            "seed %d: the window a page reads is not a maximized window of the screen it reads: %r" % (seed, read))
