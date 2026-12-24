"""A move of the mouse that stays on the pixel of the last one reaches no page,
as on a real Windows, where the window drops it before the page.

The last point belongs to the page: each page has its own pointer, so two pages
driven side by side on the same points each receive their move.
"""
from __future__ import annotations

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
        # The same moves, one page after the other: the second page's move on the
        # point the first has just been to is its own.
        for point in ((500, 300), (500, 300), (501, 300)):
            for page in pages:
                page.mouse.move(*point)
        for page in pages:
            assert page.evaluate("window.moves") == [[500, 300], [501, 300]]
        # A hover that finds the pointer on its point already is not a miss.
        pages[0].hover("#b")
        pages[0].hover("#b")
