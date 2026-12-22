"""A scrollbar answers the mouse as on Windows: the middle button does not jump, a held track stops at the pointer, a thumb dragged away snaps back.

What a page reads is ``scrollTop``. The Linux build of Firefox has other defaults than the Windows build (``modules/libpref/init/all.js`` ``middlemouse.scrollbarPosition`` true: a middle click on the track jumps there;
``StaticPrefList.yaml`` ``layout.scrollbars.click_and_hold_track.continue_to_end`` true: a button held on the track pages to the very end; ``slider.snapMultiplier`` 0: a thumb dragged far to the side stays where it was
dragged). The core declares the Windows values, so a runner of Windows is green with or without them.

The kind of the scrollbar (overlay or not) and what a primary click on the track does are values of the seed, so this file pins them to the classic bar that pages: without a bar that takes width there is no track to click.
"""
from __future__ import annotations

import pytest

from _waits import wait_until

pytestmark = pytest.mark.e2e

DEADLINE_S = 30
#: Samples, 100 ms apart, with the same ``scrollTop`` before a held button counts as stopped: a repeat of the track comes every few tens of milliseconds.
STILL_SAMPLES = 20

_PAGE = """<!doctype html><title>scrollbar</title>
<style>html,body{margin:0}#s{position:absolute;left:20px;top:20px;width:300px;height:400px;overflow-y:scroll}</style>
<div id="s"><div id="c"></div></div>"""

_TOP = "() => document.getElementById('s').scrollTop"
_TWO_FRAMES = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"


@pytest.fixture(scope="module")
def scroll_browser(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    prefs = {"ui.useOverlayScrollbars": 0, "ui.scrollToClick": 0}
    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, extra_prefs=prefs) as b:
        yield b


@pytest.fixture
def page(scroll_browser):
    page = scroll_browser.new_page()
    try:
        page.set_content(_PAGE)
        yield page
    finally:
        page.close()


def _bar(page, content_height):
    """Give the box this much content; returns the x of the middle of its vertical scrollbar."""
    width = page.evaluate("h => { document.getElementById('c').style.height = h + 'px'; const s = document.getElementById('s'); return s.offsetWidth - s.clientWidth; }",
                          content_height)
    assert width > 0, "the control needs a scrollbar that takes width, got %r" % (width,)
    return 320 - width / 2


def test_a_middle_click_on_the_track_does_not_jump(page):
    x = _bar(page, 10000)
    page.mouse.click(x, 320, button="middle")
    page.evaluate(_TWO_FRAMES)
    after_middle = page.evaluate(_TOP)
    # The control: the same point takes a primary click, which pages.
    page.mouse.click(x, 320)
    assert wait_until(lambda: page.evaluate(_TOP) > 0, DEADLINE_S, lambda: page.wait_for_timeout(50)), "the control: a primary click on the track did not scroll"
    assert after_middle == 0, "a middle click on the scrollbar track scrolled to %r" % (after_middle,)


def test_a_button_held_on_the_track_stops_at_the_pointer(page):
    x = _bar(page, 4000)
    end = 4000 - 400
    seen = []

    def stopped():
        seen.append(page.evaluate(_TOP))
        return seen[-1] > 0 and len(seen) >= STILL_SAMPLES and len(set(seen[-STILL_SAMPLES:])) == 1

    page.mouse.move(x, 220)
    page.mouse.down()
    try:
        assert wait_until(stopped, DEADLINE_S, lambda: page.wait_for_timeout(100)), "the held button never stopped paging: last positions %r" % (seen[-5:],)
    finally:
        page.mouse.up()
    assert seen[-1] < end * 0.8, "a button held at the middle of the track paged to %r of %r" % (seen[-1], end)


def test_a_thumb_dragged_away_from_its_bar_snaps_back(page):
    x = _bar(page, 800)
    page.mouse.move(x, 80)
    page.mouse.down()
    try:
        page.mouse.move(x, 140)
        assert wait_until(lambda: page.evaluate(_TOP) > 0, DEADLINE_S, lambda: page.wait_for_timeout(50)), "the control: dragging the thumb did not scroll"
        page.mouse.move(x - 250, 140)
        assert wait_until(lambda: page.evaluate(_TOP) == 0, DEADLINE_S, lambda: page.wait_for_timeout(50)), (
            "a thumb dragged 250 px to the side kept the box at %r" % (page.evaluate(_TOP),))
    finally:
        page.mouse.up()
