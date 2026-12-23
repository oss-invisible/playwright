"""The first mouse gesture after ``goto`` or ``go_back`` reaches the page the client went to, and not before that page painted.

The page that was left stays in the back/forward cache, and the browser keeps painting it until the new document's paint reaches the window. A point of the
screen goes to what is painted, so a gesture sent in that interval went to the old page's process and was lost: a click or a move raised
``did not handle mouse event within 5 s``, a wheel said nothing and no page heard it. A real user cannot click on what is not on the screen, so there is no
such loss to imitate. Juggler holds the first mouse or wheel gesture of each new document until the window has been composited without the previous one.

The pages must be able to enter the back/forward cache (no ``Cache-Control: no-store``, which the helper sends by default), or nothing is retained and the
test proves nothing. The page left has a frame of another site, as in the defect's measurement. Keys do not hit test and are here as the control.

A wheel holds its target for the 1.5 s of Firefox's wheel transaction, across a navigation too, so a second wheel sooner than that goes to the old target
with or without the fix; the rounds of the wheel are 2 s apart for that reason, and nothing else waits on time.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites, launch, new_page, wait_for

pytestmark = pytest.mark.e2e

#: Each loss is a matter of one paint: the old engine lost from a quarter to half of the rounds.
ROUNDS = 12
#: Longer than Firefox's wheel transaction (``mousewheel.transaction.timeout``, 1500 ms).
WHEEL_QUIET_MS = 2000
CACHEABLE = [("Cache-Control", "max-age=0")]

#: Every event the document hears, with its timeStamp. The list is emptied by ``pageshow``, so a document restored from the cache starts again.
RECORDER = """<script>window.__seen = [];
addEventListener('pageshow', () => { window.__seen = []; });
for (const type of ['mousemove', 'click', 'wheel', 'keydown'])
  addEventListener(type, e => window.__seen.push([type, e.timeStamp]), {capture: true, passive: true});</script>"""
PAGE = "<!doctype html><meta charset=utf-8>" + RECORDER + "<body style='margin:0;height:2000px'>text"
EVENTS = {"click": "click", "move": "mousemove", "wheel": "wheel", "key": "keydown"}


def _gesture(page, kind, x):
    if kind == "click":
        page.mouse.click(x, 400)
    elif kind == "move":
        page.mouse.move(x, 400)
    elif kind == "wheel":
        page.mouse.wheel(0, 100)
    else:
        page.keyboard.press("a")


def _heard(page, event):
    return [stamp for kind, stamp in page.evaluate("window.__seen") if kind == event]


@pytest.mark.parametrize("way", ["goto", "go_back"])
@pytest.mark.parametrize("kind", sorted(EVENTS))
def test_the_first_gesture_after_a_navigation_reaches_the_new_page(firefox_binary, kind, way):
    with Sites() as sites:
        framed = PAGE + "<iframe src='%s'></iframe>"
        sites.route("B", "/child", "<!doctype html>child", headers=CACHEABLE)
        sites.route("A", "/framed", lambda handler: framed % sites.url("B", "/child"), headers=CACHEABLE)
        sites.route("C", "/framed", lambda handler: framed % sites.url("B", "/child"), headers=CACHEABLE)
        sites.route("A", "/plain", PAGE, headers=CACHEABLE)
        sites.route("C", "/plain", PAGE, headers=CACHEABLE)
        lost = []
        with launch(firefox_binary) as browser:
            _, page = new_page(browser)
            for round_number in range(ROUNDS):
                if kind == "wheel":
                    page.wait_for_timeout(WHEEL_QUIET_MS)
                if way == "goto":
                    page.goto(sites.url("A", "/framed"), wait_until="load")
                    page.goto(sites.url("C", "/plain"), wait_until="load")
                else:
                    page.goto(sites.url("A", "/plain"), wait_until="load")
                    page.goto(sites.url("C", "/framed"), wait_until="load")
                    page.go_back(wait_until="load")
                _gesture(page, kind, 100 + (round_number % 7) * 20)

                if not wait_for(page, lambda: _heard(page, EVENTS[kind]), 2):
                    lost.append(round_number)
                    continue
                if way == "goto" and kind in ("click", "move"):
                    painted = page.evaluate("performance.getEntriesByName('first-contentful-paint').map(e => e.startTime)")
                    first = _heard(page, EVENTS[kind])[0]
                    assert painted and first >= painted[0], "round %d: the %s is stamped %r, before the first paint %r" % (round_number, kind, first, painted)
        assert not lost, "the new page did not hear the %s after %s in rounds %r of %d" % (kind, way, lost, ROUNDS)
