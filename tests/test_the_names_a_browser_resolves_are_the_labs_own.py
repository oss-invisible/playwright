"""The detector of the names that leave the dual-stack lab (``_dualstack_names.py``) and its column of the matrix (``names.control``).

The cases that were seen are the fragments of run 49732743388 (wrapper#690, cell windows.1), kept in ``tests/data/dualstack_names``: the Firefox log lines of the retail run (``cli46/standard``) and of ours
(``direct-cli46``) that name a host, and the questions the lab's DNS answered. In that run the rule of the name-resolution policy covered only the zone, the echoes and the connectivity service (today it covers "."), so the names of
Mozilla's services (Remote Settings, the signature chain, telemetry) went to the DNS of the runner: they are in the log and in no record of the lab. The detector says so; the same name in the lab's DNS log
is not outside; a literal, ``localhost`` and the HTTPS question are no names asked at all; a run observed with no log file is red, not green.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_matrix as matrix  # noqa: E402
import _dualstack_mozlog as mozlog  # noqa: E402
import _dualstack_names as lab_names  # noqa: E402

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parent / "data" / "dualstack_names"
LOG = DATA / "run-49732743388-windows-1.moz.log"
DNS_LOG = DATA / "run-49732743388-windows-1.dns-log.jsonl"
#: The names of Mozilla's services the fragment shows resolved (type 0 or an ``uri=`` of a channel), and the lab's own.
MOZILLA = ["content-signature-2.cdn.mozilla.net", "firefox.settings.services.mozilla.com", "incoming.telemetry.mozilla.org"]
LAB = ["dual.test", "v6only.test"]


def lab_names_answered() -> List[str]:
    return sorted({json.loads(line)["name"] for line in DNS_LOG.read_text(encoding="utf-8").splitlines() if line})


def test_the_names_of_the_fragment_are_read_as_the_log_says_them() -> None:
    found = lab_names.names_in_lines(LOG.read_text(encoding="utf-8").splitlines())
    assert found == set(MOZILLA + LAB), found      # h3hint.test and the attachments host are in the fragment with their HTTPS question only: that is no name asked


def test_a_name_that_the_lab_never_answered_is_outside_it() -> None:
    found = lab_names.names_in_lines(LOG.read_text(encoding="utf-8").splitlines())
    assert lab_names.outside_the_lab(found, lab_names_answered()) == MOZILLA


def test_the_same_name_in_the_dns_log_of_the_lab_is_not_outside_it() -> None:
    found = lab_names.names_in_lines(LOG.read_text(encoding="utf-8").splitlines())
    assert lab_names.outside_the_lab(found, lab_names_answered() + MOZILLA) == []


def test_a_literal_localhost_and_an_https_question_are_no_names_asked() -> None:
    lines = [
        "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [198.51.100.65]<^partitionKey=%28https%2C198.51.100.65%29> type 0. [this=2000a0ad830]",
        "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [2001:db8:651::65]<> type 0. [this=2000a0ad830]",
        "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [localhost]<> type 0. [this=2000a0ad830]",
        "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [remote-settings.localhost]<> type 0. [this=2000a0ad830]",
        "2026-12-16 06:28:49.818000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [firefox-settings-attachments.cdn.mozilla.net]<> type 65. [this=2000a0ad830]",
        "2026-12-16 06:28:52.906000 UTC - [Parent 6852: Socket Thread]: V/nsHttp HappyEyeballsEvent::Tag::SendDnsQuery id=0 hostname=cloudflare-dns.com",
        "2026-12-16 06:28:53.100000 UTC - [Parent 6852: Main Thread]: V/nsHttp uri=http://[2001:db8:651::65]:80/x",
        "2026-12-16 06:28:53.100000 UTC - [Parent 6852: Main Thread]: V/nsHttp uri=http://127.0.0.1:8080/x",
    ]
    assert lab_names.names_in_lines(lines) == set()


def test_the_prefix_of_a_port_the_case_and_the_final_dot_do_not_make_a_name() -> None:
    assert lab_names.normal("_62564._https.Dual.TEST.") == "dual.test"
    assert lab_names.outside_the_lab(["_62564._https.dual.test", "DUAL.test."], ["dual.test"]) == []


def test_the_log_files_of_a_run_are_read_compressed_or_not(tmp_path: Path) -> None:
    plain, packed = tmp_path / "a.moz.log", tmp_path / "b.moz.log.gz"
    plain.write_text(LOG.read_text(encoding="utf-8"), encoding="utf-8")
    with gzip.open(packed, "wt", encoding="utf-8") as handle:
        handle.write(LOG.read_text(encoding="utf-8"))
    assert lab_names.names_in_files([plain]) == lab_names.names_in_files([packed]) == lab_names.names_in_lines(LOG.read_text(encoding="utf-8").splitlines())


def test_a_run_that_resolved_a_name_outside_the_lab_is_red_and_lists_it() -> None:
    problems = lab_names.control("retail", [LOG], lab_names_answered())
    assert len(problems) == 1 and all(name in problems[0] for name in MOZILLA) and "dual.test" not in problems[0], problems


def test_a_run_whose_names_the_lab_answered_is_green() -> None:
    assert lab_names.control("ours", [LOG], lab_names_answered() + MOZILLA) == []


def test_a_run_that_was_not_observed_is_not_judged_and_one_that_left_no_log_is_red() -> None:
    assert lab_names.control("ours", None, []) == []
    problems = lab_names.control("ours", [], [])
    assert len(problems) == 1 and "no file" in problems[0], problems


def test_the_column_of_the_matrix_is_on_because_the_lab_of_windows_sends_every_name_to_its_dns() -> None:
    assert matrix.NAMES_CONTROL_ON is True, "the lab is closed (the rule for \".\" on Windows, resolv.conf on Linux): a name that leaves it is red"
    run = matrix.RunData(record={}, declared=None, site_log=[], echo_log=[], mozlog=[LOG])
    problems = matrix.names_control_problems({"retail-x": run}, lab_names_answered())
    assert len(problems) == 1 and "firefox.settings.services.mozilla.com" in problems[0], problems


def test_a_name_the_lab_dns_was_asked_and_the_zone_does_not_have_is_information_never_red() -> None:
    """Source: a browser asks names the lab does not know and the lab refuses them (21 to 37 in a part on Linux, measured): the name stayed in the lab, so it is no leak. The function that turned it red is gone."""
    zone = ["dual.test", "firefox.settings.services.mozilla.com", "example.org"]
    asked = ["dual.test", "_443._https.firefox.settings.services.mozilla.com", "EXAMPLE.ORG.", "127.0.0.1", "foo.localhost", "incoming.telemetry.mozilla.org", "ads.example.net"]
    assert matrix.names_asked_outside_the_zone(asked, zone) == ["ads.example.net", "incoming.telemetry.mozilla.org"]
    assert matrix.names_asked_outside_the_zone(["dual.test"], zone) == []
    assert not hasattr(matrix, "names_asked_problems"), "a name the lab refused is no longer a column that can turn red"


def _world(tmp_path: Path, asked: List[str], structure: Optional[Dict[str, Any]] = None) -> Any:
    """A world with a lab's DNS log that was asked ``asked``, and nothing else (no server, no browser)."""
    import test_dualstack_matrix_e2e as e2e

    dns = tmp_path / "dns-log.jsonl"
    dns.write_text("".join(json.dumps({"name": name}) + "\n" for name in asked), encoding="utf-8")
    world = e2e.World("windows", tmp_path, None, tmp_path / "ca", tmp_path / "geo", lambda net: [], tmp_path / "s.jsonl", [], None, {}, dns)
    world.structure = structure if structure is not None else good_structure()
    return world


