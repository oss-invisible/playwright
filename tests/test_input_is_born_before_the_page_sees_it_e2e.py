"""A page's handler runs after its input event was born, as with a real
keyboard and mouse ([B299]).

A handler can read by how much: `event.timeStamp` against its own
`performance.now()`. Measured on retail Windows Firefox 151 with a real
keyboard and mouse: 3 to 18 ms below. Until firefox-45 ours were born at
their dispatch and the two were equal, and a tracker that keeps only events
from the past (`isTrusted && !repeat && 0 < timeStamp && timeStamp < now`)
dropped 25 keys of 30 and some of the mouse moves: measured 5 keydown of 15
kept on the Windows build, 1 of 15 on the Linux one. The wheel stayed born at
its dispatch on firefox-45 ([B301]): 10 of 20 kept, 0 to 2 ms below, where a
real wheel on retail Windows Firefox is 6 to 14 ms below.
"""
from __future__ import annotations

import statistics

import pytest
from _input_clock import STEP_MS

pytestmark = pytest.mark.e2e

#: How old an input event is when the page's handler reads it: the delivery latency the core declares
#: (invisible_core.juggler._behaviour.InputLatency), plus up to one step of the clock of its stamp (``_input_clock``, STEP_MS). One handled
#: without delay is within the second of these, plus that step, to the precision of the page's timer. The step is larger than the first, so
#: the median of a stream no longer tells an event born at its dispatch: the test of the far latency below does.
AGE_MIN_MS, AGE_MAX_MS = 2.0, 30.0
TIMER_PRECISION_MS = 1.0

PAGE = """<!doctype html><body style="margin:40px"><input id=q style="width:300px">
<script>
window.L = [];
for (const t of ['keydown', 'keyup', 'mousemove', 'wheel', 'compositionstart', 'compositionend']) document.addEventListener(t, e => {
  const now = performance.now();
  L.push([t, e.timeStamp - now,
          e.isTrusted && !e.repeat && 0 < e.timeStamp && e.timeStamp < now]);
}, {capture: true, passive: true});
</script>"""


@pytest.mark.wall_clock
def test_every_key_and_move_is_born_before_its_handler_runs(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary,
                             headless=True) as browser:
        page = browser.new_page()
        page.set_content(PAGE)
        page.click("#q")
        page.keyboard.type("scarpe da corsa", delay=120)
        # inserted text is committed as a composition: its events are born as keys are
        for _ in range(10):
            page.keyboard.insert_text("ab")
            page.wait_for_timeout(100)
        for i in range(20):
            page.mouse.move(100 + i * 7, 150 + i * 3)
        for _ in range(10):
            page.mouse.wheel(0, 100)
            page.wait_for_timeout(100)
        log = page.evaluate("window.L")
    for kind in ("keydown", "keyup", "mousemove", "wheel", "compositionstart", "compositionend"):
        rows = [r for r in log if r[0] == kind]
        assert rows, kind
        kept = [r for r in rows if r[2]]
        assert len(kept) == len(rows), (kind, rows)
        # EVERY event is born before its handler runs: the sign of its age, for each key and each move. An order, not a duration,
        # so no load of the machine can turn it: a handler that runs late only makes the age more negative.
        ages = [r[1] for r in rows]
        assert all(age < 0.0 for age in ages), (kind, rows)
        # The TYPICAL event (the median of the stream) is at least the lower age old (the page's timer has a precision of 1 ms).
        # The load of the machine can only move this median away from zero, never towards it.
        assert statistics.median(ages) <= -(AGE_MIN_MS - TIMER_PRECISION_MS), (kind, statistics.median(ages), rows)
        # Not born further in the past than declared: AT LEAST ONE event of the stream is within the upper age.
        # A late handler adds its delay to the age of its event (a loaded machine has a median delay above zero), so neither a
        # bound on each event nor one on the median is the product's; one event handled without delay proves the birth is not
        # backdated beyond the declared latency, and the load would have to delay every handler of the run to turn it red.
        youngest = max(ages)
        assert youngest >= -(AGE_MAX_MS + TIMER_PRECISION_MS + STEP_MS), (kind, youngest, rows)


