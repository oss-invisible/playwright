"""A dual-stack run that hangs is cut by its own deadline before the job of its leg is cancelled, and what it wrote is kept in the report folder the workflows upload.

THE KNOWN-BAD INPUT. ``CASE_DEADLINE_S`` was 1500 s for a run, and every dual-stack row of ``ci/required-suites.json`` has ``timeout_minutes`` 15 (900 s): a run that hung was never cut by its own
deadline, GitHub cancelled the job first, and nothing named the run. The stderr of each run was kept in the work folder of the lab, which no workflow uploads.

What is held, with no browser and no lab:

* ``CASE_DEADLINE_S`` is below the 15 minutes of the work of a leg, and below the timeout of every ``wrapper.e2e.dualstack.*`` row of ``ci/required-suites.json`` (the row is longer: it has the slow
  downloads of the job in it, and that time is not for a run);
* ``execute`` cuts a run that hangs at ``CASE_DEADLINE_S`` and its record names the run;
* the stderr and the record (``out.json``) of a run are in ``DUALSTACK_REPORT_DIR/runs`` when that variable is set (the folder the workflows upload with ``if: always()``), and in the work folder of the
  lab when it is not;
* the record of a run that wrote none (a run that was cut, or that died) is written to its ``out.json`` at the moment it is born, and a run that failed or was cut leaves the slices of the servers' records
  (``<run>.servers.json``) beside it: a job cancelled later (run 49135577921, leg windows.2) loses neither;
* every run (``execute``) is born with the doubles of the fake proxies as new: the processes of the proxies are asked to reset before the marks of the logs are taken, and a reset that is not answered is the record of a run that was not launched;
* a run of ours on a road that is a proxy has a channel to its executor: the executor asks for a mark of the proxies when its launch has returned (``lab.MARK_REQUEST``), ``execute`` asks every process of proxies and answers it,
  and a mark that is not answered is the record of a run that was not launched; any other run has no channel and is never waited on;
* the executor writes one line to ``<run>.phase.txt`` BEFORE each phase starts (``_dualstack_phases``), so the file is there while the run is executed, and the record of a cut run names the last phase.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any, Dict, List

import pytest

import _dualstack_cells as cells
import _dualstack_lab as lab
import _dualstack_matrix as matrix
import _dualstack_phases as phases
import test_dualstack_matrix_e2e as e2e
from _waits import wait_until

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
SUITES: List[Dict[str, Any]] = json.loads((ROOT / "ci" / "required-suites.json").read_text(encoding="utf-8"))
LEG_ROWS = [r for r in SUITES if str(r["id"]).startswith("wrapper.e2e.dualstack.")]
#: The most the work of a leg may take, in seconds: 15 minutes. A limit of a row longer than this holds the slow downloads of its job, not a longer run.
LEG_WORK_LIMIT_S = 15 * 60


def _leg_work_s(row: Dict[str, Any]) -> int:
    return min(LEG_WORK_LIMIT_S, row["timeout_minutes"] * 60)


def test_the_deadline_of_a_run_is_below_the_timeout_of_every_dualstack_job():
    assert LEG_ROWS, "the file has the rows of the dual-stack legs"
    for row in LEG_ROWS:
        assert e2e.CASE_DEADLINE_S < _leg_work_s(row), "%s: a run may last %.0f s and the work of its leg %d s: a hung run is cut by GitHub before it is cut here" % (
            row["id"], e2e.CASE_DEADLINE_S, _leg_work_s(row))


def _world(tmp_path: Path) -> e2e.World:
    log = tmp_path / "services.jsonl"
    log.write_text("", encoding="utf-8")
    ports = matrix.Ports(site=1, hint=2, stun=3, echo=4, proxies={})
    return e2e.World(platform="linux", work=tmp_path / "work", ports=ports, ca_bundle=tmp_path / "ca.pem", geoip=tmp_path / "geoip.mmdb", prefix=lambda net: [], services_log=log, proxy_logs=[],
                     trap_log=None, description={})


def _child(monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    monkeypatch.setattr(e2e, "_command", lambda executor, side, case, out, world: [sys.executable, "-c", code, str(out)])


def test_a_run_that_hangs_is_a_record_that_names_it_and_its_stderr_is_in_the_report_folder(tmp_path, monkeypatch):
    _child(monkeypatch, "import sys, time; sys.stderr.write('the run is here\\n'); sys.stderr.flush(); time.sleep(120)")
    monkeypatch.setattr(e2e, "CASE_DEADLINE_S", 2.0)
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    world = _world(tmp_path)
    began = time.monotonic()
    data = e2e.execute(world, "ours-hung", matrix.EXECUTOR_CELLS, "ours", {"name": "hung"}, "cli46", [], watch=False)
    assert time.monotonic() - began < 60, "the run was cut at its deadline of 2 s, not left to run its 120 s"
    message = data.record["launch"]["error"]["message"]
    assert "the run ours-hung did not end in 2 s" in message, message
    assert "the run is here" in (report / "runs" / "ours-hung.stderr.txt").read_text(encoding="utf-8"), "the stderr of the run is in the folder the workflows upload"
    assert not (world.work / "runs" / "ours-hung.stderr.txt").exists()


def test_the_record_of_a_run_is_in_the_report_folder_with_its_stderr(tmp_path, monkeypatch):
    _child(monkeypatch, "import json, sys; sys.stderr.write('done\\n'); open(sys.argv[1], 'w').write(json.dumps({'side': 'ours', 'name': 'ok', 'launch': {'ok': True}, 'errors': []}))")
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    data = e2e.execute(_world(tmp_path), "ours-ok", matrix.EXECUTOR_CELLS, "ours", {"name": "ok"}, "cli46", [], watch=False)
    assert data.record["name"] == "ok"
    assert json.loads((report / "runs" / "ours-ok.out.json").read_text(encoding="utf-8"))["name"] == "ok"
    assert (report / "runs" / "ours-ok.stderr.txt").read_text(encoding="utf-8") == "done\n"


def test_without_a_report_folder_the_stderr_and_the_record_of_a_run_stay_in_the_work_folder_of_the_lab(tmp_path, monkeypatch):
    monkeypatch.delenv(matrix.REPORT_VARIABLE, raising=False)
    _child(monkeypatch, "import sys; sys.stderr.write('quick\\n')")
    world = _world(tmp_path)
    data = e2e.execute(world, "ours-quick", matrix.EXECUTOR_CELLS, "ours", {"name": "quick"}, "cli46", [], watch=False)
    assert "exited 0 and wrote no record: quick" in data.record["launch"]["error"]["message"]
    assert (world.work / "runs" / "ours-quick.stderr.txt").read_text(encoding="utf-8") == "quick\n"


# ---------------------------------------------------------------------------------------------------------------------------------------------- what is kept of a run that is cut, and where it was

TESTS = str(Path(__file__).resolve().parent)
ROAD = matrix.Road("http", "plain")


@pytest.fixture(autouse=True)
def _no_run_is_followed_after_a_test():
    yield
    phases.stop()


def _lab(tmp_path: Path) -> e2e.World:
    world = _world(tmp_path)
    world.proxy_logs = [tmp_path / "proxies-log.jsonl"]
    return world


def _child_with_phases(monkeypatch: pytest.MonkeyPatch, world: e2e.World, then: str) -> None:
    """A child that writes to the servers' records the way the servers do, follows its own phases the way the executor does, and then ``then``."""
    code = ("import json, os, sys, time\nsys.path.insert(0, %r)\nimport _dualstack_phases as p\nfrom pathlib import Path\n"
            "p.start(Path(sys.argv[1]))\n"
            "open(%r, 'a').write(json.dumps({'service': 'site', 'event': 'request'}) + '\\n')\n"
            "open(%r, 'a').write(json.dumps({'proxy': %r, 'target': 'dual'}) + '\\n' + json.dumps({'proxy': 'another', 'target': 'x'}) + '\\n')\n"
            "p.phase('launching')\np.phase('visit default/dual/2')\n"      # the phases come last: a test that waits for them has the servers' records in the logs already
            % (TESTS, str(world.services_log), str(world.proxy_logs[0]), ROAD.name)) + then
    _child(monkeypatch, code)


