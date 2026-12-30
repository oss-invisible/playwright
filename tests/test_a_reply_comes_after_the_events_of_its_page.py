"""What a command caused reaches the client before the reply of the command, as it does from Playwright's server.

⛔ WHAT WENT WRONG. A `fileChooser` and a `bindingCall` were said by a thread of their own, and the reply of the command did not wait for
it, so `page.evaluate("window.notify()")` could return before the client had heard of the call: the function had not run yet. A
`fileChooser` is still said that way and the reply waits for it; a `bindingCall` is said in the turn of the engine's message, so it is
on the wire before any reply (`test_a_binding_call_is_said_when_it_is_made`).

Known-bad: `Server.handle` handing back the answer of `obj.call` as soon as it returns.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

from invisible_playwright._juggler.dispatcher import Deferred, Server, may_answer_later
from invisible_playwright._juggler.server import BrowserContextDispatcher, BrowserDispatcher, PageDispatcher

pytestmark = pytest.mark.unit


class _Wire:
    def __init__(self) -> None:
        self.sent: List[Dict] = []

    def emit_message(self, message: Dict) -> None:
        self.sent.append(message)

    def methods(self) -> List[str]:
        return [m.get("method") for m in self.sent]


class _Engine:
    """A page that cannot answer: what would be asked of it is counted and waits until the test ends."""

    def __init__(self) -> None:
        self.asked = 0
        self.answer = threading.Event()

    def call_raw(self, context_id: str, expression: str, args: List, **kwargs: Any) -> Dict:
        self.asked += 1
        self.answer.wait(20)
        return {"value": "http://here/"}

    def frame_of_context(self, context_id: str) -> str:
        return "frame-1"


class _Starter:
    def start(self, **thread_arguments: Any) -> None:
        threading.Thread(daemon=True, **thread_arguments).start()


def _page() -> "tuple[Server, _Wire, _Engine, PageDispatcher]":
    server = Server()
    wire = _Wire()
    server.attach(wire)
    engine = _Engine()
    page = PageDispatcher.__new__(PageDispatcher)
    page.server = server
    page.guid = "page@1"
    page.parent = None
    page.disposed = False
    page.session = "session-1"
    # `requests` asks the engine for what nobody listened for (`Page.takePastRequests`) before it answers.
    conn = SimpleNamespace(_closed=False, handler_errors=[], send=lambda method, params=None, session=None, timeout=30: {})
    page.context = SimpleNamespace(_exposed={}, browser=SimpleNamespace(thread_starter=_Starter(), conn=conn))
    page.injected = engine
    page.frame = SimpleNamespace(frame_id="frame-1", url="http://here/")
    page.frame_for = lambda frame_id: SimpleNamespace(channel={"guid": "page@1"}, url="http://here/")
    page.lifecycle = SimpleNamespace(_cv=threading.Condition(), frame=lambda frame_id: None)
    page._announced_closed = False
    page._exposed = {"notify": "native_notify"}
    page._request_log = []
    page._console_log, page._console_mark = [], 0
    page._dialogs_open, page._dialogs_left_behind = {}, 0      # `consoleMessages` reads them: with a dialog open it asks the engine nothing
    page._calls_waiting = {}
    page._binding_ends = {}
    page.send = lambda method, params=None, timeout=None: {}   # `consoleMessages` asks with the bound of the command
    server.register(page)
    return server, wire, engine, page


def _calls(page: PageDispatcher, seq: int = 1) -> None:
    """The engine's `Page.bindingCalled`, as the reader hands it over."""
    page._on_binding_called({"executionContextId": "ctx-1", "name": "notify", "seq": seq, "args": [], "address": "http://here/"})


def _choosers(page: PageDispatcher, wire: _Wire) -> List[threading.Event]:
    """The `fileChooser` is said by a thread of its own: the n-th one opened is said when the test sets the n-th gate."""
    gates = [threading.Event(), threading.Event()]
    waiting = iter(gates)

    def announce(params):
        next(waiting).wait(20)
        wire.sent.append({"method": "fileChooser"})

    page._announce_file_chooser = announce
    return gates


def _opens(page: PageDispatcher) -> None:
    """The engine's `Page.fileChooserOpened`, as the reader hands it over."""
    page._on_juggler_event("Page.fileChooserOpened", {})


class _Command:
    """A command of the page on a thread of its own; its reply is written on the wire where the transport would post it."""

    def __init__(self, server: Server, wire: _Wire, method: str = "bringToFront") -> None:
        def run() -> None:
            try:
                server.handle({"guid": "page@1", "method": method, "params": {}})
            except Exception as failure:  # noqa: BLE001 - an error is a reply too
                wire.sent.append({"method": "ERROR", "params": {"message": str(failure)}})
            else:
                wire.sent.append({"method": "REPLY"})

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def replied(self, within: float = 5.0) -> bool:
        self.thread.join(within)
        return not self.thread.is_alive()


def _order(wire: _Wire) -> List[str]:
    return [m for m in wire.methods() if m in ("bindingCall", "fileChooser", "REPLY", "ERROR")]


