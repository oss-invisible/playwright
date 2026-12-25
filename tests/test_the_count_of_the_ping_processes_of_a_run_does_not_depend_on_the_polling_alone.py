"""The count of the ping processes (``record["machine_resolver"]["processes"]``) does not come from the polling of the tree alone.

The reader of the tree (``ProcessTree``) sees a process only if it is alive at a reading, and reads its command line once, when it joins. Two ways of missing a ping process of the close (``firefox --backgroundtask pingsender``, at most one question of each of A and AAAA for the name of the proxy):

* a process that ended before its command line was read (Windows: ``_join`` reads it once; Linux too): ``role_of_command`` gave it no role and its questions went to the group of the browser, a red «ours > retail» that was the lab's miss. Now it is counted (``unread``) and
  an excess beyond retail and the declared groups, in a run that has any, is NOT MEASURED (``unmeasured``, red as any not measured, no difference of ours);
* a process whose parent ended before the reader saw the child (Linux): the orphan has the init of the machine as parent and is in no reading. Now the test is the subreaper of the run (``become_subreaper``, ``tree_for_run``) and the orphan of the browser that started after the root joins the tree.
  The lab's run is no namespace of processes of its own (``ip netns exec`` changes the network and the mounts: ``_dualstack_lab.exec_prefix``), so the orphan goes to the test.
"""
from __future__ import annotations

import calendar
import ctypes
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional

import pytest

import _dualstack_machine_resolver as mr
import _dualstack_matrix as m
import _dualstack_services as services

pytestmark = pytest.mark.unit

GATEWAY = services.GATEWAY_HOST.lower()
PROBE = "p0123456789ab.machine-resolver-probe.test"
HARNESS, EXECUTOR, BROWSER, PING, SERVER = 4000, 100, 200, 300, 900
LINES = {
    EXECUTOR: ["python", "run.py"],
    BROWSER: ["firefox", "-no-remote", "-profile", "P", "-juggler-pipe", "about:blank"],
    PING: ["firefox", "--backgroundtask", "pingsender", "https://incoming.telemetry.mozilla.org/submit/x", "ping1"],
}


# ---------------------------------------------------------------------------------------------------------------------------------------------- a process whose command line was not read is counted

def test_a_process_of_the_browser_that_ended_before_its_command_line_was_read_is_counted_as_unread_and_one_that_was_read_is_not():
    table = [(EXECUTOR, 1, "python", 10.0), (BROWSER, EXECUTOR, "firefox", 11.0), (PING, BROWSER, "firefox", 12.0), (SERVER, EXECUTOR, "python", 12.5)]
    gone = mr.ProcessTree(EXECUTOR, read=lambda: table, read_command=lambda pid: None if pid in (PING, SERVER) else LINES.get(pid))
    gone.observe()
    gone.stop()
    assert gone.unread() == 1, "the ping ended first (no line) and is a process of the browser; the python that has no line is no process of the browser"
    assert gone.processes() == {mr.ROLE_PING: 0, mr.ROLE_GENERATOR: 0}, "no role was told, as before"
    assert gone.process_counts() == {mr.ROLE_PING: 0, mr.ROLE_GENERATOR: 0, mr.UNREAD: 1}
    read = mr.ProcessTree(EXECUTOR, read=lambda: table, read_command=lambda pid: LINES.get(pid))
    read.observe()
    assert read.unread() == 0 and read.process_counts() == {mr.ROLE_PING: 1, mr.ROLE_GENERATOR: 0, mr.UNREAD: 0}, "a process whose line was read is counted by its role and is not unread"
    empty = mr.ProcessTree(EXECUTOR, read=lambda: table, read_command=lambda pid: [] if pid == PING else LINES.get(pid))
    empty.observe()
    assert empty.unread() == 1, "an empty line is a line that was not read"


def event(name: str, kind: str, pid: int) -> Dict[str, Any]:
    return {"name": name, "type": kind, "pid": pid, "record": 1}


