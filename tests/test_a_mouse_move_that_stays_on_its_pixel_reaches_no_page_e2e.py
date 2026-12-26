"""A move of the mouse that stays on the pixel of the last one reaches no page,
as on a real Windows, where the window drops it before the page.

The last point belongs to the page: each page has its own pointer, so two pages
driven side by side on the same points each receive their move.

`hover()` promises that the pointer is on the element now, so a hover on the point the pointer rests on moves beside it, two pixels of
the device, and back: without that a document that came after a navigation would see no pointer. `mouse.move` onto that point stays silent.
"""
from __future__ import annotations

from urllib.parse import quote

import pytest

PAGE = """<!doctype html><html><body style="margin:0">
<button id="b" style="position:absolute;left:300px;top:200px;width:200px;height:80px">b</button>
<script>
window.moves = [];
document.addEventListener('mousemove', e => window.moves.push([e.clientX, e.clientY]));
</script></body></html>"""


@pytest.mark.e2e
def test_a_move_repeated_on_its_point_reaches_each_page_once(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4253, binary_path=firefox_binary, headless=True,
                             humanize=False) as browser:
        pages = [browser.new_context().new_page() for _ in range(2)]
        for page in pages:
            page.set_content(PAGE)
        # The two windows are on the same spot of the screen, so the same move
        # is the same pixel of the screen for both pages.
        origins = [page.evaluate("[window.mozInnerScreenX, window.mozInnerScreenY]") for page in pages]
        assert origins[0] == origins[1]
        # The same moves, one page after the other: the second page's move on the
        # point the first has just been to is its own.
        for point in ((500, 300), (500, 300), (501, 300)):
            for page in pages:
                page.mouse.move(*point)
        for page in pages:
            assert page.evaluate("window.moves") == [[500, 300], [501, 300]]
        # A hover that finds the pointer on its point already is not a miss.
        pages[0].hover("#b")
        hovered = [[500, 300], [501, 300], [400, 240]]
        assert pages[0].evaluate("window.moves") == hovered
        # A second hover on that point: beside it, two pixels of the device, and back. Nothing else.
        beside = round(400 + 2 / pages[0].evaluate("devicePixelRatio"))
        pages[0].hover("#b")
        assert pages[0].evaluate("window.moves") == hovered + [[beside, 240], [400, 240]]
        # Why: the document that comes after a navigation gets the pointer from a hover on the same point.
        pages[0].goto("data:text/html," + quote(PAGE), wait_until="load")
        pages[0].hover("#b")
        assert pages[0].evaluate("document.getElementById('b').matches(':hover')")
        assert pages[0].evaluate("window.moves.length") >= 1
