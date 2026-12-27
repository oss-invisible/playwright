"""What the jobs of the dual-stack matrix in ``.github/workflows/e2e.yml`` take from a dispatch of the workflow, read from the file with no runner.

* ``dualstack_mozlog`` (boolean, off): the Firefox log of the five diagnostic runs (``tests/_dualstack_mozlog.py``). Both jobs, Linux and Windows, hand it to the tests as ``DUALSTACK_MOZLOG``, the variable the
  module reads; a run that nobody dispatched with the option on is a normal run, with no ``MOZ_LOG``.
* the core of the "ours" leg: both jobs run the core of the round, the one every job of the workflow installs (the wheel built from the branch of the core, or the pinned core of the index); no second pin names a core commit, and a step is red when the core the matrix imports is not the pin. The input ``core_ref`` of a dispatch installs a commit instead.
* ``mozilla_unreachable`` (boolean, off): a step before the lab, in both jobs, blocks in the firewall of the runner the addresses of the production names of Mozilla and proves the block
  (``scripts/dualstack_mozilla_unreachable.py``); a step that always runs takes the rules away at the end of the job; the report of the matrix says whether the input was on (``mozilla_unreachable``).

THE PROOF (a) OF THE CLOSED LAB: two dispatches of ``e2e.yml`` on the same ref, one with Mozilla reachable and one without, must read the same outcome.

    gh workflow run e2e.yml --repo oss-invisible/playwright --ref <branch> -f only=dualstack -f mozilla_unreachable=false
    gh workflow run e2e.yml --repo oss-invisible/playwright --ref <branch> -f only=dualstack -f mozilla_unreachable=true

and, with the ids of the two runs (the artifacts ``dualstack-linux-*`` and ``dualstack-windows-*`` hold ``dualstack-matrix-<system>-<part>.json``):

    gh run download <id of the run with the input off> --repo oss-invisible/playwright --pattern 'dualstack-*' --dir reachable
    gh run download <id of the run with the input on>  --repo oss-invisible/playwright --pattern 'dualstack-*' --dir unreachable
    python scripts/compare_dualstack_reports.py reachable unreachable

The comparator pairs the reports by name, prints every reading, verdict row or ``red`` entry that differs and exits 1 if there is one. The only line the proof may print is ``# the runs differ in the input
mozilla_unreachable: MAIN reachable, BRANCH unreachable`` (it says which run is which and does not change the exit status); the exit status is 0.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _dualstack_matrix as matrix  # noqa: E402
import _dualstack_mozilla as mozilla  # noqa: E402
import _dualstack_mozlog as mozlog  # noqa: E402
import compare_dualstack_reports as compare  # noqa: E402
import dualstack_mozilla_unreachable as unreachable  # noqa: E402

pytestmark = pytest.mark.unit

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "e2e.yml"
JOBS = ("e2e-dualstack-linux", "e2e-dualstack-windows")


def jobs() -> Dict[str, str]:
    """The text of each job of the workflow, by its name (a job starts at a line of two spaces and its name, and ends at the next one)."""
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index("\njobs:\n")
    parts = re.split(r"(?m)^  ([A-Za-z0-9_-]+):\s*$", text[start:])
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def inputs() -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    return text[text.index("  workflow_dispatch:"):text.index("\npermissions:")]


def test_the_dispatch_has_a_boolean_option_for_the_firefox_log_and_it_is_off_by_default() -> None:
    declared = inputs()
    block = declared[declared.index("      dualstack_mozlog:"):]
    block = block.split("\n      core_ref:")[0] if "\n      core_ref:" in block else block
    assert "default: false" in block and "type: boolean" in block and "required: false" in block, block


def test_both_dualstack_jobs_hand_the_option_to_the_tests_under_the_name_the_module_reads() -> None:
    found = jobs()
    for name in JOBS:
        assert name in found, "%s is not a job of the workflow: %s" % (name, sorted(found))
        assert "      %s: ${{ inputs.dualstack_mozlog && '1' || '' }}" % mozlog.OPTION in found[name], "%s does not set %s from the input" % (name, mozlog.OPTION)
        assert mozlog.diagnostic({mozlog.OPTION: "1"}) is True and mozlog.diagnostic({mozlog.OPTION: ""}) is False


def test_no_other_job_sets_the_option_so_no_normal_run_logs() -> None:
    found = jobs()
    assert [name for name, body in found.items() if mozlog.OPTION in body and name not in JOBS] == [], "only the dual-stack jobs read the option"


def test_the_core_of_the_lab_is_the_core_of_the_round_and_a_dispatch_may_name_a_commit_instead() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "DUALSTACK_CORE_REF" not in text, "no second pin: the core of the lab is the core of the round (the wheel of the branch, or the pinned core of the index)"
    found = jobs()
    for name in JOBS:
        body = found[name]
        step = body[body.index("      - name: The core of the lab is the core of the round"):]
        step = step[:step.index("      - name: The number of parts")]
        assert "if:" not in step, "%s: the proof of the core runs in every run, only the install of a commit is for a dispatch" % name
        assert "CORE_REF: ${{ inputs.core_ref }}" in step and "PIN: ${{ needs.core-on-index.outputs.pin }}" in step, name
        install = step[step.index('if [ -n "$CORE_REF" ]; then'):step.index("\n          fi\n") ]
        assert "pip install --no-deps --force-reinstall \"invisible-core @ git+https://github.com/oss-invisible/core@${CORE_REF}\"" in install, name
        assert "ok = dist.version == pin" in step and "sys.exit(0 if ok else 1)" in step, "%s is red when the core the matrix imports is not the pin" % name
        wheel = body.index("uses: ./.github/actions/core-from-branch")
        assert wheel < body.index('pip install ".[dev]"') < body.index("      - name: The core of the lab is the core of the round"), "%s: the wheel of the branch comes first, then the package, then the proof" % name


def test_no_place_of_the_workflow_names_a_core_commit() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.findall(r"\b[0-9a-f]{40}\b(?=\s*$)", text, flags=re.M) == [], "a 40-hex commit alone on its line would be a second pin of a core"


# ---------------------------------------------------------------------------------------------------------------- mozilla_unreachable

STEP = "      - name: Mozilla unreachable from the runner"
UNBLOCK = "      - name: Mozilla reachable again"
MATRIX = {"e2e-dualstack-linux": "      # Two parts, parts 2*pair-1 and 2*pair of DUALSTACK_PARTS", "e2e-dualstack-windows": "      - name: The matrix, part ${{ matrix.part }}"}
LAST_DOWNLOAD = {"e2e-dualstack-linux": "      - name: The retail Firefox 162.0.2 (fetched", "e2e-dualstack-windows": "      - name: The retail Firefox 162.0.2 (fetched"}
RUN = {"e2e-dualstack-linux": "sudo -H -E env -u XDG_RUNTIME_DIR \"PATH=$PATH\" python scripts/dualstack_mozilla_unreachable.py", "e2e-dualstack-windows": "python scripts/dualstack_mozilla_unreachable.py"}


def step(body: str, start: str) -> str:
    """The text of the step of a job that starts with ``start``, up to the next line that starts a step or a comment of the job."""
    text = body[body.index(start):]
    end = re.search(r"(?m)^      (?:- |#)", text[len(start):])
    return text[:len(start) + end.start()] if end else text


def test_the_dispatch_has_a_boolean_option_that_makes_mozilla_unreachable_and_it_is_off_by_default() -> None:
    declared = inputs()
    block = declared[declared.index("      mozilla_unreachable:"):]
    assert "default: false" in block and "type: boolean" in block and "required: false" in block, block
    assert "-f only=dualstack" in block, "the description says how the proof is dispatched"


def test_both_dualstack_jobs_hand_the_option_to_the_report_and_no_other_job_has_it() -> None:
    found = jobs()
    for name in JOBS:
        assert "      %s: ${{ inputs.mozilla_unreachable && '1' || '' }}" % mozilla.UNREACHABLE_OPTION in found[name], name
    code = {name: "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#")) for name, body in found.items()}      # the comment above a job is the tail of the job before it
    assert [name for name, body in code.items() if "mozilla_unreachable" in body and name not in JOBS] == []
    assert mozilla.unreachable({mozilla.UNREACHABLE_OPTION: "1"}) is True and mozilla.unreachable({mozilla.UNREACHABLE_OPTION: ""}) is False and mozilla.unreachable({}) is False


@pytest.mark.parametrize("name", JOBS)
def test_the_block_is_a_step_of_the_job_before_the_lab_and_after_every_download_and_runs_only_when_asked(name: str) -> None:
    body = jobs()[name]
    assert body.count(STEP) == 1 and body.count(UNBLOCK) == 1, "one step to block and one to unblock in %s" % name
    assert body.index(LAST_DOWNLOAD[name]) < body.index(STEP) < body.index(MATRIX[name]), "the block comes after the last download of the job and before the matrix (the lab is built inside it)"
    block = step(body, STEP)
    assert "        if: inputs.mozilla_unreachable\n" in block, "without the input nothing runs: %s" % block
    assert RUN[name] + " block --report \"$RUNNER_TEMP/dualstack-report/mozilla-unreachable.json\"" in block, block


@pytest.mark.parametrize("name", JOBS)
def test_the_rules_are_taken_away_by_a_step_that_always_runs_before_the_artifacts_are_made_and_only_when_the_block_was_asked(name: str) -> None:
    body = jobs()[name]
    undo = step(body, UNBLOCK)
    assert "        if: always() && inputs.mozilla_unreachable\n" in undo and RUN[name] + " unblock" in undo, undo
    assert body.index(MATRIX[name]) < body.index(UNBLOCK) < body.index("      - name: Upload the report"), "after the matrix, before the upload that needs the network"


def test_the_names_blocked_are_the_ones_a_firefox_uses_and_the_two_the_lab_answers_itself() -> None:
    names = set(unreachable.NAMES)
    assert len(names) == len(unreachable.NAMES), "no name twice"
    asked = {"firefox.settings.services.mozilla.com", "content-signature-2.cdn.mozilla.net", "location.services.mozilla.com", "incoming.telemetry.mozilla.org", "merino.services.mozilla.com", "ads.mozilla.org",
             "aus5.mozilla.org", "push.services.mozilla.com", "detectportal.firefox.com", "normandy.cdn.mozilla.net", "shavar.services.mozilla.com", "tracking-protection.cdn.mozilla.net"}
    assert asked <= names, sorted(asked - names)
    assert set(mozilla.hosts()) <= names, "the two names of the Mozilla of the lab are blocked on the runner: %s" % sorted(set(mozilla.hosts()) - names)
    assert unreachable.PROOF_NAME in names and unreachable.PROOF_NAME == "firefox.settings.services.mozilla.com"


def test_the_block_drops_the_addresses_of_both_families_in_a_chain_that_output_jumps_to_and_not_in_forward() -> None:
    commands = unreachable.linux_commands(["192.0.2.1", "192.0.2.2"], ["2001:db8::1"])
    flat = [" ".join(c) for c in commands]
    assert "iptables -w -A %s -d 192.0.2.1 -j DROP" % unreachable.CHAIN in flat and "iptables -w -A %s -d 192.0.2.2 -j DROP" % unreachable.CHAIN in flat
    assert "ip6tables -w -A %s -d 2001:db8::1 -j DROP" % unreachable.CHAIN in flat and not any(c.startswith("iptables") and "2001:db8" in c for c in flat), "each family in its own tool"
    assert "iptables -w -I OUTPUT 1 -j %s" % unreachable.CHAIN in flat and "ip6tables -w -I OUTPUT 1 -j %s" % unreachable.CHAIN in flat
    assert not any("FORWARD" in c for c in flat), "the namespaces of the lab do not leave the host (tests/_dualstack_lab.py): nothing of the lab goes through FORWARD"
    assert all(c[0] in ("iptables", "ip6tables") for c in commands) and flat.index("iptables -w -N %s" % unreachable.CHAIN) < flat.index("iptables -w -I OUTPUT 1 -j %s" % unreachable.CHAIN), "the chain is filled before OUTPUT jumps to it"


def test_on_windows_the_block_is_one_outbound_block_rule_per_chunk_of_addresses_in_one_group() -> None:
    import inspect

    source = inspect.getsource(unreachable.apply)
    assert "New-NetFirewallRule" in source and "-Direction Outbound -Action Block" in source and "-RemoteAddress" in source and "-Group" in source
    assert "Remove-NetFirewallRule -Group" in inspect.getsource(unreachable.remove), "every rule of the group is removed, whatever their number"


def test_the_script_changes_nothing_when_it_is_not_on_a_runner(monkeypatch, capsys) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)

    def forbidden(*args, **kwargs):
        raise AssertionError("a command was run on a machine that is not a runner: %r" % (args,))

    monkeypatch.setattr(subprocess, "run", forbidden)
    assert unreachable.main(["block", "--report", "unused.json"]) == 2 and unreachable.main(["unblock"]) == 2
    assert "runner of GitHub Actions only" in capsys.readouterr().err


def test_the_names_are_resolved_for_both_families_and_a_name_that_does_not_resolve_is_listed_not_red(monkeypatch) -> None:
    import socket

    def getaddrinfo(name, port, family, kind):
        if name == "gone.example":
            raise socket.gaierror("no such name")
        return [(family, kind, 6, "", ("192.0.2.%d" % (7 if family == socket.AF_INET else 0), port) if family == socket.AF_INET else ("2001:db8::7", port, 0, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    got = unreachable.resolve(["a.example", "gone.example"], rounds=2, pause=0)
    assert got["a.example"] == {"ipv4": ["192.0.2.7"], "ipv6": ["2001:db8::7"], "errors": []}
    assert got["gone.example"]["ipv4"] == [] and len(got["gone.example"]["errors"]) == 2
    assert unreachable.addresses(got) == (["192.0.2.7"], ["2001:db8::7"])


def blocked(monkeypatch, tmp_path, reached, resolved=None):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    applied = []
    resolved = resolved if resolved is not None else {unreachable.PROOF_NAME: {"ipv4": ["192.0.2.1"], "ipv6": ["2001:db8::1"], "errors": []}, "other.example": {"ipv4": ["192.0.2.2"], "ipv6": [], "errors": []}}
    monkeypatch.setattr(unreachable, "resolve", lambda: resolved)
    monkeypatch.setattr(unreachable, "apply", lambda v4, v6, work: applied.append((list(v4), list(v6))))
    monkeypatch.setattr(unreachable, "prove", lambda r: {"name": unreachable.PROOF_NAME, "connections": {}, "request": "", "reached": list(reached)})
    report = tmp_path / "out" / "mozilla-unreachable.json"
    return unreachable.main(["block", "--report", str(report)]), applied, report


def test_the_block_writes_the_names_and_addresses_and_is_green_only_when_nothing_gets_through(monkeypatch, tmp_path, capsys) -> None:
    code, applied, report = blocked(monkeypatch, tmp_path, reached=[])
    assert code == 0 and applied == [(["192.0.2.1", "192.0.2.2"], ["2001:db8::1"])]
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["mozilla_unreachable"] is True and data["names"][unreachable.PROOF_NAME]["ipv4"] == ["192.0.2.1"] and data["blocked_ipv6"] == ["2001:db8::1"] and data["proof"]["reached"] == [] and data["problems"] == []


def test_the_step_is_red_when_a_connection_still_goes_through_and_when_the_proof_name_does_not_resolve(monkeypatch, tmp_path, capsys) -> None:
    code, applied, report = blocked(monkeypatch, tmp_path, reached=["192.0.2.1"])
    assert code == 1 and applied and "still reachable" in capsys.readouterr().out
    assert json.loads(report.read_text(encoding="utf-8"))["problems"], "the report says why"
    code, applied, report = blocked(monkeypatch, tmp_path, reached=[], resolved={unreachable.PROOF_NAME: {"ipv4": [], "ipv6": [], "errors": ["ipv4: no such name"]}})
    assert code == 1 and applied == [] and "cannot be proved" in capsys.readouterr().out, "nothing is blocked that cannot be proved"


def test_the_report_of_the_matrix_says_whether_the_input_was_on_and_the_comparator_names_which_run_is_which(tmp_path, capsys) -> None:
    text = (Path(__file__).resolve().parent / "test_dualstack_matrix_e2e.py").read_text(encoding="utf-8")
    assert '"mozilla_unreachable": mozilla.unreachable()' in text, "write_report puts the field in every report"
    report = {"part": "1/3", "platform": "linux", "red": [], "cells": {}, "os_perimeter": {}, "diagnosis": {}, "known": [], "mozilla_unreachable": True}
    assert "unreachable from the runner for this run" in matrix.render_markdown(report) and "unreachable from the runner" not in matrix.render_markdown({**report, "mozilla_unreachable": False})
    on, off = {"cells": {}, "mozilla_unreachable": True}, {"cells": {}}
    assert compare.mozilla_note(off, on) == "the runs differ in the input mozilla_unreachable: MAIN reachable, BRANCH unreachable"
    assert compare.mozilla_note(on, off).startswith("the runs differ") and compare.mozilla_note(on, on) == "" and compare.mozilla_note(off, off) == ""
    for folder, data in (("reachable", off), ("unreachable", on)):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "dualstack-matrix-linux-1of3.json").write_text(json.dumps(data), encoding="utf-8")
    assert compare.main([str(tmp_path / "reachable"), str(tmp_path / "unreachable")]) == 0, "two runs that read the same are the proof, whichever is which"
    assert capsys.readouterr().out == "# the runs differ in the input mozilla_unreachable: MAIN reachable, BRANCH unreachable\n"
    assert compare.main([str(tmp_path / "reachable"), str(tmp_path / "reachable")]) == 0 and capsys.readouterr().out == "", "a report compared with itself prints nothing"


def test_the_two_dispatches_of_the_proof_are_written_in_the_workflow_and_in_this_docstring() -> None:
    commands = ["gh workflow run e2e.yml --repo oss-invisible/playwright --ref <branch> -f only=dualstack -f mozilla_unreachable=%s" % value for value in ("false", "true")]
    compare_line = "python scripts/compare_dualstack_reports.py reachable unreachable"
    for where in (WORKFLOW.read_text(encoding="utf-8"), __doc__):
        for command in commands + [compare_line]:
            assert command in where, command
