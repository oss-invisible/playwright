"""A command that the engine answers is replied to at that point of the engine's stream: what the engine says after it reaches the
client after the reply. So is a call whose reply waits for something the engine says after its answer: the reply leaves where the engine
said what decides it.

⛔ WHAT WENT WRONG. The reader says an event as soon as it reads it, while the thread that sent the command still has to wake up to write
the reply: with the two in one read of the pipe, the client could hear the event first. Playwright's server writes a reply in the turn of
the engine's message, so its client hears them in the engine's order.

Each case holds back the thread that waits for the engine's reply until the reader has heard the event written after it.

Known-bad: a reply written by the thread that sent the command, whenever that thread wakes.
"""
from __future__ import annotations

import asyncio
import functools
import json
import os
import queue
import re
import threading
import time
from types import SimpleNamespace
from typing import Any, List

import pytest

from invisible_core.juggler import PageActs, waiting
from invisible_core.juggler import connection as juggler
from invisible_core.juggler.actions import Actions
from invisible_core.juggler.injected import CALLER_WORLD, UTILITY_WORLD, InjectedScript
from invisible_core.juggler.lifecycle import Lifecycle

from invisible_playwright._juggler import remote
from invisible_playwright._juggler.dispatcher import NO_REPLY_METHODS, Dispatcher, Server, may_answer_later
from invisible_playwright._juggler.server import (ArtifactDispatcher, BrowserContextDispatcher,
                                                  BrowserDispatcher, ElementHandleDispatcher, FrameDispatcher,
                                                  JugglerServer, LocalUtilsDispatcher, PageDispatcher,
                                                  RequestDispatcher, ResponseDispatcher, _note_the_writes_of)
from invisible_playwright._juggler.transport import InProcessTransport
from invisible_playwright._juggler.web_sockets import PageWebSockets
from test_a_closed_context_leaves_nothing_in_the_registry import ScriptedJuggler
from test_evaluate_replies_keep_the_order_of_the_browser import BOUND_S, NO_ARGUMENT, Engine, Session, number

pytestmark = pytest.mark.unit


class _Session:
    """A server with one context and one page over a real connection to a scripted engine, answered by the client's own transport."""

    def __init__(self) -> None:
        self.engine = Engine()
        connection = self.engine.connection
        _note_the_writes_of(connection)
        server = self.server = Server()
        context = BrowserContextDispatcher.__new__(BrowserContextDispatcher)
        context.server, context.guid, context.parent, context.disposed = server, "browsercontext@1", None, False
        context.browser, context.context_id = SimpleNamespace(conn=connection), "context-1"
        page = PageDispatcher.__new__(PageDispatcher)
        page.server, page.guid, page.parent, page.disposed = server, "page@1", context, False
        page.context, page.session = context, "session"
        page.injected = InjectedScript(connection, "session")
        page.lifecycle = Lifecycle(connection, "session")
        page.crashed, page._announced_closed = False, False
        page.actions, page.pointer = Actions(connection, "session", None, page.injected, acts=PageActs(1)), None
        page._calls_waiting, page._binding_ends = {}, {}
        page.web_sockets = PageWebSockets(page)    # the product's own: every Network event is shown to it first
        server.register(context)
        server.register(page)
        self.page = page
        self.heard = threading.Event()

        def says(name: str, params: dict, session: Any) -> None:
            if name == "Runtime.console" and not params.get("args"):    # one with arguments is for the case that sends it
                page.emit("console", {})
                self.heard.set()

        connection.add_listener(says)
        self.client: queue.Queue = queue.Queue()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.transport = self._on_the_loop(self._connect())

    async def _connect(self) -> InProcessTransport:
        transport = InProcessTransport(self.loop, self.server)
        transport.on_message = self.client.put
        await transport.connect()
        return transport

    def _on_the_loop(self, coroutine: Any) -> Any:
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(BOUND_S)

    def ask(self, guid: str, method: str, params: dict) -> None:
        message = {"id": 1, "guid": guid, "method": method, "params": params}
        self.loop.call_soon_threadsafe(self.transport.send, message)

    def heard_by_the_client(self, count: int) -> List[str]:
        out = []
        for _ in range(count):
            message = self.client.get(timeout=BOUND_S)
            out.append(message.get("method") or ("error" if "error" in message else "reply"))
        return out

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.transport.request_stop)
        self._on_the_loop(self.transport.wait_until_stopped())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.engine.close()


@pytest.fixture
def session():
    made = _Session()
    yield made
    made.close()


