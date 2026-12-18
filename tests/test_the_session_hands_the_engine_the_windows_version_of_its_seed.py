"""The Windows version a session declares is born from its seed, and every road that starts the engine hands it over.

The core draws one version per seed (`invisible_core.windows_version_to_declare`, ``10.0.<build>.<ubr>``) and writes it into the two variables the engine reads
(`STEALTHFOX_WINDOWS_VERSION`, `MOZ_GFX_SPOOF_WINDOWS_VERSION`). Its `launch` writes both over whatever the environment it is given says, and given no version it
TAKES BOTH OUT: a road that composes the environment but does not hand the version to `launch` starts an engine with no declaration (the engine that reads it refuses
to start on Windows; the one before it takes the version of the host). Here, with the engine's process replaced by a stand-in, what `launch` is given is read back.

Nothing here starts a browser. Known-bad: the server's `juggler.launch(...)` without `windows_version=` (the version of the session is in the environment the client
composed, and `launch` takes it out), `build_env` without the version of the session.
"""
from __future__ import annotations

import ast
import pathlib

import pytest
from invisible_core import decide_session_locale, windows_version_to_declare
from invisible_core.juggler.connection import EventListeners
from invisible_core.windows_version import gfx_spoof_value

from _browser_census import closes_with_the_test
from _lab_egress import an_exit
from invisible_playwright import _session
from invisible_playwright._juggler import server as module
from invisible_playwright._juggler.server import BrowserTypeDispatcher, JugglerServer

SRC = pathlib.Path(__file__).resolve().parent.parent / "src" / "invisible_playwright"
VERSION = "STEALTHFOX_WINDOWS_VERSION"
GFX = "MOZ_GFX_SPOOF_WINDOWS_VERSION"


class _Engine(EventListeners):
    def __init__(self):
        EventListeners.__init__(self)
        closes_with_the_test(self)

    def send(self, method, params=None, session=None, timeout=30.0):
        return {"browserContextId": "ctx-1", "targetId": "t-1"}

    def startup_send(self, method, params=None):
        return self.send(method, params)

    def close(self, timeout=5.0):
        pass


def _two_seeds_with_two_versions():
    """Two seeds the core gives different versions: the data has more than one (build, ubr), so a scan finds them."""
    first = 1
    for other in range(2, 400):
        if windows_version_to_declare(other) != windows_version_to_declare(first):
            return first, other
    raise AssertionError("no two seeds of 1..399 declare different Windows versions: the data of the core has one row?")


def _launch(monkeypatch, params):
    """`op_launch` with these params and the engine's process replaced; the keyword arguments `juggler.launch` was given."""
    server = JugglerServer()
    server.attach(type("R", (), {"emit_message": lambda self, m: None})())
    seen = {}

    def fake_launch(executable, profile_dir, **kwargs):
        seen.update(kwargs)
        return _Engine()

    monkeypatch.setattr(module.juggler, "launch", fake_launch)
    try:
        BrowserTypeDispatcher(server).op_launch(dict({"executablePath": "x"}, **params))
    finally:
        server.shutdown()
    return seen


def _composed_launch(monkeypatch, seed, env_of_the_caller=None):
    """What the launcher sends for a session of `seed` (its prefs and its environment, as `remote._launch_params` composes them), launched."""
    monkeypatch.setattr(_session, "resolve_executable", lambda path: pathlib.Path("firefox"))
    from invisible_playwright.launcher import InvisiblePlaywright

    session = InvisiblePlaywright(seed=seed, binary_path="firefox")
    session._timezone, session._locale, session._exit = "America/New_York", decide_session_locale("en-US"), an_exit()
    prefs = session._build_prefs()
    env = dict(session._build_env(prefs), **(env_of_the_caller or {}))
    return _launch(monkeypatch, {"firefoxUserPrefs": prefs, "env": [{"name": k, "value": v} for k, v in env.items()]})


