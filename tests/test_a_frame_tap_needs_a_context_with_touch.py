"""`Frame.tap` of a context without touch is refused with stock's sentence, before anything is looked up or sent.

Stock (driver bundle `coreBundle.js`, `Frame.tap`): `if (!this._page.browserContext._options.hasTouch) throw new Error("The page does not support tap. Use hasTouch context option
to enable touch support.")`: the first line of the method, before the selector is resolved. Until now the server went on to look the element up and send the tap, which the
page cannot hear without touch: it answered success and did nothing, the one outcome stock never gives.

Past that check EVERY tap is refused, through the frame, the element and the touchscreen: the touch screen is the declared machine's (no call turns one on) and a tap a finger
on the screen would not make is not made.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from _browser_census import closes_with_the_test

from invisible_core.config import get_default_stealth_prefs
from invisible_core.juggler.connection import EventListeners
from invisible_core.juggler.lifecycle import Lifecycle
from invisible_playwright._juggler.dispatcher import Dispatcher, ProtocolException
from invisible_playwright._juggler import server as juggler_server  # TOUCH_POINTS_PREF is read in the body: a code before it has to fail a test, not the collection
from invisible_playwright._juggler.server import (BrowserDispatcher, ElementHandleDispatcher, FrameDispatcher, JugglerServer,
                                                PageDispatcher)

pytestmark = pytest.mark.unit

STOCK = "The page does not support tap. Use hasTouch context option to enable touch support."
#: The two refusals as a caller reads them, written here: a test of the refusal that imported them could not run on a server without it.
NO_TOUCH_SCREEN = ("This browser declares a PC without a touch screen: use click(), or declare a touch screen in the persona "
                   "(hardware.max_touch_points).")
TAP_NOT_IMPLEMENTED = ("tap is not implemented: the browser cannot yet make a touch as a finger on the screen makes it; "
                       "use click().")


def _page(options):
    server = JugglerServer()
    server.attach(SimpleNamespace(emit_message=lambda message: None))
    context = Dispatcher(server, None)
    context.options = options
    page = object.__new__(PageDispatcher)
    page.context = context
    page.lifecycle = Lifecycle(EventListeners(), "session")
    page.injected = Mock()
    page.actions = Mock()
    page.send = Mock(return_value={})
    page._frames = {}
    page._told_attached = set()
    page._frames_lock = threading.RLock()
    page._announce_lock = threading.RLock()
    page._announced = True
    page._said_before_announcement = []
    page._navigation_requests = {}
    page._announced_closed = False
    Dispatcher.__init__(page, server, context)
    page.frame = FrameDispatcher(server, page, "main")
    page.lifecycle._on_event("Page.frameAttached", {"frameId": "main", "parentFrameId": None})
    return page


@pytest.mark.parametrize("options", [{}, {"hasTouch": False}])
def test_a_tap_of_a_context_without_touch_is_stocks_error(options):
    """Known-bad: the tap goes on to the actions and answers success."""
    page = _page(options)
    with pytest.raises(ProtocolException) as failure:
        page.frame.call("tap", {"selector": "#b"})
    assert str(failure.value) == STOCK
    page.actions.tap.assert_not_called()
    page.injected.assert_not_called()


def _declaring(page, touch_points):
    page.context.browser = SimpleNamespace(touch_points=touch_points)
    return page


def _element(page):
    return ElementHandleDispatcher(page.frame.server, page.frame, "el-1")


def _doors(page):
    """Every door a tap comes through: the frame's, the element's and the touchscreen's."""
    element = _element(page)
    return {"Frame.tap": lambda: page.frame.call("tap", {"selector": "#b", "noWaitAfter": True}),
            "ElementHandle.tap": lambda: element.call("tap", {}),
            "Touchscreen.tap": lambda: page.op_touchscreen_tap({"x": 1, "y": 2})}


@pytest.mark.parametrize("door", ["Frame.tap", "ElementHandle.tap", "Touchscreen.tap"])
@pytest.mark.parametrize("touch_points,sentence", [(0, NO_TOUCH_SCREEN), (10, TAP_NOT_IMPLEMENTED), (None, TAP_NOT_IMPLEMENTED)])
def test_every_tap_is_refused_and_nothing_is_sent(door, touch_points, sentence):
    """Known-bad: the tap goes out as an event no finger on a screen makes, and answers success."""
    page = _declaring(_page({"hasTouch": True}), touch_points)
    with pytest.raises(ProtocolException) as failure:
        _doors(page)[door]()
    assert str(failure.value) == sentence
    page.actions.tap.assert_not_called()
    page.send.assert_not_called()
    page.injected.assert_not_called()


def test_a_context_with_touch_is_refused_by_a_pc_without_a_touch_screen():
    """Known-bad: `hasTouch` overrides the declared machine: the page reads a touch screen the PC does not have."""
    browser = object.__new__(BrowserDispatcher)
    browser.touch_points = 0
    browser.viewport_outside_the_screen = lambda viewport: None
    with pytest.raises(ProtocolException) as failure:
        browser._apply_context_options("ctx", {"hasTouch": True, "viewport": None, "noDefaultViewport": True})
    assert str(failure.value) == NO_TOUCH_SCREEN


class _Engine(EventListeners):
    def __init__(self):
        EventListeners.__init__(self)
        closes_with_the_test(self)

    def send(self, method, params=None, session=None, timeout=30.0):
        return {"browserContextId": "ctx-1", "targetId": "t-1"}

    def startup_send(self, method, params=None):
        return self.send(method, params, timeout=None)

    def close(self, timeout=5.0):
        pass


def test_the_server_reads_the_touch_points_under_the_name_the_core_declares(monkeypatch, local_egress_echo):
    """Known-bad: the server reads a pref the core no longer writes, so a declared touch PC counts as one without a touch screen.

    Read at the launch: the prefs the core translates go in, and what the browser is built with comes out."""
    import invisible_core._security_state as security_state

    monkeypatch.setattr(security_state, "ensure_security_state", lambda *a, **kw: None)
    monkeypatch.setattr(juggler_server.juggler, "launch", lambda executable, profile_dir, **kwargs: _Engine())
    built = []

    class _Seen(juggler_server.BrowserDispatcher):
        def __init__(self, *args, **kwargs):
            built.append(kwargs["touch_points"])
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(juggler_server.BrowserTypeDispatcher, "browser_class", _Seen)
    prefs = get_default_stealth_prefs(seed=42, pin={"hardware.max_touch_points": 5}, locale="en-US", timezone="UTC")
    server = juggler_server.JugglerServer()
    server.attach(type("R", (), {"emit_message": lambda self, m: None})())
    try:
        juggler_server.BrowserTypeDispatcher(server).op_launch({"executablePath": "the-engine-of-this-launch", "firefoxUserPrefs": prefs})
    finally:
        server.shutdown()
    assert built == [5]