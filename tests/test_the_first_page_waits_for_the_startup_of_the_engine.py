"""`launch()` writes `Browser.enable` and returns: the first call that needs it waits for it (F414).

The engine answers `Browser.enable` when Firefox has finished starting on the window of its launch line. A launch that waits for that is as long
as the whole startup, and a program with work of its own between `launch()` and its first page waits for the startup and then for its own work.
So the reply is waited for by whoever needs it: a new context, a new page, the default context of a persistent launch, the road and the place of
the session, and the close of the browser. A startup that failed, past the launch's `timeout` or refused, is said to the first of them, and the
browser is closed. A served browser (`launch_server`) lives long and pays at its launch.

The window of the launch is Firefox's own, not a page of the session.

The real path: `InProcessTransport`, `Server.handle`, a real `BrowserDispatcher`, the core's `Connection` and reader over OS pipes. The engine is
a double that keeps every command until the test answers it. No sleep: every wait is an Event or a queue, and its expiry is the failure.
"""
from __future__ import annotations

import json
import queue
import threading

import pytest

import _lab_egress
from invisible_core.juggler.deadline import Deadline
from invisible_playwright._juggler import remote
from invisible_playwright._juggler.server import BrowserDispatcher
from test_a_route_answer_leaves_in_the_order_of_the_engine import Session, reply_to
from test_evaluate_replies_keep_the_order_of_the_browser import BOUND_S

pytestmark = pytest.mark.unit

PROXY = {"server": "socks5://192.0.2.3:1080"}


@pytest.fixture
def session():
    s = Session()
    try:
        s.pool.open()
        yield s
    finally:
        s.end()


def _launched(session):
    """The browser of a launch whose `Browser.enable` the engine has not answered: `(browser, the command)`."""
    made: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: made.put(BrowserDispatcher(session.server, None, session.engine.connection, "151.0")), daemon=True).start()
    enable = session.engine.next()
    assert enable["method"] == "Browser.enable"
    try:
        browser = made.get(timeout=BOUND_S)
    except queue.Empty:
        browser = None
        session.engine.answer({"id": enable["id"], "result": {}})
    assert browser is not None, "the launch waited for the end of the browser's startup"
    return browser, enable


def _waited_for(browser) -> threading.Event:
    """Set when a call starts to wait for the startup."""
    waiting_for_it = threading.Event()
    wait = browser._enable_wait

    def noted():
        waiting_for_it.set()
        return wait()

    browser._enable_wait = noted
    return waiting_for_it


def _nothing_was_written(session) -> None:
    """The pipe keeps the order: a command of the test is the next one the engine reads, so no call wrote one before it."""
    session.engine.connection.post("Test.marker", {})
    assert session.engine.next()["method"] == "Test.marker"


def _road():
    return {"exit": json.dumps(_lab_egress.an_exit().to_wire())}


@pytest.mark.parametrize("method, params, then", [
    ("newContext", {}, "Browser.createBrowserContext"),
    ("newPage", {}, "Browser.createBrowserContext"),
    ("setSessionRoad", None, "Browser.setBrowserProxy"),
    ("setSessionGeo", {"timezoneId": "Europe/Rome"}, None),
])
def test_the_first_call_that_needs_the_startup_waits_for_it(session, method, params, then):
    browser, enable = _launched(session)
    browser.launch_proxy = PROXY
    waited = _waited_for(browser)
    session.send(1, browser.guid, method, _road() if params is None else params)
    assert waited.wait(BOUND_S), "the call did not wait for the startup"
    _nothing_was_written(session)
    session.engine.answer({"id": enable["id"], "result": {}})
    if then is None:
        session.until(reply_to(1))
    else:
        assert session.engine.next()["method"] == then


