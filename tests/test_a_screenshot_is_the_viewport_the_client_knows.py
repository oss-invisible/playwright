"""A screenshot with no clip is the size of the viewport the client knows, not the height the page has at that moment.

Firefox's popup blocker says what it refused in a notification bar, which takes its height from the page. The picture of such a page was 900x560 for a viewport of
900x600; Playwright photographs the emulated viewport and measures the page only when there is none (`Screenshotter.screenshotPage`). The page is still measured
where it does not show that viewport: no viewport, a page of another width, full screen.

No browser: the doubles of tests/test_a_screenshot_sends_its_scale_to_the_engine.py, at the wire.
"""
from __future__ import annotations

import pytest

from test_a_screenshot_sends_its_scale_to_the_engine import _sent, make_page

pytestmark = pytest.mark.unit

VIEWPORT = {"width": 900, "height": 600}


def clip_of(width, height, *, viewport=VIEWPORT, unpinned=False, full_screen=False, params=None):
    page = make_page()
    page.viewport_size, page.viewport_unpinned = viewport, unpinned
    page.injected.evaluate.return_value = {"x": 0, "y": 30, "width": width, "height": height, "fullScreen": full_screen, "fullWidth": width, "fullHeight": 3000}
    page.op_screenshot(params or {})
    return _sent(page)["clip"]


@pytest.mark.parametrize("height", [560, 600, 640], ids=["with a bar up", "as told", "after a bar that was up at the resize"])
def test_the_picture_is_the_viewport_of_the_client_where_the_page_is_scrolled(height):
    assert clip_of(900, height) == {"x": 0, "y": 30, "width": 900, "height": 600}


@pytest.mark.parametrize("size, how", [
    ((900, 560), {"viewport": None}),
    ((900, 560), {"unpinned": True}),
    ((500, 400), {}),
    ((1920, 1080), {"full_screen": True}),
    ((900, 1080), {"full_screen": True}),
], ids=["no viewport", "a popup the engine did not pin", "a page of another width", "full screen", "full screen of the width of the viewport"])
def test_a_page_that_does_not_show_that_viewport_is_measured(size, how):
    assert clip_of(*size, **how) == {"x": 0, "y": 30, "width": size[0], "height": size[1]}


def test_the_full_page_and_the_clip_of_the_caller_are_as_before():
    assert clip_of(900, 560, params={"fullPage": True}) == {"x": 0, "y": 0, "width": 900, "height": 3000}
    assert clip_of(900, 560, params={"clip": {"x": 1, "y": 2, "width": 3, "height": 4}}) == {"x": 1, "y": 2, "width": 3, "height": 4}
