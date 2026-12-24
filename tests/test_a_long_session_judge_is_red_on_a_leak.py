"""The judge of a long session (tests/_load.py) on floors made by hand: a client that keeps one handle, one thread or a megabyte per action is
red, also on a stock that moves; what is done once, or in the first half only, is not."""
from __future__ import annotations

import pytest

import _load

STEP = 5
FLOORS = 13
MB = 1024 * 1024


def _run(handles=0.0, threads=0.0, memory=0.0, files=0.0, once=0, once_at=10, jitter=0, stock_like=12.0):
    """A run that grows ``stock_like`` handles per action plus ``handles``, ``threads`` threads, ``memory`` bytes and ``files`` temporary
    files per action, ``once`` handles taken at action ``once_at`` and kept, and floors that go ``jitter`` handles up and down."""
    floors = []
    for index in range(FLOORS):
        action = index * STEP
        floors.append({"all_handles": 5000 + int((stock_like + handles) * action) + (once if action >= once_at else 0) + jitter * (index % 2),
                       "all_threads": 90 + int(threads * action), "all_memory": 500 * MB + int(memory * action), "temp_files": int(files * action),
                       "names": []})
    return _load.growth_on_the_floor(floors, STEP)


def _judged(stock={}, declared={}, **ours):
    return [line.split(":")[0] for line in _load.judge("by hand", [_run(**stock), _run(**ours), _run(**stock), _run(**ours)], declared)]


@pytest.mark.parametrize("leak,named", [({"handles": 1}, "all_handles"), ({"threads": 1}, "all_threads"), ({"memory": MB}, "all_memory"),
                                        ({"files": 1}, "temp_files")], ids=["handle", "thread", "megabyte", "file"])
def test_one_kept_per_action_is_red(leak, named):
    assert _judged(**leak) == [named]
    assert _judged(stock={"jitter": 2}, **leak) == [named]


def test_the_three_leaks_together_are_each_named():
    assert _judged(handles=1, threads=1, memory=MB) == ["all_handles", "all_memory", "all_threads"]


def test_as_stock_is_green():
    assert _judged() == []


def test_a_stock_that_gives_back_is_no_debt():
    assert _judged(stock={"handles": -1, "memory": -3 * MB, "stock_like": 0}, stock_like=0) == []


def test_less_than_the_limit_is_green():
    assert _judged(handles=0.4, threads=0.4, memory=MB * 0.75) == []


@pytest.mark.parametrize("once_at", [10, 45], ids=["in-the-first-half", "in-the-second-half"])
def test_what_is_taken_once_is_green(once_at):
    assert _judged(once=300, once_at=once_at) == []


def test_a_declared_count_per_action_is_given_and_no_more():
    assert _judged(handles=2) == ["all_handles"]
    assert _judged(handles=2, declared={"all_handles": 2}) == []
    assert _judged(handles=3, declared={"all_handles": 2}) == ["all_handles"]
