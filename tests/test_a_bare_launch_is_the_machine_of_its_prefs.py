"""F254: a bare launch with the prefs of the core's ``get_default_stealth_prefs`` is ONE machine, the caller's (no browser).

A launch that names no session is composed by the server (``server.session_for_launch``). It composed one from a seed of its own and put the
caller's prefs on top: the screen a viewport is held to, the Windows version and the network of the environment were of another machine than
the prefs. The prefs name their machine (the seed, the pin, the viewport), and the session is composed from that: what the browser gets and
its environment are those of ``InvisiblePlaywright`` with the same three. Nothing leaves the machine: the geo step answers a fixed exit.
"""
from __future__ import annotations

import pytest

from _lab_egress import an_exit
from invisible_core import SessionGeo, config, decide_session_locale, windows_version_to_declare
from invisible_playwright import _session
from invisible_playwright._juggler import server
from invisible_playwright.launcher import InvisiblePlaywright

pytestmark = pytest.mark.unit

PAIRS = 200
#: One launch in four of each kind: the seed alone, with a viewport, with a pin, with both.
KINDS = ((None, None), (None, {"width": 1280, "height": 720}), ({"screen.dpr": 1.0}, None),
         ({"screen.dpr": 1.0}, {"width": 1024, "height": 600}))


@pytest.fixture
def one_exit(monkeypatch):
    geo = SessionGeo("America/New_York", an_exit(), locale=decide_session_locale("en-US"))
    monkeypatch.setattr(_session, "session_geo", lambda *_a, **_k: geo)
    monkeypatch.setattr(config, "prepare_session_geo", lambda *_a, **_k: geo)
    return geo


def expected_launch(seed, pin, viewport, geo):
    """What ``InvisiblePlaywright`` of the same machine gives the browser and its environment."""
    session = InvisiblePlaywright(seed, pin=pin, viewport=viewport, humanize=False)
    _session.apply_session_geo(session, geo)
    prefs = session._build_prefs()
    env = _session.build_env(network_declared=_session.declared_network(session), exit_has_no_ipv4=session._exit.has_no_ipv4,
                             windows_version_declared=windows_version_to_declare(seed), profile=session._profile,
                             executable=None, base_env={})
    return prefs, env


def test_a_bare_launch_is_invisible_playwright_of_the_same_machine(one_exit):
    wrong = []
    for seed in range(PAIRS):
        pin, viewport = KINDS[seed % len(KINDS)]
        given = config.get_default_stealth_prefs(seed, pin=pin, viewport=viewport, humanize=False)
        composed, env = server.session_for_launch(given, None)
        prefs, expected_env = expected_launch(seed, pin, viewport, one_exit)
        got = server.take_session_motion(composed)[0]
        want = server.take_session_motion(prefs)[0]
        assert server.MACHINE_PREF not in got
        different = sorted(name for name in set(got) | set(want) if got.get(name) != want.get(name))
        different += sorted(name for name in set(env) | set(expected_env) if env.get(name) != expected_env.get(name))
        different += [name for name in (server.DECLARED_SCREEN_PREF, server.PERSONA_PREF) if composed[name] != prefs[name]]
        if different:
            wrong.append((seed, different[:4]))
    assert not wrong, "%d of %d launches are not the machine of their prefs: %s" % (len(wrong), PAIRS, wrong[:5])


def test_seeded_prefs_that_do_not_name_their_machine_are_refused_before_anything_starts(monkeypatch, one_exit):
    given = config.get_default_stealth_prefs(42, humanize=False)
    del given[server.MACHINE_PREF]
    monkeypatch.setattr(_session, "session_geo", lambda *_a, **_k: pytest.fail("the network was asked"))
    with pytest.raises(ValueError, match="compose the prefs again with get_default_stealth_prefs"):
        server.session_for_launch(given, None)


def test_the_key_never_reaches_the_profile_of_a_composed_session(one_exit):
    given = config.get_default_stealth_prefs(42, humanize=False)
    session = InvisiblePlaywright(7, extra_prefs=given, humanize=False)
    _session.apply_session_geo(session, one_exit)
    composed, _env = server.session_for_launch(session._build_prefs(), None)
    assert server.MACHINE_PREF in composed
    assert server.MACHINE_PREF not in server.take_session_motion(composed)[0]
