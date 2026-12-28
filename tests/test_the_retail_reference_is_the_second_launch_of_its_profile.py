"""The retail reference of a twin is the SECOND launch of its profile: the first one draws text, ends and leaves nothing running, and nothing is measured on it.

THE FAULT. A retail browser draws some texts on its first launch as it does not on the later ones (the text matrix, read on the runners: the later launches agree with each other, the first does not agree with them). The reference of a
twin was the first launch of a new profile, so a canvas test could compare ours with what no user's browser draws after its first start.

THE RULE. ``run_retail_twin`` asks its session to be warm: the same profile is launched once, draws the text of ``WARM_UP_JS``, ends the way a user's browser ends and is waited for, and the launch the test reads is the next one.

WHAT IS OF A LAUNCH. Retail's font loader runs once in a process: ``_font_loader.load_fonts`` requires to see it change the answers of ``local()`` once in each launch, not at each call. A twin that runs its measure
again in the first launch asked for a change that could not come a second time and ended as a broken control on a working retail; a new launch whose answers do not change is still one.

Without a browser: the process, the Marionette client and the port file are fakes that record what the session does, in order. Known-bad input: the old session, which launched once; green: two launches of one profile, the first ended
before the second starts.
"""
from __future__ import annotations

import contextlib
import io
import types
from pathlib import Path

import pytest

import _font_loader
import _retail_reference
import webfont_probe
from _module_time import own_time
from _stock_twin import BrokenControl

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


class Loader:
    """The font loader of retail: a trigger starts it in the launches that answer, and the answers of ``local()`` change once it ran, for the life of that launch."""

    def __init__(self, world, answering):
        self.world, self.answering, self.ran = world, answering, set()

    def driver(self, session):
        loader = self

        class Retail:
            kind = "retail"

            def __init__(self):
                self.session = session

            def eval(self, expression):
                launch = len(loader.world.launches)
                if "fontFamily" in expression and launch in loader.answering:
                    loader.ran.add(launch)
                return launch in loader.ran if expression == "window.result" else True

            def wait_for_timeout(self, ms):
                pass

        return Retail()


@pytest.fixture
def short_waits(world, monkeypatch):
    """The waits of the loader and of the first launch without their seconds: a change that does not come is read three times."""
    monkeypatch.setattr(_font_loader, "wait_until", lambda condition, seconds, pump: any(condition() for _ in range(3)))
    own_time(monkeypatch, _retail_reference, sleep=lambda seconds: None)


def _warm_session_that_loads_the_fonts(loader, readings):
    session = _retail_reference.RetailSession("retail", 1.0)
    session.warm = True
    session.first_launch_reads = lambda s: readings.append(_font_loader.load_fonts(loader.driver(s)))
    return session


def test_the_readings_of_one_launch_ask_the_loader_to_show_itself_once(world, short_waits):
    loader, readings = Loader(world, answering={1, 2}), []
    broke = None
    try:
        with _warm_session_that_loads_the_fonts(loader, readings) as session:
            _font_loader.load_fonts(loader.driver(session))
    except BrokenControl as error:
        broke = error
    assert broke is None, "a second reading of one launch waits for a loader that has already run: %s" % broke
    assert len(readings) == 2 and loader.ran == {1, 2}, "two readings of the first launch, then one of the second"


def test_a_new_launch_whose_answers_do_not_change_is_a_broken_control(world, short_waits):
    loader, readings = Loader(world, answering={1}), []
    with _warm_session_that_loads_the_fonts(loader, readings) as session:
        with pytest.raises(BrokenControl, match="did not change"):
            _font_loader.load_fonts(loader.driver(session))


def test_a_launch_that_never_shows_its_loader_is_a_broken_control_at_each_call(world, short_waits):
    loader = Loader(world, answering=set())
    with _retail_reference.RetailSession("retail", 1.0) as session:
        for _ in range(2):
            with pytest.raises(BrokenControl, match="did not change"):
                _font_loader.load_fonts(loader.driver(session))


def _desktops(monkeypatch, platform):
    """The system the session reads, and the desktops and processes it asks of it."""
    made, started = [], []

    class Desktop:
        name = "invpw_desktop"

        def __init__(self):
            made.append(self)
            self.open = False

        def start(self):
            self.open = True

        def stop(self):
            self.open = False

    def popen_on(desktop, argv, env, log):
        started.append(desktop)
        return _retail_reference.subprocess.Popen(argv, env=env, stdout=log, stderr=log)

    monkeypatch.setattr(_retail_reference, "sys", types.SimpleNamespace(platform=platform))
    monkeypatch.setattr(_retail_reference, "make_virtual_display", Desktop)
    monkeypatch.setattr(_retail_reference, "popen_on", popen_on)
    return made, started


def _profiles(monkeypatch):
    """The prefs of every launch of the sessions, as the command of Marionette takes them."""
    written, command = [], _retail_reference._marionette.command

    def recorded(executable, profile, prefs, *extra):
        written.append(prefs)
        return command(executable, profile, prefs, *extra)

    monkeypatch.setattr(_retail_reference._marionette, "command", recorded)
    return written


def test_a_hidden_session_starts_every_launch_on_a_desktop_of_its_own_on_windows(world, monkeypatch):
    made, started = _desktops(monkeypatch, "win32")
    written = _profiles(monkeypatch)
    session = _retail_reference.RetailSession("retail", 1.0, hidden=True)
    session.warm = True
    with session:
        assert [desktop.open for desktop in made] == [True]
    assert started == ["invpw_desktop"] * 2 and len(world.launches) == 2, "both launches of the profile are on the desktop"
    assert [prefs["widget.windows.window_occlusion_tracking.enabled"] for prefs in written] == [False, False], "as ours, which runs without occlusion tracking"
    assert [desktop.open for desktop in made] == [False]


@pytest.mark.parametrize("platform, hidden", [("linux", True), ("win32", False)])
def test_only_a_hidden_session_on_windows_makes_a_desktop(world, monkeypatch, platform, hidden):
    made, started = _desktops(monkeypatch, platform)
    written = _profiles(monkeypatch)
    with _retail_reference.RetailSession("retail", 1.0, hidden=hidden):
        pass
    assert not made and not started and len(world.launches) == 1
    assert "widget.windows.window_occlusion_tracking.enabled" not in written[0], "a session on the desktop of the job keeps the tracker of its profile"


def test_a_session_that_reads_the_focus_cannot_be_hidden():
    with pytest.raises(ValueError, match="no foreground window"):
        _retail_reference.RetailSession("retail", 1.0, reads_focus=True, hidden=True)
