"""In a real browser, a click on an element the page has to be scrolled to, or that comes late, reaches the page the way a click on an element in view does: a path
of `pointermove`, then the press off the centre of the box (oss-invisible/playwright#764).

The page is asked: it keeps every `pointermove` before the press with the scroll it was read at, and the point of the press. Before the fix such a click was ONE
`pointermove` onto the exact centre. The order asked is a hand's: the element is there, the page scrolls, the hand goes, presses; so no `pointermove` is read at
a scroll other than the one the press is read at. The unit test (`test_pointer_server`) holds what the engine is sent; this holds what the page hears.

The points are read with `getCoalescedEvents()`, each with its own `timeStamp`: Firefox fuses the moves of one refresh into one `pointermove`, so on a slow frame
two events as dispatched are one step twice as long, and the step judged would be the machine's. `getCoalescedEvents` is only in a secure context, hence the
`https` document.
"""
from __future__ import annotations

import math
import re
import time

import pytest

#: Each case's button, 200x80 at this place of its document.
LEFT, TOP, WIDTH, HEIGHT = 300, 200, 200, 80
BELOW_THE_FOLD = 3000
SEEDS = (4261, 7, 991)

RECORD = """<script>
window.moves = []; window.down = null; window.clicks = 0; window.ups = 0;
document.addEventListener('pointermove', e => { if (window.down === null)
    for (const c of e.getCoalescedEvents()) window.moves.push([c.clientX, c.clientY, window.scrollY, c.timeStamp]); }, true);
document.addEventListener('pointerdown', e => { if (window.down === null) window.down = [e.clientX, e.clientY, window.scrollY]; }, true);
document.addEventListener('pointerup', () => window.ups++, true);
document.addEventListener('click', e => { if (e.target.id === 'b') window.clicks++; }, true);
</script>"""


def _button(top, ident="b"):
    return '<button id="%s" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:%dpx">%s</button>' % (ident, LEFT, top, WIDTH, HEIGHT, ident)


def _document(body):
    return '<!doctype html><html><body style="margin:0;height:%dpx">%s%s</body></html>' % (BELOW_THE_FOLD + 1000, body, RECORD)


IN_VIEW = _document(_button(TOP))
BELOW = _document(_button(BELOW_THE_FOLD))
LATE = _document("<script>setTimeout(() => document.body.insertAdjacentHTML('beforeend', `%s`), 700)</script>" % _button(TOP))
FRAMED = _document('<iframe id="f" style="position:absolute;left:0;top:0;width:900px;height:500px;border:0" srcdoc=\'%s\'></iframe>'
                   % _document(_button(TOP)).replace("&", "&amp;").replace("'", "&#39;"))
CASES = {"in view": IN_VIEW, "below the fold": BELOW, "late": LATE, "in a frame": FRAMED}


#: Secure, so that `getCoalescedEvents` is there; answered by the route, never by a network.
URL = "https://walk.test/"


def _load(page, document):
    page.route(URL, lambda route: route.fulfill(content_type="text/html", body=document))
    page.goto(URL, wait_until="load")


def _clicked(browser, case):
    """The page's record after one `click` on the case's button."""
    page = browser.new_context().new_page()
    _load(page, CASES[case])
    if case == "in a frame":
        page.frame_locator("#f").locator("#b").click()
        frame = page.frames[1]
    else:
        page.click("#b")
        frame = page
    seen = frame.evaluate("({moves: window.moves, down: window.down, clicks: window.clicks})")
    page.context.close()
    return seen


def _walked(seen, what):
    assert seen["clicks"] == 1, "%s: the button was not clicked: %r" % (what, seen)
    moves, down = seen["moves"], seen["down"]
    assert len(moves) > 3, "%s: the page read %d pointermove before the press (a jump, not a walk): %r" % (what, len(moves), seen)
    steps = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(moves, moves[1:])]
    # One step of the PLAN is the generator's peak speed times the interval between two samples: up to about 180 px on the journeys here. The pacer may merge one
    # overslept sample into the next (`_pacing.Pacer`, reach: twice the plan's largest step), so a merged step can cross this bound on a loaded machine: a red here
    # comes from the sending, either that merge (about twice the interval between the two timeStamps) or a defect.
    assert max(steps) < 250, "%s: the path has one step of %.0f px: %r" % (what, max(steps), moves)
    assert {m[2] for m in moves} == {down[2]}, "%s: a pointermove was read before the page had scrolled to the element: %r" % (what, seen)


@pytest.mark.e2e
def test_a_click_walks_and_lands_off_the_centre_whether_it_scrolls_waits_or_is_in_a_frame(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    pressed = {case: [] for case in CASES}
    for seed in SEEDS:
        with InvisiblePlaywright(seed=seed, binary_path=firefox_binary, headless=True, humanize=True) as browser:
            for case in CASES:
                seen = _clicked(browser, case)
                _walked(seen, "%s, seed %d" % (case, seed))
                x, y, scrolled = seen["down"]
                top = BELOW_THE_FOLD if case == "below the fold" else TOP
                pressed[case].append((x - (LEFT + WIDTH / 2), y + scrolled - (top + HEIGHT / 2)))
    for case, offsets in pressed.items():
        assert any(math.hypot(*o) > 1.0 for o in offsets), "%s: every seed pressed the exact centre: %r" % (case, offsets)


@pytest.mark.e2e
def test_a_drag_below_the_fold_walks_to_its_source(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    document = _document(_button(BELOW_THE_FOLD, "a") + _button(BELOW_THE_FOLD + 200, "b"))
    with InvisiblePlaywright(seed=SEEDS[0], binary_path=firefox_binary, headless=True, humanize=True) as browser:
        page = browser.new_context().new_page()
        _load(page, document)
        page.drag_and_drop("#a", "#b")
        seen = page.evaluate("({moves: window.moves, down: window.down, ups: window.ups})")
    assert seen["ups"] == 1 and len(seen["moves"]) > 3, seen
    assert {m[2] for m in seen["moves"]} == {seen["down"][2]}, seen


@pytest.mark.e2e
def test_an_element_that_never_comes_fails_in_the_callers_time_with_the_actions_own_error(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    said = {}
    for humanize in (True, False):
        with InvisiblePlaywright(seed=SEEDS[0], binary_path=firefox_binary, headless=True, humanize=humanize) as browser:
            page = browser.new_context().new_page()
            _load(page, IN_VIEW)
            began = time.monotonic()
            with pytest.raises(Exception) as failed:
                page.click("#nothing", timeout=2000)
            took = time.monotonic() - began
            first = str(failed.value).split("\n")[0]
            assert took >= 1.9 and " in 2s " in first, "humanize=%r: %.2f s, %r" % (humanize, took, first)
            #: How many times the element was looked for in those 2 s is the machine's.
            said[humanize] = re.sub(r"\d+ attempts", "N attempts", first)
            assert page.evaluate("window.moves.length") == 0
    assert said[True] == said[False], said
