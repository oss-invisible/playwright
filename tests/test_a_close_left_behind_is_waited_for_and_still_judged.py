"""The step of `test_a_web_socket_is_told_as_on_stock_e2e.py` whose next document is held until the client has the close of the socket left
behind: the server answers once it is told, says so when it was never told, and the record is red in every form but stock's.

NO BROWSER HERE: the step's own server and judge.
"""
from __future__ import annotations

import threading
import urllib.request

import pytest

import test_a_web_socket_is_told_as_on_stock_e2e as told
from _servers import LocalServer

pytestmark = pytest.mark.unit

FIRST = ["framereceived", "first"]
SAID = {"url": "ws://s/stays", "events": [FIRST, ["close", True]], "is_closed": True}


@pytest.fixture(autouse=True)
def fresh():
    told.close_told.clear()
    told.gave_up.clear()


@pytest.fixture
def pages():
    server = LocalServer(("127.0.0.1", 0), told._Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _get(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=30) as answer:
        return answer.status


def test_the_next_document_is_answered_once_the_close_is_told(pages):
    answered = []
    asking = threading.Thread(target=lambda: answered.append(_get(pages + "/next")))
    asking.start()
    asking.join(0.5)
    assert asking.is_alive() and not answered
    told.close_told.set()
    asking.join(30)
    assert answered == [200] and not told.gave_up.is_set()


def test_a_close_never_told_is_answered_past_the_limit_and_is_red(pages, monkeypatch):
    monkeypatch.setattr(told, "HELD", 0.1)
    assert _get(pages + "/next") == 200 and told.gave_up.is_set()
    with pytest.raises(AssertionError):
        told._judge_left_behind(SAID)


def test_the_form_of_stock_is_the_one_that_passes():
    told._judge_left_behind(SAID)


@pytest.mark.parametrize("wrong", [
    {"url": "u", "events": [], "is_closed": False},
    {"url": "u", "events": [["close", True]], "is_closed": True},
    {"url": "u", "events": [FIRST], "is_closed": False},
    {"url": "u", "events": [FIRST, ["socketerror", "lost"]], "is_closed": False},
    {"url": "u", "events": [FIRST, ["close", False]], "is_closed": True},
    {"url": "u", "events": [FIRST, ["close", True], ["close", True]], "is_closed": True},
    {"url": "u", "events": [FIRST], "is_closed": True},
    {"url": "u", "events": [FIRST, ["close", True]], "is_closed": False},
], ids=["nothing-heard", "closed-unheard", "no-close", "another-event", "closed-said-open", "closed-twice", "closed-without-the-event",
        "event-without-closed"])
def test_a_record_that_says_something_else_is_red(wrong):
    with pytest.raises(AssertionError):
        told._judge_left_behind(wrong)