def _cut_when_the_child_has_written_its_phases(monkeypatch: pytest.MonkeyPatch) -> List[Any]:
    """The cut is bound to an event, not to a pace: the FIRST ``communicate(timeout=...)`` of the run waits until the phase file of the run has its two lines (a bound of 60 s that is a failed assertion, not a
    pace) and then raises ``TimeoutExpired`` with the timeout it was given (the real ``CASE_DEADLINE_S``); every other call goes to the real ``Popen``. The child is killed for real by ``execute``. Returns the processes."""
    real = subprocess.Popen
    made: List[Any] = []

    class Cut(real):      # type: ignore[valid-type, misc]
        first = True

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            made.append(self)

        def communicate(self, input: Any = None, timeout: Any = None) -> Any:
            if Cut.first and timeout is not None:
                Cut.first = False
                seen = phases.phase_path(Path(self.args[-1]))      # the out file of the run is the last argument of the child
                assert wait_until(lambda: len(phases.lines(seen)) >= 2, 60.0, lambda: time.sleep(0.05)), "the child wrote %r of its two phases in 60 s" % phases.lines(seen)
                raise subprocess.TimeoutExpired(self.args, timeout)
            return super().communicate(input, timeout)

    monkeypatch.setattr(e2e, "subprocess", types.SimpleNamespace(Popen=Cut, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired))
    return made


