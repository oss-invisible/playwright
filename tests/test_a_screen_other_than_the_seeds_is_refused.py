"""`new_context(screen=...)` is refused when the screen is not the one the seed declares: the engine takes `screenSize` and ignores it, so it was
dropped in silence and a page read the seed's screen, whatever the caller had asked for. The session's own default is the declared
screen and is not refused.

No browser: the dispatcher is built the way `test_a_viewport_that_does_not_fit_the_screen_of_the_seed_is_refused.py` builds it.
"""
from __future__ import annotations

import json

import pytest

from invisible_core._fpforge import generate_profile
from invisible_core.juggler.connection import EventListeners
from invisible_playwright import InvisiblePlaywright, _session
from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import DECLARED_SCREEN_PREF, BrowserDispatcher, Server, session_declared_screen
from _browser_census import closes_with_the_test

pytestmark = pytest.mark.unit

#: A 125% laptop of the table: 1920x1080 panel, 1536x864 CSS pixels.
SCALED = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.25}


class _Connection(EventListeners):
    def __init__(self):
        super().__init__()
        closes_with_the_test(self)
        self.sent = []
        self.params = []

    def startup_send(self, method, params=None):
        return self.send(method, params, timeout=None)

    def send(self, method, params=None, session=None, timeout=30):
        self.sent.append(method)
        self.params.append(params)
        return {}


def _browser():
    conn = _Connection()
    wire = _session.declared_screen_wire(generate_profile(42, pin=SCALED))
    declared = session_declared_screen({DECLARED_SCREEN_PREF: wire})
    browser = BrowserDispatcher(Server(), None, conn, "151.0", declared_screen=declared)
    conn.sent.clear()
    conn.params.clear()
    return browser, conn, json.loads(wire)["screen"]


@pytest.mark.parametrize("extra,asked", [
    ({}, (2560, 1440)), ({"noDefaultViewport": True}, (2560, 1440)), ({}, (1920, 864)), ({}, (1536, 1080))],
    ids=["viewport", "no-viewport", "width-only", "height-only"])
def test_another_screen_is_refused_and_nothing_reaches_the_engine(extra, asked):
    browser, conn, _declared = _browser()
    with pytest.raises(ProtocolException) as refused:
        browser._apply_context_options("CTX", dict(extra, screen={"width": asked[0], "height": asked[1]}))
    assert "screen=%dx%d" % asked in str(refused.value) and "1536x864" in str(refused.value)
    assert conn.sent == []


def test_the_declared_screen_is_served():
    browser, _conn, declared = _browser()
    assert browser.screen_other_than_declared(declared) is None
    assert browser.screen_other_than_declared(None) is None


def test_the_screen_of_the_sessions_own_defaults_is_the_declared_one(monkeypatch):
    monkeypatch.setattr(_session, "generate_profile", lambda seed, pin=None, viewport=None: generate_profile(seed, pin=SCALED))
    session = InvisiblePlaywright(seed=7, timezone="America/New_York", locale="en-US")
    browser, _conn, _declared = _browser()
    assert browser.screen_other_than_declared(session._default_context_kwargs()["screen"]) is None


@pytest.mark.parametrize("extra", [{}, {"noDefaultViewport": True}], ids=["viewport", "no-viewport"])
def test_another_scale_is_refused_and_nothing_reaches_the_engine(extra):
    browser, conn, _declared = _browser()
    with pytest.raises(ProtocolException) as refused:
        browser._apply_context_options("CTX", dict(extra, deviceScaleFactor=2))
    assert "device_scale_factor=2)" in str(refused.value) and "(1.25)" in str(refused.value)
    assert conn.sent == []


def test_the_declared_scale_is_served_without_asking_the_engine_for_it():
    browser, conn, _declared = _browser()
    browser._apply_context_options("CTX", {"deviceScaleFactor": 1.25, "viewport": {"width": 1024, "height": 600}})
    viewports = [p["viewport"] for m, p in zip(conn.sent, conn.params) if m == "Browser.setDefaultViewport"]
    assert viewports == [{"viewportSize": {"width": 1024, "height": 600}}]
