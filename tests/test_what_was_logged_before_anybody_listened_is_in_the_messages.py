"""`console_messages()` and `page_errors()` also hold what a page logged before anybody listened to it.

The engine makes the agents of a frame of another site when the client first needs them, so what such a frame logged before that
was heard by nobody. Firefox keeps it: `Page.takePastMessages` hands it over (`late`, with its `age` in milliseconds) before it
answers, and both calls send it before they read their log. The log is in the order things were said, and no listener is told of
what is past. Neither call waits for an engine that cannot answer: with a dialog open nothing is asked (the engine holds what goes
to the page until the dialog closes, and the reader may be the one who closes it), and a process that is busy past the bound of the
command leaves the log as it is, without an error."""
from __future__ import annotations

import time

import pytest

from invisible_core.juggler import connection as juggler
from invisible_playwright._juggler.server import (BrowserDispatcher, BrowserTypeDispatcher, JugglerServer, LocalUtilsDispatcher,
                                                  PageDispatcher)
from invisible_playwright._pw._impl._helper import parse_error
from _waits import wait_until
from test_a_closed_context_leaves_nothing_in_the_registry import ScriptedJuggler


class _Keeping(ScriptedJuggler):
    """An engine that holds what was said before anybody listened, and hands it over when asked, before it answers."""

    def __init__(self):
        super().__init__()
        self.asked = 0
        self.held = []
        self.gone = False
        self.stuck = False      # the process of the page runs a script that does not end
        self.bounds = []        # the seconds each ask was given

    def send(self, method, params=None, session=None, timeout=30):
        if method != "Page.takePastMessages":
            return super().send(method, params, session, timeout)
        self.asked += 1
        self.bounds.append(timeout)
        if self.stuck:
            raise juggler.ReplyTimeout("Page.takePastMessages: no response in %s s" % timeout)
        if self.gone:
            raise juggler.TargetClosedError("the target is gone")
        held, self.held = self.held, []
        for event, body in held:
            self.dispatch_event(event, dict(body, late=True), session)
        return {}


def _console(text, age=None):
    return "Runtime.console", dict({"type": "log", "args": [{"value": text}]}, **({} if age is None else {"age": age}))


def _error(text, age=None):
    return "Page.uncaughtError", dict({"frameId": "ft1", "message": text, "stack": ""}, **({} if age is None else {"age": age}))


