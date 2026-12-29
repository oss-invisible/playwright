"""What answers something the browser is holding (an intercepted request, a dialog) is on the pipe before a `Page.close` sent after it.

⛔ WHAT WENT WRONG. `page.close` is written by the transport's worker that takes it, and the answers of a route were written by another
worker: the two raced. On a loaded machine the close left first, and the `continue` sent before it then met a closed page and was never
written. An answer to a dialog waits its reading pause on a thread of the pool, so a close overtook it too.

The order on the wire is the client's. Each case sends the answer and the close, one after the other, to the real transport with its real
workers, with no thread of the server's pool running. Nothing is slept on: the write of a route answer waits until the close is either held
behind it (`Turns`) or written ahead of it.

A call of the page taken before the close and still to write its first command (a `goto`, an `evaluate`, a `click` not awaited) keeps
the close off the worker: it goes to the pool, and waits for nothing. One that has written (the `goto` of a held request) does not.

Known-bad: `Turns` that opens a turn only for a message with no reply, a close written while the answer to a dialog is still owed, and a
close written by its worker ahead of a call that has written nothing.
"""
from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace
from typing import Any

import pytest
from invisible_core.juggler import waiting
from invisible_core.juggler.connection import EventListeners, TargetClosedError
from invisible_core.juggler.lifecycle import Lifecycle
from test_page_close_is_written_by_the_thread_that_took_it import _page, _Written

from invisible_playwright._juggler import transport
from invisible_playwright._juggler.dispatcher import Dispatcher
from invisible_playwright._juggler.server import (
    BrowserDispatcher,
    DialogDispatcher,
    FrameDispatcher,
    RouteDispatcher,
)
from invisible_playwright._juggler.transport import InProcessTransport

pytestmark = pytest.mark.unit

ROUNDS = 200
#: Only a guard against a hang: a healthy round needs milliseconds.
GUARD_S = 20


class _Pool:
    """The server's starter: the transport's own threads run, every other one is held until `release`."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.held: list[threading.Thread] = []

    def start_built(self, thread: threading.Thread, on_failure: Any = None) -> None:
        if thread.name.startswith("juggler-") and thread.name[len("juggler-"):].isdigit():
            thread.start()
            return
        with self._lock:
            self.held.append(thread)

    def release(self) -> None:
        with self._lock:
            held, self.held = self.held, []
        for thread in held:
            thread.start()

    def stop(self) -> None:
        self.release()


class _Wire:
    """The engine connection: what is written, in order. Every command is answered at once, and an answer for a page whose close is
    already written is refused, as the closed session refuses it."""

    def __init__(self) -> None:
        self.written: list[str] = []
        self.release_the_write = threading.Event()
        self.handler_errors: list[Any] = []
        self._closed = False

    def send_async(self, method: str, params: Any = None, session: Any = None, **kwargs: Any) -> _Written:
        if method == "Page.close":
            self.written.append(method)
            self.release_the_write.set()
        else:
            if method != "Page.handleDialog":
                assert self.release_the_write.wait(GUARD_S), f"{method}: the close was neither held nor written"
            if "Page.close" in self.written:
                raise TargetClosedError("the page is closed")
            self.written.append(method)
        reply = _Written()
        reply.answered.set()
        if kwargs.get("on_done") is not None:
            kwargs["on_done"](reply)        # answered at once
        return reply

    def send(self, method: str, params: Any = None, session: Any = None, **kwargs: Any) -> Any:
        return self.send_async(method, params, session).wait()[0]

    def add_close_listener(self, listener: Any) -> None:
        pass

    def add_listener(self, *args: Any, **kwargs: Any) -> None:
        pass

    def startup_send(self, method: str, params: Any = None, **kwargs: Any) -> Any:
        return {}

    def startup_post(self, method: str, params: Any = None, on_done: Any = None) -> Any:
        if on_done is not None:
            on_done(None)                   # answered at once
        return lambda: {}

    def remove_close_listener(self, listener: Any) -> None:
        pass


def _route(server, page):
    request = SimpleNamespace(page=page, request_id="r1", url="https://site.test/", raw_headers=[], channel={"guid": "request@1"},
                              overridden=lambda params: None)
    return RouteDispatcher(server, request).guid


def _dialog(server, page):
    return DialogDispatcher(server, page, "d1", "confirm", "sure?", "").guid


CASES = {
    "continue": (_route, {}, "Network.resumeInterceptedRequest"),
    "fulfill": (_route, {"status": 200, "body": "x"}, "Network.fulfillInterceptedRequest"),
    "abort": (_route, {}, "Network.abortInterceptedRequest"),
    "redirectNavigationRequest": (_route, {"url": "https://site.test/b"}, "Network.resumeInterceptedRequest"),
    "accept": (_dialog, {}, "Page.handleDialog"),
    "dismiss": (_dialog, {}, "Page.handleDialog"),
}


@pytest.mark.parametrize("method", sorted(CASES))
def test_the_answer_is_written_before_the_close_the_client_sent_after_it(method, monkeypatch):
    make, params, command = CASES[method]
    wire = _Wire()
    server, _unused, page, _said = _page(wire)
    pool = _Pool()
    server._starter = pool
    page._dialogs_open = {}
    original = transport.Turns.wait

    def wait(self, ticket, message):
        if message.get("method") == "close" and ticket.before is not None and not ticket.before.is_set():
            wire.release_the_write.set()
        return original(self, ticket, message)

    monkeypatch.setattr(transport.Turns, "wait", wait)

    async def scenario():
        transport_ = InProcessTransport(asyncio.get_running_loop(), server)
        replies: asyncio.Queue = asyncio.Queue()
        transport_.on_message = lambda message: replies.put_nowait(message) if "id" in message else None
        await transport_.connect()
        orders = []
        try:
            for round_ in range(ROUNDS):
                guid = make(server, page)
                wire.written.clear()
                wire.release_the_write.clear()
                page._ended.set()
                transport_.send({"id": 2 * round_ + 1, "guid": guid, "method": method, "params": dict(params)})
                transport_.send({"id": 2 * round_ + 2, "guid": page.guid, "method": "close", "params": {}})
                # Both handed to a thread of the pool (or one already answered by the worker that took it): the workers are done.
                async def taken():
                    while len(pool.held) + replies.qsize() < 2:
                        await asyncio.sleep(0)
                await asyncio.wait_for(taken(), GUARD_S)
                answered = []
                while len(answered) < 2:
                    pool.release()
                    try:
                        answered.append(replies.get_nowait())
                    except asyncio.QueueEmpty:
                        await asyncio.sleep(0)
                assert not [r for r in answered if "error" in r], answered
                orders.append(tuple(wire.written))
        finally:
            wire.release_the_write.set()
            transport_.request_stop()
            await asyncio.wait_for(transport_.wait_until_stopped(), GUARD_S)
        return orders

    orders = asyncio.run(scenario())
    wrong = [order for order in orders if order != (command, "Page.close")]
    assert not wrong, f"{len(wrong)} of {ROUNDS} rounds: the wire carried {sorted(set(wrong))}"


def _page_with_a_frame(wire):
    """A page and its main frame whose writes are noted as a browser's are (`BrowserDispatcher`, built on the same connection)."""
    server, _unused, page, _said = _page(wire)
    pool = _Pool()
    server._starter = pool
    BrowserDispatcher(server, None, wire, "151.0")
    context = Dispatcher(server, None)
    context.options, context._exposed, context.browser = {}, {}, page.context.browser
    page.context = context
    page._dialogs_open = {}
    page.lifecycle = Lifecycle(EventListeners(), "session-1")
    page.injected = None
    page.navigation_response = lambda navigation_id: None
    frame = FrameDispatcher(server, page, "main")
    frame._navigation_url = lambda url: url
    return server, pool, page, frame


