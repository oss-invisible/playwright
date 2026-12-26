"""Each parameter the client sends changes what the server does, or the call is refused: nothing is taken and forgotten.

The client's own methods are run against a channel that records, so the words the server is given here are the words `_pw` really puts on the wire
(`clear_cookies(name=re.compile(...))` does not send `name`: it sends `nameRegexSource`). The handler is run against an engine that records its commands.
"""
from __future__ import annotations

import asyncio
import re

import pytest

from _browser_census import closes_with_the_test
from invisible_core.juggler.connection import EventListeners
from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import BrowserContextDispatcher, BrowserDispatcher, Server
from invisible_playwright._pw._impl._browser_context import BrowserContext


class _Channel:
    def __init__(self) -> None:
        self.sent = []

    async def send(self, method, timeout_calculator, params=None):
        self.sent.append((method, params or {}))


def _sent_by(client_method, **arguments):
    """The parameters the client's method puts on the wire for these arguments."""
    client = type("Client", (), {})()
    client._channel = _Channel()
    asyncio.run(client_method(client, **arguments))
    return client._channel.sent[0][1]


class _Context:
    def __init__(self) -> None:
        self.commands = []

    def _browser_send(self, method, params):
        self.commands.append(method)


@pytest.mark.parametrize("filters", [
    dict(name="a"),
    dict(domain="example.com"),
    dict(path="/x"),
    dict(name=re.compile("^a")),
    dict(domain=re.compile("example")),
    dict(path=re.compile("/x")),
], ids=["name", "domain", "path", "name-pattern", "domain-pattern", "path-pattern"])
def test_a_filtered_clear_cookies_clears_nothing(filters):
    context = _Context()
    with pytest.raises(ProtocolException) as failure:
        BrowserContextDispatcher.op_clear_cookies(context, _sent_by(BrowserContext.clear_cookies, **filters))
    assert context.commands == [], "cookies were cleared although only some were asked for: %s" % context.commands
    assert "whole context" in str(failure.value)


def test_clear_cookies_without_a_filter_still_clears():
    context = _Context()
    BrowserContextDispatcher.op_clear_cookies(context, _sent_by(BrowserContext.clear_cookies))
    assert context.commands == ["Browser.clearCookies"]


class _Engine(EventListeners):
    def __init__(self) -> None:
        super().__init__()
        closes_with_the_test(self)
        self.sent = []

    def startup_send(self, method, params=None):
        return self.send(method, params)

    def send(self, method, params=None, session=None, timeout=30):
        self.sent.append((method, params))
        return {"browserContextId": "CTX"}


@pytest.mark.parametrize("more", [{}, {"origin": "http://a.test"}, {"send": "always"}, {"origin": "http://a.test", "send": "unauthorized"}],
                         ids=["plain", "origin", "send", "origin-and-send"])
def test_a_context_with_credentials_hands_the_engine_only_the_words_it_has(more):
    """`send` is Playwright's word for its request client, which this server does not have, and the engine refuses a property it does
    not know: a context asked with it was not opened. Stock hands the browser `username`, `password` and `origin`."""
    engine = _Engine()
    browser = BrowserDispatcher(Server(), None, engine, "151.0")
    engine.sent.clear()
    credentials = dict({"username": "u", "password": "p"}, **more)
    browser._apply_context_options("CTX", {"timezoneId": "America/New_York", "locale": "en-US", "httpCredentials": credentials})
    expected = {key: value for key, value in credentials.items() if key != "send"}
    assert [params for method, params in engine.sent if method == "Browser.setHTTPCredentials"] == [
        {"browserContextId": "CTX", "credentials": expected}]
