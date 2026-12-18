"""The structure that closes the dual-stack lab is read back from the system, and a reading that is missing or different is red (``names.structure``, ``_dualstack_structure.py``).

No browser and no lab: the outputs of ``powershell`` (``Get-DnsClientNrptRule``) and of ``ip`` (``route show``) are stand-ins written as the systems print them, and the plan is the one of ``_dualstack_lab``.

* Windows: one rule for ``"."`` to the lab's DNS with the lab's comment, and the other rules with that comment are exactly the runner names, to the resolvers of the runner.
* Linux: the ``resolv.conf`` of each namespace names what the plan says (the lab's DNS, the trap for the client of the proxies), and no namespace has a default route the plan does not give it or a route
  through an address that is not the plan's.
* The column is read in every run, the report says what sets the structure, and a structure that was never read is red.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List

import pytest

import _dualstack_lab as lab
import _dualstack_structure as structure

pytestmark = pytest.mark.unit

RUNNER = ["time.example", ".example.net"]
RUNNER_RESOLVER = "10.1.0.4"


#: The reading of the DNS Client service as the lab leaves it: its process at the class the lab gives it.
GOOD_DNS_CLIENT = {"service": "Dnscache", "pid": 1234, "services": ["Dnscache", "NlaSvc"], "before": "Normal", "class": "High", "error": None}


def rule(name: str, namespace: List[str], servers: List[str]) -> Dict[str, Any]:
    return {"name": name, "namespace": namespace, "nameservers": servers, "comment": lab.NRPT_COMMENT}


def good_rules(runner_names: List[str]) -> List[Dict[str, Any]]:
    rules = [rule("{root}", ["."], [lab.DNS4])]
    if runner_names:
        rules.append(rule("{runner}", list(runner_names), [RUNNER_RESOLVER]))
    return rules


# ---------------------------------------------------------------------------------------------------------------------------------------------- Windows

def test_the_reading_of_the_rules_is_the_json_that_powershell_prints_whether_it_has_one_rule_or_many() -> None:
    one = '[{"Name":"{a}","Namespace":["."],"NameServers":["%s"],"Comment":"dualstack-lab"}]' % lab.DNS4
    many = '[{"Name":"{a}","Namespace":["."],"NameServers":["%s"],"Comment":"dualstack-lab"},{"Name":"{b}","Namespace":[".example.net","time.example"],"NameServers":["10.1.0.4,10.1.0.5"],"Comment":"dualstack-lab"}]' % lab.DNS4
    assert structure.parse_rules(one) == [rule("{a}", ["."], [lab.DNS4])]
    assert structure.parse_rules(many)[1] == rule("{b}", [".example.net", "time.example"], ["10.1.0.4", "10.1.0.5"])
    assert structure.parse_rules("") == structure.parse_rules("[]") == [], "no rule is an empty list, not an error"
    assert structure.parse_rules('{"Name":"{a}","Namespace":".","NameServers":"%s","Comment":"dualstack-lab"}' % lab.DNS4) == [rule("{a}", ["."], [lab.DNS4])], "one object, as PowerShell 5 prints a one-item pipeline"


def test_the_system_is_asked_for_the_rules_with_the_comment_of_the_lab(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: List[str] = []

    def powershell(script: str, check: bool = True, timeout: float = 180.0) -> "subprocess.CompletedProcess[str]":
        asked.append(script)
        if "Win32_Service" in script:      # the reading of the DNS Client service
            return subprocess.CompletedProcess([], 0, stdout=json.dumps(GOOD_DNS_CLIENT), stderr="")
        return subprocess.CompletedProcess([], 0, stdout=json.dumps([{"Name": "{r}", "Namespace": ["."], "NameServers": [lab.DNS4], "Comment": lab.NRPT_COMMENT}]), stderr="")

    monkeypatch.setattr(lab, "powershell", powershell)
    reading = structure.read_back("windows")
    assert reading == {"platform": "windows", "rules": [rule("{r}", ["."], [lab.DNS4])], "dns_client": GOOD_DNS_CLIENT}
    assert "Get-DnsClientNrptRule" in asked[0] and "'%s'" % lab.NRPT_COMMENT in asked[0], asked


def test_a_system_that_cannot_be_read_is_red_and_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    def powershell(script: str, check: bool = True, timeout: float = 180.0) -> Any:
        raise lab.LabError("powershell.exe exited 1: access denied")

    monkeypatch.setattr(lab, "powershell", powershell)
    reading = structure.read_back("windows")
    problems = structure.judge(reading)
    assert len(problems) == 1 and problems[0].startswith("names.structure windows: ") and "access denied" in problems[0], problems


def test_the_rule_for_the_root_to_the_lab_dns_alone_is_green_with_and_without_runner_names() -> None:
    assert structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": good_rules([])}, runner_names=[]) == []
    assert structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": good_rules(RUNNER)}, runner_names=RUNNER) == []
    assert structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": good_rules(["TIME.example", ".Example.net"])}, runner_names=RUNNER) == [], "a name is compared as the system compares it: without the case"
    assert structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": good_rules([])}, runner_names=[], rule_name="{root}") == []


def test_a_missing_rule_for_the_root_is_red_and_says_what_was_read() -> None:
    problems = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": []}, runner_names=[])
    assert len(problems) == 1 and "expected one rule for \".\" to %s" % lab.DNS4 in problems[0] and "read 0" in problems[0] and "no rule" in problems[0], problems
    problems = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": [rule("{x}", [".test"], [lab.DNS4])]}, runner_names=[])
    assert any("read 0" in p and "{x} namespace=.test" in p for p in problems), problems


def test_a_rule_for_the_root_to_another_resolver_is_red() -> None:
    problems = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": [rule("{root}", ["."], ["10.1.0.4"])]}, runner_names=[])
    assert len(problems) == 1 and "to send to %s only" % lab.DNS4 in problems[0] and "nameservers=10.1.0.4" in problems[0], problems
    problems = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": [rule("{root}", ["."], [lab.DNS4, "10.1.0.4"])]}, runner_names=[])
    assert len(problems) == 1, "the lab's DNS and another resolver is a second road for the names"


def test_the_rule_the_lab_made_must_be_the_rule_read() -> None:
    problems = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": good_rules([])}, runner_names=[], rule_name="{made}")
    assert len(problems) == 1 and "{made}" in problems[0] and "{root}" in problems[0], problems


def test_the_exceptions_are_exactly_the_runner_names_to_the_resolvers_of_the_runner() -> None:
    missing = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": good_rules([])}, runner_names=RUNNER)
    assert len(missing) == 1 and "exactly the 2 names of RUNNER_NAMES" in missing[0] and "time.example" in missing[0], missing
    fewer = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": good_rules(RUNNER[:1])}, runner_names=RUNNER)
    assert len(fewer) == 1 and "exactly the 2 names" in fewer[0], fewer
    more = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": good_rules(RUNNER + ["pypi.org"])}, runner_names=RUNNER)
    assert len(more) == 1 and "exactly the 2 names" in more[0], more
    to_the_lab = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": [rule("{root}", ["."], [lab.DNS4]), rule("{runner}", RUNNER, [lab.DNS4])]}, runner_names=RUNNER)
    assert len(to_the_lab) == 1 and "resolvers of the runner" in to_the_lab[0], to_the_lab
    unasked = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": good_rules(RUNNER)}, runner_names=[])
    assert len(unasked) == 1 and "no other rule" in unasked[0] and "time.example" in unasked[0], unasked


def test_two_rules_for_the_root_are_red() -> None:
    problems = structure.windows_problems({"dns_client": GOOD_DNS_CLIENT, "rules": [rule("{a}", ["."], [lab.DNS4]), rule("{b}", ["."], [lab.DNS4])]}, runner_names=[])
    assert len(problems) == 1 and "read 2" in problems[0], problems


# ---------------------------------------------------------------------------------------------------------------------------------------------- Linux

def route_texts(ns: str, extra4: str = "", extra6: str = "", skip_default: bool = False) -> Dict[str, str]:
    """What ``ip route show`` and ``ip -6 route show`` print in ``ns`` when it is as the plan says (the default routes of ``default_route_plan``, a connected route, a route back through a gateway of the plan)."""
    plan = structure.default_route_plan()[ns]
    four = ["%s/24 dev %s proto kernel scope link src %s" % (lab.v4(192, 168, 1, 0), dev, lab.v4(192, 168, 1, 2)) for _f, _g, dev in plan[:1]]
    six = ["fe80::/64 dev lo proto kernel metric 256 pref medium"]
    for family, gateway, dev in ([] if skip_default else plan):
        (four if family == 4 else six).append("default via %s dev %s%s" % (gateway, dev, "" if family == 4 else " metric 1024 pref medium"))
    return {"route4": "\n".join(four + [extra4]).strip() + "\n", "route6": "\n".join(six + [extra6]).strip() + "\n"}


def good_reading() -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for ns in lab.LinuxLab().namespaces():
        wanted = lab.resolver_plan().get(ns)
        out[ns] = {"resolv.conf": "".join("nameserver %s\n" % a for a in wanted) if wanted is not None else None, **route_texts(ns)}
    return {"platform": "linux", "namespaces": out}


def test_the_plan_gives_a_resolver_to_each_client_and_each_namespace_of_proxies() -> None:
    plan = lab.resolver_plan()
    assert set(plan) == {c.ns for c in lab.CLIENTS} | {r.ns for r in lab.ROUTERS if not r.forwards}
    assert plan[lab.client(lab.PROXY_CLIENT).ns] == (lab.PROXY_LAN4, lab.PROXY_LAN6), "the browser behind a proxy asks the trap"
    assert plan[lab.client(lab.DUAL_STACK).ns] == (lab.DNS4, lab.DNS6)
    assert plan[lab.client("cli4").ns] == (lab.DNS4,) and plan[lab.client("cli6").ns] == (lab.DNS6,)
    assert plan[lab.router("px").ns] == (lab.DNS4, lab.DNS6)


def test_a_lab_as_the_plan_says_reads_back_green() -> None:
    assert structure.linux_problems(good_reading()) == []
    assert structure.judge(good_reading()) == []


def test_the_files_the_lab_writes_are_the_files_the_reading_expects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The writer (``LinuxLab._resolver_files``) and the plan the reading judges against are one function: what the lab writes reads back green."""
    monkeypatch.setattr(lab.LinuxLab, "ETC", tmp_path)
    maker = lab.LinuxLab()
    for ns, servers in lab.resolver_plan().items():
        maker._resolver_files(ns, servers)

    def run(argv: Any, check: bool = True, timeout: float = 120.0) -> "subprocess.CompletedProcess[str]":
        ns = argv[2]
        texts = route_texts(ns)
        return subprocess.CompletedProcess(argv, 0, stdout=texts["route6" if "-6" in argv else "route4"], stderr="")

    monkeypatch.setattr(lab, "run", run)
    reading = structure.read_back("linux")
    assert sorted(reading["namespaces"]) == sorted(lab.LinuxLab().namespaces())
    assert structure.judge(reading) == []


