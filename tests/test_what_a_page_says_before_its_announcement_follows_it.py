"""The page errors and the console messages of a page that is not announced yet reach the client after the `page` event.

A popup's document writes to the console and throws while it loads, before the client has heard of the popup. Said as they
came, they reached the client before `page`: a `page.on("console")` or `page.on("pageerror")` added at that event never heard
them. Stock Playwright keeps what is said before its `Page` is initialized, and `_markInitialized` emits `page`, then every page
error, then every console message (driver 1.61.1, coreBundle.js:21441-21446), at most 200 of a kind, dropped twenty at a time
(`ensureArrayLimit`, :21335-21339).

The address too: stock emits `page` when the popup is ready, before it hears the frame's next navigation, so at that event a popup
is on the document it was born with. Ours is announced a round trip after the ready, and a navigation heard in between is told
after `page`.

NO BROWSER HERE: the product's own dispatcher with the fields these two paths read, and a context that records what it is told.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from invisible_playwright._juggler.dispatcher import Server
from invisible_playwright._juggler.server import FrameDispatcher, PageDispatcher

pytestmark = pytest.mark.unit


def _page():
    told = []
    page = PageDispatcher.__new__(PageDispatcher)
    page.guid, page.named, page.disposed = "page@test", True, False
    page._close_lock, page._announce_lock = threading.RLock(), threading.RLock()
    page._announced, page._announced_closed, page._holds_initial_commit = False, False, False
    page._said_before_announcement, page._unsaid_errors, page._unsaid_console = [], [], []
    page._console_log, page._error_log, page._set_content_markers = [], [], {}
    page._console_cleared_at = page._error_cleared_at = 0.0

    def emit(name, params):
        if name == "console":
            told.append((name, params["text"]))
        elif name == "pageError":
            told.append((name, params["error"]["error"]["message"]))
        else:
            told.append((name,))

    page.context = type("Context", (), {"emit": lambda _self, name, params: emit(name, params)})()
    return page, told


def _log(page, text, **more):
    page._deliver("Runtime.console", dict({"type": "log", "args": [{"value": text}]}, **more))


def _throw(page, text, **more):
    page._deliver("Page.uncaughtError", dict({"message": text, "stack": ""}, **more))


def test_what_was_said_first_follows_the_page_event_once_errors_before_messages():
    page, told = _page()
    _log(page, "first log")
    _throw(page, "first boom")
    _log(page, "second log")
    _throw(page, "second boom")
    assert told == []
    page.announce(page.context, replay=True)
    _log(page, "live")
    _throw(page, "live boom")
    assert told == [("page",), ("pageError", "first boom"), ("pageError", "second boom"),
                    ("console", "first log"), ("console", "second log"), ("console", "live"), ("pageError", "live boom")]


def test_what_was_said_before_anybody_listened_is_told_to_nobody():
    page, told = _page()
    _log(page, "past", late=True, age=10)
    _throw(page, "past boom", late=True, age=10)
    page.announce(page.context, replay=True)
    assert told == [("page",)]
    assert [e["text"] for e in page._console_log] == ["past"] and len(page._error_log) == 1


def test_a_page_closed_before_its_announcement_says_nothing():
    page, told = _page()
    _log(page, "log")
    _throw(page, "boom")
    page._announced_closed = True
    page.announce(page.context, replay=True)
    assert told == []


def test_the_messages_kept_for_the_announcement_are_capped_as_stock_caps_them():
    page, told = _page()
    for number in range(201):
        _log(page, "log %d" % number)
    page.announce(page.context, replay=True)
    assert told == [("page",)] + [("console", "log %d" % number) for number in range(20, 201)]


class _Server:
    """What a dispatcher needs to send: the addresses the client is told, and the `load` of a document, in the list of the context's."""

    def __init__(self, told):
        self.told, self._tree_lock = told, threading.RLock()

    def _names_a_gone_object(self, params):
        return False

    def send_up(self, message):
        if message["method"] == "navigated":
            self.told.append(("navigated", message["params"]["url"]))
        elif message["params"].get("add") == "load":
            self.told.append(("load",))


class _Lifecycle:
    """The record of a popup's main frame, and what the lifecycle does with a commit: it writes the record, then calls its hook."""

    ready, main_frame = True, "F"

    def __init__(self, url):
        self._cv = threading.Condition()
        self.record = SimpleNamespace(url=url, name="", _commits=[], states=set())

    def frame(self, frame_id):
        return self.record

    def heard(self, url):
        self.record.url, self.record.states = url, {"commit"}
        self.record._commits = self.record._commits + [(len(self.record._commits) + 1, "n%d" % len(self.record._commits), url)]

    def commit(self, page, url):
        self.heard(url)
        with self._cv:
            page._on_lifecycle("commit", "F", url, navigation=self.record._commits[-1][1])


def _popup(born):
    """A popup as `_build` leaves it, its main frame still without an address, and its record in the lifecycle on `born`."""
    page, told = _page()
    page.lifecycle = _Lifecycle(born)
    page.session, page.main_frame_id, page._held = "S", "F", None
    page._popup, page._holds_initial_commit = True, True
    page._calls_waiting, page._navigation_requests, page._frames = {}, {}, {}
    page._visit = lambda url: None
    frame = FrameDispatcher.__new__(FrameDispatcher)
    frame.server, frame.guid, frame.disposed, frame.named = _Server(told), "frame@test", False, True
    frame.page, frame.frame_id, frame.url, frame.name = page, "F", "", ""
    frame.told_commit, frame.told_states = None, {"commit"}
    page.frame = frame
    # REGISTERED, AS THE SERVER LEAVES IT: the registry writes marks of its own on a dispatcher, and the state of a page must not share
    # their names.
    page.parent = None
    Server().register(page)
    return page, told


def _ready(page):
    page._route_juggler_event("Page.ready", {}, "S")


OPENED = "http://localhost/doc?k=writego"


@pytest.mark.parametrize("hooked", [True, False], ids=["heard by the hook", "found by the reconciliation"])
def test_a_popup_navigated_once_ready_is_on_its_birth_address_at_the_page_event(hooked):
    page, told = _popup("about:blank")
    _ready(page)
    if hooked:
        page.lifecycle.commit(page, OPENED)
    else:
        page.lifecycle.heard(OPENED)
        page.say_initial_commit()
    page.frame.emit("loadstate", {"add": "load"})
    _log(page, "log")
    _throw(page, "boom")
    assert told == [("navigated", "about:blank")]
    page.announce(page.context, replay=True)
    assert told == [("navigated", "about:blank"), ("page",), ("navigated", OPENED), ("pageError", "boom"), ("console", "log"),
                    ("load",)]
    page.lifecycle.commit(page, OPENED + "#live")
    assert told[-1] == ("navigated", OPENED + "#live")


def test_a_popup_whose_address_never_answered_has_none_at_the_page_event():
    page, told = _popup("")
    _ready(page)
    page.lifecycle.commit(page, "http://localhost/drop")
    assert told == []
    page.announce(page.context, replay=True)
    assert told == [("page",), ("navigated", "http://localhost/drop")]


def test_a_popup_whose_document_came_before_the_ready_is_on_it_at_the_page_event():
    page, told = _popup("about:blank")
    page.lifecycle.commit(page, OPENED)
    _ready(page)
    page.announce(page.context, replay=True)
    assert told == [("navigated", OPENED), ("page",)]