#: A latency no dispatch or load of the machine can be mistaken for: the age of an event born with it is this much, whatever the machine does.
FAR_LATENCY_MS = 2000.0

FAR_PAGE = """<!doctype html><body><input id=q>
<script>
window.L = [];
for (const t of ['mousedown', 'mouseup', 'wheel', 'keydown', 'keyup', 'mousemove', 'compositionstart', 'compositionend']) document.addEventListener(t, e => {
  L.push([t, e.timeStamp - performance.now()]);
}, {capture: true, passive: true});
</script>"""


def test_a_press_a_release_and_a_wheel_are_born_the_latency_the_client_declares_before_the_page_sees_them(firefox_binary, monkeypatch):
    """The latency the client sends with an event is the age of that event in the page: the engine takes it where Mozilla's synthesizers
    hand the event over (the mouse's and the wheel's), and without it the event is born at its dispatch."""
    from invisible_core.juggler._behaviour import InputLatency
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setattr(InputLatency, "draw", lambda self, nonce: FAR_LATENCY_MS)
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary,
                             headless=True) as browser:
        page = browser.new_page()
        page.set_content(FAR_PAGE)
        # older than the latency, so a birth in the past is still after the document's start and the time stamp stays above zero
        page.wait_for_function("age => performance.now() > age", arg=FAR_LATENCY_MS + 500)
        page.mouse.down()
        page.mouse.up()
        page.mouse.wheel(0, 100)
        page.wait_for_function("() => L.some(r => r[0] === 'wheel')")
        log = page.evaluate("window.L")
    for kind in ("mousedown", "mouseup", "wheel"):
        ages = [r[1] for r in log if r[0] == kind]
        assert ages, (kind, log)
        # half of the latency: the page reads the age after the event was born, so a slow machine only makes it older
        assert all(age <= -FAR_LATENCY_MS / 2 for age in ages), (kind, ages, log)


def test_a_key_a_move_and_an_inserted_text_are_born_the_latency_the_client_declares_before_the_page_sees_them(
        firefox_binary, monkeypatch, engine_reaches):
    """The same for the keys, the moves and the composition of an inserted text. The latency of the product is shorter than the step of the clock of
    the stamps (``_input_clock``), so no age under it says whether an event was born at its dispatch; a latency of FAR_LATENCY_MS does: born at its
    dispatch, an event is within one step of age."""
    from invisible_core.juggler._behaviour import InputLatency
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setattr(InputLatency, "draw", lambda self, nonce: FAR_LATENCY_MS)
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary,
                             headless=True) as browser:
        page = browser.new_page()
        page.set_content(FAR_PAGE)
        page.focus("#q")
        page.wait_for_function("age => performance.now() > age", arg=FAR_LATENCY_MS + 500)
        page.keyboard.press("a")
        page.keyboard.insert_text("ab")
        # the pointer moves last: what the text changed on the screen is behind it
        page.mouse.move(300, 200)
        page.wait_for_function("() => L.some(r => r[0] === 'mousemove')")
        log = page.evaluate("window.L")
    kinds = ["keydown", "keyup", "mousemove"]
    # before firefox-78 the composition of an inserted text was born at its delivery
    if engine_reaches("firefox-78"):
        kinds += ["compositionstart", "compositionend"]
    for kind in kinds:
        ages = [r[1] for r in log if r[0] == kind]
        assert ages, (kind, log)
        assert all(age <= -FAR_LATENCY_MS / 2 for age in ages), (kind, ages, log)


def test_the_page_process_confirms_the_press_and_the_release_the_window_handed_over(firefox_binary):
    """A click returns when the process of the page has handled its press and its release: the event the window hands to Mozilla's
    synthesizer carries the id the page process confirms. Without it the confirmation of the click never comes."""
    from invisible_playwright import InvisiblePlaywright

    unconfirmed = None
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary,
                             headless=True) as browser:
        page = browser.new_page()
        page.set_content(FAR_PAGE)
        try:
            page.mouse.down()
            page.mouse.up()
        except Exception as error:
            # only the missing confirmation is this test's finding: any other error is raised as it is
            if "did not handle mouse event" not in str(error):
                raise
            unconfirmed = str(error)
    assert unconfirmed is None, "the process of the page did not confirm the click: %s" % unconfirmed