def test_a_resolver_file_that_names_another_resolver_is_red_with_what_it_names() -> None:
    reading = good_reading()
    ns = lab.client(lab.DUAL_STACK).ns
    reading["namespaces"][ns]["resolv.conf"] = "nameserver 10.255.255.254\n"
    problems = structure.judge(reading)
    assert len(problems) == 1 and ns in problems[0] and "expected /etc/netns/%s/resolv.conf to name exactly %s, %s" % (ns, lab.DNS4, lab.DNS6) in problems[0] and "read 10.255.255.254" in problems[0], problems


def test_the_resolver_of_the_browser_behind_a_proxy_must_be_the_trap_not_the_lab_dns() -> None:
    reading = good_reading()
    ns = lab.client(lab.PROXY_CLIENT).ns
    reading["namespaces"][ns]["resolv.conf"] = "nameserver %s\nnameserver %s\n" % (lab.DNS4, lab.DNS6)
    problems = structure.judge(reading)
    assert len(problems) == 1 and ns in problems[0] and lab.PROXY_LAN4 in problems[0], problems


def test_a_missing_resolver_file_or_an_empty_one_is_red() -> None:
    reading = good_reading()
    ns = lab.client("cli4").ns
    reading["namespaces"][ns]["resolv.conf"] = None
    assert "read no file" in structure.judge(reading)[0]
    reading["namespaces"][ns]["resolv.conf"] = "# nothing\n"
    assert "read no nameserver" in structure.judge(reading)[0]


