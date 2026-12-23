"""A launch has one deadline, the caller's, and a silence is not a refusal.

⛔ THE KNOWN-BAD INPUT, from the firefox-41 gate on Linux under load: the launch
waited for the browser's readiness within the caller's `launch(timeout=)`, then
sent `Browser.setBrowserProxy` with 10 s of its own and `Browser.enable` with 30.
The proxy command went unanswered for 10 s and the caller read "the engine
refused the proxy, so the browser was closed", while its 60 s still had time and
the engine had refused nothing.

The deadline is the core's now (`connection.launch` sets the proxy and keeps
it, `Connection.startup_send` spends what is left; its tests are there). What
is pinned here is this side of it: the caller's timeout reaches the core,
`0` as no limit; the proxy goes with it; `Browser.enable` is a startup command;
a launch that fails after the browser started closes it; and a startup past
its deadline reaches the client as Playwright's TimeoutError.
"""
from __future__ import annotations

import pytest

from invisible_core.juggler.connection import EventListeners, ReplyTimeout
from invisible_playwright._juggler import server as module
from invisible_playwright._juggler.server import (
    BrowserTypeDispatcher, JugglerServer)
from invisible_playwright._juggler.transport import _translate_exception
from invisible_playwright.sync_api import TimeoutError as PlaywrightTimeout
from _browser_census import closes_with_the_test

PROXY = {"server": "socks5://127.0.0.1:1080", "username": "u", "password": "p"}


class _Engine(EventListeners):
    """Answers every command and records how each was sent; `silent` names
    startup commands it does not answer before the launch's deadline."""

    def __init__(self, silent=()):
        EventListeners.__init__(self)
        closes_with_the_test(self)
        self.silent = set(silent)
        self.bounds: dict = {}
        self.startup: list = []
        self.closed = False

    def send(self, method, params=None, session=None, timeout=30.0):
        self.bounds[method] = timeout
        return {"browserContextId": "ctx-1", "targetId": "t-1"}

    def startup_send(self, method, params=None):
        self.startup.append(method)
        if method in self.silent:
            raise ReplyTimeout("Timeout 5000ms exceeded while the browser was "
                               "starting: %s: no response in 3s" % method)
        return self.send(method, params, timeout=None)

    def close(self, timeout=5.0):
        self.closed = True


def _launch(monkeypatch, engine, **params):
    server = JugglerServer()
    server.attach(type("R", (), {"emit_message": lambda self, m: None})())
    seen: dict = {}

    def fake_launch(executable, profile_dir, **kwargs):
        seen.update(kwargs)
        return engine

    monkeypatch.setattr(module.juggler, "launch", fake_launch)
    try:
        channel = BrowserTypeDispatcher(server).op_launch(
            dict({"executablePath": "x", "firefoxUserPrefs": {}}, **params))
        seen["browser"] = server.object(channel["browser"]["guid"])
    except BaseException:
        # Read BEFORE the server shuts down, which closes every connection
        # anyway: the launch itself must have closed the browser it started.
        engine.closed_when_launch_failed = engine.closed
        server.shutdown()
        raise
    seen["server"] = server
    return seen


@pytest.mark.unit
def test_the_caller_s_timeout_and_proxy_reach_the_core(monkeypatch):
    engine = _Engine()
    seen = _launch(monkeypatch, engine, proxy=PROXY, timeout=60000)
    seen["server"].shutdown()
    assert seen["ready_timeout"] == 60.0
    wanted = {"type": "socks", "host": "127.0.0.1", "port": 1080,
              "username": "u", "password": "p"}
    method, command = seen["proxy_command"]
    assert method == "Browser.setBrowserProxy"
    assert {k: command.get(k) for k in wanted} == wanted, command
    assert "road" in command, "the first command of the session carries the road of the exit"
    assert "Browser.setBrowserProxy" not in engine.bounds, (
        "the proxy was sent here too, with a bound of its own")
    assert engine.startup == ["Browser.enable"]


