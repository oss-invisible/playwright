"""`wait_for_function(polling=N)` waits N milliseconds between two evaluations.

The client sends the interval (`pollingInterval`) and the server slept 50 ms
whatever it said, so a predicate that counts its own runs counted several where
the caller asked for one. Without `polling` ("raf") the turn stays 50 ms.
"""
from __future__ import annotations

import functools
from types import SimpleNamespace

import pytest

from _module_time import own_time
from invisible_playwright._juggler import server
from invisible_playwright._juggler.dispatcher import ProtocolException

pytestmark = pytest.mark.unit


def _a_handle(remote, context):
    yield from ()
    return SimpleNamespace(channel={"guid": "h"})


def _run(monkeypatch, params, *, truthy_on, timeout=30.0):
    """The pauses slept and the evaluations made by one `wait_for_function`."""
    pauses, turns = [], []

    class Predicate:
        context = "the-world"

        def __init__(self, *args, **kwargs):
            pass

        def turn_chain(self):
            yield from ()
            turns.append(None)
            return {"objectId": "1"} if len(turns) == truthy_on else None

        def release(self):
            pass

    monkeypatch.setattr(server, "_Predicate", Predicate)
    own_time(monkeypatch, server, sleep=pauses.append)
    frame = SimpleNamespace(
        injected=None, frame_id="f", page=SimpleNamespace(wait_while_open=pauses.append),
        _timeout=lambda params: timeout,
        _handle_of=_a_handle)
    frame._wait_for_function = functools.partial(server.FrameDispatcher._wait_for_function, frame)
    monkeypatch.setattr(server, "_object_lookup", lambda dispatcher: None)
    server.FrameDispatcher.op_wait_for_function(frame, dict(params, expression="() => 0"))
    return pauses, len(turns)


@pytest.mark.parametrize("interval, pause", [(100, 0.1), (1000, 1.0), (10, 0.01)])
def test_the_asked_interval_is_the_time_between_two_evaluations(monkeypatch, interval, pause):
    pauses, turns = _run(monkeypatch, {"pollingInterval": interval}, truthy_on=3)
    assert (pauses, turns) == ([pause, pause], 3)


def test_without_an_interval_the_turn_is_the_server_own(monkeypatch):
    pauses, turns = _run(monkeypatch, {}, truthy_on=3)
    assert (pauses, turns) == ([0.05, 0.05], 3)


def test_a_deadline_nearer_than_the_interval_ends_without_an_early_evaluation(monkeypatch):
    with pytest.raises(TimeoutError, match="never became truthy"):
        _run(monkeypatch, {"pollingInterval": 5000}, truthy_on=2, timeout=1.0)


def test_without_an_interval_a_predicate_true_in_the_last_turn_is_the_answer(monkeypatch):
    own_time(monkeypatch, "invisible_core.juggler.deadline", monotonic=lambda: 100.0)
    pauses, turns = _run(monkeypatch, {}, truthy_on=2, timeout=0.02)
    assert (len(pauses), turns) == (1, 2)
    assert 0 <= pauses[0] <= 0.02


@pytest.mark.parametrize("interval, said", [(0, "0"), (-10, "-10"), (-0.5, "-0.5"),
                                            (float("nan"), "NaN"), (float("inf"), "Infinity")])
def test_a_non_positive_interval_is_refused_before_any_evaluation(monkeypatch, interval, said):
    with pytest.raises(ProtocolException, match="Cannot poll with non-positive interval: %s$" % said):
        _run(monkeypatch, {"pollingInterval": interval}, truthy_on=1)
