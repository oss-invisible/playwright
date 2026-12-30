"""Each parameter the client sends changes what the server does, or the call is refused: nothing is taken and forgotten.

The client's own methods are run against a channel that records, so the words the server is given here are the words `_pw` really puts on the wire
(`clear_cookies(name=re.compile(...))` does not send `name`: it sends `nameRegexSource`). The handler is run against an engine that records its commands.
"""
from __future__ import annotations

import asyncio
import queue
import re
import threading
import time
import types
import warnings

import contextlib

import pytest

from _browser_census import closes_with_the_test
from invisible_core.juggler.connection import EventListeners, ProtocolError
from invisible_core.juggler.keyboard import MODIFIER_MASK
from invisible_playwright._juggler import dispatcher, remote, transport
from invisible_playwright._juggler.dispatcher import Deferred, ProtocolException, TargetClosedError, may_answer_later
from invisible_playwright._juggler.server import (BrowserContextDispatcher, BrowserDispatcher, BrowserTypeDispatcher, ElementHandleDispatcher, FrameDispatcher,
                                                  JugglerServer, LocalUtilsDispatcher, Server)
from invisible_playwright._juggler.way_out import ANSWERING
from invisible_playwright._pw._impl._browser_context import BrowserContext
from invisible_playwright._pw._impl._helper import parse_error
from test_a_closed_context_leaves_nothing_in_the_registry import ScriptedJuggler
import test_pointer_server as _pointer_server
from test_pointer_server import _boxes_of, build_page

#: the fixture of the other module, under its own name
clock = _pointer_server.clock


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


def _cookie(name, domain, path="/"):
    return {"name": name, "value": "v-" + name, "domain": domain, "path": path, "expires": -1, "httpOnly": True,
            "secure": False, "sameSite": "None"}


_SID, _TRACKER, _THEME = (_cookie("sid", "app.example.com"), _cookie("sid", ".tracker.test"),
                          _cookie("theme", "app.example.com", "/x"))


class _Jar:
    """The cookie commands of the engine over a list. A cookie added already expired takes out the one of its name, domain and
    path (Firefox, `CookieStorage::AddCookie`), and never a partitioned one: `Browser.setCookies` names no partition."""

    _COOKIE_FIELDS = BrowserContextDispatcher._COOKIE_FIELDS
    _context_cookies = BrowserContextDispatcher._context_cookies
    _set_cookies = BrowserContextDispatcher._set_cookies

    def __init__(self, cookies, partitioned=()) -> None:
        self.cookies, self.partitioned = list(cookies), list(partitioned)
        self.commands, self.expired = [], []

    def _browser_send(self, method, params):
        self.commands.append(method)
        if method == "Browser.getCookies":
            return {"cookies": [dict(cookie) for cookie in self.cookies + self.partitioned]}
        if method == "Browser.setCookies":
            for added in params["cookies"]:
                assert added["expires"] == 0, "a cookie was put back instead of being taken out: %s" % added
                self.expired.append(added)
                key = (added["name"], added["domain"], added["path"])
                self.cookies = [c for c in self.cookies if (c["name"], c["domain"], c["path"]) != key]


@pytest.mark.parametrize("filters, stay", [
    (dict(name="sid"), [_THEME]),
    (dict(domain="app.example.com"), [_TRACKER]),
    (dict(path="/x"), [_SID, _TRACKER]),
    (dict(name=re.compile("^the")), [_SID, _TRACKER]),
    (dict(domain=re.compile("TRACKER", re.IGNORECASE)), [_SID, _THEME]),
    (dict(path=re.compile("^/$")), [_THEME]),
    (dict(name="sid", domain="app.example.com"), [_TRACKER, _THEME]),
    (dict(name="si"), [_SID, _TRACKER, _THEME]),
], ids=["name", "domain", "path", "name-pattern", "domain-pattern", "path-pattern", "name-and-domain", "no-match"])
def test_a_filtered_clear_cookies_takes_out_the_chosen_cookies_and_touches_no_other(filters, stay):
    jar = _Jar([_SID, _TRACKER, _THEME])
    BrowserContextDispatcher.op_clear_cookies(jar, _sent_by(BrowserContext.clear_cookies, **filters))
    assert jar.cookies == stay
    assert "Browser.clearCookies" not in jar.commands, "the whole context was cleared"
    assert sorted(c["value"] for c in jar.expired) == sorted(c["value"] for c in [_SID, _TRACKER, _THEME] if c not in stay)


def test_a_filtered_clear_cookies_that_leaves_a_partitioned_cookie_says_so():
    jar = _Jar([_SID, _THEME], partitioned=[_TRACKER])
    with pytest.raises(ProtocolException) as failure:
        BrowserContextDispatcher.op_clear_cookies(jar, _sent_by(BrowserContext.clear_cookies, name="sid"))
    assert "1 of the chosen ones are still there" in str(failure.value)
    assert jar.cookies == [_THEME] and jar.partitioned == [_TRACKER]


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