@pytest.mark.unit
def test_a_launch_without_a_proxy_gives_the_core_the_explicit_no_proxy_with_the_road_of_an_exit_nobody_measured(monkeypatch):
    """The first command is built with or without a proxy: the explicit "no proxy" carries the road of the core's unmeasured exit
    (`Exit.unmeasured`: every form accepted, IPv4 and no IPv6, the UDP whole). The test takes away the exit of the composed session (the
    conftest's declared one) to be in the case "nobody measured it"."""
    monkeypatch.setattr(module, "session_exit", lambda prefs: None)
    seen = _launch(monkeypatch, _Engine())
    seen["server"].shutdown()
    from invisible_core._exit import Exit
    from invisible_core._proxy import road_of
    # The expected road is the one the core builds for that exit (`Exit.to_road`), so it holds for every shape its `exit.v6` has (the boolean of
    # one line of the core, the address or None of another); what the test proves of its own is asserted out loud below.
    road = Exit.unmeasured(proxied=False).to_road(road_of(None))
    assert seen["proxy_command"] == ("Browser.setNoBrowserProxy", {"road": road})
    accepted = {"name": "accepted", "address": "accepted", "port_80": "accepted"}
    assert road["forms"] == accepted and road["exit"]["v4"] is True and road["exit"]["udp"] == "whole"
    assert not road["exit"]["v6"], "an exit nobody measured has no IPv6"


@pytest.mark.unit
def test_timeout_zero_is_no_limit(monkeypatch):
    seen = _launch(monkeypatch, _Engine(), timeout=0)
    seen["server"].shutdown()
    assert seen["ready_timeout"] is None


@pytest.mark.unit
def test_a_launch_past_its_deadline_closes_the_browser_and_is_a_timeout(monkeypatch):
    engine = _Engine(silent={"Browser.enable"})
    with pytest.raises(ReplyTimeout) as caught:
        _launch(monkeypatch, engine, timeout=5000)
    assert engine.closed_when_launch_failed, (
        "a launch that failed left its browser running")
    client_side = _translate_exception(caught.value)
    assert isinstance(client_side, PlaywrightTimeout), type(client_side)
    assert "Timeout 5000ms exceeded" in str(client_side)


@pytest.mark.unit
def test_an_actionability_timeout_is_playwright_s_timeout():
    """`except TimeoutError` around a click must catch a click that timed out."""
    from invisible_core.juggler.actions import ElementNotActionable
    client_side = _translate_exception(ElementNotActionable("not visible"))
    assert isinstance(client_side, PlaywrightTimeout), type(client_side)


@pytest.mark.unit
def test_context_options_have_no_bound_of_their_own(monkeypatch, lab_exit):
    """newContext carries no timeout in Playwright, like newPage (#321). The exit of the context's proxy is a made-up one (the subject is
    the commands, not the measurement), and the GeoIP database is the lab's (``lab_exit``): the core looks the exit up for the position of the session even when the zone is
    written, and with no database declared it asks GitHub which one is the latest.

    The viewport is the usable area of the screen the launch declared, read from the browser, never a size typed here: the launch composes a new seed every time,
    and a viewport is held to the area of the screen of the seed (`viewport_outside_the_screen`). 800x600 does not fit the 1280x599 area of the seeds whose screen
    is 1280x720 CSS pixels (5931 of the 100000 seeds of ci/persona-seeds.json), so the test was red on the leg that drew one of them, whichever Python it was."""
    from invisible_core import _geo
    from _lab_egress import an_exit
    monkeypatch.setattr(_geo, "measure_exit", lambda proxy=None, stun_servers=(), **kw: an_exit(verdict="coherent"))
    engine = _Engine()
    seen = _launch(monkeypatch, engine)
    try:
        engine.bounds.clear()
        seen["browser"].touch_points = 10   # a PC with a touch screen: `hasTouch` is refused otherwise, and its command is one of those held here
        seen["browser"].op_new_context({
            "proxy": PROXY, "timezoneId": "Europe/Berlin", "extraHTTPHeaders": [{"name": "a", "value": "b"}],
            "offline": True, "geolocation": {"latitude": 1, "longitude": 2},
            "httpCredentials": {"username": "u", "password": "p"},
            "ignoreHTTPSErrors": True, "bypassCSP": True,
            "javaScriptEnabled": False, "hasTouch": True,
            "permissions": ["geolocation"], "locale": "de-DE",
            "viewport": seen["browser"].usable_area() or {"width": 800, "height": 600},
            "serviceWorkers": "block"})
    finally:
        seen["server"].shutdown()
    bounded = {m: b for m, b in engine.bounds.items() if b is not None}
    assert len(engine.bounds) >= 12, engine.bounds
    assert not bounded, "context commands with a bound of their own: %r" % bounded