def windows(*asked: Dict[str, Any], processes: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    tree = {EXECUTOR: "python.exe", BROWSER: "firefox.exe", PING: "firefox.exe"}
    found = mr.windows_record([event(PROBE, "A", HARNESS)] + list(asked), tree, HARNESS, PROBE, [{"name": PROBE}], processes=processes)
    assert found["lab_error"] is None, found
    return found


def both_types(name: str, pid: int) -> List[Dict[str, Any]]:
    return [event(name, kind, pid) for kind in ("A", "AAAA")]


def expectation() -> Any:
    return mr.Expectation(frozenset({"dual.test"}), {GATEWAY: 1})


def judged(ours: Dict[str, Any], retail: Dict[str, Any]) -> List[Any]:
    return mr.check(ours, retail, expectation())[0]


def test_an_excess_of_machine_questions_beyond_retail_and_the_groups_is_not_measured_when_a_process_of_the_browser_was_not_read_and_a_difference_when_every_process_was():
    retail = windows(*both_types(GATEWAY, BROWSER), event("dual.test", "A", BROWSER))
    # the ping ended before its line was read: its two questions are in the group of the browser, and the core asked once
    ours = lambda counts: windows(*both_types(GATEWAY, EXECUTOR), *both_types(GATEWAY, BROWSER), *both_types(GATEWAY, PING), event("dual.test", "A", BROWSER), processes=counts)
    sure = judged(ours({mr.ROLE_PING: 0, mr.ROLE_GENERATOR: 0, mr.UNREAD: 0}), retail)
    assert [d.signature for d in sure] == ["machine.questions proxy name %s/A of the browser: ours 2 > retail 1" % GATEWAY, "machine.questions proxy name %s/AAAA of the browser: ours 2 > retail 1" % GATEWAY]
    assert not any(d.unmeasured for d in sure), "every process was read: the excess is a difference of ours"
    unsure = judged(ours({mr.ROLE_PING: 0, mr.ROLE_GENERATOR: 0, mr.UNREAD: 1}), retail)
    assert len(unsure) == 1 and unsure[0].unmeasured and unsure[0].signature.startswith("machine.questions ours=unmeasured expected="), "one process of the browser was not read: the lab cannot tell the excess from a ping, so it is not measured"
    assert "1 process of the browser whose command line was not read" in unsure[0].signature and "ours 2 > retail 1" in unsure[0].signature, "the finding it stands for is said"
    fine = windows(*both_types(GATEWAY, EXECUTOR), *both_types(GATEWAY, BROWSER), event("dual.test", "A", BROWSER), processes={mr.ROLE_PING: 0, mr.ROLE_GENERATOR: 0, mr.UNREAD: 3})
    assert judged(fine, retail) == [], "an unread process is no finding by itself: only an excess it could explain is not measured"


def test_an_unread_process_hides_no_other_finding_a_name_the_road_says_ours_does_not_ask_and_a_declared_group_gone_stay_differences():
    retail = windows(*both_types(GATEWAY, BROWSER), event("dual.test", "A", BROWSER))
    not_asked = mr.Expectation(frozenset({"dual.test"}), {GATEWAY: 1}, {"dual.test": "the rule of the road"})
    ours = windows(*both_types(GATEWAY, EXECUTOR), *both_types(GATEWAY, BROWSER), event("dual.test", "A", BROWSER), processes={mr.ROLE_PING: 0, mr.ROLE_GENERATOR: 0, mr.UNREAD: 1})
    found = mr.check(ours, retail, not_asked)[0]
    assert len(found) == 1 and not found[0].unmeasured and "ours asked it, which the road of the cell says it does not" in found[0].signature
    no_core = windows(*both_types(GATEWAY, BROWSER), event("dual.test", "A", BROWSER), processes={mr.ROLE_PING: 0, mr.ROLE_GENERATOR: 0, mr.UNREAD: 1})
    gone = mr.check(no_core, retail, expectation())[0]
    assert len(gone) == 1 and not gone[0].unmeasured and "the lookups of the measures of the exit are gone" in gone[0].signature


# ---------------------------------------------------------------------------------------------------------------------------------------------- name.questions

def asked(*kinds: str) -> List[Dict[str, Any]]:
    return [{"name": GATEWAY, "type": kind, "client": m.lab.PROXY_CLIENT} for kind in kinds]


def test_the_questions_for_the_name_beyond_retail_and_the_groups_are_not_measured_when_a_process_was_not_read_and_fewer_than_retail_is_still_a_difference():
    unsure = mr.DeclaredNameQuestions(measures=1, pings=0, unread=1)
    sure = mr.DeclaredNameQuestions(measures=1, pings=0, unread=0)
    ping_missed = m.check_name_questions(asked("A", "A", "A"), asked("A"), declared=sure)[0]
    assert [d.signature for d in ping_missed] == ["name.questions ours=A:3 retail=A:1"] and not ping_missed[0].unmeasured, "every process counted: a question beyond retail and the measure is a difference"
    found = m.check_name_questions(asked("A", "A", "A"), asked("A"), declared=unsure)[0]
    assert len(found) == 1 and found[0].unmeasured and found[0].signature.startswith("name.questions ours=unmeasured expected=") and "ours 3 > retail 1" in found[0].signature
    fewer = m.check_name_questions(asked("A"), asked("A"), declared=unsure)[0]
    assert [d.signature for d in fewer] == ["name.questions ours=A:1 retail=A:1"] and not fewer[0].unmeasured, "the declared measure gone is no ping that was not counted"
    green = m.check_name_questions(asked("A", "A"), asked("A"), declared=unsure)[0]
    assert green == [], "ours = retail + the measure: nothing to measure"
    types = m.check_name_questions([dict(r, client="home") for r in asked("A", "HTTPS")], [dict(r, client="home") for r in asked("A")], counted=False, declared=mr.DeclaredNameQuestions(measures=0, pings=0, unread=1))[0]
    assert len(types) == 1 and types[0].unmeasured, "Windows: a type that ours put, retail did not and no group asks is an excess too"
    assert mr.declared_text(unsure).endswith("; unread-processes 1") and "unread" not in mr.declared_text(sure)


def test_the_processes_not_read_of_the_runs_of_ours_are_summed_into_the_declared_groups_of_the_cell():
    def run(processes: Optional[Dict[str, int]]) -> m.RunData:
        return m.RunData({"machine_resolver": {"questions": [], "processes": processes}} if processes is not None else {})

    assert m.declared_name_questions([run({mr.ROLE_PING: 1, mr.UNREAD: 2}), run({mr.ROLE_PING: 0, mr.UNREAD: 1})], 1) == mr.DeclaredNameQuestions(1, 1, 3)
    assert m.declared_name_questions([run({mr.ROLE_PING: 1})], 1) == mr.DeclaredNameQuestions(1, 1, 0), "a record that has no count of the unread has none"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the orphan of a ping process (Linux)

def test_a_ping_process_whose_parent_ended_before_the_reader_saw_it_stays_in_the_tree_when_the_test_is_its_adopter_and_is_lost_when_it_is_not():
    first = [(EXECUTOR, 1, "python", 10.0), (BROWSER, EXECUTOR, "firefox", 11.0)]
    # the browser ended: the ping it started at its close is an orphan of the test (the subreaper), and no reading saw it while its parent lived
    second = [(EXECUTOR, 1, "python", 10.0), (PING, HARNESS, "firefox", 12.0), (SERVER, HARNESS, "python", 12.1), (901, HARNESS, "firefox", 9.0), (902, PING, "firefox", 12.2)]
    lines = dict(LINES)
    lines[902] = ["firefox", "-contentproc", "--channel=1", "socket"]

    def tree(adopter: Optional[int], reaped: List[int]) -> mr.ProcessTree:
        step = iter([first, second, second])
        return mr.ProcessTree(EXECUTOR, read=lambda: next(step), read_command=lambda pid: lines.get(pid), adopter_pid=adopter, reap=reaped.append)

    reaped: List[int] = []
    adopted = tree(HARNESS, reaped)
    adopted.observe()
    adopted.observe()
    names = adopted.stop()
    assert PING in names and 902 in names, "the orphan joined, and so did its child"
    assert SERVER not in names, "a process that is not of the browser is not an orphan of the run"
    assert 901 not in names, "a process of the browser that started before the root is not an orphan of the run"
    assert adopted.processes()[mr.ROLE_PING] == 1 and adopted.roles()[902] == mr.ROLE_PING, "it is counted as a ping process, and its child takes its role"
    assert reaped == [PING], "the adopted orphans the reader took are waited for once, and no other"
    lost = tree(None, [])
    lost.observe()
    lost.observe()
    assert PING not in lost.stop() and lost.processes()[mr.ROLE_PING] == 0, "without the adopter the orphan is in no reading: the old tree"


def test_a_process_seen_before_the_end_of_its_exec_is_read_again_until_it_has_its_own_line_and_a_zombie_stays_unread_with_its_state_and_seconds():
    started = [(EXECUTOR, 1, "python", 10.0), (BROWSER, EXECUTOR, "firefox", 11.0), (PING, BROWSER, "firefox", 12.0), (900, BROWSER, "firefox", 12.0)]
    own = {EXECUTOR: ["python"], BROWSER: ["firefox", "-juggler-pipe"]}
    answers = {PING: iter([[], None, LINES[PING]]), 900: iter([list(own[BROWSER]), ["firefox", "--backgroundtask", "pingsender"]])}
    asked_of: List[int] = []

    def command(pid: int) -> Optional[List[str]]:
        asked_of.append(pid)
        return next(answers[pid]) if pid in answers else own.get(pid)

    tree = mr.ProcessTree(EXECUTOR, read=lambda: started, read_command=command)
    for _ in range(3):
        tree.observe()
    tree.stop()
    assert tree.process_counts() == {mr.ROLE_PING: 2, mr.ROLE_GENERATOR: 0, mr.UNREAD: 0}, "an empty line and the parent's line are both read again"
    assert tree.unread_processes() == []
    assert asked_of.count(PING) == 3 and asked_of.count(900) == 2 and asked_of.count(BROWSER) == 1, "a line that is its own is not asked again"

    asked_of.clear()
    readings = iter([started[:3], started[:3], started[:2]])
    times = iter([12.25, 12.25, 12.25, 12.5, 12.75])
    zombie = mr.ProcessTree(EXECUTOR, read=lambda: next(readings), read_command=lambda pid: asked_of.append(pid) or own.get(pid), read_state=lambda pid: mr.STATE_ZOMBIE, clock=lambda: next(times, 13.0))
    zombie.observe()
    zombie.observe()
    zombie.stop()
    assert zombie.process_counts()[mr.UNREAD] == 1 and zombie.unread_processes() == [{"pid": PING, "state": "zombie", "seconds": 0.25}]
    assert asked_of.count(PING) == 1, "a zombie has no line to give and is not asked again"


def test_the_test_is_made_the_subreaper_of_the_run_on_linux_only_and_the_tree_takes_it_as_its_adopter():
    calls: List[Any] = []

    def prctl(*args: int) -> int:
        calls.append(args)
        return 0

    assert mr.become_subreaper("linux", prctl) is True and calls == [(36, 1, 0, 0, 0)], "PR_SET_CHILD_SUBREAPER = 36"
    calls.clear()
    assert mr.become_subreaper("win32", prctl) is False and calls == [], "Windows keeps the ppid of an orphan: nothing is asked of it"
    assert mr.become_subreaper("linux", lambda *args: -1) is False, "a refused call is not a subreaper"
    on_linux = mr.tree_for_run(EXECUTOR, True, subreaper=lambda: True, read=lambda: [])
    assert on_linux._adopter_pid is not None
    refused = mr.tree_for_run(EXECUTOR, True, subreaper=lambda: False, read=lambda: [])
    assert refused._adopter_pid is None, "no subreaper, no adopter: the tree does not take as its own what it cannot know to be"
    on_windows = mr.tree_for_run(EXECUTOR, False, subreaper=lambda: pytest.fail("Windows asks no subreaper"), read=lambda: [])
    assert on_windows._adopter_pid is None


def test_the_role_of_adopter_is_given_back_when_the_tree_stops_and_a_tree_that_took_none_gives_none_back():
    given_back: List[str] = []

    def tree(linux: bool, takes: bool, read: Callable[[], Any] = lambda: [(EXECUTOR, 1, "python", 10.0)]) -> mr.ProcessTree:
        return mr.tree_for_run(EXECUTOR, linux, subreaper=lambda: takes, leave=lambda: given_back.append("back"), read=read)

    def unread() -> Any:
        raise OSError("the processes of the machine could not be read")

    adopter = tree(True, True)
    adopter.observe()
    assert given_back == [], "the run is still on"
    adopter.stop()
    assert given_back == ["back"]
    tree(True, False).stop()
    tree(False, True).stop()
    assert given_back == ["back"], "a process that took no role gives none back"
    with pytest.raises(OSError):
        tree(True, True, unread).stop()
    assert given_back == ["back", "back"], "whatever the last reading did"
    calls: List[Any] = []
    assert mr.leave_subreaper("linux", lambda *args: calls.append(args) or 0) is True and calls == [(36, 0, 0, 0, 0)]
    assert mr.leave_subreaper("win32", lambda *args: pytest.fail("Windows has no such role")) is False


def adopts_orphans() -> bool:
    """What the system says of this process (Linux ``PR_GET_CHILD_SUBREAPER`` = 37). No other system has the role."""
    if not sys.platform.startswith("linux"):
        return False
    value = ctypes.c_int(-1)
    assert ctypes.CDLL(None, use_errno=True).prctl(37, ctypes.byref(value), 0, 0, 0) == 0
    return value.value == 1


def test_a_run_leaves_the_process_of_the_tests_no_adopter_of_the_orphans_of_the_other_tests():
    linux = sys.platform.startswith("linux")
    with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE) as root:
        tree = mr.tree_for_run(root.pid, linux)
        assert adopts_orphans() is linux, "an adopter for the time of the run, on Linux"
        tree.start()
        assert root.pid in tree.stop()
    assert adopts_orphans() is False, "the detached git of another test would be a child of this process from now on (job 157899939958)"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the line of a process that ended before it was read comes from the record of its birth

