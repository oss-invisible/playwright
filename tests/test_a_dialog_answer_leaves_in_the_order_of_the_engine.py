"""The answer of a dialog reaches the client in the order of the engine's messages.

Playwright's server says `dialog.accept()` and `dialog.dismiss()` when the engine answers `Page.handleDialog`, on the same channel and in
order with what the engine says next. The page's script runs again from that answer on: its next dialog, console line or request is what the
engine says next. A server that waits for the answer on a thread of its own says it whenever the thread wakes, so that event can reach the
client first (F428): its handler then runs before `await dialog.accept()` has returned, and reads the state the first handler has not set yet.

The real path: `InProcessTransport` with its own workers, `Server.handle`, the page's `Page.dialogOpened` and a real `DialogDispatcher`, the
core's `Connection` and reader over OS pipes. The engine is a double that keeps every command until the test answers it. A thread of the
server's answer pool that has read the answer of `Page.handleDialog` goes on only when the client has heard the next event. No sleep: every
wait is an Event or a queue, and its expiry is the failure.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest
from invisible_core.juggler.connection import PendingReply
from test_a_route_answer_leaves_in_the_order_of_the_engine import Session, reply_to
from test_evaluate_replies_keep_the_order_of_the_browser import BOUND_S

from _module_time import own_time
from invisible_playwright._juggler import dialogs
from invisible_playwright._juggler import server as server_mod
from invisible_playwright._juggler._threads import AnswerPool
from invisible_playwright._juggler.dispatcher import Announcements, Dispatcher
from invisible_playwright._juggler.server import PageDispatcher

pytestmark = pytest.mark.unit

ANSWERS = ("accept", "dismiss")
SEED = 4242


def opened(dialog_id: str) -> dict:
    return {"method": "Page.dialogOpened", "params": {"dialogId": dialog_id, "type": "confirm", "message": "Go on?"}, "sessionId": "session"}


def a_dialog(message: dict) -> bool:
    return message.get("method") == "dialog"


@pytest.fixture
def session():
    """The session of the route's answers, with the dialog half of a page on it: no seed, so no reading pause."""
    s = Session()
    context = Dispatcher(s.server, None)
    context.browser = SimpleNamespace(session_seed=None, conn=s.engine.connection)
    page = PageDispatcher.__new__(PageDispatcher)
    page.server, page.guid, page.parent, page.disposed = s.server, "page@dialogs", None, False
    page.context, page.number = context, 1
    page.session = "session"
    page._dialogs_open, page._dialogs_seen = {}, 0
    s.readers, s.dialog_page = [], page

    def heard(name, params, _session):
        if name == "Page.dialogOpened":
            s.readers.append(threading.current_thread())
            page._on_juggler_event(name, params)

    s.engine.connection.add_listener(heard)
    try:
        yield s
    finally:
        s.end()


def the_dialog(session) -> str:
    session.engine.answer(opened("d1"))
    return session.until(a_dialog)[-1]["params"]["dialog"]["guid"]


@pytest.fixture
def late(monkeypatch):
    """A thread of the server's answer pool that has read the answer of `Page.handleDialog` goes on only once this is set."""
    may_go = threading.Event()
    wait = PendingReply.wait

    def held(self, *args, **kwargs):
        try:
            return wait(self, *args, **kwargs)
        finally:
            if self.method == "Page.handleDialog" and threading.current_thread().name == AnswerPool.NAME:
                assert may_go.wait(BOUND_S)

    monkeypatch.setattr(PendingReply, "wait", held)
    yield may_go
    may_go.set()


@pytest.mark.parametrize("method", ANSWERS)
def test_the_answer_reaches_the_client_before_what_the_page_did_next(session, late, method):
    dialog = the_dialog(session)
    session.pool.open()
    session.send(1, dialog, method, {})
    command = session.engine.next()
    assert (command["method"], command["params"]) == ("Page.handleDialog", {"dialogId": "d1", "accept": method == "accept"})
    session.engine.answer({"id": command["id"], "result": {}}, opened("d2"))
    seen = session.until(a_dialog)
    late.set()
    if not any(map(reply_to(1), seen)):
        seen += session.until(reply_to(1))
    said = ["reply" if m.get("id") == 1 else "dialog" for m in seen if m.get("id") == 1 or a_dialog(m)]
    assert said == ["reply", "dialog"], seen
    assert "error" not in next(m for m in seen if m.get("id") == 1), seen


@pytest.mark.parametrize("method", ANSWERS)
def test_an_answer_the_engine_refuses_is_told_to_the_client(session, method):
    dialog = the_dialog(session)
    session.pool.open()
    session.send(1, dialog, method, {})
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "error": {"message": "Failed to find dialog with id = d1"}})
    failed = session.until(reply_to(1))[-1]
    assert failed["error"]["error"]["message"] == "Page.handleDialog: Failed to find dialog with id = d1", failed
    assert not session.dialog_page.owed_answers, "a later close would wait for an answer that is over"


