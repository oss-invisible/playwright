"""A launch tells the core whether it is BEHIND A PROXY, when the core writes `user.js`.

With no security state in the profile the browser fetches Mozilla's security lists itself at every start (about 32 MB and 30 s of processor), and behind a proxy the user's
proxy carries them. `write_user_js(..., proxied=True)` leaves their sync to the core; the server's one call says which launch is behind a proxy, by the same reading of
`launch(proxy=...)` that builds the first command of the session (`parse_proxy`): a server of "direct://", or an empty one, is no proxy.

Known-bad: the call without `proxied=`; the core takes every launch for a direct one.
"""
from __future__ import annotations

import pytest

from invisible_core.juggler.connection import EventListeners
from invisible_playwright._juggler import server as module
from invisible_playwright._juggler.server import BrowserTypeDispatcher, JugglerServer
from _browser_census import closes_with_the_test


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


def _told_the_core(monkeypatch, **params):
    """What `write_user_js` was told by one launch of the server. The session is marked as composed, so nothing is measured through the proxy."""
    seen = []
    server = JugglerServer()
    server.attach(type("R", (), {"emit_message": lambda self, m: None})())
    monkeypatch.setattr(module.juggler, "launch", lambda executable, profile_dir, **kwargs: _Engine())
    monkeypatch.setattr(module, "write_user_js", lambda profile, prefs, **kwargs: seen.append(kwargs))
    try:
        BrowserTypeDispatcher(server).op_launch(
            dict({"executablePath": "the-engine-of-this-launch", "firefoxUserPrefs": {module.COMPOSED_PREF: True}}, **params))
    finally:
        server.shutdown()
    return [kwargs.get("proxied") for kwargs in seen]


@pytest.mark.unit
@pytest.mark.parametrize("server", ["http://127.0.0.1:9", "socks5://127.0.0.1:9", "127.0.0.1:9"])
def test_a_launch_through_a_proxy_tells_the_core_it_is_proxied(monkeypatch, server):
    assert _told_the_core(monkeypatch, proxy={"server": server}) == [True]


@pytest.mark.unit
@pytest.mark.parametrize("params", [{}, {"proxy": None}, {"proxy": {"server": "direct://"}}, {"proxy": {"server": ""}}],
                         ids=["unnamed", "none", "direct", "empty"])
def test_a_direct_launch_tells_the_core_it_is_not_proxied(monkeypatch, params):
    assert _told_the_core(monkeypatch, **params) == [False]