@pytest.mark.parametrize("method", ["bringToFront", "requests", "consoleMessages"])
def test_the_binding_call_reaches_the_client_before_the_reply(method):
    server, wire, engine, page = _page()
    _calls(page)
    command = _Command(server, wire, method)
    assert command.replied()          # nothing is asked of the page, which could not answer here
    assert _order(wire) == ["bindingCall", "REPLY"]
    assert engine.asked == 0
    engine.answer.set()


@pytest.mark.parametrize("method", ["bringToFront", "requests", "consoleMessages"])
def test_the_file_chooser_reaches_the_client_before_the_reply(method):
    server, wire, engine, page = _page()
    gates = _choosers(page, wire)
    _opens(page)
    command = _Command(server, wire, method)
    assert not command.replied(0.3)
    gates[0].set()
    assert command.replied()
    assert _order(wire) == ["fileChooser", "REPLY"]


def test_an_error_reply_comes_after_the_events_too():
    server, wire, engine, page = _page()

    def refused(method, params=None):
        raise RuntimeError("the engine said no")

    page.send = refused
    gates = _choosers(page, wire)
    _opens(page)
    command = _Command(server, wire)
    assert not command.replied(0.3)
    gates[0].set()
    assert command.replied()
    assert _order(wire) == ["fileChooser", "ERROR"]


def test_a_call_made_after_the_engine_answered_holds_nothing():
    server, wire, engine, page = _page()
    gates = _choosers(page, wire)
    _opens(page)
    taken = threading.Event()
    owed = page.events_owed

    def numbered():
        wait = owed()
        taken.set()
        return wait

    page.events_owed = numbered
    command = _Command(server, wire)
    assert taken.wait(5)
    assert not command.replied(0.3)
    _opens(page)                   # the reply has its number already: this one is not waited for
    gates[0].set()
    assert command.replied()
    assert _order(wire) == ["fileChooser", "REPLY"]
    gates[1].set()


def test_a_command_sent_while_the_function_runs_does_not_wait_for_it():
    server, wire, engine, page = _page()
    _calls(page)
    assert _Command(server, wire).replied()
    assert _Command(server, wire).replied()      # the client has not answered the call: nothing waits for that
    assert _order(wire) == ["bindingCall", "REPLY", "REPLY"]


@pytest.mark.parametrize("gone", ["the page closes", "the engine dies"])
def test_the_wait_ends_when_nothing_more_can_be_said(gone):
    server, wire, engine, page = _page()
    gates = _choosers(page, wire)
    _opens(page)
    command = _Command(server, wire)
    assert not command.replied(0.3)
    if gone == "the page closes":
        page.released()
    else:
        page.conn._closed = True
    assert command.replied()
    gates[0].set()


def test_a_page_that_never_got_such_an_event_owes_nothing():
    server, wire, engine, page = _page()
    assert page.events_owed() is None
    assert _Command(server, wire).replied()
    assert "_owed_events" not in page.__dict__


def test_a_command_answered_at_once_does_not_hold_a_worker_to_wait():
    server, wire, engine, page = _page()
    gates = _choosers(page, wire)
    _opens(page)
    with may_answer_later():
        answer = server.handle({"guid": "page@1", "method": "consoleMessages", "params": {}})
    assert isinstance(answer, Deferred)
    gates[0].set()


def test_closing_the_browser_ends_the_wait_for_an_event_that_never_comes():
    """`Browser.close` says every page closed, and a closed page says nothing more: a command that waits for one of its events is
    answered, and the close does not wait for it. The connection here stays open, so nothing but the announcement ends the wait."""
    server, wire, engine, page = _page()
    browser = BrowserDispatcher.__new__(BrowserDispatcher)
    context = BrowserContextDispatcher.__new__(BrowserContextDispatcher)
    for made, guid, parent in ((browser, "browser@1", None), (context, "context@1", browser)):
        made.server, made.guid, made.parent, made.disposed = server, guid, parent, False
        server.register(made)
    browser.conn = page.context.browser.conn
    browser.conn.close = lambda: None
    browser._starter = page.context.browser.thread_starter
    browser._end_lock, browser._end_claimed, browser._artifacts = threading.Lock(), False, {}
    context._announce_lock, context._announced_closed = threading.RLock(), False
    browser.contexts = [context]
    browser.stop_persona_watch = lambda: None
    browser.begin_closing = browser.end_waits_of = lambda closing: None
    context.browser, context.pages, context._exposed = browser, [page], {}
    context.released = lambda: None
    page.context = context
    page.server.adopt(page, context)
    page._close_lock, page._announced_closed, page._ended = threading.RLock(), False, threading.Event()
    page._detach_listeners = lambda: None
    gates = _choosers(page, wire)
    _opens(page)
    command = _Command(server, wire)
    assert not command.replied(0.3)
    closing = threading.Thread(target=browser.op_close, args=({},), daemon=True)
    closing.start()
    closing.join(5)
    assert not closing.is_alive()
    assert command.replied()
    gates[0].set()
