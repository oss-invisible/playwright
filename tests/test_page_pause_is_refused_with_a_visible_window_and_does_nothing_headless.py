"""`page.pause()` does nothing with no window to see, and says why it cannot stop a visible one.

The known-bad input: the server had no method for `pause` and answered with the refusal of the recorder, and the client waits for the
reply with `asyncio.wait`, which never raises it. So with a window on screen the script ran on and nothing said so.

The source of the two behaviours is stock Playwright: with a headless browser `page.pause()` returns, with a headed one the script stops
in the Inspector. The Inspector is not part of this package, so the second is an error that names what to use instead.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from invisible_core.juggler.connection import EventListeners
from invisible_playwright._juggler import perimeter, server as module
from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import BrowserTypeDispatcher, JugglerServer
from invisible_playwright._pw._impl._errors import Error
from invisible_playwright._pw._impl._page import Page
from invisible_playwright._session import build_env
from _browser_census import closes_with_the_test


class _Engine(EventListeners):
    """Answers every command."""

    def __init__(self):
        EventListeners.__init__(self)
        closes_with_the_test(self)

    def send(self, method, params=None, session=None, timeout=30.0):
        return {"browserContextId": "ctx-1", "targetId": "t-1"}

    def startup_send(self, method, params=None):
        return {}

    def close(self, timeout=5.0):
        pass


def _env(**variables):
    return [{"name": name, "value": value} for name, value in variables.items()]


@pytest.mark.unit
@pytest.mark.parametrize("launched, hidden, window_on_screen", [
    ({"headless": False}, False, True),
    ({"headless": True}, False, False),
    ({}, False, False),
    ({"headless": False, "env": _env(PATH="p")}, True, False),
    ({"headless": False, "env": _env(PATH="p")}, False, True),
], ids=["headed", "headless", "headless by default", "on the hidden display", "headed with its own environment"])
def test_pause_is_refused_only_when_a_person_sees_the_window(monkeypatch, launched, hidden, window_on_screen):
    if hidden:    # the session says so in the environment of the launch
        launched = dict(launched, env=launched["env"] + _env(**{perimeter.HIDDEN_WINDOW_ENV: "1"}))
    server = JugglerServer()
    server.attach(SimpleNamespace(emit_message=lambda message: None))
    given = {}

    def fake_launch(executable, profile_dir, **kwargs):
        given.update(kwargs)
        return _Engine()

    monkeypatch.setattr(module.juggler, "launch", fake_launch)
    try:
        channel = BrowserTypeDispatcher(server).op_launch(dict({"executablePath": "x", "firefoxUserPrefs": {}}, **launched))
        browser = server.object(channel["browser"]["guid"])
        context = server.object(browser.call("newContext", {})["context"]["guid"])
        if window_on_screen:
            with pytest.raises(ProtocolException) as refused:
                context.call("pause", {})
            words = getattr(perimeter, "PAUSE_REFUSED", None)
            assert str(refused.value) == words and "not part of invisible_playwright" in words, str(refused.value)
        else:
            assert context.call("pause", {}) is None
        assert perimeter.HIDDEN_WINDOW_ENV not in given["env"], "the word for the server reached the browser"
    finally:
        server.shutdown()


@pytest.mark.unit
def test_the_environment_of_a_session_says_when_its_window_is_on_a_display_of_its_own():
    def composed(base, display):
        return build_env(network_declared=None, exit_has_no_ipv4=False, windows_version_declared=None, base_env=base,
                         display_env=display)

    assert composed({"PATH": "p"}, {"DISPLAY": ":99"})[perimeter.HIDDEN_WINDOW_ENV] == "1"
    # A headed session never takes the word of an environment it inherited.
    assert perimeter.HIDDEN_WINDOW_ENV not in composed({"PATH": "p", perimeter.HIDDEN_WINDOW_ENV: "1"}, None)


def _a_page_whose_pause_is_answered(refusal, closed):
    """What `Page.pause` of the client reads of its page, around a channel that answers `refusal`."""

    async def send(method, params):
        assert method == "pause"
        if refusal:
            raise Error(refusal)

    way_out = asyncio.get_running_loop().create_future()
    if closed:
        way_out.set_result(None)
    nothing = lambda *args: None
    context = SimpleNamespace(
        _channel=SimpleNamespace(send=send),
        _timeout_settings=SimpleNamespace(default_navigation_timeout=lambda: None, default_timeout=lambda: None),
        set_default_navigation_timeout=nothing, set_default_timeout=nothing,
        _set_default_navigation_timeout_impl=nothing, _set_default_timeout_impl=nothing)
    return SimpleNamespace(_browser_context=context, _closed_or_crashed_future=way_out)


@pytest.mark.unit
def test_the_refusal_reaches_the_caller_of_pause():
    async def paused(refusal, closed=False):
        await Page.pause(_a_page_whose_pause_is_answered(refusal, closed))

    with pytest.raises(Error, match="the server cannot pause here"):
        asyncio.run(paused("the server cannot pause here"))
    asyncio.run(paused(None))
    # A closed page returns, as in stock, whatever the channel said.
    asyncio.run(paused("Target page, context or browser has been closed", closed=True))
