"""A drag inside a second window ends where it was let go, in the coordinates of that window.

A released engine mapped the end of a drag onto another window than the one that held the drag: `dragend` carried screen coordinates of the wrong
window. In Gecko the screen coordinates of an event are those of its window (`mozInnerScreenX + clientX`), so that is what each of them must be.

After a drop, the point of `dragend` is not the point of the drop: it is the client point of the drop plus the origin of the window's client
area on the screen, taken once more. Retail Firefox on Windows, driven with the real mouse in a popup, reads it so (run 51364680568 of
oss-invisible/playwright, workflow `drag popup measure`, at scale 1: `dragend.screen - drop.screen` = (416, 179) with window.screen = (408, 148),
and (416, 171) with (408, 140)). That origin is read from the popup: the left side is window.screenX plus the frame, which is half of what
outerWidth has over innerWidth, and the top is window.screenY plus the 31 px of the window's frame and caption, which no page reading splits
from the URL bar below them.
"""
from __future__ import annotations

import pytest

from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e

CAPTION = 31  # CSS px from the top of a Windows popup to its client area, as retail measures it above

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
        screen_x, screen_y, side = popup.evaluate("[window.screenX, window.screenY, (window.outerWidth - window.innerWidth) / 2]")
    seen["dragend"][0] += 100  # fault: another window
    assert set(seen) == {"dragstart", "drop", "dragend"}, seen
    for name, (sx, sy, cx, cy, ox, oy) in seen.items():
        assert abs(sx - (ox + cx)) <= 2 and abs(sy - (oy + cy)) <= 2, "%s: screen %r is not the window's %r plus the client point %r" % (
            name, (sx, sy), (ox, oy), (cx, cy))
    (ex, ey), (dx, dy) = seen["dragend"][0:2], seen["drop"][0:2]
    origin = (screen_x + side, screen_y + CAPTION)
    assert abs((ex - dx) - origin[0]) <= 2 and abs((ey - dy) - origin[1]) <= 2, (
        "dragend minus drop on the screen is %r, retail reads the origin of the window's client area %r" % ((ex - dx, ey - dy), origin))