def good_structure() -> Dict[str, Any]:
    """What the system says of a closed Windows lab: the rule for "." to the lab's DNS and, when the lab has runner names, their rule to the resolvers of the runner."""
    import _dualstack_lab as lab

    rules = [{"name": "{rule-root}", "namespace": ["."], "nameservers": [lab.DNS4], "comment": lab.NRPT_COMMENT}]
    if lab.RUNNER_NAMES:
        rules.append({"name": "{rule-runner}", "namespace": list(lab.RUNNER_NAMES), "nameservers": ["10.1.0.4"], "comment": lab.NRPT_COMMENT})
    return {"platform": "windows", "rules": rules}


def test_a_lab_that_refused_names_outside_its_zone_and_leaked_none_is_not_red(tmp_path: Path) -> None:
    """The lab was asked names its zone does not have and refused them; no Firefox log shows a name outside the lab: the verdict of the names is green, and the report lists the refused names."""
    import test_dualstack_matrix_e2e as e2e

    world = _world(tmp_path, ["dual.test", "ads.example.net", "incoming.telemetry.mozilla.org"])
    outcome = e2e.judge_all(e2e.Measured([], {}, {}, [], {}, world, {}))
    assert [c for c in outcome.controls if c.startswith("names.")] == [], outcome.controls
    assert outcome.names_report["names_asked_outside_the_zone"] == ["ads.example.net", "incoming.telemetry.mozilla.org"]