def test_a_run_that_is_cut_leaves_its_record_its_servers_and_its_phase_as_files_and_the_error_names_the_phase(tmp_path, monkeypatch):
    world = _lab(tmp_path)
    _child_with_phases(monkeypatch, world, "time.sleep(120)")
    processes = _cut_when_the_child_has_written_its_phases(monkeypatch)
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    data = e2e.execute(world, "ours-cut", matrix.EXECUTOR_CELLS, "ours", {"name": "cut"}, "cli46", [ROAD], watch=False)
    runs = report / "runs"
    message = data.record["launch"]["error"]["message"]
    assert len(processes) == 1 and processes[0].poll() is not None, "the child of the cut run must be dead when execute returns"
    assert "did not end in 600 s" in message and "the last phase it wrote: " in message and message.endswith("visit default/dual/2"), message
    record = json.loads((runs / "ours-cut.out.json").read_text(encoding="utf-8"))
    assert record == data.record and record["launch"]["error"]["class"] == "CellDidNotRun", "the record of a run that wrote none is a file as soon as execute returns"
    assert [line.split(" ", 1)[1] for line in phases.lines(runs / "ours-cut.phase.txt")] == ["launching", "visit default/dual/2"]
    servers = json.loads((runs / "ours-cut.servers.json").read_text(encoding="utf-8"))
    assert servers["servers"]["site"] == [{"service": "site", "event": "request"}], servers
    assert servers["servers"]["proxy"] == [{"proxy": ROAD.name, "target": "dual"}], "only the proxies of the roads of the run: %r" % servers["servers"]["proxy"]
    assert servers["earlier_records_dropped"] == {}


def test_a_run_that_dies_without_a_record_leaves_the_same_files(tmp_path, monkeypatch):
    world = _lab(tmp_path)
    _child_with_phases(monkeypatch, world, "sys.stderr.write('crashed\\n')")
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    data = e2e.execute(world, "ours-died", matrix.EXECUTOR_CELLS, "ours", {"name": "died"}, "cli46", [ROAD], watch=False)
    assert "exited 0 and wrote no record: crashed" in data.record["launch"]["error"]["message"] and data.record["launch"]["error"]["message"].endswith("visit default/dual/2")
    for name in ("ours-died.out.json", "ours-died.phase.txt", "ours-died.servers.json"):
        assert (report / "runs" / name).is_file(), name


def test_a_run_that_was_measured_cleanly_leaves_no_servers_file(tmp_path, monkeypatch):
    _child(monkeypatch, "import json, sys; open(sys.argv[1], 'w').write(json.dumps({'side': 'ours', 'name': 'ok', 'launch': {'ok': True}, 'errors': []}))")
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    e2e.execute(_world(tmp_path), "ours-clean", matrix.EXECUTOR_CELLS, "ours", {"name": "ok"}, "cli46", [], watch=False)
    assert (report / "runs" / "ours-clean.out.json").is_file() and not (report / "runs" / "ours-clean.servers.json").exists()


