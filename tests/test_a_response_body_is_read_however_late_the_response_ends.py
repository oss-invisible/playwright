"""`response.body()` waits for the end of the response with no time limit, as Playwright's does: a response that streams for longer than a few
seconds was read before its end and failed with the engine's "request not found". And `request.response()` asked before the response arrived waits for it."""
import threading
from types import SimpleNamespace

import pytest

from invisible_playwright._juggler.dispatcher import Deferred, ProtocolException, Server, TargetClosedError, may_answer_later
from invisible_playwright._juggler.server import PageDispatcher, ResponseDispatcher


class _Page:
    def __init__(self, request):
        self.request = request

    def send(self, method, params):
        if not self.request.ended:
            raise RuntimeError('Request "17" is not found')
        return {"base64body": "bGF0ZQ=="}


class _Request:
    """A request whose response ends later than any time limit: only a wait with none sees its end."""

    request_id = "17"

    def __init__(self):
        self.ended = False
        self.page = _Page(self)

    def wait_end(self, timeout=None):
        if timeout is None:
            self.ended = True


def test_the_body_of_a_response_that_ends_late_is_read():
    response = ResponseDispatcher.__new__(ResponseDispatcher)
    response.request = _Request()
    assert response.op_body({}) == {"binary": "bGF0ZQ=="}


# `request.response()` asked before the response arrived: it waits, as Playwright's server does. Known-bad: answering at once with what the
# request holds, which is None (`RequestDispatcher.response` in `AT_ONCE`).

class _Page_of_events:
    """A page fed by the engine's events, through its own handlers."""

    def __new__(cls):
        server = Server()
        server.attach(SimpleNamespace(emit_message=lambda message: None))
        conn = _Conn()
        page = PageDispatcher.__new__(PageDispatcher)
        page.server, page.guid, page.parent, page.disposed = server, "page@1", None, False
        page.context = SimpleNamespace(emit=lambda name, params: None, browser=SimpleNamespace(conn=conn))
        page.lifecycle = SimpleNamespace(favicons=SimpleNamespace(is_favicon=lambda request_id: False))
        page.frame = SimpleNamespace(frame_id="frame-1")
        page.frame_for = lambda frame_id: SimpleNamespace(channel={"guid": "page@1"})
        page._requests, page._request_log = {}, []
        server.register(page)
        page._on_juggler_event("Network.requestWillBeSent", {"requestId": "1", "url": "http://here/", "frameId": "frame-1"})
        return page


class _Conn:
    _closed = False

    def __init__(self):
        self.listeners = set()

    def add_close_listener(self, listener):
        self.listeners.add(listener)

    def remove_close_listener(self, listener):
        self.listeners.discard(listener)


class _Asking:
    """`Request.response` on a thread of its own, as the server's pool runs it."""

    def __init__(self, page):
        self.request = page._requests["1"]
        self.answer = self.failure = None

        def run():
            try:
                self.answer = self.request.op_response({})
            except Exception as failure:  # noqa: BLE001 - an error is an answer too
                self.failure = failure

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def waits(self):
        self.thread.join(0.3)
        return self.thread.is_alive()

    def over(self):
        self.thread.join(5)
        return not self.thread.is_alive()


def test_the_response_asked_before_it_arrives_is_the_one_that_arrives():
    page = _Page_of_events()
    asking = _Asking(page)
    assert asking.waits(), asking.answer
    page._on_juggler_event("Network.responseReceived", {"requestId": "1", "status": 200})
    assert asking.over()
    assert asking.answer == {"response": asking.request.response.channel}
    assert asking.request.op_response({}) == asking.answer
    assert not page.context.browser.conn.listeners


def test_the_response_of_a_request_that_fails_meanwhile_is_null():
    page = _Page_of_events()
    asking = _Asking(page)
    assert asking.waits(), asking.answer
    page._on_juggler_event("Network.requestFailed", {"requestId": "1", "errorCode": "NS_ERROR_NET_RESET"})
    assert asking.over()
    assert asking.answer == {"response": None}


@pytest.mark.parametrize("gone", ["the page closes", "the engine dies"])
def test_the_response_waited_for_when_nothing_more_can_be_said_is_the_closed_target_error(gone):
    page = _Page_of_events()
    asking = _Asking(page)
    assert asking.waits(), asking.answer
    if gone == "the page closes":
        page.dispose()
    else:
        for listener in list(page.context.browser.conn.listeners):
            listener()
    assert asking.over()
    assert isinstance(asking.failure, TargetClosedError), asking.answer


def test_the_response_waited_for_when_the_page_crashes_is_the_crash_error():
    page = _Page_of_events()
    asking = _Asking(page)
    assert asking.waits(), asking.answer
    # The order of `juggler/TargetRegistry.js`: the crash is told, then the target goes.
    page._on_juggler_event("Page.crashed", {})
    page.dispose()
    assert asking.over()
    assert type(asking.failure) is ProtocolException and str(asking.failure) == "Page crashed", (asking.failure, asking.answer)


def test_the_response_is_waited_for_off_the_worker():
    page = _Page_of_events()
    with may_answer_later():
        answer = page.server.handle({"guid": page._requests["1"].guid, "method": "response", "params": {}})
    assert isinstance(answer, Deferred)
