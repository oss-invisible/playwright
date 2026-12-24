"""The prefs of a launch hold no STUN list for the engine: it asks no STUN server for the exit (no browser).

The list of a session (``udp_stun_servers=`` of ``InvisiblePlaywright``, ``AsyncInvisiblePlaywright`` and ``launch_server``; None is the defaults of
the core) is where the Python process measures the UDP of a proxy from, and the server takes its own key (``UDP_STUN_PREF``) out before the profile.
The IPv6 address a page sees in its candidates is the address of the exit, carried by the road.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

LISTED = ["198.51.100.5:19302", "[3fff:0:2::1]:3478"]


@pytest.mark.parametrize("module", ["launcher", "async_api"])
def test_what_the_browser_is_given_holds_no_stun_list(module):
    import importlib

    from invisible_core import decide_session_locale
    from invisible_playwright._juggler.server import session_udp_stun_servers, take_session_motion
    cls = importlib.import_module("invisible_playwright." + module).InvisiblePlaywright
    session = cls(seed=7, binary_path="firefox", udp_stun_servers=LISTED)
    session._timezone, session._locale = "Asia/Tokyo", decide_session_locale("en-US")
    prefs = session._build_prefs()
    assert session_udp_stun_servers(prefs) == LISTED, "the session still measures with its list"
    given, _seed, _budget = take_session_motion(prefs)
    assert not [k for k in given if "stun_servers" in k]
    assert not [n for n in LISTED if n in repr(given)]
