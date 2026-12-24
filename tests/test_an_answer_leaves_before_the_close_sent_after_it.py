"""What answers something the browser is holding (an intercepted request, a dialog) is on the pipe before a `Page.close` sent after it.

⛔ WHAT WENT WRONG. `page.close` is written by the transport's worker that takes it, and the answers of a route were written by another
worker: the two raced. On a loaded machine the close left first, and the `continue` sent before it then met a closed page and was never
written. An answer to a dialog waits its reading pause on a thread of the pool, so a close overtook it too.

The order on the wire is the client's. Each case sends the answer and the close, one after the other, to the real transport with its real
workers, with no thread of the server's pool running. Nothing is slept on: the write of a route answer waits until the close is either held
behind it (`Turns`) or written ahead of it.

Known-bad: `Turns` that opens a turn only for a message with no reply, and a close written while the answer to a dialog is still owed.
"""
from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace
from typing import Any, List

import pytest

from invisible_core.juggler.connection import TargetClosedError

from invisible_playwright._juggler import transport
from invisible_playwright._juggler.server import DialogDispatcher, RouteDispatcher
from invisible_playwright._juggler.transport import InProcessTransport

from test_page_close_is_written_by_the_thread_that_took_it import _page, _Written

pytestmark = pytest.mark.unit

ROUNDS = 200
#: Only a guard against a hang: a healthy round needs milliseconds.
GUARD_S = 20


class _Pool:
    """The server's starter: the transport's own threads run, every other one is held until `release`."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.held: List[threading.Thread] = []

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
        self.written: List[str] = []
        self.release_the_write = threading.Event()
        self.handler_errors: List[Any] = []
        self._closed = False

    def send_async(self, method: str, params: Any = None, session: Any = None, **kwargs: Any) -> _Written:
        if method == "Page.close":
            self.written.append(method)
            self.release_the_write.set()
        else:
            if method != "Page.handleDialog":
                assert self.release_the_write.wait(GUARD_S), "%s: the close was neither held nor written" % method
            if "Page.close" in self.written:
                raise TargetClosedError("the page is closed")
            self.written.append(method)
        reply = _Written()
        reply.answered.set()
        return reply

    def send(self, method: str, params: Any = None, session: Any = None, **kwargs: Any) -> Any:
        return self.send_async(method, params, session).wait()[0]

    def add_close_listener(self, listener: Any) -> None:
        pass

    def remove_close_listener(self, listener: Any) -> None:
        pass


def _route(server, page):
    request = SimpleNamespace(page=page, request_id="r1", url="https://site.test/", channel={"guid": "request@1"},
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
        replies: "asyncio.Queue" = asyncio.Queue()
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
    assert not wrong, "%d of %d rounds: the wire carried %s" % (len(wrong), ROUNDS, sorted(set(wrong)))
