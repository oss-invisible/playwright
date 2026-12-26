"""R1 of the way out of a server (F429): a place is never held while something is waited for, and the suite says so when one is.

The guard is `tests/_place_watch.py`, on for every test through `tests/conftest.py`. These cases break the rule on purpose and empty the
list the guard judges at the end of the test."""
from __future__ import annotations

import functools
import threading
import time
from types import SimpleNamespace

import pytest

from invisible_core.juggler.connection import Connection, PendingReply
from invisible_playwright._juggler import server as juggler
from invisible_playwright._juggler.way_out import ANSWERING, Answer, Lanes, WayOut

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


@pytest.fixture
def answering():
    """A call whose answer holds its place, as after the reader has heard the engine answer its command."""
    answer = Answer(WayOut(lambda message, about: None), lambda: Lanes(frozenset({"page@1"})))
    answer.answered(answer.writing())
    token = ANSWERING.set(answer)
    yield answer
    ANSWERING.reset(token)
    answer.leave()


#: what is waited for, and the name the guard gives it
WAITS = {"a reply that is not in": (lambda: _reply(False).wait(0), METHOD),
         "a sleep": (lambda: time.sleep(0), "a sleep"),
         "a condition": (lambda: threading.Event().wait(0), "a condition")}


@pytest.mark.parametrize("name", sorted(WAITS))
def test_a_wait_while_the_answer_holds_its_place_is_an_error(a_place_is_filled_without_waiting, answering, name):
    waits = a_place_is_filled_without_waiting
    wait, what = WAITS[name]
    with pytest.raises(AssertionError, match="a place is held"):
        wait()
    assert waits == [what]
    waits.clear()


def test_a_reply_that_is_in_is_read_and_an_answer_that_left_its_place_waits_freely(a_place_is_filled_without_waiting, answering):
    assert _reply(True).wait(5) == ({}, 0)
    answering.leave()
    time.sleep(0)
    threading.Event().wait(0)
    assert a_place_is_filled_without_waiting == []


@pytest.mark.parametrize("made", [False, True], ids=["not made yet", "made"])
def test_the_place_is_left_before_a_world_of_a_frame_is_waited_for(a_place_is_filled_without_waiting, answering, made):
    """A world the engine has not made is waited for inside the core: the server leaves the place before that wait, and only then."""
    held = []
    injected = SimpleNamespace(contexts={("frame", "main"): 1} if made else {},
                               _world=lambda frame_id, world, deadline: held.append(answering.place is not None))
    juggler._leave_before_a_world_is_awaited(injected)
    injected._world("frame", "main", None)
    assert held == [made]


def test_a_command_written_after_the_reply_holds_nothing_back():
    """The reply has left: whatever still runs in the context of the call writes its commands without a place nobody would fill."""
    way = WayOut(lambda message, about: None)
    answer = Answer(way, lambda: Lanes(frozenset({"page@1"})))
    answer.say(lambda: None)
    answer.answered(answer.writing())
    heard: list = []
    way.send(heard.append, {"guid": "page@1"})
    assert answer.place is None and heard == [{"guid": "page@1"}]
