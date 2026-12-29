"""The test server of the web-platform-tests round: every port fixed, and ready only when each one answers.

A round lost a whole part to two "auto" ports that got the same number: the server that lost the bind stopped all of them
seconds after the first had answered, and every page of the part read a network error.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import threading
import types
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


@pytest.mark.parametrize("jobs", [20, 33, 50])
def test_every_job_of_frequencies_begins_with_retail(jobs):
    """The guard of a page comes from the time retail took on it: a job that began with ours cut a page of 60 s at 30 s."""
    for job in range(jobs):
        passes = list(run.judge.passes_of(job, jobs))
        order = list(run.frequency_order(passes))
        assert order[0] == (passes[0], "retail")
        arms = ("retail", "ours", "published")
        assert sorted(order) == sorted((number, side) for number in passes for side in arms)
        # each pass begins with the next arm, so that none of them always follows the same one
        assert [side for _, side in order[::3]] == [arms[turn % 3] for turn in range(len(passes))]


@pytest.mark.parametrize("system, version, url, last", [
    ("windows", "77.66.0 77.92.0", "/webrtc/RTCDataChannel-close.html", True),
    ("windows", "79.0.0 79.0.0", "/webrtc/RTCDataChannel-close.html", False),
    ("windows", "77.66.0 77.92.0", "/fetch/a.html", False),
    ("linux", "77.66.0 77.92.0", "/webrtc/RTCDataChannel-close.html", False),
])
def test_a_published_version_that_leaves_the_mdns_group_on_the_loopback_runs_after_every_other_pass(system, version, url, last):
    """Up to 77 our resolver left the group on the loopback of Windows for every later program: retail timed out on ICE in each pass of
    the job that came after a pass of the published version."""
    assert run.published_runs_last(system, version, ["/a.html", url]) is last
    passes = list(range(5))
    order = list(run.frequency_order(passes, last))
    assert order[0] == (0, "retail")
    assert sorted(order) == sorted((number, side) for number in passes for side in ("retail", "ours", "published"))
    after = [side for _, side in order[order.index((0, "published")):]]
    assert (set(after) == {"published"}) is last


#: What an arm does for one page, in words that Playwright and Marionette share.
OPENING = ["forget the cookies", "open a window", "close the one before", "navigate"]


#: The line the package gives Firefox up to 79, as far as this matters here: with -silent Firefox opens no window and answers
#: Browser.enable while it is still starting.
SILENT_LINE = ("-no-remote", "-headless", "-juggler-pipe", "-silent")


def _firefox(monkeypatch):
    """Firefox as the package starts it: what each launch gave it, line and environment."""
    from invisible_core.juggler import connection

    launches = []
    for name in ("_spawn_windows", "_spawn_posix"):
        monkeypatch.setattr(connection, name, lambda executable, argv, env: launches.append((list(argv), dict(env))))
    return launches


def _launched_by_the_package(launches, steps, line=SILENT_LINE):
    """The package starts Firefox and returns when Browser.enable is answered: after the start, unless the line has -silent."""
    from invisible_core.juggler import connection

    connection._spawn_posix("firefox", list(line), dict(os.environ))
    if "-silent" not in launches[-1][0]:
        steps.append("startup over")


def _package_that_writes_down(steps, launches):
    """InvisiblePlaywright with a context that writes down what an arm asks of it for a page. context.new_page() opens a window."""
    class Page:
        def close(self):
            steps.append("close the one before")

        def goto(self, url, **options):
            steps.append("navigate")

    class Context:
        pages = [Page()]

        def clear_cookies(self):
            steps.append("forget the cookies")

        def new_page(self):
            steps.append("open a window")
            return Page()

    def launch(**options):
        _launched_by_the_package(launches, [])
        return contextlib.nullcontext(Context())

    return launch


def test_retail_opens_every_page_in_the_same_kind_of_thing_as_ours(tmp_path, monkeypatch, capsys):
    """A page can tell a window from a tab (the timings of its first requests differ), so with one of each the round compares the two
    kinds and not the two browsers. Retail, ours and the published version each open two pages here, with the same steps."""
    pages = ["https://web-platform.test:8443/a.html", "https://web-platform.test:8443/b.html"]
    steps = {side: [] for side in run.SIDES}
    assert set(steps) == {"retail", "ours", "published"}  # a new arm is opened here too

    known = {"forget the cookies": ("WebDriver:ExecuteScript", {"script": "Services.cookies.removeAll();", "args": []}),
             "open a window": ("WebDriver:NewWindow", {"type": "window", "focus": True}),
             "close the one before": ("WebDriver:CloseWindow", {})}

    def marionette(self, context, command, parameters):
        if command == "WebDriver:Navigate":
            steps["retail"].append("navigate")
        elif command != "WebDriver:SwitchToWindow":  # Marionette points its own session at the new window
            steps["retail"].append(next((step for step, asked in known.items() if asked == (command, parameters)), "%s %r" % (command, parameters)))
        return {"handle": "next"}

    monkeypatch.setattr(run.Retail, "call", marionette)
    monkeypatch.setattr(run.Retail, "__enter__", lambda self: self)
    monkeypatch.setattr(run.Retail, "__exit__", lambda self, *exc: None)
    monkeypatch.setattr(run.retail, "retail_executable", lambda: "retail")
    monkeypatch.setattr(run.cells, "copy_trust_model", lambda *args: None)
    package = types.ModuleType("invisible_playwright")
    monkeypatch.setitem(sys.modules, "invisible_playwright", package)

    launches = _firefox(monkeypatch)
    package.InvisiblePlaywright = _package_that_writes_down(steps["ours"], launches)
    for side in ("retail", "ours"):
        with run.SIDES[side](tmp_path, 1.0) as go:
            for url in pages:
                go(url)

    package.InvisiblePlaywright = _package_that_writes_down(steps["published"], launches)
    spec = importlib.util.spec_from_file_location("wpt_bank_published_arm", REPO / "wpt_bank" / "published_arm.py")
    published_arm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(published_arm)
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(url + "\n" for url in pages)))
    published_arm.main([str(tmp_path), "UTC", "en-US", "1"])
    assert capsys.readouterr().out.split() == ["ready", "ok", "ok"]

    assert steps["ours"] == steps["retail"] == steps["published"], steps
    assert steps["retail"] == OPENING * len(pages), steps


def _package_that_opens_no_window(steps, launches, start):
    """InvisiblePlaywright with no window of its own: <start> starts its browser."""
    class Page:
        def close(self):
            steps.append("close the one before")

        def goto(self, url, **options):
            steps.append("navigate")

    class Context:
        pages = ()

        def clear_cookies(self):
            steps.append("forget the cookies")

        def new_page(self):
            steps.append("open a window")
            return Page()

    def launch(**options):
        start()
        return contextlib.nullcontext(Context())

    return launch


def _published_arm():
    spec = importlib.util.spec_from_file_location("wpt_bank_published_arm", REPO / "wpt_bank" / "published_arm.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _open_one_page(side, steps, tmp_path, monkeypatch, start=None):
    """One arm of the bank opens one page, on a browser that exists only as what it is asked. Gives what each launch gave Firefox."""
    page = "https://web-platform.test:8443/a.html"
    monkeypatch.setattr(run.cells, "copy_trust_model", lambda *args: None)
    monkeypatch.setattr(run.tempfile, "tempdir", str(tmp_path))
    launches = _firefox(monkeypatch)
    if side == "retail":
        class Display:
            def __enter__(self):
                return self

            def environ(self, env):
                return env

        class Marionette:
            def __init__(self, port):
                pass

            def call(self, command, parameters):
                steps.append(command)
                if command == "WebDriver:NewSession":
                    steps.append("startup over")  # Marionette answers it only then

        monkeypatch.setattr(run, "OwnDisplay", Display)
        monkeypatch.setattr(run.subprocess, "Popen", lambda command, env, **kwargs: launches.append((list(command), dict(env))))
        monkeypatch.setattr(run.webfont_probe, "open_launch_log", lambda *args: io.BytesIO())
        monkeypatch.setattr(run.webfont_probe, "marionette_active_port", lambda *args, **kwargs: 1)
        monkeypatch.setattr(run.webfont_probe, "_Marionette", Marionette)
        monkeypatch.setattr(run.Retail, "call", lambda self, context, command, parameters: steps.append(command) or {"handle": "next"})
        monkeypatch.setattr(run.Retail, "__exit__", lambda self, *exc: None)
        monkeypatch.setattr(run.retail, "retail_executable", lambda: "retail")
    else:
        package = types.ModuleType("invisible_playwright")
        package.InvisiblePlaywright = _package_that_opens_no_window(steps, launches, start or (lambda: _launched_by_the_package(launches, steps)))
        monkeypatch.setitem(sys.modules, "invisible_playwright", package)
    if side == "published":
        monkeypatch.setattr(sys, "stdin", io.StringIO(page + "\n"))
        _published_arm().main([str(tmp_path), "UTC", "en-US", "1"])
    else:
        with run.SIDES[side](tmp_path, 1.0) as go:
            go(page)
    return launches


@pytest.mark.parametrize("side", sorted(run.SIDES))
def test_no_arm_opens_a_page_before_the_start_of_its_browser_is_over(side, tmp_path, monkeypatch):
    """Retail is answered by Marionette only after `browser-idle-startup-tasks-finished`; ours and the published one are answered
    then when Firefox starts on a page of its own and without -silent. No arm asks the engine for a log: written line by line it
    slows a browser driven by Juggler, and a page reads that."""
    from invisible_core.juggler import connection

    for name in ("MOZ_LOG", "MOZ_LOG_FILE"):
        monkeypatch.delenv(name, raising=False)
    # This lab writes no log: a tree that waits for a line of one would wait here for the whole of its limit, then refuse.
    monkeypatch.setattr(run.idle_startup, "LIMIT_S", 0.2, raising=False)
    steps = []
    try:
        launches = _open_one_page(side, steps, tmp_path, monkeypatch)
    except RuntimeError as error:
        launches = error
    assert isinstance(launches, list), "the arm waits for something its browser is not asked for: %s" % launches
    first_of_a_page = {"retail": "WebDriver:ExecuteScript", "ours": "forget the cookies", "published": "forget the cookies"}[side]
    assert "startup over" in steps, (steps, launches)
    assert steps.index("startup over") < steps.index(first_of_a_page), steps
    [(line, env)] = launches
    assert not [name for name in env if name.startswith("MOZ_LOG")], "the browser of the bank logs"
    if side != "retail":
        assert "-silent" not in line and line[-1] == "about:blank", line
        assert [argument for argument in line if argument != "about:blank"] == [a for a in SILENT_LINE if a != "-silent"], line
    patched = [connection._spawn_windows, connection._spawn_posix]
    assert all(spawn.__name__ == "<lambda>" for spawn in patched), "the launches of one arm stayed changed in the job"


@pytest.mark.parametrize("side", ["ours", "published"])
def test_an_arm_whose_launch_the_bank_did_not_see_is_red(side, tmp_path, monkeypatch):
    """A package that starts Firefox by another way than the one the bank changes would keep -silent, and nothing would say it."""
    steps = []
    with pytest.raises(RuntimeError, match="start is over"):
        _open_one_page(side, steps, tmp_path, monkeypatch, start=lambda: None)
    assert not {"navigate", "open a window"} & set(steps), steps


def test_a_line_that_already_starts_on_a_window_is_left_as_it_is():
    line = ["-no-remote", "-headless", "-juggler-pipe", "about:blank"]
    assert run.idle_startup.whole_start(line) == line
