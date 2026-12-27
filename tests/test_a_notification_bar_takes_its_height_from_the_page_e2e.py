"""A notification bar of Firefox takes its height from the page and moves it down, as in a Firefox of a user.

The bar is the popup blocker's, for a ``window.open`` with no gesture (``_notification_bar``). While it is up the page reads a height that is shorter by what
the content moved down, whoever chose the viewport, and the window keeps its size: the window is the one of the command of the client (the viewport, the
toolbars and the bars that were up at that moment). A frame of another site reads the same move, the pointer reaches what the page shows, a screenshot keeps the
size of the viewport, and the page is as before once the bar is gone.
"""
from __future__ import annotations

import json
import struct
from typing import List

import pytest

from _fission_frames import Sites, wait_frame
from _notification_bar import PAGE, after_change, bar_arrives, still
from _window_origin import DEADLINE_S, launch_case, wait_for

pytestmark = pytest.mark.e2e

#: What a notification bar may be tall, in CSS pixels.
BAR_HEIGHTS = (20, 80)

CHOSEN = {"width": 900, "height": 600}

WITH_FRAME = PAGE + """<iframe id=other style="display:block;border:0;width:200px;height:100px" src="%s"></iframe>"""
FRAME = "<!doctype html><meta charset=utf-8><body>frame</body>"
TOP_OF_FRAME = "mozInnerScreenY - screenY"


def _sites_of(sites: Sites) -> None:
    sites.route("B", "/frame", FRAME)
    sites.route("A", "/page", WITH_FRAME % sites.url("B", "/frame"))
    sites.route("A", "/next", PAGE)
    sites.route("A", "/opened", "<!doctype html><title>opened</title>")


def _open(browser_or_context, sites: Sites):
    page = browser_or_context.new_page()
    page.goto(sites.url("A", "/page"))
    return page


def _bar_height(steps: List[List[float]]) -> float:
    """The height the bar took, from the first reading of ``steps`` to its last one. In every frame the window has the same height and the content moved down
    by exactly what the page lost."""
    first, last = steps[0], steps[-1]
    moved = last[1] - first[1]
    assert BAR_HEIGHTS[0] <= moved <= BAR_HEIGHTS[1], "the content did not move down by the height of a bar: %r" % (steps,)
    for step in steps:
        assert step[2] == first[2], "the window changed size: %r" % (steps,)
        assert abs((first[0] - step[0]) - (step[1] - first[1])) <= 1, "a frame read a window that does not add up: %r in %r" % (step, steps)
    return moved


def _reads(page, expected: List[float]) -> None:
    """Waits for the page to read ``expected``, within a pixel."""
    def near() -> bool:
        return all(abs(got - want) <= 1 for got, want in zip(still(page, page.evaluate), expected))

    assert wait_for(page, near, DEADLINE_S), "the page reads %r, not %r" % (still(page, page.evaluate), expected)


def _click_at_the_bottom(page, height: float) -> None:
    point = (10, height - 15)
    page.mouse.click(*point)
    heard = "document.documentElement.dataset.click"
    assert wait_for(page, lambda: page.evaluate(heard), DEADLINE_S), "the click at %r never arrived" % (point,)
    seen = json.loads(page.evaluate(heard))
    assert abs(seen[0] - point[0]) <= 1 and abs(seen[1] - point[1]) <= 1, "the click arrived at %r, not %r" % (seen, point)


def _assert_screenshot_of(page, viewport) -> None:
    ratio = page.evaluate("devicePixelRatio")
    width, height = struct.unpack(">II", page.screenshot()[16:24])
    assert abs(width - viewport["width"] * ratio) <= 1 and abs(height - viewport["height"] * ratio) <= 1, (
        "the screenshot is %dx%d device pixels, the viewport %r at %r" % (width, height, viewport, ratio))


@pytest.mark.parametrize("case", ["1920x1080-dpr1.0", "1920x1080-dpr1.25"])
def test_a_bar_takes_its_height_from_a_page_of_the_default_viewport(case, firefox_binary):
    with Sites() as sites, launch_case(firefox_binary, case) as browser:
        _sites_of(sites)
        page = _open(browser, sites)
        frame = wait_frame(page, sites.origin["B"])
        still(page, page.evaluate)
        frame_top = frame.evaluate(TOP_OF_FRAME)

        steps = bar_arrives(page, page.evaluate)

        moved = _bar_height(steps)
        first, last = steps[0], steps[-1]
        assert page.evaluate("document.documentElement.dataset.resizes"), "the page heard no resize"
        assert wait_for(page, lambda: abs(frame.evaluate(TOP_OF_FRAME) - frame_top - moved) <= 1, DEADLINE_S), (
            "a frame of another site reads %r, the page moved %r" % (frame.evaluate(TOP_OF_FRAME) - frame_top, moved))
        _click_at_the_bottom(page, last[0])
        _assert_screenshot_of(page, page.viewport_size)

        # a navigation takes the bar away, and the page is as it was
        page.goto(sites.url("A", "/next"))
        _reads(page, first)


def test_a_bar_takes_its_height_from_a_viewport_the_client_chose(firefox_binary):
    with Sites() as sites, launch_case(firefox_binary, "1920x1080-dpr1.0") as browser:
        _sites_of(sites)
        page = _open(browser, sites)
        page.set_viewport_size(CHOSEN)
        assert wait_for(page, lambda: page.evaluate("innerHeight") == CHOSEN["height"], DEADLINE_S), "the viewport was never applied"

        steps = bar_arrives(page, page.evaluate)

        first, last = steps[0], steps[-1]
        _bar_height(steps)
        _click_at_the_bottom(page, last[0])
        _assert_screenshot_of(page, CHOSEN)

        page.goto(sites.url("A", "/next"))
        _reads(page, first)


def test_a_viewport_set_while_the_bar_is_up_is_the_size_of_the_page(firefox_binary):
    with Sites() as sites, launch_case(firefox_binary, "1920x1080-dpr1.0") as browser:
        _sites_of(sites)
        page = _open(browser, sites)
        page.set_viewport_size({"width": 1000, "height": 700})
        assert wait_for(page, lambda: page.evaluate("innerHeight") == 700, DEADLINE_S), "the first viewport was never applied"
        steps = bar_arrives(page, page.evaluate)
        moved = _bar_height(steps)
        height, top, outer = steps[-1]

        sized = after_change(page, page.evaluate, lambda: page.set_viewport_size(CHOSEN))

        # the window is the one of the command: the page asked for, the toolbars and the bar that is up
        expected = [CHOSEN["height"], top, outer - height + CHOSEN["height"]]
        assert all(abs(got - want) <= 1 for got, want in zip(sized[-1], expected)), "with the bar up the page reads %r, not %r" % (sized[-1], expected)
        _click_at_the_bottom(page, CHOSEN["height"])

        # the bar leaves: its height comes back to the page, the window stays
        page.goto(sites.url("A", "/next"))
        _reads(page, [CHOSEN["height"] + moved, top - moved, expected[2]])


def test_a_page_with_no_viewport_loses_the_height_of_the_bar(firefox_binary):
    with Sites() as sites, launch_case(firefox_binary, "1920x1080-dpr1.0") as browser:
        _sites_of(sites)
        context = browser.new_context(no_viewport=True)
        page = _open(context, sites)

        steps = bar_arrives(page, page.evaluate)

        _bar_height(steps)
        _click_at_the_bottom(page, steps[-1][0])
