"""The judge of a long session (tests/_load.py) on floors made by hand: a client that keeps one handle, one thread or a megabyte per action is
red, also on a stock that moves; what is done once, or in the first half only, is not."""
from __future__ import annotations

import json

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


#: The pages session on Windows of run 51870536723, handles per action of stock, ours, stock, ours: ours 0.60 over stock (the 2 declared given).
_NOISY_ROUND = [{"all_handles": 15.24, "browser_handles": 13.24}, {"all_handles": 18.36, "browser_handles": 14.36},
                {"all_handles": 15.60, "browser_handles": 13.60}, {"all_handles": 17.68, "browser_handles": 13.68}]
#: A round at what each side usually holds there.
_USUAL_ROUND = [{"all_handles": 15.30, "browser_handles": 13.30}, {"all_handles": 17.30, "browser_handles": 13.28},
                {"all_handles": 15.50, "browser_handles": 13.50}, {"all_handles": 17.30, "browser_handles": 13.28}]


def _in_rounds(runs, declared={}):
    """``judge_in_rounds`` over runs made by hand: the counts it names, and the sides it measured, in order."""
    left, measured = list(runs), []

    def measure(side):
        measured.append(side)
        return dict(left.pop(0))

    return [line.split(":")[0] for line in _load.judge_in_rounds("by hand", measure, declared)], measured


def test_a_session_over_on_a_noisy_round_is_judged_again_on_both_rounds(monkeypatch, tmp_path):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    named, measured = _in_rounds(_NOISY_ROUND + _USUAL_ROUND, {"all_handles": 2})
    assert named == []
    assert measured == list(_load.SIDES) * 2
    kept = json.loads((tmp_path / "invpw-evidence" / "load" / "load-by hand.json").read_text(encoding="utf-8"))
    assert kept["growth"] == _NOISY_ROUND + _USUAL_ROUND and kept["sides"] == list(_load.SIDES) * 2
    assert [line.split(":")[0] for line in kept["first_over"]] == ["all_handles", "browser_handles"] and kept["over"] == []


def test_a_session_within_its_limits_is_measured_once():
    assert _in_rounds([_run(), _run(), _run(), _run()]) == ([], list(_load.SIDES))


def test_one_kept_per_action_is_red_on_both_rounds_too():
    assert _in_rounds([_run(), _run(handles=1)] * 4) == (["all_handles"], list(_load.SIDES) * 2)


def test_one_temporary_file_left_by_one_run_of_ours_is_still_red_after_a_second_round():
    """A total of a whole side: a second round without it does not thin it below the limit."""
    runs = [dict(_run(), temp_files_left=left) for left in (0, 1, 0, 0, 0, 0, 0, 0)]
    assert _in_rounds(runs) == (["temp_files_left"], list(_load.SIDES) * 2)