GENERATOR_LINE = ["firefox", "-headless", "-no-remote", "-profile", "G"]


def born(pid: int, at: float, command: List[str], name: str = "firefox") -> Any:
    return mr.Birth(pid, name, at, tuple(command))


def test_a_process_that_ended_before_it_was_read_takes_its_command_line_from_the_record_of_its_birth():
    table = [(EXECUTOR, 1, "python", 10.0), (BROWSER, EXECUTOR, "firefox", 11.0), (PING, BROWSER, "firefox", 12.0)]
    asked: List[int] = []

    def births() -> List[Any]:
        asked.append(1)
        return [born(PING, 12.001, LINES[PING])]

    tree = mr.ProcessTree(EXECUTOR, read=lambda: table, read_command=lambda pid: None if pid == PING else LINES.get(pid), births=births)
    tree.observe()
    tree.stop()
    assert len(asked) == 1, "read once, at the end of the run"
    assert tree.process_counts() == {mr.ROLE_PING: 1, mr.ROLE_GENERATOR: 0, mr.UNREAD: 0} and tree.roles() == {PING: mr.ROLE_PING}
    assert tree.filled == 1 and tree.unread_processes() == []
    whole = mr.ProcessTree(EXECUTOR, read=lambda: table, read_command=lambda pid: LINES.get(pid), births=lambda: pytest.fail("no process lacks its line: the log is not read"))
    whole.observe()
    whole.stop()
    assert whole.filled == 0


