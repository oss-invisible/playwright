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
import queue
import threading
from types import SimpleNamespace
from typing import Any, List

import pytest

from invisible_core.juggler import connection as juggler
from invisible_core.juggler.injected import InjectedScript

from invisible_playwright._juggler.dispatcher import Server
from invisible_playwright._juggler.server import BrowserContextDispatcher, PageDispatcher, _note_the_writes_of
from invisible_playwright._juggler.transport import InProcessTransport
from test_evaluate_replies_keep_the_order_of_the_browser import BOUND_S, Engine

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
        page._calls_waiting, page._binding_ends = {}, {}
        server.register(context)
        server.register(page)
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
