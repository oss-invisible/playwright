"""A served browser closes the context of a client that left while the context was still being made.

`RemoteEndpoint._client_gone` closes the contexts that exist when the connection ends. A `newContext` or a `newPage` still in the works makes its
context after that, and the context then had no one to close it: it lived as long as the browser. The context is made by a thread that works out
the answer, so the client can leave in the middle of it (the check of the exit alone takes up to 20 s).
"""
from __future__ import annotations

import itertools

import pytest

from invisible_core.juggler.connection import EventListeners
from invisible_playwright._juggler import remote
from invisible_playwright._juggler.dispatcher import TargetClosedError
from invisible_playwright._juggler.server import LocalUtilsDispatcher
from _browser_census import closes_with_the_test

pytestmark = pytest.mark.unit


class _Engine(EventListeners):
    """The commands a context needs to be made and removed; `during_the_birth` runs inside `Browser.createBrowserContext`."""

    def __init__(self):
        super().__init__()
        closes_with_the_test(self)
        self.removed = []
        self.pages = []
        self.during_the_birth = lambda: None
        self._contexts = itertools.count(1)

    def startup_send(self, method, params=None):
        return {}

    def post(self, method, params=None, session=None):
        pass

    def send(self, method, params=None, session=None, timeout=30):
        if method == "Browser.createBrowserContext":
            self.during_the_birth()
            return {"browserContextId": "c%d" % next(self._contexts)}
        if method == "Browser.removeBrowserContext":
            self.removed.append(params["browserContextId"])
        if method == "Browser.newPage":
            self.pages.append(params)
            raise AssertionError("a page was asked for a client that left")
        return {}


@pytest.fixture
def served():
    server = remote._SharedServer()
    browser_type = remote.SharedBrowserType(server)
    LocalUtilsDispatcher(server)
    conn = _Engine()
    browser = remote.SharedBrowserDispatcher(server, browser_type, conn, "firefox/1")
    endpoint = remote.RemoteEndpoint(server, browser_type, browser)
    yield endpoint, conn
    endpoint.close()
    server.shutdown()


class _Loop:
    """The client's event loop, which the tests never run."""

    def call_soon_threadsafe(self, call, *args):
        call(*args)


def _send(endpoint, client, method, params):
    token = remote.CURRENT_CLIENT.set(client)
    try:
        return endpoint._dispatch(client, {"id": 1, "guid": endpoint.browser.guid, "method": method, "params": params})
    finally:
        remote.CURRENT_CLIENT.reset(token)


def _contexts(endpoint):
    return [o for o in endpoint.server._objects.values() if o.TYPE == "BrowserContext" and not o.disposed]


@pytest.mark.parametrize("method, params", [("newContext", {}), ("newPage", {})])
def test_a_context_born_after_its_client_left_is_closed(served, method, params):
    endpoint, engine = served
    client = remote.RemoteClient(endpoint, None, _Loop(), {})

    def leave():
        client.stop_pump()                  # the connection ended...
        endpoint._client_gone(client)       # ...and its leaving found no context yet

    engine.during_the_birth = leave
    with pytest.raises(TargetClosedError):
        _send(endpoint, client, method, params)
    assert engine.removed == ["c1"], "the context of the client that left stayed in the browser"
    assert not _contexts(endpoint)
    assert not engine.pages


def test_a_context_of_a_client_that_stays_is_kept(served):
    endpoint, engine = served
    client = remote.RemoteClient(endpoint, None, _Loop(), {})
    _send(endpoint, client, "newContext", {})
    assert engine.removed == []
    assert len(_contexts(endpoint)) == 1
