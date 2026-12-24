"""A popup whose `window.open` features name a size keeps that size, also when the context has a viewport of the user's own.

Engine hook: `automation/window-size` of the engine series. Juggler gives the context's viewport to tabs and to popups that name no size; a popup that
names one is marked by a chrome flag of ours (`JugglerPopupChromeFlags`, called by nsWindowWatcher) and is left at the size the page asked for, as in
every Firefox. Without the mark the popup is resized to the viewport of the context, so `window.open(url, 'p', 'width=500,height=400')` reads
innerWidth 1000 and innerHeight 700 here.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites
from _popup_geometry import PIN
from _waits import open_by_key, wait_until

pytestmark = pytest.mark.e2e

VIEWPORT = {"width": 1000, "height": 700}
SIZE = (500, 400)
READ = "() => [innerWidth, innerHeight]"


def test_a_popup_with_a_size_keeps_it_under_a_chosen_viewport(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with Sites() as s:
        s.route("A", "/main", "<!doctype html><title>main</title><button id='open' onclick=\"window.open('%s', 'p', "
                "'width=%d,height=%d')\">open</button>" % ((s.url("A", "/popup"),) + SIZE))
        s.route("A", "/popup", "<!doctype html><title>popup</title>")
        with InvisiblePlaywright(seed=42, pin=PIN, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            page = browser.new_context(viewport=VIEWPORT).new_page()
            page.goto(s.url("A", "/main"), wait_until="load", timeout=30000)
            assert tuple(page.evaluate(READ)) == (1000, 700), "the control: the chosen viewport does not reach a tab"
            with page.expect_popup(timeout=30000) as info:
                open_by_key(page, "#open")
            popup = info.value
            popup.wait_for_load_state("load", timeout=30000)
            wait_until(lambda: tuple(popup.evaluate(READ)) == SIZE, 30, lambda: popup.wait_for_timeout(100))
            read = tuple(popup.evaluate(READ))
    assert read == SIZE, "the page asked for a popup of %r and it reads innerWidth, innerHeight = %r" % (SIZE, read)
