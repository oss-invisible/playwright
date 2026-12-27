"""A viewport command answers once the page reads the window of that size, after every resize of the window.

What it fixes: Firefox picks the UI density from the height of the window (browser.js ``gUIDensity``), so a viewport that crosses 720 px sizes the window
twice, once for the content and once for the bar above it. The answer went out right after the second resize, before the parent had told the document the
new outer size of the window, and ``outerHeight`` read right after ``set_viewport_size`` was the one of the window before it.

NO NUMBER OF A WINDOW IS TYPED HERE: what the page reads right after the command is what it reads once the window has settled. The two sizes are one on
each side of 720 px of window height, and they alternate many times, because an answer that goes out early is read in time on some runs.

Why a page reads it: ``outerHeight`` is one line of script, read on the first message or event after the client's change.
"""
from __future__ import annotations

import pytest
from _window_origin import settled

pytestmark = pytest.mark.e2e

READ = "() => [innerWidth, innerHeight, outerWidth, outerHeight]"
#: A window under the compact density and one over it.
SIZES = [(1000, 500), (1000, 800)]
ROUNDS = 15


@pytest.mark.parametrize("headless", [True, False], ids=["headless", "headful"])
def test_the_outer_size_is_final_when_the_viewport_command_answers(firefox_binary, headless):
    from invisible_playwright import InvisiblePlaywright

    pin = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=headless, humanize=False) as browser:
        page = browser.new_page()
        bars = {height: set() for _, height in SIZES}
        early = []
        for turn in range(ROUNDS):
            for width, height in SIZES:
                page.set_viewport_size({"width": width, "height": height})
                at_once = page.evaluate(READ)
                later = settled(page, lambda: page.evaluate(READ))
                assert later[:2] == [width, height], "the viewport was not taken: %r" % later
                if at_once != later:
                    early.append((turn, at_once, later))
                bars[height].add(later[3] - later[1])
        assert not early, "read right after the command, then settled, as [innerWidth, innerHeight, outerWidth, outerHeight]: %r" % early[:5]
        # The two sizes are on the two sides of the density: what is around the content is not the same, so the window was sized twice.
        assert bars[500].isdisjoint(bars[800]), "the two sizes have the same bar, so no size crosses the density: %r" % bars
