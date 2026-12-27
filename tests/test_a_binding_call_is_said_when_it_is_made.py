"""A call of an exposed function is said to the client in the turn of the engine's message, before what the page does next.

⛔ WHAT WENT WRONG. Saying a call asked the engine for the address of the calling document first. A page that writes `alert()` right
after the call is stopped by the dialog and answers nothing, so the client heard the dialog before the call: for `binding(x); alert(1)`
the order was the wrong one. Playwright's server asks nothing (`PageBinding.dispatch`). The address travels with the call, said by
the engine with it.

A call still has to name a frame whose address the client has, so it waits for what will say it - the context, or the commit of the
document that called - and for that only, never for time.

NO BROWSER HERE: the real dispatchers over a scripted Juggler connection. Every engine event is handled on the thread of the test.

Known-bad: a call said after a question to the engine.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, List

import pytest

from invisible_playwright._juggler.server import BrowserDispatcher, BrowserTypeDispatcher, JugglerServer, LocalUtilsDispatcher

from test_a_closed_context_leaves_nothing_in_the_registry import ScriptedJuggler

pytestmark = pytest.mark.unit

URL = "http://127.0.0.1/"
#: the address of the same document as the engine says it when it was opened with a user and a password
WITH_CREDENTIALS = "http://user:pw@127.0.0.1/"
#: the session, the main frame and the main world of the first page of `ScriptedJuggler`
SESSION, FRAME, WORLD = "s1", "ft1", "et1"


class _Wire:
    def __init__(self) -> None:
        self.sent: List[Dict] = []

    def emit_message(self, message: Dict) -> None:
        self.sent.append(message)


class _Engine(ScriptedJuggler):
    """A page that has written `alert()` after its call: a function run in it is not answered until the test says so."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: List[str] = []
        self.answer = threading.Event()

    def send(self, method, params=None, session=None, timeout=30):
        if method == "Runtime.callFunction":
            self.asked.append(method)
            self.answer.wait(20)
            return {"result": {"value": "about:blank"}}
        return super().send(method, params, session, timeout)


class _Scene:
    def __init__(self, server, wire: _Wire, engine: _Engine, page) -> None:
        self.server, self.wire, self.engine, self.page = server, wire, engine, page
        self.from_here = len(wire.sent)

    def says(self, method: str, params: Dict) -> None:
        self.engine.dispatch_event(method, params, SESSION)

    def call(self, name: str, context: str = WORLD, address: str = "about:blank") -> None:
        self.page._exposed.add(name)
        self.says("Page.bindingCalled", {"executionContextId": context, "name": name, "seq": 1, "args": [], "address": address})

    def started(self, frame: str = FRAME, url: str = URL, navigation: str = "n-") -> None:
        self.says("Page.navigationStarted", {"frameId": frame, "navigationId": navigation + frame, "url": url})

    def committed(self, frame: str = FRAME, url: str = URL) -> None:
        self.says("Page.navigationCommitted", {"frameId": frame, "navigationId": "n-" + frame, "url": url, "name": ""})

    def heard(self) -> List[str]:
        """What the client was told since the page was made, of the events these tests order."""
        names: Dict[str, str] = {}
        out: List[str] = []
        for message in self.wire.sent[self.from_here:]:
            method, params = message.get("method"), message.get("params") or {}
            if method == "__create__" and params.get("type") == "BindingCall":
                names[params["guid"]] = params["initializer"]["name"]
            elif method == "bindingCall":
                out.append("call " + names[params["binding"]["guid"]])
            elif method in ("dialog", "navigated", "frameDetached"):
                out.append(method)
        return out


