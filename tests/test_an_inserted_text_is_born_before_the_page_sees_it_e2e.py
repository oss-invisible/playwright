"""The composition of an inserted text is born before its handler runs, as the composition of a real input method is.

`insert_text()` commits a composition with no key of its own. Until firefox-78 its events were born at their delivery,
so `event.timeStamp - performance.now()` was zero in the handler, where a user's input is born before it is handled.
`beforeinput` and `input` keep the time of their delivery, as an editor's input event does for a key.
"""
from __future__ import annotations

import statistics

import pytest
from _input_clock import STEP_MS

pytestmark = pytest.mark.e2e

#: How old an input event is when the page's handler reads it: the delivery latency the core declares
#: (invisible_core.juggler._behaviour.InputLatency) plus the wait for the next tick of the engine's input clock. The typical event is at
#: least the first of these old and one handled without delay is within the second, to the precision of the page's timer.
AGE_MIN_MS, AGE_MAX_MS = 2.0, 30.0
TIMER_PRECISION_MS = 1.0

EVENTS = ("compositionstart", "compositionupdate", "compositionend")

PAGE = """<!doctype html><body style="margin:40px"><input id=q style="width:300px">
<script>
window.L = [];
for (const t of ['compositionstart', 'compositionupdate', 'compositionend']) document.addEventListener(t, e => {
  L.push([t, e.timeStamp - performance.now(), e.isTrusted]);
}, {capture: true});
</script>"""


@pytest.mark.wall_clock
def test_every_composition_event_of_an_inserted_text_is_born_before_its_handler_runs(firefox_binary, engine_reaches):
    from invisible_playwright import InvisiblePlaywright

    words = ["scarpe", " da", " corsa", " per", " donna", " numero", " trentotto", " in", " saldo", " oggi"]
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.set_content(PAGE)
        page.click("#q")
        for word in words:
            page.keyboard.insert_text(word)
        assert page.input_value("#q") == "".join(words)
        log = page.evaluate("window.L")
    for kind in EVENTS:
        rows = [r for r in log if r[0] == kind]
        assert len(rows) == len(words), (kind, rows)
        assert all(r[2] for r in rows), (kind, rows)
        if not engine_reaches("firefox-78"):
            continue
        ages = [r[1] for r in rows]
        # An order, not a duration: a handler that runs late only makes the age more negative.
        assert all(age < 0.0 for age in ages), (kind, rows)
        # The typical event is at least the lower age old (the declared latency and the engine's clock). An event born at its delivery is judged by the
        # far latency of test_input_is_born_before_the_page_sees_it_e2e.py: the step of the clock of the stamps is larger than this age.
        assert statistics.median(ages) <= -(AGE_MIN_MS - TIMER_PRECISION_MS), (kind, rows)
        # Not backdated beyond the declared latency: one event handled without delay proves it.
        assert max(ages) >= -(AGE_MAX_MS + TIMER_PRECISION_MS + STEP_MS), (kind, rows)