def test_a_name_a_firefox_log_shows_resolved_that_the_lab_never_saw_is_red_in_the_verdict(tmp_path: Path) -> None:
    import test_dualstack_matrix_e2e as e2e

    world = _world(tmp_path, ["dual.test", "v6only.test"])      # the lab never saw the telemetry name that the log shows (the zone has the other two names of Mozilla)
    run = matrix.RunData(record={}, declared=None, mozlog=[LOG])
    problems, report = e2e.judge_names(world, {"retail-x": run})
    assert len(problems) == 1 and problems[0].startswith("names.control retail-x: ") and "incoming.telemetry.mozilla.org" in problems[0] and "firefox.settings" not in problems[0], problems
    assert report["names_asked_outside_the_zone"] == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- the diagnostic runs: each selected run has its log, and it holds the resolver's lines

DIAGNOSTIC = {mozlog.OPTION: "1"}
RESOLVING = "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/nsHostResolver Resolving host [dual.test]<> type 0. [this=2000a0ad830]\n"
HTTP_ONLY = "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: V/nsHttp uri=http://dual.test:80/x\n"


def _log(path: Path, text: str) -> List[Path]:
    path.write_text(text, encoding="utf-8")
    return [path]


def test_in_a_diagnostic_run_a_selected_run_without_a_log_or_without_resolver_lines_is_red(tmp_path: Path) -> None:
    import test_dualstack_matrix_e2e as e2e

    world = _world(tmp_path, ["dual.test"])
    none = matrix.RunData(record={}, declared=None, mozlog=None)
    empty = matrix.RunData(record={}, declared=None, mozlog=[])
    silent = matrix.RunData(record={}, declared=None, mozlog=_log(tmp_path / "silent.moz.log", HTTP_ONLY))
    fine = matrix.RunData(record={}, declared=None, mozlog=_log(tmp_path / "fine.moz.log", RESOLVING + HTTP_ONLY))
    runs = {"ours-direct-cli46": none, "ours-remote-cli46": empty, "ours-proxy-socks5-both-v4": silent, "retail-cli46_standard": fine}
    problems, _report = e2e.judge_names(world, runs, DIAGNOSTIC)
    assert len(problems) == 3, problems
    assert any(p.startswith("names.control ours-direct-cli46: ") and "no Firefox log was carried" in p for p in problems), problems
    assert any(p.startswith("names.control ours-remote-cli46: ") and "no file" in p for p in problems), problems
    assert any(p.startswith("names.control ours-proxy-socks5-both-v4: ") and "no nsHostResolver line" in p for p in problems), problems


def test_in_a_diagnostic_run_the_names_a_selected_run_resolved_are_judged_like_any_other(tmp_path: Path) -> None:
    import test_dualstack_matrix_e2e as e2e

    world = _world(tmp_path, ["dual.test"])
    leak = RESOLVING.replace("dual.test", "incoming.telemetry.mozilla.org")
    run = matrix.RunData(record={}, declared=None, mozlog=_log(tmp_path / "leak.moz.log", RESOLVING + leak))
    problems, _report = e2e.judge_names(world, {"ours-direct-cli46": run}, DIAGNOSTIC)
    assert len(problems) == 1 and "incoming.telemetry.mozilla.org" in problems[0] and "ours-direct-cli46" in problems[0], problems