def test_a_default_route_the_plan_does_not_give_is_red_and_so_is_one_that_is_missing() -> None:
    reading = good_reading()
    ns = lab.client(lab.PROXY_CLIENT).ns      # the browser that must have no road but the proxies'
    reading["namespaces"][ns].update(route_texts(ns, extra4="default via 10.0.0.1 dev eth1"))
    problems = structure.judge(reading)
    assert len(problems) >= 1 and all(ns in p for p in problems) and any("expected the default routes of %s to be" % ns in p and "read" in p and "10.0.0.1 dev eth1" in p for p in problems), problems
    reading = good_reading()
    reading["namespaces"][ns].update(route_texts(ns, skip_default=True))
    problems = structure.judge(reading)
    assert len(problems) == 1 and "read none" in problems[0], problems


def test_a_route_through_an_address_that_is_not_the_plans_is_red_even_when_it_is_not_a_default() -> None:
    reading = good_reading()
    ns = lab.server_ns()
    reading["namespaces"][ns].update(route_texts(ns, extra4="0.0.0.0/1 via 10.0.0.1 dev eth0"))
    problems = structure.judge(reading)
    assert len(problems) == 1 and "10.0.0.1" in problems[0] and ns in problems[0], problems


def test_the_server_namespace_has_no_default_route() -> None:
    reading = good_reading()
    ns = lab.server_ns()
    reading["namespaces"][ns].update(route_texts(ns, extra6="default via %s dev s-rt46" % lab.DNS6))
    problems = structure.judge(reading)
    assert len(problems) == 1 and "expected the default routes of %s to be none" % ns in problems[0], problems


