"""The replies of `evaluate`, of the queries and of `wait_for_function` reach the client in the order the browser gave them (`_juggler.steps`).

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
import time
from types import SimpleNamespace

import pytest

from invisible_core.juggler.connection import Connection
from invisible_core.juggler.injected import CALLER_WORLD, UTILITY_WORLD, ContextDestroyed, InjectedScript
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
    params = command["params"]
    if params.get("functionDeclaration") == "eval":  # the caller's text, handed to `eval` as its argument
        return params["args"][0]["value"]
    return params.get("expression", command["method"])


class APage:
    """What a frame reads of its page here: the injected script, its frames and the calls that have written nothing yet (`Server.admit`)."""

    def wait_while_open(self, seconds):
        time.sleep(seconds)

    def __init__(self, injected, frames) -> None:
        self.injected, self.frames, self.unwritten = injected, frames, set()
        self.context = SimpleNamespace(options={})
        # A page no `close` gave a reason: an error reply asks it, and what holds it, for one (`Dispatcher.why_closed`).
        self.close_reason, self.parent = None, None

    def frame_for(self, frame_id):
        return self.frames[frame_id]


class Session:
    """A server with two frames whose caller's worlds exist, behind a real in-process transport."""

    def __init__(self) -> None:
        self.engine = Engine()
        self.server = Server()
        self.injected = InjectedScript(self.engine.connection, "session")
        # The InjectedScript of a utility world is built already: what is under test is the command that uses it.
        self.injected._script = lambda frame_id, *, timeout=30.0: (self.injected.contexts[(frame_id, UTILITY_WORLD)], "script-" + frame_id)
        self.frames = {}
        page = APage(self.injected, self.frames)
        for name in ("one", "two"):
            frame = object.__new__(FrameDispatcher)
            frame.guid = "frame@" + name
            frame.frame_id = name
            frame.server = self.server
            frame.page = page
            frame.detached = False
            frame.disposed = False
            frame.parent = None
            self.injected.contexts[(name, CALLER_WORLD)] = "context-" + name
            self.injected.contexts[(name, UTILITY_WORLD)] = "utility-" + name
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
        self.ask(identifier, "evaluateExpression", {"expression": expression, "arg": NO_ARGUMENT}, frame)

    def ask(self, identifier: int, method: str, params: dict, frame: str = "one") -> None:
        message = {"id": identifier, "guid": "frame@" + frame, "method": method, "params": params}
        self.loop.call_soon_threadsafe(self.transport.send, message)

    def reply(self) -> dict:
        """The next reply; the events (a handle being created) are passed over."""
        while True:
            message = self.replies.get(timeout=BOUND_S)
            if "id" in message:
                return message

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
    stuck = threading.Event()
    if how == "refused":
        session.engine.answer(*[{"id": c["id"], "error": {"message": "Failed to find execution context"}} for c in commands])
    else:
        session.engine.close()
    got = [session.reply() for _ in range(3)]
    assert sorted(r["id"] for r in got) == [1, 2, 3], got
    assert all("error" in r for r in got), got
    if how == "refused":
        return

    # A step that never returns (call 4, on the pool) and a call behind it in the line of its frame (5): `shutdown` ends and answers both.
    del session.injected.contexts[("two", CALLER_WORLD)]
    entered = threading.Event()

    def never(frame_id, **_):
        entered.set()
        stuck.wait(BOUND_S)
        return "context-" + frame_id

    session.injected.caller_context = never
    session.server.DEFERRED_WAIT_S = 0.1
    session.send(4, "a", frame="two")
    session.send(5, "b", frame="two")
    assert entered.wait(BOUND_S)
    ended = threading.Event()
    threading.Thread(target=lambda: (session.server.shutdown(), ended.set()), daemon=True).start()
    try:
        assert ended.wait(BOUND_S), "shutdown did not end while a step never returned"
        got = [session.reply(), session.reply()]
        assert sorted(r["id"] for r in got) == [4, 5], got
        assert all("has been closed" in r["error"]["error"]["message"] for r in got), got
    finally:
        stuck.set()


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


def nothing(command: dict) -> dict:
    return {"id": command["id"], "result": {"result": {"type": "object", "subtype": "null", "value": None}}}


def a_boolean(command: dict, value: bool) -> dict:
    return {"id": command["id"], "result": {"result": {"type": "boolean", "value": value}}}


#: The query calls of a frame: the method, its params, and what the browser answers to its one command.
QUERIES = {
    "querySelector": ({"selector": "div", "strict": False}, nothing),
    "queryCount": ({"selector": "div"}, lambda command: number(command, 3)),
    "evaluateExpression": ({"expression": "a", "arg": NO_ARGUMENT}, lambda command: number(command, 1)),
    "waitForFunction": ({"expression": "window.ready", "arg": NO_ARGUMENT, "timeout": 30000},
                        lambda command: a_boolean(command, True)),
}


@pytest.mark.parametrize("first,second", [("queryCount", "evaluateExpression"), ("querySelector", "queryCount"),
                                          ("evaluateExpression", "querySelector"), ("waitForFunction", "evaluateExpression")])
def test_the_replies_of_the_queries_reach_the_client_in_the_order_the_browser_answered(session, first, second):
    wrong = []
    for round_ in range(100):
        for identifier, method in ((1, first), (2, second)):
            session.ask(identifier, method, QUERIES[method][0])
        one, two = session.engine.next(), session.engine.next()
        session.engine.answer(QUERIES[second][1](two), QUERIES[first][1](one))
        got = (session.reply()["id"], session.reply()["id"])
        if got != (2, 1):
            wrong.append((round_, got))
    assert not wrong, "the browser answered the second call first, the client got another order in %d rounds of 100: %s" % (len(wrong), wrong[:5])


