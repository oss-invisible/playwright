"""The answer of a route reaches the client in the order of the engine's messages.

Playwright's server says `route.continue_()` (abort, fulfill, redirect) when the engine answers the command, on the same channel and in order
with what the engine says next. A server that waits for that answer on a thread of its own says it whenever the thread wakes, so the engine's
next message can reach the client first (F427). Two things then go wrong in a client that is waiting for the answer:

* the next request of the page reaches the handler before `await route.continue_()` has returned, so what the handler does after the await
  is not done yet when the next request is handled (`test_page_route_should_work_with_equal_requests`);
* the reply of `goto` overtakes the one of the route, so the error of a handler that raised is raised one call late
  (`test_should_show_exception_after_fulfill`).

The real path: `InProcessTransport` with its own workers, `Server.handle`, a real `RouteDispatcher`, the core's `Connection` and reader over OS
pipes. The engine is a double that keeps every command until the test answers it. Every thread of the server's answer pool is held, so what
reaches the client is what the reader and the transport's workers said. No sleep: every wait is an Event or a queue, and its expiry is the
failure.
"""
from __future__ import annotations

import asyncio
import queue
import threading
from types import SimpleNamespace
from typing import Any

import pytest
from invisible_core.juggler.connection import PendingReply
from test_evaluate_replies_keep_the_order_of_the_browser import BOUND_S, Engine

from _held_navigations import HeldNavigation
from invisible_playwright._juggler._threads import AnswerPool
from invisible_playwright._juggler.dispatcher import Dispatcher, Server, may_answer_later
from invisible_playwright._juggler.server import RouteDispatcher
from invisible_playwright._juggler.transport import InProcessTransport

pytestmark = pytest.mark.unit

#: Client method -> (its params, the command the engine receives).
ANSWERS = {
    "abort": ({}, "Network.abortInterceptedRequest"),
    "continue": ({}, "Network.resumeInterceptedRequest"),
    "fulfill": ({"status": 200, "body": "x"}, "Network.fulfillInterceptedRequest"),
    "redirectNavigationRequest": ({"url": "https://site.test/b"}, "Network.resumeInterceptedRequest"),
}


class _Pool:
    """The server's starter: a thread of the answer pool is held until `release`, or runs at once after `open`; every other thread runs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open = False
        self.held: list = []
        #: One per thread of the answer pool held.
        self.submitted = threading.Semaphore(0)

    def start_built(self, thread: threading.Thread, on_failure: Any = None) -> None:
        with self._lock:
            if thread.name == AnswerPool.NAME and not self._open:
                self.held.append(thread)
                self.submitted.release()
                return
        thread.start()

    def release(self) -> None:
        with self._lock:
            held, self.held = self.held, []
        for thread in held:
            thread.start()

    def open(self) -> None:
        with self._lock:
            self._open = True
        self.release()

    def stop(self) -> None:
        self.open()


class Session:
    """A server with one page whose connection is the engine's, behind a real in-process transport, its pool held."""

    def __init__(self) -> None:
        self.engine = Engine()
        self.server = Server()
        self.pool = _Pool()
        self.server._starter = self.pool
        self.replies: queue.Queue = queue.Queue()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

        async def connect():
            transport = InProcessTransport(asyncio.get_running_loop(), self.server)
            transport.on_message = self.replies.put
            await transport.connect()
            return transport

        self.transport = asyncio.run_coroutine_threadsafe(connect(), self.loop).result(BOUND_S)
        self.page = Dispatcher(self.server, None)
        self.page.conn = self.engine.connection
        self.page.session = "session"
        self.routes = 0

    def route(self) -> str:
        self.routes += 1
        request = SimpleNamespace(page=self.page, request_id="R%d" % self.routes, url="https://site.test/", raw_headers=[],
                                  channel={"guid": "request@%d" % self.routes}, overridden=lambda params: None)
        return RouteDispatcher(self.server, request).guid

    def send(self, identifier: int, guid: str, method: str, params: dict) -> None:
        message = {"id": identifier, "guid": guid, "method": method, "params": dict(params)}
        self.loop.call_soon_threadsafe(self.transport.send, message)

    def until(self, wanted) -> list:
        """Every message of the client up to and including the first one `wanted` accepts."""
        seen = []
        while True:
            seen.append(self.replies.get(timeout=BOUND_S))
            if wanted(seen[-1]):
                return seen

    def end(self) -> None:
        self.pool.open()
        self.engine.close()

        async def stop():
            self.transport.request_stop()
            await self.transport.wait_until_stopped()

        asyncio.run_coroutine_threadsafe(stop(), self.loop).result(BOUND_S)
        self.server.shutdown()
        self.loop.call_soon_threadsafe(self.loop.stop)


@pytest.fixture
def session():
    s = Session()
    try:
        yield s
    finally:
        s.end()


@pytest.fixture
def waits(monkeypatch):
    """The threads that waited for the answer of a command: a reader that waits reads no further message."""
    waited: list = []
    wait = PendingReply.wait

    def noted(self, *args, **kwargs):
        waited.append(threading.current_thread().name)
        return wait(self, *args, **kwargs)

    monkeypatch.setattr(PendingReply, "wait", noted)
    return waited