def _goto(page, frame):
    def goto(url, **kwargs):
        page.conn.send_async("Page.navigate")
        return {"navigationId": "N1"}
    page.lifecycle.goto = goto
    return "goto", {"url": "https://site.test/", "timeout": 30000}, "Page.navigate"


def _evaluate(page, frame):
    def evaluate(params):
        page.conn.send_async("Runtime.evaluate")
        return {"value": None}
        yield
    frame._evaluate = evaluate
    return "evaluateExpression", {"expression": "1", "arg": None}, "Runtime.evaluate"


def _click(page, frame):
    def click(params):
        page.conn.send_async("Page.dispatchMouseEvent")
    frame.op_click = click
    return "click", {"selector": "a", "timeout": 30000}, "Page.dispatchMouseEvent"


async def _until(condition):
    async def poll():
        while not condition():
            await asyncio.sleep(0)
    await asyncio.wait_for(poll(), GUARD_S)


def _answering(pool):
    """How many calls wait for a thread of the pool (the line of the steps is not one)."""
    return len([thread for thread in pool.held if thread.name != "juggler-steps"])


async def _until_answered(pool, replies, count) -> None:
    """Let the held threads run until there are `count` replies; a call that never answers ends the test at the guard."""
    await _until(lambda: pool.release() or len(replies) >= count)


def _through_the_transport(server, pool, scenario):
    async def run():
        transport_ = InProcessTransport(asyncio.get_running_loop(), server)
        replies: list[Any] = []
        transport_.on_message = lambda message: replies.append(message) if "id" in message else None
        await transport_.connect()
        try:
            return await scenario(transport_, replies)
        finally:
            transport_.request_stop()
            stopped = asyncio.ensure_future(transport_.wait_until_stopped())
            deadline = time.monotonic() + GUARD_S
            while not stopped.done() and time.monotonic() < deadline:
                pool.release()      # a failed round leaves work held, and the shutdown waits for it
                await asyncio.sleep(0.001)
            await asyncio.wait_for(stopped, 1)
    return asyncio.run(run())


