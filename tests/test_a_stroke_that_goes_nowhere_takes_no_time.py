"""A stroke that goes nowhere takes no time (F594).

The generator of the core gives one waypoint for a stroke whose end is its start: the start, at time zero. Read as "nobody gave the times", that one waypoint was given the whole cap of
``humanize``, so a ``mouse.click`` where ``mouse.move`` had just left the pointer stood still for a second and a half, and a second click on the same point as much again.

Known-bad: without the case of one waypoint in ``_normalise_waypoints`` the three pairs below take 1.5 s each.
"""
from __future__ import annotations

import pytest

from invisible_core.juggler import _motion
from invisible_playwright._juggler import pointer as pointer_mod

from _pointer_fakes import VirtualClock, make_pointer, use_clock

pytestmark = pytest.mark.unit

AT = (300.0, 200.0)
CAP_S = 1.5


def _move(page, pointer):
    pointer.move(*AT)
    page.actions.move(*AT)          # the endpoint is the command's, after the stroke


def _click(page, pointer):
    pointer.click_at(*AT, run=lambda: page.actions.move(*AT))


@pytest.mark.parametrize("first, again", [(_move, _click), (_click, _click), (_move, _move)], ids=["a move, then a click", "two clicks", "two moves"])
def test_a_hand_that_is_already_there_does_not_wait(monkeypatch, first, again):
    clock = VirtualClock()
    use_clock(monkeypatch, clock)
    page, pointer = make_pointer(seed=42, max_seconds=CAP_S)
    first(page, pointer)
    travelled = clock.now()
    assert 0.05 < travelled <= CAP_S, "BROKEN CONTROL: the stroke to the point took %.3f s" % travelled
    again(page, pointer)
    assert clock.now() == travelled, "the pointer was already there, and the hand stood still for %.3f s" % (clock.now() - travelled)


@pytest.mark.parametrize("seed", [1, 7, 42])
def test_a_stroke_that_goes_somewhere_keeps_its_times(seed):
    """Every other stroke is paced as the generator drew it: its waypoints and their times, up to the cap."""
    for distance in (0.6, 1.0, 5.0, 30.0, 400.0):
        drawn = _motion.CursorMotion(seed).path(100.0, 100.0, 100.0 + distance, 100.0, index=3)
        assert len(drawn) > 1
        paced = pointer_mod._normalise_waypoints(drawn, 60.0)
        assert sum(delay for _x, _y, delay in paced) * 1000.0 == pytest.approx(_motion.total_ms(drawn))
        assert (paced[0][:2], paced[-1][:2]) == ((drawn[0].x, drawn[0].y), (drawn[-1].x, drawn[-1].y))
