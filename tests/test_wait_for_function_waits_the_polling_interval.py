"""`wait_for_function(polling=N)` waits N milliseconds between two evaluations.

The client sends the interval (`pollingInterval`) and the server slept 50 ms
whatever it said, so a predicate that counts its own runs counted several where
the caller asked for one. Without `polling` ("raf") the turn stays 50 ms.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from _module_time import own_time
from invisible_playwright._juggler import server

pytestmark = pytest.mark.unit


def _run(monkeypatch, params, *, truthy_on, timeout=30.0):
    """The pauses slept and the evaluations made by one `wait_for_function`."""
    pauses, turns = [], []

    class Predicate:
        def __init__(self, *args, **kwargs):
            pass

        def turn(self):
            turns.append(None)
            return {"objectId": "1"} if len(turns) == truthy_on else None

        def release(self):
            pass

    monkeypatch.setattr(server, "_Predicate", Predicate)
    own_time(monkeypatch, server, sleep=pauses.append)
    frame = SimpleNamespace(
        injected=None, frame_id="f", page=SimpleNamespace(wait_while_open=pauses.append),
        _timeout=lambda params: timeout,
        _handle_from_caller=lambda remote: SimpleNamespace(channel={"guid": "h"}))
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
