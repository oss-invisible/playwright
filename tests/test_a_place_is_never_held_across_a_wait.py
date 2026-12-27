"""R1 of the way out of a server (F429): a place is never held while something is waited for, and the suite says so when one is.

The guard is `tests/_place_watch.py`, on for every test through `tests/conftest.py`. These cases break the rule on purpose and empty the
list the guard judges at the end of the test."""
from __future__ import annotations

import functools
import importlib
import inspect
import sys
import threading
import time
from collections import Counter
from types import SimpleNamespace

import pytest

from invisible_core.juggler.connection import Connection, PendingReply
from invisible_core.juggler.deadline import Deadline
from invisible_core.juggler.injected import InjectedScript
from invisible_playwright._juggler import server as juggler
from invisible_playwright._juggler.dispatcher import Server
from invisible_playwright._juggler.way_out import ANSWERING, Answer, Lanes, Place, WayOut

METHOD = "Page.getContentQuads"


def _connection():
    """What a wait asks of its connection before it sleeps: no gesture of this thread was cut."""
    return SimpleNamespace(_cut_the_gesture=lambda msg_id: None)


def _reply(answered: bool) -> PendingReply:
    ready, box = threading.Event(), []
    if answered:
        box.append(({"result": {}}, 0))
        ready.set()
    return PendingReply(_connection(), METHOD, 1, ready, box)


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
    pipe = SimpleNamespace(send_async=lambda method, params=None, session=None, **more: _reply(True))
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
         "a sleep": (lambda: juggler.time.sleep(0), "a sleep"),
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
    juggler.time.sleep(0)
    threading.Event().wait(0)
    assert a_place_is_filled_without_waiting == []


def test_a_reply_that_comes_between_the_two_looks_of_the_guard_is_no_error(a_place_is_filled_without_waiting):
    """The reader wakes the wait and then takes the place of that reply (`Connection._settle`). The guard asked the reply first and the
    place after, and called that place one held across the wait (windows, `test_element_handle_actions`, 26/12)."""
    coming: list = []       # what the reader does as soon as the guard has looked at one of the two

    def looked():
        if coming:
            coming.pop()()

    class Reply(PendingReply):
        def done(self):
            said = super().done()
            looked()
            return said

    class Call(Answer):
        @property
        def place(self):
            held = self._held
            looked()
            return held

        @place.setter
        def place(self, held):
            self._held = held

    ready, box = threading.Event(), []
    reply = Reply(_connection(), METHOD, 1, ready, box)
    answer = Call(WayOut(lambda message, about: None), lambda: Lanes(frozenset({"page@1"})))
    command = answer.writing()

    def the_reader():
        box.append(({"result": {}}, 0))
        ready.set()
        answer.answered(command)

    coming.append(the_reader)
    token = ANSWERING.set(answer)
    try:
        assert reply.wait(5) == ({}, 0)
    finally:
        ANSWERING.reset(token)
        answer.leave()
    assert coming == [] and a_place_is_filled_without_waiting == []


@pytest.mark.parametrize("made", [False, True], ids=["not made yet", "made"])
def test_the_place_is_left_before_a_world_of_a_frame_is_waited_for(a_place_is_filled_without_waiting, answering, made):
    """A world the engine has not made is asked for and waited for inside the core, which says the wait: the place is left before it, and only then."""
    asked: list = []
    connection = SimpleNamespace(add_listener=lambda listener: None,
                                 post=lambda method, params, **kwargs: asked.append((method, params)))
    injected = InjectedScript(connection, "session")
    if made:
        injected.contexts[("frame", "main")] = 1
    assert injected._world("frame", "main", Deadline(0.05)) == (1 if made else None)
    assert (answering.place is not None) is made
    assert asked == ([] if made else [("Runtime.ensureExecutionContext", {"frameId": "frame", "worldName": "main"})])


def test_a_command_written_after_the_reply_holds_nothing_back():
    """The reply has left: whatever still runs in the context of the call writes its commands without a place nobody would fill."""
    way = WayOut(lambda message, about: None)
    answer = Answer(way, lambda: Lanes(frozenset({"page@1"})))
    answer.say(lambda: None)
    answer.answered(answer.writing())
    heard: list = []
    way.send(heard.append, {"guid": "page@1"})
    assert answer.place is None and heard == [{"guid": "page@1"}]


def test_a_call_that_left_its_place_takes_none_when_an_earlier_answer_comes_late():
    """Two commands out: the second is answered, the call waits and leaves its place, and the first is answered after that."""
    way = WayOut(lambda message, about: None)
    answer = Answer(way, lambda: Lanes(frozenset({"page@1"})))
    first, second = answer.writing(), answer.writing()
    answer.answered(second)
    assert answer.place is None
    answer.leave()
    answer.answered(first)
    assert answer.place is None


#: modules of the product and of the core that sleep, each in a way the watch sees
SLEEPERS = ("invisible_playwright._juggler.pointer", "invisible_playwright._juggler.remote", "invisible_playwright._juggler.server",
            "invisible_core.juggler._pacing", "invisible_core.juggler.actions", "invisible_core.juggler.keyboard", "invisible_core.process")


def test_the_sleep_of_each_module_that_sleeps_is_watched_and_the_time_of_the_process_is_not():
    assert inspect.isbuiltin(time.sleep)
    for name in SLEEPERS:
        assert importlib.import_module(name).time.sleep.__name__ == "watched_sleep", name


def _watched(call) -> Counter:
    """How many layers of each function of the watch ran in `call`, on this thread."""
    frames: dict = {}

    def profile(frame, event, arg):
        if event == "call" and frame.f_code.co_filename.endswith("_place_watch.py") and frame.f_code.co_name.startswith("watched_"):
            frames[frame] = frame.f_code.co_name

    previous = sys.getprofile()
    sys.setprofile(profile)
    try:
        call()
    finally:
        sys.setprofile(previous)
    return Counter(frames.values())


def _filled() -> None:
    with _place().filling():
        pass


def _waited_on_a_condition() -> None:
    condition = threading.Condition()
    with condition:
        condition.wait(0)


def _lanes_of_a_reply() -> None:
    server = SimpleNamespace(_objects={}, _disposed=set(), _merge=lambda named, ended=None: "the lanes", strangers=0)
    Server._lanes_of(server, {"id": 1, "result": {}}, SimpleNamespace())


#: what the watch wraps: where it is, a call that passes through it, and the function of the watch that call runs
WRAPPED = {"a wait for the engine": (PendingReply, "wait", lambda: _reply(True).wait(5), "watched_wait"),
           "a place being filled": (Place, "filling", _filled, "watched_filling"),
           "a wait on a condition": (threading.Condition, "wait", _waited_on_a_condition, "watched_condition_wait"),
           "the lanes of a message": (Server, "_lanes_of", _lanes_of_a_reply, "watched_lanes_of")}


@pytest.mark.parametrize("turn", range(4))
def test_the_watch_is_one_layer_after_tests_that_replaced_what_it_wraps(monkeypatch, turn):
    """`monkeypatch` is made before the watch of a test (`_offline_session_geo` takes it first), so it puts back after it: a watch put in
    per test would be left once more by each test that replaces something it wraps."""
    for name, (owner, attribute, call, watched) in WRAPPED.items():
        assert _watched(call) == {watched: 1}, name
        monkeypatch.setattr(owner, attribute, getattr(owner, attribute))