def reply_to(identifier: int):
    return lambda message: message.get("id") == identifier


@pytest.mark.parametrize("method", sorted(ANSWERS))
def test_the_answer_reaches_the_client_before_what_the_engine_said_next(session, method):
    params, command_name = ANSWERS[method]
    route = session.route()
    assert session.server._objects[route].events_owed() is None, "a route owes its reply no event of its page"

    def next_request(name, _params, _session):
        if name == "Network.requestWillBeSent":
            session.page.emit("route", {"route": {"guid": session.route()}})

    session.engine.connection.add_listener(next_request)
    session.send(1, route, method, params)
    command = session.engine.next()
    assert command["method"] == command_name, command
    session.engine.answer({"id": command["id"], "result": {}},
                          {"method": "Network.requestWillBeSent", "params": {}, "sessionId": "session"})
    seen = session.until(lambda message: message.get("method") == "route")
    session.pool.open()                # a server that answers from a thread of its pool says it only now
    if not any(map(reply_to(1), seen)):
        seen += session.until(reply_to(1))

    def what(message):
        if message.get("id") == 1:
            return "error" if "error" in message else "reply"
        if message.get("method") == "__dispose__" and message.get("guid") == route:
            return "disposed"
        return "route" if message.get("method") == "route" else None

    assert [what(m) for m in seen if what(m)] == ["disposed", "reply", "route"], seen


def test_the_client_hears_the_route_before_the_goto_it_releases(session):
    """A handler that raises after `await route.continue_()` has raised when the `goto` returns: the client raises it on the NEXT call."""
    held = HeldNavigation(session.server, 1, [], BOUND_S)
    held.route.request.page = SimpleNamespace(conn=session.engine.connection, session="session")

    def loaded(name, _params, _session):
        if name == "Page.eventFired":
            held.released.set()        # the navigation commits: the engine says it after it has answered the route

    session.engine.connection.add_listener(loaded)
    session.send(1, held.frame.guid, "goto", {"url": "https://site.test/", "timeout": 30000})
    assert session.pool.submitted.acquire(timeout=BOUND_S), "the goto never reached the pool"
    session.pool.release()             # the goto runs, and waits for its route
    session.send(2, held.route.guid, "continue", {})
    command = session.engine.next()
    assert command["method"] == "Network.resumeInterceptedRequest", command
    session.engine.answer({"id": command["id"], "result": {}}, {"method": "Page.eventFired", "params": {}, "sessionId": "session"})
    seen = session.until(reply_to(1))
    session.pool.open()
    if not any(map(reply_to(2), seen)):
        seen += session.until(reply_to(2))
    replies = [m for m in seen if "id" in m]
    assert [m["id"] for m in replies] == [2, 1], replies
    assert not [m for m in replies if "error" in m], replies
    assert session.engine.commands.empty(), "one command answers the held request"


@pytest.mark.parametrize("how", ["the-engine-refuses", "the-pipe-closes"])
def test_the_answer_is_may_fail_and_nobody_waits_for_it(session, waits, how):
    """The engine's error (the page cancelled the request) and a pipe closed under the command tell the client nothing, as Playwright's
    `sendMayFail`; the route is disposed, and no thread reads the answer: the reader of a closed pipe would wait there."""
    route = session.route()
    session.send(1, route, "continue", {})
    command = session.engine.next()
    if how == "the-engine-refuses":
        session.engine.answer({"id": command["id"], "error": {"message": "Cannot find request"}})
    else:
        session.engine.close()
    session.pool.open()
    seen = session.until(reply_to(1))
    assert "error" not in seen[-1], seen[-1]
    assert [m for m in seen if m.get("method") == "__dispose__" and m.get("guid") == route], seen
    assert not waits, "the answer was waited for by %r" % waits


def test_a_route_of_a_closed_pipe_is_answered_with_nothing(session):
    """The command cannot be written: nothing is held any more, and the client is told nothing is wrong."""
    closed = threading.Event()
    session.engine.connection.add_close_listener(closed.set)
    route = session.route()
    session.engine.close()
    assert closed.wait(BOUND_S)
    session.send(1, route, "continue", {})
    session.pool.open()
    assert "error" not in session.until(reply_to(1))[-1]


def test_a_command_that_cannot_be_written_for_another_reason_is_told_to_the_client(session):
    route = session.route()

    def refuses(*args, **kwargs):
        raise RuntimeError("the write failed")

    session.page.conn = SimpleNamespace(send_async=refuses, send=refuses)
    session.send(1, route, "continue", {})
    session.pool.open()
    failed = session.until(reply_to(1))[-1]
    assert "the write failed" in failed["error"]["error"]["message"], failed


def test_a_session_that_is_ending_still_writes_the_answer_of_a_route(session):
    """The command releases what the engine holds; there is nobody left to answer."""
    route = session.route()
    with may_answer_later():           # as the worker of a transport asks
        answer = session.server.handle({"id": 1, "guid": route, "method": "continue", "params": {}})
    session.server.shutdown()
    said = []
    answer.begin(lambda *reply: said.append(reply))
    assert session.engine.next()["method"] == "Network.resumeInterceptedRequest"
    assert not said, said