@pytest.mark.parametrize("method", ANSWERS)
def test_an_answer_that_cannot_be_written_is_told_to_the_client(session, method):
    dialog = the_dialog(session)
    gone = threading.Event()
    session.engine.connection.add_close_listener(gone.set)
    session.engine.close()
    assert gone.wait(BOUND_S)
    session.pool.open()
    session.send(1, dialog, method, {})
    failed = session.until(reply_to(1))[-1]
    assert failed["error"]["error"]["name"] == "TargetClosedError", failed
    assert not session.dialog_page.owed_answers


@pytest.mark.parametrize("method", ANSWERS)
def test_an_answer_waits_for_the_event_the_page_still_owes_and_the_reader_reads_on(session, method):
    """A `bindingCall` or a `fileChooser` heard before the answer is said by a thread of its own: the reply of the answer comes after it."""
    dialog = the_dialog(session)
    page = session.dialog_page
    page._owed_events = Announcements()
    owed = page._owed_events.arrived()
    session.pool.open()
    session.send(1, dialog, method, {})
    command = session.engine.next()
    session.engine.answer({"id": command["id"], "result": {}}, opened("d2"))
    seen = session.until(a_dialog)
    assert not any(map(reply_to(1), seen)), seen
    page._owed_events.said(owed)
    assert "error" not in session.until(reply_to(1))[-1]


@pytest.mark.parametrize("method", ANSWERS)
def test_a_pipe_closed_under_the_answer_is_an_error_the_reader_does_not_read(session, monkeypatch, method):
    """Reading the error of a closed pipe waits for the browser's last lines: not on the thread that reads the pipe."""
    read_by: list = []
    wait = PendingReply.wait

    def noted(self, *args, **kwargs):
        read_by.append(threading.current_thread())
        return wait(self, *args, **kwargs)

    monkeypatch.setattr(PendingReply, "wait", noted)
    dialog = the_dialog(session)
    session.pool.open()
    session.send(1, dialog, method, {})
    assert session.engine.next()["method"] == "Page.handleDialog"
    session.engine.close()
    failed = session.until(reply_to(1))[-1]
    assert failed["error"]["error"]["name"] == "TargetClosedError", failed
    assert read_by and session.readers[0] not in read_by, read_by


def test_the_answer_is_written_after_the_reader_s_pause(session, monkeypatch):
    """The pause is waited by a thread of the pool, before the command is written."""
    asleep, awake = threading.Event(), threading.Event()
    slept: list = []

    def sleep(seconds):
        slept.append((seconds, threading.current_thread().name))
        asleep.set()
        assert awake.wait(BOUND_S)

    session.dialog_page.context.browser.session_seed = SEED
    own_time(monkeypatch, server_mod, monotonic=lambda: 100.0, sleep=sleep)
    pause = dialogs.plan_answer_ms(SEED, 1, 1, "Go on?") / 1000.0
    dialog = the_dialog(session)
    session.pool.open()
    session.send(1, dialog, "accept", {"promptText": "Ada"})
    assert asleep.wait(BOUND_S), "no pause before the answer"
    assert session.engine.commands.empty(), "the answer left before the reader's pause"
    awake.set()
    command = session.engine.next()
    assert command["params"] == {"dialogId": "d1", "accept": True, "promptText": "Ada"}, command
    assert slept == [(pytest.approx(pause, abs=1e-6), AnswerPool.NAME)], slept
    session.engine.answer({"id": command["id"], "result": {}})
    assert "error" not in session.until(reply_to(1))[-1]


@pytest.mark.parametrize("gone", (0.5, 1.5), ids=("half", "past"))
def test_what_the_pool_s_thread_takes_to_start_is_not_added_to_the_reader_s_pause(session, monkeypatch, gone):
    """The thread that sleeps asks what is left: what the pool took to start it is part of the reader's pause, not added to it. A page
    reads how long its `confirm()` stayed open."""
    clock = {"now": 100.0}
    slept: list = []
    session.dialog_page.context.browser.session_seed = SEED
    own_time(monkeypatch, server_mod, monotonic=lambda: clock["now"], sleep=slept.append)
    pause = dialogs.plan_answer_ms(SEED, 1, 1, "Go on?") / 1000.0
    dialog = the_dialog(session)
    session.send(1, dialog, "accept", {})
    assert session.pool.submitted.acquire(timeout=BOUND_S), "the pause never reached the pool"
    assert session.engine.commands.empty(), "the answer left before the reader's pause"
    clock["now"] += gone * pause               # the thread of the pool starts only now
    session.pool.release()
    command = session.engine.next()
    assert command["method"] == "Page.handleDialog", command
    assert slept == ([pytest.approx(pause / 2)] if gone < 1 else []), slept
    session.engine.answer({"id": command["id"], "result": {}})
    assert "error" not in session.until(reply_to(1))[-1]
