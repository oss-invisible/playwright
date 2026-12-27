"""The retail browser that comes back (``_dualstack_nimbus.py``, ``_dualstack_cells.prepare_nimbus_model``, ``RetailSession.quit``): a model profile that a first launch made, and a copy of it for each launch that is measured.

Without a browser: the copy leaves the lock of the process that ran in the profile and the port of its Marionette behind, the preferences of the first launch do not stay in the model, the enrollments are read
from the two stores Nimbus writes, a session ends by ``Marionette:Quit``, and ``prepare_nimbus_model`` (with a session that is a stand-in) waits for the pref of the end of the update before it ends the browser,
copies its profile, and refuses a model that enrolled nothing.
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_cells as cells  # noqa: E402
import _dualstack_nimbus as nimbus  # noqa: E402
import _retail_reference as retail  # noqa: E402
from invisible_core.prefs.network import ROLLOUTS  # noqa: E402
from _module_time import own_time

pytestmark = pytest.mark.unit

REAL_SESSION = cells.CellRetailSession
PREFS_JS = (
    '// Mozilla User Preferences\n'
    'user_pref("app.update.lastUpdateTime.rs-experiment-loader-timer", 1797400000);\n'
    'user_pref("layout.css.devPixelsPerPx", "1");\n'
    'user_pref("network.trr.mode", 3);\n'
    'user_pref("network.http.happy_eyeballs_enabled", true);\n'
    'user_pref("marionette.port", 0);\n'
)


def make_profile(folder: Path, slugs_json: Optional[Dict[str, bool]] = None, slugs_db: Optional[Dict[str, bool]] = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "prefs.js").write_text(PREFS_JS, encoding="utf-8", newline="")
    (folder / "places.sqlite").write_bytes(b"not a store of nimbus")
    (folder / "sub").mkdir(exist_ok=True)
    (folder / "sub" / "data.bin").write_bytes(b"\x00\x01")
    for name in ("parent.lock", "lock", ".parentlock", "MarionetteActivePort"):
        (folder / name).write_text("12345", encoding="utf-8")
    (folder / "sub" / "lock").write_text("nested", encoding="utf-8")
    if slugs_json is not None:
        (folder / nimbus.STORE_FILE).write_text(json.dumps({slug: {"slug": slug, "active": active} for slug, active in slugs_json.items()}), encoding="utf-8")
    if slugs_db is not None:
        connection = sqlite3.connect(str(folder / "0a1b2c3d.sqlite"))
        connection.execute("CREATE TABLE NimbusEnrollments (slug TEXT PRIMARY KEY, branchSlug TEXT, active INTEGER, unenrollReason TEXT)")
        connection.executemany("INSERT INTO NimbusEnrollments VALUES (?, 'control', ?, NULL)", [(slug, int(active)) for slug, active in slugs_db.items()])
        connection.commit()
        connection.close()
    return folder


# ---------------------------------------------------------------------------------------------------------------------------------------------- the copy

def test_the_copy_of_the_model_has_its_files_and_none_of_the_process_that_ran_in_it(tmp_path: Path) -> None:
    model = make_profile(tmp_path / "model")
    copy = nimbus.copy_profile_model(model, tmp_path / "launch")
    assert (copy / "prefs.js").read_text(encoding="utf-8") == PREFS_JS and (copy / "sub" / "data.bin").read_bytes() == b"\x00\x01"
    found = sorted(p.relative_to(copy).as_posix() for p in copy.rglob("*") if p.name in nimbus.PROFILE_RUNTIME_FILES)
    assert found == [], "the copy carries what belongs to the process that ran in the model: %s" % found
    assert (model / "parent.lock").exists(), "the model itself is not touched"


def test_the_copy_goes_into_a_folder_that_exists_and_replaces_its_files(tmp_path: Path) -> None:
    model = make_profile(tmp_path / "model")
    target = tmp_path / "launch"
    target.mkdir()
    (target / "prefs.js").write_text("old", encoding="utf-8")
    nimbus.copy_profile_model(model, target)
    assert (target / "prefs.js").read_text(encoding="utf-8") == PREFS_JS


def test_a_model_that_is_not_there_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        nimbus.copy_profile_model(tmp_path / "nothing", tmp_path / "launch")


# ---------------------------------------------------------------------------------------------------------------------------------------------- the preferences

def test_the_preferences_of_the_first_launch_are_taken_out_and_what_the_browser_wrote_stays(tmp_path: Path) -> None:
    path = tmp_path / "prefs.js"
    path.write_text(PREFS_JS, encoding="utf-8", newline="")
    removed = nimbus.strip_prefs(path, ["network.trr.mode", "layout.css.devPixelsPerPx", "marionette.port", "not.there"])
    assert removed == ["layout.css.devPixelsPerPx", "marionette.port", "network.trr.mode"]
    assert path.read_text(encoding="utf-8") == (
        '// Mozilla User Preferences\n'
        'user_pref("app.update.lastUpdateTime.rs-experiment-loader-timer", 1797400000);\n'
        'user_pref("network.http.happy_eyeballs_enabled", true);\n')


# ---------------------------------------------------------------------------------------------------------------------------------------------- the enrollments

def test_the_enrollments_are_read_from_the_two_stores_and_an_ended_one_is_not_active(tmp_path: Path) -> None:
    profile = make_profile(tmp_path / "p", {"b-rollout": True, "a-rollout": True, "gone": False}, {"a-rollout": True, "b-rollout": True, "gone": False})
    slugs = nimbus.read_enrolled_slugs(profile)
    assert slugs == {"json": ["a-rollout", "b-rollout"], "sqlite": ["a-rollout", "b-rollout"]}
    assert nimbus.enrolment_problems(slugs) == []


def test_a_profile_with_no_store_has_no_enrollment_and_the_model_is_refused(tmp_path: Path) -> None:
    slugs = nimbus.read_enrolled_slugs(make_profile(tmp_path / "p"))
    assert slugs == {"json": [], "sqlite": []}
    assert nimbus.enrolment_problems(slugs) == ["the model profile holds no active enrollment: Nimbus enrolled nothing from the lab's record"]


def test_two_stores_that_disagree_are_a_browser_that_was_not_closed_cleanly(tmp_path: Path) -> None:
    slugs = nimbus.read_enrolled_slugs(make_profile(tmp_path / "p", {"a": True, "b": True}, {"a": True}))
    found = nimbus.enrolment_problems(slugs)
    assert len(found) == 1 and "disagree" in found[0] and "only in ExperimentStoreData.json: b" in found[0], found


def test_a_profile_of_firefox_162_has_the_table_alone_and_is_read_from_it(tmp_path: Path) -> None:
    slugs = nimbus.read_enrolled_slugs(make_profile(tmp_path / "p", None, {"b-rollout": True, "a-rollout": True, "gone": False}))
    assert slugs == {"sqlite": ["a-rollout", "b-rollout"]}
    assert nimbus.enrolment_problems(slugs) == []


def test_a_table_with_no_active_enrollment_is_a_model_that_is_refused(tmp_path: Path) -> None:
    slugs = nimbus.read_enrolled_slugs(make_profile(tmp_path / "p", None, {"gone": False}))
    assert slugs == {"sqlite": []}
    assert nimbus.enrolment_problems(slugs) == ["the model profile holds no active enrollment: Nimbus enrolled nothing from the lab's record"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the end of a session

class _Marionette:
    def __init__(self, fail: Optional[BaseException] = None) -> None:
        self.calls: List[Any] = []
        self.fail = fail

    def call(self, name: str, params: Optional[dict] = None) -> Any:
        self.calls.append((name, params))
        if self.fail is not None:
            raise self.fail
        return {"cause": "shutdown"}


class _Process:
    def __init__(self, code: int = 0, hangs: bool = False) -> None:
        self.code, self.hangs, self.waited = code, hangs, []

    def wait(self, seconds: float) -> int:
        self.waited.append(seconds)
        if self.hangs:
            raise subprocess.TimeoutExpired("firefox", seconds)
        return self.code


def _session(marionette: _Marionette, process: _Process) -> retail.RetailSession:
    session = retail.RetailSession("firefox", 1.0)
    session._marionette, session._process = marionette, process     # type: ignore[assignment]
    return session


def test_a_session_ends_by_a_quit_that_asks_the_browser_and_waits_for_its_exit() -> None:
    marionette, process = _Marionette(), _Process(0)
    assert _session(marionette, process).quit(12.0) == 0
    assert marionette.calls == [("Marionette:Quit", {"flags": ["eAttemptQuit"]})] and process.waited == [12.0]


def test_a_connection_closed_by_the_quit_is_the_browser_going_and_a_browser_that_stays_is_an_error() -> None:
    assert _session(_Marionette(fail=OSError("closed")), _Process(0)).quit() == 0
    with pytest.raises(RuntimeError, match="did not end in 5 s"):
        _session(_Marionette(), _Process(hangs=True)).quit(5.0)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the model

def _trust(tmp_path: Path) -> Path:
    """The directory of the files that make a profile trust the CA of the lab (what ``prepare_trust_model`` makes)."""
    folder = tmp_path / "trust-model"
    folder.mkdir(exist_ok=True)
    return folder


class _FakeSession:
    """A stand-in for ``CellRetailSession``: a profile on disk like the one a browser that ran leaves, a chrome that answers the pref of the end of the update after ``updated_after`` looks, and the record of what was done."""

    instances: List["_FakeSession"] = []
    updated_after = 2
    enrolled: Optional[Dict[str, bool]] = {"a-rollout": True}
    root = Path(".")

    def __init__(self, executable: str, prefs: Dict[str, Any], capabilities: Dict[str, Any], trusted_ca: Optional[str] = None, trust_model: Optional[Path] = None,
                 profile_model: Optional[Path] = None, environment: Optional[Dict[str, str]] = None) -> None:
        self.executable, self.prefs, self.environment = executable, dict(prefs), dict(environment or {})
        self.trust_model = trust_model
        self.events: List[str] = []
        self.looks = 0
        self._real = REAL_SESSION(executable, prefs, capabilities)
        self._profile = _FakeSession.root / "browser-profile"
        make_profile(self._profile, _FakeSession.enrolled, _FakeSession.enrolled)
        _FakeSession.instances.append(self)

    def profile_prefs(self) -> Dict[str, Any]:
        return self._real.profile_prefs()

    def __enter__(self) -> "_FakeSession":
        self.events.append("started")
        return self

    def __exit__(self, *exc: Any) -> None:
        self.events.append("closed")

    @property
    def profile_directory(self) -> Path:
        return self._profile

    def call(self, context: str, command: str, params: Dict[str, Any]) -> Dict[str, Any]:
        assert (context, command) == ("chrome", "WebDriver:ExecuteScript") and params["args"] == [nimbus.UPDATE_DONE_PREF]
        self.looks += 1
        assert params["script"] == "return Services.prefs.getBoolPref(arguments[0], false);", "the end of the update is the bool of the loader, not the time of its timer"
        return {"value": self.looks > _FakeSession.updated_after}

    def quit(self) -> int:
        self.events.append("quit")
        return 0


@pytest.fixture
def fake_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> type:
    _FakeSession.instances = []
    _FakeSession.updated_after, _FakeSession.enrolled = 2, {"a-rollout": True}
    _FakeSession.root = tmp_path
    monkeypatch.setattr(cells, "CellRetailSession", _FakeSession)
    own_time(monkeypatch, cells, sleep=lambda seconds: None)
    return _FakeSession


def test_the_model_is_made_after_the_update_ended_and_the_browser_was_ended(tmp_path: Path, fake_session: type) -> None:
    slugs = cells.prepare_nimbus_model("firefox", tmp_path / "model", _trust(tmp_path))
    session = fake_session.instances[0]
    assert slugs == {"json": ["a-rollout"], "sqlite": ["a-rollout"]}
    assert session.looks == 3, "it looked until the pref was set, and no longer"
    assert session.events == ["started", "quit", "closed"]
    assert session.prefs == {} and session.environment == {}, "no pref and no variable names another server of Remote Settings: with one, Utils.LOAD_DUMPS is false and the browser is not the retail one"
    assert session.trust_model == _trust(tmp_path)
    assert "network.captive-portal-service.enabled" not in session.prefs and session.profile_prefs()["remote.prefs.recommended"] is False      # the defaults of a user's Firefox, as Marionette applies none of its own
    model = tmp_path / "model"
    assert (model / nimbus.STORE_FILE).is_file() and not any(p.name in nimbus.PROFILE_RUNTIME_FILES for p in model.rglob("*"))
    text = (model / "prefs.js").read_text(encoding="utf-8")
    assert "services.settings.server" not in text and "layout.css.devPixelsPerPx" not in text and "marionette.port" not in text
    assert "happy_eyeballs_enabled" in text and "rs-experiment-loader-timer" in text


def test_the_session_that_makes_the_model_leaves_the_prefs_of_the_rollouts_to_its_enrolment(tmp_path: Path, fake_session: type) -> None:
    rollouts = {rollout.pref for rollout in ROLLOUTS}
    cells.prepare_nimbus_model("firefox", tmp_path / "model", _trust(tmp_path))
    left = fake_session.instances[0].left_to_the_enrolment
    assert rollouts and set(left) == rollouts
    session = REAL_SESSION("firefox", {}, {})
    assert rollouts <= set(session.profile_prefs()), "a retail session of the lab declares them"
    session.left_to_the_enrolment = left
    assert not rollouts & set(session.profile_prefs()), "the one that makes the model does not: its user.js has none, the enrolment gives the value"


def test_the_model_needs_the_profile_files_that_trust_the_ca_of_the_lab(tmp_path: Path, fake_session: type) -> None:
    with pytest.raises(ValueError, match="trust the CA of the lab"):
        cells.prepare_nimbus_model("firefox", tmp_path / "model", tmp_path / "not-there")
    assert fake_session.instances == []


def test_an_update_that_never_ends_is_an_error_that_names_the_mozilla_of_the_lab(tmp_path: Path, fake_session: type) -> None:
    fake_session.updated_after = 10 ** 9
    with pytest.raises(RuntimeError, match="did not end its first update") as failure:
        cells.prepare_nimbus_model("firefox", tmp_path / "model", _trust(tmp_path), seconds=0.05)
    assert "Mozilla of the lab" in str(failure.value) and not (tmp_path / "model").exists()


def test_no_pref_and_no_variable_of_the_lab_names_a_server_of_remote_settings() -> None:
    """With an override of ``services.settings.server`` ``Utils.LOAD_DUMPS`` is false (services/settings/Utils.sys.mjs:151-155): the browser would not load the dumps a retail one loads."""
    assert not hasattr(nimbus, "SERVER_PREF") and not hasattr(nimbus, "SERVER_OVERRIDE_VARIABLE")
    prefs = cells.CellRetailSession("firefox", {}, {}).profile_prefs()
    assert "services.settings.server" not in prefs and not cells.CellRetailSession("firefox", {}, {}).environment


def test_a_model_that_enrolled_nothing_is_refused(tmp_path: Path, fake_session: type) -> None:
    fake_session.enrolled = None
    with pytest.raises(RuntimeError, match="no active enrollment"):
        cells.prepare_nimbus_model("firefox", tmp_path / "model", _trust(tmp_path))


def test_the_session_copies_the_model_before_the_prefs_of_the_launch_and_adds_what_it_is_given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    model = make_profile(tmp_path / "model", {"a": True}, {"a": True})
    session = cells.CellRetailSession("firefox", {"x.y": 1}, {}, profile_model=model, environment={"SOME_VARIABLE": "1"})
    assert session.profile_model == model and session.environment == {"SOME_VARIABLE": "1"}
    prefs = session.profile_prefs()
    assert prefs["x.y"] == 1 and prefs["layout.css.devPixelsPerPx"] == "1.0" and prefs["marionette.port"] == 0


def test_the_model_of_retail_reports_how_long_it_waited(tmp_path: Path, fake_session: type) -> None:
    found: Dict[str, Any] = {}
    cells.prepare_nimbus_model("firefox", tmp_path / "model", _trust(tmp_path), diagnostics=found)
    assert isinstance(found["wait_ended_after_s"], float) and found["wait_ended_after_s"] >= 0


def test_the_model_of_retail_reports_how_long_it_waited_when_the_update_never_ends(tmp_path: Path, fake_session: type) -> None:
    fake_session.updated_after = 10 ** 9
    found: Dict[str, Any] = {}
    with pytest.raises(RuntimeError, match="did not end its first update"):
        cells.prepare_nimbus_model("firefox", tmp_path / "model", _trust(tmp_path), seconds=0.05, diagnostics=found)
    assert found["wait_ended_after_s"] >= 0