@pytest.mark.parametrize("side", ["ours", "retail"])
def test_a_preconnect_run_that_was_measured_cleanly_keeps_its_servers_file(tmp_path, monkeypatch, side):
    """The preconnect cells are read from the site's accepts (``conn``) and its ``?v=`` requests, and from the proxy's slice: they are kept for every run of the executor, ours and retail, clean or not."""
    world = _lab(tmp_path)
    _child_with_phases(monkeypatch, world, "open(sys.argv[1], 'w').write(json.dumps({'side': %r, 'name': 'ok', 'launch': {'ok': True}, 'errors': []}))" % side)
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    e2e.execute(world, "%s-preconnect" % side, matrix.EXECUTOR_PRECONNECT, side, {"name": "ok"}, "cli46", [ROAD], watch=False)
    servers = json.loads((report / "runs" / ("%s-preconnect.servers.json" % side)).read_text(encoding="utf-8"))
    assert servers["servers"]["site"] == [{"service": "site", "event": "request"}] and servers["servers"]["proxy"] == [{"proxy": ROAD.name, "target": "dual"}], servers


def test_the_servers_file_keeps_the_last_records_and_says_how_many_it_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(e2e, "SERVERS_ROWS_KEPT", 3)
    data = matrix.RunData(record={}, site_log=[{"n": n} for n in range(5)])
    e2e._keep_servers(tmp_path / "x.servers.json", data)
    written = json.loads((tmp_path / "x.servers.json").read_text(encoding="utf-8"))
    assert written["servers"]["site"] == [{"n": 2}, {"n": 3}, {"n": 4}] and written["earlier_records_dropped"] == {"site": 2}


def test_the_phase_file_of_a_run_is_there_while_the_run_is_executed(tmp_path, monkeypatch):
    world = _lab(tmp_path)
    go = tmp_path / "go"
    _child_with_phases(monkeypatch, world, "\nfor _ in range(1200):\n    if os.path.exists(%r):\n        break\n    time.sleep(0.05)\n" % str(go))
    monkeypatch.setattr(e2e, "CASE_DEADLINE_S", 90.0)
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    outcome: Dict[str, Any] = {}
    thread = threading.Thread(target=lambda: outcome.update(data=e2e.execute(world, "ours-live", matrix.EXECUTOR_CELLS, "ours", {"name": "live"}, "cli46", [ROAD], watch=False)), daemon=True)
    thread.start()
    try:
        phase_file = report / "runs" / "ours-live.phase.txt"
        assert wait_until(lambda: len(phases.lines(phase_file)) >= 2, 60.0, lambda: time.sleep(0.05)), "the phases the run wrote before it ends are in the file while it runs: %r" % phases.lines(phase_file)
        assert thread.is_alive(), "the run is still being executed"
        assert [line.split(" ", 1)[1] for line in phases.lines(phase_file)] == ["launching", "visit default/dual/2"]
        assert not (report / "runs" / "ours-live.out.json").exists()
    finally:
        go.write_text("go", encoding="utf-8")
        thread.join(60)
    assert "data" in outcome, "execute returned"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the phases the executor writes

def test_the_phase_file_is_derived_from_the_out_file():
    assert phases.phase_path(Path("a/ours-x.out.json")) == Path("a/ours-x.phase.txt")
    assert phases.phase_path(Path("a/other.json")) == Path("a/other.phase.txt")


def test_no_run_is_followed_until_it_is_started(tmp_path):
    phases.stop()
    phases.phase("launching")
    assert not list(tmp_path.iterdir())
    clock = iter([10.0, 12.5, 14.0])
    path = phases.start(tmp_path / "r.out.json", clock=lambda: next(clock))
    phases.phase("launching")
    phases.phase("closing")
    assert phases.lines(path) == ["2.5 launching", "4.0 closing"] and phases.last(path) == "4.0 closing"
    assert phases.last(tmp_path / "no-such-file.txt") is None


