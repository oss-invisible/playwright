"""An idle gesture fills a pause of the CALLER, never the action that came before.

When the pointer has been still for `_IDLE_MIN_GAP_MS`, the next action may be preceded by what a waiting hand does
(`Pointer._plan_fidget`). The gap was counted from the end of the WALK, and the walk ends before the action does: the pause before
the press and the hold of the button counted as a hand at rest. Of two clicks with nothing between them, the second could start
with an aimless detour, a few milliseconds after the release of the first.

`test_cursor_dispatch.py::test_nothing_fidgets_between_two_back_to_back_actions` sets `last_event_at` by hand, so it could not see
it. Here the actions go through the real server and the real `invisible_core` `Actions`, whose pauses are on the same virtual clock
(the fakes of `test_pointer_server`).
"""
from __future__ import annotations

import pytest

from invisible_playwright._juggler import pointer as pointer_mod

import test_pointer_server as _pointer_server
from test_pointer_server import _boxes_of, _normalised, build_page, play

#: the fixture of the other module, under its own name
clock = _pointer_server.clock

pytestmark = pytest.mark.unit

SEEDS = range(20)

#: The pauses of a plain click are drawn from the seed and pass the threshold for some seeds only; the caller's `delay` holds the
#: button longer than the threshold for every seed.
FIRST = {
    "click": ["click", "#b"],
    "click held 500 ms": ["click", "#b", {"delay": 500}],
    "click held 500 ms at the caller's point": ["click", "#b", {"delay": 500, "position": {"x": 10.0, "y": 5.0}}],
    "dblclick": ["dblclick", "#b"],
    "check": ["check", "#b"],
    "mouse.click": ["mouse_click", 440.0, 315.0],
}


def _events(clock, monkeypatch, ops, seed, *, fidgets=True):
    """What the engine receives for `ops`; with `fidgets=False` no rest is ever long enough for an idle gesture."""
    clock.t = 0.0
    page = build_page(clock, _boxes_of("x"), seed=seed, number=0, budget=1.5)
    with monkeypatch.context() as patch:
        if not fidgets:
            patch.setattr(pointer_mod, "_IDLE_MIN_GAP_MS", float("inf"))
        play(page, clock, ops)
    return _normalised(page.log, clock.strokes)


def _seeds_that_fidget(clock, monkeypatch, ops):
    return [seed for seed in SEEDS
            if _events(clock, monkeypatch, ops, seed) != _events(clock, monkeypatch, ops, seed, fidgets=False)]


@pytest.mark.parametrize("first", FIRST.values(), ids=FIRST)
def test_nothing_fidgets_between_an_action_and_the_next_one(clock, monkeypatch, first):
    """The caller waited for nothing, so the second action is walked to as if idle gestures did not exist."""
    assert _seeds_that_fidget(clock, monkeypatch, [first, ["click", "#c"]]) == []


@pytest.mark.parametrize("lands", [True, False], ids=["at the chosen point again", "at the caller's own"])
def test_the_gap_starts_at_the_end_of_a_second_attempt_too(clock, lands):
    """The first attempt runs out of its slice of the time (`_LANDING_ATTEMPT_S`), and the action is the second one."""
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    attempts = []

    def run(position, timeout):
        attempts.append(position)
        if len(attempts) == 1:
            page.injected_fake.hits = "all" if lands else "centre"
            raise TimeoutError("the element was not stable in time")
        clock.sleep(0.5)
        return "done"

    if lands:
        assert page.pointer.act("main", "#b", None, 30.0, run) == "done"
    else:
        with pytest.warns(RuntimeWarning, match="retried with its own arguments"):
            assert page.pointer.act("main", "#b", None, 30.0, run) == "done"
    assert attempts == [attempts[0], attempts[0] if lands else None]
    assert page.pointer.hand.last_event_at == clock.now()


def test_a_pause_of_the_caller_after_a_click_is_still_filled(clock, monkeypatch):
    ops = [["click", "#b"], ["wait", 5.0], ["click", "#c"]]
    assert len(_seeds_that_fidget(clock, monkeypatch, ops)) >= len(SEEDS) // 2


def test_a_trial_does_not_end_the_rest(clock, monkeypatch):
    """A trial touches nothing: the hand has been still since the click before it, and moves as if the trial had not been asked."""
    rest = [["click", "#b"], ["wait", 5.0]]
    for seed in SEEDS:
        with_trial = _events(clock, monkeypatch, rest + [["click", "#c", {"trial": True}], ["click", "#c"]], seed)
        assert with_trial == _events(clock, monkeypatch, rest + [["click", "#c"]], seed)