@pytest.fixture
def opened():
    engine, server = _Keeping(), JugglerServer()
    try:
        browser_type = BrowserTypeDispatcher(server)
        LocalUtilsDispatcher(server)
        browser = BrowserDispatcher(server, browser_type, engine, "firefox/1")
        context = server.object(server.handle({"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])
        server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
        (page,) = browser._page_targets.values()
        yield engine, server, page
    finally:
        server.shutdown()


def _says(engine, event):
    method, body = event
    engine.dispatch_event(method, body, engine.sessions["t1"])


def _messages(server, page):
    return [m["text"] for m in server.handle({"guid": page.guid, "method": "consoleMessages", "params": {}})["messages"]]


def _errors(server, page):
    told = server.handle({"guid": page.guid, "method": "pageErrors", "params": {}})["errors"]
    return [parse_error(e["error"]).message for e in told]


@pytest.mark.parametrize("read,event", [(_messages, _console), (_errors, _error)], ids=["console_messages", "page_errors"])
def test_each_call_takes_what_the_engine_held_before_it_reads_its_log(opened, read, event):
    engine, server, page = opened
    _says(engine, event("heard"))
    engine.held = [event("held", age=60_000)]
    assert read(server, page) == ["held", "heard"]
    assert engine.asked == 1


def test_what_was_held_is_in_the_order_it_was_said(opened):
    """Frames of different processes hand theirs over one after the other, each in its own order."""
    engine, server, page = opened
    _says(engine, _console("heard"))
    engine.held = [_console("held-late", age=1_000), _console("held-early", age=5_000)]
    assert _messages(server, page) == ["held-early", "held-late", "heard"]


def test_the_cap_drops_what_was_said_first_also_when_it_arrives_last(opened):
    engine, server, page = opened
    for number in range(PageDispatcher.LOG_LIMIT):
        _says(engine, _console("heard %d" % number))
    engine.held = [_console("held", age=60_000)]
    told = _messages(server, page)
    assert len(told) == PageDispatcher.LOG_LIMIT and told[0] == "heard 0"
    assert engine.asked == 1


def test_no_listener_is_told_of_what_is_past(opened):
    engine, server, page = opened
    told = []
    emit = page.context.emit
    page.context.emit = lambda name, params=None: (told.append(name), emit(name, params))
    for event in (_console("held", age=1_000), _error("held", age=1_000)):
        _says(engine, (event[0], dict(event[1], late=True)))
    assert told == []
    _says(engine, _console("heard"))
    _says(engine, _error("heard"))
    assert told == ["console", "pageError"]


@pytest.mark.parametrize("read,event,clear", [(_messages, _console, "clearConsoleMessages"), (_errors, _error, "clearPageErrors")],
                         ids=["console_messages", "page_errors"])
def test_what_was_said_before_a_clear_does_not_come_back(opened, read, event, clear):
    engine, server, page = opened
    server.handle({"guid": page.guid, "method": clear, "params": {}})
    # What follows is said after the clear: the coarsest monotonic clock ticks every 16 ms, so wait until it has moved.
    cleared = time.monotonic()
    assert wait_until(lambda: time.monotonic() > cleared, 30, lambda: time.sleep(0.001))
    engine.held = [event("before the clear", age=60_000), event("after the clear", age=0)]
    assert read(server, page) == ["after the clear"]


@pytest.mark.parametrize("read,event", [(_messages, _console), (_errors, _error)], ids=["console_messages", "page_errors"])
def test_a_page_that_is_gone_answers_with_what_it_was_told(opened, read, event):
    engine, server, page = opened
    _says(engine, event("heard"))
    engine.gone = True
    assert read(server, page) == ["heard"]


def _dialog_opens(engine):
    _says(engine, ("Page.dialogOpened", {"dialogId": "d1", "type": "confirm", "message": "go on?", "defaultValue": ""}))


@pytest.mark.parametrize("read,event", [(_messages, _console), (_errors, _error)], ids=["console_messages", "page_errors"])
def test_with_a_dialog_open_the_log_is_read_and_the_engine_is_asked_nothing(opened, read, event):
    engine, server, page = opened
    told = {}
    emit = page.context.emit
    page.context.emit = lambda name, params=None: (told.__setitem__(name, params), emit(name, params))
    _says(engine, event("heard"))
    engine.held = [event("held", age=60_000)]
    _dialog_opens(engine)
    assert read(server, page) == ["heard"]
    assert engine.asked == 0
    server.handle({"guid": told["dialog"]["dialog"]["guid"], "method": "accept", "params": {}})
    assert read(server, page) == ["held", "heard"]
    assert engine.asked == 1


def test_a_dialog_of_a_document_the_page_left_holds_nothing(opened):
    """A navigation closes the dialog of the document it leaves, and the engine says nothing of it: nobody answers that one."""
    engine, server, page = opened
    _dialog_opens(engine)
    _says(engine, ("Page.navigationCommitted", {"frameId": page.main_frame_id, "navigationId": "n2",
                                                "url": "http://a.test/next", "name": ""}))
    _messages(server, page)
    assert engine.asked == 1


@pytest.mark.parametrize("read,event", [(_messages, _console), (_errors, _error)], ids=["console_messages", "page_errors"])
def test_a_process_that_does_not_answer_leaves_the_log_as_it_is(opened, read, event):
    engine, server, page = opened
    _says(engine, event("heard"))
    engine.stuck = True
    assert read(server, page) == ["heard"]
    assert engine.bounds == [30.0], "the bound of a command nobody gave a timeout"


#: Every type the engine's `Runtime.console` can carry, and what `console_message.type` says for it on stock Playwright. The engine
#: has two sources (juggler content/Runtime.js): the values of `consoleLevelToProtocolType` for what a script says with `console.*`,
#: and `typeNames` for the lines of Firefox's console service (debug, info, warn, error). Stock's server passes each on as it is but
#: `warn` (`_onConsole`, server/firefox/ffPage.ts, v1.61).
_STOCK_TYPES = dict({kind: kind for kind in (
    "dir", "log", "debug", "info", "error", "warning", "dirxml", "table", "trace", "clear", "startGroup", "startGroupCollapsed",
    "endGroup", "assert", "profile", "profileEnd", "count", "countReset", "timeLog", "timeEnd", "timeStamp")}, warn="warning")


def test_every_type_the_engine_can_say_is_told_as_stock_tells_it(opened):
    engine, server, page = opened
    for said in _STOCK_TYPES:
        _says(engine, ("Runtime.console", {"type": said, "args": [{"value": said}]}))
    told = server.handle({"guid": page.guid, "method": "consoleMessages", "params": {}})["messages"]
    assert {message["text"]: message["type"] for message in told} == _STOCK_TYPES
