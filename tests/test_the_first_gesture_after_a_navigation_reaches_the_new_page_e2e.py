"""The first mouse gesture after ``goto`` or ``go_back`` reaches the page the client went to, and not before that page painted.

The page that was left stays in the back/forward cache, and the browser keeps painting it until the new document's paint reaches the window. A point of the
screen goes to what is painted, so a gesture sent in that interval went to the old page's process and was lost: a click or a move raised
``did not handle mouse event within 5 s``, a wheel said nothing and no page heard it. A real user cannot click on what is not on the screen, so there is no
such loss to imitate. Juggler holds the first mouse or wheel gesture of each new document until the window has been composited without the previous one.

The pages must be able to enter the back/forward cache (no ``Cache-Control: no-store``, which the helper sends by default), or nothing is retained and the
test proves nothing. The page left has a frame of another site, as in the defect's measurement. Keys do not hit test and are here as the control.

A wheel holds its target for the 1.5 s of Firefox's wheel transaction, across a navigation too, so a second wheel sooner than that in the same window
goes to the old target with or without the fix. Each round of the wheel therefore has a window of its own, where no wheel went before.
"""
from __future__ import annotations

import asyncio
import contextlib
from functools import partial

import pytest
from _fission_frames import Sites, launch, new_page, wait_for
from _goback_evidence import goback_evidence

pytestmark = pytest.mark.e2e

#: Each loss is a matter of one paint: the old engine lost from a quarter to half of the rounds.
ROUNDS = 12
#: The stamp of an input is a time of the clock of the input messages of Windows, which steps every 15.625 ms, 15 or 16
#: whole milliseconds (retail Firefox on Windows, measured: runs 51601809454 and 51603796416): a gesture made after the
#: paint can be stamped up to one step before it.
INPUT_CLOCK_STEP_MS = 16.0
#: Rounds of the three pages driven together.
ROUNDS_TOGETHER = 20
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
    # A red walk over go_back says where the request stopped (tests/_goback_evidence.py).
    evidence = goback_evidence("goback-%s" % kind) if way == "go_back" else contextlib.nullcontext()
    with evidence, Sites() as sites:
        framed = PAGE + "<iframe src='%s'></iframe>"
        sites.route("B", "/child", "<!doctype html>child", headers=CACHEABLE)
        sites.route("A", "/framed", lambda handler: framed % sites.url("B", "/child"), headers=CACHEABLE)
        sites.route("C", "/framed", lambda handler: framed % sites.url("B", "/child"), headers=CACHEABLE)
        sites.route("A", "/plain", PAGE, headers=CACHEABLE)
        sites.route("C", "/plain", PAGE, headers=CACHEABLE)
        lost = []
        with launch(firefox_binary) as browser:
            context, page = new_page(browser)
            for round_number in range(ROUNDS):
                if kind == "wheel":
                    context.close()
                    context, page = new_page(browser)
                if way == "goto":
                    page.goto(sites.url("A", "/framed"), wait_until="load")
                    page.goto(sites.url("C", "/plain"), wait_until="load")
                else:
                    page.goto(sites.url("A", "/plain"), wait_until="load")
                    page.goto(sites.url("C", "/framed"), wait_until="load")
                    page.go_back(wait_until="load")
                _gesture(page, kind, 100 + (round_number % 7) * 20)

                if not wait_for(page, partial(_heard, page, EVENTS[kind]), 2):
                    lost.append(round_number)
                    continue
                if way == "goto" and kind in ("click", "move"):
                    painted = page.evaluate("performance.getEntriesByName('first-contentful-paint').map(e => e.startTime)")
                    first = _heard(page, EVENTS[kind])[0]
                    assert painted and first >= painted[0] - INPUT_CLOCK_STEP_MS, "round %d: the %s is stamped %r, before the first paint %r" % (round_number, kind, first, painted)
        assert not lost, "the new page did not hear the %s after %s in rounds %r of %d" % (kind, way, lost, ROUNDS)


def test_pages_driven_together_each_hear_their_first_click(firefox_binary):
    """The wait of the gesture is taken inside the chain that serializes the gestures of every page: three pages driven together, two of them tabs of one context,
    must each hear their first click, round after round."""
    with Sites() as sites:
        sites.route("B", "/child", "<!doctype html>child", headers=CACHEABLE)
        sites.route("A", "/framed", lambda handler: (PAGE + "<iframe src='%s'></iframe>") % sites.url("B", "/child"), headers=CACHEABLE)
        sites.route("C", "/plain", PAGE, headers=CACHEABLE)
        asyncio.run(_three_pages(firefox_binary, sites.url("A", "/framed"), sites.url("C", "/plain")))


async def _three_pages(binary, left, reached):
    from invisible_playwright.async_api import Error, InvisiblePlaywright

    async with InvisiblePlaywright(seed=42, binary_path=binary, headless=True, humanize=False) as browser:
        first, second = await browser.new_context(), await browser.new_context()
        pages = [await first.new_page(), await first.new_page(), await second.new_page()]
        lost = []

        async def drive(number, page, round_number):
            await page.goto(left, wait_until="load")
            await page.goto(reached, wait_until="load")
            try:
                await page.mouse.click(100 + (round_number % 7) * 20, 400)
                await page.wait_for_function("window.__seen.some(e => e[0] === 'click')", timeout=30000)
            except Error as error:
                lost.append((round_number, number, str(error).splitlines()[0]))

        for round_number in range(ROUNDS_TOGETHER):
            await asyncio.gather(*(drive(number, page, round_number) for number, page in enumerate(pages)))
        assert not lost, "clicks not heard, as (round, page, error): %r" % lost
