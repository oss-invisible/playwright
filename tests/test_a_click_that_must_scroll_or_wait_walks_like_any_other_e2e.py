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


#: `event.timeStamp` is clamped to 1000 us and jittered one step forward (Firefox `StaticPrefList.yaml`,
#: `privacy.resistFingerprinting.reduceTimerPrecision.microseconds` and `.jitter`): a difference of two is off by less than 2 ms.
TIMESTAMP_SLACK_MS = 2.0
#: Each of two points read is within a pixel of the planned one.
PIXEL_SLACK = 2.0


def _record_plans(monkeypatch):
    """The plans the hand hands to the core, as they are: `(origin, [(t_ms, x, y), ...])` for each walk."""
    from invisible_core.juggler.actions import Actions

    plans, walk = [], Actions.walk

    def recorded(self, events, **kw):
        evs = list(events)
        plans.append((kw.get("origin") or self.position, [(e.t_ms, e.x, e.y) for e in evs]))
        return walk(self, evs, **kw)

    monkeypatch.setattr(Actions, "walk", recorded)
    return plans


def _clicked(browser, case, plans):
    """The page's record after one `click` on the case's button, and the plans of that click."""
    page = browser.new_context().new_page()
    _load(page, CASES[case])
    del plans[:]
    if case == "in a frame":
        page.frame_locator("#f").locator("#b").click()
        frame = page.frames[1]
    else:
        page.click("#b")
        frame = page
    seen = frame.evaluate("({moves: window.moves, down: window.down, clicks: window.clicks})")
    #: The points outside the frame, which its document does not hear (the frame is at the origin: same coordinates).
    seen["outside"] = page.evaluate("window.moves") if case == "in a frame" else []
    seen["plans"] = list(plans)
    page.context.close()
    return seen


def _planned_times(moves, plans):
    """For each point read, `(index, t_ms)` of the planned point it is, on one clock over the walks of the click, or None.

    Taken in order: a read point never takes a planned one at or before one already taken."""
    points, clock = [], 0.0
    for origin, evs in plans:
        own = [(0.0, origin[0], origin[1])] + evs
        points += [(clock + t, x, y) for t, x, y in own]
        clock += own[-1][0]
    found, at = [], 0
    for m in moves:
        hit = next((i for i in range(at, len(points)) if math.hypot(points[i][1] - m[0], points[i][2] - m[1]) <= PIXEL_SLACK), None)
        found.append(None if hit is None else (hit, points[hit][0]))
        if hit is not None:
            at = hit + 1
    return found


def _at_the_speed_of_the_plan(moves, plans, what, sent_late):
    """No two points read are further apart than the plan's peak speed carries in the time between their `timeStamp`s.

    The engine gives each event of a stroke the birth its plan has, however late it is sent (`juggler/StrokeBirth.js`), and a sample
    the pacer drops adds its distance and its time to the next: a slow machine stretches times and steps together, a jump does not.

    `sent_late` (an engine before firefox-79): the birth crosses to the window as a latency counted back from the instant of the send,
    so a machine that pauses between the two moves a `timeStamp` later and the next one comes closer than planned. There, two points read
    that are two CONSECUTIVE points of the plan get the longer of the time read and the time planned between them; every other pair,
    and every pair from firefox-79 on, gets the time read. Accepted while it is no regression from firefox-77, closed by firefox-79,
    whose engine carries the birth itself. The hand that the plan models is held here; no retail session is driven.
    stock-test: tests/test_a_click_that_must_scroll_or_wait_walks_like_any_other_e2e.py::test_a_click_walks_and_lands_off_the_centre_whether_it_scrolls_waits_or_is_in_a_frame"""
    speeds = []
    for origin, evs in plans:
        points = [(0.0, origin[0], origin[1])] + evs
        speeds += [math.hypot(b[1] - a[1], b[2] - a[2]) / (b[0] - a[0]) for a, b in zip(points, points[1:]) if b[0] > a[0]]
    peak = max(speeds)
    found = _planned_times(moves, plans) if sent_late else [None] * len(moves)
    for a, b, here, there in zip(moves, moves[1:], found, found[1:]):
        step, ms = math.hypot(b[0] - a[0], b[1] - a[1]), b[3] - a[3]
        carried = ms
        if here and there and there[0] == here[0] + 1:
            carried = max(ms, there[1] - here[1])
        assert step <= peak * (carried + TIMESTAMP_SLACK_MS) + PIXEL_SLACK, (
            "%s: %.0f px in %.1f ms (%.1f ms carried), the plan's peak is %.1f px/ms: %r" % (what, step, ms, carried, peak, moves))