def _fake_opener(monkeypatch: pytest.MonkeyPatch, path_of: Dict[str, Path], seen: Dict[str, Any], fails: bool = False) -> None:
    def opener(stack, case):
        if fails:
            raise RuntimeError("no binary")
        stack.callback(lambda: seen.setdefault("lines_when_the_browser_closed", phases.lines(path_of["phase"])))
        return cells.Opened(object())

    monkeypatch.setitem(cells.OPENERS, "ours", opener)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: phases.phase("visit default/dual/1"))


def _case() -> Dict[str, Any]:
    return cells.parse_case({"name": "unit", "destinations": ["dual"], "site_port": 40001}, "ours")


def test_run_side_writes_launching_before_the_launch_closing_before_the_browser_closes_and_closed_after(tmp_path, monkeypatch):
    path = {"phase": phases.start(tmp_path / "r.out.json")}
    seen: Dict[str, Any] = {}
    _fake_opener(monkeypatch, path, seen)
    cells.run_side("ours", _case(), cells.new_record("ours", "unit"))
    names = [line.split(" ", 1)[1] for line in phases.lines(path["phase"])]
    assert names == ["launching", "visit default/dual/1", "closing", "closed"], names
    assert [line.split(" ", 1)[1] for line in seen["lines_when_the_browser_closed"]] == ["launching", "visit default/dual/1", "closing"], "closing is written before the browser is closed, closed after"


def test_run_side_writes_the_phases_of_a_launch_that_fails(tmp_path, monkeypatch):
    path = {"phase": phases.start(tmp_path / "r.out.json")}
    _fake_opener(monkeypatch, path, {}, fails=True)
    record = cells.new_record("ours", "unit")
    cells.run_side("ours", _case(), record)
    assert record["launch"]["ok"] is False
    assert [line.split(" ", 1)[1] for line in phases.lines(path["phase"])] == ["launching", "closing", "closed"]


def test_the_executor_follows_its_phases_in_a_file_next_to_its_out_file(tmp_path, monkeypatch):
    case_file = tmp_path / "case.json"
    case_file.write_text(json.dumps({"name": "unit", "destinations": ["dual"], "site_port": 40001}), encoding="utf-8")
    monkeypatch.setattr(cells, "run_side", lambda side, case, record: phases.phase("launching"))
    out = tmp_path / "runs" / "ours-main.out.json"
    assert cells.main(["run", "--side", "ours", "--case", str(case_file), "--out", str(out)]) == 0
    assert phases.lines(tmp_path / "runs" / "ours-main.phase.txt")[0].endswith(" launching") and out.is_file()


# ---------------------------------------------------------------------------------------------------------------------------------------------- the doubles of the proxies are new for each run

class _Proxies:
    """A stand-in for a process of the fake proxies (``lab.ServerProcess`` started to reset): it says when it was asked, and fails when it is told to."""

    def __init__(self, events: List[str], fails: bool = False, fails_to_mark: bool = False) -> None:
        self.events, self.fails, self.fails_to_mark = events, fails, fails_to_mark

    def mark(self) -> None:
        self.events.append("mark")
        if self.fails_to_mark:
            raise lab.LabError("the proxies-px server did not print MARK after mark (exit None); its proxies may not have written their marks")

    def reset(self) -> None:
        self.events.append("reset")
        if self.fails:
            raise lab.LabError("the proxies-px server did not print RESET after reset (exit None); its proxies may still hold the state of the run before")


def test_every_run_asks_every_process_of_proxies_to_reset_before_the_marks_of_the_logs_are_taken(tmp_path, monkeypatch):
    _child(monkeypatch, "import sys; open(sys.argv[1], 'w').write('{\"side\": \"ours\", \"name\": \"ok\", \"launch\": {\"ok\": true}, \"errors\": []}')")
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(tmp_path / "report"))
    world = _world(tmp_path)
    events: List[str] = []
    world.proxy_servers = [_Proxies(events), _Proxies(events)]
    marks = world.marks
    monkeypatch.setattr(world, "marks", lambda: events.append("marks") or marks())
    e2e.execute(world, "retail-one", matrix.EXECUTOR_CELLS, "retail", {"name": "one"}, "cli46", [], watch=False)
    e2e.execute(world, "ours-one", matrix.EXECUTOR_CELLS, "ours", {"name": "one"}, "cli46", [], watch=False)
    assert events == ["reset", "reset", "marks"] * 2, "each run, whichever its side, resets every process before its marks: %s" % events