def test_the_run_of_the_resolver_free_modules_needs_a_log_and_no_resolver_line(tmp_path: Path) -> None:
    """The retail run of ``proxy-socks4-v6`` is logged with ``signaling`` and ``mtransport`` (``mozlog.SOCKS4_V6_MOZ_LOG``): it must have a log, and a log without ``nsHostResolver`` is what it was asked for."""
    import test_dualstack_matrix_e2e as e2e

    run_id = "retail-clipx_socks4-v6_standard"
    assert not mozlog.logs_names(run_id) and mozlog.logs_names("ours-direct-cli46")
    world = _world(tmp_path, ["dual.test"])
    made = matrix.RunData(record={}, declared=None, mozlog=_log(tmp_path / "ice.moz.log", "2026-12-16 06:28:52.659000 UTC - [Parent 6852: Main Thread]: D/signaling something\n"))
    assert e2e.judge_names(world, {run_id: made}, DIAGNOSTIC)[0] == []
    assert len(e2e.judge_names(world, {run_id: matrix.RunData(record={}, declared=None, mozlog=None)}, DIAGNOSTIC)[0]) == 1


def test_a_run_that_is_not_selected_or_a_normal_run_has_no_such_requirement(tmp_path: Path) -> None:
    import test_dualstack_matrix_e2e as e2e

    world = _world(tmp_path, ["dual.test"])
    unlogged = matrix.RunData(record={}, declared=None, mozlog=None)
    assert e2e.judge_names(world, {"ours-direct-cli46": unlogged}, {})[0] == [], "a normal run (the option is off) asks for no log"
    assert e2e.judge_names(world, {"ours-some-other-cell": unlogged}, DIAGNOSTIC)[0] == [], "a run that is not selected is not required"
    assert mozlog.required_logs(["ours-direct-cli46", "ours-some-other-cell"], DIAGNOSTIC) == {"ours-direct-cli46": True}
    assert mozlog.required_logs(["ours-direct-cli46"], {}) == {}


def test_a_selected_run_carries_its_files_to_the_verdict_only_in_a_diagnostic_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Source of the files: ``world.mozlogs``. Observed runs carry them always (the control of Happy Eyeballs); a selected run that is not observed carries them when the option is on; any other run carries none."""
    import test_dualstack_matrix_e2e as e2e

    world = _world(tmp_path, [])
    made = [tmp_path / "a.moz.log.gz"]
    world.mozlogs = {"ours-proxy-socks5-both-v4": made, "ours-some-other-cell": made}
    monkeypatch.delenv(mozlog.OPTION, raising=False)
    assert e2e.run_log(world, "ours-proxy-socks5-both-v4", observed=False) is None
    assert e2e.run_log(world, "ours-some-other-cell", observed=True) == made
    monkeypatch.setenv(mozlog.OPTION, "1")
    assert e2e.run_log(world, "ours-proxy-socks5-both-v4", observed=False) == made
    assert e2e.run_log(world, "ours-some-other-cell", observed=False) is None
    assert e2e.run_log(world, "ours-direct-cli46", observed=False) == [], "a selected run that left no file is an empty list: red, not unjudged"


def test_the_column_of_the_matrix_lists_the_names_when_it_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(matrix, "NAMES_CONTROL_ON", True)
    seen = matrix.RunData(record={}, declared=None, site_log=[], echo_log=[], mozlog=[LOG])
    unseen = matrix.RunData(record={}, declared=None, site_log=[], echo_log=[], mozlog=None)
    problems = matrix.names_control_problems({"retail-x": seen, "ours-y": unseen}, lab_names_answered())
    assert len(problems) == 1 and problems[0].startswith("names.control retail-x: ") and "firefox.settings.services.mozilla.com" in problems[0], problems
