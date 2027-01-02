"""`webauthn_request_pending` and `cancel_webauthn_request` send the engine's command on the page's own session and read its answer whole.

The commands are the engine's (`automation/webauthn-cancel`); what is held here is the wrapper's half, with no browser: the command
goes to the dispatcher of THIS page (whose `send` carries the page's session), with no parameter (the client cannot name a request),
and the answer is a boolean or an error, never a guess. An engine without the command is told apart from a refusal, a page of another
process is refused with a sentence, and the async function does not hold the loop while the engine answers.
The browser half, the page's rejection compared with the one of the prompt's Cancel, is
`tests/test_a_webauthn_request_the_client_cancels_is_rejected_as_by_cancel_e2e.py`.
"""
from __future__ import annotations

import asyncio
import inspect
import threading

import pytest

from invisible_core.juggler import connection as juggler

from invisible_playwright import _webauthn
from invisible_playwright import async_api, sync_api
from invisible_playwright._pw._impl._errors import Error, TargetClosedError

pytestmark = pytest.mark.unit


class Dispatcher:
    """A page's dispatcher: records each command and answers from `answers` (a value, or an exception to raise)."""

    def __init__(self, answers):
        self.answers = answers
        self.sent = []

    def send(self, command, params, timeout=None):
        self.sent.append((command, params))
        answer = self.answers[command]
        if isinstance(answer, BaseException):
            raise answer
        return answer


class Server:
    def __init__(self, objects):
        self.objects = objects

    def object(self, guid):
        return self.objects[guid]


class Impl:
    def __init__(self, guid, server, closed=False):
        self._guid = guid
        self._closed = closed
        self._connection = type("Connection", (), {"_transport": type("Transport", (), {"_server": server})()})()

    def is_closed(self):
        return self._closed


class Page:
    """A page of the public API: the client's object behind `_impl_obj`."""

    def __init__(self, impl):
        self._impl_obj = impl


def _two_pages(answers_a, answers_b=None):
    a, b = Dispatcher(answers_a), Dispatcher(answers_b or {})
    server = Server({"page@a": a, "page@b": b})
    return Page(Impl("page@a", server)), a, b


def test_each_command_goes_to_the_dispatcher_of_its_page_with_no_parameter():
    page, mine, other = _two_pages({_webauthn.PENDING: {"pending": True}, _webauthn.CANCEL: {"cancelled": True}})
    assert sync_api.webauthn_request_pending(page) is True
    assert sync_api.cancel_webauthn_request(page) is True
    assert mine.sent == [("Page.webAuthnRequestPending", {}), ("Page.cancelWebAuthnRequest", {})]
    assert other.sent == [], "a command reached the dispatcher of another page"


def test_nothing_pending_is_false_and_says_so():
    page, _, _ = _two_pages({_webauthn.PENDING: {"pending": False}, _webauthn.CANCEL: {"cancelled": False}})
    assert sync_api.webauthn_request_pending(page) is False
    assert sync_api.cancel_webauthn_request(page) is False


@pytest.mark.parametrize("answer", [None, {}, {"pending": 1}, {"pending": "true"}, {"cancelled": True}])
def test_an_answer_that_is_not_a_boolean_is_an_error_not_a_guess(answer):
    page, _, _ = _two_pages({_webauthn.PENDING: answer})
    with pytest.raises(Error, match="Page.webAuthnRequestPending answered"):
        sync_api.webauthn_request_pending(page)


def test_an_engine_without_the_command_says_which_feature_it_lacks():
    refusal = juggler.ProtocolError("Page.cancelWebAuthnRequest: ERROR: method 'Page.cancelWebAuthnRequest' is not supported")
    page, _, _ = _two_pages({_webauthn.CANCEL: refusal})
    with pytest.raises(NotImplementedError, match="automation/webauthn-cancel") as caught:
        sync_api.cancel_webauthn_request(page)
    assert caught.value.__cause__ is refusal


def test_another_refusal_of_the_engine_is_raised_as_it_is():
    refusal = juggler.ProtocolError("Page.cancelWebAuthnRequest: ERROR: something else")
    page, _, _ = _two_pages({_webauthn.CANCEL: refusal})
    with pytest.raises(juggler.ProtocolError) as caught:
        sync_api.cancel_webauthn_request(page)
    assert caught.value is refusal


def test_a_closed_page_and_a_closed_pipe_are_a_closed_target():
    page, mine, _ = _two_pages({_webauthn.PENDING: {"pending": True}})
    page._impl_obj._closed = True
    with pytest.raises(TargetClosedError):
        sync_api.webauthn_request_pending(page)
    assert mine.sent == [], "a command was sent for a closed page"

    page, _, _ = _two_pages({_webauthn.CANCEL: juggler.TargetClosedError("the pipe closed")})
    with pytest.raises(TargetClosedError):
        sync_api.cancel_webauthn_request(page)


def test_a_page_served_by_another_process_is_refused_with_a_sentence():
    impl = Impl("page@a", None)
    with pytest.raises(Error, match="a browser this process launched"):
        sync_api.webauthn_request_pending(Page(impl))


def test_the_async_function_asks_off_the_loop_and_returns_the_answer():
    """The engine's answer is waited for in another thread: the loop keeps running meanwhile."""
    release = threading.Event()
    ticks = []

    class Slow(Dispatcher):
        def send(self, command, params, timeout=None):
            assert release.wait(10), "the loop never ran while the engine was being asked"
            return super().send(command, params, timeout)

    slow = Slow({_webauthn.CANCEL: {"cancelled": True}})
    page = Page(Impl("page@a", Server({"page@a": slow})))

    async def main():
        async def tick():
            ticks.append(1)
            release.set()
        asked = asyncio.ensure_future(async_api.cancel_webauthn_request(page))
        await asyncio.sleep(0)
        await tick()
        return await asked

    assert asyncio.run(main()) is True
    assert ticks == [1]
    assert slow.sent == [("Page.cancelWebAuthnRequest", {})]


def test_both_apis_export_the_two_functions():
    for module in (sync_api, async_api):
        assert {"webauthn_request_pending", "cancel_webauthn_request"} <= set(module.__all__), module.__name__
        assert inspect.iscoroutinefunction(module.cancel_webauthn_request) is (module is async_api)
        assert inspect.iscoroutinefunction(module.webauthn_request_pending) is (module is async_api)