def test_a_run_of_ours_that_reads_prefs_launches_that_reading_before_the_reset_of_the_proxies_and_the_marks_of_the_logs(tmp_path, monkeypatch):
    """The launch that reads the prefs goes through the doubles of the proxies too: it comes first, so the measured run is born with new doubles and that launch is outside its slice of the logs."""
    _child(monkeypatch, "import sys; open(sys.argv[1], 'w').write('{\"side\": \"ours\", \"name\": \"ok\", \"launch\": {\"ok\": true}, \"errors\": []}')")
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(tmp_path / "report"))
    world = _world(tmp_path)
    events: List[str] = []
    marks = world.marks
    monkeypatch.setattr(e2e, "read_build_prefs", lambda *arguments: events.append("read_build_prefs") or {"build_prefs": {}, "errors": [], "launch": None, "seconds": 0.0})
    monkeypatch.setattr(world, "reset_proxies", lambda: events.append("reset_proxies"))
    monkeypatch.setattr(world, "marks", lambda: events.append("marks") or marks())
    e2e.execute(world, "ours-prefs", matrix.EXECUTOR_CELLS, "ours", {"name": "prefs", "read_prefs": ["network.proxy.type"]}, "cli46", [], watch=False)
    assert events == ["read_build_prefs", "reset_proxies", "marks"], "the reading of the prefs, then the reset of the proxies, then the marks of the logs: %s" % events


def test_a_run_whose_proxies_were_not_reset_is_not_made_and_its_record_says_so(tmp_path, monkeypatch):
    _child(monkeypatch, "import sys; open(sys.argv[1] + '.ran', 'w').write('x')")
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    world = _world(tmp_path)
    world.proxy_servers = [_Proxies([], fails=True)]
    data = e2e.execute(world, "ours-stale", matrix.EXECUTOR_CELLS, "ours", {"name": "stale"}, "cli46", [], watch=False)
    message = data.record["launch"]["error"]["message"]
    assert "not launched: lab error, no finding about ours: the fake proxies were not reset before the run: the proxies-px server did not print RESET" in message, message
    assert json.loads((report / "runs" / "ours-stale.out.json").read_text(encoding="utf-8"))["launch"]["ok"] is False, "the record is kept in the report folder like every run's"
    assert not list((report / "runs").glob("*.ran")), "the child of the run was never started"


# ---------------------------------------------------------------------------------------------------------------------------------------------- a run of ours on a road asks its parent for a mark of the proxies

PROXY_ROAD = {"kind": "http", "host": "127.0.0.1", "port": 8080}
#: A stand-in for the executor of a run of ours: it asks for the mark on its standard output as ``ask_for_mark`` does, writes what the parent answered beside its out file, and then its record.
ASKS = ("import json, sys\nsys.stdout.write(%r + '\\n'); sys.stdout.flush()\nanswer = sys.stdin.readline().strip()\nopen(sys.argv[1] + '.answer', 'w').write(answer)\n"
        "open(sys.argv[1], 'w').write(json.dumps({'side': 'ours', 'name': 'ok', 'launch': {'ok': True}, 'errors': []}))") % lab.MARK_REQUEST


def test_a_run_of_ours_on_a_road_has_its_request_for_a_mark_relayed_to_every_process_of_proxies_and_answered(tmp_path, monkeypatch):
    _child(monkeypatch, ASKS)
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    world = _world(tmp_path)
    events: List[str] = []
    world.proxy_servers = [_Proxies(events), _Proxies(events)]
    data = e2e.execute(world, "ours-marks", matrix.EXECUTOR_CELLS, "ours", {"name": "ok", "road": PROXY_ROAD}, "cli46", [], watch=False)
    assert data.record["launch"]["ok"] is True, data.record
    assert events == ["reset", "reset", "mark", "mark"], "the request comes after the reset of the run, and every process is asked: %s" % events
    assert (report / "runs" / "ours-marks.out.json.answer").read_text(encoding="utf-8") == lab.MARK_ANSWER, "the executor was answered"
    assert json.loads((world.work / "runs" / "ours-marks.case.json").read_text(encoding="utf-8"))["mark_channel"] is True, "the case tells the executor that the channel exists"


