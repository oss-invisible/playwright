"""A browser test a change adds or touches runs fifteen times in its pull request: ten in a row on one machine and once on each of five more.

The same code gives the same outcome every time, or the test (or what it tests) has a defect; and a test that fails every time is no better.
This file holds the three parts apart: what is picked (scripts/ci_changed_browser.py), what is refused of the junit files, and that
changed-browser.yml and tests.yml run it the way the script counts it.
"""
import importlib.util
import re
from pathlib import Path
from xml.sax.saxutils import quoteattr

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ci_changed_browser", ROOT / "scripts" / "ci_changed_browser.py")
TOOL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TOOL)
# The script of the verdict action of oss-invisible/core that the gate calls, a copy of it at the commit the gate pins.
_copy = importlib.util.spec_from_file_location("core_verdict", ROOT / "tests" / "pinned" / "core-verdict.py")
VERDICT = importlib.util.module_from_spec(_copy)
_copy.loader.exec_module(VERDICT)


def _read(name):
    return (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8").replace("\r\n", "\n")


def _job(name, job):
    return re.search(r"^  %s:\n(?:(?:    .*)?\n)+" % re.escape(job), _read(name), re.M).group(0)


def test_ten_in_a_row_and_five_machines_of_their_own():
    assert TOOL.IN_A_ROW == 10 and TOOL.LEGS == ("row", "new-1", "new-2", "new-3", "new-4", "new-5") and TOOL.RUNS == 15


def _row(rid, os_, tests, marker="e2e", **more):
    return dict(id=rid, os=os_, tests=tests, marker=marker, **more)


def test_the_files_of_an_ordinary_row_are_repeated_on_the_systems_that_hold_them():
    rows = [_row("wrapper.e2e.suite.linux.1", ["linux"], ["tests/test_a_e2e.py"]),
            _row("wrapper.e2e.suite.windows.2", ["windows"], ["tests/test_b_e2e.py"]),
            _row("wrapper.e2e.coherence.fonts", ["linux", "windows"], ["tests/test_c_e2e.py"]),
            _row("wrapper.unit.all.linux", ["linux"], ["tests/test_d.py"], marker="not e2e")]
    files, elsewhere = TOOL.pick(["tests/test_a_e2e.py", "tests/test_b_e2e.py", "tests/test_c_e2e.py", "tests/test_d.py"], rows)
    assert files == {"linux": ["tests/test_a_e2e.py", "tests/test_c_e2e.py"], "windows": ["tests/test_b_e2e.py", "tests/test_c_e2e.py"]}
    assert elsewhere == {"linux": {}, "windows": {}}


@pytest.mark.parametrize("row", [
    _row("wrapper.e2e.udp.exit", ["linux"], ["tests/test_root_e2e.py"], needs_root=True),
    _row("wrapper.e2e.stock_twin.fonts", ["linux"], ["tests/test_root_e2e.py"]),
    _row("wrapper.e2e.network.cells", ["linux"], ["tests/test_root_e2e.py"]),
])
def test_a_browser_test_only_a_lab_can_run_is_named_and_not_passed_over(row):
    files, elsewhere = TOOL.pick(["tests/test_root_e2e.py"], [row])
    assert files["linux"] == [] and elsewhere["linux"] == {"tests/test_root_e2e.py": [row["id"]]}


def _junit(folder, cases):
    folder.mkdir(parents=True)
    body = "".join('<testcase classname="tests.t" name=%s>%s</testcase>'
                   % (quoteattr(name), {"passed": "", "failed": "<failure message='x'/>", "skipped": "<skipped/>"}[outcome])
                   for name, outcome in cases)
    (folder / "e2e-junit-e2e.xml").write_text("<testsuites><testsuite>%s</testsuite></testsuites>" % body, encoding="utf-8")


def _legs(tmp_path, outcome_of, system="linux", skip_leg=None):
    """The junit files of the six legs: ten cases on the row leg, one on each of the others."""
    n = 0
    for leg in TOOL.LEGS:
        cases = []
        for _ in range(TOOL.IN_A_ROW if leg == "row" else 1):
            cases.append(("test_x", outcome_of(n)))
            n += 1
        if leg != skip_leg:
            _junit(tmp_path / ("changed-browser-%s-%s" % (system, leg)), cases)
    return tmp_path


def test_fifteen_good_runs_are_green(tmp_path):
    assert TOOL.judge(_legs(tmp_path, lambda n: "passed"), ["linux"]) == []


@pytest.mark.parametrize("outcome_of, said", [
    (lambda n: "failed" if n == 7 else "passed", "gives different outcomes on the same code (1 failed, 14 passed)"),
    (lambda n: "failed" if n == 14 else "passed", "gives different outcomes"),
    (lambda n: "skipped" if n == 0 else "passed", "gives different outcomes"),
    (lambda n: "failed", "fails every time (15 failed)"),
    (lambda n: "skipped", "is skipped on every system that repeats it"),
])
def test_anything_but_the_same_good_outcome_is_a_fault(tmp_path, outcome_of, said):
    faults = TOOL.judge(_legs(tmp_path, outcome_of), ["linux"])
    assert len(faults) == 1 and said in faults[0], faults


def test_a_leg_that_left_nothing_is_a_fault(tmp_path):
    faults = TOOL.judge(_legs(tmp_path, lambda n: "passed", skip_leg="new-3"), ["linux"])
    assert any("changed-browser-linux-new-3 ran nothing" in f for f in faults), faults
    assert any("ran 14 times, 15 are expected" in f for f in faults), faults


def test_a_test_skipped_on_one_system_is_proved_by_the_other(tmp_path):
    _legs(tmp_path, lambda n: "skipped", system="linux")
    _legs(tmp_path, lambda n: "passed", system="windows")
    assert TOOL.judge(tmp_path, ["linux", "windows"]) == []


def test_no_file_to_repeat_is_nothing_to_judge(tmp_path):
    assert TOOL.judge(tmp_path, []) == []


def test_the_command_is_red_on_a_fault_and_green_without_one(tmp_path, capsys):
    good, bad = tmp_path / "good", tmp_path / "bad"
    _legs(good, lambda n: "passed")
    _legs(bad, lambda n: "failed" if n == 3 else "passed")
    assert TOOL.main(["judge", str(good), "--os", "linux"]) == 0
    assert TOOL.main(["judge", str(bad), "--os", "linux"]) == 1
    assert "::error::tests.t::test_x on linux gives different outcomes" in capsys.readouterr().out


@pytest.mark.parametrize("job, system", [("run-linux", "linux"), ("run-windows", "windows")])
def test_the_workflow_repeats_the_way_the_judge_counts(job, system):
    text = _job("changed-browser.yml", job)
    assert re.search(r"leg: \[(.*)\]", text).group(1).split(", ") == list(TOOL.LEGS)
    assert 'times=1; if [ "$LEG" = row ]; then times=%d; fi' % TOOL.IN_A_ROW in text
    assert 'scripts/run_e2e.py "$FF" -n 1 --keep-duplicates "@$RUNNER_TEMP/repeat.txt"' in text
    assert "FILES: ${{ needs.pick.outputs.%s }}" % system in text
    assert "name: changed-browser-%s-${{ matrix.leg }}" % system in text
    assert "fail-fast: false" in text and "continue-on-error" not in text and "rerun" not in text.lower()


def test_the_judge_runs_whatever_the_legs_did():
    text = _job("changed-browser.yml", "judge")
    assert "needs: [pick, run-linux, run-windows]" in text
    assert "if: always() && needs.pick.result == 'success' && needs.pick.outputs.systems != ''" in text
    assert 'judge results --os "$SYSTEMS"' in text


def test_every_full_round_runs_it_and_the_gate_asks_for_it():
    job = _job("tests.yml", "changed-browser")
    assert "needs: [route, short, core-on-index]" in job
    assert "if: needs.short.result == 'success' && !cancelled() && needs.route.outputs.mode == 'full'" in job
    gate = _job("tests.yml", "gate")
    assert "changed-browser" in re.search(r"^    needs: \[([^\]]*)\]$", gate, re.M).group(1).split(", ")
    assert '"changed-browser=${{ needs.changed-browser.result }}"' in gate


def _declared():
    """The skips the gate declares on every event: the lines of its block that hold no expression."""
    block = re.search(r"^( +)declared-skips: \|\n((?:\1 .*\n|\n)+)", _job("tests.yml", "gate"), re.M).group(2)
    return VERDICT.names("\n".join(line for line in block.splitlines() if "${{" not in line))


def _round(chosen, parts_ran=True):
    """(needs, jobs) as the verdict action reads them on a round whose `pick` chose the systems `chosen`: a part of a system that was not chosen
    is skipped, a skipped matrix under its name with the expression in it. `parts_ran=False`: the parts of the chosen systems were skipped too."""
    def job(name, ran):
        return {"name": "changed-browser / " + name, "run_attempt": 1, "status": "completed", "conclusion": "success" if ran else "skipped"}

    def named(key):
        return re.search(r"^    name: (.+)$", _job("changed-browser.yml", key), re.M).group(1)

    jobs = [{"name": "gate", "run_attempt": 1, "status": "in_progress", "conclusion": None}, job(named("pick"), True)]
    ran = "linux" in chosen and parts_ran
    jobs.append(job(named("linux-deps") + (" / debs" if ran else ""), ran))
    for system in TOOL.SYSTEMS:
        name = named("run-" + system)
        if system in chosen and parts_ran:
            jobs += [job(name.replace("${{ matrix.leg }}", leg), True) for leg in TOOL.LEGS]
        else:
            jobs.append(job(name, False))
    jobs.append(job(named("judge"), bool(chosen) and parts_ran))
    return {"changed-browser": {"result": "success"}}, jobs


@pytest.mark.parametrize("chosen", [("windows",), ("linux",), ()], ids=["windows-only", "linux-only", "no-browser-test"])
def test_the_verdict_of_the_gate_is_green_when_only_what_was_not_chosen_is_skipped(chosen):
    needs, jobs = _round(chosen)
    assert VERDICT.judge(needs, jobs, 1, _declared(), [], "gate")[0] == []
    assert TOOL.main(["gate", "--os", " ".join(chosen), "--judged", "success" if chosen else "skipped"]) == 0


@pytest.mark.parametrize("judged", ["skipped", "failure", "cancelled", ""])
def test_a_chosen_system_that_was_not_judged_is_red(judged, capsys):
    assert TOOL.main(["gate", "--os", "linux windows", "--judged", judged]) == 1
    assert "::error::changed-browser chose linux windows" in capsys.readouterr().out


def test_a_chosen_system_whose_parts_were_skipped_is_red(tmp_path):
    needs, jobs = _round(("linux",), parts_ran=False)
    # The skips themselves are declared, so the verdict of the jobs passes them: the judge that ran with no junit file is what is red, and
    # the gate when the judge did not run either.
    assert VERDICT.judge(needs, jobs, 1, _declared(), [], "gate")[0] == []
    assert TOOL.judge(tmp_path, ["linux"]) == ["changed-browser-linux-%s ran nothing, or left no junit file" % leg for leg in TOOL.LEGS]
    assert TOOL.main(["gate", "--os", "linux", "--judged", "skipped"]) == 1


def test_the_gate_is_given_what_was_chosen_and_what_was_judged():
    called = re.search(r"^  workflow_call:\n(?:(?:    .*)?\n)+", _read("changed-browser.yml"), re.M).group(0)
    assert "value: ${{ jobs.pick.outputs.systems }}" in called and "value: ${{ jobs.judge.result }}" in called
    gate = _job("tests.yml", "gate")
    step = gate[gate.index("- name: refuse unless nothing failed"):gate.index("- name: one verdict for every job of the run")]
    assert ('python3 scripts/ci_changed_browser.py gate --os "${{ needs.changed-browser.outputs.systems }}" '
            '--judged "${{ needs.changed-browser.outputs.judged }}"') in step