class _Gate:
    """Closed until `open`. A bare lock, not an event: it stands for a thread that the system wakes late, which is not a wait of the
    product, so the watch of `_place_watch` must not see it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._lock.acquire()

    def set(self) -> None:
        self._lock.release()

    def wait(self, timeout: float) -> bool:
        passed = self._lock.acquire(timeout=timeout)
        if passed:
            self._lock.release()
        return passed


@pytest.fixture
def held_back(monkeypatch):
    """The thread that waits for a reply of the engine goes on only once `gate` is set."""
    gate = _Gate()
    wait = juggler.PendingReply.wait

    def late(self: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return wait(self, *args, **kwargs)
        finally:
            assert gate.wait(BOUND_S)

    monkeypatch.setattr(juggler.PendingReply, "wait", late)
    return gate


EVENT = {"method": "Runtime.console", "params": {}, "sessionId": "session"}

#: (guid, method, params, what the engine answers, what the client hears)
COMMANDS = {
    "page.bringToFront": ("page@1", "bringToFront", {}, {}, ["reply", "console"]),
    "page.emulateMedia": ("page@1", "emulateMedia", {"colorScheme": "dark"}, {}, ["reply", "console"]),
    "page.addInitScript": ("page@1", "addInitScript", {"source": "1"}, {}, ["__create__", "reply", "console"]),
    "context.cookies": ("browsercontext@1", "cookies", {}, {"cookies": []}, ["reply", "console"]),
    "context.grantPermissions": ("browsercontext@1", "grantPermissions", {"permissions": ["geolocation"]}, {},
                                 ["reply", "console"]),
    "page.keyboardDown": ("page@1", "keyboardDown", {"key": "a"}, {}, ["reply", "console"]),
    "page.keyboardInsertText": ("page@1", "keyboardInsertText", {"text": "a"}, {}, ["reply", "console"]),
    "page.mouseDown": ("page@1", "mouseDown", {}, {}, ["reply", "console"]),
}


@pytest.mark.parametrize("name", sorted(COMMANDS))
def test_the_reply_reaches_the_client_before_what_the_engine_said_after_it(session, held_back, name):
    guid, method, params, result, expected = COMMANDS[name]
    session.ask(guid, method, params)
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "result": result}, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    held_back.set()
    assert session.heard_by_the_client(len(expected)) == expected


def test_an_error_of_the_engine_keeps_the_same_place(session, held_back):
    session.ask("page@1", "bringToFront", {})
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "error": {"message": "no"}}, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    held_back.set()
    assert session.heard_by_the_client(2) == ["error", "console"]


class _PageOfFrames(Dispatcher):
    """The page of the frames of `Session`, with lanes of its own: what a frame reads of its page, and `of_page`, which the way out asks."""

    TYPE = "Page"

    def of_page(self) -> Dispatcher:
        return self

    def wait_while_open(self, seconds: float) -> None:
        time.sleep(seconds)

    def frame_for(self, frame_id: str) -> Any:
        return self.frames[frame_id]


@pytest.fixture
def frames():
    """`Session`, with the writes of its calls noted and its frames in a page the way out can tell the lanes of."""
    made = Session()
    _note_the_writes_of(made.engine.connection)
    page = made.page = _PageOfFrames.__new__(_PageOfFrames)
    page.server, page.guid, page.parent, page.disposed = made.server, "page@1", None, False
    page.injected, page.frames, page.unwritten = made.injected, made.frames, set()
    page.context = SimpleNamespace(options={})      # a call that says no `strict` reads its context's `strictSelectors`
    made.server.register(page)
    for frame in made.frames.values():
        frame.page = page
    made.heard = threading.Semaphore(0)

    def says(name: str, params: dict, session: Any) -> None:
        if name == "Runtime.console":
            page.emit("console", {})
            made.heard.release()

    made.engine.connection.add_listener(says)
    yield made
    made.end()


def _heard(session: Session, count: int) -> List[str]:
    out = []
    for _ in range(count):
        message = session.replies.get(timeout=BOUND_S)
        out.append(message.get("method") or ("error" if "error" in message else "reply"))
    return out


class _Permits:
    """Each `set` lets one `wait` pass, also when it comes before the one that the set before it lets pass was taken. A
    `SimpleQueue`, not a semaphore, for the reason of `_Gate`."""

    def __init__(self) -> None:
        self._let: queue.SimpleQueue = queue.SimpleQueue()

    def set(self) -> None:
        self._let.put(None)

    def wait(self, timeout: float) -> bool:
        try:
            self._let.get(timeout=timeout)
        except queue.Empty:
            return False
        return True


def _hold_the_line(session: Session) -> _Gate:
    """The line of the chains stands still behind what is queued on it now, until the gate is set."""
    gate = _Gate()
    session.server.steps.post(functools.partial(gate.wait, BOUND_S))
    return gate


def test_the_reply_of_a_chain_reaches_the_client_before_what_the_engine_said_after_it(frames):
    frames.send(1, "a")
    command = frames.engine.next()
    line = _hold_the_line(frames)
    frames.engine.answer(number(command, 1), EVENT)
    assert frames.heard.acquire(timeout=BOUND_S), "the reader never heard the event"
    line.set()
    assert _heard(frames, 2) == ["reply", "console"]


def test_a_click_is_replied_to_where_its_last_command_answered(session, monkeypatch):
    """A click is a move, then a press and a release written as one stroke, neither waiting for the answer of the other: the reply
    takes the place of the answer of the last one, and what the engine said after the earlier ones reaches the client while the click
    goes on."""
    permits = _Permits()
    wait = juggler.PendingReply.wait

    def late(self: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return wait(self, *args, **kwargs)
        finally:
            assert permits.wait(BOUND_S)

    monkeypatch.setattr(juggler.PendingReply, "wait", late)
    session.page.frame = FrameDispatcher.__new__(FrameDispatcher)    # the product's own: a click of the page reads its parameters as its main frame does
    session.ask("page@1", "mouseClick", {"x": 1, "y": 2})
    for _ in ("move", "press", "release"):
        command = session.engine.next()
        session.heard.clear()
        session.engine.answer({"id": command["id"], "result": {}}, EVENT)
        assert session.heard.wait(BOUND_S), "the reader never heard the event"
        permits.set()
    assert session.heard_by_the_client(4) == ["console", "console", "reply", "console"]


def test_a_stroke_answered_out_of_order_takes_its_place_when_every_reply_is_in(session):
    """The press and the release of a click are written as one stroke, and the engine need not answer them in the order it was asked: a
    movement that is not yet a drag waits for the page outside the engine's queue, the ones after it do not. While the press is out
    the call still waits for it, so the answer of the release holds nothing back; the place of the reply is where the last one came in."""
    session.page.frame = FrameDispatcher.__new__(FrameDispatcher)
    session.ask("page@1", "mouseClick", {"x": 1, "y": 2})
    move = session.engine.next()
    session.engine.answer({"id": move["id"], "result": {}})
    press, release = session.engine.next(), session.engine.next()
    session.engine.answer({"id": release["id"], "result": {}}, EVENT)
    assert session.heard_by_the_client(1) == ["console"]
    session.engine.answer({"id": press["id"], "result": {}}, EVENT)
    assert session.heard_by_the_client(2) == ["reply", "console"]


#: a command the server polls with: (what it is asked of, params, the reading that holds it back, the reading that ends it)
POLLS = {
    "innerText": ("frame", {"selector": "#x", "timeout": 30000}, {"found": False, "value": ""}, {"found": True, "value": "text"}),
    "expect": ("frame", {"expression": "to.be.visible", "isNot": False, "timeout": 30000}, {"matches": False}, {"matches": True}),
    "waitForElementState": ("element", {"state": "visible", "timeout": 30000}, {"ok": False}, {"ok": True}),
}


@pytest.mark.parametrize("method", sorted(POLLS))
def test_a_poll_holds_no_place_between_two_probes_and_is_replied_to_where_the_last_one_answered(frames, monkeypatch, method):
    asked_of, params, not_yet, done = POLLS[method]
    guid = "frame@one"
    if asked_of == "element":
        guid = ElementHandleDispatcher(frames.server, frames.frames["one"], "object-1").guid
        assert _heard(frames, 1) == ["__create__"]
    permits = _Permits()
    wait = juggler.PendingReply.wait

    def late(self: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return wait(self, *args, **kwargs)
        finally:
            assert permits.wait(BOUND_S)

    monkeypatch.setattr(juggler.PendingReply, "wait", late)
    message = {"id": 1, "guid": guid, "method": method, "params": params}
    frames.loop.call_soon_threadsafe(frames.transport.send, message)
    for value in (not_yet, done):
        command = frames.engine.next()
        frames.engine.answer({"id": command["id"], "result": {"result": {"type": "object", "value": value}}}, EVENT)
        assert frames.heard.acquire(timeout=BOUND_S), "the reader never heard the event"
        permits.set()
    assert _heard(frames, 3) == ["console", "reply", "console"]


@pytest.mark.parametrize("line", [True, False], ids=["on the line", "on a thread of the pool"])
def test_a_wait_for_function_holds_no_place_between_two_turns(frames, monkeypatch, line):
    """Falsy, then truthy: what the engine said after the first turn reaches the client while the call goes on, and what it said after
    the last one reaches it after the reply. With no line to walk on, the same chain runs on a thread of the pool."""
    if not line:
        monkeypatch.setattr(frames.server.steps, "run", lambda *args: False)
    frames.ask(1, "waitForFunction", {"expression": "window.ready", "arg": NO_ARGUMENT, "timeout": 30000})
    for value in (0, 1):
        command = frames.engine.next()
        gate = _hold_the_line(frames) if line else _Gate()
        frames.engine.answer(number(command, value), EVENT)
        assert frames.heard.acquire(timeout=BOUND_S), "the reader never heard the event"
        gate.set()
    assert _heard(frames, 4) == ["console", "__create__", "reply", "console"]


def test_a_reply_that_waits_for_what_the_page_owes_holds_no_place(frames):
    """The reply of a command of a page waits for the events the page owes, which another thread says: they are not held behind it."""
    owed = threading.Event()
    frames.send(1, "a")
    command = frames.engine.next()
    frames.page.events_owed = lambda: functools.partial(owed.wait, BOUND_S)
    frames.engine.answer(number(command, 1), EVENT)
    assert _heard(frames, 1) == ["console"]
    owed.set()
    assert _heard(frames, 1) == ["reply"]


# A PLACE NOBODY IS LEFT TO FILL HOLDS NOTHING BACK: whatever ends the one who was to fill it, its page goes on.


class _Killed(BaseException):
    """What no `except Exception` of the server catches."""


def _killed_as_the_reply_is_read(monkeypatch) -> None:
    """The thread that waits for a reply of the engine dies once it has it: after the reader took the place of the answer."""
    wait = juggler.PendingReply.wait

    def killed(self: Any, *args: Any, **kwargs: Any) -> Any:
        wait(self, *args, **kwargs)
        raise _Killed

    monkeypatch.setattr(juggler.PendingReply, "wait", killed)


def _the_page_goes_on(session: _Session) -> None:
    session.page.emit("console", {})
    assert session.heard_by_the_client(1) == ["console"]


def test_a_call_killed_on_the_worker_that_took_it_leaves_no_place_held(session, monkeypatch):
    _killed_as_the_reply_is_read(monkeypatch)
    ended: queue.Queue = queue.Queue()

    def call() -> None:
        try:
            with may_answer_later():
                session.server.handle({"id": 1, "guid": "page@1", "method": "emulateMedia", "params": {"colorScheme": "dark"}})
        except _Killed as error:
            ended.put(error)

    threading.Thread(target=call, daemon=True).start()
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "result": {}})
    ended.get(timeout=BOUND_S)
    _the_page_goes_on(session)


def test_a_call_killed_on_the_thread_that_answers_it_leaves_no_place_held(session, monkeypatch):
    _killed_as_the_reply_is_read(monkeypatch)
    ended: queue.Queue = queue.Queue()
    monkeypatch.setattr(threading, "excepthook", ended.put)
    session.ask("page@1", "bringToFront", {})
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "result": {}})
    assert ended.get(timeout=BOUND_S).exc_type is _Killed
    _the_page_goes_on(session)


def test_a_reply_that_waits_holds_nothing_while_no_thread_is_free_for_it(session, monkeypatch):
    jobs: queue.Queue = queue.Queue()
    monkeypatch.setattr(session.server.answer_pool, "submit", lambda job, could_not_start: jobs.put(job) is None)
    session.page.events_owed = lambda: lambda: None
    session.ask("page@1", "emulateMedia", {"colorScheme": "dark"})
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "result": {}})
    job = jobs.get(timeout=BOUND_S)
    _the_page_goes_on(session)
    job()
    assert session.heard_by_the_client(1) == ["reply"]


def test_a_chain_whose_reply_cannot_be_worked_out_leaves_no_place_held(frames, monkeypatch):
    def broken() -> None:
        raise RuntimeError("no")

    # A call that broke is never ended: the shutdown of the fixture does not wait for it.
    monkeypatch.setattr(frames.server, "DEFERRED_WAIT_S", 0.0)
    frames.send(1, "a")
    command = frames.engine.next()
    line = _hold_the_line(frames)
    frames.page.events_owed = broken
    frames.engine.answer(number(command, 1), EVENT)
    assert frames.heard.acquire(timeout=BOUND_S), "the reader never heard the event"
    line.set()
    assert _heard(frames, 1) == ["console"]


def test_a_session_that_ends_before_a_chain_takes_its_answer_leaves_no_place_held(frames):
    frames.send(1, "a")
    command = frames.engine.next()
    line = _hold_the_line(frames)
    frames.server.steps.stop()
    frames.engine.answer(number(command, 1), EVENT)
    assert frames.heard.acquire(timeout=BOUND_S), "the reader never heard the event"
    line.set()
    assert _heard(frames, 2) == ["error", "console"]


@pytest.mark.parametrize("answered", [False, True], ids=["before the answer", "after the answer, before the reply is written"])
def test_a_pipe_that_closes_leaves_no_place_held(session, held_back, answered):
    session.ask("page@1", "bringToFront", {})
    command = session.engine.next()
    if answered:
        session.engine.answer({"id": command["id"], "result": {}}, EVENT)
        assert session.heard.wait(BOUND_S), "the reader never heard the event"
    session.engine.close()
    held_back.set()
    expected = ["reply", "console"] if answered else ["error"]
    assert session.heard_by_the_client(len(expected)) == expected
    _the_page_goes_on(session)


def test_a_pipe_that_closes_under_a_command_is_waited_for_with_no_place_held(session, a_place_is_filled_without_waiting):
    """A closed pipe is no answer of the engine, and no place is taken for it: whoever waited for the reply goes on to wait for the
    browser's last lines (`PendingReply.closed`), on another pipe that may not have ended yet. The reply of a binding still on its way
    as its browser closed held its place over that wait (linux, `test_expose_binding_e2e`, 26/12)."""
    read, write = os.pipe()
    # The browser has not closed its output yet: its end is waited for, up to `ProcessOutput.DRAIN`.
    session.engine.connection.output = juggler.ProcessOutput(os.fdopen(read, "rb"))
    session.ask("page@1", "bringToFront", {})
    session.engine.next()
    session.engine.close()
    assert session.heard_by_the_client(1) == ["error"]
    os.close(write)
    assert a_place_is_filled_without_waiting == []
    _the_page_goes_on(session)


def test_a_page_that_closes_while_a_reply_is_on_its_way_says_so_after_it(session, held_back):
    session.ask("page@1", "bringToFront", {})
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "result": {}}, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    session.page.emit("close", {})
    session.page.dispose()
    held_back.set()
    assert session.heard_by_the_client(4) == ["reply", "console", "close", "__dispose__"]


#: Every method of the protocol whose reply is not placed by the engine's answer, under the reason why. A method is in the set of its
#: type (`IN_ENGINE_ORDER`) or here: a new one is red until somebody says which of the two it is.
ELSEWHERE = {
    "sends nothing to the engine: answered from what the client's side holds, or refused": """
        APIRequestContext.dispose Frame.drop Frame.registerSelectorEngine BrowserContext.registerSelectorEngine
        BrowserContext.setExtraHTTPHeaders BrowserContext.setWebSocketInterceptionPatterns BrowserContext.createTempFiles BrowserContext.pause
        LocalUtils.traceDiscarded Page.clearConsoleMessages Page.clearPageErrors
        Page.screencastFrameAck Request.failure Request.rawRequestHeaders Response.httpVersion Response.rawResponseHeaders
        Response.securityDetails Response.serverAddr Stream.close Stream.read WritableStream.close WritableStream.write
        Tracing.tracingStop Tracing.tracingStopChunk""",
    "asks the engine for what nobody listened for, then answered from what the client's side holds":
        "Page.consoleMessages Page.pageErrors Page.requests",
    "writes its command and waits for no answer of it": "ElementHandle.dispose",
    "answered by the reader of the pipe (`AnsweredByTheReader`)": """
        Route.abort Route.continue Route.fulfill Route.redirectNavigationRequest Dialog.accept Dialog.dismiss""",
    "the reply waits for something no message of the engine says": """
        Browser.close Frame.waitForTimeout Artifact.saveAs""",
    "brings up a browser, which no message of an engine that already runs places": """
        BrowserType.launch BrowserType.launchPersistentContext""",
    "refused before it sends anything: the client has no touch": "ElementHandle.tap Frame.tap Page.touchscreenTap",
}


def _types(of: type = Dispatcher):
    for kind in of.__subclasses__():
        if kind.__module__.startswith("invisible_playwright._juggler"):
            yield kind
        yield from _types(kind)


#: Written without waiting for its command (`SENT_AT_ONCE`) and placed all the same: its reply is decided by a later message of the
#: engine, and whoever answers it runs with the context of the call, so the place is filled.
SENT_AT_ONCE_AND_PLACED = {("Page", "close")}


def test_every_method_is_either_placed_by_the_engine_or_listed_with_why_not():
    listed = [method for methods in ELSEWHERE.values() for method in methods.split()]
    assert len(listed) == len(set(listed)), "a method is listed under two reasons"
    replied, placed, unplaced = set(), set(), set()
    for kind in set(_types()):
        methods = set(kind.METHODS) - NO_REPLY_METHODS
        assert kind.IN_ENGINE_ORDER <= set(kind.METHODS), kind.__name__
        # A command written without waiting for it has its reply said elsewhere: a place taken for one would be filled by nobody.
        at_once = {(kind.TYPE, method) for method in kind.IN_ENGINE_ORDER & set(kind.SENT_AT_ONCE)}
        assert at_once <= SENT_AT_ONCE_AND_PLACED, kind.__name__
        for method in methods:
            name = "%s.%s" % (kind.TYPE, method)
            replied.add(name)
            (placed if method in kind.IN_ENGINE_ORDER else unplaced).add(name)
    assert not set(listed) - replied, "listed and not a method with a reply: %s" % sorted(set(listed) - replied)
    assert not set(listed) & placed, "listed and placed by the engine too: %s" % sorted(set(listed) & placed)
    assert not unplaced - set(listed), "neither placed nor listed: %s" % sorted(unplaced - set(listed))


def test_a_read_made_again_in_the_next_world_of_its_frame_holds_no_place_while_it_waits_for_it(frames):
    """`title` is a read the core makes itself. The engine refuses it because its world has gone, and the refusal takes the place of the
    reply; the core then waits for the next world of the frame (the real `InjectedScript`, which says that it is going to wait). What the
    engine said meanwhile reaches the client."""
    frames.ask(1, "title", {})
    refused = frames.engine.next()
    frames.engine.answer({"id": refused["id"], "error": {"message": "Failed to find execution context with id = utility-one"}}, EVENT)
    assert _heard(frames, 1) == ["console"]
    asked = frames.engine.next()        # the frame has no world to run in: the core asks the engine to make one
    assert (asked["method"], asked["params"]) == ("Runtime.ensureExecutionContext", {"frameId": "one", "worldName": UTILITY_WORLD})
    frames.engine.answer({"id": asked["id"], "result": {}})
    frames.injected._on_event("Runtime.executionContextCreated",
                              {"executionContextId": "utility-one-next", "auxData": {"frameId": "one", "name": UTILITY_WORLD}})
    again = frames.engine.next()
    assert again["params"]["executionContextId"] == "utility-one-next"
    frames.engine.answer({"id": again["id"], "result": {"result": {"type": "string", "value": "a title"}}})
    assert _heard(frames, 1) == ["reply"]


def _a_browser_above(session: _Session) -> BrowserDispatcher:
    """The browser of the session's context and page, enough of the three for `Browser.close` to run as the product runs it."""
    browser = BrowserDispatcher.__new__(BrowserDispatcher)
    browser.server, browser.guid, browser.parent, browser.disposed = session.server, "browser@1", None, False
    browser.conn = session.engine.connection
    browser._persona_watcher, browser._persona_token = None, object()
    browser._enable_wait, browser._startup_failure_said = (lambda: None), False     # a browser whose startup has ended
    browser._end_lock, browser._end_claimed = threading.Lock(), False
    browser._targets_lock, browser._adoptions, browser._artifacts = threading.RLock(), {}, {}
    session.server.register(browser)
    page = session.page
    context = page.context
    context.parent = context.browser = browser
    context.closing, context.pages, context._announced_closed = False, [page], False
    context._announce_lock = threading.RLock()
    context.released = lambda: None
    page._close_lock = threading.RLock()
    page._ended = threading.Event()
    page._detach_listeners = page.released = lambda: None
    browser.contexts = [context]
    browser.released = lambda: None
    return browser