def _the_speed_judge_bites():
    """On a plan of three steps of 20 px in 10 ms: a late send is let through only between consecutive planned points and only before
    firefox-79; two planned steps read as one in the time of one are red either way."""
    plans = [((0.0, 0.0), [(10.0, 20.0, 0.0), (20.0, 40.0, 0.0), (30.0, 60.0, 0.0)])]
    squeezed = [[0, 0, 0, 0.0], [20, 0, 0, 10.0], [40, 0, 0, 10.0]]
    _at_the_speed_of_the_plan(squeezed, plans, "the control", sent_late=True)
    with pytest.raises(AssertionError):
        _at_the_speed_of_the_plan(squeezed, plans, "the control", sent_late=False)
    for sent_late in (True, False):
        with pytest.raises(AssertionError):
            _at_the_speed_of_the_plan([[0, 0, 0, 0.0], [20, 0, 0, 10.0], [60, 0, 0, 15.0]], plans, "the control", sent_late=sent_late)


def _reach(plans):
    """The longest step the pacer can send: twice a plan's largest step, or its first point from where the pointer stands."""
    reaches = []
    for origin, evs in plans:
        step = max((math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(evs, evs[1:])), default=0.0)
        reaches.append(max(2.0 * step, math.hypot(evs[0][1] - origin[0], evs[0][2] - origin[1]) if evs else 0.0))
    return max(reaches)


def _no_step_beyond_the_reach(moves, plans, what):
    """Whatever time passed: a merge stays within the pacer's reach, so a longer step is a jump, even one stamped at the plan's pace."""
    reach = _reach(plans)
    for a, b in zip(moves, moves[1:]):
        step = math.hypot(b[0] - a[0], b[1] - a[1])
        assert step <= reach + PIXEL_SLACK, "%s: one step of %.0f px, the pacer's reach is %.0f: %r" % (what, step, reach, moves)


def _every_planned_point_is_near_one_read(read, plans, what):
    """The page read the points of the plan but those the pacer merged: it drops one only while the next lies within its reach,
    twice the plan's largest step, of the last one sent (`invisible_core.juggler._pacing.Pacer`)."""
    for origin, evs in plans:
        reach = 2.0 * max((math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(evs, evs[1:])), default=0.0)
        heard = [(m[0], m[1]) for m in read] + [tuple(origin)]
        for _, x, y in evs:
            near = min(math.hypot(x - q[0], y - q[1]) for q in heard)
            assert near <= reach + PIXEL_SLACK, (
                "%s: the planned point (%.0f, %.0f) is %.0f px from any point read, the pacer's reach is %.0f: %r" % (what, x, y, near, reach, read))


def _walked(seen, what, sent_late):
    assert seen["clicks"] == 1, "%s: the button was not clicked: %r" % (what, seen)
    moves, down, plans = seen["moves"], seen["down"], seen["plans"]
    assert len(moves) > 3, "%s: the page read %d pointermove before the press (a jump, not a walk): %r" % (what, len(moves), seen)
    assert any(evs for _, evs in plans), "%s: the click walked no plan: %r" % (what, plans)
    _at_the_speed_of_the_plan(moves, plans, what, sent_late)
    _every_planned_point_is_near_one_read(moves + seen["outside"], plans, what)
    _no_step_beyond_the_reach(moves, plans, what)
    #: The judgements are red on a jump: one point 296 px further 8 ms after the last, and one past the reach however late.
    last = moves[-1]
    with pytest.raises(AssertionError):
        _at_the_speed_of_the_plan(moves + [[last[0] + 296, last[1], last[2], last[3] + 8.0]], plans, what, sent_late)
    with pytest.raises(AssertionError):
        _no_step_beyond_the_reach(moves + [[last[0] + _reach(plans) + 50, last[1], last[2], last[3] + 1000.0]], plans, what)
    assert {m[2] for m in moves} == {down[2]}, "%s: a pointermove was read before the page had scrolled to the element: %r" % (what, seen)


@pytest.mark.e2e
def test_a_click_walks_and_lands_off_the_centre_whether_it_scrolls_waits_or_is_in_a_frame(firefox_binary, monkeypatch, engine_reaches):
    from invisible_playwright import InvisiblePlaywright

    _the_speed_judge_bites()
    sent_late = not engine_reaches("firefox-79")
    plans = _record_plans(monkeypatch)
    pressed = {case: [] for case in CASES}
    for seed in SEEDS:
        with InvisiblePlaywright(seed=seed, binary_path=firefox_binary, headless=True, humanize=True) as browser:
            for case in CASES:
                seen = _clicked(browser, case, plans)
                _walked(seen, "%s, seed %d" % (case, seed), sent_late)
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
