"""A command that the engine answers is replied to at that point of the engine's stream: what the engine says after it reaches the
client after the reply.

⛔ WHAT WENT WRONG. The reader says an event as soon as it reads it, while the thread that sent the command still has to wake up to write
the reply: with the two in one read of the pipe, the client could hear the event first. Playwright's server writes a reply in the turn of
the engine's message, so its client hears them in the engine's order.

Each case holds back the thread that waits for the engine's reply until the reader has heard the event written after it.

Known-bad: a reply written by the thread that sent the command, whenever that thread wakes.
"""
from __future__ import annotations

import asyncio
import functools
import os
import queue
import threading
import time
from types import SimpleNamespace
from typing import Any, List

import pytest

from invisible_core.juggler import PageActs
from invisible_core.juggler import connection as juggler
from invisible_core.juggler.actions import Actions
from invisible_core.juggler.injected import UTILITY_WORLD, InjectedScript

from invisible_playwright._juggler.dispatcher import NO_REPLY_METHODS, Dispatcher, Server, may_answer_later
from invisible_playwright._juggler.server import (BrowserContextDispatcher, BrowserDispatcher, ElementHandleDispatcher, PageDispatcher,
                                                   _note_the_writes_of)
from invisible_playwright._juggler.transport import InProcessTransport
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
        page.crashed, page._announced_closed = False, False
        page.actions, page.pointer = Actions(connection, "session", None, page.injected, acts=PageActs(1)), None
        page._calls_waiting, page._binding_ends = {}, {}
        server.register(context)
        server.register(page)
        self.page = page
        self.heard = threading.Event()

        def says(name: str, params: dict, session: Any) -> None:
            if name == "Runtime.console":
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
    session.ask("page@1", "mouseClick", {"x": 1, "y": 2})
    for _ in ("move", "press", "release"):
        command = session.engine.next()
        session.heard.clear()
        session.engine.answer({"id": command["id"], "result": {}}, EVENT)
        assert session.heard.wait(BOUND_S), "the reader never heard the event"
        permits.set()
    assert session.heard_by_the_client(4) == ["console", "console", "reply", "console"]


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
        BrowserContext.setExtraHTTPHeaders BrowserContext.setWebSocketInterceptionPatterns BrowserContext.createTempFiles
        LocalUtils.traceDiscarded Page.clearConsoleMessages Page.clearPageErrors Page.consoleMessages Page.pageErrors Page.requests
        Page.screencastFrameAck Request.failure Request.rawRequestHeaders Response.httpVersion Response.rawResponseHeaders
        Response.securityDetails Response.serverAddr Stream.close Stream.read WritableStream.close WritableStream.write
        Tracing.tracingStop Tracing.tracingStopChunk""",
    "writes its command and waits for no answer of it": "ElementHandle.dispose",
    "answered by the reader of the pipe (`AnsweredByTheReader`)": """
        Route.abort Route.continue Route.fulfill Route.redirectNavigationRequest Dialog.accept Dialog.dismiss""",
    "the reply waits for something the engine says after its answer, or for another message of the client": """
        Page.close Browser.close Page.goBack Page.goForward Page.reload Frame.goto Frame.setContent
        Frame.waitForTimeout Request.response Response.sizes Artifact.delete Artifact.failure Artifact.pathAfterFinished Artifact.saveAs Artifact.saveAsStream
        Artifact.stream""",
    "brings up a browser, or a page whose `__create__` is said by the thread that adopts it, which no command's answer places": """
        BrowserType.launch BrowserType.launchPersistentContext Browser.newPage BrowserContext.newPage""",
    "refused before it sends anything: the client has no touch": "ElementHandle.tap Frame.tap Page.touchscreenTap",
}


def _types(of: type = Dispatcher):
    for kind in of.__subclasses__():
        if kind.__module__.startswith("invisible_playwright._juggler"):
            yield kind
        yield from _types(kind)


def test_every_method_is_either_placed_by_the_engine_or_listed_with_why_not():
    listed = [method for methods in ELSEWHERE.values() for method in methods.split()]
    assert len(listed) == len(set(listed)), "a method is listed under two reasons"
    replied, placed, unplaced = set(), set(), set()
    for kind in set(_types()):
        methods = set(kind.METHODS) - NO_REPLY_METHODS
        assert kind.IN_ENGINE_ORDER <= set(kind.METHODS), kind.__name__
        # A command written without waiting for it has its reply said elsewhere: a place taken for one would be filled by nobody.
        assert not kind.IN_ENGINE_ORDER & set(kind.SENT_AT_ONCE), kind.__name__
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
    before its reply, and what the engine said after its answer comes after the reply.

    Known limit, closed: a call that waits for a CONDITION of one of those pages, not for a command of its session, says its error
    from its own thread when that gets there, so it may follow this reply. The error of a call that waits for a command stands where
    the engine detached the page, before the answer."""
    _a_browser_above(session)
    session.ask("browsercontext@1", "close", {})
    command = session.engine.next()
    assert command["method"] == "Browser.removeBrowserContext"
    session.engine.answer({"id": command["id"], "result": {}}, EVENT)
    assert session.heard.wait(BOUND_S), "the reader never heard the event"
    held_back.set()
    assert session.heard_by_the_client(6) == THE_CONTEXT_CLOSED + ["reply", "console"]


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
    expected = THE_CONTEXT_CLOSED + ["reply"] + (["console"] if answered else [])
    assert session.heard_by_the_client(len(expected)) == expected
    os.close(write)
    assert a_place_is_filled_without_waiting == []
    # A message of the browser waits for any place still taken below it.
    browser.emit("console", {})
    assert session.heard_by_the_client(1) == ["console"]
