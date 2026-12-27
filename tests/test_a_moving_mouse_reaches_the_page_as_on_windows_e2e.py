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
import math
import statistics

import pytest
from _fission_frames import Sites, assert_other_process, launch, new_page, wait_for

pytestmark = pytest.mark.e2e

#: The step of the system timer of Windows, in ms.
TICK_MS = 15.625
#: A page reads a timeStamp rounded to 1 ms, with jitter, so it is near the grid and not on it. Retail Firefox 162 on Windows, 125 reports a
#: second, the three places below (run 52042103957): the distance from the grid that fits best has median 0.37-0.53 ms and 90th percentile
#: 0.92-1.38 ms. The engine that does not put the time of an input on the grid, in the same run: 3.4-3.9 and 6.5-7.2 ms.
GRID_MEDIAN_MS = 1.5
GRID_NINTH_DECILE_MS = 3.0
#: One ``pointermove`` a frame, but not without exception: under pointer lock retail had two in 1 frame of 136 (same run), and the engine that
#: does not wait for the refresh tick had two or more in 28 to 60 frames of 131 to 141. One frame in this many is allowed more than one.
FRAMES_FOR_ONE_EXCEPTION = 50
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


def _off_the_grid(stamps):
    """The distance of each stamp from the 15.625 ms grid whose phase fits them all best (the circular mean), sorted."""
    turns = [2 * math.pi * (stamp % TICK_MS) / TICK_MS for stamp in stamps]
    phase = math.atan2(sum(map(math.sin, turns)), sum(map(math.cos, turns))) * TICK_MS / (2 * math.pi)
    offs = [(stamp - phase) % TICK_MS for stamp in stamps]
    return sorted(min(rest, TICK_MS - rest) for rest in offs)


# wall_clock on the pointer lock case: Firefox on Windows confines the system cursor while a page holds the pointer lock (ClipCursor, and SetCursorPos back
# to the middle of the window) and there is one cursor for the whole session: beside other tests it took the cursor from theirs (run 52086118731).
@pytest.mark.parametrize("where", ["document", "frame-of-another-site", pytest.param("pointer-lock", marks=pytest.mark.wall_clock)])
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
    crowded = sum(count > 1 for count in per_frame.values())
    assert crowded <= len(per_frame) // FRAMES_FOR_ONE_EXCEPTION, "more than one pointermove in %d frames of %d" % (crowded, len(per_frame))
    assert max(len(move["points"]) for move in moves) >= 2, "no move holds more than one point: %d moves" % len(moves)
    assert seen["raw"] == len(points), "pointerrawupdate %d, points of the moves %d" % (seen["raw"], len(points))
    if where != "pointer-lock":
        assert all(move["points"][-1][:2] == move["at"] for move in moves)
        assert moves[-1]["at"] == list(TARGETS[-1])
    off = _off_the_grid([stamp for _x, _y, stamp in points])
    median, ninth_decile = statistics.median(off), off[len(off) * 9 // 10]
    assert median <= GRID_MEDIAN_MS and ninth_decile <= GRID_NINTH_DECILE_MS, (
        "timeStamps off the %s ms grid: median %.2f ms, 90th percentile %.2f ms, %d points" % (TICK_MS, median, ninth_decile, len(off)))