# ------------------------------------------------------------------- slow_mo


class _Held:
    """`time` as the dispatcher sees it, with a `sleep` that notes what it was asked and, on a transport, lasts until it is released."""

    def __init__(self, monkeypatch, blocks=False) -> None:
        self.events = []
        self.asleep = threading.Event()
        self.release = threading.Event()
        if not blocks:
            self.release.set()

        def sleep(seconds):
            self.events.append(("slept", seconds))
            self.asleep.set()
            assert self.release.wait(10), "the test never released the wait"

        monkeypatch.setattr(dispatcher, "time", types.SimpleNamespace(sleep=sleep, monotonic=time.monotonic))


@pytest.fixture
def switch():
    server = Server()
    yield server
    server.shutdown()


def _a_frame(switch, slow_mo_ms):
    """A frame registered on `switch`, below a browser launched with that `slow_mo`."""
    frame = FrameDispatcher.__new__(FrameDispatcher)
    frame.server, frame.guid, frame.disposed, frame.page, frame.detached = switch, "frame@1", False, None, False
    frame.parent = types.SimpleNamespace(parent=None, guid="browser@1", slow_mo_ms=slow_mo_ms)
    switch.register(frame)
    return frame


def _command(monkeypatch, held, method, fails=False, before=lambda: None):
    def handler(self, sent):
        before()
        held.events.append("ran")
        if fails:
            raise ProtocolException("the command failed")
        return {"said": method}

    monkeypatch.setattr(FrameDispatcher, "op_" + method, handler)
    return {"guid": "frame@1", "method": method, "params": {}}


def _through_a_transport(switch, message):
    """What a transport does with the call: the reply is posted by the thread that has it."""
    with may_answer_later():
        result = switch.handle(message)
    assert isinstance(result, Deferred)
    replies, replied = [], threading.Event()

    def done(value, failure):
        replies.append((value, failure))
        replied.set()

    result.begin(done)
    return replies, replied


@pytest.mark.parametrize("fails", [False, True], ids=["a-result", "an-error"])
def test_slow_mo_holds_the_reply_of_a_command_the_protocol_flags(monkeypatch, switch, fails):
    held = _Held(monkeypatch, blocks=True)
    _a_frame(switch, 100)
    replies, replied = _through_a_transport(switch, _command(monkeypatch, held, "click", fails))
    assert held.asleep.wait(5), "the reply was not held"
    assert replies == [], "the reply left before the wait had ended"
    held.release.set()
    assert replied.wait(5)
    assert held.events == ["ran", ("slept", 0.1)]
    (value, failure), = replies
    assert (str(failure), value) == ("the command failed", None) if fails else (value, failure) == ({"said": "click"}, None)


@pytest.mark.parametrize("method,slow_mo_ms", [("title", 100), ("click", 0.0)], ids=["a-command-with-no-flag", "no-slow-mo"])
def test_nothing_else_is_held(monkeypatch, switch, method, slow_mo_ms):
    held = _Held(monkeypatch)
    _a_frame(switch, slow_mo_ms)
    replies, replied = _through_a_transport(switch, _command(monkeypatch, held, method))
    assert replied.wait(5)
    assert held.events == ["ran"] and replies == [({"said": method}, None)]


def test_slow_mo_holds_no_place_of_the_way_out(monkeypatch, switch):
    """The reply of a command whose place is taken in the order of the engine waits out of it: what comes after is not held back."""
    held = _Held(monkeypatch, blocks=True)
    _a_frame(switch, 100)
    monkeypatch.setattr(FrameDispatcher, "IN_ENGINE_ORDER", frozenset({"click"}))
    switch.lanes_of = lambda obj: None      # a place that holds back everything said after it

    def the_engine_answers():
        answer = ANSWERING.get()
        answer.answered(answer.writing())

    replies, replied = _through_a_transport(switch, _command(monkeypatch, held, "click", before=the_engine_answers))
    assert held.asleep.wait(5)
    said, out = [], threading.Event()
    switch.way_out.send(lambda message: (said.append(message), out.set()), {"method": "what another call says"})
    assert out.wait(5), "the place of the reply is held across the wait of slow_mo"
    assert said == [{"method": "what another call says"}] and replies == []
    held.release.set()
    assert replied.wait(5) and replies == [({"said": "click"}, None)]