def _wire_of_a_call_and_the_close(call) -> list[str] | None:
    """One round: what the wire carried if the close did not stay behind the first command of the call, else None."""
    wire = _Wire()
    wire.release_the_write.set()
    server, pool, page, frame = _page_with_a_frame(wire)
    method, params, command = call(page, frame)
    wrong: list[list[str]] = []

    def of_the_call_or_the_close():
        # The line of the steps is a thread of its own: it is the call's for an evaluation, and nobody's otherwise.
        return [t for t in pool.held if (t.name == "juggler-steps") == (call is _evaluate) or t.name != "juggler-steps"]

    async def scenario(transport_, replies):
        page._ended.set()
        transport_.send({"id": 1, "guid": frame.guid, "method": method, "params": dict(params)})
        await _until(lambda: len(of_the_call_or_the_close()) == 1)
        transport_.send({"id": 2, "guid": page.guid, "method": "close", "params": {}})
        await _until(lambda: len(of_the_call_or_the_close()) == 2 or "Page.close" in wire.written)
        early = list(wire.written)
        if not early:
            first, second = of_the_call_or_the_close()
            pool.held = [t for t in pool.held if t not in (first, second)]
            pool.release()
            first.start()
            await _until(lambda: command in wire.written)
            second.start()
        await _until_answered(pool, replies, 2)
        if early or wire.written != [command, "Page.close"]:
            wrong.append(list(wire.written))

    _through_the_transport(server, pool, scenario)
    return wrong[0] if wrong else None


@pytest.mark.parametrize("call", [_goto, _evaluate, _click], ids=["goto", "evaluate", "click"])
def test_a_close_does_not_leave_the_worker_ahead_of_a_call_that_has_written_nothing(call):
    """The pool is held: nothing may be on the wire when the call and the close are both handed over, the call having written nothing.
    Then their threads are let go in that order, one write at a time (two threads of the pool have no order of their own, as before).
    A server per round: a pool thread that has run is used again without the starter."""
    wrong = []
    for round_ in range(ROUNDS):
        written = _wire_of_a_call_and_the_close(call)
        if written is not None:
            wrong.append(written)
        if len(wrong) == 3:
            break
    assert not wrong, f"round {round_}: {wrong!r}"


def test_a_close_does_not_wait_for_a_call_that_writes_nothing():
    """`waitForTimeout` writes no command: the close goes to the pool and leaves while the wait is still running."""
    wire = _Wire()
    wire.release_the_write.set()
    server, pool, page, frame = _page_with_a_frame(wire)
    release = threading.Event()
    frame.op_wait_for_timeout = lambda params: release.wait(GUARD_S) and None

    async def scenario(transport_, replies):
        page._ended.set()
        transport_.send({"id": 1, "guid": frame.guid, "method": "waitForTimeout", "params": {"waitTimeout": 10000}})
        await _until(lambda: _answering(pool))
        transport_.send({"id": 2, "guid": page.guid, "method": "close", "params": {}})
        await _until(lambda: _answering(pool) == 2 or wire.written)
        await _until_answered(pool, replies, 1)
        assert wire.written == ["Page.close"] and replies[0]["id"] == 2, (wire.written, replies)
        release.set()
        await _until(lambda: len(replies) == 2)

    _through_the_transport(server, pool, scenario)


def test_the_close_of_a_page_whose_navigation_waits_for_its_route_leaves_from_the_workers():
    """The `goto` has written and waits for the request it holds: the `continue` and the close are both written by their workers."""
    wire = _Wire()
    wire.release_the_write.set()
    server, pool, page, frame = _page_with_a_frame(wire)
    continued = threading.Event()
    by: list[str] = []
    #: Set once the `goto` is back from its write, which is when its call is marked: the wire shows the command a little earlier.
    sent = threading.Event()
    send_async = wire.send_async

    def noted(method, params=None, session=None, **kwargs):
        by.append(threading.current_thread().name)
        reply = send_async(method, params, session, **kwargs)
        if method == "Network.resumeInterceptedRequest":
            continued.set()
        return reply

    wire.send_async = noted
    wire._writes_are_noted = False
    BrowserDispatcher(server, None, wire, "151.0")

    def goto(url, **kwargs):
        page.conn.send_async("Page.navigate")
        sent.set()
        waiting.about_to_wait(False)    # the wait for the load says it, as `Wait.result` does before it sleeps
        assert continued.wait(GUARD_S)
        return {"navigationId": "N1"}
    page.lifecycle.goto = goto

    async def scenario(transport_, replies):
        page._ended.set()
        route = _route(server, page)
        transport_.send({"id": 1, "guid": frame.guid, "method": "goto", "params": {"url": "https://site.test/", "timeout": 30000}})
        await _until(lambda: _answering(pool) == 1)
        pool.release()
        await _until(sent.is_set)
        transport_.send({"id": 2, "guid": route, "method": "continue", "params": {}})
        transport_.send({"id": 3, "guid": page.guid, "method": "close", "params": {}})
        await _until_answered(pool, replies, 3)
        assert wire.written == ["Page.navigate", "Network.resumeInterceptedRequest", "Page.close"], wire.written
        assert all(name[len("juggler-"):].isdigit() for name in by[1:]), by

    _through_the_transport(server, pool, scenario)
