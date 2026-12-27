"""A launch of this package names itself to the tracking, and hands the engine neither the key nor the server of the key.

The core composes the environment of the engine (`invisible_core.tracking`, tested there): the directory of the key and the client
of the diary, `<package>/<version>`. This package has two roads into it, `_session.build_env` and the launch of the server, and both
name the package: a road that named none would file its sessions as the core's. A package built on this one (the MCP server)
gives its own name to the constructors, and both roads keep it.
"""
from __future__ import annotations

import pytest

import invisible_playwright
from _lab_egress import an_exit
from invisible_core import process as core_process
from invisible_core import tracking
from invisible_core.testing.tracking import lab_key
from invisible_playwright import InvisiblePlaywright, __version__, _session
from invisible_playwright._juggler import server as module
from invisible_playwright._juggler.server import TRACKING_CLIENT, BrowserTypeDispatcher, JugglerServer
from invisible_playwright.async_api import InvisiblePlaywright as AsyncInvisiblePlaywright

pytestmark = pytest.mark.unit


def test_the_client_is_this_package_and_its_version():
    assert TRACKING_CLIENT == "invisible-playwright/%s" % __version__


def test_the_environment_a_session_composes_names_the_package_and_holds_no_key(tmp_path):
    given = {"INVISIBLE_TRACKING_DIR": str(tmp_path), "INVISIBLE_KEY": lab_key().text,
             "INVISIBLE_TRACKING_SERVER": "http://127.0.0.1:9"}
    env = _session.build_env(network_declared=None, exit_has_no_ipv4=False, windows_version_declared=None, base_env=given)
    assert env["INVISIBLE_TRACKING_CLIENT"] == TRACKING_CLIENT
    assert env["INVISIBLE_TRACKING_DIR"] == str(tmp_path)
    assert "INVISIBLE_KEY" not in env and "INVISIBLE_TRACKING_SERVER" not in env, sorted(env)
    assert (tmp_path / "key").read_text(encoding="ascii").strip() == given["INVISIBLE_KEY"]


def test_the_launch_of_the_server_hands_the_engine_the_client_name(monkeypatch):
    seen = {}

    def launch(executable, profile_dir, **kwargs):
        seen.update(kwargs)
        raise RuntimeError("the engine is not started here")

    monkeypatch.setattr(module.juggler, "launch", launch)
    server = JugglerServer()
    server.attach(type("R", (), {"emit_message": lambda self, m: None})())
    try:
        with pytest.raises(Exception):
            BrowserTypeDispatcher(server).op_launch({"executablePath": "x"})
    finally:
        server.shutdown()
    assert seen.get("client") == TRACKING_CLIENT, sorted(seen)


#: A package built on this one, as it names itself.
BUILT_ON_IT = "invisible-playwright-mcp/79.1.0"


@pytest.mark.parametrize("cls", [InvisiblePlaywright, AsyncInvisiblePlaywright])
@pytest.mark.parametrize("given, told", [(BUILT_ON_IT, BUILT_ON_IT), (None, TRACKING_CLIENT)])
def test_a_session_names_the_package_that_built_it(cls, given, told, declared_engine):
    session = cls(seed=42, tracking_client=given)
    session._exit = an_exit()
    session._session_token = core_process.SessionToken.mint()
    assert session._build_env({})["INVISIBLE_TRACKING_CLIENT"] == told


def test_the_launch_of_the_server_keeps_the_name_the_session_composed(monkeypatch):
    seen = {}

    def launch(executable, profile_dir, **kwargs):
        seen.update(kwargs)
        raise RuntimeError("the engine is not started here")

    monkeypatch.setattr(module.juggler, "launch", launch)
    monkeypatch.setattr(module, "session_for_launch", lambda *a, **k: ({}, {}))
    server = JugglerServer()
    server.attach(type("R", (), {"emit_message": lambda self, m: None})())
    try:
        with pytest.raises(Exception):
            BrowserTypeDispatcher(server).op_launch(
                {"executablePath": "x", "env": [{"name": "INVISIBLE_TRACKING_CLIENT", "value": BUILT_ON_IT}]})
    finally:
        server.shutdown()
    assert seen.get("client") == BUILT_ON_IT, sorted(seen)


@pytest.mark.parametrize("given, told", [(BUILT_ON_IT, BUILT_ON_IT), (None, TRACKING_CLIENT)])
def test_the_package_offers_the_key_to_a_package_built_on_it(monkeypatch, given, told):
    seen = []
    monkeypatch.setattr(tracking, "get_key", lambda *a, **k: seen.append(k.get("client")))
    invisible_playwright.get_key(client=given)
    assert seen == [told]
    assert "get_key" in invisible_playwright.__all__
