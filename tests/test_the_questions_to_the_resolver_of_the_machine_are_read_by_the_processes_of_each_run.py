"""The questions the processes of a run put to the resolver of the machine are read by process, behind a proxy at the launch, and ours is judged against retail through the same proxy (``_dualstack_machine_resolver``, the column ``machine.questions``).

What is held, with no browser, no lab and no event log of Windows:

* THE VERDICT of a cell, by NAME: a destination of the load (or any name that is neither the proxy's nor of the background) that ours asks and retail through the same proxy does not is a difference (presence); a name of the background of Firefox is reported and never judged; the name of
  the proxy is judged by COUNT, ``ours <= retail + the lookups the core declares`` (one for each type, A and AAAA, for each measure of the exit of the run), on Windows the browser against retail and the core against the lookups, apart; a name that only retail asks is no finding;
  a run of ours that could not be read is not measured; a run of retail that could not be read is a problem of the reference; a cell with no proxy at its launch, or with no retail through the same proxy, reads nothing;
* WHAT THE CELL SAYS: its destinations and, from its roads, the names with which its proxy is given and the measures of the exit made at them (``machine_expectation``);
* THE READING on Windows: the events of the DNS client (the name, the type, the process in the header), the processes of the run (a child whose parent ended stays in it) and the record of a run, whose guard turns a reading that could
  not see a question at all into a lab error and never into an empty list; a number that the system gave again is read by the time of the event: who had it then, a process of the run or not;
* THE READING on Linux: the questions of the client of the run in the log of the resolver of its network, the probe left out.
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import subprocess
import sys
import types
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

import _dualstack_matrix as m
import _dualstack_services as services

pytestmark = pytest.mark.unit

SITE_PORT, HINT_PORT, STUN_PORT, ECHO_PORT, PLAIN_PORT, PLAIN_PAGE_PORT = 40001, 443, 40002, 40003, 40004, 40005
COLUMN = "machine.questions"
EXTRA = "aus5.mozilla.org/A"
SHARED = "dual.test/A"
HARNESS = 4000
#: What a difference of the class ``other`` (and, with ``destination``, a destination) says: the name, the counts of ours and what retail asked.
OTHER_MESSAGE = "machine.questions other %s: ours asked it (%s) and retail through the same proxy did not (retail asked: %s)"
DESTINATION_MESSAGE = "machine.questions destination %s: ours asked it (%s) and retail through the same proxy did not (retail asked: %s)"
#: What a difference of a destination that only retail asks says: the name and nothing that varies from run to run (the known file declares it by this text; the readings of the cell have what each asked and how many times). The next, of the types, names the types and the numbers of ours and of retail.
ONLY_RETAIL_MESSAGE = "machine.questions destination %s: ours did not ask it and retail through the same proxy did"
#: What a difference says when the road of the cell says that ours does not ask a name and ours asks it, and when it says that retail asks it and retail did not: the name and the rule of the road, nothing that varies from run to run.
ASKED_BEYOND_THE_ROAD_MESSAGE = "machine.questions destination %s: ours asked it, which the road of the cell says it does not (%s)"
NOT_ASKED_BY_RETAIL_MESSAGE = "machine.questions destination %s: retail through the same proxy did not ask it, which the road of the cell says it does (%s)"
TYPES_MESSAGE = "machine.questions destination %s: the types differ, ours asked it with %s (%s) and retail through the same proxy with %s (%s)"


def machine_resolver():
    import _dualstack_machine_resolver as found
    return found


def fake_ports() -> m.Ports:
    return m.Ports(SITE_PORT, HINT_PORT, STUN_PORT, ECHO_PORT, {r.name: ("192.0.2.1", 41000 + n) for n, r in enumerate(m.all_roads())}, PLAIN_PORT, PLAIN_PAGE_PORT)


def reading(questions: List[str], lab_error: Optional[str] = None) -> Dict[str, Any]:
    return {"questions": questions, "probe": "p0123456789ab.machine-resolver-probe.test", "lab_error": lab_error, "other": []}


def record(machine: Any = None) -> Dict[str, Any]:
    """The record of a run that loaded the dual name over IPv4 and HTTP/2, with the reading of its questions to the resolver of the machine when there is one."""
    found = {"side": "ours", "case": "x", "launch": {"ok": True, "error": None}, "webrtc": None, "session": None, "errors": [], "prefs_that_differ": {},
             "visits": [{"context": "default", "dest": "dual", "n": 1, "outcome": "ok", "family": 4, "protocol": "h2", "next_hop": "h2"}]}
    if machine is not None:
        found["machine_resolver"] = machine
    return found


def run(machine: Any = None, **logs: Any) -> m.RunData:
    return m.RunData(record(machine), proxy_log=logs.pop("proxy_log", []), **logs)


def names_only_ours(machine: Any, proxy: str = "x") -> m.RunData:
    """Ours behind the proxy that takes names only: the dual name loaded and the exit asked through the proxy, as the outcome of the cell reads it. ``proxy`` is the name of the road the double of the leg served (the outcome reads the records of the road of the cell)."""
    rows = [{"proxy": proxy, "type": "http", "command": "CONNECT", "target_kind": "name", "target": "echo.test", "port": services.HTTPS_PORT, "outcome": "ok"},
            {"proxy": proxy, "type": "http", "command": "CONNECT", "target_kind": "name", "target": "dual.test", "port": SITE_PORT, "outcome": "ok"}]
    return run(machine, proxy_log=rows, echo_log=[{"service": "echo", "family": 4}])


def judged(cell: m.Cell, ours: m.RunData, retail: Optional[m.RunData]) -> m.CellResult:
    references = {cell.ref_outcome.id: retail} if retail is not None and cell.ref_outcome is not None else {}
    return m.judge_cell(cell, ours, references, fake_ports(), lambda address: None)


def asked_by(result: m.CellResult) -> List[str]:
    return [d.signature for d in result.differences if d.column == COLUMN]


def test_a_question_ours_asks_the_resolver_of_the_machine_that_retail_through_the_same_proxy_does_not_is_a_difference():
    cell = m.cell_by_id("socks5-names-only")
    assert cell.road is not None and cell.ref_outcome is not None
    result = judged(cell, names_only_ours(reading([SHARED, EXTRA])), run(reading([SHARED])))
    assert asked_by(result) == [OTHER_MESSAGE % ("aus5.mozilla.org", "all A:1", SHARED)], result
    assert result.readings_ours[COLUMN] == "%s,%s" % (SHARED, EXTRA) and result.readings_retail[COLUMN] == SHARED


# ---------------------------------------------------------------------------------------------------------------------------------------------- the verdict of a cell

def test_a_question_only_retail_asks_and_the_same_questions_are_no_difference():
    cell = m.cell_by_id("socks5-names-only")
    assert asked_by(judged(cell, names_only_ours(reading([SHARED])), run(reading([SHARED, EXTRA])))) == []
    assert asked_by(judged(cell, names_only_ours(reading([SHARED])), run(reading([SHARED])))) == []
    none = judged(cell, names_only_ours(reading([])), run(reading([])))
    assert asked_by(none) == [] and none.readings_ours[COLUMN] == none.readings_retail[COLUMN] == "none"


def test_a_run_of_ours_whose_questions_were_not_read_is_not_measured_and_one_of_retail_is_a_problem_of_the_reference():
    cell = m.cell_by_id("socks5-names-only")
    cut = judged(cell, names_only_ours(reading([], "no event carries the name")), run(reading([SHARED])))
    assert [(d.column, d.unmeasured) for d in cut.differences if d.column == COLUMN] == [(COLUMN, True)] and "no event carries the name" in cut.differences[-1].signature
    absent = judged(cell, names_only_ours(None), run(reading([SHARED])))
    assert [d.unmeasured for d in absent.differences if d.column == COLUMN] == [True]
    broken = judged(cell, names_only_ours(reading([SHARED])), run(reading([], "the tree holds only its root")))
    assert asked_by(broken) == [] and [p for p in broken.reference_problems if "lab error, no finding about ours" in p and "the tree holds only its root" in p] != []
    never = judged(cell, names_only_ours(reading([SHARED])), run(None))
    assert [p for p in never.reference_problems if "lab error, no finding about ours" in p] != [] and asked_by(never) == []


def test_a_cell_with_no_proxy_at_its_launch_or_no_retail_through_the_same_proxy_reads_no_question_of_the_machine():
    direct = m.cell_by_id("direct-cli46")
    assert direct.road is None
    result = m.judge_cell(direct, run(reading([EXTRA])), {}, fake_ports(), lambda address: None)
    assert asked_by(result) == [] and COLUMN not in result.readings_ours and COLUMN not in result.readings_retail
    cell = m.cell_by_id("socks5-names-only")
    without = dataclasses.replace(cell, ref_outcome=None, unreachable=())
    result = m.judge_cell(without, names_only_ours(reading([EXTRA])), {}, fake_ports(), lambda address: None)
    assert asked_by(result) == [] and COLUMN not in result.readings_ours


# ---------------------------------------------------------------------------------------------------------------------------------------------- the event log of Windows

EVENT = ('<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System><Provider Name="Microsoft-Windows-DNS-Client"/><EventID>%d</EventID><EventRecordID>%d</EventRecordID>'
         '<Execution ProcessID="%d" ThreadID="9"/><Channel>Microsoft-Windows-DNS-Client/Operational</Channel></System><EventData><Data Name="QueryName">%s</Data><Data Name="QueryType">%d</Data></EventData></Event>')


def test_the_events_of_the_dns_client_are_read_as_the_name_the_type_and_the_process_in_the_header():
    found = machine_resolver()
    text = EVENT % (3006, 17, 812, "Dual.Test.", 1) + EVENT % (3006, 18, 4242, "aus5.mozilla.org", 28) + EVENT % (3008, 19, 812, "dual.test", 1) + EVENT % (3006, 20, 4242, "h.test", 65) + EVENT % (3006, 21, 4242, "x.test", 99)
    assert found.queries_of(found.parse_events(text)) == [{"name": "dual.test", "type": "A", "pid": 812, "record": 17, "time": None}, {"name": "aus5.mozilla.org", "type": "AAAA", "pid": 4242, "record": 18, "time": None},
                                                          {"name": "h.test", "type": "HTTPS", "pid": 4242, "record": 20, "time": None}, {"name": "x.test", "type": "TYPE99", "pid": 4242, "record": 21, "time": None}]
    assert found.parse_events("") == [] and found.parse_events("<?xml version='1.0'?>\n") == []


def test_the_state_of_the_channel_is_read_from_wevtutil():
    found = machine_resolver()
    assert found.channel_state("name: x\nenabled: true\nretention: false\nmaxSize: 1052672\n") == {"enabled": True, "max_size": 1052672}
    assert found.channel_state("enabled: false\nmaxSize: 5") == {"enabled": False, "max_size": 5}
    with pytest.raises(found.lab.LabError, match="maxSize"):
        found.channel_state("name: x\n")


def test_the_name_of_the_probe_exists_once_and_is_told_from_any_other():
    found = machine_resolver()
    names = {found.probe_name() for _ in range(20)}
    assert len(names) == 20 and all(found.is_probe(n) and found.is_probe(n.upper() + ".") for n in names)
    assert not found.is_probe("dual.test") and not found.is_probe("p0123456789ab.other.test") and not found.is_probe("x" + found.probe_name())


# ---------------------------------------------------------------------------------------------------------------------------------------------- the processes of a run

def snapshot(*rows):
    return list(rows)


def test_the_processes_of_a_run_are_its_root_and_every_descendant_even_when_a_parent_ended():
    found = machine_resolver()
    reading_now = [snapshot((100, 1, "python.exe", 10.0), (200, 100, "firefox.exe", 11.0), (777, 1, "svchost.exe", 5.0))]      # the launcher, still alive
    tree = found.ProcessTree(100, read=lambda: reading_now[0])
    tree.observe()
    reading_now[0] = snapshot((100, 1, "python.exe", 10.0), (300, 200, "firefox.exe", 12.0), (777, 1, "svchost.exe", 5.0))      # the launcher has ended: its child is an orphan of it
    tree.observe()
    reading_now[0] = snapshot((100, 1, "python.exe", 10.0), (400, 300, "firefox.exe", 13.0), (500, 400, "firefox.exe", 13.5), (777, 1, "svchost.exe", 5.0), (900, 800, "other.exe", 14.0))
    assert tree.stop() == {100: "python.exe", 200: "firefox.exe", 300: "firefox.exe", 400: "firefox.exe", 500: "firefox.exe"}, "a process that is not below the root is not of the run"


def test_a_process_that_reuses_the_pid_of_an_ended_parent_but_is_older_than_it_is_not_taken_for_its_child():
    found = machine_resolver()
    reading_now = [snapshot((100, 1, "python.exe", 10.0), (200, 100, "launcher.exe", 11.0))]
    tree = found.ProcessTree(100, read=lambda: reading_now[0])
    tree.observe()
    reading_now[0] = snapshot((600, 200, "unrelated.exe", 3.0))
    assert 600 not in tree.stop()


def test_the_reader_runs_in_a_thread_and_stop_gives_the_pid_and_the_name_of_each_process():
    found = machine_resolver()
    tree = found.ProcessTree(100, read=lambda: snapshot((100, 1, "python.exe", 10.0), (200, 100, "firefox.exe", 11.0), (300, 200, "firefox.exe", 12.0), (777, 1, "svchost.exe", 5.0)))
    tree.start()
    assert tree.stop() == {100: "python.exe", 200: "firefox.exe", 300: "firefox.exe"}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the record of a run on Windows

PROBE = "p0123456789ab.machine-resolver-probe.test"
TREE = {100: "python.exe", 200: "firefox.exe", 300: "firefox.exe"}


def question(name: str, kind: str, pid: int, record_id: int = 1) -> Dict[str, Any]:
    return {"name": name, "type": kind, "pid": pid, "record": record_id}


def events(*more: Dict[str, Any], probe_pid: int = HARNESS) -> List[Dict[str, Any]]:
    return [question(PROBE, "A", probe_pid), question(PROBE, "AAAA", probe_pid)] + list(more)


def lab_dns(*names: str) -> List[Dict[str, Any]]:
    return [{"name": name, "type": "A", "client": "unknown"} for name in names]


def windows(found_events, tree=TREE, probe_slice=None):
    return machine_resolver().windows_record(found_events, tree, HARNESS, PROBE, lab_dns(PROBE) if probe_slice is None else probe_slice)


def test_the_questions_of_the_processes_of_the_run_are_counted_the_others_are_only_reported_and_the_probe_is_left_out():
    sought = windows(events(question("dual.test", "A", 300), question("dual.test", "AAAA", 300), question("dual.test", "A", 200), question("aus5.mozilla.org", "A", 888), question("dual.test", "A", 4)))
    assert sought["lab_error"] is None and sought["probe"] == PROBE
    assert sought["questions"] == ["dual.test/A", "dual.test/AAAA"], "once each, sorted, no probe"
    assert sought["other"] == ["aus5.mozilla.org/A 888", "dual.test/A 4"]


def test_the_name_of_a_process_outside_the_run_is_told_when_it_is_known():
    found = machine_resolver()
    sought = found.windows_record(events(question("aus5.mozilla.org", "A", 888)), TREE, HARNESS, PROBE, lab_dns(PROBE), lambda pid: "svchost.exe" if pid == 888 else None)
    assert sought["other"] == ["aus5.mozilla.org/A 888 svchost.exe"] and sought["questions"] == []


def test_a_reading_that_could_not_see_the_question_of_the_test_is_a_lab_error_and_never_an_empty_list():
    nothing = windows([question("dual.test", "A", 300)])
    assert nothing["lab_error"] is not None and "no event 3006" in nothing["lab_error"] and PROBE in nothing["lab_error"]
    service = windows([question(PROBE, "A", 1288), question("dual.test", "A", 300)])
    assert service["lab_error"] is not None and "1288" in service["lab_error"] and str(HARNESS) in service["lab_error"], "it says which process id the events carry"
    unseen = windows(events(question("dual.test", "A", 300)), probe_slice=lab_dns("dual.test"))
    assert unseen["lab_error"] is not None and "lab's DNS" in unseen["lab_error"]
    root_only = windows(events(question("dual.test", "A", 100)), tree={100: "python.exe"})
    assert root_only["lab_error"] is not None and "no process of the browser" in root_only["lab_error"]
    empty = windows(events(), tree={})
    assert empty["lab_error"] is not None


def test_a_probe_found_in_the_lab_dns_with_a_dot_or_a_case_is_the_same_name():
    sought = windows(events(), probe_slice=[{"name": PROBE.upper() + ".", "type": "A", "client": "unknown"}])
    assert sought["lab_error"] is None and sought["questions"] == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- a number that the system gives again

ROOT, GIVEN_AGAIN = 100, 500
TELEMETRY = ["firefox", "--backgroundtask", "pingsender", "https://incoming.telemetry.mozilla.org/x", "ping1"]
BROWSING = ["firefox", "-no-remote", "-profile", "P", "-juggler-pipe"]


class Machine:
    """The processes of a machine as the reader sees them: ``rows`` ``(pid, ppid, name, created)`` and the command line of each pid now."""

    def __init__(self) -> None:
        self.rows: List[Any] = [(ROOT, 1, "python.exe", 10.0)]
        self.lines: Dict[int, List[str]] = {}

    def born(self, pid: int, ppid: int, name: str, created: float, line: Optional[List[str]] = None) -> None:
        self.rows = [r for r in self.rows if r[0] != pid] + [(pid, ppid, name, created)]
        self.lines[pid] = line or []

    def ends(self, pid: int) -> None:
        self.rows = [r for r in self.rows if r[0] != pid]

    def tree(self, **more: Any) -> Any:
        return machine_resolver().ProcessTree(ROOT, read=lambda: list(self.rows), read_command=lambda pid: self.lines.get(pid), **more)


def asked_at(name: str, kind: str, pid: int, at: Optional[float], flagged: bool = False) -> Dict[str, Any]:
    return dict(question(name, kind, pid), time=at, options=machine_resolver().DONT_RESET_TTL_VALUES if flagged else 0)


def read_of(tree_read: Any, roles: Any, *asked: Dict[str, Any]) -> Dict[str, Any]:
    probe = [asked_at(PROBE, "A", HARNESS, 20.0)]
    return machine_resolver().windows_record(probe + list(asked), tree_read, HARNESS, PROBE, lab_dns(PROBE), roles=roles)


def stopped(tree: Any) -> Any:
    found = tree.stop()
    return found, tree.roles()


def test_the_questions_of_a_telemetry_process_of_the_cell_before_are_not_read_as_the_browser_that_took_its_number():
    """The red of job 157333078833, cell ``by-name-socks5-udp``: a telemetry process of the cell before asked for the gateway (A and AAAA with no flag, one question of the TTL), its events came into the channel after the mark, and its number went to a process of the new browser."""
    machine = Machine()
    machine.born(200, ROOT, "firefox.exe", 11.0, BROWSING)
    tree = machine.tree()
    tree.observe()
    machine.born(GIVEN_AGAIN, 200, "firefox.exe", 40.0, ["firefox", "-contentproc", "socket"])      # born after the telemetry process asked
    tree.observe()
    read, roles = stopped(tree)
    gateway = "multi-gateway.test"

    def lookups(at: float, entries: int) -> List[Dict[str, Any]]:
        """The events of one entry of the cache of each of A and AAAA and ``entries - 1`` renewals: two with no flag and one with it, then one of each."""
        return [asked_at(gateway, kind, GIVEN_AGAIN, at, flagged) for kind in ("A", "AAAA") for flagged in [False, False, True] + [False, True] * (entries - 1)]

    sought = read_of(read, roles, *(lookups(30.0, 1) + lookups(41.0, 2)))
    assert sought["counts"]["browser"] == {gateway + "/A": 1, gateway + "/AAAA": 1}, sought["counts"]
    assert sought["ttl"] == {"browser": {gateway + "/A": 2, gateway + "/AAAA": 2}}, sought["ttl"]
    assert sought["other"] == [gateway + "/A %d" % GIVEN_AGAIN, gateway + "/AAAA %d" % GIVEN_AGAIN] and sought["lab_error"] is None
    assert sought.get("kept_out_by_birth") == ["%s/%s %d: 10.000 s before the birth of firefox.exe" % (gateway, kind, GIVEN_AGAIN) for kind in ("A", "A", "A", "AAAA", "AAAA", "AAAA")]


def test_a_number_that_goes_from_a_browser_to_a_telemetry_process_of_the_run_is_read_by_the_life_of_each_event():
    machine = Machine()
    machine.born(200, ROOT, "firefox.exe", 11.0, BROWSING)
    machine.born(GIVEN_AGAIN, 200, "firefox.exe", 12.0, ["firefox", "-contentproc", "tab"])
    tree = machine.tree()
    tree.observe()
    machine.born(GIVEN_AGAIN, 200, "firefox.exe", 30.0, TELEMETRY)
    tree.observe()
    read, roles = stopped(tree)
    sought = read_of(read, roles, asked_at("early.test", "A", GIVEN_AGAIN, 15.0), asked_at("late.test", "A", GIVEN_AGAIN, 31.0))
    assert sought["counts"]["browser"] == {"early.test/A": 1}, sought["counts"]
    assert sought["counts"].get("ping") == {"late.test/A": 1}, sought["counts"]
    assert tree.processes() == {machine_resolver().ROLE_PING: 1, machine_resolver().ROLE_GENERATOR: 0}


def test_a_number_that_goes_to_a_program_outside_the_run_takes_its_later_questions_out_of_the_run():
    machine = Machine()
    machine.born(200, ROOT, "firefox.exe", 11.0, BROWSING)
    machine.born(GIVEN_AGAIN, 200, "firefox.exe", 12.0, ["firefox", "-contentproc", "tab"])
    tree = machine.tree()
    tree.observe()
    machine.born(GIVEN_AGAIN, 1, "updater.exe", 30.0)
    tree.observe()
    read, roles = stopped(tree)
    sought = read_of(read, roles, asked_at("early.test", "A", GIVEN_AGAIN, 15.0), asked_at("late.test", "A", GIVEN_AGAIN, 31.0))
    assert sought["counts"]["browser"] == {"early.test/A": 1}, sought["counts"]
    assert sought["other"] == ["late.test/A %d updater.exe" % GIVEN_AGAIN] and sought["questions"] == ["early.test/A"], sought


def test_the_children_of_both_lives_of_a_number_of_the_run_are_of_the_run():
    machine = Machine()
    machine.born(GIVEN_AGAIN, ROOT, "firefox.exe", 11.0, TELEMETRY)
    machine.born(600, GIVEN_AGAIN, "firefox.exe", 12.0, BROWSING)
    tree = machine.tree()
    tree.observe()
    machine.born(GIVEN_AGAIN, ROOT, "firefox.exe", 30.0, TELEMETRY)
    machine.born(700, GIVEN_AGAIN, "firefox.exe", 31.0, BROWSING)
    tree.observe()
    read, roles = stopped(tree)
    assert sorted(read) == [ROOT, GIVEN_AGAIN, 600, 700]
    assert tree.processes() == {machine_resolver().ROLE_PING: 2, machine_resolver().ROLE_GENERATOR: 0}, "both lives of the number are processes of the run"


def test_an_event_with_no_time_of_a_number_of_a_tree_with_its_lives_is_a_lab_error():
    machine = Machine()
    machine.born(200, ROOT, "firefox.exe", 11.0, BROWSING)
    tree = machine.tree()
    tree.observe()
    read, roles = stopped(tree)
    sought = read_of(read, roles, asked_at("dual.test", "A", 200, None))
    assert sought["lab_error"] is not None and "says no time" in sought["lab_error"] and "200" in sought["lab_error"], sought
    assert sought["questions"] == []


def test_the_time_of_an_event_is_read_from_time_created():
    found = machine_resolver()
    text = (EVENT % (3006, 17, 812, "dual.test", 1)).replace("<Channel>", "<TimeCreated SystemTime='2026-12-22T10:11:12.5000000Z'/><Channel>")
    assert found.parse_events(text)[0].get("time") == 1797934272.5
    assert found.queries_of(found.parse_events(text))[0].get("time") == 1797934272.5
    assert found.parse_events(EVENT % (3006, 18, 812, "dual.test", 1))[0].get("time", "no key") is None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the record of a run on Linux

def row(name: str, kind: str, client: str = "clipx") -> Dict[str, Any]:
    return {"name": name, "type": kind, "client": client}


def test_the_questions_of_a_run_on_linux_are_those_of_its_client_at_the_resolver_of_its_network_and_the_probe_is_left_out():
    found = machine_resolver()
    trap = [row(PROBE, "A"), row(PROBE, "AAAA"), row("dual.test", "A"), row("Dual.Test.", "A"), row("aus5.mozilla.org", "AAAA"), row("elsewhere.test", "A", "cli46")]
    sought = found.linux_record(trap, "clipx", PROBE)
    assert sought == {"questions": ["aus5.mozilla.org/AAAA", "dual.test/A"], "counts": {"all": {"aus5.mozilla.org/AAAA": 1, "dual.test/A": 2}}, "probe": PROBE, "lab_error": None, "other": []}
    on_lab_dns = found.linux_record([row(PROBE, "A", "cli46"), row("dual.test", "A", "cli46"), row("x.test", "A", "clipx")], "cli46", PROBE)
    assert on_lab_dns["questions"] == ["dual.test/A"] and on_lab_dns["lab_error"] is None


def test_a_run_on_linux_whose_probe_is_not_in_the_log_of_its_client_is_a_lab_error():
    found = machine_resolver()
    for log in ([], [row("dual.test", "A")], [row(PROBE, "A", "cli46"), row("dual.test", "A")]):
        sought = found.linux_record(log, "clipx", PROBE)
        assert sought["lab_error"] is not None and PROBE in sought["lab_error"] and sought["questions"] == [], log


# ---------------------------------------------------------------------------------------------------------------------------------------------- the check

def test_the_check_reads_what_ours_asks_beyond_retail_and_nothing_else():
    found = machine_resolver()
    differences, problems, mine, theirs = found.check(reading([SHARED, EXTRA]), reading([SHARED]))
    assert [d.signature for d in differences] == [OTHER_MESSAGE % ("aus5.mozilla.org", "all A:1", SHARED)] and problems == []
    assert (mine[COLUMN], theirs[COLUMN]) == ("%s,%s" % (SHARED, EXTRA), SHARED)
    assert found.check(reading([SHARED]), reading([SHARED, EXTRA]))[0] == [] and found.check(reading([SHARED]), reading([SHARED]))[0] == []
    assert found.check(reading([]), reading([]))[2:] == ({COLUMN: "none", COLUMN + ".count": "none"}, {COLUMN: "none", COLUMN + ".count": "none"})
    assert found.check(reading([EXTRA]), reading([]))[3][COLUMN] == "none" and len(found.check(reading([EXTRA]), reading([]))[0]) == 1


def test_the_check_says_not_measured_for_ours_and_lab_error_for_retail():
    found = machine_resolver()
    differences, problems, mine, theirs = found.check(reading([], "cut"), reading([SHARED]))
    assert [(d.column, d.unmeasured) for d in differences] == [(COLUMN, True)] and problems == [] and mine[COLUMN] == m.UNMEASURED and theirs[COLUMN] == SHARED
    assert [d.unmeasured for d in found.check(None, reading([SHARED]))[0]] == [True]
    differences, problems, mine, theirs = found.check(reading([EXTRA]), reading([], "cut"))
    assert differences == [] and len(problems) == 1 and problems[0].startswith("lab error, no finding about ours: ") and "cut" in problems[0] and theirs[COLUMN] == m.UNMEASURED
    assert len(found.check(reading([EXTRA]), None)[1]) == 1


# ---------------------------------------------------------------------------------------------------------------------------------------------- the numbers, by the core and by the browser

def test_the_events_of_each_pair_are_counted_apart_for_the_browser_and_the_core_and_the_probe_and_the_other_processes_are_not():
    tree = {100: "python.exe", 200: "Firefox.exe", 300: "firefox.exe", 400: "python.exe"}
    counted = windows(events(question("dual.test", "A", 200), question("dual.test", "A", 300), question("dual.test", "AAAA", 200), question("dual.test", "A", 100), question("aus5.mozilla.org", "A", 400),
                             question("aus5.mozilla.org", "A", 400), question("aus5.mozilla.org", "A", 777)), tree=tree)
    assert counted["lab_error"] is None and counted["questions"] == ["aus5.mozilla.org/A", "dual.test/A", "dual.test/AAAA"], "the questions are the pairs, as before"
    assert counted["counts"] == {"browser": {"dual.test/A": 2, "dual.test/AAAA": 1}, "core": {"dual.test/A": 1, "aus5.mozilla.org/A": 2}}, "the probe and the process outside the tree are in no count"
    assert counted["other"] == ["aus5.mozilla.org/A 777"]


def test_the_counts_of_a_run_on_linux_are_one_group_because_the_client_of_a_network_does_not_tell_the_core_from_the_browser():
    found = machine_resolver()
    sought = found.linux_record([row(PROBE, "A"), row("dual.test", "A"), row("dual.test", "A"), row("dual.test", "AAAA"), row("elsewhere.test", "A", "cli46")], "clipx", PROBE)
    assert sought["counts"] == {"all": {"dual.test/A": 2, "dual.test/AAAA": 1}} and sought["questions"] == ["dual.test/A", "dual.test/AAAA"]
    assert found.failed_record(PROBE, "cut")["counts"] == {}


def test_the_number_of_times_a_pair_is_asked_is_reported_beside_the_column_and_never_judged():
    found = machine_resolver()

    def counted(**groups: Dict[str, int]) -> Dict[str, Any]:
        return dict(reading(sorted({pair for group in groups.values() for pair in group})), counts=groups)

    ours = counted(browser={"dual.test/A": 5}, core={"c.test/A": 25})
    differences, problems, mine, theirs = found.check(ours, counted(browser={"dual.test/A": 1}, core={"c.test/A": 1}))
    assert differences == [] and problems == [], "five events of a pair that retail asks once are no difference"
    assert mine[COLUMN + ".count"] == "browser dual.test/A:5; core c.test/A:25" and theirs[COLUMN + ".count"] == "browser dual.test/A:1; core c.test/A:1"
    both = found.check(counted(browser={"b/AAAA": 1, "a/A": 3}), counted(all={"x.test/A": 2}))
    assert both[2][COLUMN + ".count"] == "browser a/A:3,b/AAAA:1" and both[3][COLUMN + ".count"] == "all x.test/A:2", "the pairs are sorted"
    assert found.check(reading([]), reading([]))[2][COLUMN + ".count"] == "none"
    differences, problems, mine, theirs = found.check(reading([], "cut"), reading([], "cut"))
    assert mine[COLUMN + ".count"] == theirs[COLUMN + ".count"] == m.UNMEASURED
    assert found.check(None, None)[2][COLUMN + ".count"] == m.UNMEASURED


# ---------------------------------------------------------------------------------------------------------------------------------------------- the tree that does not see the browser, and the other columns of the cell

def test_a_tree_with_the_executor_and_a_child_but_no_process_of_the_browser_is_a_lab_error_and_one_with_it_is_not():
    blind = windows(events(question("dual.test", "A", 150)), tree={100: "python.exe", 150: "conhost.exe"})
    assert blind["lab_error"] is not None and "no process of the browser" in blind["lab_error"] and "150 conhost.exe" in blind["lab_error"], "the message lists the processes of the tree"
    seen = windows(events(question("dual.test", "A", 150)), tree={100: "python.exe", 150: "Firefox.exe"})
    assert seen["lab_error"] is None and seen["questions"] == ["dual.test/A"]


def test_a_difference_of_the_questions_to_the_resolver_of_the_machine_does_not_stop_the_comparison_of_the_other_columns_of_the_cell():
    cell = m.cell_by_id("socks5-names-only")
    assert cell.ref_family is not None
    declared = m.declared_family(cell.ref_family)      # ours is read against the family the condition of the home line declares, and retail on that line is read on it (``family_by_the_condition``)
    assert declared == 4
    home = {ref.id: m.RunData(record_of_families(cell, declared)) for ref in (cell.ref_family, cell.ref_udp) if ref is not None}
    ours = names_only_ours(reading([SHARED, EXTRA]), cell.road.name)
    ours.record["visits"] = record_of_families(cell, 6)["visits"]
    retail = run(reading([SHARED]), proxy_log=names_only_ours(None, cell.road.name).proxy_log)      # the double of the leg of retail served the CONNECT by the name of the page, as the outcome of the cell reads it
    for leg in (ours, retail):      # the outcome reads the timing of the navigation of the page (the phase of its lookup): a browser given the name makes no lookup of its own
        leg.record["visits"][0]["timing"] = {"navigation": {"fetchStart": 10, "domainLookupStart": 10, "domainLookupEnd": 10, "connectStart": 10}, "resources": []}
    result = m.judge_cell(cell, ours, {**home, cell.ref_outcome.id: retail}, fake_ports(), lambda address: None)
    assert asked_by(result) != [] and "other aus5.mozilla.org" in asked_by(result)[0], result.differences
    assert any(d.signature == "tcp.dual ours=ok/6/h2 retail=ok/4/h2" for d in result.differences), "the family of the first visit is judged as well: %s" % [d.signature for d in result.differences]


def visit_of(dest: str, family: int) -> Dict[str, Any]:
    return {"context": "default", "dest": dest, "n": 1, "outcome": "ok", "family": family, "protocol": "h2", "next_hop": "h2"}


def record_of_families(cell: m.Cell, family: int) -> Dict[str, Any]:
    """A record that loaded every destination the cell reads over ``family`` and HTTP/2."""
    found = record()
    found["visits"] = [visit_of(dest, family) for dest in m.reads_of(cell.workload)]
    return found


# ---------------------------------------------------------------------------------------------------------------------------------------------- the judgement by name

GATEWAY = services.GATEWAY_HOST


def counted(**groups: Dict[str, int]) -> Dict[str, Any]:
    """A reading with the numbers of each group (``all``, or ``browser`` and ``core``), the questions being the pairs they hold."""
    return dict(reading(sorted({pair for group in groups.values() for pair in group})), counts=groups)


def with_background(found: Dict[str, Any], *hosts: str) -> Dict[str, Any]:
    """The record of ours with the background hosts the binary under test gives (``background``, ``{host: [source]}``)."""
    return dict(found, background={host: ["pref the.source.of.%s" % host] for host in hosts})


def findings(ours: Dict[str, Any], retail: Dict[str, Any], expected: Any = None) -> List[str]:
    return [d.signature for d in machine_resolver().check(ours, retail, expected)[0]]


def expectation(destinations: Any = (), measures: Optional[Dict[str, int]] = None) -> Any:
    return machine_resolver().Expectation(frozenset(destinations), dict(measures or {}))


def test_a_destination_of_the_load_that_ours_asks_and_retail_through_the_same_proxy_does_not_is_a_difference_and_the_types_of_one_both_ask_are_judged():
    found = machine_resolver()
    cell = m.cell_by_id("socks5-names-only")
    destinations = m.machine_expectation(cell, fake_ports()).destinations
    assert SHARED[:-2] in destinations, "the name the cell loads is one of its destinations, read from its workload"
    assert findings(counted(all={"dual.test/A": 2, "dual.test/AAAA": 1}), counted(all={"x.test/A": 1}), found.Expectation(destinations)) == [DESTINATION_MESSAGE % ("dual.test", "all A:2,AAAA:1", "x.test/A")]
    assert findings(counted(all={"dual.test/A": 1}), counted(all={"dual.test/AAAA": 3}), found.Expectation(destinations)) == [TYPES_MESSAGE % ("dual.test", "A", "all A:1", "AAAA", "all AAAA:3")], "the type is judged: the sets of types of the two sides"
    assert findings(counted(all={"dual.test/A": 1}), counted(all={"dual.test/A": 1, "dual.test/AAAA": 1}), found.Expectation(destinations)) == [TYPES_MESSAGE % ("dual.test", "A", "all A:1", "A,AAAA", "all A:1,AAAA:1")], "a type that only retail asks is a difference too"
    assert findings(counted(all={"dual.test/A": 9, "dual.test/AAAA": 4, "dual.test/HTTPS": 1}), counted(all={"dual.test/A": 1, "dual.test/AAAA": 1, "dual.test/HTTPS": 2}), found.Expectation(destinations)) == [], "the same set of types: how many times is not judged for a destination"
    assert findings(counted(all={"other.test/A": 1}), counted(all={"other.test/AAAA": 1}), found.Expectation(destinations)) == [], "only the destinations are judged by their types: any other name that retail asks too is judged by presence"
    cell_result = judged(cell, names_only_ours(counted(all={"dual.test/A": 1})), run(counted(all={"x.test/A": 1})))
    assert asked_by(cell_result) == [DESTINATION_MESSAGE % ("dual.test", "all A:1", "x.test/A")], "the cell gives its destinations to the judgement"


def test_a_name_that_the_binary_gives_as_background_and_only_ours_asks_is_reported_and_never_a_difference_and_one_with_no_source_is_judged_by_presence():
    found = machine_resolver()
    ours = with_background(counted(all={"addons.mozilla.org/A": 4, "www.youtube.com/A": 4, "dual.test/A": 1}), "addons.mozilla.org", "www.youtube.com", "support.mozilla.org")
    retail = counted(all={"support.mozilla.org/A": 4, "merino.services.mozilla.com/A": 2, "dual.test/A": 1})
    differences, problems, shown_ours, shown_retail = found.check(ours, retail, expectation({"dual.test"}))
    assert differences == [] and problems == []
    assert shown_ours[COLUMN] == "addons.mozilla.org/A,dual.test/A,www.youtube.com/A" and shown_retail[COLUMN] == "dual.test/A,merino.services.mozilla.com/A,support.mozilla.org/A", "the readings show them"
    assert shown_ours[COLUMN + ".count"] == "all addons.mozilla.org/A:4,dual.test/A:1,www.youtube.com/A:4" and "support.mozilla.org/A:4" in shown_retail[COLUMN + ".count"], "and so do the numbers"
    nameless = counted(all={"addons.mozilla.org/A": 4, "dual.test/A": 1})      # the names of the old list of the run 50586579546: with no source in this binary they are no background
    assert findings(nameless, retail, expectation({"dual.test"})) == [OTHER_MESSAGE % ("addons.mozilla.org", "all A:4", "dual.test/A,merino.services.mozilla.com/A,support.mozilla.org/A")], "the record has no background: presence"
    assert findings(with_background(nameless, "support.mozilla.org"), retail, expectation({"dual.test"})) == [OTHER_MESSAGE % ("addons.mozilla.org", "all A:4", "dual.test/A,merino.services.mozilla.com/A,support.mozilla.org/A")], "a background of other names does not cover it"


def test_a_name_that_is_no_destination_no_proxy_and_no_background_is_judged_by_presence_and_the_name_of_a_destination_is_never_taken_for_the_background():
    assert findings(counted(all={"elsewhere.test/A": 1}), counted(all={}), expectation({"dual.test"})) == [OTHER_MESSAGE % ("elsewhere.test", "all A:1", "none")]
    assert findings(counted(all={"elsewhere.test/A": 1}), counted(all={"elsewhere.test/AAAA": 1}), expectation({"dual.test"})) == []
    assert findings(counted(all={"elsewhere.test/A": 1}), counted(all={})) == [OTHER_MESSAGE % ("elsewhere.test", "all A:1", "none")], "with no expectation no name is a destination and none is the name of a proxy: the presence judges"
    assert findings(counted(all={"example.org/A": 1}), counted(all={}), expectation({"example.org"})) == [DESTINATION_MESSAGE % ("example.org", "all A:1", "none")]


def test_the_name_of_the_proxy_is_counted_for_each_type_apart_against_retail_and_the_lookups_the_core_declares_and_the_numbers_of_the_run_of_today_are_red():
    today = counted(all={GATEWAY + "/A": 31, GATEWAY + "/AAAA": 31, "dual.test/A": 1})
    retail = counted(all={GATEWAY + "/A": 2, GATEWAY + "/AAAA": 2, "dual.test/A": 1})
    assert findings(today, retail, expectation({"dual.test"}, {GATEWAY: 2})) == ["machine.questions proxy name %s/A: ours 31 > retail 2 + core 1 x 2 measures" % GATEWAY,
                                                                                         "machine.questions proxy name %s/AAAA: ours 31 > retail 2 + core 1 x 2 measures" % GATEWAY]
    assert findings(counted(all={GATEWAY + "/A": 7, GATEWAY + "/AAAA": 7}), counted(all={GATEWAY + "/A": 1, GATEWAY + "/AAAA": 1}), expectation(measures={GATEWAY: 1})) == [
        "machine.questions proxy name %s/A: ours 7 > retail 1 + core 1 x 1 measure" % GATEWAY, "machine.questions proxy name %s/AAAA: ours 7 > retail 1 + core 1 x 1 measure" % GATEWAY]
    assert len(findings(counted(all={GATEWAY + "/A": 4, GATEWAY + "/AAAA": 4}), counted(all={GATEWAY + "/A": 1, GATEWAY + "/AAAA": 1}), expectation(measures={GATEWAY: 1}))) == 2, "4 against 1 + 1"


def test_the_name_of_the_proxy_is_green_when_ours_is_retail_plus_the_lookups_of_the_measures_and_each_type_is_judged_alone():
    found = machine_resolver()
    both = counted(all={GATEWAY + "/A": 4, GATEWAY + "/AAAA": 4})
    assert findings(both, counted(all={GATEWAY + "/A": 2, GATEWAY + "/AAAA": 2}), expectation(measures={GATEWAY: 2})) == [], "4 = 2 + 1 x 2"
    assert findings(counted(all={GATEWAY + "/A": 3, GATEWAY + "/AAAA": 3}), counted(all={GATEWAY + "/A": 2, GATEWAY + "/AAAA": 2}), expectation(measures={GATEWAY: 1})) == [], "3 = 2 + 1 x 1"
    assert findings(counted(all={GATEWAY + "/A": 1}), counted(all={GATEWAY + "/A": 2}), expectation(measures={GATEWAY: 1})) == [] and findings(counted(all={}), counted(all={GATEWAY + "/A": 2}), expectation(measures={GATEWAY: 1})) == []
    only_aaaa = findings(counted(all={GATEWAY + "/A": 3, GATEWAY + "/AAAA": 4}), counted(all={GATEWAY + "/A": 2, GATEWAY + "/AAAA": 2}), expectation(measures={GATEWAY: 1}))
    assert only_aaaa == ["machine.questions proxy name %s/AAAA: ours 4 > retail 2 + core 1 x 1 measure" % GATEWAY], "A is within its bound, AAAA is not"
    https = findings(counted(all={GATEWAY + "/HTTPS": 1}), counted(all={}), expectation(measures={GATEWAY: 1}))
    assert https == ["machine.questions proxy name %s/HTTPS: ours 1 > retail 0 + core 0 x 1 measure" % GATEWAY], "the core declares a lookup of A and of AAAA, never of another type"
    assert found.LOOKUPS_PER_MEASURE == 1 and found.LOOKUP_TYPES == ("A", "AAAA") and found.MEASURES_AT_LAUNCH == 1 and found.MEASURES_PER_PROXY_OF_A_CONTEXT == 1


def test_on_windows_the_browser_is_held_to_retail_and_the_core_to_the_lookups_apart_and_one_does_not_make_up_for_the_other():
    name = GATEWAY
    retail = counted(browser={name + "/A": 2, name + "/AAAA": 2})
    assert findings(counted(browser={name + "/A": 2, name + "/AAAA": 2}, core={name + "/A": 1, name + "/AAAA": 1}), retail, expectation(measures={GATEWAY: 1})) == [], "the browser as retail, the core at its one lookup"
    assert findings(counted(browser={name + "/A": 1}, core={name + "/A": 1}), retail, expectation(measures={GATEWAY: 1})) == [], "less than retail is no finding"
    assert findings(counted(browser={name + "/A": 3}), retail, expectation(measures={GATEWAY: 1})) == ["machine.questions proxy name %s/A of the browser: ours 3 > retail 2" % name], "the lookup of the core is not the browser's"
    assert findings(counted(browser={name + "/A": 2}, core={name + "/A": 25}), retail, expectation(measures={GATEWAY: 1})) == ["machine.questions proxy name %s/A of the core: ours 25 > core 1 x 1 measure" % name]
    assert findings(counted(browser={name + "/A": 0}, core={name + "/A": 2}), counted(browser={name + "/A": 9}), expectation(measures={GATEWAY: 1})) == ["machine.questions proxy name %s/A of the core: ours 2 > core 1 x 1 measure" % name], "retail's browser does not give the core more lookups"
    assert findings(counted(core={name + "/A": 2}), counted(browser={name + "/A": 1}), expectation(measures={GATEWAY: 2})) == [], "two measures, two lookups"
    both = findings(counted(browser={name + "/A": 5}, core={name + "/A": 5}), retail, expectation(measures={GATEWAY: 1}))
    assert both == ["machine.questions proxy name %s/A of the browser: ours 5 > retail 2" % name, "machine.questions proxy name %s/A of the core: ours 5 > core 1 x 1 measure" % name], "both are red, each with its own formula"


def test_the_measures_of_a_cell_are_the_launch_and_each_other_endpoint_a_context_has_as_its_own_proxy_and_a_road_given_by_an_address_has_no_name_to_ask():
    ports = fake_ports()
    for cell_id, measures in (("by-name-http", 1), ("by-name-socks5-udp", 1), ("gateway-several-addresses", 1), ("by-name-socks5-context", 2)):      # no row for ``by-name-socks5-first-dead``: the cell left the matrix by a deliberate choice (``Road.first_dead``), and its road is in no list of roads to read
        assert dict(m.machine_expectation(m.cell_by_id(cell_id), ports).proxy_measures) == {GATEWAY: measures}, cell_id
    assert dict(m.machine_expectation(m.cell_by_id("socks5-names-only"), ports).proxy_measures) == {}, "the proxy is given by its address: nothing to ask"
    cell = m.cell_by_id("by-name-socks5-context")      # the cells do not allow a context on the road of the launch with a context of the other road: the judgement reads only these three fields of a cell
    same = types.SimpleNamespace(workload=cell.workload, road=cell.road, contexts=tuple(dataclasses.replace(ctx, road=cell.road) for ctx in cell.contexts))
    assert dict(m.machine_expectation(same, ports).proxy_measures) == {GATEWAY: 1}, "a context with the proxy of the launch is held by the cache of exits of the browser: not measured again"
    twice = types.SimpleNamespace(workload=cell.workload, road=cell.road, contexts=cell.contexts + cell.contexts)
    assert dict(m.machine_expectation(twice, ports).proxy_measures) == {GATEWAY: 2}, "two contexts with the same other proxy: one measure"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cells given by name, judged as a cell

#: The cells that give the proxy to the browser by the name of a gateway, with the questions of ``multi-gateway.test`` that the run 50586579546 measured on Linux (the core before core PR 448): ours, retail through the same proxy (A and AAAA each), and the measures of the exit of the cell
#: (the launch, and the context that has a proxy of its own in ``by-name-socks5-context``).
MEASURED_ON_LINUX = (("by-name-http", 31, 2, 1), ("by-name-socks5-context", 31, 2, 2), ("by-name-socks5-udp", 7, 1, 1), ("gateway-several-addresses", 6, 1, 1))      # the row of ``by-name-socks5-first-dead`` (4, 1, 1) is not judged: the cell left the matrix by a deliberate choice (``Road.first_dead``)


def asked_in(cell_id: str, ours: Dict[str, Any], retail: Dict[str, Any]) -> List[str]:
    """The differences of the column ``machine.questions`` of a cell judged as the matrix judges it (the expectation the cell gives, the check of the module)."""
    return asked_by(judged(m.cell_by_id(cell_id), run(ours), run(retail)))


def of_the_gateway(n: int) -> Dict[str, Any]:
    return counted(all={GATEWAY + "/A": n, GATEWAY + "/AAAA": n, "dual.test/A": 1})


def test_the_name_of_the_proxy_asked_beyond_retail_and_the_lookups_of_the_core_is_a_difference_in_each_cell_given_by_name_and_the_numbers_measured_stay_red():
    for cell_id, ours_n, retail_n, measures in MEASURED_ON_LINUX:
        sought = ["machine.questions proxy name %s/%s: ours %d > retail %d + core 1 x %s" % (GATEWAY, kind, ours_n, retail_n, "%d measure%s" % (measures, "" if measures == 1 else "s")) for kind in ("A", "AAAA")]
        assert asked_in(cell_id, of_the_gateway(ours_n), of_the_gateway(retail_n)) == sought, cell_id
        assert asked_in(cell_id, of_the_gateway(retail_n + measures), of_the_gateway(retail_n)) == [], "ours = retail + the lookups of the measures of the cell: %s" % cell_id
        assert asked_in(cell_id, of_the_gateway(retail_n + measures + 1), of_the_gateway(retail_n)) != [], "one lookup more than that: %s" % cell_id


def test_a_cell_gives_the_names_of_the_background_without_judgement_and_a_destination_or_an_unknown_name_with_presence_in_the_same_judgement():
    background = ["addons.mozilla.org/A", "www.youtube.com/A", "incoming.telemetry.mozilla.org/AAAA"]
    ours = with_background(counted(all={pair: 4 for pair in background + [SHARED]}), "addons.mozilla.org", "www.youtube.com", "incoming.telemetry.mozilla.org")
    assert asked_in("socks5-names-only", ours, counted(all={"support.mozilla.org/A": 4, SHARED: 1})) == [], "a service of the background on one side only is shown and never a difference"
    both = asked_in("socks5-names-only", with_background(counted(all={"dual.test/A": 1, "elsewhere.test/A": 2, "addons.mozilla.org/A": 3}), "addons.mozilla.org"), counted(all={"addons.mozilla.org/A": 1}))
    assert both == [DESTINATION_MESSAGE % ("dual.test", "all A:1", "addons.mozilla.org/A"), OTHER_MESSAGE % ("elsewhere.test", "all A:2", "addons.mozilla.org/A")]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the event log as wevtutil writes it, and the channel that is turned on

#: An event as ``wevtutil qe ... /f:xml`` writes it on Windows (read on this machine with ``wevtutil qe System /c:1 /rd:true /f:xml``): the attributes, the declaration of the namespace included, between SINGLE quotes.
REAL_EVENT = ("<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><Provider Name='Microsoft-Windows-DNS-Client' Guid='{1c95126e-7eea-49a9-a3fe-a378b03ddb4d}'/><EventID>%d</EventID><Version>0</Version><Level>4</Level>"
              "<Task>0</Task><Opcode>0</Opcode><Keywords>0x8000000000000000</Keywords><TimeCreated SystemTime='2026-12-20T06:08:08.9344373Z'/><EventRecordID>%d</EventRecordID><Correlation/><Execution ProcessID='%d' ThreadID='9'/>"
              "<Channel>Microsoft-Windows-DNS-Client/Operational</Channel><Computer>HOST</Computer><Security UserID='S-1-5-20'/></System><EventData><Data Name='QueryName'>%s</Data><Data Name='QueryType'>%d</Data>"
              "<Data Name='QueryOptions'>1073741824</Data></EventData></Event>")


def test_the_events_as_wevtutil_writes_them_with_single_quotes_are_read_with_the_name_the_type_and_the_process():
    found = machine_resolver()
    text = REAL_EVENT % (3006, 17, 812, "Dual.Test.", 1) + "\r\n" + REAL_EVENT % (3006, 18, 4242, "aus5.mozilla.org", 28) + "\r\n" + REAL_EVENT % (3008, 19, 812, "dual.test", 1)
    assert found.queries_of(found.parse_events(text)) == [{"name": "dual.test", "type": "A", "pid": 812, "record": 17, "time": 1797746888.9344373, "options": 1073741824}, {"name": "aus5.mozilla.org", "type": "AAAA", "pid": 4242, "record": 18, "time": 1797746888.9344373, "options": 1073741824}]
    assert [e["event"] for e in found.parse_events(text)] == [3006, 3006, 3008] and found.parse_events(text)[0]["data"] == {"QueryName": "Dual.Test.", "QueryType": "1", "QueryOptions": "1073741824"}
    assert found.count_raw_events(text) == 3
    both = found.parse_events(REAL_EVENT % (3006, 1, 5, "a.test", 1) + EVENT % (3006, 2, 6, "b.test", 28))
    assert [(e["pid"], e["data"]["QueryName"]) for e in both] == [(5, "a.test"), (6, "b.test")], "the form with double quotes is read as well, and both in one text"
    bare = found.parse_events("<Event><System><EventID>3006</EventID><EventRecordID>3</EventRecordID><Execution ProcessID='7'/></System><EventData><Data Name='QueryName'>c.test</Data></EventData></Event>")
    assert [(e["pid"], e["record"]) for e in bare] == [(7, 3)], "an event with no namespace is read too, never dropped"


class FakeWevtutil:
    """A ``wevtutil`` that answers what the lab asks of it: the state of the channel (``gl``), its changes (``sl``) and the events (``qe``); ``stubborn``: an ``sl /ms:`` that changes nothing."""

    def __init__(self, enabled: bool = False, max_size: int = 1052672, events: str = "", stubborn: bool = False) -> None:
        self.state = {"enabled": enabled, "max_size": max_size}
        self.events, self.stubborn, self.calls = events, stubborn, []

    def __call__(self, argv: List[str]) -> str:
        self.calls.append(list(argv))
        if argv[0] == "gl":
            return "name: Microsoft-Windows-DNS-Client/Operational\nenabled: %s\nmaxSize: %d\n" % ("true" if self.state["enabled"] else "false", self.state["max_size"])
        if argv[0] == "sl":
            option = argv[2]
            if option.startswith("/e:"):
                self.state["enabled"] = option == "/e:true"
            elif option.startswith("/ms:") and not self.stubborn:
                self.state["max_size"] = int(option[4:])
            return ""
        return self.events


def test_a_channel_that_gave_events_the_reading_parsed_none_of_is_a_lab_error_that_says_so_and_an_empty_channel_is_the_channel_that_is_off(monkeypatch):
    found = machine_resolver()
    not_events = "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><Other/></Event>\n<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><Other/></Event>"
    monkeypatch.setattr(found, "_wevtutil", FakeWevtutil(events=not_events))
    given = found.read_queries(0)
    assert list(given) == [] and given.raw_events == 2
    blind = machine_resolver().windows_record(given, TREE, HARNESS, PROBE, lab_dns(PROBE))
    assert blind["lab_error"] is not None and blind["lab_error"].startswith("read 2 events of the channel") and "and parsed none" in blind["lab_error"] and "is off" not in blind["lab_error"]
    monkeypatch.setattr(found, "_wevtutil", FakeWevtutil(events=""))
    empty = found.read_queries(0)
    assert list(empty) == [] and empty.raw_events == 0
    off = found.windows_record(empty, TREE, HARNESS, PROBE, lab_dns(PROBE))
    assert off["lab_error"] is not None and "no event 3006" in off["lab_error"] and "is off" in off["lab_error"] and "parsed none" not in off["lab_error"]
    monkeypatch.setattr(found, "_wevtutil", FakeWevtutil(events=REAL_EVENT % (3006, 1, HARNESS, PROBE, 1) + REAL_EVENT % (3006, 2, 300, "dual.test", 1)))
    read = found.windows_record(found.read_queries(0), TREE, HARNESS, PROBE, lab_dns(PROBE))
    assert read["lab_error"] is None and read["questions"] == ["dual.test/A"], "events in the form wevtutil writes them are a reading"


def test_the_channel_that_was_turned_on_is_read_back_and_a_channel_that_is_off_or_smaller_than_asked_is_a_lab_error_with_its_state(monkeypatch):
    found = machine_resolver()
    fake = FakeWevtutil(enabled=False, max_size=1052672)
    monkeypatch.setattr(found, "_wevtutil", fake)
    previous = found.enable_channel()
    assert previous == {"enabled": False, "max_size": 1052672} and fake.state == {"enabled": True, "max_size": found.CHANNEL_MAX_SIZE}
    assert fake.calls[-1] == ["gl", found.CHANNEL], "read back after the changes"
    assert found.read_channel() == {"enabled": True, "max_size": found.CHANNEL_MAX_SIZE}
    found.restore_channel(previous)
    assert fake.state == {"enabled": False, "max_size": 1052672}, "restored as it was"
    stubborn = FakeWevtutil(enabled=True, max_size=1052672, stubborn=True)
    monkeypatch.setattr(found, "_wevtutil", stubborn)
    with pytest.raises(found.lab.LabError) as failure:
        found.enable_channel()
    assert "maxSize 1052672" in str(failure.value) and str(found.CHANNEL_MAX_SIZE) in str(failure.value) and "enabled: true" in str(failure.value), "it says the state the channel is in"
    assert stubborn.state["enabled"] is True and stubborn.state["max_size"] == 1052672, "what was changed is put back"


def test_the_record_of_a_run_on_windows_keeps_the_state_of_the_channel_it_was_read_from():
    kept = machine_resolver().windows_record(events(question("dual.test", "A", 300)), TREE, HARNESS, PROBE, lab_dns(PROBE), channel={"enabled": True, "max_size": 67108864})
    assert kept["channel"] == {"enabled": True, "max_size": 67108864} and kept["lab_error"] is None
    assert windows(events())["channel"] is None, "a reading made with no channel says none"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the background names are read from the binary under test

#: The prefs of a fake build, each with the host that is its value: the eight measured prefs, the portal detection, the four of the services and the three domains of the connectivity service (a host name with no scheme), in the layout of a build.
def _fake_prefs() -> str:
    import _firefox_background_hosts as hosts

    lines = []
    for n, name in enumerate(hosts.MEASURED_PREFS + (hosts.PORTAL_DETECTION_PREF,) + hosts.SERVICE_ADDRESS_PREFS):
        scheme = "wss" if name == "dom.push.serverURL" else "https"
        lines.append('pref("%s", "%s://pref-%d.example/path");' % (name, scheme, n))
    lines += ['pref("%s", "domain-%d.example");' % (name, n) for n, name in enumerate(hosts.SERVICE_HOST_PREFS)]
    return "\n".join(lines) + "\n"


SITES = 'const DEFAULT_SITES_MAP = new Map([["", "https://site-one.example/,https://site-two.example/"], ["US", "https://site-three.example"]]);\n// https://comment.example/ is no site\n'
FALLBACKS = json.dumps({"data": [{"from": "essential.example", "to": "essential-backup.example"}], "timestamp": 1})


def _fake_build(tmp_path: Path, without_pref: str = "", sites: str = SITES) -> str:
    import _firefox_background_hosts as hosts

    prefs = "\n".join(line for line in _fake_prefs().splitlines() if not (without_pref and ('"%s"' % without_pref) in line)) + "\n"
    constants = 'REMOTE_SETTINGS_SERVER_URLS:\n    [ "https://settings-server.example/v2" ],\n  NEXT_ONE: 1,\n'
    for path, members in ((tmp_path / "omni.ja", {"greprefs.js": prefs, "modules/AppConstants.sys.mjs": constants, hosts.GMP_SOURCES + "a.json": '{"url": "https://codec.example/a"}'}),
                          (tmp_path / "browser" / "omni.ja", {"defaults/preferences/firefox.js": 'pref("unrelated.pref", "x");\n', hosts.DEFAULT_SITES: sites, hosts.ESSENTIAL_FALLBACKS: FALLBACKS})):
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as archive:
            for name, text in members.items():
                archive.writestr(name, text)
    return str(tmp_path / "firefox.exe")


def test_the_background_names_are_the_hosts_the_binary_gives_each_with_its_source_and_a_name_with_no_source_in_it_is_judged_by_presence(tmp_path):
    import _firefox_background_hosts as hosts

    found = hosts.service_background_hosts(_fake_build(tmp_path))
    assert found["pref-0.example"] == ["pref " + hosts.MEASURED_PREFS[0]] and found["domain-0.example"] == ["pref " + hosts.SERVICE_HOST_PREFS[0]], "a host of an address and one of a host name, each with its pref"
    assert found["settings-server.example"] == ["constant REMOTE_SETTINGS_SERVER_URL of modules/AppConstants.sys.mjs"] and found["site-three.example"] == [hosts.DEFAULT_SITES]
    assert found["site-one.example"] == found["site-two.example"] == [hosts.DEFAULT_SITES], "a list of addresses in one string is a list of hosts"
    assert found["essential.example"] == found["essential-backup.example"] == [hosts.ESSENTIAL_FALLBACKS] and "comment.example" not in found and "codec.example" not in found
    ours = dict(counted(all={"pref-0.example/A": 3, "site-one.example/A": 1, "addons.mozilla.org/A": 2, "dual.test/A": 1}), background=found)
    retail = counted(all={"dual.test/A": 1})
    assert findings(ours, retail, expectation({"dual.test"})) == [OTHER_MESSAGE % ("addons.mozilla.org", "all A:2", "dual.test/A")], "what the fake build gives is reported; the name of the old list that it gives no source to is a difference"


def test_a_pref_of_the_background_that_is_not_in_the_binary_is_an_error_that_names_it_and_not_a_smaller_set(tmp_path):
    import _firefox_background_hosts as hosts

    with pytest.raises(AssertionError) as raised:
        hosts.service_background_hosts(_fake_build(tmp_path, without_pref="network.connectivity-service.DNSv4.domain"))
    assert "network.connectivity-service.DNSv4.domain" in str(raised.value) and "_firefox_background_hosts.py" in str(raised.value)
    with pytest.raises(AssertionError, match="string literals of chrome/browser/builtin-addons/newtab/lib/DefaultSites.sys.mjs"):
        hosts.service_background_hosts(_fake_build(tmp_path, sites="const X = new Map([]);"))


def test_a_reading_that_understood_fewer_events_than_the_channel_gave_is_a_lab_error_that_says_how_many_of_each(monkeypatch):
    found = machine_resolver()
    half = REAL_EVENT % (3006, 1, HARNESS, PROBE, 1) + "\n<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><Other/></Event>"
    monkeypatch.setattr(found, "_wevtutil", FakeWevtutil(events=half))
    given = found.read_queries(0)
    assert len(given) == 1 and given.raw_events == 2
    partial = found.windows_record(given, TREE, HARNESS, PROBE, lab_dns(PROBE))
    assert partial["lab_error"] is not None and partial["lab_error"].startswith("read 2 events of the channel") and "and parsed 1" in partial["lab_error"] and "in part" in partial["lab_error"]
    whole = REAL_EVENT % (3006, 1, HARNESS, PROBE, 1) + "\n" + REAL_EVENT % (3006, 2, 300, "dual.test", 1)
    monkeypatch.setattr(found, "_wevtutil", FakeWevtutil(events=whole))
    assert found.windows_record(found.read_queries(0), TREE, HARNESS, PROBE, lab_dns(PROBE))["lab_error"] is None, "every event understood: a reading"


def test_a_destination_that_only_retail_asks_is_a_difference_and_any_other_name_or_a_background_name_that_only_retail_asks_is_not():
    found = machine_resolver()
    destinations = m.machine_expectation(m.cell_by_id("socks5-names-only"), fake_ports()).destinations
    both = counted(all={"dual.test/A": 1, "dual.test/AAAA": 1, "x.test/A": 2, "support.mozilla.org/A": 3})
    ours = with_background(counted(all={"x.test/A": 1}), "support.mozilla.org")
    assert findings(ours, both, found.Expectation(destinations)) == [ONLY_RETAIL_MESSAGE % "dual.test"], "the destination is a difference; x.test (no source) and support.mozilla.org (a background name) are not"
    assert findings(with_background(counted(all={}), "support.mozilla.org"), counted(all={"x.test/A": 1, "support.mozilla.org/A": 1}), found.Expectation(destinations)) == [], "only other names and background names asked by retail alone: no finding about ours"
    assert findings(counted(all={}), counted(all={"dual.test/A": 1}), found.Expectation()) == [], "with no destination known no name is one"
    cell = m.cell_by_id("socks5-names-only")
    assert asked_by(judged(cell, names_only_ours(counted(all={"x.test/A": 1})), run(counted(all={"dual.test/A": 1, "x.test/A": 1})))) == [ONLY_RETAIL_MESSAGE % "dual.test"], "the cell gives its destinations to the judgement"


def test_the_row_of_a_destination_that_only_retail_asks_names_the_destination_and_nothing_that_varies_from_run_to_run():
    found = machine_resolver()
    destinations = m.machine_expectation(m.cell_by_id("proxy-socks4-v6first"), fake_ports()).destinations
    retail = counted(all={"dual.test/A": 1, "dual.test/AAAA": 1})
    quiet = counted(all={"x.test/A": 1})
    noisy = with_background(counted(all={"x.test/A": 3, "addons.mozilla.org/A": 1, "addons.mozilla.org/HTTPS": 2, "incoming.telemetry.mozilla.org/AAAA": 4}), "addons.mozilla.org", "incoming.telemetry.mozilla.org")
    once, many = counted(all={"dual.test/A": 1, "dual.test/AAAA": 1}), counted(all={"dual.test/A": 8, "dual.test/AAAA": 4})
    rows = [[row for row in findings(ours, theirs, found.Expectation(destinations)) if row.startswith("machine.questions destination ")] for ours, theirs in ((quiet, retail), (noisy, retail), (quiet, many), (noisy, once))]
    assert all(row == [ONLY_RETAIL_MESSAGE % "dual.test"] for row in rows), rows


def expected_not_asked(cell: m.Cell) -> Any:
    found = m.machine_expectation(cell, fake_ports())
    return types.SimpleNamespace(destinations=found.destinations, not_asked=dict(getattr(found, "not_asked", {})), expectation=found)


def test_the_destinations_that_ours_does_not_ask_the_resolver_of_the_machine_for_are_given_by_the_road_of_the_launch_of_the_cell_and_by_nothing_written_by_hand():
    found = machine_resolver()
    seen = {"socks4": 0, "http": 0, "https": 0}
    for cell in m.cells_catalogue():
        expected = expected_not_asked(cell)
        kind = cell.road.kind if cell.road is not None else None
        if kind == "socks4":
            assert set(expected.not_asked) == set(expected.destinations), "behind a SOCKS4 proxy every destination of the load: %s" % cell.id
            assert set(expected.not_asked.values()) <= {found.NOT_ASKED_BEHIND_SOCKS4}, cell.id
        elif kind in ("http", "https"):
            by_cell = expected.destinations if m.connect_for_absolute_is_declared(cell) else set()      # the two cells of the page of http at port 80, on the system where their entry says the page goes in a tunnel (their own test below)
            assert set(expected.not_asked) == (expected.destinations & {services.STUN_HOST}) | by_cell, "behind an HTTP or an HTTPS proxy the STUN server alone, when the load gathers with it, and the destinations of the two cells of the tunnel to port 80: %s" % cell.id
            assert set(expected.not_asked.values()) <= {found.NOT_ASKED_STUN_BEHIND_HTTP, found.NOT_ASKED_HTTPS_RECORD_IN_A_CONNECT}, cell.id
        else:
            assert dict(expected.not_asked) == {}, "behind a SOCKS5 proxy both send the name to the proxy, and with no proxy or a proxy of a context only there is no road to say it: %s" % cell.id
        if kind in seen and cell.ref_outcome is not None:
            retail = counted(all=dict([(pair, 1) for name in expected.not_asked for pair in (name + "/A", name + "/AAAA")] + [("x.test/A", 1)]))
            seen[kind] += len(expected.not_asked)
            assert findings(counted(all={"x.test/A": 1}), retail, expected.expectation) == [], "retail asks the names of the rule and ours none: the difference the road gives, no row: %s" % cell.id
    pages = [m.cell_by_id(PAGE_CELL), m.cell_by_id(REWRITES_PAGE_CELL)]
    assert seen == {"socks4": 10, "http": 2 + sum(len(expected_not_asked(page).destinations) for page in pages if m.connect_for_absolute_is_declared(page)), "https": 2}, "the cells with a reference of the outcome that the rule reaches: the two SOCKS4 cells with the five names of their load, the two HTTP and the two HTTPS cells with the STUN server, and the destination of each of the two cells of the tunnel to port 80 where its rule stands (%s)" % seen
    assert dict(expected_not_asked(m.cell_by_id("context-a")).not_asked) == {}, "the road of a context is no road of the launch"
    assert dict(expected_not_asked(m.cell_by_id("socks5-names-only")).not_asked) == {}


def test_a_name_that_the_road_says_ours_does_not_ask_and_that_ours_asks_is_a_difference_that_gives_the_rule_of_the_road():
    found = machine_resolver()
    cell = m.cell_by_id("proxy-socks4-v6first")
    expected = expected_not_asked(cell)
    rule = getattr(found, "NOT_ASKED_BEHIND_SOCKS4", "no rule")
    every = counted(all={name + "/A": 1 for name in expected.not_asked})
    assert findings(counted(all={"dual.test/A": 1, "dual.test/AAAA": 1}), every, expected.expectation) == [ASKED_BEYOND_THE_ROAD_MESSAGE % ("dual.test", rule)], "declared but asked: the road says one thing and the browser does another"
    stun = m.cell_by_id("proxy-http-v4first")
    assert findings(counted(all={"stun.test/A": 1}), counted(all={"stun.test/A": 1}), expected_not_asked(stun).expectation) == [ASKED_BEYOND_THE_ROAD_MESSAGE % ("stun.test", found.NOT_ASKED_STUN_BEHIND_HTTP)]
    cell_result = judged(cell, names_only_ours(counted(all={"dual.test/A": 1, "dual.test/AAAA": 1})), run(counted(all={"dual.test/A": 1})))
    assert ASKED_BEYOND_THE_ROAD_MESSAGE % ("dual.test", rule) in asked_by(cell_result), "the cell gives the road to the judgement"
    assert findings(counted(all={"dual.test/A": 1, "dual.test/AAAA": 1}), counted(all={"dual.test/A": 1}), expected.expectation) == [ASKED_BEYOND_THE_ROAD_MESSAGE % ("dual.test", rule)] + [NOT_ASKED_BY_RETAIL_MESSAGE % (name, rule) for name in ("h3hint.test", "stun.test", "v4only.test", "v6only.test")], "and the names of the rule that retail did not ask are the other direction"


def test_a_name_that_the_road_says_retail_asks_and_that_retail_did_not_ask_is_a_difference_that_gives_the_rule_of_the_road():
    found = machine_resolver()
    cell = m.cell_by_id("proxy-socks4-v6first")
    expected = expected_not_asked(cell)
    rule = getattr(found, "NOT_ASKED_BEHIND_SOCKS4", "no rule")
    everything = counted(all={name + "/A": 1 for name in expected.not_asked})
    ours = counted(all={"x.test/A": 1})
    assert findings(ours, counted(all=dict(everything["counts"]["all"], **{"x.test/A": 1})), expected.expectation) == [], "retail asks every name of the rule and ours none: the difference the road gives"
    gone = counted(all=dict({name + "/A": 1 for name in expected.not_asked if name != "v4only.test"}, **{"x.test/A": 1}))
    assert findings(ours, gone, expected.expectation) == [NOT_ASKED_BY_RETAIL_MESSAGE % ("v4only.test", rule)], "the difference is declared where it does not show: it is red"
    assert findings(ours, counted(all={"x.test/A": 1}), found.Expectation(expected.destinations, {}, {"dual.test": rule})) == [NOT_ASKED_BY_RETAIL_MESSAGE % ("dual.test", rule)]


def test_on_windows_a_name_the_road_says_retail_asks_is_not_judged_when_the_tree_did_not_see_retail_ask_it_and_on_linux_it_still_is():
    """The run 50643700903 (wrapper 44f7ee30): the four cells with an HTTP or an HTTPS proxy of Windows (http-v4first, http-v6first, https-v4first, https-v6first) were red with ``retail through the same proxy did not ask it`` for ``stun.test``, and the records of
    retail on Windows have ``stun.test/A`` and ``stun.test/AAAA`` in ``other`` (the questions of a process that is not in the tree of the run: pid 1576 with no image name in the record of http-v6first, 2688 in that of https-v6first) and none among the questions of the tree: the
    reader of Windows is blind to that process, so ``not asked`` cannot be said there. On Linux the client of the run is one and the same name that retail does not ask is still the difference declared where it does not show."""
    found = machine_resolver()
    for cell_id in ("proxy-http-v4first", "proxy-http-v6first", "proxy-https-v4first", "proxy-https-v6first"):
        expected = expected_not_asked(m.cell_by_id(cell_id))
        assert set(expected.not_asked) == {"stun.test"}, cell_id
        retail_on_windows = dict(counted(browser={"x.test/A": 1}, core={}), other=["stun.test/A 1576", "stun.test/AAAA 1576"])
        assert findings(counted(browser={"x.test/A": 1}, core={}), retail_on_windows, expected.expectation) == [], "Windows: retail asked it from a process outside the tree, and the tree has no question of it: not judged, no row: %s" % cell_id
        assert findings(counted(browser={"x.test/A": 1}, core={}), counted(browser={"x.test/A": 1}, core={}), expected.expectation) == [], "Windows: retail with no question of it at all is not judged either: %s" % cell_id
        assert findings(counted(browser={"stun.test/A": 1}, core={}), retail_on_windows, expected.expectation) == [ASKED_BEYOND_THE_ROAD_MESSAGE % ("stun.test", found.NOT_ASKED_STUN_BEHIND_HTTP)], "Windows: ours asking it is still red, all its processes are in the tree: %s" % cell_id
        assert findings(counted(all={"x.test/A": 1}), counted(all={"x.test/A": 1}), expected.expectation) == [NOT_ASKED_BY_RETAIL_MESSAGE % ("stun.test", found.NOT_ASKED_STUN_BEHIND_HTTP)], "Linux: unchanged, the difference is declared where it does not show: %s" % cell_id
        said = found.check(counted(browser={"x.test/A": 1}, core={}), retail_on_windows, expected.expectation)[3]
        assert said.get(found.NOT_JUDGED_COLUMN, "").startswith("stun.test: not judged on Windows (") and found.NOT_JUDGED_ON_WINDOWS in said[found.NOT_JUDGED_COLUMN], "Windows: the readings of the cell say that the name was not judged, with the reason, so that it does not go in silence: %s" % cell_id
        assert found.NOT_JUDGED_COLUMN not in found.check(counted(all={"x.test/A": 1}), counted(all={"x.test/A": 1}), expected.expectation)[3], "Linux: nothing is left unjudged, no reading: %s" % cell_id


def test_a_destination_that_only_retail_asks_and_that_the_road_does_not_give_keeps_its_row_and_the_names_of_the_rule_have_no_row_of_it():
    found = machine_resolver()
    cell = m.cell_by_id("proxy-socks4-v6first")
    expected = expected_not_asked(cell)
    rule = getattr(found, "NOT_ASKED_BEHIND_SOCKS4", "no rule")
    only_dual = found.Expectation(expected.destinations, {}, {"h3hint.test": rule})
    retail = counted(all={"dual.test/A": 1, "h3hint.test/A": 1, "x.test/A": 1})
    assert findings(counted(all={"x.test/A": 1}), retail, only_dual) == [ONLY_RETAIL_MESSAGE % "dual.test"], "dual.test is not of the rule here: the row of a destination that only retail asks; h3hint.test is of the rule: no row"
    assert findings(counted(all={"x.test/A": 1}), retail, found.Expectation(expected.destinations)) == [ONLY_RETAIL_MESSAGE % "dual.test", ONLY_RETAIL_MESSAGE % "h3hint.test"], "with no rule both are rows"


def test_a_retail_run_that_did_not_load_the_page_proves_nothing_about_the_names_it_asked_and_the_problem_of_the_reference_is_the_red():
    import test_dualstack_matrix_verdict as verdict
    cell = m.cell_by_id("proxy-http-v6first")
    rec = verdict.standard_record()
    refs = verdict.refs_for(cell, rec)
    assert [d.signature for d in m.judge_cell(cell, verdict.run(rec, verdict.declared(1)), refs, fake_ports(), lambda a: None).differences if d.column == COLUMN] == [], "a sound retail asks the STUN server: nothing"
    refs[cell.ref_outcome.id] = verdict.run(verdict.standard_record(v4only="error"))
    refused = m.judge_cell(cell, verdict.run(rec, verdict.declared(1)), refs, fake_ports(), lambda a: None)
    assert [d.signature for d in refused.differences if d.column == COLUMN] == [] and len(refused.reference_problems) == 1 and "did not load v4only" in refused.reference_problems[0], "retail that did not load and asked nothing: the problem of the reference, no difference of the names"
    refs[cell.ref_outcome.id] = verdict.run(verdict.standard_record())
    silent = m.judge_cell(cell, verdict.run(rec, verdict.declared(1)), refs, fake_ports(), lambda a: None)
    assert [d.signature for d in silent.differences if d.column == COLUMN] == [NOT_ASKED_BY_RETAIL_MESSAGE % ("stun.test", machine_resolver().NOT_ASKED_STUN_BEHIND_HTTP)] and silent.reference_problems == [], "a sound retail that did not ask it: the difference is declared where it does not show"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the HTTPS record of a page that goes in a tunnel

PAGE_CELL = "connect-port-80-http-page"
REWRITES_PAGE_CELL = "rewrites-headers-page"
CONNECT_FOR_ABSOLUTE = "request.form ours=connect retail=absolute"


def on(system: str, monkeypatch: Any, entries: Optional[List[Dict[str, Any]]] = None) -> None:
    """The judgement as it runs on ``system``, with the file of exceptions as it is or as ``entries`` say."""
    monkeypatch.setattr(m, "system_name", lambda: system)
    if entries is not None:
        monkeypatch.setattr(m, "read_known", lambda *args: {"differences": entries})


def test_the_cells_of_the_page_at_port_80_in_a_tunnel_say_that_the_https_record_of_their_destination_is_asked_by_retail_only_on_either_system_and_no_other_cell_says_it(monkeypatch):
    """Behind the proxy that accepts a CONNECT to port 80, ours sends the http page in a tunnel and a channel in a CONNECT does not ask for the HTTPS record of its origin (nsHttpChannel.cpp:8334-8344), where retail sends the absolute form and asks it:
    ``machine.questions destination dual.test: ours did not ask it and retail through the same proxy did`` (run 50643700903, Linux; run 50727996117, windows.3). The cell says it from its road and from its entry ``request.form``, on either system, for its destinations, and says nothing in any other cell."""
    found = machine_resolver()
    on("linux", monkeypatch)
    cell = m.cell_by_id(PAGE_CELL)
    expected = m.machine_expectation(cell, fake_ports())
    assert expected.destinations == {"dual.test"} and dict(expected.not_asked) == {"dual.test": found.NOT_ASKED_HTTPS_RECORD_IN_A_CONNECT}
    assert dict(m.machine_expectation(cell, fake_ports(), "windows").not_asked) == {"dual.test": found.NOT_ASKED_HTTPS_RECORD_IN_A_CONNECT}, "the same rule on Windows: windows.3 of the run 50727996117 read the row ``ours did not ask it and retail through the same proxy did`` there too"
    for other in m.cells_catalogue():
        if other.id not in (PAGE_CELL, REWRITES_PAGE_CELL):
            assert not m.connect_for_absolute_is_declared(other, "linux"), other.id
    for system in ("linux", "windows"):
        assert dict(m.machine_expectation(m.cell_by_id(REWRITES_PAGE_CELL), fake_ports(), system).not_asked) == {"dual.test": found.NOT_ASKED_HTTPS_RECORD_IN_A_CONNECT}, "the cell of the page at port 80 behind the proxy that rewrites the headers goes in a tunnel as well (its entry request.form in the file of exceptions, nsHttpChannel.cpp:8334-8344): run 50780337162, windows.3, read the row ``ours did not ask it and retail through the same proxy did`` for it (run 50727996117 for the sister cell)"


def test_a_destination_that_only_retail_asks_in_the_cell_of_the_tunnel_to_port_80_is_no_row_on_either_system_and_retail_not_asking_it_is_no_row_while_ours_asking_it_is(monkeypatch):
    found = machine_resolver()
    on("linux", monkeypatch)
    cell = m.cell_by_id(PAGE_CELL)
    ours_none, retail_asks = counted(all={"x.test/A": 1}), counted(all={"dual.test/HTTPS": 1, "x.test/A": 1})
    expected = m.machine_expectation(cell, fake_ports())
    assert findings(ours_none, retail_asks, expected) == [], "retail asks the HTTPS record, ours none: the entry request.form gives it, no row"
    rule = found.NOT_ASKED_HTTPS_RECORD_IN_A_CONNECT
    assert findings(counted(all={"dual.test/A": 1, "x.test/A": 1}), retail_asks, expected) == [ASKED_BEYOND_THE_ROAD_MESSAGE % ("dual.test", rule)], "ours asked it: the road says it does not"
    assert findings(ours_none, counted(all={"x.test/A": 1}), expected) == [], "retail did not ask it (linux.2 of the run 50727996117): what retail asks is a state of its connectivity check (nsHttpChannel.cpp:1025-1068), no row"
    said = found.check(ours_none, counted(all={"x.test/A": 1}), expected)[3]
    assert said.get(found.NOT_JUDGED_COLUMN, "").startswith("dual.test: not judged ("), "and the reading of the cell says it was not judged"
    on("windows", monkeypatch)
    win_expected = m.machine_expectation(cell, fake_ports())
    assert findings(counted(browser={"x.test/A": 1}), counted(browser={"dual.test/HTTPS": 1, "x.test/A": 1}), win_expected) == [], "Windows (windows.3 of the run 50727996117): retail asks the HTTPS record, ours none: the entry request.form gives it, no row"
    assert findings(counted(browser={"dual.test/A": 1, "x.test/A": 1}), counted(browser={"dual.test/HTTPS": 1, "x.test/A": 1}), win_expected) == [ASKED_BEYOND_THE_ROAD_MESSAGE % ("dual.test", rule)], "Windows: ours asked it, which the road says it does not, is a row"


def test_the_row_of_the_https_record_of_a_page_in_a_tunnel_is_a_row_again_when_its_entry_request_form_is_gone_or_is_another_cell_s_or_another_system_s(monkeypatch):
    on("linux", monkeypatch, [{"cell": "connect-port-80-http", "signature": CONNECT_FOR_ABSOLUTE, "why": "w", "closes": "c"}])
    cell = m.cell_by_id(PAGE_CELL)
    assert dict(m.machine_expectation(cell, fake_ports()).not_asked) == {}, "the entry is another cell's"
    on("linux", monkeypatch, [{"cell": PAGE_CELL, "signature": CONNECT_FOR_ABSOLUTE, "why": "w", "closes": "c"}])
    assert dict(m.machine_expectation(m.cell_by_id(REWRITES_PAGE_CELL), fake_ports()).not_asked) == {}, "the entry of the sister cell does not hold the rule of this one"
    on("linux", monkeypatch, [{"cell": PAGE_CELL, "signature": "request.site ours=Connection:keep-alive retail=Connection:close", "why": "w", "closes": "c"}])
    assert dict(m.machine_expectation(cell, fake_ports()).not_asked) == {}, "the entry is another reading's"
    on("linux", monkeypatch, [{"cell": PAGE_CELL, "signature": CONNECT_FOR_ABSOLUTE, "why": "w", "closes": "c", "os": "windows"}])
    assert dict(m.machine_expectation(cell, fake_ports()).not_asked) == {}, "the entry is the one of Windows"
    on("linux", monkeypatch, [])
    expected = m.machine_expectation(cell, fake_ports())
    assert findings(counted(all={"x.test/A": 1}), counted(all={"dual.test/HTTPS": 1, "x.test/A": 1}), expected) == [ONLY_RETAIL_MESSAGE % "dual.test"], "with no entry the question that only retail asks is a row"
    on("linux", monkeypatch, [{"cell": PAGE_CELL, "signature": CONNECT_FOR_ABSOLUTE, "why": "w", "closes": "c", "os": "linux"}])
    assert set(m.machine_expectation(cell, fake_ports()).not_asked) == {"dual.test"}, "the entry of Linux holds the rule"


def test_the_questions_of_the_end_of_a_run_are_one_on_each_processor_with_the_thread_bound_to_it_and_the_channel_is_read_until_it_holds_them_all():
    import _dualstack_machine_resolver as found

    done: List[Any] = []

    def bind(processor):
        done.append(("bind", processor))
        return lambda: done.append(("restore", processor))

    def send(prefix, name):
        done.append(("send", name))
        return None

    names = found.send_end_probes([0, 2, 5], bind, send)
    assert len(set(names)) == 3 and [step for step, _ in done] == ["bind", "send", "restore"] * 3 and [p for step, p in done if step == "bind"] == [0, 2, 5]
    with pytest.raises(found.lab.LabError, match="processor 1"):
        found.send_end_probes([1], bind, lambda prefix, name: "no")
    assert done[-1] == ("restore", 1), "the thread is put back when the question is not put"

    def channel(*pids_and_names):
        read = found.Queries({"name": name, "type": "A", "pid": pid} for pid, name in pids_and_names)
        read.raw_events = len(read)
        return read

    first = [(7, "ping.test"), (HARNESS, names[0]), (HARNESS, names[2])]
    reads = [channel(*first), channel(*(first + [(HARNESS, names[1]), (7, "late.test")]))]
    events = found.read_until(0, names, lambda after: reads.pop(0))
    assert [event["name"] for event in events] == ["ping.test", "late.test"] and events.raw_events == 2 and reads == []
    with pytest.raises(found.lab.LabError, match="1 of the 3"):
        found.read_until(0, names, lambda after: channel(*first[1:], (HARNESS, "x.test")), deadline_s=0.0)


def test_a_run_of_ours_whose_ping_processes_opened_no_connection_to_the_proxy_is_red_with_what_was_read():
    import _dualstack_machine_resolver as found

    def record(connections, questions=(), pings=2):
        return {"processes": {found.ROLE_PING: pings}, "ping_pids": [7, 8][:pings], "ping_questions": list(questions), "ping_connections": [{"pid": pid} for pid in connections]}

    assert found.ping_road_problem(record([3, 8])) is None
    assert found.ping_road_problem(record([])) == ("the 2 ping processes of the run opened no connection to the proxy of the launch (0 connections arrived, 0 of them from a process that was not read) "
                                                   "and put 0 questions to the resolver of the machine")
    assert "(2 connections arrived, 1 of them from a process that was not read) and put 1 questions" in found.ping_road_problem(record([3, None], questions=[{}]))
    assert found.ping_road_problem(record([], pings=0)) is None and found.ping_road_problem({"processes": {found.ROLE_PING: 2}}) is None and found.ping_road_problem(None) is None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the numbers of the run are held until the events are read


class Held:
    """The handle of a process, with no Windows: its birth, its end (None while it runs) and whether it was closed."""

    def __init__(self, born: float, ended: Optional[float] = None) -> None:
        self._born, self.exit, self.closed = born, ended, False

    def born(self) -> float:
        return self._born

    def ended(self) -> Optional[float]:
        assert not self.closed, "the end is read before the handle is closed"
        return self.exit

    def close(self) -> None:
        self.closed = True


def held_run(**held: Held) -> Any:
    """A run whose browser 200 (born at 11.0) is held by ``held["p200"]``, stopped."""
    machine = Machine()
    machine.born(200, ROOT, "firefox.exe", 11.0, BROWSING)
    handles = {ROOT: Held(10.0), 200: held["p200"]}
    tree = machine.tree(hold=handles.__getitem__, clock=lambda: 15.0)
    tree.observe()
    machine.ends(200)      # it ends, and whoever takes its number later is in no reading
    return tree.stop(), tree.roles(), handles


def test_an_event_after_the_end_of_a_process_of_the_run_is_not_given_to_the_browser():
    read, roles, handles = held_run(p200=Held(11.0))
    assert not any(handle.closed for handle in handles.values()), "the numbers are held until the events are read"
    handles[200].exit = 20.0
    sought = read_of(read, roles, asked_at("own.test", "A", 200, 19.0), asked_at("login.live.com", "A", 200, 25.0))
    assert sought["counts"]["browser"] == {"own.test/A": 1}, "a question put after the end of the browser is not the browser's: %s" % sought["counts"]
    assert sought["other"] == ["login.live.com/A 200"] and sought[machine_resolver().KEPT_OUT] == ["login.live.com/A 200: 5.000 s after the end of firefox.exe"]
    assert sought[machine_resolver().GIVEN_TO] == [{"name": "own.test", "type": "A", "pid": 200, "image": "firefox.exe", "time": 19.0, "born": 11.0, "ended": 20.0}]


@pytest.mark.parametrize("opened, end", [(Held(12.0), 12.0), (ProcessLookupError(), 15.0)], ids=["number-given-again", "no-process"])
def test_a_process_that_ended_before_its_handle_was_open_has_an_end(opened, end):
    def hold(pid: int) -> Any:
        if pid != 200:
            return Held(10.0)
        if isinstance(opened, Exception):
            raise opened
        return opened

    machine = Machine()
    machine.born(200, ROOT, "firefox.exe", 11.0, BROWSING)
    tree = machine.tree(hold=hold, clock=lambda: 15.0)
    tree.observe()
    read, roles = stopped(tree)
    assert read.lives[200][0].ended == end
    assert isinstance(opened, Exception) or opened.closed, "the handle of another process is not kept"
    sought = read_of(read, roles, asked_at("login.live.com", "A", 200, end + 1.0))
    assert sought["counts"]["browser"] == {} and sought["other"] == ["login.live.com/A 200"], sought["counts"]


@pytest.mark.parametrize("failure", [None, RuntimeError("the channel"), KeyboardInterrupt()], ids=["read", "failed", "cut"])
def test_the_handles_of_a_run_are_closed_however_the_reading_of_its_questions_ends(monkeypatch, failure):
    import test_dualstack_matrix_e2e as e2e

    read, roles, handles = held_run(p200=Held(11.0))

    def read_until(*args: Any) -> Any:
        if failure is not None:
            raise failure
        return []

    monkeypatch.setattr(e2e.machine_questions_read, "read_until", read_until)
    monkeypatch.setattr(e2e.machine_questions_read, "send_end_probes", lambda: [])
    monkeypatch.setattr(e2e.machine_questions_read, "read_channel", lambda: {})
    world = types.SimpleNamespace(platform=e2e.WINDOWS, dns_log=None, proxy_logs=[], since=lambda marks, path: [])
    with contextlib.suppress(KeyboardInterrupt):
        e2e.machine_questions(world, "net", {}, 1, PROBE, None, read, roles)
    assert all(handle.closed for handle in handles.values()), "a handle left open keeps the number of an ended process"


def test_the_handles_are_closed_when_the_last_reading_of_the_processes_fails():
    reading = [[(ROOT, 1, "python.exe", 10.0)]]
    handle = Held(10.0)
    tree = machine_resolver().ProcessTree(ROOT, read=lambda: reading.pop(0), hold=lambda pid: handle)
    tree.observe()
    with pytest.raises(IndexError):
        tree.stop()
    assert handle.closed


def test_a_number_of_windows_whose_process_is_held_stays_of_that_process_after_it_ends():
    found = machine_resolver()
    if sys.platform != "win32":      # Linux reads the questions by its trap, and its tree holds nothing
        assert found.ProcessTree(os.getpid())._hold(os.getpid()) is None
        return
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    held = found._ProcessHandle(child.pid)
    pid, born = child.pid, held.born()
    try:
        child.wait()
        del child      # the handle of ``Popen`` goes: ours is the one that is left
        again = found._ProcessHandle(pid)
        try:
            assert again.born() == born and again.ended() >= born, "the number still names the process that ended"
        finally:
            again.close()
    finally:
        held.close()