def test_a_mark_that_is_not_answered_by_a_process_of_proxies_is_a_lab_error_and_the_executor_is_told(tmp_path, monkeypatch):
    _child(monkeypatch, ASKS)
    report = tmp_path / "report"
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(report))
    world = _world(tmp_path)
    world.proxy_servers = [_Proxies([], fails_to_mark=True)]
    data = e2e.execute(world, "ours-unmarked", matrix.EXECUTOR_CELLS, "ours", {"name": "ok", "road": PROXY_ROAD}, "cli46", [], watch=False)
    message = data.record["launch"]["error"]["message"]
    assert "not launched: lab error, no finding about ours: the fake proxies were not marked at the launch of the run: the proxies-px server did not print MARK" in message, message
    assert (report / "runs" / "ours-unmarked.out.json.answer").read_text(encoding="utf-8") == lab.MARK_FAILED, "the executor was answered that the mark failed"
    assert json.loads((report / "runs" / "ours-unmarked.out.json").read_text(encoding="utf-8"))["launch"]["ok"] is False


@pytest.mark.parametrize("side, road", [("retail", PROXY_ROAD), ("ours", {"kind": "direct"}), ("ours-remote", PROXY_ROAD)])
def test_a_run_that_has_no_road_of_ours_in_process_has_no_channel_and_never_asks(tmp_path, monkeypatch, side, road):
    _child(monkeypatch, "import sys; open(sys.argv[1], 'w').write('{\"side\": \"ours\", \"name\": \"ok\", \"launch\": {\"ok\": true}, \"errors\": []}')")
    monkeypatch.setenv(matrix.REPORT_VARIABLE, str(tmp_path / "report"))
    world = _world(tmp_path)
    events: List[str] = []
    world.proxy_servers = [_Proxies(events)]
    e2e.execute(world, "%s-plain" % side, matrix.EXECUTOR_CELLS, side, {"name": "ok", "road": road}, "cli46", [], watch=False)
    assert events == ["reset"], events
    assert "mark_channel" not in json.loads((world.work / "runs" / ("%s-plain.case.json" % side)).read_text(encoding="utf-8"))


class _Out:
    def __init__(self) -> None:
        self.text = ""

    def write(self, text: str) -> None:
        self.text += text

    def flush(self) -> None:
        pass


class _In:
    def __init__(self, text: str) -> None:
        self.text = text

    def readline(self) -> str:
        line, _, self.text = self.text.partition("\n")
        return line


@pytest.mark.parametrize("said, failed", [(lab.MARK_ANSWER + "\n", False), (lab.MARK_FAILED + "\n", True), ("", True)])
def test_the_executor_writes_its_request_and_waits_for_the_line_of_its_parent(said, failed):
    out = _Out()
    if failed:
        with pytest.raises(lab.LabError, match="the parent answered the request for a mark with"):
            cells.ask_for_mark(out, _In(said), 30.0)
    else:
        cells.ask_for_mark(out, _In(said), 30.0)
    assert out.text == lab.MARK_REQUEST + "\n", "the request is one line, alone"


def test_the_case_has_a_mark_channel_only_where_the_run_can_ask():
    assert cells.parse_case({"name": "x"}, "ours")["mark_channel"] is False, "a case without the key (the executor run by hand) has no channel"
    on = {"name": "x", "road": PROXY_ROAD, "mark_channel": True}
    assert cells.parse_case(on, "ours")["mark_channel"] is True
    for side, road in (("retail", PROXY_ROAD), ("ours-remote", PROXY_ROAD), ("ours", {"kind": "direct"})):
        with pytest.raises(cells.CaseError, match="mark_channel"):
            cells.parse_case(dict(on, road=road), side)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the launch that reads the prefs of ours

