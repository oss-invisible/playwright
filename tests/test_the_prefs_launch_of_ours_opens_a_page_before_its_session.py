"""The launch that reads the prefs of ours (``read_ours_prefs``, the command ``prefs`` of the cells) opens a page before it asks for its Marionette session.

THE KNOWN-BAD INPUT. The wrapper started the engine with ``-silent``: there was no window at start-up, and ``WebDriver:NewSession`` is answered only once a window exists (see
``test_a_marionette_session_is_asked_after_the_first_window.py``). ``read_ours_prefs`` asked for the session as soon as the launch returned, with no page: the command ``prefs`` of the cell
``names-only-h3-direct-home`` ran out at 180 s on Linux (run 50515425185, ``build_prefs_launch_seconds`` 180.04, an empty ``prefs.stderr``). The measured launch (``open_ours``) opens its page first.

What is held, with no browser and no network: on an engine that answers ``NewSession`` only after a window exists, ``read_ours_prefs`` gets its answer for a launch with no profile and for a
persistent one (the page is made by the browser that owns the default context, as ``open_ours`` makes it), the page is opened BEFORE the session is asked for, and the same fake engine does not
answer when the page is left out (the old order). The wait is on the event (the fake raises at once when no window exists), never on a time.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

import pytest

import _dualstack_cells as cells
import webfont_probe

pytestmark = pytest.mark.unit

IDLE_PREF = "network.http.http3.idle_timeout"


class Engine:
    """An engine with no window until a page is opened, as ``-silent`` starts it; ``NewSession`` is answered then, and gives up as the socket does before it."""

    def __init__(self) -> None:
        self.window = False
        self.events: List[str] = []
        self.sessions = 0


class FakeSession:
    """What ``ours_session`` gives: entering it is the launch (no window); a persistent launch gives its default context, the browser that owns it is ``.browser``."""

    def __init__(self, engine: Engine, persistent: bool) -> None:
        self.engine = engine
        self.persistent = persistent
        self.patched: Optional[Any] = None

    def __enter__(self) -> Any:
        return Owner(self) if self.persistent else Browser(self.engine, self)

    def __exit__(self, *exc: Any) -> None:
        return None

    def _patch_new_context_defaults(self, root: Any) -> None:
        self.patched = root


class Browser:
    def __init__(self, engine: Engine, session: FakeSession) -> None:
        self.engine = engine
        self.session = session

    def new_page(self, **kwargs: Any) -> object:
        self.engine.window = True
        self.engine.events.append("page")
        return object()


class Owner:
    """The default context a persistent launch gives back: it has the browser that makes pages, and no ``new_page`` that has the defaults of the profile."""

    def __init__(self, session: FakeSession) -> None:
        self.browser = Browser(session.engine, session)


class FakeMarionette:
    engine: Engine

    def __init__(self, port: Any, timeout: float = 120.0) -> None:
        pass

    def call(self, command: str, params: Dict[str, Any]) -> Dict[str, Any]:
        engine = FakeMarionette.engine
        if command == "WebDriver:NewSession":
            if not engine.window:
                raise TimeoutError("timed out: no answer to WebDriver:NewSession (the engine has no window)")
            engine.sessions += 1
            engine.events.append("session")
        return {"value": json.dumps({"value": 30})} if command == "WebDriver:ExecuteScript" else {}

    def close(self) -> None:
        pass


def case_of(model: Optional[str]) -> Dict[str, Any]:
    return {"read_prefs": [IDLE_PREF], "profile_model": model, "ca_bundle": None, "seed": 1, "road": "direct"}


@pytest.fixture
def engine(monkeypatch):
    state = Engine()
    FakeMarionette.engine = state
    monkeypatch.setattr(webfont_probe, "_Marionette", FakeMarionette)
    monkeypatch.setattr(webfont_probe, "marionette_active_port", lambda *a, **k: 1)
    monkeypatch.setattr(cells, "cell_environment", lambda case, side: {})
    return state


def use(monkeypatch, state: Engine, persistent: bool) -> List[FakeSession]:
    made: List[FakeSession] = []
    monkeypatch.setattr(cells, "launch_profile", lambda stack, case: object() if persistent else None)

    def session(case: Dict[str, Any], profile: Any, probe: bool = False) -> FakeSession:
        made.append(FakeSession(state, profile is not None))
        return made[-1]

    monkeypatch.setattr(cells, "ours_session", session)
    return made


@pytest.mark.parametrize("persistent", [False, True], ids=["no-profile", "persistent-profile"])
def test_the_prefs_launch_gets_the_answer_of_its_session_because_its_page_is_open(engine, monkeypatch, persistent):
    made = use(monkeypatch, engine, persistent)
    answer = cells.read_ours_prefs(case_of("model" if persistent else None))
    assert engine.events == ["page", "session"], "the page is opened before the session is asked for: %s" % engine.events
    assert answer["errors"] == [] and answer["build_prefs"] == {IDLE_PREF: {"branch": "effective", "value": 30}}, answer
    assert (made[0].patched is not None) == persistent, "a persistent launch makes its page from the browser that owns the context, with the defaults of the profile patched, as open_ours does"


def test_the_same_fake_engine_does_not_answer_when_the_page_is_left_out_the_old_order(engine, monkeypatch):
    use(monkeypatch, engine, False)

    class NoWindow:
        """The old order, as a page that opens no window: the launch had a browser and never asked it for a page."""

        def new_page(self, **kwargs: Any) -> object:
            return object()

    monkeypatch.setattr(cells, "ours_browser", lambda session, entered, profile: NoWindow())
    with pytest.raises(TimeoutError, match="NewSession"):
        cells.read_ours_prefs(case_of(None))
    assert engine.sessions == 0 and engine.events == []
