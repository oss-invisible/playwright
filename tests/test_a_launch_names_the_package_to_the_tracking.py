"""A launch of this package names itself to the tracking, and hands the engine neither the key nor the server of the key.

The core composes the environment of the engine (`invisible_core.tracking`, tested there): the directory of the key and the client
of the diary, `<package>/<version>`. This package has two roads into it, `_session.build_env` and the launch of the server, and both
name the package: a road that named none would file its sessions as the core's.
"""
from __future__ import annotations

import pytest

from invisible_core.testing.tracking import lab_key
from invisible_playwright import __version__, _session
from invisible_playwright._juggler import server as module
from invisible_playwright._juggler.server import TRACKING_CLIENT, BrowserTypeDispatcher, JugglerServer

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
