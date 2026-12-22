"""A selector engine of the caller's is refused where it is asked: at `selectors.register()` of this package's client, and at the server for the
`selectorEngines` of a context and the `registerSelectorEngine` that a standard client sends through `launch_server()`.

The injected script takes no such engine, so the call used to succeed and the first selector that named the engine found nothing.

No browser: the dispatcher is built the way `test_a_viewport_that_does_not_fit_the_screen_of_the_seed_is_refused.py` builds it.
"""
from __future__ import annotations

import asyncio

import pytest

from invisible_core.juggler.connection import EventListeners
from invisible_playwright.sync_api import Error
from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler import perimeter
from invisible_playwright._juggler.server import BrowserContextDispatcher, BrowserDispatcher, BrowserTypeDispatcher, Server
from invisible_playwright._pw._impl._selectors import Selectors
from _browser_census import closes_with_the_test

pytestmark = pytest.mark.unit

ENGINE = {"name": "tag", "source": "({query: (root, selector) => root.querySelector(selector), queryAll: (root, s) => []})"}


class _Connection(EventListeners):
    def __init__(self):
        super().__init__()
        closes_with_the_test(self)
        self.sent = []

    def startup_send(self, method, params=None):
        return self.send(method, params, timeout=None)

    def send(self, method, params=None, session=None, timeout=30):
        self.sent.append(method)
        return {}


def test_the_client_refuses_at_register():
    async def register():
        await Selectors(asyncio.get_running_loop(), None).register("tag", script=ENGINE["source"])

    with pytest.raises(Error) as refused:
        asyncio.run(register())
    assert perimeter.SELECTOR_ENGINES_REFUSED in str(refused.value)


def test_a_context_with_an_engine_is_refused_and_nothing_reaches_the_engine():
    conn = _Connection()
    browser = BrowserDispatcher(Server(), None, conn, "151.0")
    conn.sent.clear()
    with pytest.raises(ProtocolException) as refused:
        browser._apply_context_options("CTX", {"selectorEngines": [ENGINE]})
    assert str(refused.value) == perimeter.SELECTOR_ENGINES_REFUSED
    assert conn.sent == []


def test_a_persistent_context_with_an_engine_is_refused_before_the_browser_starts(tmp_path):
    browser_type = BrowserTypeDispatcher(Server())
    with pytest.raises(ProtocolException) as refused:
        browser_type.op_launch_persistent({"userDataDir": str(tmp_path), "selectorEngines": [ENGINE]})
    assert str(refused.value) == perimeter.SELECTOR_ENGINES_REFUSED


def test_a_context_answers_register_selector_engine_with_the_same_sentence():
    assert BrowserContextDispatcher.METHODS["registerSelectorEngine"] == "op_register_selector_engine"
    with pytest.raises(ProtocolException) as refused:
        BrowserContextDispatcher.op_register_selector_engine(None, {"selectorEngine": ENGINE})
    assert str(refused.value) == perimeter.SELECTOR_ENGINES_REFUSED
