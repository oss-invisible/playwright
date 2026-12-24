"""A popup the engine is slow about is still reported: its construction has no bound of its own.

Playwright gives a popup no limit: its `page` event comes when the engine says it is ready, however long that takes. The construction
here had bounds of its own (30 s for the init scripts of the utility world, 20 s for the main frame), so a popup of a loaded machine
whose engine answered later gave no `page` event at all.

NO BROWSER HERE: the real dispatchers over a scripted Juggler connection. No test sleeps and no outcome depends on a clock: "the engine
answers after N seconds" is a double that times out a command whose bound is shorter than N, and "the main frame is announced after N
seconds" is a double of the wait that comes back empty N times its slice before the frame arrives.
"""
from __future__ import annotations

import threading

import pytest

from invisible_core.juggler.connection import ReplyTimeout
from invisible_playwright._juggler import dispatcher as base
from invisible_playwright._juggler import remote
from invisible_playwright._juggler import server as server_mod
from invisible_playwright._juggler.server import LocalUtilsDispatcher

from test_a_closed_context_leaves_nothing_in_the_registry import ScriptedJuggler

pytestmark = pytest.mark.unit

TARGET = "x1"
SESSION = "xs1"
FRAME = "fx1"
ADOPTION = "invpw-adopt-%s" % TARGET
#: the seconds the slow engine takes, over every bound the construction had
ANSWERS_AFTER_S = 45.0
FRAME_AFTER_S = 25.0
#: a guard against a hang, never an outcome: when it expires the case is red as blocked
HANG_GUARD_S = 60.0


class Engine(ScriptedJuggler):
    """The scripted engine, which may answer every command about one kind of target after `answers_after` seconds."""

    def __init__(self):
        super().__init__()
        self.answers_after = 0.0
        self.slow_sessions = set()
        self.popup_context = None

    def send(self, method, params=None, session=None, timeout=30):
        if session in self.slow_sessions and timeout is not None and timeout < self.answers_after:
            raise ReplyTimeout("%s: no reply within %.0f s" % (method, timeout))
        if method == "Browser.removeBrowserContext" and (params or {}).get("browserContextId") == self.popup_context:
            self.detach()
        return super().send(method, params, session, timeout)

    def attach(self, context_id, opener_target):
        self.popup_context = context_id
        self.sessions[TARGET] = SESSION
        self.dispatch_event("Browser.attachedToTarget", {
            "sessionId": SESSION,
            "targetInfo": {"targetId": TARGET, "type": "page", "openerId": opener_target, "browserContextId": context_id}}, None)

    def frame(self):
        self.dispatch_event("Page.frameAttached", {"frameId": FRAME, "parentFrameId": None}, SESSION)
        for world in ("", "utility"):
            self.dispatch_event("Runtime.executionContextCreated", {
                "executionContextId": "e%s" % world, "auxData": {"frameId": FRAME, "name": world}}, SESSION)

    def ready(self):
        self.dispatch_event("Page.ready", {}, SESSION)

    def detach(self):
        if self.sessions.pop(TARGET, None) is not None:
            self.dispatch_event("Browser.detachedFromTarget", {"targetId": TARGET, "sessionId": SESSION}, None)


class Rig:
    def __init__(self, monkeypatch):
        self.pages = []
        #: set when the adoption of the popup returns, however it ended
        self.adopted = threading.Event()
        original_adopt = server_mod.BrowserDispatcher._adopt_target

        def adopt(dispatcher, target_id, *args):
            try:
                return original_adopt(dispatcher, target_id, *args)
            finally:
                if target_id == TARGET:
                    self.adopted.set()

        monkeypatch.setattr(server_mod.BrowserDispatcher, "_adopt_target", adopt)
        original_emit = base.Dispatcher.emit

        def spy(dispatcher, method, params=None):
            if method == "page" and getattr(dispatcher, "TYPE", "") == "BrowserContext":
                self.pages.append(threading.current_thread().name)
            return original_emit(dispatcher, method, params)

        monkeypatch.setattr(base.Dispatcher, "emit", spy)
        self.server = remote._SharedServer()
        browser_type = remote.SharedBrowserType(self.server)
        LocalUtilsDispatcher(self.server)
        self.conn = Engine()
        self.browser = remote.SharedBrowserDispatcher(self.server, browser_type, self.conn, "firefox/1")
        self.context = self.server.object(
            self.server.handle({"guid": self.browser.guid, "method": "newContext", "params": {}})["context"]["guid"])

    def open_opener(self):
        self.server.handle({"guid": self.context.guid, "method": "newPage", "params": {"pageNumber": 1}})
        return next(iter(self.conn.sessions))

    def popup_adopted(self):
        assert self.adopted.wait(HANG_GUARD_S), "blocked: the adoption of the popup never ended"

    def popup_pages(self):
        return self.pages.count(ADOPTION)