@pytest.mark.unit
def test_a_session_gives_launch_the_windows_version_of_its_seed_in_the_environment_and_as_the_version(monkeypatch):
    seed = 7
    expected = windows_version_to_declare(seed)
    seen = _composed_launch(monkeypatch, seed)
    assert seen.get("windows_version") == expected, "launch was given windows_version=%r, the seed %d declares %r" % (seen.get("windows_version"), seed, expected)
    assert seen["env"].get(VERSION) == expected, "the environment the client composed carries %r, the seed declares %r" % (seen["env"].get(VERSION), expected)
    assert seen["env"].get(GFX) == gfx_spoof_value(expected)


@pytest.mark.unit
def test_two_seeds_that_declare_two_versions_each_get_their_own(monkeypatch):
    first, other = _two_seeds_with_two_versions()
    a = _composed_launch(monkeypatch, first)
    b = _composed_launch(monkeypatch, other)
    assert (a.get("windows_version"), b.get("windows_version")) == (windows_version_to_declare(first), windows_version_to_declare(other))
    assert a["windows_version"] != b["windows_version"]
    assert (a["env"].get(VERSION), b["env"].get(VERSION)) == (a["windows_version"], b["windows_version"])


@pytest.mark.unit
def test_a_version_in_the_environment_of_the_caller_does_not_win(monkeypatch):
    """The core writes its own over the environment, from the version it is given: the one the server gives it is the seed's, whatever the client named."""
    seed = 7
    seen = _composed_launch(monkeypatch, seed, env_of_the_caller={VERSION: "10.0.19045.1", GFX: "10,0,19045,1"})
    assert seen.get("windows_version") == windows_version_to_declare(seed)


@pytest.mark.unit
def test_a_launch_that_names_no_session_declares_the_version_of_the_seed_of_the_session_it_gets(monkeypatch):
    """A bare launch gets the session `default_session` composes, with a seed of its own: `launch` is given that seed's version, the same the environment carries."""
    from invisible_core._geo import SessionGeo
    from invisible_playwright.launcher import InvisiblePlaywright

    seeds = []
    real_init = InvisiblePlaywright.__init__

    def spy(self, *a, **k):
        real_init(self, *a, **k)
        seeds.append(self.seed)

    monkeypatch.setattr(InvisiblePlaywright, "__init__", spy)
    monkeypatch.setattr(_session, "session_geo", lambda tz, px, loc, **_kw: SessionGeo("America/New_York", an_exit(), locale=decide_session_locale("en-US")))
    seen = _launch(monkeypatch, {"firefoxUserPrefs": {}})
    assert len(seeds) == 1
    assert seen.get("windows_version") == windows_version_to_declare(seeds[0])
    assert seen["env"].get(VERSION) == seen["windows_version"]


@pytest.mark.unit
def test_build_env_writes_the_version_it_is_given_and_needs_it_named():
    declared = windows_version_to_declare(7)
    env = _session.build_env(network_declared=None, exit_has_no_ipv4=False, windows_version_declared=declared, base_env={})
    assert env[VERSION] == declared and env[GFX] == gfx_spoof_value(declared)
    with pytest.raises(TypeError):
        _session.build_env(network_declared=None, base_env={})


def _calls_of_the_roads():
    """(file, line, the names of its keywords) of every call in src/ that composes the environment of the engine or starts it: `build_launch_env(...)`,
    `build_env(...)` and the `launch(...)` of the core's connection (named `juggler`, `connection` or `conn`), and `instance.launch`."""
    found = []
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            owner = f.value.id if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else ""
            if name in ("build_launch_env", "build_env") or (name == "launch" and owner in ("juggler", "connection", "conn", "instance")):
                found.append((path.name, node.lineno, name, {k.arg for k in node.keywords}))
    return found


@pytest.mark.unit
def test_every_road_of_src_that_composes_the_engine_environment_or_starts_the_engine_names_the_windows_version():
    roads = _calls_of_the_roads()
    names = {name for _f, _l, name, _k in roads}
    assert {"build_launch_env", "build_env", "launch"} <= names, "the scan found no call of one of the three roads: %r" % (roads,)
    missing = [(f, line, name) for f, line, name, keywords in roads if not keywords & {"windows_version", "windows_version_declared"}]
    assert not missing, "a road that does not hand the engine the Windows version of the seed: %s" % missing