def test_two_processes_that_had_the_same_number_take_each_its_own_command_line():
    first = [(EXECUTOR, 1, "python", 10.0), (PING, EXECUTOR, "firefox", 11.0)]
    second = [(EXECUTOR, 1, "python", 10.0), (PING, EXECUTOR, "firefox", 20.0)]
    tables = iter([first, second, second])
    tree = mr.ProcessTree(EXECUTOR, read=lambda: next(tables), read_command=lambda pid: LINES.get(pid) if pid == EXECUTOR else None,
                          births=lambda: [born(PING, 20.0, GENERATOR_LINE), born(PING, 11.0, LINES[PING])])
    tree.observe()
    tree.observe()
    found = tree.stop()
    assert [life.role for life in found.lives[PING]] == [mr.ROLE_PING, mr.ROLE_GENERATOR] and tree.unread() == 0 and tree.filled == 2


def test_a_process_with_no_record_of_its_birth_stays_unread():
    table = [(EXECUTOR, 1, "python", 10.0), (PING, EXECUTOR, "firefox", 12.0)]
    others = [born(PING, 2.0, LINES[PING]), born(PING, 12.0, LINES[PING], name="other.exe"), born(BROWSER, 12.0, LINES[PING])]      # another life of the number, another image, another number

    def failing() -> List[Any]:
        raise mr.lab.LabError("the log could not be read")

    for births in (lambda: others, failing):
        tree = mr.ProcessTree(EXECUTOR, read=lambda: table, read_command=lambda pid: LINES.get(pid) if pid == EXECUTOR else None, births=births)
        tree.observe()
        tree.stop()
        assert tree.process_counts() == {mr.ROLE_PING: 0, mr.ROLE_GENERATOR: 0, mr.UNREAD: 1} and tree.filled == 0
    assert tree.births_failure == "the log could not be read"


