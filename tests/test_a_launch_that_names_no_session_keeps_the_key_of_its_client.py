"""The key of the tracking and its directory are the client's: every road of a launch keeps them.

A bare `firefox.launch()` has its session composed on the server (`session_for_launch`). Composed onto an empty environment, the
tracking of that session took the directory of the person (`tracking` in the user data directory, made on the spot), stored a
given key there, and that directory replaced the one the program named: the launch found no key.

The environment of the engine is read where the core starts the process (`connection._spawn_windows`, `_spawn_posix`): what the
server hands the core is not yet what the engine gets. No browser starts, and nothing leaves the machine.
"""
from __future__ import annotations

import os

import pytest

import invisible_core
from _lab_egress import an_exit
from invisible_core import SessionGeo, decide_session_locale, environment, tracking
from invisible_core.juggler import connection
from invisible_core.testing.tracking import lab_key, write_lab_key
from invisible_playwright import _engine, _session
from invisible_playwright._juggler import remote
from invisible_playwright._juggler.server import BrowserTypeDispatcher, JugglerServer

pytestmark = pytest.mark.unit

#: What the engine is never told, however it was given.
NEVER_TOLD = (environment.TRACKING_KEY, environment.TRACKING_SERVER, tracking.LAB_SECRET)

#: The roads of a launch a program takes on the server. `launch_server` composes its own session and has its test below.
ROADS = ["op_launch", "op_launch_persistent"]


class _Spawned(Exception):
    """The engine is not started here."""


def _a_geo():
    return SessionGeo("America/New_York", an_exit(), locale=decide_session_locale("en-US"))


@pytest.fixture
def spawned(monkeypatch):
    """The environments the core started an engine with."""
    seen = []

    def spawn(executable, argv, env):
        seen.append(dict(env))
        raise _Spawned

    monkeypatch.setattr(connection, "_spawn_windows", spawn)
    monkeypatch.setattr(connection, "_spawn_posix", spawn)
    monkeypatch.setattr(_session, "session_geo", lambda *_a, **_k: _a_geo())
    for name in NEVER_TOLD:
        monkeypatch.delenv(name, raising=False)
    return seen


@pytest.fixture
def server():
    made = JugglerServer()
    made.attach(type("R", (), {"emit_message": lambda self, m: None})())
    yield made
    made.shutdown()


def _launch(server, road, tmp_path, env=None):
    params = {"executablePath": "x"}
    if road == "op_launch_persistent":
        params["userDataDir"] = str(tmp_path / "profile")
    if env is not None:
        params["env"] = [{"name": name, "value": value} for name, value in env.items()]
    with pytest.raises(Exception):
        getattr(BrowserTypeDispatcher(server), road)(params)


def _engine_got(spawned, directory):
    """One engine, told the directory `directory` and none of what it is never told."""
    assert len(spawned) == 1, "the launch started %d engines" % len(spawned)
    assert spawned[0][environment.TRACKING_DIR] == directory
    told = sorted(name for name in spawned[0] if name.upper() in NEVER_TOLD)
    assert not told, "the engine was told %s" % told


def _holds(directory, key):
    """Whether `directory` holds `key`: a yes or no, so a red prints no key."""
    held = tracking.read_key(directory)
    return held is not None and held.text == key.text


@pytest.mark.parametrize("road", ROADS)
def test_a_launch_with_no_env_has_the_directory_of_its_client(road, spawned, server, monkeypatch, tmp_path):
    mine = write_lab_key(str(tmp_path / "mine"))
    monkeypatch.setenv(environment.TRACKING_DIR, mine)
    _launch(server, road, tmp_path)
    _engine_got(spawned, mine)


@pytest.mark.parametrize("road", ROADS)
def test_a_key_given_to_the_client_goes_to_its_directory_and_not_to_the_engine(road, spawned, server, monkeypatch, tmp_path):
    mine, given = str(tmp_path / "mine"), lab_key()
    monkeypatch.setenv(environment.TRACKING_DIR, mine)
    monkeypatch.setenv(environment.TRACKING_KEY, given.text)
    monkeypatch.setenv(environment.TRACKING_SERVER, "http://127.0.0.1:9")
    monkeypatch.setenv(tracking.LAB_SECRET, "no-secret-of-anyone")
    _launch(server, road, tmp_path)
    _engine_got(spawned, mine)
    assert _holds(mine, given), "the key the client was given is not in the directory it named"


@pytest.mark.parametrize("road", ROADS)
def test_the_key_and_the_directory_an_env_names_win_over_the_client_s(road, spawned, server, monkeypatch, tmp_path):
    theirs, named, given = str(tmp_path / "theirs"), str(tmp_path / "named"), lab_key()
    monkeypatch.setenv(environment.TRACKING_DIR, theirs)
    _launch(server, road, tmp_path, env={environment.TRACKING_DIR: named, environment.TRACKING_KEY: given.text})
    _engine_got(spawned, named)
    assert _holds(named, given), "the key of the env is not in the directory of the env"
    assert not os.path.exists(os.path.join(theirs, "key")), "the directory the env replaced was written"


@pytest.mark.parametrize("road", ROADS)
def test_an_env_that_says_nothing_of_the_tracking_has_the_client_s(road, spawned, server, monkeypatch, tmp_path):
    mine, given = str(tmp_path / "mine"), lab_key()
    monkeypatch.setenv(environment.TRACKING_DIR, mine)
    monkeypatch.setenv(environment.TRACKING_KEY, given.text)
    _launch(server, road, tmp_path, env={"A_VARIABLE_OF_THE_PROGRAM": "1"})
    _engine_got(spawned, mine)
    assert _holds(mine, given), "the key of the client is not in the directory it named"


def test_launch_server_has_the_key_and_the_directory_of_its_client(spawned, monkeypatch, tmp_path):
    mine, given = str(tmp_path / "mine"), lab_key()
    monkeypatch.setenv(environment.TRACKING_DIR, mine)
    monkeypatch.setenv(environment.TRACKING_KEY, given.text)
    monkeypatch.setattr(invisible_core, "prepare_session_geo", lambda *_a, **_k: _a_geo())
    # the engine of this launch is not looked for: the launch is stopped where it would be started
    for module in (_engine, _session):
        monkeypatch.setattr(module, "resolve_executable", lambda *_a, **_k: "x")
    with pytest.raises(Exception):
        remote.launch_server(headless=False, virtual_display=False)
    _engine_got(spawned, mine)
    assert _holds(mine, given), "the key of the client is not in the directory it named"