@pytest.fixture
def rig(monkeypatch):
    made = Rig(monkeypatch)
    yield made
    made.server.shutdown()


def _main_frame_announced_after(monkeypatch, seconds, announce):
    """The wait for the main frame of the popup comes back empty for `seconds` of its slices; then `announce` (if any) delivers it."""
    original = server_mod.Lifecycle.wait_for_main_frame
    waited = []

    def wait(lifecycle, timeout):
        if threading.current_thread().name != ADOPTION:
            return original(lifecycle, timeout=timeout)
        waited.append(timeout)
        if sum(waited) < seconds:
            raise TimeoutError("no main frame yet")
        if announce is not None:
            announce()
        return original(lifecycle, timeout=timeout)

    monkeypatch.setattr(server_mod.Lifecycle, "wait_for_main_frame", wait)


def test_a_popup_whose_commands_are_answered_after_45_s_is_reported(rig):
    opener = rig.open_opener()
    rig.conn.slow_sessions.add(SESSION)
    rig.conn.answers_after = ANSWERS_AFTER_S

    rig.conn.attach(rig.context.context_id, opener)
    rig.conn.frame()
    rig.conn.ready()
    rig.popup_adopted()

    assert rig.popup_pages() == 1, rig.conn.handler_errors


def test_a_popup_whose_main_frame_is_announced_after_25_s_is_reported(rig, monkeypatch):
    opener = rig.open_opener()
    _main_frame_announced_after(monkeypatch, FRAME_AFTER_S, rig.conn.frame)

    rig.conn.attach(rig.context.context_id, opener)
    rig.conn.ready()
    rig.popup_adopted()

    assert rig.popup_pages() == 1, rig.conn.handler_errors


def test_a_context_closed_while_the_main_frame_of_its_popup_is_awaited_ends_the_wait(rig, monkeypatch):
    opener = rig.open_opener()
    waiting = threading.Event()
    original = server_mod.Lifecycle.wait_for_main_frame

    def wait(lifecycle, timeout):
        if threading.current_thread().name == ADOPTION:
            waiting.set()
        return original(lifecycle, timeout=timeout)

    monkeypatch.setattr(server_mod.Lifecycle, "wait_for_main_frame", wait)
    rig.conn.attach(rig.context.context_id, opener)
    assert waiting.wait(HANG_GUARD_S), "blocked: the adoption never reached the wait for the main frame"

    rig.server.handle({"guid": rig.context.guid, "method": "close", "params": {}})
    rig.popup_adopted()

    assert rig.popup_pages() == 0


def test_a_page_the_caller_asked_for_keeps_the_bound_of_its_commands(rig, monkeypatch):
    """The construction of a page asks the page nothing: the two worlds are declared on its context, so there is no command to its session
    left that could wait. What bounds a page the caller asked for are its waits: 20 s for its ready and 20 s for its main frame, and it
    fails loudly, where a popup waits as long as the engine takes (the tests above)."""
    sent, ready_bounds, frame_slices = [], [], []
    send = rig.conn.send

    def spy(method, params=None, session=None, timeout=30):
        sent.append((method, session))
        return send(method, params, session, timeout)

    monkeypatch.setattr(rig.conn, "send", spy)
    wait_until_ready = server_mod.PageDispatcher.wait_until_ready

    def ready(page, timeout):
        ready_bounds.append(timeout)
        return wait_until_ready(page, timeout=timeout)

    monkeypatch.setattr(server_mod.PageDispatcher, "wait_until_ready", ready)
    rig.open_opener()
    assert [m for m, session in sent if session is not None] == [], sent
    assert ready_bounds == [20.0]

    wait_for_main_frame = server_mod.Lifecycle.wait_for_main_frame

    def no_frame(lifecycle, timeout):
        if threading.current_thread().name != "invpw-adopt-t2":
            return wait_for_main_frame(lifecycle, timeout=timeout)
        frame_slices.append(timeout)
        if sum(frame_slices) > 60.0:
            raise AssertionError("the wait for the main frame of a requested page has no bound")
        raise TimeoutError("no main frame yet")

    monkeypatch.setattr(server_mod.Lifecycle, "wait_for_main_frame", no_frame)
    with pytest.warns(RuntimeWarning, match="adoption of target t2 failed"):
        with pytest.raises(Exception, match="no main frame yet"):
            rig.server.handle({"guid": rig.context.guid, "method": "newPage", "params": {"pageNumber": 2}})
    assert sum(frame_slices) == pytest.approx(20.0, abs=0.2)
