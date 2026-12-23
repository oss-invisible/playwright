"""The replies of `evaluate` reach the client in the order the browser gave them (`_juggler.steps`).

Playwright's server writes two calls of a frame in the client's order and hands their replies back in the order the browser answered. A server
that waits for each reply on a thread of its own wakes them in no order, and `evaluate('a')` could resolve after `evaluate('b')` that the
browser ran later.

The real path: `InProcessTransport`, `Server.handle`, the real `FrameDispatcher` chain, the core's `InjectedScript` and reader, over OS pipes. The
engine is a double that keeps every command until the test answers it, so the order of the answers is chosen by the test. No sleep: every wait is
an Event or a queue, and its expiry is the failure.
"""
from __future__ import annotations

import asyncio
import json
import os
import queue
import threading

import pytest

from invisible_core.juggler.connection import Connection
from invisible_core.juggler.injected import CALLER_WORLD, InjectedScript
from invisible_playwright._juggler.dispatcher import Server
from invisible_playwright._juggler.server import FrameDispatcher
from invisible_playwright._juggler.transport import InProcessTransport
from invisible_playwright._juggler._threads import AnswerPool, ThreadStarter

pytestmark = pytest.mark.unit

#: The bound of every wait of this file: its expiry is the failure, never a condition.
BOUND_S = 20.0
NO_ARGUMENT = {"value": {"v": "undefined"}, "handles": []}


class Engine:
    """The other end of the pipe: every command read is put on `commands`, and nothing is answered until the test says so."""

    def __init__(self) -> None:
        cmd_r, self._cmd_w = os.pipe()
        rep_r, self._rep_w = os.pipe()
        self._cmd_r = cmd_r
        self.commands: queue.Queue = queue.Queue()
        self.open = True
        threading.Thread(target=self._read, daemon=True).start()
        self.connection = Connection(self._cmd_w, rep_r)

    def _read(self) -> None:
        buffer = b""
        while True:
            try:
                chunk = os.read(self._cmd_r, 65536)
            except OSError:
                return
            if not chunk:
                return
            buffer += chunk
            while b"\0" in buffer:
                raw, buffer = buffer.split(b"\0", 1)
                command = json.loads(raw)
                if command["method"] != "Runtime.disposeObject":
                    self.commands.put(command)

    def next(self) -> dict:
        return self.commands.get(timeout=BOUND_S)

    def answer(self, *replies) -> None:
        """Every reply in ONE write, so the reader hears them in this order."""
        os.write(self._rep_w, b"".join(json.dumps(r).encode() + b"\0" for r in replies))

    def close(self) -> None:
        if self.open:
            self.open = False
            os.close(self._rep_w)


def number(command: dict, value: int) -> dict:
    return {"id": command["id"], "result": {"result": {"type": "number", "value": value}}}


def a_function(command: dict) -> dict:
    return {"id": command["id"], "result": {"result": {"type": "function", "objectId": "fn-%d" % command["id"]}}}


def expression_of(command: dict) -> str:
    return command["params"].get("expression", command["method"])


class APage:
    """What a frame reads of its page here: the injected script."""

    def __init__(self, injected) -> None:
        self.injected = injected


class Session:
    """A server with two frames whose caller's worlds exist, behind a real in-process transport."""

    def __init__(self) -> None:
        self.engine = Engine()
        self.server = Server()
        self.injected = InjectedScript(self.engine.connection, "session")
        self.frames = {}
        for name in ("one", "two"):
            frame = object.__new__(FrameDispatcher)
            frame.guid = "frame@" + name
            frame.frame_id = name
            frame.server = self.server
            frame.page = APage(self.injected)
            frame.detached = False
            self.injected.contexts[(name, CALLER_WORLD)] = "context-" + name
            self.server._objects[frame.guid] = frame
            self.frames[name] = frame
        self.replies: queue.Queue = queue.Queue()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

        async def connect():
            transport = InProcessTransport(asyncio.get_running_loop(), self.server)
            transport.on_message = self.replies.put
            await transport.connect()
            return transport

        self.transport = asyncio.run_coroutine_threadsafe(connect(), self.loop).result(BOUND_S)

    def send(self, identifier: int, expression: str, frame: str = "one") -> None:
        message = {"id": identifier, "guid": "frame@" + frame, "method": "evaluateExpression",
                   "params": {"expression": expression, "arg": NO_ARGUMENT}}
        self.loop.call_soon_threadsafe(self.transport.send, message)

    def reply(self) -> dict:
        return self.replies.get(timeout=BOUND_S)

    def end(self) -> None:
        self.engine.close()
        self.server.shutdown()
        self.loop.call_soon_threadsafe(self.loop.stop)


@pytest.fixture
def session():
    s = Session()
    try:
        yield s
    finally:
        s.end()


