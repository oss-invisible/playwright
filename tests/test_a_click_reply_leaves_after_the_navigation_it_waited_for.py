"""A click or a key press that waited for a navigation is replied to after `navigated` has left.

The place of the reply is taken as the engine answers the last command of the gesture, which can be before the commit: what the
engine says next is held behind the reply (`way_out.Answer`). `Frame._waiting_after` then waits for the navigation the gesture set
off, and the place is given up when that wait sleeps, so the order came out right whenever there was something to wait for. With the
navigation already read when the wait started, it returned without sleeping and the reply left first: `page.url`, read right after
the click, still named the address the page had left (1 to 3 runs in a hundred on Windows, 2026-12-27).

Here the engine's messages are read before the wait starts, so the order does not depend on a machine.
"""
from __future__ import annotations

import contextvars
import functools
from types import SimpleNamespace

import pytest

from invisible_playwright._juggler.server import FrameDispatcher
from invisible_playwright._juggler.way_out import ANSWERING, Answer, Lanes, WayOut
from test_same_document_navigation import _page_with_one_frame

pytestmark = pytest.mark.unit

PAGE = Lanes(frozenset({"page@1"}))
REPLY = {"id": 1, "result": {}}


def _a_new_document(lifecycle):
    lifecycle._on_event("Page.linkClicked", {"phase": "after"})
    lifecycle._on_event("Page.navigationStarted",
                        {"frameId": "F1", "navigationId": "N1", "url": "http://127.0.0.1/next"})
    lifecycle._on_event("Page.navigationCommitted",
                        {"frameId": "F1", "navigationId": "N1", "url": "http://127.0.0.1/next"})


def _same_document(url):
    return lambda lifecycle: lifecycle._on_event("Page.sameDocumentNavigation", {"frameId": "F1", "url": url})


#: what the engine says after it answered the last command of the gesture, and the address the client hears
NAVIGATIONS = {
    "new_document": (_a_new_document, "http://127.0.0.1/next"),
    "pushState": (_same_document("http://127.0.0.1/reports"), "http://127.0.0.1/reports"),
    "fragment": (_same_document("http://127.0.0.1/#next"), "http://127.0.0.1/#next"),
}


def _a_click(after_the_answer):
    """Every message the client is handed by one click, in the order it is handed them. `after_the_answer(lifecycle, say)` is what
    the engine's reader does between the answer of the gesture and the start of the wait."""
    page, frame = _page_with_one_frame()
    way = WayOut(lambda message, about: PAGE)
    heard: list = []
    say = functools.partial(way.send, heard.append)
    frame.emit = lambda method, params=None: say({"guid": "frame@1", "method": method, "params": params})
    answer = Answer(way, lambda: PAGE)
    caller = SimpleNamespace(page=SimpleNamespace(lifecycle=page.lifecycle, main_frame_id="F1"),
                             _timeout=lambda params: 30.0)

    def gesture():
        answer.answered(answer.writing())
        # On the reader's thread no call is being answered.
        contextvars.Context().run(after_the_answer, page.lifecycle, say)

    token = ANSWERING.set(answer)
    try:
        FrameDispatcher._waiting_after(caller, {}, gesture)
    finally:
        ANSWERING.reset(token)
    answer.say(functools.partial(say, REPLY))
    return heard


@pytest.mark.parametrize("name", sorted(NAVIGATIONS))
def test_the_navigation_a_click_waited_for_reaches_the_client_before_its_reply(name):
    navigate, url = NAVIGATIONS[name]

    heard = _a_click(lambda lifecycle, say: navigate(lifecycle))

    methods = [message.get("method", "reply") for message in heard]
    said = [message["params"]["url"] for message in heard if message.get("method") == "navigated"]
    assert said == [url], heard
    assert methods[-1] == "reply" and methods.count("reply") == 1, methods


def test_a_click_that_navigates_nowhere_is_replied_to_where_its_last_command_answered():
    heard = _a_click(lambda lifecycle, say: say({"guid": "page@1", "method": "console", "params": {}}))

    assert [message.get("method", "reply") for message in heard] == ["reply", "console"]