def test_the_launch_that_reads_the_prefs_has_a_deadline_of_its_own_and_both_deadlines_fit_in_every_dualstack_job():
    """The launch comes before the run, so a job can be asked to cut both: the deadline of the one and of the other, summed, is below the work limit of every leg (780 s against 900 s), and a hang of either is named here."""
    prefs = getattr(e2e, "PREFS_DEADLINE_S", None)
    assert prefs is not None, "the e2e module has no deadline of its own for the launch that reads the prefs of ours"
    assert 0 < prefs < e2e.CASE_DEADLINE_S, "the launch of a browser that reads one value is shorter than a run: %s against %s" % (prefs, e2e.CASE_DEADLINE_S)
    for row in LEG_ROWS:
        assert prefs + e2e.CASE_DEADLINE_S < _leg_work_s(row), "%s: the launch (%.0f s) and the run (%.0f s) may both be cut, and the work of the leg has %d s" % (row["id"], prefs, e2e.CASE_DEADLINE_S, _leg_work_s(row))


def test_the_records_of_a_connection_accepted_before_the_run_are_not_the_runs_even_when_they_arrive_after_its_mark(tmp_path):
    """The launch that reads the prefs of ours ends before the run begins, and a request of one of its connections that the server reads after the mark is of that launch: the slice is by arrival order and by connection, not by the moment of a write."""
    world = _world(tmp_path)
    log = world.services_log

    def write(*records: Dict[str, Any]) -> None:
        with open(log, "a", encoding="utf-8") as out:
            for record in records:
                out.write(json.dumps(record) + "\n")

    write({"service": "site", "event": "accept", "conn": 1}, {"service": "site", "event": "handshake", "conn": 1})
    marks = world.marks()
    write({"service": "site", "event": "request", "conn": 1, "path": "/late"}, {"service": "hint", "event": "accept", "conn": 1}, {"service": "site", "event": "accept", "conn": 2},
          {"service": "site", "event": "request", "conn": 2, "path": "/family"}, {"service": "site", "event": "datagram", "client": "cli46"})
    seen = [(r["service"], r.get("conn"), r["event"]) for r in world.since(marks, log)]
    assert seen == [("hint", 1, "accept"), ("site", 2, "accept"), ("site", 2, "request"), ("site", None, "datagram")], "the late request of the connection 1 of the site is not the run's; the same number at another service is another connection: %s" % seen


def _answer_written(monkeypatch: pytest.MonkeyPatch, text: Any, code: int = 0) -> None:
    """``read_build_prefs`` starts the command ``prefs``: a stand-in that writes ``text`` (None: nothing) to the ``--out`` file it is given and ends with ``code``."""
    class Command:
        def __init__(self, argv: List[str], **kwargs: Any) -> None:
            self.pid, self.returncode = 0, code
            if text is not None:
                Path(argv[argv.index("--out") + 1]).write_text(text, encoding="utf-8")

        def communicate(self, timeout: Any = None) -> Any:
            return None, None

    monkeypatch.setattr(e2e.subprocess, "Popen", Command)


PREF = "network.http.http3.idle_timeout"


@pytest.mark.parametrize("text, code, reason", [
    pytest.param('{"build_prefs": {"network.http.http3.id', 0, "cannot be read", id="the-answer-was-cut"),
    pytest.param("[]", 0, "has not the shape", id="the-answer-is-not-an-object"),
    pytest.param(None, 3, "exited 3 and wrote no answer", id="no-answer"),
    pytest.param('{"build_prefs": {}, "errors": []}', 0, "has no entry for " + PREF, id="the-answer-lacks-the-pref"),
])
def test_an_answer_of_the_command_that_reads_the_prefs_that_is_cut_or_missing_is_unmeasured_with_its_reason_and_never_an_exception(monkeypatch, tmp_path, text, code, reason):
    _answer_written(monkeypatch, text, code)
    world = _world(tmp_path)
    case = {"read_prefs": [PREF]}
    answer = e2e.read_build_prefs(world, "ours-x", "ours", case, tmp_path / "case.json", tmp_path, "cli46")
    assert answer["build_prefs"][PREF]["value"] == cells.UNMEASURED, "no value of the browser was read: %s" % answer
    assert len(answer["errors"]) == 1 and reason in answer["errors"][0], answer["errors"]
    assert isinstance(answer["seconds"], float), "the duration of the launch that reads the prefs is a measure the record carries, in each way the command ends: %s" % answer
