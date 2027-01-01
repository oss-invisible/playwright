"""In a real browser, `page.mouse.click` on a button reaches it with ONE report
of the mouse on the click point, and no report of the whole stroke stands on the
pixel of the one before it.

The unit test (`test_a_click_makes_one_mousemove_at_its_point`) holds the
sequence the engine is sent; this asks the page, which is the only reader that
matters. One browser, humanising on, closed at the end of the test.

What is asked is asked of the REPORTS, each point of `getCoalescedEvents()`, not of
the `mousemove`: Firefox hands the page the moves of a frame as one, so a mouse that
leaves a pixel and is back on it within a frame gives two `mousemove` in a row there,
with the point between inside the second. Retail Firefox 162 driven by the mouse of
the system does it 21 times in 800; of 800 moves to the pixel the mouse is already on
it reports none (`LastMouseMoveData`, widget/windows/nsWindow.cpp), and that is the
rule held here.
"""
from __future__ import annotations

import pytest

from _fission_frames import Sites
from _waits import wait_until
from stroke_shape import stroke_problems

PAGE = """<!doctype html><html><body style="margin:0">
<button id="b" style="position:absolute;left:300px;top:200px;width:200px;height:80px">b</button>
<script>
window.moves = []; window.points = []; window.clicks = 0;
document.addEventListener('mousemove', e => window.moves.push([e.clientX, e.clientY]));
document.addEventListener('pointermove', e => window.points.push(...(e.getCoalescedEvents?.() ?? []).map(p => [p.clientX, p.clientY])));
document.getElementById('b').addEventListener('click', () => window.clicks++);
</script></body></html>"""


@pytest.mark.e2e
def test_a_humanised_mouse_click_gives_the_page_no_repeated_mousemove(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    # served: a page that is no secure context has no `getCoalescedEvents`
    with Sites() as sites, InvisiblePlaywright(seed=4251, binary_path=firefox_binary, headless=True,
                                               humanize=True) as browser:
        sites.route("A", "/page", PAGE)
        page = browser.new_context().new_page()
        page.goto(sites.url("A", "/page"))
        page.mouse.click(400, 240)
        moves = page.evaluate("window.moves")
        assert page.evaluate("window.clicks") == 1
        # The SHAPE of the stroke, not its length: the pacer drops a sample it cannot send on
        # time, so a loaded machine gives the page 6 to 9 events where an idle one gives 15
        # (tests/stroke_shape.py). The Linux gate failed on `len(moves) > 10` with a page that
        # had received [[1116, 731], ..., [383, 225], [385, 227], [400, 240]].
        points = page.evaluate("window.points")
        assert stroke_problems(points, (400, 240)) == [], (points, moves)


@pytest.mark.e2e
def test_a_stroke_from_standstill_does_not_open_with_the_point_it_stands_on(firefox_binary):
    """After a move that stopped on (500, 300) and a pause, the click's stroke
    begins at its first real step: the page's next `mousemove` is not (500, 300)
    again."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4252, binary_path=firefox_binary, headless=True,
                             humanize=True) as browser:
        page = browser.new_context().new_page()
        page.set_content(PAGE)
        page.mouse.move(500, 300)
        # until the page has heard the move end on its point (a condition with a deadline, not 0.3 s): the click below starts from a pointer at rest
        assert wait_until(lambda: (page.evaluate("window.moves") or [None])[-1] == [500, 300], 30,
                          lambda: page.wait_for_timeout(50)), page.evaluate("window.moves")
        seen = len(page.evaluate("window.moves"))
        assert page.evaluate("window.moves")[-1] == [500, 300]
        page.mouse.click(400, 240)
        moves = page.evaluate("window.moves")
        # A stroke left the point it stood on: something before the landing, whatever its count.
        assert len(moves) >= seen + 2, moves[seen:]
        assert moves[seen] != [500, 300], "the stroke repeated the point it stood on"
