"""A drag inside a second window ends where it was let go, in the coordinates of that window.

A released engine mapped the end of a drag onto another window than the one that held the drag: `dragend` carried screen coordinates of the wrong
window. In Gecko the screen coordinates of an event are those of its window (`mozInnerScreenX + clientX`), so that is what each of them must be.
"""
from __future__ import annotations

import pytest

from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e

POPUP = """<!doctype html><title>popup</title>
<div id=from draggable=true style="position:absolute;left:20px;top:20px;width:60px;height:60px;background:#c00">from</div>
<div id=to style="position:absolute;left:200px;top:160px;width:120px;height:120px;background:#0c0">to</div>
<script>
window.seen = {};
const note = e => { seen[e.type] = [e.screenX, e.screenY, e.clientX, e.clientY, mozInnerScreenX, mozInnerScreenY]; };
from.addEventListener('dragstart', e => { e.dataTransfer.setData('text/plain', 'x'); note(e); });
from.addEventListener('dragend', note);
to.addEventListener('dragover', e => e.preventDefault());
to.addEventListener('drop', e => { e.preventDefault(); note(e); });
</script>"""


def test_the_events_of_a_drag_in_a_popup_are_those_of_the_popup(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4267, binary_path=firefox_binary, headless=True, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        page = browser.new_page()
        page.set_content("<button onclick=\"window.open('', '', 'left=420,top=300,width=600,height=500')\">open</button>")
        with page.expect_popup() as opened:
            page.click("button")
        popup = opened.value
        popup.set_content(POPUP)
        popup.drag_and_drop("#from", "#to")
        popup.wait_for_function("window.seen.dragend !== undefined")
        seen = popup.evaluate("window.seen")
        box = popup.locator("#to").bounding_box()
    assert set(seen) == {"dragstart", "drop", "dragend"}, seen
    for name, (sx, sy, cx, cy, ox, oy) in seen.items():
        assert abs(sx - (ox + cx)) <= 2 and abs(sy - (oy + cy)) <= 2, "%s: screen %r is not the window's %r plus the client point %r" % (
            name, (sx, sy), (ox, oy), (cx, cy))
    cx, cy = seen["dragend"][2:4]
    assert box["x"] <= cx <= box["x"] + box["width"] and box["y"] <= cy <= box["y"] + box["height"], "dragend at %r, outside the target %r" % ((cx, cy), box)