def test_a_namespace_of_the_plan_that_is_not_there_is_red() -> None:
    reading = good_reading()
    del reading["namespaces"][lab.router("px").ns]
    problems = structure.judge(reading)
    assert len(problems) == 1 and lab.router("px").ns in problems[0] and "read none" in problems[0], problems


def test_a_system_that_cannot_be_read_on_linux_is_red(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(argv: Any, check: bool = True, timeout: float = 120.0) -> Any:
        raise lab.LabError("ip exited 1: Cannot open network namespace")

    monkeypatch.setattr(lab, "run", run)
    problems = structure.judge(structure.read_back("linux"))
    assert len(problems) == 1 and problems[0].startswith("names.structure linux: ") and "Cannot open network namespace" in problems[0], problems


# ---------------------------------------------------------------------------------------------------------------------------------------------- the column of every run

def test_a_structure_that_was_never_read_is_red_and_a_reading_goes_into_the_report_with_what_sets_it() -> None:
    problems = structure.judge(None)
    assert len(problems) == 1 and problems[0].startswith("names.structure: ") and "not read back" in problems[0], problems
    said = structure.report(good_reading(), [])
    assert said["problems"] == [] and said["read"]["platform"] == "linux" and "resolver_plan" in said["set_by"], said
    windows = structure.report({"platform": "windows", "rules": good_rules([])}, ["x"])
    assert "WindowsLab._nrpt" in windows["set_by"] and lab.NRPT_COMMENT in windows["set_by"] and windows["problems"] == ["x"], windows


def test_the_matrix_reads_the_structure_in_every_run_and_puts_it_in_the_report(tmp_path: Path) -> None:
    """Gate or diagnostic, a part of the matrix is red when the structure was not read, and green when it reads as the plan says; the report has the field with the problems."""
    import test_dualstack_matrix_e2e as e2e

    dns = tmp_path / "dns-log.jsonl"
    dns.write_text(json.dumps({"name": "dual.test"}) + "\n", encoding="utf-8")
    world = e2e.World("linux", tmp_path, None, tmp_path / "ca", tmp_path / "geo", lambda net: [], tmp_path / "s.jsonl", [], None, {}, dns)
    unread = e2e.judge_all(e2e.Measured([], {}, {}, [], {}, world, {}))
    assert [c for c in unread.controls if c.startswith("names.structure")] != [] and unread.names_report["names_structure"]["read"] is None
    world.structure = good_reading()
    read = e2e.judge_all(e2e.Measured([], {}, {}, [], {}, world, {}))
    assert [c for c in read.controls if c.startswith("names.")] == [] and read.names_report["names_structure"]["problems"] == []
    reading = good_reading()
    reading["namespaces"][lab.client("cli4").ns]["resolv.conf"] = "nameserver 10.255.255.254\n"
    world.structure = reading
    wrong = e2e.judge_all(e2e.Measured([], {}, {}, [], {}, world, {}))
    assert [c for c in wrong.controls if c.startswith("names.structure linux")] != []