@pytest.mark.parametrize("order", [(1, 2), (2, 1)], ids=["answered-in-order", "answered-backwards"])
def test_the_replies_reach_the_client_in_the_order_the_browser_answered(session, order):
    wrong = []
    for round_ in range(200):
        session.send(1, "a")
        session.send(2, "b")
        first, second = session.engine.next(), session.engine.next()
        by_id = {1: first, 2: second}
        session.engine.answer(*[number(by_id[n], n) for n in order])
        got = (session.reply()["id"], session.reply()["id"])
        if got != order:
            wrong.append((round_, got))
    assert not wrong, "the browser answered %r, the client got another order in %d rounds of 200: %s" % (order, len(wrong), wrong[:5])


def test_the_commands_of_a_frame_are_written_in_the_order_of_the_client(session):
    wrong = []
    for round_ in range(200):
        session.send(1, "a")
        session.send(2, "b")
        first, second = session.engine.next(), session.engine.next()
        if (expression_of(first), expression_of(second)) != ("a", "b"):
            wrong.append((round_, expression_of(first), expression_of(second)))
        session.engine.answer(number(first, 1), number(second, 2))
        session.reply(), session.reply()
    assert not wrong, "written out of the client's order in %d rounds of 200: %s" % (len(wrong), wrong[:5])


def test_two_functions_are_answered_in_the_order_of_their_calls(session):
    """A function takes two commands (the text, then the call of what it produced); the second commands go out as the first are answered."""
    for round_ in range(50):
        session.send(1, "() => 1")
        session.send(2, "() => 2")
        first, second = session.engine.next(), session.engine.next()
        session.engine.answer(a_function(first), a_function(second))
        call_one, call_two = session.engine.next(), session.engine.next()
        assert (call_one["method"], call_two["method"]) == ("Runtime.callFunction",) * 2
        session.engine.answer(number(call_one, 1), number(call_two, 2))
        got = [session.reply(), session.reply()]
        assert [(r["id"], r["result"]["value"]) for r in got] == [(1, {"n": 1}), (2, {"n": 2})], "round %d: %r" % (round_, got)


def test_a_frame_that_waits_does_not_hold_the_other_frames(session):
    """A step that waits (the world of a frame not born yet) runs on the pool: the line goes on, and the calls of that frame keep their order."""
    born = threading.Event()
    del session.injected.contexts[("one", CALLER_WORLD)]

    def caller_context(frame_id, **_):
        assert born.wait(BOUND_S), "the world of the frame was never born"
        return "context-" + frame_id

    session.injected.caller_context = caller_context
    session.send(1, "a", frame="one")
    session.send(2, "b", frame="one")
    session.send(3, "c", frame="two")
    other = session.engine.next()
    assert expression_of(other) == "c", "while frame one waits, the line wrote %r" % expression_of(other)
    session.engine.answer(number(other, 3))
    assert session.reply()["id"] == 3
    born.set()
    first, second = session.engine.next(), session.engine.next()
    assert (expression_of(first), expression_of(second)) == ("a", "b")
    session.engine.answer(number(first, 1), number(second, 2))
    assert [session.reply()["id"], session.reply()["id"]] == [1, 2]


def test_an_error_of_a_step_is_the_reply_of_its_call_and_the_line_goes_on(session):
    session.send(1, "throws")
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "result": {"exceptionDetails": {"text": "boom", "stack": ""}}})
    failed = session.reply()
    assert failed["id"] == 1 and "boom" in failed["error"]["error"]["message"], failed
    session.send(2, "a")
    command = session.engine.next()
    session.engine.answer(number(command, 2))
    assert session.reply()["result"]["value"] == {"n": 2}


@pytest.mark.parametrize("how", ["refused", "connection-closed"])
def test_every_call_in_the_line_ends_with_an_error_when_its_target_goes(session, how):
    """A page, a context or a browser that closes: the engine refuses the commands, or the connection ends. No promise stays."""
    for n in (1, 2, 3):
        session.send(n, "() => %d" % n)
    commands = [session.engine.next() for _ in range(3)]
    if how == "refused":
        session.engine.answer(*[{"id": c["id"], "error": {"message": "Failed to find execution context"}} for c in commands])
    else:
        session.engine.close()
    got = [session.reply() for _ in range(3)]
    assert sorted(r["id"] for r in got) == [1, 2, 3], got
    assert all("error" in r for r in got), got


def test_an_answer_waiting_for_the_events_of_its_page_is_not_overtaken():
    """The reply waits for the events the page owes; one that owes none, come later, stays behind it."""
    from invisible_playwright._juggler.steps import StepLine
    starter = ThreadStarter(lambda why: None)
    pool = AnswerPool(lambda: starter)
    line = StepLine(lambda: starter, pool)
    owed = threading.Event()
    said = queue.Queue()

    def wait() -> None:
        assert owed.wait(BOUND_S)

    try:
        assert line.post(lambda: line.say_in_order("page", wait, lambda: said.put("first")))
        assert line.post(lambda: line.say_in_order("page", None, lambda: said.put("second")))
        assert line.post(lambda: line.say_in_order("another", None, lambda: said.put("other page")))
        assert said.get(timeout=BOUND_S) == "other page", "a page that owes events holds only its own answers"
        owed.set()
        assert [said.get(timeout=BOUND_S), said.get(timeout=BOUND_S)] == ["first", "second"]
    finally:
        owed.set()
        line.stop()
        pool.stop()
        starter.stop()
