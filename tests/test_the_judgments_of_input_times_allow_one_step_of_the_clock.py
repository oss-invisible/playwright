"""The judgments on the times of input allow one step of the clock of the stamps, and no more.

The e2e that read the ``timeStamp`` of an input born from the client allow the step of ``_input_clock``. Here, without a browser, the two judgments with a bound
from below run on the case they must still call red and on the case they must call green:

* the input of a client is heard no earlier than that of a user: a receipt 5 ms before the floor is red, and so is a stamp more than one step before it;
* ``delay=`` is waited between two clicks: two clicks with no wait between them are red with the whole step allowed, and the step is one for the three
  intervals together, not one for each.
"""
from __future__ import annotations

import pytest

from _input_clock import STEP_MS
from _input_of_a_client import heard_too_early

pytestmark = pytest.mark.unit

FLOOR_MS = 100


def test_an_input_received_before_a_user_could_be_heard_is_red_though_its_stamp_is_within_the_step():
    assert heard_too_early([("keydown", 88.0, 95.0)], FLOOR_MS) == [(95.0, 88.0, "keydown")]


def test_a_stamp_one_step_before_the_floor_is_green_and_more_than_a_step_before_it_is_red():
    assert heard_too_early([("keydown", FLOOR_MS - STEP_MS, 100.0)], FLOOR_MS) == []
    assert heard_too_early([("keydown", FLOOR_MS - STEP_MS - 1, 101.0)], FLOOR_MS) == [(101.0, 83.0, "keydown")]


def _record(stamps):
    """A record of the delayed steps of the two-click e2e: ``stamps`` of the press, the release, the press and the release of each of the four."""
    log, times = [], []
    for step in ("delay-1", "delay-2", "delay-3", "delay-4"):
        log.append(["step", step])
        times.append(None)
        for event, at in zip(("mousedown", "mouseup", "mousedown", "mouseup"), stamps):
            log.append([event])
            times.append(at)
    return {"log": log, "times": times}


def test_two_clicks_with_no_delay_between_them_are_red_and_the_intervals_the_clock_can_shorten_are_green():
    from test_the_modifiers_and_the_delay_of_a_click_as_on_stock_e2e import _without_their_delay

    # the second press with the first release: no wait between the two clicks
    assert len(_without_their_delay(_record([0.0, 125.0, 125.0, 250.0]), stepped=True)) == 4
    # three intervals each one step short: within the step one by one, not together
    assert len(_without_their_delay(_record([0.0, 105.0, 210.0, 315.0]), stepped=True)) == 4
    # as read on the clock of the stamps with 120 ms waited each time
    assert _without_their_delay(_record([0.0, 109.0, 235.0, 344.0]), stepped=True) == []
    # stock is not on that clock: its bound is the one it had
    assert len(_without_their_delay(_record([0.0, 109.0, 235.0, 344.0]))) == 4
