"""One seed, one machine: the two roads that start the engine give it the same environment.

The wrapper's served road (`_juggler/server.py`, which calls `invisible_core.juggler.connection.launch`) and the core's direct road (`invisible_core.juggler.instance.launch`)
compose the engine's environment with the same function, from what each of them hands it. A road that does not hand one value over starts the engine on a different
machine for the same seed: the Windows version did, and then the languages (`LANG`, `LC_ALL`, `LANGUAGE`, which the C library, fontconfig and text with no `lang` read).
So the engine's process is replaced by a stand-in AT THE SPAWN, and what it would have received is read back on both roads and compared whole, not one argument at a time.

Nothing here starts a browser. Known-bad: the server's `juggler.launch(...)` without `languages=`, or without `windows_version=`.
"""
from __future__ import annotations

import pathlib

import pytest
from invisible_core import decide_session_locale, environment
from invisible_core.juggler import connection, instance
from invisible_core.process import TOKEN_VAR

from _lab_egress import an_exit
from _lab_signer import write_lab_key
from invisible_playwright import _session
from invisible_playwright._juggler.server import BrowserTypeDispatcher, JugglerServer

#: Of a session, not of a road: the session's own temporary directory and its token, new at every start.
PER_SESSION = ("TMP", "TEMP", "TMPDIR", TOKEN_VAR)


class _Spawned(BaseException):
    """The engine would have started here, with this environment."""

    def __init__(self, env):
        BaseException.__init__(self)
        self.env = env


def _stop_at_the_spawn(monkeypatch):
    def spawn(executable, argv, env):
        raise _Spawned(dict(env))

    monkeypatch.setattr(connection, "_spawn_windows", spawn)
    monkeypatch.setattr(connection, "_spawn_posix", spawn)


def _what_a_client_sends(monkeypatch, seed, locale):
    """The prefs and the environment of a session of `seed`, as the client composes them for either road."""
    monkeypatch.setattr(_session, "resolve_executable", lambda path: pathlib.Path("firefox"))
    from invisible_playwright.launcher import InvisiblePlaywright

    session = InvisiblePlaywright(seed=seed, binary_path="firefox")
    session._timezone, session._locale, session._exit = "America/New_York", decide_session_locale(locale), an_exit()
    prefs = session._build_prefs()
    return prefs, session._build_env(prefs)


def _served(prefs, env):
    server = JugglerServer()
    server.attach(type("R", (), {"emit_message": lambda self, m: None})())
    try:
        with pytest.raises(_Spawned) as spawned:
            BrowserTypeDispatcher(server).op_launch(
                {"executablePath": "x", "firefoxUserPrefs": dict(prefs), "env": [{"name": k, "value": v} for k, v in env.items()]})
    finally:
        server.shutdown()
    return spawned.value.env


def _direct(prefs, env, seed):
    with pytest.raises(_Spawned) as spawned:
        instance.launch("x", prefs=dict(prefs), env=dict(env), exit=an_exit(), seed=seed, client=env[environment.TRACKING_CLIENT])
    return spawned.value.env


def _of_the_road(env):
    return {k: v for k, v in env.items() if k not in PER_SESSION}


@pytest.mark.unit
@pytest.mark.parametrize("locale", ["en-US", "de-DE", "ja-JP"])
def test_the_served_road_and_the_direct_road_give_the_engine_the_same_environment_for_one_seed(monkeypatch, tmp_path, locale):
    monkeypatch.setenv(environment.TRACKING_DIR, write_lab_key(str(tmp_path / "tracking")))  # a browser starts only with a key
    seed = 7
    prefs, env = _what_a_client_sends(monkeypatch, seed, locale)
    _stop_at_the_spawn(monkeypatch)
    served = _served(prefs, env)
    direct = _direct(prefs, env, seed)
    assert _of_the_road(served) == _of_the_road(direct)
    assert set(served) & set(PER_SESSION) == set(direct) & set(PER_SESSION)
    # Two roads that both forgot a value would be equal: the language of the session is there.
    language = prefs["intl.accept_languages"].split(",")[0].strip().split("-")[0]
    assert served.get("LANGUAGE") == language, "the engine would start with LANGUAGE=%r, the session declares %r" % (served.get("LANGUAGE"), language)
