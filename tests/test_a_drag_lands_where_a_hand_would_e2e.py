"""In a real browser, the page reads where a `drag_and_drop` presses and where it releases.

The offsets are read from the events themselves, against the box of the element at that moment: exact when the caller
names them (`source_position`, `target_position`), off the centre when the hand chooses, and in the element's new box
when the page moves it after the press, as in a list that reorders itself.
"""
from __future__ import annotations

import pytest

PAGE = """<!doctype html><html><body style="margin:0;height:600px">
<div id="a" style="position:absolute;left:40px;top:40px;width:200px;height:120px;background:#aaa"></div>
<div id="b" style="position:absolute;left:400px;top:300px;width:200px;height:120px;background:#ccc"></div>
<script>
window.log = [];
for (const t of ['mousedown', 'mousemove', 'mouseup'])
    document.addEventListener(t, e => {
        const r = e.target.getBoundingClientRect();
        window.log.push([t, e.target.id, e.clientX - r.left, e.clientY - r.top]);
    });
window.moveOnPress = () => document.addEventListener('mousedown', () => {
    b.style.left = '100px';
    b.style.top = '420px';
});
</script></body></html>"""


def _ends(page):
    log = page.evaluate("window.log")
    return [entry[1:] for entry in log if entry[0] != "mousemove"]


@pytest.fixture(params=[True, False], ids=["humanized", "plain"])
def session(request, firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4261, binary_path=firefox_binary, headless=True,
                             humanize=request.param) as browser:
        page = browser.new_context().new_page()
        page.set_content(PAGE)
        yield page, request.param


@pytest.mark.e2e
def test_the_two_ends_without_positions(session):
    page, humanized = session
    page.drag_and_drop("#a", "#b")
    (a, ax, ay), (b, bx, by) = _ends(page)
    assert (a, b) == ("a", "b")
    for x, y in ((ax, ay), (bx, by)):
        assert 0 <= x < 200 and 0 <= y < 120
        assert ((x, y) != (100, 60)) is humanized, (x, y)


@pytest.mark.e2e
def test_the_caller_s_positions_are_exact(session):
    page, _ = session
    page.drag_and_drop("#a", "#b", source_position={"x": 7, "y": 9}, target_position={"x": 161, "y": 93})
    assert _ends(page) == [["a", 7, 9], ["b", 161, 93]]


@pytest.mark.e2e
def test_a_target_that_moved_after_the_press_gets_the_offset_in_its_new_box(session):
    page, _ = session
    page.evaluate("window.moveOnPress()")
    page.drag_and_drop("#a", "#b", target_position={"x": 161, "y": 93})
    assert _ends(page)[-1] == ["b", 161, 93]


def _off_centre(page, humanized):
    (a, ax, ay), (b, bx, by) = _ends(page)
    assert (a, b) == ("a", "b")
    for x, y in ((ax, ay), (bx, by)):
        assert 0 <= x < 200 and 0 <= y < 120
        assert ((x, y) != (100, 60)) is humanized, (x, y)


@pytest.mark.e2e
def test_ends_that_appear_after_the_call_are_not_taken_at_their_centre(session):
    page, humanized = session
    # The source comes some frames after the call, the target only once the button is down: neither is there when the call starts.
    page.evaluate("""() => {
        a.style.display = b.style.display = 'none';
        let frames = 0;
        const show = () => { if (++frames < 20) requestAnimationFrame(show); else a.style.display = 'block'; };
        requestAnimationFrame(show);
        document.addEventListener('mousedown', () => { b.style.display = 'block'; });
    }""")
    page.drag_and_drop("#a", "#b")
    _off_centre(page, humanized)


@pytest.mark.e2e
def test_a_target_in_a_panel_that_must_scroll_is_not_taken_at_its_centre(session):
    page, humanized = session
    page.evaluate("""() => {
        const panel = document.createElement('div');
        panel.style.cssText = 'position:absolute;left:400px;top:200px;width:220px;height:200px;overflow:auto';
        const tall = document.createElement('div');
        tall.style.cssText = 'position:relative;height:1500px';
        b.style.left = '0px';
        b.style.top = '900px';
        tall.append(b);
        panel.append(tall);
        document.body.append(panel);
    }""")
    page.drag_and_drop("#a", "#b")
    _off_centre(page, humanized)


@pytest.mark.e2e
def test_a_trial_neither_moves_nor_presses(session):
    page, _ = session
    page.drag_and_drop("#a", "#b", trial=True, source_position={"x": 7, "y": 9})
    assert page.evaluate("window.log") == []
