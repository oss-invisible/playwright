"""The judge of a long session (tests/_load.py) on floors made by hand: a client that keeps one handle per action, or one in four, is red, on
stock that grows by itself; a content process born once is not, and a second one is."""
from __future__ import annotations

import pytest

import _load

STEP = 5
FLOORS = 13
ONE_PROCESS = {"memory": 40_000_000, "handles": 300, "threads": 30, "processes": 1}


def _run(per_action=0.0, processes=0, once=0, jitter=0, once_at=10):
    """A run that grows 12 handles per action, plus ``per_action``, with ``processes`` content processes born at action 10, ``once``
    handles taken at action ``once_at`` and kept, and floors that go ``jitter`` handles up and down."""
    floors = []
    for index in range(FLOORS):
        action = index * STEP
        born = processes if action >= 10 else 0
        floors.append({"all_handles": 5000 + 12 * action + int(per_action * action) + born * ONE_PROCESS["handles"]
                       + (once if action >= once_at else 0) + jitter * (index % 2),
                       "all_processes": 9 + born, "names": [], "tabs": {str(pid): ONE_PROCESS for pid in range(8 + born)}})
    return _load.growth_on_the_floor(floors, STEP)


def _judged(**ours):
    return _load.judge("by hand", [_run(), _run(**ours), _run(), _run(**ours)])


@pytest.mark.parametrize("per_action", [1.0, 0.25], ids=["one-per-action", "one-in-four"])
def test_a_handle_kept_is_red(per_action):
    assert [line.split(":")[0] for line in _judged(per_action=per_action) if "half" not in line] == ["all_handles"]


def test_as_stock_is_green():
    assert _judged() == []


def test_one_content_process_born_once_is_green():
    assert _judged(processes=1) == []


def test_a_second_content_process_born_once_is_red():
    assert [line.split(":")[0] for line in _judged(processes=2)] == ["all_handles, first half", "all_processes, first half"]


@pytest.mark.parametrize("per_action", [1.0, 0.25], ids=["one-per-action", "one-in-four"])
def test_a_handle_kept_is_red_on_a_stock_that_moves(per_action):
    runs = [_run(jitter=1), _run(per_action), _run(jitter=2), _run(per_action)]
    assert "all_handles" in [line.split(":")[0] for line in _load.judge("by hand", runs)]


def test_handles_taken_once_with_no_new_process_are_red():
    assert [line.split(":")[0] for line in _judged(once=ONE_PROCESS["handles"])] == ["all_handles, first half"]


def test_handles_taken_once_in_the_second_half_are_red():
    assert [line.split(":")[0] for line in _judged(once=ONE_PROCESS["handles"], once_at=40)] == ["second half all_handles"]


def test_a_declared_count_per_action_is_given_and_no_more():
    two = [_run(), _run(per_action=2), _run(), _run(per_action=2)]
    assert _load.judge("by hand", two) != []
    assert _load.judge("by hand", two, {"all_handles": 2}) == []
    more = [_run(), _run(per_action=2.25), _run(), _run(per_action=2.25)]
    assert _load.judge("by hand", more, {"all_handles": 2}) != []
