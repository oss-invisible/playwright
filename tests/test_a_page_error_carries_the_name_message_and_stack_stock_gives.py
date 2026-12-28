"""An error a page did not catch reaches the caller with the name, message and stack stock Playwright gives.

Every `page.on("pageerror")` said `name == "Error"`, and the true type sat inside the message (`TypeError: x is null`);
the stack was the frames as Firefox writes them. Stock Playwright splits the text of Juggler at its first `:`
(`splitErrorMessage`, packages/isomorphic/stackTrace.ts) and builds the stack from that text and the frames in the
`    at f (url:1:2)` form (`_onUncaughtError`, server/firefox/ffPage.ts), tag v1.61.0: those two functions are the source
of every expected value here.
"""
from __future__ import annotations

import pytest

from invisible_playwright._juggler.server import PageDispatcher
from invisible_playwright._pw._impl._helper import parse_error

pytestmark = pytest.mark.unit


def _told(message, stack):
    """What the client is told for one `Page.uncaughtError`: the live event and the log `page_errors()` reads."""
    page = PageDispatcher.__new__(PageDispatcher)
    page.guid = "page@test"
    page._error_log = []
    page._announced = True
    live = []
    page.context = type("Context", (), {"emit": lambda _self, name, params: live.append((name, params))})()
    page._on_juggler_event("Page.uncaughtError", {"message": message, "stack": stack, "location": {
        "url": "http://a/x.js", "lineNumber": 3, "columnNumber": 5}})
    [(name, params)] = live
    assert name == "pageError" and page._error_log == [params]
    return parse_error(params["error"]["error"])


def test_the_type_is_the_name_and_the_frames_are_written_as_stock_writes_them():
    error = _told("TypeError: can't access property \"x\", o is null",
                  "f@http://a/x.js:3:5\n@http://a/x.js:9:1\n")
    assert error.name == "TypeError"
    assert error.message == "can't access property \"x\", o is null"
    assert error.stack == ("TypeError: can't access property \"x\", o is null\n"
                           "    at f (http://a/x.js:3:5)\n"
                           "    at  (http://a/x.js:9:1)")


@pytest.mark.parametrize("text, name, message", [
    ("uncaught exception: boom: twice", "uncaught exception", "boom: twice"),
    ("no colon at all", "", "no colon at all"),
    ("Error:", "Error", "Error:"),
])
def test_the_text_is_split_at_its_first_colon_as_stock_splits_it(text, name, message):
    error = _told(text, "")
    assert (error.name, error.message, error.stack) == (name, message, text + "\n")