@pytest.fixture
def scene():
    server = JugglerServer()
    wire = _Wire()
    server.attach(wire)
    browser_type = BrowserTypeDispatcher(server)
    LocalUtilsDispatcher(server)
    engine = _Engine()
    browser = BrowserDispatcher(server, browser_type, engine, "firefox/1")
    context = server.object(server.handle({"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])
    server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
    (page,) = browser._page_targets.values()
    made = _Scene(server, wire, engine, page)
    yield made
    engine.answer.set()
    server.shutdown()


def test_the_client_hears_the_call_before_the_dialog_written_after_it(scene):
    scene.call("first")
    scene.says("Page.dialogOpened", {"dialogId": "d1", "type": "alert", "message": "1"})
    scene.engine.answer.set()
    end = time.monotonic() + 5.0
    while "call first" not in scene.heard() and time.monotonic() < end:
        time.sleep(0.01)
    assert scene.heard() == ["call first", "dialog"]
    assert scene.engine.asked == []


def test_a_call_of_a_context_the_engine_has_not_said_waits_for_it(scene):
    scene.call("first", context="late")
    assert scene.heard() == []
    scene.says("Runtime.executionContextCreated", {"executionContextId": "late", "auxData": {"frameId": FRAME, "name": ""}})
    assert scene.heard() == ["call first"]


def test_a_call_of_a_document_not_committed_yet_waits_for_its_commit(scene):
    scene.started()
    scene.call("first", address=URL)
    assert scene.heard() == []
    assert scene.page.events_owed() is None          # the reply of a command waits for no such call
    scene.committed()
    assert scene.heard() == ["navigated", "call first"]


def test_a_call_of_the_document_on_screen_does_not_wait_for_a_navigation_in_flight(scene):
    scene.started()
    scene.call("first")
    assert scene.heard() == ["call first"]


@pytest.mark.parametrize("told", [True, False], ids=["the client was told the document", "only the lifecycle heard it"])
def test_the_user_and_password_of_an_address_do_not_tell_two_documents_apart(scene, told):
    """The engine says a document by its address with the user and password it was opened with, and the address of a call is its
    `location.href`, which has neither: a call of the document on screen waits for no navigation in flight."""
    if told:
        scene.started(url=WITH_CREDENTIALS)
        scene.committed(url=WITH_CREDENTIALS)
    else:
        scene.page.lifecycle.frame(FRAME).url = WITH_CREDENTIALS
    scene.started(url="http://b.test/", navigation="next-")
    scene.call("first", address=URL)
    assert scene.heard() == ["navigated", "call first"]


def test_the_calls_of_a_context_are_said_in_the_order_they_were_made(scene):
    scene.started()
    scene.call("first", address=URL)
    scene.call("second")
    assert scene.heard() == []
    scene.committed()
    assert scene.heard() == ["navigated", "call first", "call second"]


@pytest.mark.parametrize("end", ["the navigation is aborted", "the context is destroyed", "the worlds are cleared",
                                 "the frame leaves"])
def test_the_wait_ends_with_what_was_waited_for(scene, end):
    scene.says("Page.frameAttached", {"frameId": "child", "parentFrameId": FRAME})
    scene.says("Runtime.executionContextCreated", {"executionContextId": "ec", "auxData": {"frameId": "child", "name": ""}})
    scene.started("child")
    scene.call("first", context="ec", address=URL)
    assert scene.heard() == []
    method, params = {
        "the navigation is aborted": ("Page.navigationAborted", {"frameId": "child", "navigationId": "n-child",
                                                                 "errorText": "NS_BINDING_ABORTED"}),
        "the context is destroyed": ("Runtime.executionContextDestroyed", {"executionContextId": "ec"}),
        "the worlds are cleared": ("Runtime.executionContextsCleared", {}),
        "the frame leaves": ("Page.frameDetached", {"frameId": "child"}),
    }[end]
    scene.says(method, params)
    assert scene.heard() == ["call first"] + (["frameDetached"] if end == "the frame leaves" else [])


def test_the_client_is_told_the_arguments_as_the_engine_said_them_and_nothing_of_the_address(scene):
    scene.page._exposed.add("notify")
    args = [{"n": 1}, {"d": "2020-01-01T00:00:00.000Z"}, {"o": [], "id": 1}]
    scene.says("Page.bindingCalled", {"executionContextId": WORLD, "name": "notify", "seq": 3, "args": args, "address": "about:blank"})
    (made,) = [m["params"] for m in scene.wire.sent[scene.from_here:]
               if m.get("method") == "__create__" and m["params"].get("type") == "BindingCall"]
    assert sorted(made["initializer"]) == ["args", "frame", "name"] and made["initializer"]["args"] == args
