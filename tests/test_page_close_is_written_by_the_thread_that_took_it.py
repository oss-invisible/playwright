"""`page.close()` writes `Page.close` on the thread that took the message, and answers once the page is announced closed.

⛔ WHAT WENT WRONG. A client that lets a held request go and closes the page at once (`route.continue_()`, `page.close()`) had the
close handed to a thread of the server's pool, and the write waited for that thread to get the processor: on a loaded machine it
left 35-107 ms after the message before it, when the request had long been answered.

Known-bad: `close` answered wholly by a thread of the pool.
"""
from __future__ import annotations

import queue
import threading
from types import SimpleNamespace
from typing import Any, List

import pytest

from invisible_playwright._juggler.dispatcher import Deferred, Server, may_answer_later
from invisible_playwright._juggler.server import PageDispatcher

pytestmark = pytest.mark.unit


class _HeldPool:
    """The server's pool, none of whose threads runs before `free` is set."""

    def __init__(self) -> None:
        self.free = threading.Event()

    def start_built(self, thread: threading.Thread, on_failure: Any = None) -> None:
        def held() -> None:
            self.free.wait()
            thread.start()

        threading.Thread(target=held, daemon=True).start()

    def stop(self) -> None:
        pass


class _Written:
    """The handle of a command written: the engine's answer is there when `answered` is set."""

    def __init__(self) -> None:
        self.answered = threading.Event()

    def wait(self, timeout: Any = None) -> tuple:
        self.answered.wait(20)
        return None, 0

    def closed(self) -> bool:
        return False           # as `PendingReply.closed`: the pipe of this double is open


class _Conn:
    def __init__(self, refuses: bool = False) -> None:
        self.refuses = refuses
        self.written: List[tuple] = []
        self.reply = _Written()
        self._closed = False
        self.handler_errors: List[Any] = []

    def send_async(self, method: str, params: Any = None, session: Any = None, **kwargs: Any) -> _Written:
        self.written.append((method, session, threading.current_thread()))
        if self.refuses:
            raise RuntimeError("the target is gone")
        return self.reply

    def send(self, method: str, params: Any = None, session: Any = None, **kwargs: Any) -> Any:
        return self.send_async(method, params, session).wait()

    def add_close_listener(self, listener: Any) -> None:
        pass

    def remove_close_listener(self, listener: Any) -> None:
        pass


def _page(conn: _Conn) -> "tuple[Server, _HeldPool, PageDispatcher, List[str]]":
    server = Server()
    pool = _HeldPool()
    server._starter = pool
    said: List[str] = []
    page = PageDispatcher.__new__(PageDispatcher)
    page.server = server
    page.guid = "page@1"
    page.parent = None
    page.disposed = False
    page.session = "session-1"
    page.context = SimpleNamespace(_exposed={}, browser=SimpleNamespace(conn=conn))
    page._exposed = {}
    page._request_log = []
    page._binding_jobs = queue.Queue()
    page._binding_running = False
    page._binding_lock = threading.Lock()
    page._binding_ends = {}
    page._screencast_lock = threading.Lock()
    page._screencast_id = None
    page._screencast_early = None
    page._screencast_starting = False
    page._ended = threading.Event()
    page.announce_closed = lambda: said.append("closed")
    server.register(page)
    return server, pool, page, said


def _close(server: Server, said: List[str]) -> "tuple[threading.Event, list]":
    """The client's `close` as a transport's worker hands it over; the reply is noted in `said` where it would be posted."""
    with may_answer_later():
        answer = server.handle({"guid": "page@1", "method": "close", "params": {}})
    assert isinstance(answer, Deferred), "close was not answered later: %r" % (answer,)
    posted = threading.Event()
    failures: list = []

    def done(result: Any, failure: Any) -> None:
        failures.append(failure)
        said.append("reply")
        posted.set()

    answer.begin(done)
    return posted, failures


def test_the_close_is_written_by_the_thread_that_took_the_message_while_the_pool_is_held():
    conn = _Conn()
    server, pool, page, said = _page(conn)
    try:
        posted, failures = _close(server, said)
        assert conn.written == [("Page.close", "session-1", threading.current_thread())], (
            "with no thread of the pool running, what was written is %r" % (conn.written,))
        assert said == [], "the close was said before the engine was waited for: %r" % (said,)
    finally:
        pool.free.set()
    conn.reply.answered.set()
    page._ended.set()
    assert posted.wait(20), "close was never answered"
    assert failures == [None]
    assert said == ["closed", "reply"], said
    assert len(conn.written) == 1, "Page.close was written again: %r" % (conn.written,)


def test_the_reply_to_close_waits_for_the_page_to_be_over_not_for_the_engines_answer():
    conn = _Conn()
    server, pool, page, said = _page(conn)
    pool.free.set()
    conn.reply.answered.set()
    posted, _failures = _close(server, said)
    assert not posted.wait(0.2), "close was answered before the page was over: %r" % (said,)
    page._ended.set()
    assert posted.wait(20), "close was never answered"
    assert said == ["closed", "reply"], said


def test_a_close_that_cannot_be_written_is_announced_and_answered_later():
    conn = _Conn(refuses=True)
    server, pool, _page_, said = _page(conn)
    try:
        posted, failures = _close(server, said)
        assert said == [], "the worker announced the page closed itself: %r" % (said,)
    finally:
        pool.free.set()
    assert posted.wait(20), "close was never answered"
    assert failures == [None]
    assert said == ["closed", "reply"], said
