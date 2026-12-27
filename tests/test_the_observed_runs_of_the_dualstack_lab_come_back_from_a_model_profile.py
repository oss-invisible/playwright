"""The runs that ``he.control`` judges are browsers that COME BACK, for both browsers (``_dualstack_cells.py model``, ``test_dualstack_matrix_e2e.run_matrix``): launch 1 enrols from the record the lab pins and quits cleanly (the MODEL),
launch 2 is the measured run, on a copy of it.

THE KNOWN-BAD INPUT. The lab answers Mozilla's two production names of Remote Settings itself, and the rollout ``happy-eyeballs-release-rollout`` (``network.http.happy_eyeballs_enabled``) enrols every release browser. On a NEW
profile the rollout arrives seconds after the start and races the first page: the browser that is judged would read Happy Eyeballs as off on its first connection and as on later, by the pace of the machine.

Without a browser and without the lab (stand-in sessions, a stand-in child process, a store written by hand in the shape of a real one):

* the rollout pref is read from the store of the model (``branch.features[featureId].value[variable]``), and a model with no active enrollment that sets it is refused, for both sides;
* only the runs ``matrix.observed_by_the_control`` names get ``profile_model``; one model per side per part, made before the references, only where the part has an observed run, as a child process behind ``world.prefix``;
* a model that was not made is a line of the controls, and the observed runs of its side are not launched but are failed records;
* retail launch 2: no ``trusted_ca``, no ``trust_model``, the tab comes back once the browser has the rollout pref (the event, never a pause), and a script timeout is a failed launch that names the pref; without a model the
  run is what it was (the trust model);
* ours launch 2: a copy of the model instead of the trusting profile, the same seed; ours's model waits for the ``prefs.js`` of the profile to hold the update pref above 0 (not at 0, which Firefox writes first: the state retail waits for), closes before it copies, and refuses an update that never ends;
* the ``timeline`` is in the record and in the report next to the cell.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import tarfile
import time
import types
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_cells as cells  # noqa: E402
import _dualstack_heorder as heorder  # noqa: E402
import _dualstack_nimbus as nimbus  # noqa: E402
from _module_time import own_time


def _matrix() -> Any:
    """The matrix, imported when a test asks for it, for the reason of ``_e2e``."""
    import _dualstack_matrix

    return _dualstack_matrix


def _e2e() -> Any:
    """The matrix e2e, imported when a test asks for it: it reads names of the cells that a code before them does not have, and that code has to fail a test, not the collection."""
    import test_dualstack_matrix_e2e

    return test_dualstack_matrix_e2e

pytestmark = pytest.mark.unit

PREF = heorder.ENABLED_PREF
PREFS_JS_DONE = 'user_pref("%s", true);\nuser_pref("%s", true);\n' % (nimbus.UPDATE_DONE_PREF, PREF)
#: The file at the tick that starts the update: the timer has its time (UpdateTimerManager.sys.mjs:289-294) and the update is not over.
PREFS_JS_TICKED = 'user_pref("app.update.lastUpdateTime.rs-experiment-loader-timer", 1797400000);\n'
#: A real entry of the store, as Nimbus writes it for the rollout of Happy Eyeballs.
HE_ENROLLMENT = {"slug": "happy-eyeballs-release-rollout", "active": True, "isRollout": True,
                 "prefs": [{"name": PREF, "branch": "default", "featureId": "networkingConnections", "variable": "happyEyeballsEnabled", "originalValue": False}],
                 "branch": {"slug": "control", "features": [{"featureId": "networkingConnections", "value": {"happyEyeballsEnabled": True}}]}}


def store(folder: Path, enrollments: Dict[str, Any]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / nimbus.STORE_FILE).write_text(json.dumps(enrollments), encoding="utf-8")
    return folder


def database(folder: Path, slugs: List[str]) -> None:
    connection = sqlite3.connect(str(folder / "0a1b2c3d.sqlite"))
    connection.execute("CREATE TABLE NimbusEnrollments (slug TEXT PRIMARY KEY, branchSlug TEXT, active INTEGER, unenrollReason TEXT)")
    connection.executemany("INSERT INTO NimbusEnrollments VALUES (?, 'control', 1, NULL)", [(slug,) for slug in slugs])
    connection.commit()
    connection.close()


# ---------------------------------------------------------------------------------------------------------------------------------------------- the rollout pref of a model

def test_the_rollout_pref_is_read_from_the_active_enrollment_of_the_store(tmp_path: Path) -> None:
    model = store(tmp_path / "model", {"happy-eyeballs-release-rollout": HE_ENROLLMENT, "unrelated": {"slug": "unrelated", "active": True, "prefs": [], "branch": {"features": []}}})
    assert nimbus.enrolled_pref(model, PREF) == (PREF, "default", True)


def test_an_enrollment_that_ended_does_not_set_the_pref(tmp_path: Path) -> None:
    model = store(tmp_path / "model", {"happy-eyeballs-release-rollout": dict(HE_ENROLLMENT, active=False)})
    with pytest.raises(RuntimeError, match="no active enrollment that sets %s" % PREF):
        nimbus.enrolled_pref(model, PREF)


def test_a_model_with_no_store_or_no_enrollment_of_the_pref_is_refused(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="no %s" % nimbus.STORE_FILE):
        nimbus.enrolled_pref(tmp_path / "nothing", PREF)
    with pytest.raises(RuntimeError, match="no active enrollment that sets"):
        nimbus.enrolled_pref(store(tmp_path / "other", {"x": {"slug": "x", "active": True, "prefs": [{"name": "some.other.pref", "branch": "user", "featureId": "f", "variable": "v"}],
                                                       "branch": {"features": [{"featureId": "f", "value": {"v": 1}}]}}}), PREF)


def test_an_entry_that_does_not_say_its_value_and_two_that_disagree_are_refused(tmp_path: Path) -> None:
    broken = dict(HE_ENROLLMENT, branch={"slug": "control", "features": [{"featureId": "another", "value": {"happyEyeballsEnabled": True}}]})
    with pytest.raises(RuntimeError, match="does not say the value"):
        nimbus.enrolled_pref(store(tmp_path / "a", {"happy-eyeballs-release-rollout": broken}), PREF)
    off = dict(HE_ENROLLMENT, slug="b", branch={"slug": "control", "features": [{"featureId": "networkingConnections", "value": {"happyEyeballsEnabled": False}}]})
    with pytest.raises(RuntimeError, match="different values"):
        nimbus.enrolled_pref(store(tmp_path / "b", {"happy-eyeballs-release-rollout": HE_ENROLLMENT, "b": off}), PREF)


def test_the_prefs_of_a_file_are_read_by_name_and_a_file_that_is_not_readable_yet_is_not_yet(tmp_path: Path) -> None:
    path = tmp_path / "prefs.js"
    assert nimbus.pref_in_prefs_js(path, nimbus.UPDATE_DONE_PREF) is False, "no file: not yet"
    path.write_text('// Mozilla User Preferences\nuser_pref("a.b", 1);\nuser_pref("a.b", 2);\nuser_pref("c\\"d", "x");\n', encoding="utf-8")
    assert nimbus.user_pref_names(path) == ["a.b", 'c"d'] and nimbus.pref_in_prefs_js(path, "a.b") and not nimbus.pref_in_prefs_js(path, nimbus.UPDATE_DONE_PREF)
    path.write_bytes(b'user_pref("\xff\xfe", 1);\n')
    assert nimbus.pref_in_prefs_js(path, "a.b") is False, "a file cut in the middle of a character is not yet"
    with pytest.raises(RuntimeError, match="cannot be read"):
        nimbus.user_pref_names(tmp_path / "user.js")


def test_the_value_of_a_pref_of_prefs_js_is_read_and_not_only_its_name(tmp_path: Path) -> None:
    path = tmp_path / "prefs.js"
    assert nimbus.pref_value_in_prefs_js(path, "a.b") is None, "no file: no value"
    path.write_text('user_pref("a.b", 1);\nuser_pref("a.b", 1797400000);\nuser_pref("c.d", true);\nuser_pref("e\\"f", "text, with a comma");\nuser_pref("g.h", not-json);\n', encoding="utf-8")
    assert nimbus.pref_value_in_prefs_js(path, "a.b") == 1797400000, "the last line of the name is the value"
    assert nimbus.pref_value_in_prefs_js(path, "c.d") is True and nimbus.pref_value_in_prefs_js(path, 'e"f') == "text, with a comma"
    assert nimbus.pref_value_in_prefs_js(path, "g.h") == "not-json" and nimbus.pref_value_in_prefs_js(path, "absent") is None
    path.write_bytes(b'user_pref("\xff\xfe", 1);\n')
    assert nimbus.pref_value_in_prefs_js(path, "a.b") is None, "a file that cannot be read now has no value yet"


def test_the_enrollments_of_a_store_are_listed_active_or_not_with_what_they_set(tmp_path: Path) -> None:
    ended = dict(HE_ENROLLMENT, slug="ended-experiment", active=False, isRollout=False, branch={"slug": "treatment", "features": [{"featureId": "one", "value": {}}, {"featureId": "two", "value": {}}]}, prefs=[])
    model = store(tmp_path / "model", {"happy-eyeballs-release-rollout": HE_ENROLLMENT, "ended-experiment": ended, "broken": "not an object"})
    report = nimbus.enrollment_report(model)
    assert [entry["slug"] for entry in report] == ["broken", "ended-experiment", "happy-eyeballs-release-rollout"]
    assert report[0] == {"slug": "broken", "error": "the entry is not an object"}
    assert report[1] == {"slug": "ended-experiment", "active": False, "isRollout": False, "branch_slug": "treatment", "feature_ids": ["one", "two"], "prefs": []}
    assert report[2] == {"slug": "happy-eyeballs-release-rollout", "active": True, "isRollout": True, "branch_slug": "control", "feature_ids": ["networkingConnections"],
                         "prefs": [{"name": PREF, "branch": "default", "featureId": "networkingConnections", "variable": "happyEyeballsEnabled"}]}, "the prefs are as Nimbus wrote them, without the original value"


def table(folder: Path, enrollments: Dict[str, Any]) -> Path:
    """The ``NimbusEnrollments`` table Firefox 162 writes, with no ``ExperimentStoreData.json``: ``recipe`` holds the branches, ``setPrefs`` the prefs of an active enrollment (``Enrollments.sys.mjs``)."""
    folder.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(folder / "0a1b2c3d.sqlite"))
    connection.execute("CREATE TABLE NimbusEnrollments (slug TEXT, branchSlug TEXT, recipe JSONB, active INTEGER, setPrefs JSONB)")
    for slug, entry in enrollments.items():
        recipe = {"slug": slug, "isRollout": entry["isRollout"], "branches": [{"slug": "other", "features": []}, entry["branch"]]}
        set_prefs = json.dumps(entry["prefs"]) if entry["active"] else None
        connection.execute("INSERT INTO NimbusEnrollments VALUES (?, ?, ?, ?, ?)", (slug, entry["branch"]["slug"], json.dumps(recipe), int(entry["active"]), set_prefs))
    connection.commit()
    connection.close()
    return folder


def test_the_table_alone_gives_the_rollout_pref_and_the_report_of_the_file(tmp_path: Path) -> None:
    enrollments = {"happy-eyeballs-release-rollout": HE_ENROLLMENT}
    model = table(tmp_path / "model", enrollments)
    assert not (model / nimbus.STORE_FILE).exists()
    assert nimbus.enrolled_pref(model, PREF) == (PREF, "default", True)
    assert nimbus.enrollment_report(model) == nimbus.enrollment_report(store(tmp_path / "as-a-file", enrollments))


def test_an_ended_enrollment_of_the_table_does_not_set_the_pref(tmp_path: Path) -> None:
    model = table(tmp_path / "model", {"happy-eyeballs-release-rollout": dict(HE_ENROLLMENT, active=False)})
    with pytest.raises(RuntimeError, match="no active enrollment that sets %s" % PREF):
        nimbus.enrolled_pref(model, PREF)


def test_a_store_that_is_not_there_or_not_readable_is_a_report_and_never_an_exception(tmp_path: Path) -> None:
    assert nimbus.enrollment_report(tmp_path / "nothing") == []
    folder = tmp_path / "cut"
    folder.mkdir()
    (folder / nimbus.STORE_FILE).write_text('{"a": ', encoding="utf-8")
    report = nimbus.enrollment_report(folder)
    assert len(report) == 1 and nimbus.STORE_FILE in report[0]["error"], report
    (folder / nimbus.STORE_FILE).write_text("[1]", encoding="utf-8")
    assert "not an object of enrollments" in nimbus.enrollment_report(folder)[0]["error"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the part: who comes back, and the models before the references

def _world(tmp_path: Path, prefix: Any = None) -> Any:
    log = tmp_path / "services.jsonl"
    log.write_text("", encoding="utf-8")
    ports = _matrix().Ports(site=1, hint=2, stun=3, echo=4, proxies={r.name: ("127.0.0.1", 9) for r in _matrix().all_roads()})
    return _e2e().World(platform="linux", work=tmp_path / "work", ports=ports, ca_bundle=tmp_path / "ca.pem", geoip=tmp_path / "geoip.mmdb", prefix=prefix or (lambda net: ["ns:" + net]), services_log=log, proxy_logs=[],
                     trap_log=None, description={})


def _parts() -> List[Tuple[int, int]]:
    return [(index, 8) for index in range(1, 9)]


def test_the_cells_that_come_back_are_those_the_control_observes_less_the_remote_one() -> None:
    observed = [c for c in _matrix().cells_catalogue() if _matrix().observed_by_the_control(c.executor, c.road, c.workload)]
    assert len(observed) == 11, "the control observes eleven cells of ours"
    coming = [c.id for c in observed if _e2e().returns_cell(c)]
    assert len(coming) == 10 and "remote-cli46" not in coming and {c.side for c in observed if c.id not in coming} == {"ours-remote"}, \
        "ours-remote (launch_server) serves no persistent profile, so it cannot come back from a model: it is not given one"


@pytest.fixture
def stood_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Dict[str, Any]:
    """``make_model`` and ``execute`` replaced by recorders (the order of what they were asked is the subject): no browser, no lab."""
    seen: Dict[str, Any] = {"events": [], "runs": {}, "fail": {}}

    def make(world: _e2e().World, side: str) -> Any:
        seen["events"].append(("model", side))
        if side in seen["fail"]:
            return _e2e().Model(side, problem=seen["fail"][side])
        folder = tmp_path / ("model-" + side)
        return _e2e().Model(side, folder, {"name": PREF, "branch": "default", "value": True})

    def execute(world: _e2e().World, run_id: str, executor: str, side: str, case: Dict[str, Any], net: str, roads: Any, watch: bool, observed: bool = False, held: str = "A", aaaa_first: bool = False, probe_udp: bool = False, probe_relay_of: Any = None, doh_aaaa_first: bool = False, tls_after_ipv6: bool = False, https_after_addresses: bool = False, https_after_answers: Any = (), https_first: bool = False) -> Any:
        seen["events"].append(("run", run_id))
        seen["runs"][run_id] = {"case": case, "side": side, "observed": observed, "net": net}
        return _matrix().RunData(record={"launch": {"ok": True}, "errors": []})

    monkeypatch.setattr(_e2e(), "make_model", make)
    monkeypatch.setattr(_e2e(), "execute", execute)
    monkeypatch.setattr(_matrix(), "read_known", lambda: {"differences": []})      # no declared difference: nothing is read a second time
    return seen


def test_only_the_runs_the_control_observes_get_a_model_and_the_others_are_as_they_were(stood_in: Dict[str, Any], tmp_path: Path) -> None:
    world = _world(tmp_path)
    total = 0
    for part in _parts():
        stood_in["events"].clear()
        stood_in["runs"].clear()
        measured = _e2e().run_matrix(world, part)
        plan = _matrix().part_plan(_matrix().cells_catalogue(), part, "linux")
        for cell in measured.selected:
            run = stood_in["runs"]["ours-" + _e2e()._run_name(cell.id)]
            observed = _matrix().observed_by_the_control(cell.executor, cell.road, cell.workload)
            assert run["observed"] is observed
            assert ("profile_model" in run["case"]) is (observed and cell.side == "ours"), "%s: observed=%s side=%s" % (cell.id, observed, cell.side)
            if "profile_model" in run["case"]:
                assert run["case"]["profile_model"] == str(tmp_path / "model-ours")
                total += 1
        for ref in measured.reference_list:
            run = stood_in["runs"]["retail-" + _e2e()._run_name(ref.id)]
            observed = _matrix().observed_by_the_control(ref.executor, ref.road, ref.workload)
            assert run["observed"] is observed, "the control judges the reference that stays on a new profile too: %s" % ref.id
            assert ("profile_model" in run["case"]) is _e2e().returns_reference(ref), ref.id      # a reference started with -first-startup is observed and does not come back
            if _e2e().returns_reference(ref):
                assert run["case"]["profile_model"] == str(tmp_path / "model-retail")
        sides = [side for kind, side in stood_in["events"] if kind == "model"]
        wants = {"retail": any(_e2e().returns_reference(r) for r in measured.reference_list),
                 "ours": any(_e2e().returns_cell(c) for c in measured.selected)}
        assert sides == [side for side in ("retail", "ours") if wants[side]], "one model per side, only where the part has an observed run of the side (part %s)" % (part,)
        runs_at = [i for i, (kind, _) in enumerate(stood_in["events"]) if kind == "run"]
        models_at = [i for i, (kind, _) in enumerate(stood_in["events"]) if kind == "model"]
        assert not models_at or max(models_at) < min(runs_at), "the models are made before any run, the references included"
        assert measured.model_problems == [] and set(measured.models) == set(sides)
        assert plan.cells == tuple(measured.selected)
    assert total == 10, "the ten cells of ours that come back are all in the parts, once"


def test_a_model_that_was_not_made_is_a_line_of_the_controls_and_its_observed_runs_are_not_launched(stood_in: Dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stood_in["fail"]["ours"] = "Nimbus did not end its first update (app.update.lastUpdateTime.rs-experiment-loader-timer is not in the prefs.js of the profile) in 300 s"
    world = _world(tmp_path)
    part = next(p for p in _parts() if any(_e2e().returns_cell(c) for c in _matrix().part_plan(_matrix().cells_catalogue(), p, "linux").cells))
    measured = _e2e().run_matrix(world, part)
    coming = [c for c in measured.selected if _e2e().returns_cell(c)]
    assert measured.model_problems and len(measured.model_problems) == 1
    line = measured.model_problems[0]
    assert "model profile of ours" in line and "did not end its first update" in line and "no finding about ours" in line, line
    for cell in coming:
        assert "ours-" + _e2e()._run_name(cell.id) not in stood_in["runs"], "%s was launched with no model" % cell.id
        record = measured.ours[cell.id].record
        assert record["launch"]["ok"] is False and "not launched" in record["launch"]["error"]["message"] and "model profile of ours" in record["launch"]["error"]["message"]
        assert "ours-" + _e2e()._run_name(cell.id) in line, "the line names the runs that were not launched"
    others = [c for c in measured.selected if not _e2e().returns_cell(c)]
    assert all("ours-" + _e2e()._run_name(c.id) in stood_in["runs"] for c in others), "a run that does not come back is launched as it was"
    # the line is a line of the controls of the judgement
    for attribute, value in (("zone_reader", lambda mmdb: None), ("judge_cell", lambda *a, **k: None), ("control_problems", lambda *a, **k: []), ("he_control_problems", lambda results: []),
                             ("NAMES_CONTROL_ON", False), ("read_known", lambda: {}), ("main_known", lambda: (None, None)), ("main_unjudged_slots", lambda: ("absent", {})), ("known_problems", lambda *a, **k: []), ("judged_ids", lambda: []),
                             ("judge", lambda *a, **k: types.SimpleNamespace(red=[], rows=[], known=[]))):
        monkeypatch.setattr(_matrix(), attribute, value)
    measured.selected, measured.diagnoses = [], {}
    outcome = _e2e().judge_all(measured)
    assert line in outcome.controls, "the lab error is red in the controls of the part"


def test_the_retail_model_that_was_not_made_leaves_the_observed_references_unlaunched(stood_in: Dict[str, Any], tmp_path: Path) -> None:
    stood_in["fail"]["retail"] = "the retail browser of the model ended with code 1"
    part = next(p for p in _parts() if any(_e2e().returns_reference(r) for r in _matrix().part_plan(_matrix().cells_catalogue(), p, "linux").references))
    measured = _e2e().run_matrix(_world(tmp_path), part)
    for ref in measured.reference_list:
        name = "retail-" + _e2e()._run_name(ref.id)
        if _e2e().returns_reference(ref):
            assert name not in stood_in["runs"] and measured.references[ref.id].record["launch"]["ok"] is False
        else:
            assert name in stood_in["runs"] and "profile_model" not in stood_in["runs"][name]["case"]
    assert len(measured.model_problems) == 1 and "model profile of retail" in measured.model_problems[0]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the model as a child process of the network of cli46

STUB = '''
import json, sys
from pathlib import Path
argv = sys.argv[1:]
args = dict(zip(argv[1::2], argv[2::2]))
Path(args["--case"] + ".argv").write_text(json.dumps(argv), encoding="utf-8")
out = Path(args["--out"])
mode = %r
result = out.parent / (out.name + ".result.json")
sys.stderr.write("the child of the model\\n")
if mode == "ok":
    out.mkdir(parents=True)
    result.write_text(json.dumps({"side": args["--side"], "ok": True, "enrolled": {"json": ["a"], "sqlite": ["a"]}, "rollout_pref": {"name": %r, "branch": "default", "value": True}}), encoding="utf-8")
elif mode == "fail":
    result.write_text(json.dumps({"side": args["--side"], "ok": False, "error": {"class": "RuntimeError", "message": "the model profile holds no active enrollment that sets %s"}}), encoding="utf-8")
    sys.exit(1)
elif mode == "crash":
    sys.exit(3)
else:
    import time
    time.sleep(120)
'''


def _child(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mode: str) -> Path:
    script = tmp_path / "stub_cells.py"
    script.write_text(STUB % (mode, PREF, PREF), encoding="utf-8")
    monkeypatch.setattr(_e2e(), "CELLS_SCRIPT", script)
    return script


def _prefix(tmp_path: Path) -> Any:
    """A prefix like ``ip netns exec <ns>``: it notes the network it was asked for and runs the rest."""
    code = "import subprocess, sys; open(sys.argv[1], 'a').write(sys.argv[2] + '\\n'); sys.exit(subprocess.call(sys.argv[3:]))"
    return lambda net: [sys.executable, "-c", code, str(tmp_path / "nets.txt"), net]


@pytest.mark.parametrize("side", ["retail", "ours"])
def test_the_model_is_made_by_a_child_process_behind_the_prefix_of_the_network_of_cli46(side: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _child(monkeypatch, tmp_path, "ok")
    report = tmp_path / "report"
    monkeypatch.setenv(_matrix().REPORT_VARIABLE, str(report))
    world = _world(tmp_path, _prefix(tmp_path))
    model = _e2e().make_model(world, side)
    assert model.problem == "" and model.directory == world.work / "models" / ("model-" + side) and model.rollout_pref == {"name": PREF, "branch": "default", "value": True}
    assert (tmp_path / "nets.txt").read_text(encoding="utf-8").split() == ["cli46"], "the child ran in the network of cli46, through world.prefix: on Linux the namespace where the production names resolve to the lab"
    argv = json.loads((world.work / "models" / ("model-%s.case.json.argv" % side)).read_text(encoding="utf-8"))
    assert argv[0] == "model" and argv[argv.index("--side") + 1] == side and argv[argv.index("--out") + 1] == str(model.directory)
    assert "the child of the model" in (report / "runs" / ("model-%s.stderr.txt" % side)).read_text(encoding="utf-8"), "its stderr is kept in the folder the workflows upload"
    case = json.loads((world.work / "models" / ("model-%s.case.json" % side)).read_text(encoding="utf-8"))
    assert cells.parse_case(case, side)["prefs"] == {}, "the model is made with no pref of a case, the clocks of Happy Eyeballs included: the command ``model`` refuses a case that has one"


def test_the_case_of_the_model_is_the_reference_cli46_standard_for_retail_and_the_cell_direct_cli46_for_ours(tmp_path: Path) -> None:
    world = _world(tmp_path)
    retail_case, ours_case = _e2e().model_case(world, "retail"), _e2e().model_case(world, "ours")
    reference = _matrix().Reference("cli46", "standard")
    cell = next(c for c in _matrix().cells_catalogue() if c.id == "direct-cli46")
    expected = (_matrix().build_reference_case(reference, world.ports, str(world.ca_bundle)), _matrix().build_case(cell, world.ports, str(world.ca_bundle), str(world.geoip), platform="linux"))
    for made in expected:
        assert made.pop("clock_prefs"), "the run itself has the clocks of Happy Eyeballs, its model does not"
    assert (retail_case, ours_case) == expected and cell.prefs == () and reference.prefs == ()
    assert cells.parse_case(retail_case, "retail")["prefs"] == {} and cells.parse_case(ours_case, "ours")["prefs"] == {}


@pytest.mark.parametrize("mode, words", [("fail", "no active enrollment that sets"), ("crash", "exited 3 and wrote no result: the child of the model")])
def test_a_child_that_made_no_model_is_a_problem_that_says_what_was_missing(mode: str, words: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _child(monkeypatch, tmp_path, mode)
    monkeypatch.setenv(_matrix().REPORT_VARIABLE, str(tmp_path / "report"))
    model = _e2e().make_model(_world(tmp_path, _prefix(tmp_path)), "ours")
    assert model.directory is None and words in model.problem, model.problem


def test_a_child_that_hangs_is_cut_at_the_deadline_and_named(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _child(monkeypatch, tmp_path, "hang")
    monkeypatch.setattr(_e2e(), "CASE_DEADLINE_S", 2.0)
    monkeypatch.setenv(_matrix().REPORT_VARIABLE, str(tmp_path / "report"))
    began = time.monotonic()
    model = _e2e().make_model(_world(tmp_path, _prefix(tmp_path)), "retail")
    assert time.monotonic() - began < 60 and model.directory is None and "did not end in 2 s" in model.problem, model.problem


# ---------------------------------------------------------------------------------------------------------------------------------------------- the model command: both sides refuse a model without the rollout

class FakeOursSession:
    """The wrapper in process as ``prepare_ours_model`` drives it: the context of a persistent launch, a first page that makes the browser write ``prefs.js`` (after ``writes_after`` looks) and a close that writes the
    stores of Nimbus, as the browser does when it quits. ``events`` is what happened, in order. With ``ticked_after`` the file is first written with the time of the update timer and no end of the update (from that look until
    ``writes_after``); ``done`` is the text of the file from ``writes_after`` on (``PREFS_JS_DONE``, the end of the update, unless a case wants another)."""

    def __init__(self, profile: Path, events: List[str], writes_after: int = 2, enrol: Optional[Dict[str, Any]] = None, ticked_after: Optional[int] = None, done: str = PREFS_JS_DONE) -> None:
        self.profile, self.events, self.writes_after, self.enrol = profile, events, writes_after, enrol if enrol is not None else {HE_ENROLLMENT["slug"]: HE_ENROLLMENT}
        self.ticked_after, self.done = ticked_after, done
        self.looks = 0
        events.append("created")

    def __enter__(self) -> "FakeOursSession":
        self.events.append("started")
        self.events.append("files at start: " + ",".join(sorted(p.name for p in self.profile.iterdir())))
        (self.profile / "user.js").write_text('user_pref("network.http.http3.disable_when_third_party_roots_found", false);\nuser_pref("layout.css.devPixelsPerPx", "1");\n', encoding="utf-8")
        return self

    def new_page(self) -> None:
        self.events.append("new_page")

    def sleep(self, seconds: float) -> None:
        self.looks += 1
        other = 'user_pref("network.http.http3.disable_when_third_party_roots_found", false);\n'
        if self.looks >= self.writes_after:
            (self.profile / "prefs.js").write_text(other + self.done, encoding="utf-8")
        elif self.ticked_after is not None and self.looks >= self.ticked_after:
            (self.profile / "prefs.js").write_text(other + PREFS_JS_TICKED, encoding="utf-8")

    def __exit__(self, *exc: Any) -> None:
        self.events.append("closed")
        store(self.profile, self.enrol)
        database(self.profile, sorted(self.enrol))
        (self.profile / "lock").write_text("1", encoding="utf-8")


def _trust(tmp_path: Path) -> Path:
    folder = tmp_path / "trust"
    folder.mkdir(exist_ok=True)
    for name in cells.TRUST_DATABASE_FILES:
        (folder / name).write_bytes(name.encode())
    return folder


@pytest.fixture
def fake_ours(monkeypatch: pytest.MonkeyPatch) -> Dict[str, Any]:
    seen: Dict[str, Any] = {"events": [], "sessions": []}

    def session(case: Dict[str, Any], profile: Optional[Path]) -> FakeOursSession:
        seen["case"], seen["profile"] = case, profile
        made = FakeOursSession(Path(profile), seen["events"], seen.get("writes_after", 2), seen.get("enrol"), seen.get("ticked_after"), seen.get("done", PREFS_JS_DONE))
        seen["sessions"].append(made)
        own_time(monkeypatch, cells, sleep=made.sleep)
        return made

    monkeypatch.setattr(cells, "ours_session", session)
    return seen


def _ours_case() -> Dict[str, Any]:
    return cells.parse_case({"name": "model", "ca_bundle": "ca.pem", "seed": 7}, "ours")


def test_the_model_of_ours_waits_for_the_prefs_js_of_the_profile_closes_before_it_copies_and_strips_what_the_core_wrote(fake_ours: Dict[str, Any], tmp_path: Path) -> None:
    slugs = cells.prepare_ours_model(_ours_case(), tmp_path / "model", _trust(tmp_path))
    session = fake_ours["sessions"][0]
    assert fake_ours["events"] == ["created", "started", "files at start: " + ",".join(sorted(cells.TRUST_DATABASE_FILES)), "new_page", "closed"], "the first page is made, and the session is closed before the profile is copied"
    assert session.looks == 2, "it looked until the pref was in prefs.js, and no longer"
    assert fake_ours["case"]["seed"] == 7, "ours is launched with the seed of the case"
    assert slugs == {"json": [HE_ENROLLMENT["slug"]], "sqlite": [HE_ENROLLMENT["slug"]]}
    model = tmp_path / "model"
    assert (model / nimbus.STORE_FILE).is_file() and not (model / "user.js").exists() and not (model / "lock").exists(), "the stores are in the model, the file of the core and the lock of the process are not"
    text = (model / "prefs.js").read_text(encoding="utf-8")
    assert "http3.disable_when_third_party_roots_found" not in text, "what the core wrote in user.js is taken out of prefs.js"
    assert nimbus.UPDATE_DONE_PREF in text and PREF in text, "what the browser wrote stays"
    assert not fake_ours["profile"].exists(), "the working profile is removed"
    assert nimbus.enrolled_pref(model, PREF) == (PREF, "default", True)


def test_an_update_that_never_ends_is_an_error_for_ours_and_leaves_no_model(fake_ours: Dict[str, Any], tmp_path: Path) -> None:
    fake_ours["writes_after"] = 10 ** 9
    with pytest.raises(RuntimeError, match="did not end its first update") as failure:
        cells.prepare_ours_model(_ours_case(), tmp_path / "model", _trust(tmp_path), seconds=0.05)
    assert "prefs.js" in str(failure.value) and not (tmp_path / "model").exists() and fake_ours["events"][-1] == "closed", "the browser is closed on the way out"


def test_the_model_of_ours_reports_how_long_it_waited_and_the_value_it_waited_for(fake_ours: Dict[str, Any], tmp_path: Path) -> None:
    found: Dict[str, Any] = {}
    cells.prepare_ours_model(_ours_case(), tmp_path / "model", _trust(tmp_path), diagnostics=found)
    assert isinstance(found["wait_ended_after_s"], float) and found["wait_ended_after_s"] >= 0
    assert found["update_done_value_at_end_of_wait"] is True and found["update_done_value_in_model"] is True, "the value of the pref at the end of the wait and in the prefs.js of the model"


def test_the_model_of_ours_does_not_stop_at_the_time_of_the_update_timer_it_waits_for_the_end_of_the_update_as_retail_does(fake_ours: Dict[str, Any], tmp_path: Path) -> None:
    fake_ours["ticked_after"], fake_ours["writes_after"] = 1, 4
    found: Dict[str, Any] = {}
    cells.prepare_ours_model(_ours_case(), tmp_path / "model", _trust(tmp_path), diagnostics=found)
    assert fake_ours["sessions"][0].looks == 4, "the timer had its time from the first look: the wait went on until the update was over"
    assert found["update_done_value_at_end_of_wait"] is True and found["update_done_value_in_model"] is True
    assert nimbus.pref_value_in_prefs_js(tmp_path / "model" / "prefs.js", nimbus.UPDATE_DONE_PREF) is True, "the model holds the end of the update"


@pytest.mark.parametrize("line, seen", [("false", "False"), ("1797400000", "1797400000")], ids=["false", "number"])
def test_a_pref_that_is_not_true_until_the_end_of_the_wait_is_an_error_that_says_the_value_it_saw(line: str, seen: str, fake_ours: Dict[str, Any], tmp_path: Path) -> None:
    fake_ours["writes_after"] = 1
    fake_ours["done"] = 'user_pref("%s", %s);\n' % (nimbus.UPDATE_DONE_PREF, line)
    with pytest.raises(RuntimeError, match="did not end its first update") as failure:
        cells.prepare_ours_model(_ours_case(), tmp_path / "model", _trust(tmp_path), seconds=0.05)
    assert "not true in the prefs.js" in str(failure.value) and "it is %s" % seen in str(failure.value), str(failure.value)
    assert not (tmp_path / "model").exists() and fake_ours["events"][-1] == "closed"


def test_the_diagnostics_of_ours_are_there_when_the_update_never_ends_and_the_wait_is_the_same(fake_ours: Dict[str, Any], tmp_path: Path) -> None:
    fake_ours["writes_after"] = 10 ** 9
    found: Dict[str, Any] = {}
    with pytest.raises(RuntimeError, match="did not end its first update"):
        cells.prepare_ours_model(_ours_case(), tmp_path / "model", _trust(tmp_path), seconds=0.05, diagnostics=found)
    assert found["wait_ended_after_s"] >= 0 and found["update_done_value_at_end_of_wait"] is None and "update_done_value_in_model" not in found, "no prefs.js with the pref when the wait ended: no value"


def test_the_model_of_ours_needs_the_files_that_trust_the_ca_of_the_lab(fake_ours: Dict[str, Any], tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="trust the CA of the lab"):
        cells.prepare_ours_model(_ours_case(), tmp_path / "model", tmp_path / "not-there")
    assert fake_ours["sessions"] == []


def test_a_model_of_ours_that_enrolled_nothing_is_refused(fake_ours: Dict[str, Any], tmp_path: Path) -> None:
    fake_ours["enrol"] = {}
    with pytest.raises(RuntimeError, match="no active enrollment"):
        cells.prepare_ours_model(_ours_case(), tmp_path / "model", _trust(tmp_path))


@pytest.fixture
def stand_in_models(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Dict[str, Any]:
    """``make_model`` of the cells with the three functions that need a browser replaced: each writes the store of the model it is asked for (``seen["enrol"]``)."""
    seen: Dict[str, Any] = {"enrol": {HE_ENROLLMENT["slug"]: HE_ENROLLMENT}, "called": []}

    def trust(executable: str, bundle: str, model: Path) -> Path:
        seen["called"].append("trust")
        return Path(model)

    def retail_model(executable: str, model: Path, trust_model: Path, prefs: Any = None, seconds: float = 0, diagnostics: Any = None) -> Dict[str, List[str]]:
        seen["called"].append("retail")
        store(Path(model), seen["enrol"])
        return {"json": sorted(seen["enrol"]), "sqlite": sorted(seen["enrol"])}

    def ours_model(case: Dict[str, Any], model: Path, trust_model: Path, seconds: float = 0, diagnostics: Any = None) -> Dict[str, List[str]]:
        seen["called"].append("ours")
        store(Path(model), seen["enrol"])
        return {"json": sorted(seen["enrol"]), "sqlite": sorted(seen["enrol"])}

    monkeypatch.setattr(cells, "prepare_trust_model", trust)
    monkeypatch.setattr(cells, "prepare_nimbus_model", retail_model)
    monkeypatch.setattr(cells, "prepare_ours_model", ours_model)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    return seen


@pytest.mark.parametrize("side", ["retail", "ours"])
def test_both_models_are_refused_without_an_active_enrollment_that_sets_happy_eyeballs(side: str, stand_in_models: Dict[str, Any], tmp_path: Path) -> None:
    case = cells.parse_case({"name": "model", "ca_bundle": "ca.pem"}, side)
    made = cells.make_model(side, case, tmp_path / "ok")
    assert made["ok"] and made["rollout_pref"] == {"name": PREF, "branch": "default", "value": True} and stand_in_models["called"] == ["trust", side]
    stand_in_models["enrol"] = {"some-other-rollout": {"slug": "some-other-rollout", "active": True, "prefs": [], "branch": {"features": []}}}
    with pytest.raises(RuntimeError, match="no active enrollment that sets %s" % PREF):
        cells.make_model(side, case, tmp_path / "other")


def test_the_model_command_writes_what_it_made_and_says_so_in_its_exit_code(stand_in_models: Dict[str, Any], tmp_path: Path) -> None:
    case_file = tmp_path / "case.json"
    case_file.write_text(json.dumps({"name": "model", "ca_bundle": "ca.pem"}), encoding="utf-8")
    out = tmp_path / "made" / "model"
    assert cells.main(["model", "--side", "ours", "--case", str(case_file), "--out", str(out)]) == 0
    result = json.loads(cells.model_result_path(out).read_text(encoding="utf-8"))
    assert result["ok"] is True and result["side"] == "ours" and result["rollout_pref"]["name"] == PREF
    stand_in_models["enrol"] = {}
    out = tmp_path / "failed" / "model"
    assert cells.main(["model", "--side", "retail", "--case", str(case_file), "--out", str(out)]) == 1
    failed = json.loads(cells.model_result_path(out).read_text(encoding="utf-8"))
    assert failed["ok"] is False and failed["error"]["class"] == "RuntimeError" and "no active enrollment that sets" in failed["error"]["message"]
    case_file.write_text(json.dumps({"name": "model", "ca_bundle": "ca.pem", "prefs": {"a.b": 1}}), encoding="utf-8")
    assert cells.main(["model", "--side", "ours", "--case", str(case_file), "--out", str(tmp_path / "x" / "model")]) == 2, "a case with a pref is refused: the model is the same for every run"


# ---------------------------------------------------------------------------------------------------------------------------------------------- launch 2, retail

class FakeRetail(cells.CellRetailSession):
    """The retail session as ``open_retail`` drives it: no process; the calls it gets are the record, and the chrome script of the rollout answers as ``answer`` says."""

    made: List["FakeRetail"] = []
    answer: Any = None

    def __enter__(self) -> "FakeRetail":
        self.calls: List[Tuple[str, str, Any]] = []
        FakeRetail.made.append(self)
        return self

    def __exit__(self, *exc: Any) -> None:
        self.calls.append(("closed", "", None))

    def call(self, context: str, command: str, params: Dict[str, Any]) -> Any:
        self.calls.append((context, command, params))
        if command == "WebDriver:ExecuteAsyncScript":
            if isinstance(FakeRetail.answer, BaseException):
                raise FakeRetail.answer
            return {"value": json.dumps(FakeRetail.answer)}
        return {"value": None}


@pytest.fixture
def retail_stand_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    FakeRetail.made, FakeRetail.answer = [], {"at_ms": 1700000002500, "already": False}
    monkeypatch.setattr(cells, "CellRetailSession", FakeRetail)
    monkeypatch.setattr(cells, "prepare_trust_model", lambda executable, bundle, model: pytest.fail("a browser that comes back is given no trust model of its own: the model's database of roots trusts the CA"))
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    return store(tmp_path / "model", {HE_ENROLLMENT["slug"]: HE_ENROLLMENT})


def _retail_case(model: Optional[Path], **fields: Any) -> Dict[str, Any]:
    raw = dict({"name": "unit", "ca_bundle": "ca.pem"}, **fields)
    if model is not None:
        raw["profile_model"] = str(model)
    return cells.parse_case(raw, "retail")


def test_a_retail_run_that_comes_back_starts_on_a_copy_of_the_model_and_imports_nothing(retail_stand_in: Path) -> None:
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", _retail_case(retail_stand_in), record)
    (session,) = FakeRetail.made
    assert record["launch"] == {"ok": True, "error": None, "returned_seconds": record["launch"]["returned_seconds"]}, record["launch"]
    assert session.profile_model == retail_stand_in and session.trusted_ca is None and session.trust_model is None, "the model's own database of roots trusts the CA: no import and no trust model"
    assert record["tls"] == cells.TLS_RETAIL_CA


def test_the_tab_comes_back_once_the_browser_has_the_rollout_pref_and_the_wait_is_an_event_bounded_by_the_script_timeout(retail_stand_in: Path) -> None:
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", _retail_case(retail_stand_in), record)
    (session,) = FakeRetail.made
    commands = [(c[1], c[2]) for c in session.calls if c[1].startswith("WebDriver:")]
    assert commands[0] == ("WebDriver:SetTimeouts", {"script": int(cells.ROLLOUT_RESTORE_SECONDS * 1000)}), "the bound of the wait is the script timeout of Marionette"
    assert commands[1] == ("WebDriver:ExecuteAsyncScript", {"script": cells.ROLLOUT_RESTORED_JS, "args": [PREF, "default", True]}), "name, branch and value come from the store of the model"
    assert commands[2] == ("WebDriver:SetTimeouts", {"script": cells.MARIONETTE_SCRIPT_TIMEOUT_MS}), "the default is put back once the pref is there"
    assert all(c[0] == "chrome" for c in session.calls if c[1].startswith("WebDriver:")), "the script runs in chrome scope"
    js = cells.ROLLOUT_RESTORED_JS
    assert 'getDefaultBranch("")' in js and "Services.prefs.addObserver(name, observer)" in js and "setTimeout" not in js and "sleep" not in js.lower(), "an observer of the pref on the branch of the enrollment, never a pause"
    line = record["timeline"]
    assert line["rollout_pref"] == PREF and line["rollout_pref_already_set_when_read"] is False


def test_a_rollout_pref_that_is_not_restored_is_a_failed_launch_that_names_the_pref(retail_stand_in: Path) -> None:
    FakeRetail.answer = RuntimeError("script timeout: the script did not complete in 120000 ms")
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", _retail_case(retail_stand_in), record)
    assert record["launch"]["ok"] is False and record["visits"] == []
    message = record["launch"]["error"]["message"]
    assert PREF in message and "was not restored" in message and "default branch" in message and "script timeout" in message, message
    assert FakeRetail.made[0].calls[-1][0] == "closed", "the browser is closed"
    assert "timeline" not in record


def test_a_model_without_the_pref_is_a_failed_launch_before_any_browser_starts(retail_stand_in: Path, tmp_path: Path) -> None:
    empty = store(tmp_path / "empty", {})
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", _retail_case(empty), record)
    assert record["launch"]["ok"] is False and "no active enrollment that sets" in record["launch"]["error"]["message"] and FakeRetail.made == []


def test_a_retail_run_with_no_model_is_what_it_was_with_the_trust_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    FakeRetail.made = []
    prepared: List[Any] = []
    monkeypatch.setattr(cells, "CellRetailSession", FakeRetail)
    monkeypatch.setattr(cells, "prepare_trust_model", lambda executable, bundle, model: prepared.append(bundle) or Path(model))
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", _retail_case(None), record)
    (session,) = FakeRetail.made
    assert prepared == ["ca.pem"] and session.trust_model is not None and session.profile_model is None and session.trusted_ca is None
    assert [c for c in session.calls if c[1] == "WebDriver:ExecuteAsyncScript"] == [] and "timeline" not in record, "a run with no model waits for no rollout and has no timeline"


# ---------------------------------------------------------------------------------------------------------------------------------------------- launch 2, ours

def _ours_stand_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, seen: Dict[str, Any]) -> None:
    import invisible_playwright

    class Page:
        pass

    class Browser:
        def new_page(self, **options: Any) -> Page:
            seen["page"] = options
            return Page()

    class Context:
        browser = Browser()

    class Recording:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            seen["args"], seen["kwargs"] = args, kwargs

        def __enter__(self) -> Any:
            profile = Path(seen["kwargs"]["profile_dir"])
            seen["profile"] = profile
            seen["files"] = sorted(p.name for p in profile.iterdir())
            seen["prefs_js"] = (profile / "prefs.js").read_text(encoding="utf-8")
            return Context()

        def _patch_new_context_defaults(self, browser: Any) -> None:
            seen["patched"] = browser

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(invisible_playwright, "InvisiblePlaywright", Recording)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: seen.setdefault("opened", opened))
    monkeypatch.setattr(cells, "trusting_profile", lambda stack, case: pytest.fail("a browser that comes back starts on a copy of its model, not on the trusting profile"))
    monkeypatch.setattr(cells, "prepare_trust_model", lambda *a, **k: pytest.fail("no retail browser prepares a profile for a browser that comes back"))


def test_ours_that_comes_back_starts_on_a_copy_of_its_model_with_the_seed_of_the_case(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    model = store(tmp_path / "model", {HE_ENROLLMENT["slug"]: HE_ENROLLMENT})
    (model / "prefs.js").write_text(PREFS_JS_DONE, encoding="utf-8")
    (model / "cert9.db").write_bytes(b"roots")
    seen: Dict[str, Any] = {}
    _ours_stand_in(monkeypatch, tmp_path, seen)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", cells.parse_case({"name": "unit", "ca_bundle": "ca.pem", "seed": 7, "profile_model": str(model)}, "ours"), record)
    assert record["launch"] == {"ok": True, "error": None, "returned_seconds": record["launch"]["returned_seconds"]}, record["launch"]
    assert seen["args"] == (7,), "the seed of the case is the seed of ours"
    assert sorted(seen["files"]) == sorted(["cert9.db", nimbus.STORE_FILE, "prefs.js"]), "the copy holds the files of the model"
    assert seen["prefs_js"] == PREFS_JS_DONE and seen["profile"] != model, "a copy: the model is not the profile of the run"
    assert not seen["profile"].exists() and (model / "cert9.db").read_bytes() == b"roots", "the copy is removed at the end and the model is as it was"
    assert seen["page"] == {"ignore_https_errors": True}, "it navigates as it did: a page of the browser that owns the profile"
    assert record["tls"] == cells.TLS_OURS_CA
    line = record["timeline"]
    assert line["rollout_pref_seconds"] == "not readable without Marionette" and line["rollout_pref_already_set_when_read"] is None, "ours has no Marionette: nothing is estimated"


def test_ours_remote_is_refused_a_model_it_cannot_come_back_from(tmp_path: Path) -> None:
    with pytest.raises(cells.CaseError, match="launch_server"):
        cells.parse_case({"name": "unit", "profile_model": str(tmp_path)}, "ours-remote")
    with pytest.raises(cells.CaseError, match="profile_model"):
        cells.parse_case({"name": "unit", "profile_model": 3}, "ours")
    assert cells.parse_case({"name": "unit"}, "ours-remote")["profile_model"] is None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the times of a run that came back

def test_the_record_and_the_report_say_when_the_rollout_pref_arrived_and_when_the_first_request_started(monkeypatch: pytest.MonkeyPatch, retail_stand_in: Path) -> None:
    clock = iter([1699999970.0, 1700000000.0, 1700000003.0, 1700000004.25])      # before what the lab does first, the start of the browser, the end of its launch, the start of the first navigation
    monkeypatch.setattr(cells, "WALL", lambda: next(clock))
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: cells.note_navigation(record, cells.WALL()))
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", _retail_case(retail_stand_in), record)
    assert record["timeline"] == {"launch_started": 1700000000.0, "launch_returned_seconds": 3.0, "rollout_pref": PREF, "rollout_pref_seconds": 2.5, "rollout_pref_already_set_when_read": False,
                                  "first_request_seconds": 4.25, "first_request_source": cells.FIRST_REQUEST_SOURCE}, record["timeline"]
    assert "records of the sites carry no time" in cells.FIRST_REQUEST_SOURCE, "the lab's records carry no time, and the report says where the time comes from"


def test_only_the_first_navigation_is_the_first_request_and_a_run_with_no_timeline_has_none() -> None:
    record = {"timeline": {"launch_started": 100.0, "first_request_seconds": cells.UNMEASURED}}
    cells.note_navigation(record, 101.5)
    cells.note_navigation(record, 200.0)
    assert record["timeline"]["first_request_seconds"] == 1.5
    plain: Dict[str, Any] = {}
    cells.note_navigation(plain, 5.0)
    assert plain == {}


def test_the_report_puts_the_timeline_of_both_browsers_next_to_the_cell_and_in_a_table(tmp_path: Path) -> None:
    cell = next(c for c in _matrix().cells_catalogue() if c.id == "direct-cli46")
    ours_line = {"launch_started": 1.0, "launch_returned_seconds": 1.0, "rollout_pref": PREF, "rollout_pref_seconds": cells.ROLLOUT_NOT_READABLE, "rollout_pref_already_set_when_read": None,
                 "first_request_seconds": 2.0, "first_request_source": cells.FIRST_REQUEST_SOURCE}
    retail_line = dict(ours_line, rollout_pref_seconds=0.5, rollout_pref_already_set_when_read=False, first_request_seconds=3.0)
    references = {cell.ref_family.id: _matrix().RunData(record={"timeline": retail_line})}
    found = _e2e().timeline_of(cell, _matrix().RunData(record={"timeline": ours_line}), references)
    assert found == {"ours": ours_line, "retail": retail_line}
    assert _e2e().timeline_of(cell, _matrix().RunData(record={}), {cell.ref_family.id: _matrix().RunData(record={})}) is None, "a cell that did not come back has no timeline"
    table = _e2e().timeline_markdown({"direct-cli46": {"timeline": found}, "other": {"timeline": None}})
    assert "| direct-cli46 | ours | not readable without Marionette | None | 2.0 | %s |" % cells.FIRST_REQUEST_SOURCE in table
    assert "| direct-cli46 | retail | 0.5 | False | 3.0 | %s |" % cells.FIRST_REQUEST_SOURCE in table and "other" not in table
    assert _e2e().timeline_markdown({"direct-cli46": {"timeline": None}}) == ""
    source = (Path(__file__).resolve().parent / "test_dualstack_matrix_e2e.py").read_text(encoding="utf-8")
    assert '"timeline": timeline_of(cell, ours, measured.references)' in source, "the cell entry of the JSON report carries the timeline"
    assert "+ timeline_markdown(report_cells)" in source, "the Markdown of the part carries the table"


# ---------------------------------------------------------------------------------------------------------------------------------------------- what a model that was not made leaves for the people who read the report

@pytest.mark.parametrize("side", ["retail", "ours"])
def test_the_result_of_the_model_command_carries_the_enrollments_even_when_the_model_is_refused(side: str, stand_in_models: Dict[str, Any], tmp_path: Path) -> None:
    other = {"some-other-rollout": {"slug": "some-other-rollout", "active": True, "isRollout": True, "prefs": [], "branch": {"slug": "b", "features": [{"featureId": "f", "value": {}}]}}}
    stand_in_models["enrol"] = other
    case_file = tmp_path / "case.json"
    case_file.write_text(json.dumps({"name": "model", "ca_bundle": "ca.pem"}), encoding="utf-8")
    out = tmp_path / "made" / "model"
    assert cells.main(["model", "--side", side, "--case", str(case_file), "--out", str(out)]) == 1
    result = json.loads(cells.model_result_path(out).read_text(encoding="utf-8"))
    assert result["ok"] is False and "no active enrollment that sets" in result["error"]["message"]
    assert result["diagnostics"]["enrollments"] == [{"slug": "some-other-rollout", "active": True, "isRollout": True, "branch_slug": "b", "feature_ids": ["f"], "prefs": []}]


def test_the_result_of_the_model_command_has_diagnostics_whatever_the_end(stand_in_models: Dict[str, Any], tmp_path: Path) -> None:
    case_file = tmp_path / "case.json"
    case_file.write_text(json.dumps({"name": "model", "ca_bundle": "ca.pem"}), encoding="utf-8")
    assert cells.main(["model", "--side", "retail", "--case", str(case_file), "--out", str(tmp_path / "ok")]) == 0
    assert "enrollments" in json.loads(cells.model_result_path(tmp_path / "ok").read_text(encoding="utf-8"))["diagnostics"]
    case_file.write_text(json.dumps({"name": "model"}), encoding="utf-8")      # no ca_bundle: the case is refused before anything is made
    assert cells.main(["model", "--side", "retail", "--case", str(case_file), "--out", str(tmp_path / "no")]) == 2
    assert json.loads(cells.model_result_path(tmp_path / "no").read_text(encoding="utf-8"))["diagnostics"] == {}


def _model_directory(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / "prefs.js").write_text("user_pref(\"a.b\", 1);\n", encoding="utf-8")
    (folder / nimbus.STORE_FILE).write_text("{}", encoding="utf-8")
    (folder / "storage" / "default").mkdir(parents=True)
    (folder / "storage" / "default" / "data.sqlite").write_bytes(b"x" * 10)
    for skipped in _e2e().MODEL_ARTIFACT_SKIPPED_FOLDERS:
        (folder / skipped / "entries").mkdir(parents=True)
        (folder / skipped / "entries" / "big").write_bytes(b"c" * 100)
    return folder


def test_what_a_model_left_is_kept_in_the_folder_of_the_report(tmp_path: Path) -> None:
    out = _model_directory(tmp_path / "work" / "model-ours")
    result = tmp_path / "work" / "model-ours.result.json"
    result.write_text('{"ok": false}', encoding="utf-8")
    _e2e().keep_model_artifacts("ours", out, result, str(tmp_path / "report"))
    kept = tmp_path / "report" / "models"
    assert (kept / "model-ours.result.json").read_text(encoding="utf-8") == '{"ok": false}'
    listed = dict(reversed(line.split("\t")) for line in (kept / "model-ours.files.txt").read_text(encoding="utf-8").splitlines())
    assert listed["prefs.js"] == "%d" % (tmp_path / "work" / "model-ours" / "prefs.js").stat().st_size and listed["storage/default/data.sqlite"] == "10"
    assert all(("%s/entries/big" % skipped) in listed and listed["%s/entries/big" % skipped] == "100" for skipped in _e2e().MODEL_ARTIFACT_SKIPPED_FOLDERS), "the list has every file, the caches too"
    with tarfile.open(kept / "model-ours.tar.gz") as archive:
        names = archive.getnames()
    assert "model-ours/prefs.js" in names and "model-ours/storage/default/data.sqlite" in names
    assert not [n for n in names if any(("/" + skipped) in n for skipped in _e2e().MODEL_ARTIFACT_SKIPPED_FOLDERS)], names


def test_a_model_directory_that_is_not_there_is_said_in_the_list_and_nothing_is_kept_without_a_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _e2e().keep_model_artifacts("retail", tmp_path / "work" / "model-retail", tmp_path / "work" / "none.result.json", str(tmp_path / "report"))
    kept = tmp_path / "report" / "models"
    text = (kept / "model-retail.files.txt").read_text(encoding="utf-8")
    assert "the directory of the model (model-retail) is not there" in text and "no result file" in text and not (kept / "model-retail.tar.gz").exists() and not (kept / "model-retail.result.json").exists()
    monkeypatch.delenv(_matrix().REPORT_VARIABLE, raising=False)
    _e2e().keep_model_artifacts("retail", tmp_path / "work", tmp_path / "work" / "r.json")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["report"], "no variable of the report: nothing is written"


def test_a_failure_to_keep_the_artifacts_is_never_an_exception(tmp_path: Path) -> None:
    (tmp_path / "report").write_text("a file where the folder of the report should be", encoding="utf-8")
    _e2e().keep_model_artifacts("ours", _model_directory(tmp_path / "work" / "model-ours"), tmp_path / "work" / "model-ours.result.json", str(tmp_path / "report"))


@pytest.mark.parametrize("mode", ["ok", "fail", "crash"])
def test_the_model_of_a_child_leaves_its_artifacts_whatever_the_end_of_the_child(mode: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _child(monkeypatch, tmp_path, mode)
    report = tmp_path / "report"
    monkeypatch.setenv(_matrix().REPORT_VARIABLE, str(report))
    _e2e().make_model(_world(tmp_path, _prefix(tmp_path)), "ours")
    kept = report / "models"
    assert (kept / "model-ours.files.txt").is_file(), "the list is written whatever the child did"
    assert (kept / "model-ours.result.json").is_file() == (mode != "crash")
    assert (kept / "model-ours.tar.gz").is_file() == (mode == "ok"), "the archive is of the directory when the child made one"
