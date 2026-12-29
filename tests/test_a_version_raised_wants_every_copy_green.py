"""The pull request that raises the version runs the unit suite five times on each leg and the e2e three times, and `gate` wants every one green
(scripts/ci_hunt.py, the jobs `version-raised`, `unit`, `copy-2`, `copy-3` and `gate` of tests.yml). No network: the answers of GitHub are written here."""
from __future__ import annotations

import fnmatch
import pathlib
import json
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ci_hunt  # noqa: E402
import ci_round  # noqa: E402

GREEN = {"raised_result": "success", "is_raised": "true", "unit": "success", "e2e": "success", "copy2": "success", "copy3": "success"}


def _workflow(name: str) -> str:
    return (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


def _jobs(name: str) -> dict:
    """Each job of the workflow as its text: a job starts at a line of two spaces and a name, under `jobs:` (no YAML module in the lock)."""
    text = _workflow(name).split("\njobs:\n", 1)[1]
    parts = re.split(r"(?m)^  ([A-Za-z0-9_-]+):[ ]*\n", text)
    return dict(zip(parts[1::2], parts[2::2]))


def _step(job: str, marker: str) -> str:
    """The one step of the job that holds `marker`."""
    found = [s for s in re.split(r"(?m)^      - ", job)[1:] if marker in s]
    assert len(found) == 1, "%d steps hold %r" % (len(found), marker)
    return found[0]


def _value(block: str, key: str, indent: int) -> str:
    found = re.findall(r"(?m)^ {%d}%s: (.*)$" % (indent, re.escape(key)), block)
    assert len(found) == 1, "%d lines say %r at %d spaces" % (len(found), key, indent)
    return found[0].strip()


def _pyproject(version: str) -> str:
    return '[project]\nname = "x"\nversion = "%s"\n' % version


def test_every_copy_green_passes_and_a_version_not_raised_asks_for_none():
    assert ci_hunt.gate_problems(**GREEN) == []
    assert ci_hunt.gate_problems(**{**GREEN, "is_raised": "false", "copy2": "skipped", "copy3": "skipped"}) == []


@pytest.mark.parametrize("broken", [
    {"unit": "skipped"},
    {"copy2": "skipped"},
    {"copy3": "skipped"},
    {"raised_result": "failure", "is_raised": "", "unit": "skipped", "copy2": "skipped", "copy3": "skipped"},
], ids=["unit-copies-skipped", "second-e2e-skipped", "third-e2e-skipped", "version-not-compared"])
def test_a_version_raised_without_every_copy_green_is_red(broken):
    assert ci_hunt.gate_problems(**{**GREEN, **broken})


@pytest.mark.parametrize("broken", [{"unit": "failure"}, {"copy2": "cancelled"}, {"raised_result": "cancelled"}, {"is_raised": ""}])
def test_a_red_a_cancelled_or_a_silent_answer_is_red(broken):
    assert ci_hunt.gate_problems(**{**GREEN, **broken})


def test_the_version_of_the_tree_is_compared_with_the_version_of_main():
    assert ci_hunt.raised(_pyproject("77.66.0"), _pyproject("77.65.2")) is True
    assert ci_hunt.raised(_pyproject("77.65.2"), _pyproject("77.65.2")) is False


@pytest.mark.parametrize("unreadable", ["", "[project]\nname = 'x'\n", "not toml [", '[project]\nversion = ""\n'])
def test_a_file_that_does_not_say_its_version_raises_instead_of_saying_no(unreadable):
    with pytest.raises(Exception):
        ci_hunt.raised(_pyproject("1.0"), unreadable)


def test_the_command_writes_five_copies_when_raised_and_one_otherwise(tmp_path, monkeypatch):
    for head, expected in (("2.0", "raised=true\ncopies=[1, 2, 3, 4, 5]\n"), ("1.0", "raised=false\ncopies=[1]\n")):
        (tmp_path / "head.toml").write_text(_pyproject(head), encoding="utf-8")
        (tmp_path / "main.toml").write_text(_pyproject("1.0"), encoding="utf-8")
        output = tmp_path / ("out-" + head)
        monkeypatch.setenv("GITHUB_OUTPUT", str(output))
        assert ci_hunt.main(["raised", "--head", str(tmp_path / "head.toml"), "--main", str(tmp_path / "main.toml")]) == 0
        assert output.read_text(encoding="utf-8") == expected


def test_a_red_is_named_with_its_test_its_copy_and_its_leg():
    log = "2026-12-22T19:00:00Z [gw1] [ 10%] FAILED tests/test_a.py::test_b\n2026-12-22T19:00:01Z VERDICT RED wrapper.unit.all.linux/linux: 1 failed\n"
    job = {"name": "pytest (ubuntu-latest, py3.14, copy 3)", "conclusion": "failure"}
    lines = ci_hunt.describe_red(job, log)
    assert lines == ["::error::pytest (ubuntu-latest, py3.14, copy 3) (failure): tests/test_a.py::test_b",
                     "::error::pytest (ubuntu-latest, py3.14, copy 3) (failure): VERDICT RED wrapper.unit.all.linux/linux: 1 failed"]


def test_a_red_that_named_no_test_says_which_step_ended_it():
    job = {"name": "copy 2 / e2e (linux, part 1)", "conclusion": "cancelled", "steps": [{"name": "Run this part", "conclusion": "cancelled"}]}
    assert "Run this part" in ci_hunt.describe_red(job, "nothing here")[0]


def test_the_first_e2e_is_green_only_when_its_job_ended_well():
    for result in ("failure", "cancelled", "skipped", ""):
        assert ci_hunt.gate_problems(**{**GREEN, "e2e": result}), result


def test_gate_waits_for_every_workflow_of_the_browser_and_takes_only_success():
    """`gate` is the required check: a workflow with a trigger of its own on a push or a pull request is one it does not wait for."""
    jobs = _jobs("tests.yml")
    needs = _value(jobs["gate"], "needs", 4).strip("[]").split(", ")
    for job, workflow in (("e2e", "e2e.yml"), ("fakeweb", "fakeweb.yml"), ("linux-images", "linux-images.yml"),
                          ("web-tests", "web-tests.yml"), ("official", "official-suite.yml")):
        assert job in needs and _value(jobs[job], "uses", 4) == "./.github/workflows/%s" % workflow
        triggers = _workflow(workflow).split("\non:\n", 1)[1]
        triggers = re.split(r"(?m)^(?=[A-Za-z])", triggers)[0]
        assert re.findall(r"(?m)^  (push|pull_request|schedule|workflow_run):", triggers) == [], workflow
        assert re.search(r"(?m)^  workflow_call:", triggers), workflow
    final = _step(jobs["gate"], 'echo "ok"')
    assert 'for result in "${{ needs.e2e.result }}" "${{ needs.fakeweb.result }}" "${{ needs.linux-images.result }}"; do' in final
    assert 'if [ "$result" != "success" ]; then' in final


def test_gate_waits_for_the_copies_and_hands_their_results_to_the_judge():
    gate = _jobs("tests.yml")["gate"]
    needs = _value(gate, "needs", 4).strip("[]").split(", ")
    assert {"version-raised", "unit", "e2e", "copy-2", "copy-3"} <= set(needs)
    assert _value(gate, "if", 4) == "always()"
    judge = _step(gate, "ci_hunt.py gate")
    # a short or a reused round runs no copy: what it must still have run is asked first, by a step with no condition
    assert _value(judge, "if", 8) == "needs.route.outputs.mode == 'full'"
    assert not re.search(r"(?m)^        if:", _step(gate, "run: python3 scripts/ci_round.py gate"))
    assert gate.index("run: python3 scripts/ci_round.py gate") < gate.index("run: python3 scripts/ci_hunt.py gate")
    for key, value in (("RAISED_RESULT", "needs.version-raised.result"), ("RAISED", "needs.version-raised.outputs.raised"),
                       ("UNIT", "needs.unit.result"), ("E2E", "needs.e2e.result"), ("COPY_2", "needs.copy-2.result"), ("COPY_3", "needs.copy-3.result")):
        assert _value(judge, key, 10) == "${{ %s }}" % value


def test_the_copies_run_only_when_raised_and_the_unit_copies_are_the_unit_job_itself():
    jobs = _jobs("tests.yml")
    for name, suffix in (("copy-2", "-copy2"), ("copy-3", "-copy3")):
        assert _value(jobs[name], "uses", 4) == "./.github/workflows/e2e.yml"
        assert _value(jobs[name], "if", 4) == (
            "needs.short.result == 'success' && !cancelled() && needs.route.outputs.mode == 'full' && needs.version-raised.outputs.raised == 'true'")
        assert _value(jobs[name], "copy", 6) == '"%s"' % suffix
        assert not _value(jobs[name], "name", 4).startswith("e2e")
    assert _value(jobs["unit"], "copy", 8) == "${{ fromJSON(needs.version-raised.outputs.copies) }}"
    assert "version-raised" in _value(jobs["unit"], "needs", 4)


def test_every_copy_is_judged_by_the_judge_of_main_on_every_python():
    unit = _jobs("tests.yml")["unit"]
    assert "needs.version-raised.outputs.raised == 'true'" in _value(unit, "JUDGED", 6)
    judge = _step(unit, 'ci_verdict.py" judge')
    assert _value(judge, "if", 8) == "always() && (matrix.python == '3.11' || env.JUDGED == 'yes')"


def test_the_copies_of_the_e2e_share_no_artifact_and_no_concurrency_group():
    """Two calls of e2e.yml are jobs of one run: a name used twice is a 409, a group used twice cancels one."""
    text = _workflow("e2e.yml")
    assert re.search(r"(?m)^concurrency:\n  group: .*\$\{\{ inputs\.copy \}\}$", text)
    steps = [s for job in _jobs("e2e.yml").values() for s in re.split(r"(?m)^      - ", job)[1:]]
    uploads = [s for s in steps if "uses: actions/upload-artifact@" in s]
    assert len(uploads) == text.count("actions/upload-artifact@") > 0
    names = [re.search(r"(?m)^ +name: (.*)\n", s.split("with:\n", 1)[1]).group(1).strip() for s in uploads]
    assert [n for n in names if not n.endswith("${{ inputs.copy }}")] == []
    for job in _jobs("e2e.yml").values():
        if "uses: ./.github/workflows/core-on-index.yml" in job:
            # the wheel of each copy has a name of its own
            assert _value(job, "caller", 6) == "e2e" and _value(job, "copy", 6) == "${{ inputs.copy }}"
            wheel = _workflow("core-on-index.yml")
            assert "COPY: ${{ inputs.copy }}" in wheel and "core-wheel-{caller + copy + '-' if caller else ''}" in wheel
        if "uses: ./.github/workflows/linux-deps.yml" in job:
            assert _value(job, "name", 6) == "e2e${{ inputs.copy }}"
    assert re.search(r"if: always\(\) && !inputs\.copy && ", text)


def test_a_job_log_with_terminal_colours_is_read_and_its_test_named(monkeypatch, capsys):
    job = {"id": 9, "name": "pytest (windows-latest, py3.14, copy 5)", "conclusion": "failure"}

    def gh(*args):
        if args[1] == "--paginate":
            return json.dumps(job)
        if "--allow-escape-sequences" not in args:  # what `gh` does with a log that carries escape sequences
            raise subprocess.CalledProcessError(1, ["gh"], stderr="the response contains terminal escape sequences")
        return "\x1b[31mFAILED\x1b[0m tests/test_a.py::\x1b[1mtest_b\x1b[0m - boom"

    monkeypatch.setattr(ci_hunt, "_gh", gh)
    ci_hunt._print_reds("o/r", "7")
    assert "::error::pytest (windows-latest, py3.14, copy 5) (failure): tests/test_a.py::test_b" in capsys.readouterr().out


def test_every_e2e_run_prints_its_failures():
    text = _workflow("e2e.yml")
    assert re.findall(r"(?<= )-rs(?=\s)", text) == [] and "-rfEs" in text



def _declared_skips_on_the_line() -> list:
    """The patterns of the verdict step of `gate` as the action gets them on a push to engine/*, split as its `names` splits them: a comment after `#`, one pattern per line or per comma."""
    block = _step(_jobs("tests.yml")["gate"], "declared-skips: |").split("declared-skips: |\n", 1)[1]
    text = []
    for line in block.splitlines():
        if line.strip() and not line.startswith(" " * 12):
            break
        for expression in re.findall(r"\$\{\{(.*?)\}\}", line):
            # a push to engine/*: not main, `!startsWith(..., 'refs/heads/engine/')` is false, and its mode is always `full` (asserted below)
            empty = ("== 'refs/heads/main' &&", "!startsWith", "needs.route.outputs.mode")
            said = "" if any(part in expression for part in empty) else re.search(r"&& '([^']*)'", expression).group(1)
            line = line.replace("${{" + expression + "}}", said)
        text += [part.strip() for part in line.split("#", 1)[0].split(",") if part.strip()]
    return text


def _admitted(name: str, patterns: list) -> bool:
    """The action's `matches`: fnmatch on the whole name, `[` plain, and a pattern without `*` also names each leg."""
    return any(fnmatch.fnmatchcase(name, p.replace("[", "[[]")) or ("*" not in p and name.startswith((p + " (", p + " / "))) for p in patterns)


def test_no_declared_skip_of_the_gate_admits_a_job_that_has_to_run():
    """The action splits the block on commas: a job name with a comma gave two patterns, and one of them was a lone `*` that admitted every skip."""
    patterns = _declared_skips_on_the_line()
    # the one `*` is that of a short or a reused round, and a push to engine/* is neither, whatever it asks and whatever proof there is
    assert re.findall(r"\$\{\{([^}]*'\*'[^}]*)\}\}", _jobs("tests.yml")["gate"]) == [
        " (needs.route.outputs.mode == 'reuse' || needs.route.outputs.mode == 'short') && '*' || '' "]
    for short, proof in ((False, None), (False, 1), (True, None), (True, 1)):
        assert ci_round.mode_of("push", "refs/heads/engine/firefox-79", short, proof) == "full"
    # jobs and needs of a line round that must never be skipped, as the API names them
    must_run = [
        "unit", "e2e", "web-tests", "official", "build",
        "pytest (windows-latest, py3.11)", "official / plan", "build", "real-geoip-database",
        "web-tests / verdict", "web-tests / linux part 0", "e2e / e2e (windows, part 1)", "e2e / e2e (dualstack, linux, pair 1)",
        "the suite list against main", "the README promises nothing it cannot support",
        "two-looks", "two-looks / numbers", "two-looks / look (ubuntu-24.04, new-page, 1)", "two-looks / first look", "two-looks / verdict",
        "route", "static", "image", "the runner image (ubuntu-24.04)", "short check", "unit-first", "unit-judge", "user-install",
    ]
    assert [n for n in must_run if _admitted(n, patterns)] == []
    # and each skip of a line round that leaves the version alone is still declared, the names with a comma included
    skipped = [
        "version", "web-tests / settle", "linux-images / engine starts", "real-sites / admission report",
        "real-sites / admit (${{ matrix.os }}, pass ${{ matrix.repeat }})", "e2e / engine cost (${{ matrix.os }})",
        "e2e / e2e (windows-11-arm, fonts against retail)", "e2e / e2e (page oracle, is it touched)",
        "e2e / e2e (page oracle, final seeds ${{ matrix.shard }}/5, linux)", "copy 2 / e2e (dualstack, windows, seconds of each run)",
        "copy 3 / engine cost (${{ matrix.os }})",
        "two-looks / more", "two-looks / more (${{ matrix.system }}, ${{ matrix.case }}, ${{ matrix.machine }})",
    ]
    assert [n for n in skipped if not _admitted(n, patterns)] == []
