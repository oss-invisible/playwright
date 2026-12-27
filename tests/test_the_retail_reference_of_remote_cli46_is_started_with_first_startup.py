"""The retail reference of ``remote-cli46`` is retail on a NEW profile started with ``-first-startup``, and it never comes back from a model (``_dualstack_matrix``, ``_dualstack_cells``, ``test_dualstack_matrix_e2e``).

THE KNOWN-BAD INPUT. The runs that ``he.control`` judges come back from a model profile (so that the rollout of Happy Eyeballs is in the browser before its first page). ``remote-cli46`` (side ``ours-remote``,
``launch_server``) serves no persistent profile: it cannot come back and stays on a NEW profile, yet its retail reference was ``cli46/standard``, the run that ``direct-cli46`` shares and that does come back: the pair
was a browser that came back read against one that did not. The pairs are coherent when new goes with new: the reference of ``remote-cli46`` is retail on a new profile started with the command-line flag
``-first-startup``, which holds the first window until the first Nimbus update ends (``toolkit/modules/FirstStartup.sys.mjs`` init, called from ``browser/components/BrowserContentHandler.sys.mjs`` 706-712, bounded
by ``first-startup.timeout``; Firefox does it only on a profile it sees as new).

Without a browser and without the lab (stand-in sessions and a stand-in ``Popen``):

* the catalogue gives ``remote-cli46`` a reference of its own, distinct from the one of ``direct-cli46`` (the flag is in its id, so its run has its own name), and no other cell has one;
* ``build_reference_case`` carries the flag into the case; ``parse_case`` accepts it for retail only and never with a ``profile_model``;
* ``CellRetailSession`` puts ``-first-startup`` in the command line, before the URL, only when asked;
* ``open_retail`` with the flag is a new profile with the trust model, no model and no wait; its record has a ``timeline`` with the one read of the rollout pref on the default branch;
* ``returns_reference`` is False for it, so the run is judged by the control but made with no model; a part with no other observed reference makes no model of retail;
* the report says the times of the run next to the cell and in a table of their own.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_cells as cells  # noqa: E402
import _dualstack_heorder as heorder  # noqa: E402
import _dualstack_matrix as matrix  # noqa: E402
import test_dualstack_matrix_e2e as e2e  # noqa: E402

pytestmark = pytest.mark.unit

PREF = heorder.ENABLED_PREF


def first() -> matrix.Reference:
    """The reference of remote-cli46 as the catalogue is meant to give it (built here, so that a code without the field fails each test, not the import)."""
    return matrix.Reference("cli46", "standard", first_startup=True)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the catalogue and the case

def test_remote_cli46_has_a_retail_reference_of_its_own_that_no_other_cell_shares() -> None:
    cell = matrix.cell_by_id("remote-cli46")
    direct = matrix.cell_by_id("direct-cli46")
    assert cell.side == "ours-remote" and cell.ref_family == first() and cell.ref_family.first_startup is True
    assert direct.ref_family == matrix.Reference("cli46", "standard") and direct.ref_family != cell.ref_family, "the reference of direct-cli46 is the run that comes back"
    assert cell.ref_family.id == "cli46/standard/first-startup" != direct.ref_family.id, "the flag is part of the id: a run of its own"
    assert matrix.run_name("retail-" + cell.ref_family.id) != matrix.run_name("retail-" + direct.ref_family.id)
    assert [c.id for c in matrix.cells_catalogue() if any(r.id.endswith(matrix.FIRST_STARTUP_ID) for r in c.references)] == ["remote-cli46"], "the only reference that is a new profile although it could come back from a model, so the only one whose id says it, is the one of remote-cli46 (every other new profile is what the rule gives: tests/test_the_retail_reference_starts_with_first_startup_whenever_ours_starts_on_a_new_profile.py)"
    assert matrix.Reference("cli46", "standard").first_startup is False and matrix.Reference("cli46", "standard").id == "cli46/standard", "the id of every other reference is as it was"


def test_the_part_that_has_remote_cli46_runs_its_reference_once_next_to_the_one_of_direct_cli46() -> None:
    found = 0
    for index in range(1, 9):
        plan = matrix.part_plan(matrix.cells_catalogue(), (index, 8), "linux")
        if any(c.id == "remote-cli46" for c in plan.cells):
            found += 1
            assert plan.references.count(first()) == 1
            assert matrix.run_name("retail-" + first().id) in dict(plan.named_runs), "the part counts the run, with the seconds the code gives a run with no measure"
            assert matrix.run_name("retail-" + first().id) in matrix.run_seconds(), "the job of the seconds measured it (run 50518071631): the part counts its measure, not the longest"
            others = sum(matrix.run_seconds().get(name, matrix.longest_measured_run()) for name, _ in plan.named_runs)
            assert plan.seconds == others
    assert found == 1


def test_the_case_of_a_reference_carries_the_flag_only_when_it_has_it() -> None:
    ports = matrix.Ports(site=1, hint=2, stun=3, echo=4, proxies={})
    case = matrix.build_reference_case(first(), ports, "ca.pem")
    assert case["first_startup"] is True and case["name"] == "retail-cli46/standard/first-startup" and "profile_model" not in case
    assert "first_startup" not in matrix.build_reference_case(matrix.Reference("cli46", "standard"), ports, "ca.pem")
    assert cells.parse_case(case, "retail")["first_startup"] is True, "the executor reads the case the matrix wrote"


def test_the_executor_takes_the_flag_for_retail_only_and_never_with_a_model(tmp_path: Path) -> None:
    assert cells.parse_case({"name": "unit"}, "retail")["first_startup"] is False
    assert cells.parse_case({"name": "unit", "first_startup": False}, "ours")["first_startup"] is False
    assert cells.parse_case({"name": "unit", "first_startup": True}, "retail")["first_startup"] is True
    for side in ("ours", "ours-remote"):
        with pytest.raises(cells.CaseError, match="first_startup.*retail side only.*%s" % side):
            cells.parse_case({"name": "unit", "first_startup": True}, side)
    with pytest.raises(cells.CaseError, match="first_startup.*profile_model"):
        cells.parse_case({"name": "unit", "first_startup": True, "profile_model": str(tmp_path)}, "retail")
    with pytest.raises(cells.CaseError, match="first_startup.*true or false"):
        cells.parse_case({"name": "unit", "first_startup": "yes"}, "retail")
    assert cells.parse_case({"name": "unit", "profile_model": str(tmp_path)}, "retail")["first_startup"] is False


# ---------------------------------------------------------------------------------------------------------------------------------------------- the command line

@pytest.mark.parametrize("asked", [True, False])
def test_the_flag_is_in_the_command_line_before_the_url_only_when_it_is_asked(asked: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    import webfont_probe

    seen: Dict[str, Any] = {}

    class Display:
        def __enter__(self) -> "Display":
            return self

        def __exit__(self, *exc: Any) -> None:
            return None

        def environ(self, base: Dict[str, str]) -> Dict[str, str]:
            return base

    class Process:
        pid = 0

    def popen(command: List[str], **kwargs: Any) -> Process:
        seen["argv"] = list(command)
        return Process()

    class Marionette:
        def __init__(self, port: int) -> None:
            pass

        def call(self, command: str, params: Dict[str, Any]) -> Dict[str, Any]:
            return {"value": "{}"}

    class Session(cells.CellRetailSession):
        def __exit__(self, *exc: Any) -> None:          # the real one kills the process tree of ``Process.pid``: there is none here
            shutil.rmtree(self._profile, ignore_errors=True)

    monkeypatch.setattr(cells, "OwnDisplay", Display)
    monkeypatch.setattr(cells, "subprocess", type("Subprocess", (), {"Popen": staticmethod(popen), "DEVNULL": -3}))
    monkeypatch.setattr(webfont_probe, "marionette_active_port", lambda profile, timeout: 4242)
    monkeypatch.setattr(webfont_probe, "_Marionette", Marionette)
    with Session("firefox", {}, {}, marionette_recommended=True, first_startup=asked):
        pass
    argv = seen["argv"]
    assert argv[-1] == "about:blank" and cells.FIRST_STARTUP_FLAG == "-first-startup"
    assert ("-first-startup" in argv) is asked, argv
    if asked:
        assert argv.index("-first-startup") == len(argv) - 2, "the flag is a command-line option: it stands before the URL"
        assert argv.count("-first-startup") == 1


def test_a_session_is_not_first_startup_unless_it_is_told() -> None:
    assert cells.CellRetailSession("firefox", {}, {}).first_startup is False
    assert cells.CellRetailSession("firefox", {}, {}, first_startup=True).first_startup is True


# ---------------------------------------------------------------------------------------------------------------------------------------------- the launch

class FakeRetail(cells.CellRetailSession):
    """The retail session as ``open_retail`` drives it: no process; the calls it gets are the record, and the chrome script of the default branch answers ``answer``."""

    made: List["FakeRetail"] = []
    answer: Any = False
    first_startup: Any = {"state": 2, "timed_out_state": 2, "success_state": 3, "elapsed_ms": 30004}

    def __enter__(self) -> "FakeRetail":
        self.calls: List[Any] = []
        FakeRetail.made.append(self)
        return self

    def __exit__(self, *exc: Any) -> None:
        self.calls.append(("closed", "", None))

    def call(self, context: str, command: str, params: Dict[str, Any]) -> Any:
        self.calls.append((context, command, params))
        if command == "WebDriver:ExecuteScript" and params["script"] == cells.DEFAULT_PREF_JS:
            return {"value": json.dumps({"value": FakeRetail.answer})}
        if command == "WebDriver:ExecuteScript" and params["script"] == cells.FIRST_STARTUP_STATE_JS:
            return {"value": json.dumps(FakeRetail.first_startup)}
        return {"value": None}


@pytest.fixture
def retail_stand_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Dict[str, Any]:
    FakeRetail.made, FakeRetail.answer = [], False
    seen: Dict[str, Any] = {"prepared": []}

    def prepare(executable: str, bundle: str, model: Path) -> Path:
        seen["prepared"].append(bundle)
        Path(model).mkdir(parents=True, exist_ok=True)
        return Path(model)

    monkeypatch.setattr(cells, "CellRetailSession", FakeRetail)
    monkeypatch.setattr(cells, "prepare_trust_model", prepare)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: None)
    monkeypatch.setattr(cells.nimbus, "enrolled_pref", lambda *a, **k: pytest.fail("a first-startup run has no model to read an enrollment from"))
    monkeypatch.setattr(cells, "wait_for_rollout", lambda *a, **k: pytest.fail("a first-startup run waits for no pref: the first window is the event"))
    return seen


def test_a_first_startup_run_is_a_new_profile_with_the_trust_model_no_model_and_no_wait(retail_stand_in: Dict[str, Any]) -> None:
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", cells.parse_case({"name": "unit", "ca_bundle": "ca.pem", "first_startup": True}, "retail"), record)
    assert record["launch"] == {"ok": True, "error": None, "returned_seconds": record["launch"]["returned_seconds"]}, record["launch"]
    (session,) = FakeRetail.made
    assert session.first_startup is True and session.profile_model is None and session.trusted_ca is None and session.trust_model is not None, "a new profile that trusts the CA through files, as every retail run with no model"
    assert retail_stand_in["prepared"] == ["ca.pem"]
    commands = [c[1] for c in session.calls if c[1].startswith("WebDriver:")]
    assert commands == ["WebDriver:ExecuteScript"] * 2, "two reads, in chrome scope (the pref, then how the wait of the first startup ended): no timeout is changed and nothing is waited for: %s" % commands
    context, _, params = session.calls[0]
    assert context == "chrome" and params == {"script": cells.DEFAULT_PREF_JS, "args": [PREF]}
    assert session.calls[1][0] == "chrome" and session.calls[1][2] == {"script": cells.FIRST_STARTUP_STATE_JS, "args": []}
    state_js = cells.FIRST_STARTUP_STATE_JS
    assert "FirstStartup.state" in state_js and "FirstStartup.TIMED_OUT" in state_js and "FirstStartup.SUCCESS" in state_js and "addObserver" not in state_js and "setTimeout" not in state_js and "ExecuteAsync" not in state_js, "the state of the build, read once"
    assert record["first_startup"] == {"state": 2, "timed_out_state": 2, "success_state": 3, "elapsed_ms": 30004}, "the record says how the wait ended, as the browser reported it"
    js = cells.DEFAULT_PREF_JS
    assert 'getDefaultBranch("")' in js and "addObserver" not in js and "setTimeout" not in js and "ExecuteAsync" not in js, "the default branch, read once"


def test_a_run_that_is_not_first_startup_is_what_it_was(retail_stand_in: Dict[str, Any]) -> None:
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", cells.parse_case({"name": "unit", "ca_bundle": "ca.pem"}, "retail"), record)
    (session,) = FakeRetail.made
    assert session.first_startup is False and [c for c in session.calls if c[1].startswith("WebDriver:")] == [] and "timeline" not in record


@pytest.mark.parametrize("value", [True, False, None])
def test_the_timeline_of_a_first_startup_run_has_the_pref_at_the_first_window_and_the_first_request(value: Any, monkeypatch: pytest.MonkeyPatch, retail_stand_in: Dict[str, Any]) -> None:
    FakeRetail.answer = value
    clock = iter([1699999970.0, 1700000000.0, 1700000003.0, 1700000004.25])      # before what the lab does first, the start of the browser, the end of its launch, the start of the first navigation
    monkeypatch.setattr(cells, "WALL", lambda: next(clock))
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: cells.note_navigation(record, cells.WALL()))
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", cells.parse_case({"name": "unit", "ca_bundle": "ca.pem", "first_startup": True}, "retail"), record)
    assert record["timeline"] == {"launch_started": 1700000000.0, "launch_returned_seconds": 3.0, "rollout_pref": PREF, "rollout_pref_at_first_window": value,
                                  "first_request_seconds": 4.25, "first_request_source": cells.FIRST_REQUEST_SOURCE}, record["timeline"]


def test_a_browser_that_did_not_answer_the_read_is_a_failed_launch_not_a_value(monkeypatch: pytest.MonkeyPatch, retail_stand_in: Dict[str, Any]) -> None:
    def broken(self: FakeRetail, context: str, command: str, params: Dict[str, Any]) -> Any:
        raise RuntimeError("marionette: no such window")

    monkeypatch.setattr(FakeRetail, "call", broken)
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", cells.parse_case({"name": "unit", "ca_bundle": "ca.pem", "first_startup": True}, "retail"), record)
    assert record["launch"]["ok"] is False and "no such window" in record["launch"]["error"]["message"] and "timeline" not in record
    assert FakeRetail.made[0].calls[-1][0] == "closed", "the browser is closed"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the matrix: it never comes back

def test_a_first_startup_reference_is_observed_by_the_control_and_never_comes_back_from_a_model() -> None:
    assert matrix.observed_by_the_control(first().executor, first().road, first().workload) is True, "the control judges it"
    assert e2e.returns_reference(first()) is False and e2e.returns_reference(matrix.Reference("cli46", "standard")) is True
    assert e2e.returns_cell(matrix.cell_by_id("remote-cli46")) is False and matrix.cell_by_id("remote-cli46").side == "ours-remote"


def test_the_run_of_a_first_startup_reference_has_no_model_and_a_part_with_no_other_observed_reference_makes_no_retail_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    events: List[Any] = []
    runs: Dict[str, Any] = {}

    def make(world: e2e.World, side: str) -> e2e.Model:
        events.append(("model", side))
        return e2e.Model(side, tmp_path / ("model-" + side), {"name": PREF, "branch": "default", "value": True})

    def execute(world: e2e.World, run_id: str, executor: str, side: str, case: Dict[str, Any], net: str, roads: Any, watch: bool, observed: bool = False, held: str = "A", aaaa_first: bool = False, probe_udp: bool = False, probe_relay_of: Any = None, doh_aaaa_first: bool = False, tls_after_ipv6: bool = False, https_after_addresses: bool = False, https_after_answers: Any = (), https_first: bool = False) -> matrix.RunData:
        runs[run_id] = {"case": case, "observed": observed}
        return matrix.RunData(record={"launch": {"ok": True}, "errors": []})

    monkeypatch.setattr(e2e, "make_model", make)
    monkeypatch.setattr(e2e, "execute", execute)
    monkeypatch.setattr(matrix, "read_known", lambda: {"differences": []})      # no declared difference: nothing is read a second time
    log = tmp_path / "services.jsonl"
    log.write_text("", encoding="utf-8")
    ports = matrix.Ports(site=1, hint=2, stun=3, echo=4, proxies={r.name: ("127.0.0.1", 9) for r in matrix.all_roads()})
    world = e2e.World(platform="linux", work=tmp_path / "work", ports=ports, ca_bundle=tmp_path / "ca.pem", geoip=tmp_path / "geoip.mmdb", prefix=lambda net: ["ns:" + net], services_log=log, proxy_logs=[],
                      trap_log=None, description={})
    name = "retail-" + e2e._run_name(first().id)
    seen_run = 0
    for index in range(1, 9):
        events.clear()
        runs.clear()
        measured = e2e.run_matrix(world, (index, 8))
        if name in runs:
            seen_run += 1
            assert runs[name]["case"]["first_startup"] is True and "profile_model" not in runs[name]["case"], "a new profile: the flag only works on one"
            assert runs[name]["observed"] is True, "the control still judges it"
            assert name == "retail-cli46_standard_first-startup"
        by_reference = {"retail-" + e2e._run_name(r.id): r for r in measured.reference_list}
        assert all(("first_startup" in run["case"]) is by_reference[run_id].first_startup for run_id, run in runs.items() if run_id in by_reference), "a retail run has the flag exactly when its reference says so: the rule of the reference, not a list of runs"
        assert all(("first_startup" in run["case"]) is False for run_id, run in runs.items() if run_id in by_reference and e2e.returns_reference(by_reference[run_id])), "a reference that comes back from a model never has the flag"
        wants = any(e2e.returns_reference(r) for r in measured.reference_list)
        assert (("model", "retail") in events) is wants, "the model of retail is made for the references that come back, and not for the one that does not"
    assert seen_run == 1


# ---------------------------------------------------------------------------------------------------------------------------------------------- the report

def test_the_report_has_the_line_of_the_first_startup_run_of_remote_cli46() -> None:
    cell = matrix.cell_by_id("remote-cli46")
    line = {"launch_started": 1.0, "launch_returned_seconds": 2.5, "rollout_pref": PREF, "rollout_pref_at_first_window": False, "first_request_seconds": 3.0, "first_request_source": cells.FIRST_REQUEST_SOURCE}
    found = e2e.timeline_of(cell, matrix.RunData(record={}), {cell.ref_family.id: matrix.RunData(record={"timeline": line})})
    assert found == {"ours": None, "retail": line}, "ours-remote has no timeline, the reference of the cell has"
    table = e2e.timeline_markdown({"remote-cli46": {"timeline": found}, "direct-cli46": {"timeline": None}})
    assert "| remote-cli46 | retail | 2.5 | False | 3.0 | %s |" % cells.FIRST_REQUEST_SOURCE in table and "-first-startup" in table and "direct-cli46" not in table, table
    assert "| remote-cli46 | ours |" not in table, "a side with no timeline has no row"
    came_back = dict(line, rollout_pref_seconds=0.5, rollout_pref_already_set_when_read=False)
    mixed = e2e.timeline_markdown({"remote-cli46": {"timeline": {"retail": line}}, "direct-cli46": {"timeline": {"retail": {k: v for k, v in came_back.items() if k != "rollout_pref_at_first_window"}}}})
    assert "| direct-cli46 | retail | 0.5 | False | 3.0 |" in mixed and "| remote-cli46 | retail | 2.5 | False | 3.0 |" in mixed, "the two kinds of line are told apart, each in its table"
