"""`response.body()` waits for the end of the response with no time limit, as Playwright's does: a response that streams for longer than a few
seconds was read before its end and failed with the engine's "request not found". And `request.response()` asked before the response arrived waits for it."""
import threading
from types import SimpleNamespace

import pytest

from invisible_playwright._juggler.dispatcher import Deferred, ProtocolException, Server, TargetClosedError, may_answer_later
from invisible_playwright._juggler.server import FrameDispatcher, PageDispatcher, ResponseDispatcher, _pack_headers
from invisible_playwright._juggler.web_sockets import PageWebSockets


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
    navigation_id = None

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


def _response_of(content_type, navigation_id):
    response = ResponseDispatcher.__new__(ResponseDispatcher)
    response.request = _Request()
    response.request.navigation_id = navigation_id
    response._headers = _pack_headers([{"name": "Content-Type", "value": content_type}])
    return response


def test_the_body_of_a_multipart_document_is_refused_and_says_what_to_read():
    response = _response_of("multipart/x-mixed-replace; boundary=b", "nav-1")
    with pytest.raises(ProtocolException) as raised:
        response.op_body({})
    assert str(raised.value) == (
        "response.body() is not available for a multipart/x-mixed-replace document: the engine does not keep its parts. When the "
        "parts are HTML, the page on show is the last one: read it with page.content(), or frame.content() in a frame.")
    assert not response.request.ended          # refused at once: the end of such a response may never come


@pytest.mark.parametrize("content_type, navigation_id", [("multipart/x-mixed-replace; boundary=b", None), ("text/html", "nav-1")],
                         ids=["a-multipart-that-is-no-document", "a-plain-document"])
def test_the_body_of_any_other_response_is_read(content_type, navigation_id):
    assert _response_of(content_type, navigation_id).op_body({}) == {"binary": "bGF0ZQ=="}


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
        page.context = SimpleNamespace(emit=lambda name, params: None, browser=SimpleNamespace(conn=conn),
                                       listened=frozenset({"request"}))
        page.lifecycle = SimpleNamespace(favicons=SimpleNamespace(is_favicon=lambda request_id: False))
        page.frame = SimpleNamespace(frame_id="frame-1")
        page.frame_for = lambda frame_id: SimpleNamespace(channel={"guid": "page@1"})
        page._requests, page._request_log = {}, []
        page.web_sockets = PageWebSockets(page)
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


def _admitted_then_gone(page, guid, method, params, gone):
    """The message is read while its object is there, and a worker takes it after the page has gone."""
    message = {"guid": guid, "method": method, "params": params}
    page.server.admit(message)
    if gone == "the page crashes":
        page._on_juggler_event("Page.crashed", {})
    page.dispose()
    return message


@pytest.mark.parametrize("method", ["response", "rawRequestHeaders"])
@pytest.mark.parametrize("gone, error, said", [
    ("the page crashes", ProtocolException, "Page crashed"),
    ("the page closes", TargetClosedError, "Target page, context or browser has been closed"),
])
def test_a_call_asked_before_the_page_goes_says_why_it_went(gone, error, said, method):
    """As Playwright's server, which ends the operations in progress on a crashed page with the crash. Never an answer read from the
    object, which has let go of what it held."""
    page = _Page_of_events()
    message = _admitted_then_gone(page, page._requests["1"].guid, method, {}, gone)
    with pytest.raises(error) as raised:
        page.server.handle(message)
    assert type(raised.value) is error and str(raised.value) == said


def test_a_call_of_a_frame_asked_before_the_page_crashes_says_the_crash():
    page = _Page_of_events()
    frame = FrameDispatcher.__new__(FrameDispatcher)
    frame.server, frame.guid, frame.parent, frame.disposed, frame.page = page.server, "frame@1", page, False, page
    page.server.register(frame)
    message = _admitted_then_gone(page, "frame@1", "evaluateExpression", {"expression": "1"}, "the page crashes")
    with pytest.raises(ProtocolException) as raised:
        page.server.handle(message)
    assert str(raised.value) == "Page crashed"


def test_a_call_that_arrives_after_the_page_has_crashed_is_the_closed_target_error():
    page = _Page_of_events()
    guid = page._requests["1"].guid
    page._on_juggler_event("Page.crashed", {})
    page.dispose()
    with pytest.raises(TargetClosedError):
        page.server.handle({"guid": guid, "method": "response", "params": {}})


def test_the_response_is_waited_for_off_the_worker():
    page = _Page_of_events()
    with may_answer_later():
        answer = page.server.handle({"guid": page._requests["1"].guid, "method": "response", "params": {}})
    assert isinstance(answer, Deferred)