def test_every_match_is_asked_for_and_a_call_answered_before_the_last_comes_first(session):
    session.ask(1, "querySelectorAll", {"selector": "div"})
    count = session.engine.next()
    session.engine.answer(number(count, 2))
    first = session.engine.next()
    session.send(2, "a")
    other = session.engine.next()
    session.engine.answer(number(other, 1))
    assert session.reply()["id"] == 2
    session.engine.answer(nothing(first))
    session.engine.answer(nothing(session.engine.next()))
    reply = session.reply()
    assert (reply["id"], reply["result"]) == (1, {"elements": []}), reply


def test_a_wait_whose_predicate_is_false_does_not_hold_the_calls_behind_it(session):
    session.ask(1, "waitForFunction", QUERIES["waitForFunction"][0])
    session.send(2, "a")
    turn, other = session.engine.next(), session.engine.next()
    session.engine.answer(a_boolean(turn, False), number(other, 1))
    assert session.reply()["id"] == 2
    again = session.engine.next()
    assert expression_of(again) == expression_of(turn)
    session.engine.answer(a_boolean(again, True))
    reply = session.reply()
    assert reply["id"] == 1 and "handle" in reply["result"], reply


@pytest.mark.parametrize("method,operation", [("querySelector", "op_query_selector"), ("queryCount", "op_query_count"),
                                              ("querySelectorAll", "op_query_selector_all")])
def test_the_line_sends_the_commands_the_blocking_call_sends(session, method, operation):
    """The queries of the line carry their own declarations (`InjectedScript.call` of the core has no form that does not wait):
    they must stay the ones the blocking call sends."""
    params = {"selector": "div", "strict": False}

    def answer(command: dict) -> dict:
        if command["params"]["returnByValue"]:
            return number(command, 1)
        return nothing(command)

    def commands_of(start) -> list:
        sent = []
        start()
        for _ in range(2 if method == "querySelectorAll" else 1):
            command = session.engine.next()
            sent.append((command["method"], command["params"]))
            session.engine.answer(answer(command))
        return sent

    line = commands_of(lambda: session.ask(1, method, params))
    session.reply()
    frame = session.frames["one"]
    blocking = commands_of(lambda: threading.Thread(target=getattr(frame, operation), args=(params,), daemon=True).start())
    assert line == blocking


def test_the_decoding_of_an_argument_of_a_wait_does_not_hold_the_other_frames(session):
    """An argument the page has to decode takes a command and waits for it: on the pool, never on the line, whose other frames go on."""
    a_date = {"value": {"d": "2020-01-01T00:00:00.000Z"}, "handles": []}
    session.ask(1, "waitForFunction", {"expression": "arg => !!arg", "arg": a_date, "timeout": 30000}, "one")
    text = session.engine.next()
    session.engine.answer(a_function(text))
    decoding = session.engine.next()
    assert decoding["method"] == "Runtime.callFunction", decoding
    session.send(2, "b", frame="two")
    other = session.engine.next()
    assert expression_of(other) == "b", other
    session.engine.answer(number(other, 2))
    assert session.reply()["id"] == 2


def test_a_message_held_behind_a_turn_ends_with_an_error_when_the_line_stops(session):
    """A call held behind a turn still open: the session ends, the resume would come after the stop, and the call is answered all the same."""
    turn = session.transport._turns.admit({"method": "updateSubscription"}).own
    session.send(1, "a")

    async def sent():
        pass

    asyncio.run_coroutine_threadsafe(sent(), session.loop).result(BOUND_S)
    taken = threading.Event()
    assert session.server.steps.post(taken.set)
    assert taken.wait(BOUND_S)
    try:
        assert session.engine.commands.empty(), "the message was not held"
        session.server.shutdown()
        reply = session.reply()
        assert reply["id"] == 1 and "has been closed" in reply["error"]["error"]["message"], reply
    finally:
        turn.set()


@pytest.mark.parametrize("method", ["querySelector", "evalOnSelector"])
def test_a_strict_query_of_the_document_says_so_to_the_page(session, method):
    """`strict=True` reaches the injected script, which is the one that refuses a selector with several matches."""
    # Each method is sent what the protocol gives it: `querySelector` takes no function.
    sent = {"selector": "div", "strict": True}
    if method == "evalOnSelector":
        sent.update({"expression": "e => e.id", "arg": NO_ARGUMENT})
    session.ask(1, method, sent)
    command = session.engine.next()
    session.engine.answer(nothing(command))
    session.reply()
    assert command["params"]["args"][-1] == {"value": True}, command["params"]


def a_world_that_goes_once(injected):
    """`handle()` of the utility world raises `ContextDestroyed` the first time: the document moved while the script was built."""
    built, gone = injected.handle, []

    def handle(frame_id):
        if not gone:
            gone.append(frame_id)
            raise ContextDestroyed("Execution context was destroyed, most likely because of a navigation")
        return built(frame_id)

    injected.handle = handle
    return gone


def test_a_query_answers_when_the_world_goes_while_its_script_is_built(session):
    gone = a_world_that_goes_once(session.injected)
    session.ask(1, "queryCount", {"selector": "div"})
    command = session.engine.next()
    session.engine.answer(number(command, 3))
    reply = session.reply()
    assert gone == ["one"] and reply.get("result") == {"value": 3}, reply


def test_a_query_of_an_element_is_refused_when_its_world_goes(session):
    """An objectId is of the world that is gone: asking again in a new one would answer about another document."""
    a_world_that_goes_once(session.injected)
    chain = session.frames["one"]._in_utility("one", "() => 0", [{"objectId": "scope"}], True)
    step = next(chain)
    with pytest.raises(ContextDestroyed) as error:
        step.now()
    with pytest.raises(ContextDestroyed):
        chain.throw(error.value)

