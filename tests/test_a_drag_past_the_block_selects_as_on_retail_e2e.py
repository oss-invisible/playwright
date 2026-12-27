"""A selection dragged past the first or the last line of a block ends where it ends on retail Firefox for Windows.

WHAT A PAGE READS: ``getSelection()`` after the drag. Firefox takes the answer from ``browser.drag_out_of_frame_style`` (layout/generic/nsIFrame.cpp,
``GetSelectionClosestFrameForBlock``): with 1 a point above all the lines of a block selects to the start of the block and a point below them to its end; with 0, the
value of a build that has no such preference, which is the Windows one, it selects to the first or the last line at the horizontal position of the pointer. Only the
Linux build has the preference, with 1, so an engine built for Linux answered what no Firefox for Windows answers.

THE MEASURE, the same on each browser: three lines of 20 characters of a monospace font in a block with 80 px of padding above and below them. Each drag starts on line 2,
at one horizontal position and at a height of its own, and ends at one horizontal position: in the padding above the block's lines, on line 1, in the padding below them,
on line 3. The heights differ because a mouse of Windows counts two presses at one point within the double-click time as a double click, whose drag selects by word, and
the engine counts its presses the same way; the events Marionette sends to retail carry the count their caller gives them.

THE VERDICT. On a Windows leg ours reads what retail Firefox, driven by Marionette alone on the same page in the same run, reads for the four drags. On a Linux leg the
retail binary of the job is Mozilla's Linux build, which has the preference itself and is no reference here: ours alone is measured, and the rule of the Windows build
is checked inside it, a drag into the padding selects what a drag onto the nearest line at the same horizontal position selects.

RED ON THE OLD VALUE on the Linux leg: the drag above ends at offset 0 and the drag below at the end of the text.
"""
from __future__ import annotations

import sys
from typing import Any, Dict

import pytest
from _fission_frames import Sites
from _retail_record import ours_alone
from _retail_reference import Driver, run_retail_twin
from _stock_twin import BrokenControl
from _window_origin import DEADLINE_S, wait_for

# wall_clock: a reference browser has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

CASE = "1920x1080-dpr1.0"

LINES = ("abcdefghijklmnopqrst", "ABCDEFGHIJKLMNOPQRST", "uvwxyzabcdefghijklmn")
#: Where the second and the third line start in the one text node: each line is 20 characters and a newline.
LINE_2, LINE_3 = 21, 42

#: The block is at (40, 40), 80 px of padding, then three lines of 30 px: line 1 is y 120-150, line 2 is 150-180, line 3 is 180-210, the padding below ends at 290.
PAGE = """<!doctype html><meta charset=utf-8><title>drag past a block</title>
<style>html,body{margin:0;padding:0}
#b{position:absolute;left:40px;top:40px;width:400px;padding:80px 0;font:20px/30px "Courier New",monospace;white-space:pre}</style>
<body><div id=b>%s</div>
<script>window.ups = 0; addEventListener("mouseup", () => { window.ups++; });</script>""" % "\n".join(LINES)

#: x of every release: a quarter into the eighth character (Courier New advances 12 px at 20 px).
END_X = 127
#: x of every press: a quarter into the thirteenth character of line 2.
START_X = 187
#: name -> (y of the press, on line 2; y of the release). Each press is 6 px lower than the one before it, on line 2 and outside the rectangle of a double click.
DRAGS = {"above": (153, 80), "first": (159, 135), "below": (165, 250), "last": (171, 195)}

SELECTION = """(() => { const s = getSelection(); return {anchor: s.anchorOffset, focus: s.focusOffset,
    in_the_text: s.focusNode === document.getElementById("b").firstChild, text: s.toString()}; })()"""

#: The events of ``_retail_reference.SEND_JS`` with ``buttons``, which a move with the button held has.
RETAIL_EVENT_JS = """
const [type, x, y, buttons, clicks] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
const b = win.gBrowser.selectedBrowser.getBoundingClientRect();
win.focus();
win.synthesizeMouseEvent(type, b.left + x, b.top + y, {button: 0, buttons, clickCount: clicks, modifiers: 0, inputSource: 1}, {ignoreRootScrollFrame: false, isDOMEventSynthesized: true, isAsyncEnabled: true});
return JSON.stringify({ok: true});
"""

#: The points of a drag between its two ends.
STEPS = 5


def _drag(driver: Driver, start: tuple, end: tuple) -> None:
    path = [(start[0] + (end[0] - start[0]) * i / STEPS, start[1] + (end[1] - start[1]) * i / STEPS) for i in range(1, STEPS + 1)]
    if driver.kind == "ours":
        mouse = driver.page.mouse
        mouse.move(*start)
        mouse.down()
        for point in path:
            mouse.move(*point)
        mouse.up()
        return
    send = lambda kind, point, buttons, clicks: driver.chrome.script(RETAIL_EVENT_JS, (kind, point[0], point[1], buttons, clicks))  # noqa: E731
    send("mousemove", start, 0, 0)
    send("mousedown", start, 1, 1)
    for point in path:
        send("mousemove", point, 1, 0)
    send("mouseup", end, 0, 1)


def _drags(sites: Sites, driver: Driver) -> Dict[str, Any]:
    """What one browser reads after each of the four drags."""
    driver.goto(sites.url("A", "/page"))
    record: Dict[str, Any] = {"scales": driver.scales(), "drags": {}}
    for number, (name, (pressed, released)) in enumerate(DRAGS.items(), 1):
        driver.eval("(getSelection().removeAllRanges(), true)")
        _drag(driver, (START_X, pressed), (END_X, released))
        assert wait_for(driver, lambda number=number: driver.eval("window.ups") >= number, DEADLINE_S), "the release of the drag %r never reached the page (%s)" % (name, driver.kind)
        record["drags"][name] = driver.eval(SELECTION)
    return record


def _reads_a_drag_on_a_line(drags: Dict[str, Any]) -> bool:
    """Every drag starts on line 2 and ends in the text; a drag onto line 1 or 3 ends inside that line, so the start and the end of the block are other offsets."""
    started = all(LINE_2 <= read["anchor"] < LINE_3 and read["in_the_text"] for read in drags.values())
    return started and 0 < drags["first"]["focus"] < len(LINES[0]) and LINE_3 < drags["last"]["focus"] < LINE_3 + len(LINES[2])


def test_a_drag_past_the_block_selects_as_on_retail(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        if sys.platform == "win32":
            retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _drags(sites, driver), reads_focus=True)
        else:
            retail, ours = None, ours_alone(CASE, firefox_binary, lambda driver: _drags(sites, driver))

    if retail is not None and not _reads_a_drag_on_a_line(retail["drags"]):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the drags of retail do not select on the lines: %r" % retail["drags"])
    read = ours["drags"]
    assert _reads_a_drag_on_a_line(read), "the drags of ours do not select on the lines: %r" % read
    assert read["above"] == read["first"], "a drag above the lines does not end on the first line at the pointer: %r" % read
    assert read["below"] == read["last"], "a drag below the lines does not end on the last line at the pointer: %r" % read
    if retail is not None:
        assert read == retail["drags"], "ours and retail read other selections (retail, ours): %r %r" % (retail["drags"], read)
