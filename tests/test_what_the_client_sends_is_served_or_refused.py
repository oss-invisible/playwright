"""Each parameter the client sends changes what the server does, or the call is refused: nothing is taken and forgotten.

The client's own methods are run against a channel that records, so the words the server is given here are the words `_pw` really puts on the wire
(`clear_cookies(name=re.compile(...))` does not send `name`: it sends `nameRegexSource`). The handler is run against an engine that records its commands.
"""
from __future__ import annotations

import asyncio
import re

import pytest

from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import BrowserContextDispatcher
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