@pytest.mark.parametrize("given,seconds", [({}, 0.0), ({"slowMo": 250.0}, 0.25)], ids=["not-given", "given"])
def test_a_launch_gives_its_browser_the_slow_mo_it_was_asked_for(monkeypatch, given, seconds):
    switch = Server()
    switch.attach(type("Transport", (), {"emit_message": lambda self, message: None})())
    monkeypatch.setattr("invisible_playwright._juggler.server.juggler.launch", lambda executable, profile_dir, **kwargs: _Engine())
    try:
        launched = BrowserTypeDispatcher(switch).op_launch(
            dict({"executablePath": "the-engine-of-this-launch", "firefoxUserPrefs": {}}, **given))
        below = types.SimpleNamespace(TYPE="Frame", parent=switch._objects[launched["browser"]["guid"]])
        with may_answer_later():
            assert switch._slow_mo(below, "click") == seconds
    finally:
        switch.shutdown()


def test_a_websocket_route_is_refused_and_says_what_still_reports_the_frames():
    engine, server = ScriptedJuggler(), JugglerServer()
    try:
        browser_type = BrowserTypeDispatcher(server)
        LocalUtilsDispatcher(server)
        browser = BrowserDispatcher(server, browser_type, engine, "firefox/1")
        context = server.handle({"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"]
        with pytest.raises(ProtocolException) as raised:
            server.handle({"guid": context, "method": "setWebSocketInterceptionPatterns", "params": {"patterns": [{"glob": "**"}]}})
        assert str(raised.value) == (
            "WebSocket routing is not implemented: Juggler reports websocket frames but has no command to hold or rewrite one, "
            "so a route that appeared to work would silently pass everything through. Remove the route_web_socket() call: "
            "page.on(\"websocket\") still gives each socket and its frames.")
    finally:
        server.shutdown()


_CLOSED = "Target page, context or browser has been closed"


class _Hanging(ScriptedJuggler):
    """An engine that holds one command until it is told to close something, and then fails it as the engine fails a command whose page is
    gone. The failure follows the close written to the engine, as in Firefox: the reason has to be kept before that."""

    def __init__(self, held):
        super().__init__()
        self.held, self.asked, self.answer = held, threading.Event(), threading.Event()

    def send(self, method, params=None, session=None, timeout=30):
        if method == self.held:
            self.asked.set()
            self.answer.wait(5)
            raise ProtocolError('%s: ERROR: cannot find session with id "s1"' % method)
        try:
            return super().send(method, params, session, timeout)
        finally:
            if method in ("Page.close", "Browser.removeBrowserContext", "Browser.close"):
                self.answer.set()


class _Posted(transport.InProcessTransport):
    """The in-process transport with its messages kept where the test reads them: no loop runs."""

    def __init__(self, loop, server):
        super().__init__(loop, server)
        self.got = queue.Queue()

    def emit_message(self, message):
        self.got.put(message)

    def replies_to(self, *ids):
        found = {}
        while set(found) != set(ids):
            message = self.got.get(timeout=10)
            if message.get("id") in ids:
                found[message["id"]] = message
        return found


@pytest.mark.parametrize("closed,asked,reason", [
    ("page", "page", "the run is over"), ("context", "page", "the account is done"), ("browser", "context", "the job was stopped"),
    ("page", "page", None),
], ids=["the-page-of-a-page-call", "the-context-of-a-page-call", "the-browser-of-a-context-call", "no-reason"])
def test_a_call_in_flight_at_a_close_says_the_reason_of_the_close(closed, asked, reason):
    """Playwright's server puts the `reason` of `close` in place of the text of every closed-target error of what was closed with it."""
    method, held, params = {"page": ("emulateMedia", "Page.setEmulatedMedia", {"media": "print"}),
                            "context": ("cookies", "Browser.getCookies", {"urls": []})}[asked]
    engine, server, loop = _Hanging(held), JugglerServer(), asyncio.new_event_loop()
    try:
        client = _Posted(loop, server)
        browser_type = BrowserTypeDispatcher(server)
        LocalUtilsDispatcher(server)
        browser = BrowserDispatcher(server, browser_type, engine, "firefox/1")
        context = server.object(server.handle({"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])
        server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
        (page,) = browser._page_targets.values()
        objects = {"page": page, "context": context, "browser": browser}
        def call(number, guid, name, said):     # as a worker of the transport takes it
            thread = threading.Thread(target=client._answer_message, daemon=True,
                                      args=({"id": number, "guid": guid, "method": name, "params": said},))
            thread.start()
            return thread

        call(1, objects[asked].guid, method, params)
        assert engine.asked.wait(10)
        call(2, objects[closed].guid, "close", {} if reason is None else {"reason": reason}).join(10)
        replies = client.replies_to(1, 2)
        assert "error" not in replies[2], replies[2]
        error = replies[1]["error"]["error"]
        assert error["name"] == "TargetClosedError"
        assert error["message"] == reason if reason else error["message"].startswith(_CLOSED), error["message"]
    finally:
        engine.answer.set()
        server.shutdown()
        loop.close()


def test_a_served_browser_says_the_reason_of_the_close_too():
    """The transport of `launch_server` builds its error reply in its own method."""
    page = dispatcher.Dispatcher.__new__(dispatcher.Dispatcher)
    page.parent, page.close_reason = None, "the run is over"
    posted = []
    server = types.SimpleNamespace(way_out=types.SimpleNamespace(send=lambda deliver, message, about: deliver(message)))
    remote.RemoteEndpoint._reply_error(types.SimpleNamespace(server=server), types.SimpleNamespace(post_message=posted.append),
                                       7, TargetClosedError(_CLOSED), page)
    assert posted[0]["error"]["error"]["message"] == "the run is over"


@pytest.mark.parametrize("of_context,said,strict", [
    (True, {}, True), (True, {"strict": False}, False), (None, {}, False), (None, {"strict": True}, True),
], ids=["the-contexts-default", "the-call-wins-over-it", "no-default", "the-call-alone"])
def test_strict_selectors_of_a_context_is_what_a_call_without_strict_takes(of_context, said, strict):
    """Playwright's `FrameSelectors`: the `strict` of the call, else the `strictSelectors` of the context."""
    engine, server = ScriptedJuggler(), JugglerServer()
    try:
        browser_type = BrowserTypeDispatcher(server)
        LocalUtilsDispatcher(server)
        browser = BrowserDispatcher(server, browser_type, engine, "firefox/1")
        asked = {} if of_context is None else {"strictSelectors": of_context}
        context = server.object(server.handle({"guid": browser.guid, "method": "newContext", "params": asked})["context"]["guid"])
        server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
        (page,) = browser._page_targets.values()
        assert page.frame._act_opts(said)["strict"] is strict
    finally:
        server.shutdown()


class _Recording(ScriptedJuggler):
    def __init__(self):
        super().__init__()
        self.sent = []

    def send(self, method, params=None, session=None, timeout=30):
        self.sent.append((method, dict(params or {})))
        return super().send(method, params, session, timeout)


@pytest.mark.parametrize("asked,told", [
    ({"contrast": "no-preference"}, ["no-preference"]), ({"contrast": "more"}, ["more"]), ({"contrast": "no-override"}, []), ({}, []),
], ids=["the-neutral-value", "a-value-the-engine-judges", "no-override", "nothing"])
def test_the_contrast_of_a_new_context_is_said_to_the_engine(asked, told):
    """It is said as `colorScheme`, `reducedMotion` and `forcedColors` are: the engine refuses what it cannot give."""
    engine, server = _Recording(), JugglerServer()
    try:
        browser_type = BrowserTypeDispatcher(server)
        LocalUtilsDispatcher(server)
        browser = BrowserDispatcher(server, browser_type, engine, "firefox/1")
        server.handle({"guid": browser.guid, "method": "newContext", "params": asked})
        assert [params["contrast"] for method, params in engine.sent if method == "Browser.setContrast"] == told
    finally:
        server.shutdown()


@pytest.mark.parametrize("clicks", [1, 2], ids=["a-click", "a-double-click"])
def test_the_delay_of_a_mouse_click_is_how_long_each_press_is_held(clock, clicks):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    page.call("mouseClick", {"x": 120.0, "y": 60.0, "clickCount": clicks, "delay": 150})
    presses = [e for e in page.log if e["m"] == "Page.dispatchMouseEvent" and e["type"] in ("mousedown", "mouseup")]
    assert [up["at"] - down["at"] for down, up in zip(presses[::2], presses[1::2])] == pytest.approx([150.0] * clicks)


@pytest.mark.parametrize("asked,read", [
    ({}, ["after", "last"]), ({"filter": "since-navigation"}, ["after", "last"]), ({"filter": "all"}, ["before", "after", "last"]),
], ids=["the-default", "since-navigation", "all"])
def test_the_console_and_the_errors_are_read_since_the_last_document(asked, read):
    """Playwright's default: what came since the main frame's last new document; a navigation inside the document cuts nothing."""
    engine, server = ScriptedJuggler(), JugglerServer()
    try:
        browser_type = BrowserTypeDispatcher(server)
        LocalUtilsDispatcher(server)
        browser = BrowserDispatcher(server, browser_type, engine, "firefox/1")
        context = server.object(server.handle({"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])
        server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
        (page,) = browser._page_targets.values()
        session, main = engine.sessions["t1"], page.main_frame_id
        def says(text):
            engine.dispatch_event("Runtime.console", {"type": "log", "args": [{"value": text}]}, session)
            engine.dispatch_event("Page.uncaughtError", {"frameId": main, "message": text, "stack": ""}, session)
        says("before")
        engine.dispatch_event("Page.navigationCommitted", {"frameId": main, "url": "http://a.test/", "name": ""}, session)
        says("after")
        engine.dispatch_event("Page.sameDocumentNavigation", {"frameId": main, "url": "http://a.test/#x"}, session)
        says("last")
        assert [m["text"] for m in server.handle({"guid": page.guid, "method": "consoleMessages", "params": asked})["messages"]] == read
        errors = server.handle({"guid": page.guid, "method": "pageErrors", "params": asked})["errors"]
        assert [parse_error(e["error"]).message for e in errors] == read      # as the client's `page_errors()` reads them
    finally:
        server.shutdown()


class _Trees:
    """Stands for the injected script of a page with a frame in a frame: each frame's tree, and what was asked of each."""

    #: The content frame of the element an `aria-ref` names.
    OWNERS = {"aria-ref=e2": "child", "aria-ref=f1e2": "grand"}

    def __init__(self, main):
        self.asked, self.reads = [], []
        self.trees = {
            main: {"full": "- generic [ref=e1]:\n  - iframe [ref=e2]\n  - iframe [ref=e3]\n  - text: end",
                   "iframeRefs": ["e2", "e3"], "iframeDepths": {"e2": 1}},
            "child": {"full": "- button \"B\" [ref=f1e1]\n- iframe [active] [ref=f1e2]",
                      "iframeRefs": ["f1e2"], "iframeDepths": {"f1e2": 0}},
            "grand": {"full": "- link \"L\" [ref=f2e1]", "iframeRefs": [], "iframeDepths": {}},
        }

    def call(self, frame_id, declaration, *args, **kwargs):
        if "incrementalAriaSnapshot" in declaration:
            selector, options = args
            self.asked.append((frame_id, selector, options))
            return None if selector == "nothing" else self.trees[frame_id]
        self.asked.append((frame_id, None, args[0]))
        return "- document"

    def context_id(self, frame_id, *, timeout=30.0):
        return "utility"                                     # the world is born: nothing to wait for

    def query_selector(self, frame_id, selector, *, strict=False, root=None):
        return selector.partition(" >> ")[0]

    def dispose(self, frame_id, object_id):
        pass

    def read_match(self, frame_id, selector, what, *args, strict=False, timeout=None):
        self.reads.append((frame_id, selector, what, args, strict))
        return True, "read"


@contextlib.contextmanager
def _page_of_frames():
    engine, server = ScriptedJuggler(), JugglerServer()
    try:
        browser_type = BrowserTypeDispatcher(server)
        LocalUtilsDispatcher(server)
        browser = BrowserDispatcher(server, browser_type, engine, "firefox/1")
        context = server.object(server.handle({"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])
        server.handle({"guid": context.guid, "method": "newPage", "params": {"pageNumber": 1}})
        (page,) = browser._page_targets.values()
        main = page.main_frame_id
        for frame_id, parent in (("child", main), ("grand", "child")):
            engine.dispatch_event("Page.frameAttached", {"frameId": frame_id, "parentFrameId": parent}, engine.sessions["t1"])
        page.injected = trees = _Trees(main)
        send = page.send
        page.send = lambda command, params, timeout=None: (
            {"contentFrameId": trees.OWNERS.get(params["objectId"])} if command == "Page.describeNode"
            else send(command, params, timeout))

        def ask(method, **params):
            return server.handle({"guid": page.frame.guid, "method": method, "params": dict(params, timeout=2000)})

        yield ask, trees, main
    finally:
        server.shutdown()


def test_the_snapshot_for_ai_holds_the_tree_of_every_frame_and_its_refs_lead_back_to_it():
    """Playwright's `mode="ai"`: under each iframe line the tree of its document, the refs numbered by frame, and `aria-ref=f1e1` looked for there."""
    with _page_of_frames() as (ask, trees, main):
        assert ask("ariaSnapshot", mode="ai", depth=4)["snapshot"].split("\n") == [
            "- generic [ref=e1]:", "  - iframe [ref=e2]:", "    - button \"B\" [ref=f1e1]", "    - iframe [active] [ref=f1e2]:",
            "      - link \"L\" [ref=f2e1]", "  - iframe [ref=e3]", "  - text: end"]
        assert trees.asked == [
            (main, None, {"mode": "ai", "depth": 4, "refPrefix": ""}),
            ("child", None, {"mode": "ai", "depth": 2, "refPrefix": "f1"}),
            ("grand", None, {"mode": "ai", "depth": 1, "refPrefix": "f2"})]
        ask("textContent", selector="aria-ref=f1e1")
        ask("textContent", selector="aria-ref=e1")
        assert [read[:2] for read in trees.reads] == [("child", "aria-ref=f1e1"), (main, "aria-ref=e1")]
        with pytest.raises(Exception, match="Invalid frame in aria-ref selector \"aria-ref=f9e1\""):
            ask("textContent", selector="aria-ref=f9e1")
        with pytest.raises(Exception, match="Selector \"nothing\" does not match any element"):
            ask("ariaSnapshot", mode="ai", selector="nothing")


def test_a_locators_snapshot_is_strict_and_takes_depth_and_boxes():
    """Playwright's `aria_snapshot(depth=, boxes=)`, and several matches of a locator are an error: the read is always strict."""
    with _page_of_frames() as (ask, trees, main):
        ask("ariaSnapshot", selector="li", depth=2, boxes=True)
        assert trees.reads == [(main, "li", "ariaSnapshot", ({"mode": "default", "depth": 2, "boxes": True},), True)]
        ask("ariaSnapshot", depth=1)
        assert trees.asked == [(main, None, {"mode": "default", "depth": 1})]


def test_a_css_expectation_of_a_pseudo_element_hands_the_injected_script_that_pseudo_element():
    """Playwright's `to_have_css(pseudo=)`: the injected script reads the computed style of `::before` only if it is handed the word."""
    with _page_of_frames() as (ask, trees, main):
        asked = []

        def call(frame_id, declaration, *args):
            if "injected.expect(" not in declaration:
                return "locator('#a')"          # what the call log says it waits for
            asked.append(args[1])
            return {"matches": True}

        trees.call = call
        ask("expect", selector="#a", expression="to.have.css", expressionArg="content", pseudo="before", isNot=False)
        assert asked == [{"selector": "#a", "expression": "to.have.css", "expressionArg": "content", "pseudo": "before", "isNot": False}]


@pytest.mark.parametrize("name", ["downloadsPath", "artifactsDir"])
def test_the_downloads_of_a_launch_land_in_the_folder_it_names_and_go_with_their_context(monkeypatch, tmp_path, name):
    """Playwright's `downloads_path`, and `artifacts_dir`, which stock takes when there is none: the files land there under their own id,
    and a closed context takes its own away, never the folder or what else is in it."""
    folder = tmp_path / "downloads"                 # not there yet: stock makes it
    engine = _Engine()
    switch = Server()
    switch.attach(type("Transport", (), {"emit_message": lambda self, message: None})())
    monkeypatch.setattr("invisible_playwright._juggler.server.juggler.launch", lambda executable, profile_dir, **kwargs: engine)
    try:
        launched = BrowserTypeDispatcher(switch).op_launch({"executablePath": "x", "firefoxUserPrefs": {}, name: str(folder)})
        browser = switch._objects[launched["browser"]["guid"]]
        context = switch._objects[switch.handle({"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"]]
        (options,) = [params["downloadOptions"] for method, params in engine.sent if method == "Browser.setDownloadOptions"]
        assert options["downloadsDir"] == str(folder) and folder.is_dir()
        (folder / "the-callers-own").write_bytes(b"theirs")
        browser._on_download_created({"uuid": "one", "browserContextId": context.context_id, "pageTargetId": None,
                                      "url": "http://x/f", "suggestedFileName": "f.bin"})
        (folder / "one").write_bytes(b"downloaded")
        switch.handle({"guid": context.guid, "method": "close", "params": {}})
        assert sorted(path.name for path in folder.iterdir()) == ["the-callers-own"]
    finally:
        switch.shutdown()


def test_the_public_modules_give_the_expect_that_takes_their_own_locators():
    """`from invisible_playwright.sync_api import expect`, as from `playwright.sync_api`: the assertions of this package's own client."""
    from invisible_playwright import async_api, sync_api
    from invisible_playwright._pw import async_api as own_async, sync_api as own_sync
    assert sync_api.expect is own_sync.expect and async_api.expect is own_async.expect
    assert "expect" in sync_api.__all__ and "expect" in async_api.__all__


def _client_classes_with_events():
    from invisible_playwright._pw._impl._browser_context import BrowserContext
    from invisible_playwright._pw._impl._page import Page
    return {"BrowserContext": BrowserContext, "Page": Page}


def test_every_event_the_client_offers_and_this_server_does_not_send_is_said_at_the_subscription():
    """The table of the events that are not sent (`params.EVENTS_NOT_SENT`) against the events the client offers: what a
    script can subscribe to and never hear has a sentence, and nothing else has one."""
    from invisible_playwright._juggler import params
    offered = {}
    for reason, events in params.EVENTS_NOT_SENT.items():
        if reason == "this server makes no object of this type":
            continue
        for type_, event in (name.split(".") for name in events.split()):
            cls = _client_classes_with_events().get(type_)
            if cls is not None and event.lower() in vars(cls.Events).values():
                offered.setdefault(type_, set()).add(event.lower())
    said = {type_: set(cls._never_sent) for type_, cls in _client_classes_with_events().items()}
    assert said == offered == {"BrowserContext": {"serviceworker"}, "Page": {"worker"}}


@pytest.mark.parametrize("type_, event", [("Page", "worker"), ("BrowserContext", "serviceworker")])
def test_subscribing_to_an_event_that_never_fires_warns_once_and_is_no_error(type_, event, monkeypatch):
    from invisible_playwright._pw._impl import _connection
    monkeypatch.setattr(_connection, "_SAID_NEVER_SENT", set())
    cls = _client_classes_with_events()[type_]
    # The object alone, with what a subscription touches: no connection, no engine.
    owner = cls.__new__(cls)
    _connection.AsyncIOEventEmitter.__init__(owner)
    owner._event_to_subscription_mapping = {}
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        owner.on(event, lambda *a: None)
        owner.once(event, lambda *a: None)
        owner.on("console", lambda *a: None)
    assert [str(w.message) for w in said] == [cls._never_sent[event]]
    assert len(owner.listeners(event)) == 2


# What the core takes from 80.x on: the nodes of `select_option(element=)`, the modifiers of a hover, the `steps` of a click.


def _mouse(page):
    return [e for e in page.log if e["m"] == "Page.dispatchMouseEvent"]


def _ask(page, method, params, guid=None):
    """The call as a client puts it on the wire, gate included. `noWaitAfter`: no engine here to say a navigation was planned."""
    if method == "click":
        params = {"noWaitAfter": True, **params}
    return page.server.handle({"guid": guid or page.frame.guid, "method": method, "params": {"timeout": 30000, **params}})


def _a_recording_select(page):
    asked = []
    page.actions = types.SimpleNamespace(
        select_option=lambda selector, options, **kw: asked.append((options, kw["elements"])) or ["b"])
    return asked


@pytest.mark.parametrize("owner", ["the-frame", "the-select-handle"])
def test_select_option_by_element_hands_the_core_the_nodes_themselves(clock, owner):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    asked = _a_recording_select(page)
    nodes = [ElementHandleDispatcher(page.server, page.frame, "node-%d" % i) for i in range(2)]
    select = ElementHandleDispatcher(page.server, page.frame, "the-select")
    sent = {"elements": [{"guid": node.guid} for node in nodes]}
    try:
        if owner == "the-frame":
            said = _ask(page, "selectOption", {"selector": "#s", **sent})
        else:
            said = _ask(page, "selectOption", sent, select.guid)
    except ProtocolException as error:
        said = error
    assert said == {"values": ["b"]}
    assert asked == [([], ["node-0", "node-1"])]


@pytest.mark.parametrize("element,said", [
    ("a-guid-nobody-has", "elements[0]: no object with guid a-guid-nobody-has"),
    ("a-node-of-another-frame", "JSHandles can be evaluated only in the context they were created!"),
])
def test_an_element_that_cannot_be_chosen_in_this_frame_is_an_error_and_chooses_nothing(clock, element, said):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    asked = _a_recording_select(page)
    if element == "a-node-of-another-frame":
        element = ElementHandleDispatcher(page.server, FrameDispatcher(page.server, page, "child"), "node").guid
    with pytest.raises(ProtocolException, match=re.escape(said)):
        _ask(page, "selectOption", {"selector": "#s", "elements": [{"guid": element}]})
    assert asked == []


def test_a_hover_with_modifiers_moves_the_pointer_with_them_held(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    _ask(page, "hover", {"selector": "#b", "modifiers": ["Shift", "Control"]})
    last = _mouse(page)[-1]
    assert (last["type"], last["modifiers"]) == ("mousemove", MODIFIER_MASK["Shift"] | MODIFIER_MASK["Control"])


def _input(page):
    """What the engine was sent, in order: each key event, and each mouse event with the mask it carries."""
    return [(e["type"], e["key"]) if e["m"] == "Page.dispatchKeyEvent" else (e["type"], e["modifiers"])
            for e in page.log if e["m"] in ("Page.dispatchKeyEvent", "Page.dispatchMouseEvent")]


_KEYS_DOWN = [("keydown", "Control"), ("keydown", "Shift")]
_KEYS_UP = [("keyup", "Control"), ("keyup", "Shift")]


def _ask_the_button(page, owner, method, params):
    if owner == "the-frame":
        return _ask(page, method, {"selector": "#b", **params})
    page.injected_fake.conn.current = "#b"
    return _ask(page, method, params, ElementHandleDispatcher(page.server, page.frame, "the-button").guid)


@pytest.mark.parametrize("owner", ["the-frame", "the-button-handle"])
@pytest.mark.parametrize("method,presses", [("hover", 0), ("click", 1), ("dblclick", 2)])
def test_the_hand_walks_with_the_keys_of_modifiers_already_down(clock, method, presses, owner):
    """`modifiers=` is keys: down before the first move of the walk, up after the last mouse event, and every mouse event
    in between carries the mask of what the keyboard holds."""
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    _ask_the_button(page, owner, method, {"modifiers": ["Shift", "Control"]})
    sent = _input(page)
    assert sent[:2] == _KEYS_DOWN and sent[-2:] == _KEYS_UP, sent
    mouse = sent[2:-2]
    assert {mask for _, mask in mouse} == {MODIFIER_MASK["Shift"] | MODIFIER_MASK["Control"]}, sent
    kinds = [kind for kind, _ in mouse]
    assert kinds.count("mousedown") == kinds.count("mouseup") == presses, kinds
    assert kinds.count("mousemove") > 1, kinds   # the walk of the hand, not one move at the point


def test_a_modifier_the_caller_holds_stays_down_through_a_walked_click(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    page.actions.keyboard.down("Shift")
    del page.log[:]
    _ask(page, "click", {"selector": "#b", "modifiers": ["Shift"]})
    assert [e for e in page.log if e["m"] == "Page.dispatchKeyEvent"] == []
    assert {e["modifiers"] for e in _mouse(page)} == {MODIFIER_MASK["Shift"]}


def test_a_trial_click_with_modifiers_presses_the_keys_and_moves_nothing(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    _ask(page, "click", {"selector": "#b", "modifiers": ["Shift", "Control"], "trial": True})
    assert _input(page) == _KEYS_DOWN + _KEYS_UP


def test_no_key_goes_down_before_the_walk_to_a_target_that_is_covered(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    page.injected_fake.check_hit_target = lambda frame, element, point: "<div></div>"
    with pytest.raises(Exception, match="not actionable"):
        _ask(page, "click", {"selector": "#b", "modifiers": ["Control"], "timeout": 50})
    assert _input(page) == []


@pytest.mark.parametrize("method,presses", [("click", 1), ("dblclick", 2)])
def test_a_click_with_steps_is_the_callers_own_line_and_not_the_hands_walk(clock, method, presses):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    _ask(page, method, {"selector": "#b", "steps": 4, "position": {"x": 10, "y": 5}})
    events = _mouse(page)
    first = next(i for i, e in enumerate(events) if e["type"] == "mousedown")
    assert [e["type"] for e in events[:first]] == ["mousemove"] * 4
    assert (events[first]["x"], events[first]["y"]) == (410.0, 305.0)
    assert [e["type"] for e in events[first:]].count("mousedown") == presses


def test_a_click_with_steps_and_no_position_lands_where_the_hand_would_choose(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    _ask(page, "click", {"selector": "#b", "steps": 4})
    press = next(e for e in _mouse(page) if e["type"] == "mousedown")
    box = _boxes_of("x")["#b"]
    assert box["x"] < press["x"] < box["x"] + box["width"] and box["y"] < press["y"] < box["y"] + box["height"]
    assert (press["x"], press["y"]) != (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


@pytest.mark.parametrize("trial", [False, True], ids=["an-action", "a-trial"])
def test_the_hand_rests_from_the_end_of_an_action_with_steps_and_not_from_a_trial(clock, trial):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    before = page.pointer.hand.last_event_at
    clock.t = 77.0
    _ask(page, "click", {"selector": "#b", "steps": 4, "trial": trial})
    assert page.pointer.hand.last_event_at == (before if trial else clock.t)
    assert [e["type"] for e in _mouse(page)].count("mousedown") == (0 if trial else 1)


def test_the_steps_of_a_drag_are_the_moves_between_the_two_ends(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    _ask(page, "dragAndDrop", {"source": "#b", "target": "#c", "steps": 5,
                               "sourcePosition": {"x": 10, "y": 5}, "targetPosition": {"x": 20, "y": 9}})
    kinds = [e["type"] for e in _mouse(page)]
    held = kinds[kinds.index("mousedown") + 1:kinds.index("mouseup")]
    assert held == ["mousemove"] * 5
    assert kinds.index("mousedown") >= 1


def test_the_server_refuses_before_the_handler_runs(monkeypatch):
    """The refusal of the dispatcher itself, for a parameter no table knows: the handler never sees the call."""
    seen = []
    monkeypatch.setattr(FrameDispatcher, "op_title", lambda self, sent: seen.append(sent) or {})
    frame = FrameDispatcher.__new__(FrameDispatcher)
    switch = Server()
    frame.server, frame.guid, frame.parent, frame.disposed = switch, "frame@1", None, False
    frame.page = None
    switch.register(frame)
    with pytest.raises(ProtocolException, match="someFieldOfTheFuture"):
        switch.handle({"guid": "frame@1", "method": "title", "params": {"someFieldOfTheFuture": 1}})
    assert seen == []
    switch.handle({"guid": "frame@1", "method": "title", "params": {}})
    assert len(seen) == 1
