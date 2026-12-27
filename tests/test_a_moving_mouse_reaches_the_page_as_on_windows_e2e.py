"""A moving mouse reaches a page as a mouse on Windows does: one ``pointermove`` a frame, with every point it is made of.

Firefox hands the moves that arrive between two refreshes to the page as ONE ``pointermove``, at the next refresh tick. The points it is made of are in
``getCoalescedEvents()``, and a page that listens for ``pointerrawupdate`` hears each of them as it arrives. The ``timeStamp`` of an input event is the
time of the Windows message it came from, which moves in steps of the system timer, 15.625 ms. Retail Firefox on Windows with a real mouse does all
three (a mouse that reports 125 times a second gives two points to most moves at 60 frames a second).

The hand is the one of the client (``humanize=True``), in the three places a page can listen from: a document, a frame of another site, a document that
holds the pointer lock.
"""
from __future__ import annotations

import collections

import pytest
from _fission_frames import Sites, assert_other_process, launch, new_page, wait_for

pytestmark = pytest.mark.e2e

#: The step of the system timer of Windows, in ms.
TICK_MS = 15.625
#: A timeStamp is an instant of the timer read to the millisecond: two of them are a whole number of steps apart within this.
GRID_SLACK_MS = 1.5
#: Where the hand goes, one walk after the other, from the point it rests on.
REST = (100, 100)
TARGETS = [(620, 420), (140, 380), (560, 120), (320, 300)]

#: Every move the document hears, with the frame it was heard in, counted by the frames the page draws.
RECORDER = """<!doctype html><meta charset=utf-8><body style="margin:0;height:100vh">
<script>
window.drawn = 0;
(function tick() { window.drawn++; requestAnimationFrame(tick); })();
window.moves = [];
window.raw = 0;
addEventListener('pointerrawupdate', () => window.raw++);
addEventListener('pointermove', e => window.moves.push({
  frame: window.drawn, type: e.pointerType, at: [e.clientX, e.clientY],
  points: e.getCoalescedEvents().map(p => [p.clientX, p.clientY, p.timeStamp])}));
addEventListener('click', () => document.body.requestPointerLock && window.lockOnClick && document.body.requestPointerLock());
</script></body>"""

TOP = ("<!doctype html><meta charset=utf-8><body style='margin:0'>"
       "<iframe src='%s' style='position:fixed;left:0;top:0;width:100%%;height:100%%;border:0'></iframe>")

TWO_FRAMES = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"


def _heard(page, document):
    """The moves of the walks to TARGETS, after the pointer rests on REST."""
    page.mouse.move(*REST)
    document.evaluate(TWO_FRAMES)
    document.evaluate("() => { window.moves = []; window.raw = 0; }")
    for target in TARGETS:
        page.mouse.move(*target)
    document.evaluate(TWO_FRAMES)
    return document.evaluate("({moves: window.moves, raw: window.raw})")


@pytest.mark.parametrize("where", ["document", "frame-of-another-site", "pointer-lock"])
def test_a_moving_mouse_reaches_the_page_once_a_frame_with_all_its_points(firefox_binary, where):
    with Sites() as sites:
        sites.route("A", "/document", RECORDER)
        sites.route("B", "/frame", RECORDER)
        sites.route("A", "/top", lambda handler: TOP % sites.url("B", "/frame"))
        with launch(firefox_binary, humanize=True) as browser:
            _context, page = new_page(browser)
            if where == "frame-of-another-site":
                page.goto(sites.url("A", "/top"), wait_until="load")
                assert wait_for(page, lambda: len(page.frames) == 2)
                document = page.frames[1]
                document.wait_for_load_state("load")
                assert_other_process(page.main_frame, document)
            else:
                page.goto(sites.url("A", "/document"), wait_until="load")
                document = page.main_frame
                if where == "pointer-lock":
                    document.evaluate("window.lockOnClick = true")
                    page.mouse.click(*REST)
                    assert wait_for(page, lambda: page.evaluate("document.pointerLockElement === document.body")), "no pointer lock"
            seen = _heard(page, document)

    moves = seen["moves"]
    points = [point for move in moves for point in move["points"]]
    assert len(moves) > len(TARGETS), "the hand walked: %d pointermove" % len(moves)
    assert {move["type"] for move in moves} == {"mouse"}
    per_frame = collections.Counter(move["frame"] for move in moves)
    assert max(per_frame.values()) == 1, "pointermove in one frame: %s" % sorted(per_frame.values(), reverse=True)[:5]
    assert max(len(move["points"]) for move in moves) >= 2, "no move holds more than one point: %d moves" % len(moves)
    assert seen["raw"] == len(points), "pointerrawupdate %d, points of the moves %d" % (seen["raw"], len(points))
    if where != "pointer-lock":
        assert all(move["points"][-1][:2] == move["at"] for move in moves)
        assert moves[-1]["at"] == list(TARGETS[-1])
    off = [(stamp - points[0][2]) % TICK_MS for _x, _y, stamp in points]
    off = [min(rest, TICK_MS - rest) for rest in off]
    assert max(off) <= GRID_SLACK_MS, "timeStamps off the %s ms grid by up to %.2f ms over %d points" % (TICK_MS, max(off), len(off))
