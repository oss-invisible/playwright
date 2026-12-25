"""The test server of the web-platform-tests round: every port fixed, and ready only when each one answers.

A round lost a whole part to two "auto" ports that got the same number: the server that lost the bind stopped all of them
seconds after the first had answered, and every page of the part read a network error.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest
from _module_time import own_time

REPO = Path(__file__).resolve().parents[1]


def _load():
    """wpt_bank/run.py under its own name: other suites have a "run" and a "judge" too, so the path and the modules go back as they were."""
    path, modules = sys.path[:], set(sys.modules)
    try:
        spec = importlib.util.spec_from_file_location("wpt_bank_run", REPO / "wpt_bank" / "run.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path[:] = path
        for name in set(sys.modules) - modules:
            if name in ("judge", "collect", "folders", "webfont_probe"):
                del sys.modules[name]


run = _load()


class Server:
    """Stands for the `wpt serve` process: alive for `alive` looks, and it remembers how it was started."""

    pid = 0
    started: list = []

    def __init__(self, command, cwd, alive=10**6, **kwargs):
        self.command, self.cwd, self.alive = command, Path(cwd), alive
        Server.started.append(self)

    def poll(self):
        self.alive -= 1
        return None if self.alive >= 0 else 1

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def root(tmp_path, monkeypatch):
    (tmp_path / "wpt" / "resources").mkdir(parents=True)
    Server.started = []
    monkeypatch.setattr(run.subprocess, "Popen", Server)
    monkeypatch.setattr(run.subprocess, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(run.os, "killpg", lambda *args: None, raising=False)
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(b"ready"))
    own_time(monkeypatch, run, sleep=lambda seconds: None)
    return tmp_path / "wpt"


def test_no_port_of_the_server_is_left_to_chance(root, tmp_path, monkeypatch):
    monkeypatch.setattr(run, "listening", lambda port: True, raising=False)
    with run.server(root, tmp_path / "venv", tmp_path, tmp_path / "server.log"):
        pass
    command = Server.started[0].command
    ports = json.loads((root / command[command.index("--config") + 1]).read_text(encoding="utf-8"))["ports"]
    numbers = [port for named in ports.values() for port in named]
    assert {"http", "http-local", "http-public", "https", "https-local", "https-public", "h2", "ws", "wss", "webtransport-h3"} <= set(ports)
    assert all(type(port) is int and 1024 < port < 32768 for port in numbers), ports
    assert len(numbers) == len(set(numbers)), ports
    assert ports["http"][0] == 8000 and ports["https"][0] == 8443 and ports["h2"] == [9000]  # the ones address() opens


def test_a_server_with_one_port_silent_is_not_ready(root, tmp_path, monkeypatch):
    monkeypatch.setattr(run.subprocess, "Popen", lambda *args, **kwargs: Server(*args, alive=3, **kwargs))
    monkeypatch.setattr(run, "listening", lambda port: port != 8447, raising=False)
    with pytest.raises(RuntimeError, match="did not start"):
        with run.server(root, tmp_path / "venv", tmp_path, tmp_path / "server.log"):
            pass


@pytest.mark.parametrize("path, headers, isolated", [
    ("/a/plain.https.html", None, False),
    ("/a/b.https.html?x#y", "a/b.https.html.headers", True),
    ("/a/b.https.html", "a/__dir__.headers", True),
    ("/a/b.https.window.html", "a/b.https.window.js.headers", True),
    ("/a/b.https.any.worker.html", "a/b.https.any.js.headers", True),
])
def test_the_quiet_page_is_of_the_origin_of_the_test_and_isolated_as_it_is(tmp_path, path, headers, isolated):
    if headers:
        (tmp_path / headers).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / headers).write_text("Cross-Origin-Embedder-Policy: require-corp\n", encoding="utf-8")
    name = "quiet-isolated" if isolated else "quiet"
    assert run.quiet_address(tmp_path, path) == f"https://web-platform.test:8443/_invpw/{name}.https.html"


def test_the_files_of_the_quiet_pages_are_served(root, tmp_path, monkeypatch):
    monkeypatch.setattr(run, "listening", lambda port: True, raising=False)
    with run.server(root, tmp_path / "venv", tmp_path, tmp_path / "server.log"):
        pass
    for name in run.QUIET_FILES:
        assert (root / "_invpw" / name).is_file(), name


@pytest.mark.parametrize("titles, late", [(["waiting", "quiet"], False), (["waiting", "quiet-timeout"], True), (["waiting"], True)])
def test_a_pass_that_waits_goes_on_when_the_quiet_page_says_so_or_counts_itself_late(monkeypatch, titles, late):
    clock = [0.0]

    def sleep(seconds):
        clock[0] += 1.0

    own_time(monkeypatch, run, sleep=sleep, monotonic=lambda: clock[0])
    said = list(titles)
    assert run.waited(lambda: said.pop(0) if len(said) > 1 else said[0]) is late


@pytest.mark.parametrize("waits", [False, True])
def test_a_pass_that_waits_loads_its_page_in_the_tab_that_waited_for_the_machine(tmp_path, monkeypatch, waits):
    calls, lines, reports = [], [], tmp_path / "reports"
    reports.mkdir()
    url = "/a/plain.https.html"

    def load(how):
        def loaded(address):
            calls.append((how, address))
            (reports / (run.collect.key_of(address) + ".json")).write_text('{"harness": [0, null], "tests": []}', encoding="utf-8")
        return loaded

    @contextlib.contextmanager
    def side(trust_model, dpr):
        def settle(quiet):
            calls.append(("settle", quiet))
            return True, load("same tab")
        yield load("new tab"), settle

    monkeypatch.setitem(run.SIDES, "ours", side)
    run.one_pass("ours", [{"url": url, "timeout": "normal"}], tmp_path, 1.0, reports, lambda *line: lines.append(line), {}, tmp_path if waits else None)
    wanted = [("settle", run.quiet_address(tmp_path, url)), ("same tab", run.address(url))] if waits else [("new tab", run.address(url))]
    assert calls == wanted
    assert [line[-1] for line in lines] == [True if waits else None]