def test_the_browser_says_it_closed_after_all_that_its_contexts_say(session, held_back, monkeypatch):
    """The reply and the `close` of the browser speak of no page and no context: they waited for none, and the client was told that the
    browser was closed while the `close` of a page and of its context were still behind a reply on its way. A client that stops its
    connection on that answer never hears them."""
    browser = _a_browser_above(session)
    monkeypatch.setattr(browser.conn, "close", lambda *args, **kwargs: None)    # the engine of the test ends with the test
    replied = threading.Event()
    send = session.server.way_out.send

    def watched(deliver: Any, message: dict, about: Any = None) -> None:
        send(deliver, message, about)
        if about is browser and "method" not in message:
            replied.set()

    monkeypatch.setattr(session.server.way_out, "send", watched)
    session.ask("page@1", "bringToFront", {})
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "result": {}}, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    session.ask("browser@1", "close", {})
    assert replied.wait(BOUND_S), "Browser.close was never replied to"
    held_back.set()
    assert session.heard_by_the_client(9) == ["reply", "console", "close", "__dispose__", "close", "__dispose__", "close",
                                              "__dispose__", "reply"]


#: what a context says as it closes: the `close` of its page and its `__dispose__`, then its own
THE_CONTEXT_CLOSED = ["close", "__dispose__", "close", "__dispose__"]


