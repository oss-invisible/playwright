"""A page of stock Firefox and a page of ours read the same desktop of a home Windows: motion, transparency, inverted and forced colours.

The core declares these four as an ordinary Windows desktop for every seed (``invisible_core/_fpforge/profile.py``); stock reads them from the system. The Windows
runner has the animations off: stock read ``prefers-reduced-motion: reduce`` and ours ``no-preference``, so every comparison with stock or retail was of two
different machines, and a time measured on it was not ours. ``tests/_runner_animations.py`` turns them on for the session.

Stock is read headed and with the emulation of its client off (``"null"``): Playwright puts ``no-preference`` on every new context by default, and headless
Firefox answers with a look of its own, so either would read the same on a runner with the animations off. The reference is Playwright's own Firefox.
Local pages only.
"""
from __future__ import annotations

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import OwnDisplay, stock_client

from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

QUERIES = ["(prefers-reduced-motion: reduce)", "(prefers-reduced-transparency: reduce)", "(inverted-colors: inverted)", "(forced-colors: active)"]
READ = "queries => Object.fromEntries(queries.map(query => [query, matchMedia(query).matches]))"


def test_stock_and_ours_read_the_desktop_of_a_home_windows(firefox_binary):
    def stock():
        with stock_client()() as p, OwnDisplay() as display:
            browser = p.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=_reference_profile.prefs())
            try:
                return browser.new_context(reduced_motion="null", forced_colors="null").new_page().evaluate(READ, QUERIES)
            finally:
                browser.close()

    def ours():
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            return browser.new_page().evaluate(READ, QUERIES)

    theirs, own = in_a_thread_of_its_own(stock), in_a_thread_of_its_own(ours)

    assert theirs == own, "stock and ours read two different desktops, so what they do cannot be compared: stock %s, ours %s" % (theirs, own)