#: An event 4688 in the form ``wevtutil qe Security /f:xml`` writes it.
BIRTH_EVENT = ("<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><EventID>4688</EventID><TimeCreated SystemTime='2026-12-25T10:11:12.5000000Z'/><EventRecordID>41</EventRecordID>"
               "<Execution ProcessID='4' ThreadID='8'/></System><EventData><Data Name='NewProcessId'>0x1a2c</Data><Data Name='NewProcessName'>C:\\Program Files\\x\\firefox.exe</Data>"
               "<Data Name='ProcessId'>0x10</Data><Data Name='CommandLine'>%s</Data></EventData></Event>")


def test_the_event_of_a_birth_is_read_with_the_number_the_image_the_time_and_the_command_line():
    events = mr.parse_events(BIRTH_EVENT % "firefox.exe --backgroundtask pingsender" + BIRTH_EVENT % "")
    found = mr.births_of(events, split=str.split)
    assert found == [mr.Birth(0x1a2c, "firefox.exe", calendar.timegm((2026, 12, 25, 10, 11, 12)) + 0.5, ("firefox.exe", "--backgroundtask", "pingsender"))], "an event with no command line fills nothing"


def test_the_births_are_read_until_the_one_of_a_process_started_at_the_reading_is_there():
    markers: List[str] = []
    reads: List[int] = []

    def read(after: int) -> List[Any]:
        reads.append(after)
        early = [born(PING, 12.0, LINES[PING])]
        return early if len(reads) < 2 else early + [born(SERVER, 13.0, ["cmd", "/d", "/c", "rem", markers[0]], name="cmd.exe")]

    assert mr.read_births(40, read=read, start=markers.append) == [born(PING, 12.0, LINES[PING])]
    assert reads == [40, 40], "read again while the process of the reading is not in the log"
    with pytest.raises(mr.lab.LabError) as failure:
        mr.read_births(40, deadline_s=0.0, read=lambda after: [], start=lambda marker: None)
    assert mr.SECURITY_LOG in str(failure.value)


def test_an_audit_that_gives_no_birth_is_a_lab_error_and_the_state_before_is_put_back(monkeypatch):
    calls: List[Any] = []

    def no_birth(after: int) -> Any:
        raise mr.lab.LabError("no birth in the log")

    monkeypatch.setattr(mr, "_auditpol", lambda argv: calls.append(argv[0]) or "")
    monkeypatch.setattr(mr, "_audit_value", lambda: None)
    monkeypatch.setattr(mr, "_set_audit_value", lambda value: calls.append(value))
    monkeypatch.setattr(mr, "last_birth_record_id", lambda: 40)
    monkeypatch.setattr(mr, "read_births", no_birth)
    with pytest.raises(mr.lab.LabError) as failure:
        mr.enable_process_audit()
    assert "no birth in the log" in str(failure.value)
    assert calls == ["/backup", 1, "/set", None, "/restore"], "turned on, read back, and put back as it was"
    monkeypatch.setattr(mr, "read_births", lambda after: [])
    del calls[:]
    previous = mr.enable_process_audit()
    mr.restore_process_audit(previous)
    assert calls == ["/backup", 1, "/set", None, "/restore"]