def test_the_default_context_of_a_persistent_launch_waits_for_the_startup(session):
    browser, enable = _launched(session)
    waited = _waited_for(browser)
    made: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: made.put(browser.op_default_context({}, session_context=True)), daemon=True).start()
    assert waited.wait(BOUND_S), "the default context did not wait for the startup"
    _nothing_was_written(session)

    def answer_the_rest() -> None:
        while True:
            try:
                command = session.engine.next()
            except queue.Empty:
                return
            session.engine.answer({"id": command["id"], "result": {}})

    threading.Thread(target=answer_the_rest, daemon=True).start()
    session.engine.answer({"id": enable["id"], "result": {}})
    assert made.get(timeout=BOUND_S)["context"]


def test_a_close_before_the_first_context_waits_for_the_startup(session):
    browser, enable = _launched(session)
    waited = _waited_for(browser)
    session.send(1, browser.guid, "close", {})
    assert waited.wait(BOUND_S), "the close did not wait for the startup"
    assert session.engine.connection._closed is False, "the engine was closed before its startup ended"
    session.engine.answer({"id": enable["id"], "result": {}})
    assert "error" not in session.until(reply_to(1))[-1]


@pytest.mark.parametrize("method", ["newContext", "newPage", "close"])
def test_a_startup_the_engine_refused_is_said_to_the_first_call_and_closes_the_browser(session, method):
    browser, enable = _launched(session)
    session.engine.answer({"id": enable["id"], "error": {"message": "the startup failed"}})
    session.send(1, browser.guid, method, {})
    said = session.until(reply_to(1))[-1]
    assert "the startup failed" in json.dumps(said.get("error")), said
    assert session.engine.connection._closed is True


@pytest.mark.parametrize("method", ["newContext", "close"])
def test_a_startup_past_the_launch_s_timeout_is_said_to_the_first_call(session, method):
    session.engine.connection._startup = Deadline(0.5)
    browser, _enable = _launched(session)
    session.send(1, browser.guid, method, {})
    said = session.until(reply_to(1))[-1]
    assert "while the browser was starting" in json.dumps(said.get("error")), said
    assert session.engine.connection._closed is True


def test_a_close_after_a_failed_startup_says_nothing_more(session):
    """`launch_persistent_context` closes the browser whose default context could not be made: the error that reaches the caller stays the first one."""
    browser, enable = _launched(session)
    session.engine.answer({"id": enable["id"], "error": {"message": "the startup failed"}})
    with pytest.raises(Exception, match="the startup failed"):
        browser.op_default_context({}, session_context=True)
    assert browser.op_close({}) is None


def test_the_window_of_the_launch_is_not_a_page_of_the_session(session):
    browser, enable = _launched(session)
    session.engine.answer(
        {"method": "Browser.attachedToTarget",
         "params": {"sessionId": "S-launch", "targetInfo": {"type": "page", "targetId": "T-launch"}}},
        {"method": "Page.frameAttached", "params": {"frameId": "F-launch"}, "sessionId": "S-launch"},
        {"id": enable["id"], "result": {}})
    session.send(1, browser.guid, "newContext", {})
    born = session.engine.next()
    assert born["method"] == "Browser.createBrowserContext"
    assert "T-launch" not in browser._page_targets
    assert not browser._adoptions
    assert "S-launch" not in browser._buffered, "events of the window of the launch are kept for a reader that never comes"


class _Refused(Exception):
    pass


def test_a_served_browser_pays_the_startup_at_its_launch(monkeypatch):
    class _Served:
        initializer: dict = {}

        def _engine_ready(self):
            raise _Refused("the startup failed")

    def op_launch(self, params):
        self.server._objects["browser@served"] = _Served()
        return {"browser": {"guid": "browser@served"}}

    monkeypatch.setattr(remote.SharedBrowserType, "op_launch", op_launch)
    monkeypatch.setattr(remote, "_launch_params", lambda *_a, **_k: {})
    with pytest.raises(Exception) as caught:
        remote.launch_server(headless=False, virtual_display=False)
    assert isinstance(caught.value, _Refused), "launch_server went on without the startup: %r" % caught.value
