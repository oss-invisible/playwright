"""A command whose target is gone answers Playwright's `TargetClosedError`, not the engine's words.

The upstream suite, `test_browser_type_launch_should_reject_all_promises_when_browser_is_closed`: a `page.evaluate` in flight when the
page is closed answered "Runtime.callFunction: ERROR: cannot find session with id ..." (`juggler/protocol/Dispatcher.js`) when the
engine's reply arrived before the server knew the page was closed."""
from __future__ import annotations

import pytest

from invisible_core.juggler.connection import ProtocolError
from invisible_playwright._juggler.dispatcher import Dispatcher, Server, TargetClosedError

CLOSED = "Target page, context or browser has been closed"


class _Page(Dispatcher):
    TYPE = "Page"
    METHODS = {"evaluate": "op_evaluate"}

    failure: Exception

    def op_evaluate(self, params):
        raise self.failure


def _answer(failure: Exception) -> BaseException:
    server = Server()
    page = _Page.__new__(_Page)
    page.server, page.guid, page.parent, page.disposed = server, "page@1", None, False
    page.failure = failure
    server.register(page)
    with pytest.raises(Exception) as caught:
        server.handle({"guid": "page@1", "method": "evaluate", "params": {}})
    return caught.value


@pytest.mark.parametrize("words", ['Runtime.callFunction: ERROR: cannot find session with id "4"', "Page.navigate: Target closed",
                                   "Page.screenshot: Session closed"])
def test_a_target_that_is_gone_is_said_as_playwright_says_it(words):
    error = _answer(ProtocolError(words))
    assert type(error) is TargetClosedError and str(error) == CLOSED


def test_a_browser_that_died_keeps_the_account_of_why_after_the_message():
    error = _answer(TargetClosedError("Runtime.callFunction: the pipe closed: exit code 1"))
    assert type(error) is TargetClosedError
    assert str(error) == CLOSED + "\nRuntime.callFunction: the pipe closed: exit code 1"


@pytest.mark.parametrize("words", ["Runtime.callFunction: Failed to find execution context with id = 7",
                                   "Runtime.callFunction: Execution context was destroyed!"])
def test_a_context_that_navigated_away_keeps_its_own_error(words):
    failure = ProtocolError(words)
    assert _answer(failure) is failure