def test_a_context_says_it_closed_before_its_reply_which_leaves_where_the_engine_answered(session, held_back):
    """`Browser.removeBrowserContext` is answered once the pages of the context are gone: the call says their `close` and the context's
    before its reply. What the engine says of the context after its answer, and before the call has said its end, comes before that end:
    after it the client has dropped the context, and it throws on a message that names what it dropped.

    The error of a call that waits for a command of one of those pages, or for a condition of it, stands after that page's `close`
    and `__dispose__` (`test_a_context_closed_under_a_command_says_the_error_of_it_after_the_close_of_its_page`,
    `test_the_error_of_a_wait_on_a_page_that_closed_stands_after_its_close`)."""
    _a_browser_above(session)
    session.ask("browsercontext@1", "close", {})
    command = session.engine.next()
    assert command["method"] == "Browser.removeBrowserContext"
    session.engine.answer({"id": command["id"], "result": {}}, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    held_back.set()
    assert session.heard_by_the_client(6) == ["console"] + THE_CONTEXT_CLOSED + ["reply"]


@pytest.mark.parametrize("answered", [False, True], ids=["before the answer", "after the answer, before the reply is written"])
def test_a_context_closed_as_the_pipe_closes_says_so_and_leaves_no_place_held(session, held_back, answered,
                                                                              a_place_is_filled_without_waiting):
    """The browser can end under the close of a context: what closed is said, the call is replied to, and no place stays taken, not
    even while the browser's last lines are waited for."""
    read, write = os.pipe()
    session.engine.connection.output = juggler.ProcessOutput(os.fdopen(read, "rb"))
    browser = _a_browser_above(session)
    session.ask("browsercontext@1", "close", {})
    command = session.engine.next()
    if answered:
        session.engine.answer({"id": command["id"], "result": {}}, EVENT)
        assert session.heard.wait(BOUND_S), "the reader never heard the event"
    session.engine.close()
    held_back.set()
    expected = (["console"] if answered else []) + THE_CONTEXT_CLOSED + ["reply"]
    assert session.heard_by_the_client(len(expected)) == expected
    os.close(write)
    assert a_place_is_filled_without_waiting == []
    # A message of the browser waits for any place still taken below it.
    browser.emit("console", {})
    assert session.heard_by_the_client(1) == ["console"]


# A CALL WHOSE REPLY WAITS FOR WHAT THE ENGINE SAYS AFTER ITS ANSWER is replied to where the engine said what decides it. Each case holds
# the thread of the call back once it has done all it does: what the engine said after the deciding message reaches the client after
# the reply all the same.


def _engine(method: str, **params: Any) -> dict:
    return {"method": method, "params": params, "sessionId": "session"}


ATTACHED = _engine("Page.frameAttached", frameId="F1")
STARTED = _engine("Page.navigationStarted", frameId="F1", navigationId="N2")
COMMITTED = _engine("Page.navigationCommitted", frameId="F1", navigationId="N2", url="http://x/")
LOADED = _engine("Page.eventFired", frameId="F1", name="load")


def _on_the_engine(session: _Session, name: str, do: Any) -> None:
    """`do(params)` for each message of the engine called `name`."""
    def says(said: str, params: dict, of: Any) -> None:
        if said == name:
            do(params)

    session.engine.connection.add_listener(says)


def _the_reader_has_read(session: _Session, *messages: dict) -> None:
    read = threading.Event()
    _on_the_engine(session, "Test.read", lambda params: read.set())
    session.engine.answer(*messages, _engine("Test.read"))
    assert read.wait(BOUND_S), "the reader never read them"


def _past_what_was_made(session: _Session) -> None:
    """Reads what the client was told of the objects the case made."""
    session.page.emit("built", {})
    while session.heard_by_the_client(1) != ["built"]:
        pass


def _a_frame(session: _Session) -> FrameDispatcher:
    """The main frame of the page, attached."""
    page = session.page
    page.context.options, page._navigation_requests = {}, {}
    page.frame = FrameDispatcher(session.server, page, "F1")
    page.frames, page.main_frame_id = {"F1": page.frame}, "F1"
    _the_reader_has_read(session, ATTACHED)
    return page.frame


def _held_after(monkeypatch, kind: type, name: str):
    """`kind.name` returns only once `gate` is set: a thread that the system wakes late, with what it had to do done."""
    ended, gate = threading.Event(), _Gate()
    call = getattr(kind, name)

    def late(*args: Any, **kwargs: Any) -> Any:
        try:
            return call(*args, **kwargs)
        finally:
            ended.set()
            assert gate.wait(BOUND_S)

    monkeypatch.setattr(kind, name, late)
    return ended, gate


def _asleep(monkeypatch) -> threading.Event:
    """Set once a wait of the server says that it goes to sleep: what it waits for is registered."""
    asleep, say = threading.Event(), waiting.about_to_wait

    def said(*args: Any, **kwargs: Any) -> Any:
        say(*args, **kwargs)
        asleep.set()

    monkeypatch.setattr(waiting, "about_to_wait", said)
    return asleep


def test_a_goto_is_replied_to_where_the_engine_committed_it(session, monkeypatch):
    frame = _a_frame(session)
    _past_what_was_made(session)
    _, gate = _held_after(monkeypatch, FrameDispatcher, "op_goto")
    session.ask(frame.guid, "goto", {"url": "http://x/", "timeout": 30000})
    navigate = session.engine.next()
    session.engine.answer({"id": navigate["id"], "result": {"navigationId": "N2"}}, STARTED, COMMITTED, LOADED, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    gate.set()
    assert session.heard_by_the_client(2) == ["reply", "console"]


HISTORY = {"reload": {}, "goBack": {"success": True}, "goForward": {"success": True}}


@pytest.mark.parametrize("method", sorted(HISTORY))
def test_a_move_in_the_history_is_replied_to_where_the_engine_committed_it(session, monkeypatch, method):
    _a_frame(session)
    _the_reader_has_read(session, _engine("Page.navigationStarted", frameId="F1", navigationId="N1"),
                         _engine("Page.navigationCommitted", frameId="F1", navigationId="N1", url="http://x/1"), LOADED)
    _past_what_was_made(session)
    _, gate = _held_after(monkeypatch, PageDispatcher, "_history")
    session.ask("page@1", method, {"timeout": 30000})
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "result": HISTORY[method]}, STARTED, COMMITTED, LOADED, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    gate.set()
    assert session.heard_by_the_client(2) == ["reply", "console"]


def test_set_content_is_replied_to_where_the_new_document_reached_its_state(session, monkeypatch):
    frame = _a_frame(session)
    _the_reader_has_read(session, _engine("Runtime.executionContextCreated", executionContextId="caller-F1",
                                          auxData={"frameId": "F1", "name": CALLER_WORLD}))
    session.page._set_content_markers = {}
    _on_the_engine(session, "Runtime.console",
                   lambda params: params.get("args") and session.page._on_juggler_event("Runtime.console", params))
    _past_what_was_made(session)
    _, gate = _held_after(monkeypatch, FrameDispatcher, "op_set_content")
    session.ask(frame.guid, "setContent", {"html": "<p>", "timeout": 30000})
    evaluation = session.engine.next()
    marker = re.search(r"--set-content--[0-9a-f]+", json.dumps(evaluation["params"])).group(0)
    session.engine.answer(_engine("Runtime.console", type="debug", args=[{"value": marker}]),
                          {"id": evaluation["id"], "result": {"result": {"type": "undefined"}}}, LOADED, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    gate.set()
    assert session.heard_by_the_client(2) == ["reply", "console"]


def _a_request(session: _Session) -> RequestDispatcher:
    """A request of the main frame, on its way, which the page hears the engine about."""
    _a_frame(session)
    page = session.page
    page._requests = {"R1": RequestDispatcher(session.server, page, {"requestId": "R1", "url": "http://x/"}, None)}
    for name in ("Network.responseReceived", "Network.requestFinished"):
        _on_the_engine(session, name, functools.partial(page._on_juggler_event, name))
    assert page._requests["R1"].channel          # the client knows it, as after its `request` event
    return page._requests["R1"]


RESPONDED = _engine("Network.responseReceived", requestId="R1", status=200, statusText="OK", headers=[])
FINISHED = _engine("Network.requestFinished", requestId="R1", protocolVersion="h2")


def test_the_response_of_a_request_is_replied_to_where_the_engine_said_it(session, monkeypatch):
    request = _a_request(session)
    _past_what_was_made(session)
    asleep = _asleep(monkeypatch)
    _, gate = _held_after(monkeypatch, RequestDispatcher, "op_response")
    session.ask(request.guid, "response", {})
    assert asleep.wait(BOUND_S), "the call never waited"
    session.engine.answer(RESPONDED, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    gate.set()
    assert session.heard_by_the_client(4) == ["__create__", "response", "reply", "console"]


def test_the_sizes_of_a_response_are_replied_to_where_the_engine_finished_it(session, monkeypatch):
    request = _a_request(session)
    _the_reader_has_read(session, RESPONDED)
    _past_what_was_made(session)
    asleep = _asleep(monkeypatch)
    _, gate = _held_after(monkeypatch, ResponseDispatcher, "op_sizes")
    session.ask(request.response.guid, "sizes", {})
    assert asleep.wait(BOUND_S), "the call never waited"
    session.engine.answer(FINISHED, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    gate.set()
    assert session.heard_by_the_client(3) == ["requestFinished", "reply", "console"]


@pytest.mark.parametrize("method, op", [("failure", "op_failure"), ("pathAfterFinished", "op_path_after_finished")])
def test_what_a_download_says_once_finished_is_replied_to_where_the_engine_finished_it(session, monkeypatch, tmp_path,
                                                                                      method, op):
    browser = _a_browser_above(session)
    artifact = ArtifactDispatcher(session.server, session.page.context, "u1", str(tmp_path / "u1"))
    browser._artifacts["u1"] = artifact
    browser._download_contexts, browser._finished_early = {}, {}
    _on_the_engine(session, "Browser.downloadFinished", browser._on_download_finished)
    _past_what_was_made(session)
    asleep = _asleep(monkeypatch)
    _, gate = _held_after(monkeypatch, ArtifactDispatcher, op)
    session.ask(artifact.guid, method, {})
    assert asleep.wait(BOUND_S), "the call never waited"
    session.engine.answer({"method": "Browser.downloadFinished", "params": {"uuid": "u1"}}, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    gate.set()
    assert session.heard_by_the_client(2) == ["reply", "console"]


def _a_page_the_engine_can_close(session: _Session) -> BrowserDispatcher:
    """`_a_browser_above`, with what the browser does when the engine detaches the page."""
    browser = _a_browser_above(session)
    page = session.page
    del page._detach_listeners    # the product's own: a page that closes stops listening, its lifecycle first
    page.target_id = "t"
    page._screencast_lock, page._screencast_id, page._screencast_starting = threading.Lock(), None, False
    browser._page_targets, browser._gone_openers = {"t": page}, {}
    browser._sessions_ready, browser._sessions = threading.Lock(), {}
    browser._buffer_lock, browser._buffered, browser._live = threading.Lock(), {}, set()
    _on_the_engine(session, "Browser.detachedFromTarget",
                   lambda params: browser._handle_detach(params.get("targetId"), params.get("sessionId")))
    return browser


DETACHED = {"method": "Browser.detachedFromTarget", "params": {"sessionId": "session", "targetId": "t"}}


@pytest.mark.parametrize("answered_first", [False, True], ids=["the page goes, then the answer", "the answer, then the page goes"])
def test_a_page_close_is_replied_to_once_the_page_said_its_end(session, monkeypatch, answered_first):
    """`Page.close` is answered and the page is detached, in either order: the reply leaves after the page's `close` and `__dispose__`,
    whichever of the two came last."""
    _a_page_the_engine_can_close(session)
    context, told = session.page.context, threading.Event()

    def after(params: dict) -> None:
        context.emit("console", {})
        told.set()

    _on_the_engine(session, "Test.after", after)
    _, gate = _held_after(monkeypatch, PageDispatcher, "_close_ended")
    session.ask("page@1", "close", {})
    command = session.engine.next()
    assert command["method"] == "Page.close"
    said = [{"id": command["id"], "result": {}}, DETACHED]
    session.engine.answer(*(said if answered_first else said[::-1]), _engine("Test.after"))
    assert told.wait(BOUND_S), "the reader never heard the event"
    gate.set()
    assert session.heard_by_the_client(4) == ["close", "__dispose__", "reply", "console"]


class _Browsing(_Session):
    """A browser the server built, over a scripted engine that makes its contexts and pages."""

    def __init__(self) -> None:
        self.server = JugglerServer()
        browser_type = remote.SharedBrowserType(self.server)
        LocalUtilsDispatcher(self.server)
        self.browser = remote.SharedBrowserDispatcher(self.server, browser_type, ScriptedJuggler(), "firefox/1")
        self.client: queue.Queue = queue.Queue()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.transport = self._on_the_loop(self._connect())

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.transport.request_stop)
        self._on_the_loop(self.transport.wait_until_stopped())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.server.shutdown()


@pytest.fixture
def browsing():
    made = _Browsing()
    yield made
    made.close()


@pytest.mark.parametrize("asked_of", ["the context", "the browser"])
def test_a_new_page_is_replied_to_once_the_client_was_told_of_it(browsing, monkeypatch, asked_of):
    """The reply of `newPage` names the page: it leaves where the page was announced, after `page`, and what the context says once the
    call has done all it does comes after it."""
    if asked_of == "the context":
        guid = browsing.browser.op_new_context({})["context"]["guid"]
        params = {"pageNumber": 1}
    else:
        guid, params = browsing.browser.guid, {"pageNumber": 1}
    ended, gate = _held_after(monkeypatch, BrowserContextDispatcher, "op_new_page")
    browsing.ask(guid, "newPage", params)
    assert ended.wait(BOUND_S), "the page never came"
    browsing.browser.contexts[-1].emit("console", {})
    gate.set()
    said = []
    while "console" not in said or "reply" not in said:
        said += browsing.heard_by_the_client(1)
    assert said[-2:] == ["reply", "console"] and "page" in said, said


# A CALL NOTHING OF THE ENGINE DECIDED HOLDS NOTHING BACK.


def test_a_goto_the_engine_never_commits_times_out_with_no_place_held(session, a_place_is_filled_without_waiting):
    frame = _a_frame(session)
    _past_what_was_made(session)
    session.ask(frame.guid, "goto", {"url": "http://x/", "timeout": 200})
    navigate = session.engine.next()
    session.engine.answer({"id": navigate["id"], "result": {"navigationId": "N2"}})
    assert session.heard_by_the_client(1) == ["error"]
    assert a_place_is_filled_without_waiting == []
    _the_page_goes_on(session)


def test_a_pipe_that_closes_under_a_goto_leaves_no_place_held(session, a_place_is_filled_without_waiting):
    frame = _a_frame(session)
    _past_what_was_made(session)
    session.ask(frame.guid, "goto", {"url": "http://x/", "timeout": 30000})
    navigate = session.engine.next()
    session.engine.answer({"id": navigate["id"], "result": {"navigationId": "N2"}})
    session.engine.close()
    assert session.heard_by_the_client(1) == ["error"]
    assert a_place_is_filled_without_waiting == []
    _the_page_goes_on(session)


# THE ERRORS OF WHAT A PAGE OR A CONTEXT THAT CLOSES WAS STILL DOING.


def test_the_error_of_a_wait_on_a_page_that_closed_stands_after_its_close(session, monkeypatch):
    _a_page_the_engine_can_close(session)
    frame = _a_frame(session)
    _past_what_was_made(session)
    context, told = session.page.context, threading.Event()

    def after(params: dict) -> None:
        context.emit("console", {})
        told.set()

    _on_the_engine(session, "Test.after", after)
    asleep = _asleep(monkeypatch)
    _, gate = _held_after(monkeypatch, FrameDispatcher, "op_goto")
    session.ask(frame.guid, "goto", {"url": "http://x/", "timeout": 30000})
    navigate = session.engine.next()
    session.engine.answer({"id": navigate["id"], "result": {"navigationId": "N2"}})
    assert asleep.wait(BOUND_S), "the call never waited"
    session.engine.answer(DETACHED, _engine("Test.after"))
    assert told.wait(BOUND_S), "the reader never heard the event"
    gate.set()
    assert session.heard_by_the_client(4) == ["close", "__dispose__", "error", "console"]


def test_a_context_closed_under_a_command_says_the_error_of_it_after_the_close_of_its_page(session, held_back):
    """The engine detaches the page before it answers `Browser.removeBrowserContext`: the call that waits for a command of that page is
    refused where the page was detached, after the page's `close` and `__dispose__` as Playwright's server orders them, and before
    the context says its own end."""
    _a_page_the_engine_can_close(session)
    context, told = session.page.context, threading.Event()

    def after(params: dict) -> None:
        context.emit("console", {})
        told.set()

    _on_the_engine(session, "Test.after", after)
    session.ask("page@1", "keyboardDown", {"key": "a"})
    session.engine.next()
    session.ask("browsercontext@1", "close", {})
    command = session.engine.next()
    session.engine.answer(DETACHED, {"id": command["id"], "result": {}}, _engine("Test.after"))
    assert told.wait(BOUND_S), "the reader never heard the event"
    held_back.set()
    assert session.heard_by_the_client(7) == ["close", "__dispose__", "error", "console", "close", "__dispose__", "reply"]


# THE LOCK OF THE WAY OUT IS A LEAF: the reader and the calls take it while they hold the lifecycle's lock (`decided`), so nobody
# asks for the lifecycle's lock while holding it.


class _Noted(threading.Condition):
    """The lifecycle's condition, which notes who takes it while holding `held`."""

    def __init__(self, held: Any) -> None:
        super().__init__()
        self.held, self.under = held, 0

    def __enter__(self) -> bool:
        self.under += self.held._is_owned()
        return super().__enter__()


def test_nobody_takes_the_lifecycle_lock_while_holding_the_way_out(session, monkeypatch):
    lifecycle = session.page.lifecycle
    lifecycle._cv = _Noted(session.server.way_out._lock)
    frame = _a_frame(session)
    _past_what_was_made(session)
    _, gate = _held_after(monkeypatch, FrameDispatcher, "op_goto")
    session.ask(frame.guid, "goto", {"url": "http://x/", "timeout": 30000})
    navigate = session.engine.next()
    # what is said while the place is taken goes through `_lanes_of`, under the way out's lock
    session.engine.answer({"id": navigate["id"], "result": {"navigationId": "N2"}}, STARTED, COMMITTED, LOADED, EVENT, LOADED, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    gate.set()
    assert session.heard_by_the_client(3) == ["reply", "console", "console"]
    assert lifecycle._cv.under == 0
