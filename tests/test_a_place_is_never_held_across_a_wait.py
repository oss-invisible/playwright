"""R1 of the way out of a server (F429): a place is never held while the engine is waited for, and the suite says so when one is.

The guard is `tests/_place_watch.py`, on for every test through `tests/conftest.py`. These cases break the rule on purpose and empty the
list the guard judges at the end of the test."""
from __future__ import annotations

import functools
import threading
from types import SimpleNamespace

import pytest

from invisible_core.juggler.connection import Connection, PendingReply
from invisible_playwright._juggler.way_out import Lanes, WayOut

METHOD = "Page.getContentQuads"


def _reply(answered: bool) -> PendingReply:
    ready, box = threading.Event(), []
    if answered:
        box.append(({"result": {}}, 0))
        ready.set()
    return PendingReply(SimpleNamespace(), METHOD, 1, ready, box)


def _place():
    return WayOut(lambda message, about: None).take(Lanes(frozenset({"page@1"})))


@pytest.mark.parametrize("answered", [False, True], ids=["not in yet", "in already"])
def test_a_wait_for_the_engine_while_a_place_is_filled_is_an_error(a_place_is_filled_without_waiting, answered):
    waits = a_place_is_filled_without_waiting
    place = _place()
    with pytest.raises(AssertionError, match="a place is held"):
        with place.filling():
            _reply(answered).wait(5)
    assert place.closed and waits == [METHOD]
    waits.clear()


def test_a_command_sent_while_a_place_is_filled_is_an_error(a_place_is_filled_without_waiting):
    waits = a_place_is_filled_without_waiting
    pipe = SimpleNamespace(send_async=lambda method, params=None, session=None: _reply(True))
    pipe.send_placed = functools.partial(Connection.send_placed, pipe)
    with pytest.raises(AssertionError, match="a place is held"):
        with _place().filling():
            Connection.send(pipe, METHOD)
    assert waits == [METHOD]
    waits.clear()


def test_a_reply_that_is_in_is_read_and_a_wait_outside_a_place_is_no_error(a_place_is_filled_without_waiting):
    with _place().filling():
        assert _reply(True).wait(0) == ({}, 0)
    assert _reply(True).wait(5) == ({}, 0)
    assert a_place_is_filled_without_waiting == []
