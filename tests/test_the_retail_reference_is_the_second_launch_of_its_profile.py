"""The retail reference of a twin is the SECOND launch of its profile: the first one draws text, ends and leaves nothing running, and nothing is measured on it.

THE FAULT. A retail browser draws some texts on its first launch as it does not on the later ones (the text matrix, read on the runners: the later launches agree with each other, the first does not agree with them). The reference of a
twin was the first launch of a new profile, so a canvas test could compare ours with what no user's browser draws after its first start.

THE RULE. ``run_retail_twin`` asks its session to be warm: the same profile is launched once, draws the text of ``WARM_UP_JS``, ends the way a user's browser ends and is waited for, and the launch the test reads is the next one.

Without a browser: the process, the Marionette client and the port file are fakes that record what the session does, in order. Known-bad input: the old session, which launched once; green: two launches of one profile, the first ended
before the second starts.
"""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

import _retail_reference
import webfont_probe
from _module_time import own_time

pytestmark = pytest.mark.unit


class World:
    """What the session did, in order, and what the profile held at each launch."""

    def __init__(self):
        self.events, self.launches = [], []


class FakeProcess:
    pid = 4242

    def __init__(self, world):
        self.world = world

    def wait(self, seconds=None):
        self.world.events.append("waited")
        return 0

    def poll(self):
        return 0


class FakeDisplay:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def environ(self, env):
        return env


@pytest.fixture
def world(monkeypatch):
    state = World()

    def popen(argv, **kwargs):
        profile = Path(argv[argv.index("-profile") + 1])
        state.launches.append({"argv": argv, "profile": profile, "user_js": (profile / "user.js").is_file(), "old_port": (profile / "MarionetteActivePort").exists()})
        state.events.append("launch")
        return FakeProcess(state)

    def port(profile, timeout=120.0):
        (Path(profile) / "MarionetteActivePort").write_text("2828", encoding="utf-8")
        return 2828

    class FakeMarionette:
        def __init__(self, number):
            pass

        def call(self, name, params=None):
            if name == "WebDriver:ExecuteScript":
                state.events.append("drew" if params["script"] == _retail_reference.WARM_UP_JS else "script")
                return {"value": 1}
            state.events.append(name)
            return {"value": None}

        def close(self):
            state.events.append("closed")

    def ended(root_pid, profile, seconds=0):
        state.events.append("ended")
        return []

    monkeypatch.setattr(_retail_reference.subprocess, "Popen", popen)
    monkeypatch.setattr(_retail_reference, "OwnDisplay", FakeDisplay)
    monkeypatch.setattr(_retail_reference, "end_session_processes", ended)
    monkeypatch.setattr(webfont_probe, "marionette_active_port", port)
    monkeypatch.setattr(webfont_probe, "_Marionette", FakeMarionette)
    monkeypatch.setattr(webfont_probe, "open_launch_log", lambda profile, executable, env: io.BytesIO())
    monkeypatch.setattr(webfont_probe, "remove_launch_log", lambda profile: None)
    return state


def test_a_warm_session_reads_the_second_launch_of_its_profile_after_the_first_has_ended(world):
    session = _retail_reference.RetailSession("retail", 1.0)
    session.warm = True
    with session:
        during = list(world.events)
    first, second = world.launches
    assert first["profile"] == second["profile"], "the two launches are of one profile"
    assert first["user_js"] and second["user_js"] and not second["old_port"], "the second launch starts from the profile of the first and not from its port"
    assert during == ["launch", "WebDriver:NewSession", "Marionette:SetContext", "drew", "Marionette:Quit", "waited", "closed", "ended", "launch", "WebDriver:NewSession"]


def test_a_session_that_is_not_warm_launches_once(world):
    with _retail_reference.RetailSession("retail", 1.0):
        pass
    assert len(world.launches) == 1 and "drew" not in world.events and "Marionette:Quit" not in world.events


def test_a_first_launch_that_draws_nothing_is_blocked(world, monkeypatch):
    class Silent(webfont_probe._Marionette):
        def call(self, name, params=None):
            return {"value": 0} if name == "WebDriver:ExecuteScript" else super().call(name, params)

    monkeypatch.setattr(webfont_probe, "_Marionette", Silent)
    session = _retail_reference.RetailSession("retail", 1.0)
    session.warm = True
    with pytest.raises(RuntimeError, match="blocked: the first launch"):
        session.__enter__()
    assert len(world.launches) == 1


def _twin_without_a_browser(world, monkeypatch, **kwargs):
    """``run_retail_twin`` on the fakes; returns, for each call of the measure, who was measured, how many launches had started and whether one had ended."""
    class Browser:
        def new_page(self):
            return object()

    @contextlib.contextmanager
    def launch_case(binary, case, **kwargs):
        yield Browser()

    class NoChrome:
        def __init__(self, page):
            pass

        def close(self):
            pass

    monkeypatch.setattr(_retail_reference, "retail_executable", lambda: "retail")
    monkeypatch.setattr(_retail_reference, "launch_case", launch_case)
    monkeypatch.setattr(_retail_reference, "Chrome", NoChrome)
    monkeypatch.setattr(_retail_reference, "PlaywrightDriver", lambda page, chrome: "ours")
    monkeypatch.setattr(_retail_reference, "RetailDriver", lambda session: "retail")
    monkeypatch.setattr(_retail_reference, "size_by_content", lambda session, inner: ([1, 1], {"inner": inner}))
    calls = []

    def measure(driver):
        calls.append((driver, len(world.launches), "Marionette:Quit" in world.events))
        return {"scales": {"chrome_outer": [800, 600], "chrome_inner": [790, 500]}}

    _retail_reference.run_retail_twin("1920x1080-dpr1.0", "not-launched", measure, **kwargs)
    return calls


def test_a_retail_twin_measures_the_second_launch(world, monkeypatch):
    """``run_retail_twin`` asks the session to be warm: the measure of retail runs after two launches, on the second."""
    assert _twin_without_a_browser(world, monkeypatch) == [("ours", 0, False), ("retail", 2, True)]


def test_a_twin_that_reads_pixels_runs_its_measure_in_the_first_launch_too(world, monkeypatch):
    """``warm_measure``: the same measure runs on the first launch, before it ends, again until two readings in a row hold, each after a wait for the font cache service; what is returned is the second launch's reading."""
    waits = []
    own_time(monkeypatch, _retail_reference, sleep=lambda seconds: waits.append((seconds, "Marionette:Quit" in world.events)))
    assert _twin_without_a_browser(world, monkeypatch, warm_measure=True) == [("ours", 0, False), ("retail", 1, False), ("retail", 1, False), ("retail", 2, True)]
    assert (_retail_reference.FONT_CACHE_WAIT_S, False) in waits and _retail_reference.FONT_CACHE_WAIT_S >= 0.5, waits
