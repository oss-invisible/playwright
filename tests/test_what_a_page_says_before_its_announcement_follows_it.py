"""The page errors and the console messages of a page that is not announced yet reach the client after the `page` event.

A popup's document writes to the console and throws while it loads, before the client has heard of the popup. Said as they
came, they reached the client before `page`: a `page.on("console")` or `page.on("pageerror")` added at that event never heard
them. Stock Playwright keeps what is said before its `Page` is initialized, and `_markInitialized` emits `page`, then every page
error, then every console message (driver 1.61.1, coreBundle.js:21441-21446), at most 200 of a kind, dropped twenty at a time
(`ensureArrayLimit`, :21335-21339).

NO BROWSER HERE: the product's own dispatcher with the fields these two paths read, and a context that records what it is told.
"""
from __future__ import annotations

import threading

import pytest

from invisible_playwright._juggler.server import PageDispatcher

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
