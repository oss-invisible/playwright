"""tests/geoip_used.py: what the core did about the GeoIP database during a run, for `scripts/ci_lab_geoip.py verify`."""
import json
import sys
import types

import pytest

import geoip_used

pytestmark = pytest.mark.unit


def _fake_core(monkeypatch):
    module = types.ModuleType("invisible_core._geoip_db")
    module.calls = []
    module._resolve_latest_geoip_tag = lambda: module.calls.append("tag") or "2026.11.04"
    module._download_geoip_tag = lambda tag, attempts=1: module.calls.append("download") or "x"
    package = types.ModuleType("invisible_core")
    package._geoip_db = module
    monkeypatch.setitem(sys.modules, "invisible_core", package)
    monkeypatch.setitem(sys.modules, "invisible_core._geoip_db", module)
    return module


def test_the_recorder_counts_the_questions_to_github_and_gives_the_functions_back(tmp_path, monkeypatch):
    core = _fake_core(monkeypatch)
    original = (core._resolve_latest_geoip_tag, core._download_geoip_tag)
    db = tmp_path / "db.mmdb"
    db.write_bytes(b"x")
    monkeypatch.setenv("STEALTHFOX_GEOIP_MMDB", str(db))
    out = tmp_path / "used" / "geoip-used.json"
    recorder = geoip_used.GeoipUsedRecorder(str(out))
    recorder.start()
    core._resolve_latest_geoip_tag()
    core._download_geoip_tag("2026.11.04")
    recorder.pytest_sessionfinish(None, 0)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["asked_github"] == 2 and data["env"] == str(db) and data["exists"] is True and len(data["sha256"]) == 64
    assert core.calls == ["tag", "download"], "the real functions were called through"
    assert (core._resolve_latest_geoip_tag, core._download_geoip_tag) == original, "the functions were given back"


def test_a_run_with_no_variable_is_recorded_as_such(tmp_path, monkeypatch):
    _fake_core(monkeypatch)
    monkeypatch.delenv("STEALTHFOX_GEOIP_MMDB", raising=False)
    out = tmp_path / "geoip-used.json"
    recorder = geoip_used.GeoipUsedRecorder(str(out))
    recorder.start()
    recorder.pytest_sessionfinish(None, 0)
    assert json.loads(out.read_text(encoding="utf-8")) == {"env": "", "exists": False, "sha256": None, "asked_github": 0}


def test_the_conftest_registers_it_only_when_a_file_is_named():
    from pathlib import Path

    text = (Path(__file__).parent / "conftest.py").read_text(encoding="utf-8")
    assert 'os.environ.get("GEOIP_USED_OUT")' in text and "GeoipUsedRecorder" in text


class _Session:
    """What the recorder reads of a pytest session: the config of an xdist worker has `workerinput`, the controller's has none."""

    def __init__(self, worker_id=None, workers=None):
        fields = {"workerinput": {"workerid": worker_id}} if worker_id else {}
        self.config = types.SimpleNamespace(option=types.SimpleNamespace(numprocesses=workers), **fields)


def test_under_xdist_every_worker_keeps_its_own_record_and_the_controller_adds_them_up(tmp_path, monkeypatch):
    core = _fake_core(monkeypatch)
    monkeypatch.delenv("STEALTHFOX_GEOIP_MMDB", raising=False)
    out = tmp_path / "used" / "geoip-used.json"
    for worker_id, questions in (("gw0", 0), ("gw1", 1), ("gw2", 0), ("gw3", 2)):
        worker = geoip_used.GeoipUsedRecorder(str(out))
        worker.start()
        for _ in range(questions):
            core._resolve_latest_geoip_tag()
        worker.pytest_sessionfinish(_Session(worker_id), 0)
        assert not out.exists(), "a worker writes the file of its own, never the record of the run"
    controller = geoip_used.GeoipUsedRecorder(str(out))
    controller.start()
    controller.pytest_sessionfinish(_Session(), 0)
    assert json.loads(out.read_text(encoding="utf-8"))["asked_github"] == 3, "the controller asked nothing; the three questions are the workers'"


def test_the_controller_that_asked_nothing_does_not_hide_a_question_of_a_worker(tmp_path, monkeypatch):
    core = _fake_core(monkeypatch)
    monkeypatch.delenv("STEALTHFOX_GEOIP_MMDB", raising=False)
    out = tmp_path / "geoip-used.json"
    worker = geoip_used.GeoipUsedRecorder(str(out))
    worker.start()
    core._download_geoip_tag("2026.11.04")
    worker.pytest_sessionfinish(_Session("gw2"), 0)
    controller = geoip_used.GeoipUsedRecorder(str(out))
    controller.start()
    controller.pytest_sessionfinish(_Session(), 0)
    assert json.loads(out.read_text(encoding="utf-8"))["asked_github"] == 1


def test_a_worker_that_left_no_record_is_named_and_a_record_of_an_earlier_run_does_not_stand_in_for_it(tmp_path, monkeypatch):
    _fake_core(monkeypatch)
    monkeypatch.delenv("STEALTHFOX_GEOIP_MMDB", raising=False)
    out = tmp_path / "geoip-used.json"
    for worker_id in ("gw0", "gw1", "gw2"):
        worker = geoip_used.GeoipUsedRecorder(str(out))
        worker.start()
        worker.pytest_sessionfinish(_Session(worker_id), 0)
    controller = geoip_used.GeoipUsedRecorder(str(out))
    controller.start()
    controller.pytest_sessionfinish(_Session(workers=4), 0)
    assert json.loads(out.read_text(encoding="utf-8"))["missing_workers"] == ["gw3"]
    assert not list(tmp_path.glob("geoip-used.json.gw*")), "the records of the workers are read once"
    again = geoip_used.GeoipUsedRecorder(str(out))
    again.start()
    again.pytest_sessionfinish(_Session(workers=4), 0)
    assert json.loads(out.read_text(encoding="utf-8"))["missing_workers"] == ["gw0", "gw1", "gw2", "gw3"], "the second run does not inherit the first one's workers"
