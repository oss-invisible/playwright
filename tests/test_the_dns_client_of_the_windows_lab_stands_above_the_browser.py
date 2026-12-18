"""The process of the DNS Client service stands above the browser in the Windows lab, the structure reads that back, and ``he.control`` names the DNS path of the client machine (``_dualstack_lab.py``, ``_dualstack_structure.py``, ``_dualstack_heorder.py``, ``_dualstack_matrix.py``).

The defect, from e2e run 50238666671: on the Windows legs the lookups of the browser wait on the DNS Client service (``Dnscache``, an ``svchost`` process at the class NORMAL). In the startup burst of the browser every vCPU
of the runner is busy with browser threads at priority 9 and 10, the ready threads of that service did not run for 13 to 35 ms, and the AAAA answer reached Happy Eyeballs after its timer, while the lab's DNS answered in
under a millisecond (its servers are HIGH, ``say_ready``). The lab now gives the process of the service the class ``High`` at its build, reads it back, and its structure reads it again before the teardown.

No browser, no lab and no real priority class: the PowerShell of the lab is a stand-in that holds the class of a made-up process, so nothing here can reach the service of this machine.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_heorder as he  # noqa: E402
import _dualstack_lab as lab  # noqa: E402
import _dualstack_matrix as matrix  # noqa: E402
import _dualstack_structure as structure  # noqa: E402

pytestmark = pytest.mark.unit

HOST = "dual.test"


class FakeSystem:
    """The system as the PowerShell of the lab sees it, as far as the DNS Client service goes: the service ``Dnscache`` runs in the process ``pid`` (with the services ``services``) at the class ``priority``. A script that sets the
    class (``PriorityClass = '<class>'``) is obeyed unless ``refuses``, which is then the error text it reports; ``pid`` 0 is a service with no process. Every script that was run is kept."""

    def __init__(self, pid: int = 1234, priority: str = "Normal", refuses: Optional[str] = None, services: Optional[List[str]] = None) -> None:
        self.pid, self.priority, self.refuses = pid, priority, refuses
        self.services = ["Dnscache", "NlaSvc"] if services is None else services
        self.scripts: List[str] = []

    def powershell(self, script: str, check: bool = True, timeout: float = 180.0) -> "subprocess.CompletedProcess[str]":
        self.scripts.append(script)
        if "Win32_Service" not in script:
            return subprocess.CompletedProcess([], 0, stdout="", stderr="")
        before, error = self.priority, None
        if self.pid > 0 and "PriorityClass = '" in script:
            wanted = script.split("PriorityClass = '", 1)[1].split("'", 1)[0]
            if self.refuses is not None:
                error = self.refuses
            else:
                self.priority = wanted
        record = {"service": "Dnscache", "pid": self.pid, "services": self.services if self.pid > 0 else [], "before": before if self.pid > 0 else None,
                  "class": self.priority if self.pid > 0 else None, "error": error}
        return subprocess.CompletedProcess([], 0, stdout=json.dumps(record) + "\n", stderr="")

    def sets(self) -> List[str]:
        """The scripts that assign a class."""
        return [s for s in self.scripts if "PriorityClass = '" in s]


def windows_machine(monkeypatch: pytest.MonkeyPatch, system: FakeSystem) -> FakeSystem:
    monkeypatch.setattr(lab.sys, "platform", "win32")
    monkeypatch.setattr(lab, "powershell", system.powershell)
    monkeypatch.setattr(lab, "run", lambda argv, check=True, timeout=120.0: subprocess.CompletedProcess(list(argv), 0, "", ""))
    monkeypatch.setattr(lab, "remove_loopback_adapters", lambda: None)
    return system


# ---------------------------------------------------------------------------------------------------------------------------------------------- the build

def test_the_build_of_the_windows_lab_raises_the_dns_client_right_after_the_name_resolution_rule_and_keeps_the_record(monkeypatch: pytest.MonkeyPatch) -> None:
    system = windows_machine(monkeypatch, FakeSystem())
    order: List[str] = []
    monkeypatch.setattr(lab.WindowsLab, "teardown", classmethod(lambda cls, nrpt_rule=None, dns_client=None: order.append("teardown")))
    for step in ("_wait_for_adapter", "_addresses", "_free_http_port", "_nrpt"):
        monkeypatch.setattr(lab.WindowsLab, step, lambda self, *a, _s=step, **k: order.append(_s))
    real_reading = lab.dns_client_reading
    monkeypatch.setattr(lab, "dns_client_reading", lambda *a, **k: order.append("dns_client") or real_reading(*a, **k))
    import ctypes

    monkeypatch.setattr(ctypes, "windll", type("W", (), {"shell32": type("S", (), {"IsUserAnAdmin": staticmethod(lambda: 1)})}), raising=False)
    windows = lab.WindowsLab(online=lambda: (True, "ok"))
    windows.build()
    assert order == ["teardown", "_wait_for_adapter", "_addresses", "_free_http_port", "_nrpt", "dns_client", "dns_client"], order
    assert [c["after"] for c in windows.checks][-2:] == ["the name-resolution rule was added", "the DNS Client service was raised"], windows.checks
    record = windows.state()["dns_client"]
    assert record["pid"] == 1234 and record["services"] == ["Dnscache", "NlaSvc"] and record["before"] == "Normal" and record["class"] == "High" and not record["error"], record
    assert system.priority == "High" and len(system.sets()) == 1 and "'High'" in system.sets()[0]
    assert [("PriorityClass = '" in s) for s in system.scripts if "Win32_Service" in s] == [False, True], "a reading that sets nothing first, then the one that raises the class"
    assert "'" + lab.DNS_CLIENT_SERVICE + "'" in system.sets()[0] and '"' not in system.sets()[0], "one script for the one service, no double quote in it (it goes on a command line)"


@pytest.mark.parametrize("system, said", [
    (FakeSystem(priority="Normal", refuses="Access is denied"), "error: Access is denied"),
    (FakeSystem(pid=0), "(no process)"),
])
def test_a_dns_client_that_cannot_be_given_the_class_is_a_lab_that_is_not_built_and_the_message_says_where_what_how_and_the_rule(monkeypatch: pytest.MonkeyPatch, system: FakeSystem, said: str) -> None:
    windows_machine(monkeypatch, system)
    windows = lab.WindowsLab()
    with pytest.raises(lab.LabError) as raised:
        windows._raise_dns_client()
    text = str(raised.value)
    assert text.startswith("the lab was not built, no finding about ours"), text
    assert "tests/_dualstack_lab.py, WindowsLab._raise_dns_client" in text, "where"
    assert "Dnscache" in text and "pid %d" % system.pid in text and "services in that process: " in text and "class before" in text and "class read back" in text and said in text, text
    assert "to fix:" in text and "the rule:" in text and "DNS path of the client machine" in text and "stands above the browser" in text, text
    assert "\n" not in text, "one message, one line"
    assert windows.dns_client is not None, "the record is kept even when the build stops, so that the teardown can put the class back"


def test_a_class_read_back_that_is_not_the_one_asked_is_a_lab_that_is_not_built_even_when_no_error_was_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    system = windows_machine(monkeypatch, FakeSystem(priority="Normal"))

    def ignores_the_set(script: str, check: bool = True, timeout: float = 180.0) -> "subprocess.CompletedProcess[str]":
        done = FakeSystem.powershell(system, script, check, timeout)
        system.priority = "Normal"      # the system took the call and the class is still Normal when read again
        record = json.loads(done.stdout)
        record["class"] = "Normal"
        return subprocess.CompletedProcess([], 0, stdout=json.dumps(record), stderr="")

    monkeypatch.setattr(lab, "powershell", ignores_the_set)
    with pytest.raises(lab.LabError) as raised:
        lab.WindowsLab()._raise_dns_client()
    text = str(raised.value)
    assert "Dnscache" in text and "class read back Normal" in text and "WindowsLab._raise_dns_client" in text, text


@pytest.mark.parametrize("failure", [lab.LabError("powershell.exe exited 1: access denied"), lab.LabError("the DNS Client service was not read: PowerShell printed 'garbage'")])
def test_a_run_of_powershell_that_fails_after_a_good_reading_is_a_lab_that_is_not_built_and_the_record_of_the_reading_is_kept(monkeypatch: pytest.MonkeyPatch, failure: Exception) -> None:
    system = windows_machine(monkeypatch, FakeSystem(priority="Normal"))

    def fails_when_it_raises(script: str, check: bool = True, timeout: float = 180.0) -> "subprocess.CompletedProcess[str]":
        if "PriorityClass = '" in script:
            raise failure
        return system.powershell(script, check, timeout)

    monkeypatch.setattr(lab, "powershell", fails_when_it_raises)
    windows = lab.WindowsLab()
    with pytest.raises(lab.LabError) as raised:
        windows._raise_dns_client()
    text = str(raised.value)
    assert text.startswith("the lab was not built, no finding about ours"), text
    assert "tests/_dualstack_lab.py, WindowsLab._raise_dns_client" in text and "Dnscache" in text and "to fix:" in text and "the rule:" in text and "stands above the browser" in text, text
    assert "the system failed: LabError: " in text and str(failure).split(":")[0] in text and "pid 1234" in text and "class before Normal" in text, text
    assert "\n" not in text
    assert windows.dns_client is not None and windows.dns_client["pid"] == 1234 and windows.dns_client["before"] == "Normal", "the reading that sets nothing is kept: the teardown can put the class back"
    system.priority = "High"      # what a call that half-worked would have left
    monkeypatch.setattr(lab, "powershell", system.powershell)      # the system answers again at the teardown
    lab.WindowsLab.teardown(dns_client=windows.dns_client)
    assert system.priority == "Normal"


def test_the_script_has_one_assignment_only_when_it_is_asked_to_raise_and_never_a_double_quote() -> None:
    reading, raising = lab.dns_client_script(), lab.dns_client_script("High")
    assert "PriorityClass =" not in reading and "PriorityClass = 'High'" in raising
    for script in (reading, raising):
        assert '"' not in script and "Win32_Service" in script and "'Dnscache'" in script and "ConvertTo-Json -Compress" in script, script
        assert "psutil" not in script


# ---------------------------------------------------------------------------------------------------------------------------------------------- the structure

def rules_ok() -> List[Dict[str, Any]]:
    return [{"name": "{root}", "namespace": ["."], "nameservers": [lab.DNS4], "comment": lab.NRPT_COMMENT}]


def reading_of(priority: Optional[str], **more: Any) -> Dict[str, Any]:
    record = {"service": "Dnscache", "pid": 1234, "services": ["Dnscache", "NlaSvc"], "before": "Normal", "class": priority, "error": None}
    record.update(more)
    return {"platform": "windows", "rules": rules_ok(), "dns_client": record}


def test_the_structure_of_the_windows_lab_is_red_when_the_dns_client_is_not_high_or_was_not_read_and_green_when_it_is() -> None:
    """The registry test: written with names that exist before the change (the literals ``Dnscache`` and ``High``, the reading as a dict), so it is red on the old code by its assertions."""
    normal = structure.windows_problems(reading_of("Normal"), runner_names=[])
    assert any("Dnscache" in p and "High" in p and "Normal" in p and "1234" in p for p in normal), normal
    missing = structure.windows_problems({"platform": "windows", "rules": rules_ok()}, runner_names=[])
    assert any("Dnscache" in p and "High" in p for p in missing), missing
    unread = structure.windows_problems({"platform": "windows", "rules": rules_ok(), "dns_client": {"error": "RuntimeError: boom"}}, runner_names=[])
    assert any("Dnscache" in p and "boom" in p for p in unread), unread
    gone = structure.windows_problems(reading_of(None, pid=0, services=[]), runner_names=[])
    assert any("Dnscache" in p and "High" in p for p in gone), gone
    assert structure.windows_problems(reading_of("High"), runner_names=[]) == []
    for problem in normal + missing + unread:
        if "Dnscache" in problem:
            assert problem.startswith("names.structure windows: ") and "WindowsLab._raise_dns_client" in problem, problem


def test_the_reading_of_the_windows_structure_has_the_dns_client_and_only_reads_it(monkeypatch: pytest.MonkeyPatch) -> None:
    system = FakeSystem(priority="Normal")

    def powershell(script: str, check: bool = True, timeout: float = 180.0) -> "subprocess.CompletedProcess[str]":
        if "Get-DnsClientNrptRule" in script:
            system.scripts.append(script)
            return subprocess.CompletedProcess([], 0, stdout=json.dumps([{"Name": "{r}", "Namespace": ["."], "NameServers": [lab.DNS4], "Comment": lab.NRPT_COMMENT}]), stderr="")
        return system.powershell(script, check, timeout)

    monkeypatch.setattr(lab, "powershell", powershell)
    reading = structure.read_windows()
    assert reading.get("dns_client", {}).get("pid") == 1234 and reading["dns_client"]["class"] == "Normal" and reading["dns_client"]["services"] == ["Dnscache", "NlaSvc"], reading
    assert system.sets() == [] and system.priority == "Normal", "the reading sets nothing"
    assert any("Win32_Service" in s and "PriorityClass" in s for s in system.scripts) and not any("PriorityClass =" in s for s in system.scripts)
    problems = [p for p in structure.judge(structure.read_back("windows")) if "Dnscache" in p]
    assert len(problems) == 1 and "Normal" in problems[0], problems


def test_a_dns_client_reading_that_fails_is_a_reading_with_an_error_and_never_a_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    def powershell(script: str, check: bool = True, timeout: float = 180.0) -> "subprocess.CompletedProcess[str]":
        if "Get-DnsClientNrptRule" in script:
            return subprocess.CompletedProcess([], 0, stdout="[]", stderr="")
        raise lab.LabError("powershell.exe exited 1: access denied")

    monkeypatch.setattr(lab, "powershell", powershell)
    reading = structure.read_windows()
    assert "access denied" in reading["dns_client"]["error"], reading
    assert any("Dnscache" in p and "access denied" in p for p in structure.windows_problems(reading, runner_names=[]))


def test_the_structure_says_what_sets_the_dns_client() -> None:
    said = structure.report(reading_of("High"), [])
    assert "WindowsLab._raise_dns_client" in said["set_by"] and "Dnscache" in said["set_by"] and "High" in said["set_by"], said


# ---------------------------------------------------------------------------------------------------------------------------------------------- the teardown

RECORD = {"service": "Dnscache", "pid": 1234, "services": ["Dnscache"], "before": "Normal", "class": "High", "error": None}


def test_the_teardown_puts_the_class_back_when_the_service_still_runs_in_the_same_process_and_is_safe_to_call_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    system = windows_machine(monkeypatch, FakeSystem(priority="High"))
    lab.WindowsLab.teardown(dns_client=RECORD)
    assert system.priority == "Normal" and len(system.sets()) == 1 and "'Normal'" in system.sets()[0], system.sets()
    lab.WindowsLab.teardown(dns_client=RECORD)      # twice
    assert system.priority == "Normal" and len(system.sets()) == 1, "nothing is set when the class is already the one before"


def test_the_teardown_leaves_the_class_of_another_process_and_does_nothing_without_a_record(monkeypatch: pytest.MonkeyPatch) -> None:
    system = windows_machine(monkeypatch, FakeSystem(pid=4321, priority="High"))
    lab.WindowsLab.teardown(dns_client=RECORD)
    assert system.priority == "High" and system.sets() == [], "the service was restarted: its process is another one, left as it is"
    system.scripts.clear()
    lab.WindowsLab.teardown()
    lab.WindowsLab.teardown(dns_client=None)
    lab.WindowsLab.teardown(dns_client={"pid": 0, "before": None})
    assert system.priority == "High" and system.sets() == [] and not any("Win32_Service" in s for s in system.scripts), "no record, no reading of the service"


def test_a_class_that_cannot_be_put_back_is_said_on_the_standard_error_and_never_stops_the_teardown(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    system = windows_machine(monkeypatch, FakeSystem(priority="High", refuses="Access is denied"))
    lab.WindowsLab.teardown("rule-1", dns_client=RECORD)
    assert system.priority == "High"
    assert "could not put the class of the DNS Client service back" in capsys.readouterr().err
    monkeypatch.setattr(lab, "dns_client_reading", lambda *a, **k: (_ for _ in ()).throw(lab.LabError("no JSON")))
    lab.WindowsLab.teardown(dns_client=RECORD)
    assert "no JSON" in capsys.readouterr().err


# ---------------------------------------------------------------------------------------------------------------------------------------------- he.control names the DNS path

def attempt_with(a_at: float, aaaa_at: float, timer_ms: int = 500, started: float = 1024.0) -> he.Attempt:
    return he.Attempt(pointer="p", started=started, host=HOST, timer_ms=timer_ms, answers={"A": (started + a_at, True), "AAAA": (started + aaaa_at, True)})


def unheld_rows(started: float = 1024.0) -> List[Dict[str, Any]]:
    return [{"name": HOST, "type": kind, "arrived_wall": started + 0.125, "sent_wall": started + 0.125, "answered_after": 0.0, "held": 0.0} for kind in ("A", "AAAA")]


def control(attempt: he.Attempt, **keywords: Any) -> List[str]:
    return he.control("ours", None, [HOST], unheld_rows(), [Path("moz.log")], [attempt], happy_eyeballs=True, sockets=[], **keywords)


def test_an_aaaa_beyond_the_timer_is_a_problem_that_names_the_dns_path_and_when_each_answer_was_sent_and_reached_happy_eyeballs() -> None:
    path = lab.dns_path_of({"windows": {"dns_client": RECORD}})
    problems = control(attempt_with(0.25, 1.0), dns_path=path)
    assert len(problems) == 1, problems
    text = problems[0]
    assert "reached Happy Eyeballs 750 ms after the A answer, beyond the 500 ms Happy Eyeballs waits" in text, text
    assert "Dnscache" in text and "High" in text and "pid 1234" in text, text
    assert "A: the lab's DNS sent it +125 ms and it reached Happy Eyeballs +250 ms" in text, text
    assert "AAAA: the lab's DNS sent it +125 ms and it reached Happy Eyeballs +1000 ms" in text, text
    assert "answers go through " + path in text and "asked +125 ms" in text and "answered after 0 ms" in text, "the inputs that were there are still there: %s" % text
    assert "the DNS path of the client machine (the caller did not name it)" in control(attempt_with(0.25, 1.0))[0], "a fixed sentence when the caller names none"


def test_a_run_with_no_problem_never_builds_the_sentence_of_the_dns_path(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*args: Any, **keywords: Any) -> str:
        raise AssertionError("answers_by_path ran for a run with no problem")

    monkeypatch.setattr(he, "answers_by_path", never)
    assert control(attempt_with(0.25, 0.5), dns_path="p") == []
    with pytest.raises(AssertionError, match="answers_by_path ran"):
        control(attempt_with(0.25, 1.0), dns_path="p")      # a problem is where it is built


def test_the_timer_and_the_conditions_are_the_same_as_before_a_case_at_exactly_the_timer_is_no_problem_and_the_path_changes_no_verdict() -> None:
    path = "the DNS Client service of Windows (Dnscache)"
    for named in (None, path):
        assert control(attempt_with(0.25, 0.75), dns_path=named) == [], "AAAA exactly the timer after the A: not beyond it"
        assert control(attempt_with(0.25, 0.5), dns_path=named) == []
        assert len(control(attempt_with(0.25, 0.8125), dns_path=named)) == 1
    never = he.Attempt(pointer="p", started=1024.0, host=HOST, timer_ms=500, answers={"A": (1024.25, True)})
    assert "the AAAA answer never reached Happy Eyeballs" in control(never, dns_path=path)[0] and "answers go through " + path in control(never, dns_path=path)[0]
    failed = he.Attempt(pointer="p", started=1024.0, host=HOST, timer_ms=500, answers={"A": (1024.25, True), "AAAA": (1024.5, False)})
    assert "the AAAA answer reached Happy Eyeballs failed" in control(failed, dns_path=path)[0] and "Dnscache" in control(failed, dns_path=path)[0]


def test_on_a_held_network_the_order_and_the_timer_problems_name_the_path_too_and_the_lab_side_checks_do_not() -> None:
    path = "the DNS Client service of Windows (Dnscache)"
    hold = he.held_seconds()
    rows = [{"name": HOST, "type": "A", "arrived_wall": 1024.125, "sent_wall": 1024.125 + hold, "answered_after": hold}, {"name": HOST, "type": "AAAA", "arrived_wall": 1024.125, "sent_wall": 1024.125, "answered_after": 0.0}]

    def held(attempt: he.Attempt, rows_: List[Dict[str, Any]] = rows) -> List[str]:
        return he.control("ours", "A", [HOST], rows_, [Path("moz.log")], [attempt], happy_eyeballs=True, sockets=[], dns_path=path)

    before = held(attempt_with(0.1875, 0.25))      # the held A answer reached Happy Eyeballs before the AAAA
    assert len(before) == 1 and "the A answer reached Happy Eyeballs before the AAAA answer" in before[0] and "answers go through " + path in before[0], before
    inside = held(attempt_with(0.5, 0.25))      # 250 ms behind, within the 500 ms timer
    assert len(inside) == 1 and "within the 500 ms Happy Eyeballs waits" in inside[0] and "Dnscache" in inside[0], inside
    assert held(attempt_with(1.0, 0.25)) == []
    lab_side = [dict(r, answered_after=0.001, sent_wall=r["arrived_wall"] + 0.001) for r in rows]
    problems = held(attempt_with(1.0, 0.25), lab_side)
    assert len(problems) == 1 and "the network held the A answer" in problems[0] and "answers go through" not in problems[0], "a problem of the lab's own input is the lab's: it names no path"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the sentence and the verdict

def test_the_dns_path_of_a_lab_description_is_one_sentence_for_each_system_and_says_when_the_lab_did_not_record_it() -> None:
    windows = lab.dns_path_of({"windows": {"dns_client": {"service": "Dnscache", "pid": 1234, "services": ["Dnscache", "NlaSvc"], "before": "Normal", "class": "High"}}})
    for part in ("DNS Client service of Windows", "Dnscache", "pid 1234", "Dnscache, NlaSvc", "raised by the lab to High", "class before Normal", "class read back at the build High"):
        assert part in windows, (part, windows)
    linux = lab.dns_path_of({"linux": {"ds-cli46": {}}})
    assert "resolver of the C library" in linux and "/etc/netns/<ns>/resolv.conf" in linux and "no service of the system" in linux and "Dnscache" not in linux, linux
    for missing in ({"windows": {"dns_client": None}}, {"windows": {}}):
        assert "did not record" in lab.dns_path_of(missing), lab.dns_path_of(missing)
    assert "did not record" in lab.dns_path_of({}) and "did not record" in lab.dns_path_of(None)
    for text in (windows, linux):
        assert "\n" not in text


def test_a_broken_control_of_he_control_says_no_finding_about_ours_and_that_the_where_is_the_dns_path_and_another_reference_problem_keeps_its_suffix() -> None:
    problem = "he.control ours dual.test: the AAAA answer reached Happy Eyeballs 750 ms after the A answer (asked +125 ms; between the lab's DNS and Happy Eyeballs the answers go through the DNS Client service of Windows (Dnscache, pid 1234))"
    other = "names.reference something else broke"
    results = [matrix.CellResult("direct-cli46", [], reference_problems=[problem, other])]
    verdict = matrix.judge(results, [], {}, ["direct-cli46"])
    red = {line for line in verdict.red}
    control_line = next(line for line in red if "he.control ours" in line)
    assert "correct the lab or the retail build" not in control_line, control_line
    assert "control broken: no finding about ours" in control_line and "DNS path of the client machine named in the line" in control_line and "tests/_dualstack_lab.py, WindowsLab" in control_line, control_line
    old = next(line for line in red if "names.reference" in line)
    assert old.endswith("(control broken: no finding about ours; correct the lab or the retail build)"), old
    lab_side = ["he.control ours dual.test: the network held the A answer 3 ms behind the AAAA answer, and 60 ms was the least (asked +0 ms)", "he.control retail dual.test: Happy Eyeballs made no attempt for the name (asked +0 ms)",
                "he.control ours: the run was observed and its Firefox log has no file: what Happy Eyeballs was given is not measured", "he.control ours dual.test: Happy Eyeballs of ours took its first address from the A and retail's from the AAAA"]
    for line in matrix.judge([matrix.CellResult("direct-cli46", [], reference_problems=lab_side)], [], {}, ["direct-cli46"]).red:
        assert line.endswith("(control broken: no finding about ours; correct the lab or the retail build)") and "DNS path" not in line, line


def test_the_run_data_carries_the_dns_path_and_he_control_gives_it_to_the_control(monkeypatch: pytest.MonkeyPatch) -> None:
    assert matrix.RunData({}).dns_path is None and matrix.RunData({}, dns_path="p").dns_path == "p"
    seen: List[Optional[str]] = []
    monkeypatch.setattr(he, "control", lambda *a, **k: seen.append(k.get("dns_path")) or [])
    monkeypatch.setattr(he, "sources", lambda *a, **k: {})
    monkeypatch.setattr(he, "read_files", lambda *a, **k: [])
    cell = next(c for c in matrix.cells_catalogue() if c.id == "direct-cli46")
    matrix.he_control(cell, matrix.RunData({}, mozlog=[Path("x")], dns_path="the path"), None)
    assert seen == ["the path"], seen
