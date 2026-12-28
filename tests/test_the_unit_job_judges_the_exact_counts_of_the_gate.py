"""The unit job of tests.yml judges the exact counts the engine series' gate holds, so a PR that adds a test without raising min_tests is red HERE.

``ci/required-suites.json`` holds ``wrapper.unit.all.<os>`` as an exact row: the number of tests the gate collects with the files and the marker of the row.
The series' gate runs that selection on Python 3.11 and judges it with ``scripts/ci_verdict.py judge``. For a while the only thing this repository's pull
requests ran was ``pytest tests/`` with a floor of 380, so PR #590 added one test, did not raise ``min_tests``, was green here, and turned the gate red on
the next series run. The unit job now runs the selection of the row on its Python 3.11 legs (both systems the gate runs on) and judges it with the judge
and the list of main, read from main and never from the branch under judgment.

Known-bad input: the tests.yml of a2dc1b6c, which has no such step (``test_the_unit_job_of_the_old_workflow_is_refused`` runs the checks on it).
The green case is the workflow of the repository.
"""
import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"
REQUIRED = ROOT / "ci" / "required-suites.json"
#: The one leg of the gate the matrix of `unit` leaves out: `unit-first` runs it in parts and `unit-judge` judges it, in the short check.
FIRST_LEG = '- { copy: 1, os: ubuntu-latest, python: "3.11" }'

# The workflow of a2dc1b6c, reduced to what these checks read: the steps of the unit job that ran pytest and the floor.
OLD_UNIT_JOB = """
  unit:
    runs-on: ${{ matrix.os }}
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest]
        python: ["3.11", "3.12", "3.13", "3.14"]
        exclude:
          - { os: windows-latest, python: "3.12" }
          - { os: windows-latest, python: "3.13" }
    steps:
      - uses: actions/checkout@v4

      - name: Run pytest
        shell: bash
        run: |
          pytest tests/ -v --tb=short -rs | tee tests-report.txt

      - name: Refuse a run in which the suite deselected itself
        shell: bash
        run: |
          python - <<'PY'
          PY

  docs-api:
"""


def _job(text, name):
    start = re.search(r"^  %s:\s*$" % re.escape(name), text, re.M)
    if not start:
        return None
    rest = text[start.end():]
    end = re.search(r"^  [A-Za-z0-9_-]+:\s*$", rest, re.M)
    return rest[:end.start()] if end else rest


def _unit_job(text):
    job = _job(text, "unit")
    assert job, "tests.yml has no job `unit`"
    return job


def _commands(step):
    """What a step runs, without its comments and blank lines."""
    run = step["text"].split("run: |", 1)[-1]
    return [line.strip() for line in run.splitlines() if line.strip() and not line.strip().startswith("#")]


def _judges(job):
    return [s for s in _steps(job) if re.search(r"\bjudge\b", s["text"]) and "ci_verdict.py" in s["text"] and "run: |" in s["text"]]


def _first_leg_problems(text):
    """What is wrong with the two jobs that stand for the leg the matrix of `unit` leaves out."""
    first, judged = _job(text, "unit-first"), _job(text, "unit-judge")
    if not first or not judged:
        return ["the leg the matrix leaves out is run by no job: `unit-first` and `unit-judge` are needed"]
    problems = []
    part = [s for s in _steps(first) if "ci_unit_parts.py split" in s["text"]]
    if ("part: [1, 2, 3, 4, 5, 6]" not in first or len(part) != 1 or "--suite wrapper.unit.all.linux --os linux --with-marker" not in part[0]["text"]
            or "--of 5" not in part[0]["text"] or "junit_family=xunit2" not in part[0]["text"]):
        problems.append("unit-first does not run the row wrapper.unit.all.linux in five parts, each with a junit, and the rest in a sixth")
    if "ci_unit_parts.py merge --of 5" not in judged:
        problems.append("unit-judge does not put the five junit files in one")
    if 'echo "MAIN_PIN=$(git rev-parse --verify origin/main)" >> "$GITHUB_ENV"' not in judged:
        problems.append("unit-judge does not resolve main to a sha (MAIN_PIN)")
    mine, theirs = _judges(judged), [s for s in _judges(_unit_job(text)) if "matrix.python == '3.11'" in s["if"]]
    if len(mine) != 1 or len(theirs) != 1 or "always()" not in mine[0]["if"] or _commands(mine[0]) != _commands(theirs[0]):
        problems.append("unit-judge does not judge with the commands `unit` judges with")
    return problems


def _steps(job):
    """The steps of the job as {name, if, text}: a step starts at a line `      - ` and runs to the next one."""
    steps_at = re.search(r"^    steps:\s*$", job, re.M)
    assert steps_at, "the unit job has no steps"
    parts = re.split(r"^(?=      - )", job[steps_at.end():], flags=re.M)
    steps = []
    for part in parts:
        if not part.startswith("      - "):
            continue
        name = re.search(r"^      - name: (.*)$", part, re.M)
        cond = re.search(r"^        if: (.*)$", part, re.M)
        steps.append({"name": name.group(1) if name else "", "if": cond.group(1) if cond else "", "text": part})
    return steps


def _problems(text):
    """What is wrong with the unit job of this workflow text, one sentence each (empty: it judges the exact counts the way the gate does)."""
    job = _unit_job(text)
    steps = _steps(job)
    problems = []

    exclude = job.split("exclude:", 1)[1].split("steps:", 1)[0] if "exclude:" in job else ""
    if "3.11" in exclude.replace(FIRST_LEG, "") or '"3.11"' not in job or "windows-latest" not in job or "ubuntu-latest" not in job:
        problems.append("the legs of Python 3.11 on ubuntu and on windows are not both in the matrix: the gate's Python and systems")
    if FIRST_LEG in exclude:
        problems.extend(_first_leg_problems(text))

    on_311 = [s for s in steps if "matrix.python == '3.11'" in s["if"]]
    judge = [s for s in on_311 if re.search(r"\bjudge\b", s["text"]) and "ci_verdict.py" in s["text"]]
    runs = [s for s in on_311 if "--junitxml" in s["text"]]
    if len(judge) != 1:
        problems.append("%d step(s) of the legs of Python 3.11 judge with ci_verdict.py, one is needed" % len(judge))
    else:
        run = judge[0]["text"]
        if "always()" not in judge[0]["if"]:
            problems.append("the judge step does not run `always()`: a red pytest step would hide the verdict")
        if "wrapper.unit.all.$SUITE_OS" not in run or "--os \"$SUITE_OS\"" not in run:
            problems.append("the judge does not judge the row wrapper.unit.all.<os> of the leg's system")
        if "startsWith(matrix.os, 'windows') && 'windows' || 'linux'" not in judge[0]["text"]:
            problems.append("SUITE_OS is not derived from matrix.os as windows or linux")
        if "--required ci/required-suites.json" not in run:
            problems.append("the judge does not read ci/required-suites.json")
        if 'git show "$MAIN_PIN:scripts/ci_verdict.py"' not in run:
            problems.append('the judge is not read from main (`git show "$MAIN_PIN:scripts/ci_verdict.py"`)')
        if re.search(r"python\s+scripts/ci_verdict\.py\s+judge", run):
            problems.append("the judge that runs is the one of the branch under judgment, not the one of main")
        if 'git show "$MAIN_PIN:ci/required-suites.json"' not in run or "--main-required" not in run:
            problems.append('the list is not compared with the list of main (--main-required of `git show "$MAIN_PIN:ci/required-suites.json"`)')
        if ('git cat-file -e "$MAIN_PIN:ci/required-suites.d"' not in run or 'git archive "$MAIN_PIN" ci/required-suites.d' not in run
                or '"$RUNNER_TEMP/main/required-suites.d"' not in run):
            problems.append("main's folder of fragments is not copied next to main's list when main has it (git cat-file -e, then git archive \"$MAIN_PIN\" ci/required-suites.d "
                            "moved to $RUNNER_TEMP/main/required-suites.d): the floor of main would be its list without its fragments")
    by_name = [line for s in judge for line in s["text"].splitlines() if "origin/main" in line and not line.lstrip().startswith("#")]
    if by_name:
        problems.append("the judge step reads main by name: the suite that ran before it can have moved origin/main")
    pinned = [s for s in steps if 'echo "MAIN_PIN=$(git rev-parse --verify origin/main)" >> "$GITHUB_ENV"' in s["text"]]
    if len(pinned) != 1 or not runs or steps.index(pinned[0]) > steps.index(runs[0]):
        problems.append("main is not resolved to a sha (MAIN_PIN) before the suite runs")
    if len(runs) != 1:
        problems.append("%d step(s) of the legs of Python 3.11 write a junit, one is needed" % len(runs))
    else:
        run = runs[0]["text"]
        if "scripts/ci_verdict.py args" not in run or "wrapper.unit.all.$SUITE_OS" not in run or "--with-marker" not in run:
            problems.append("the junit is not written by the selection of the row (ci_verdict.py args --suite wrapper.unit.all.<os> --with-marker)")
        if "junit_family=xunit2" not in run:
            problems.append("the junit is not xunit2: the judge refuses a testcase with no classname")

    # No test runs twice on the legs of Python 3.11 (the PR stays under 8 minutes): the plain run and its floor are for the other legs.
    for name in ("Run pytest", "Refuse a run in which the suite deselected itself"):
        step = [s for s in steps if s["name"] == name]
        if len(step) != 1:
            problems.append("the step `%s` is not there exactly once" % name)
        elif "matrix.python != '3.11'" not in step[0]["if"]:
            problems.append("the step `%s` also runs on Python 3.11: the suite would run twice there" % name)
    return problems


def test_the_unit_job_judges_the_exact_count_of_the_row_with_the_judge_of_main():
    problems = _problems(WORKFLOW.read_text(encoding="utf-8"))
    assert not problems, "tests.yml, job unit: " + "; ".join(problems)


def test_the_unit_job_copies_the_folder_of_the_fragments_of_main_next_to_its_list():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert not _problems(text)
    assert any("folder of fragments" in p for p in _problems(text.replace('git archive "$MAIN_PIN" ci/required-suites.d', "true"))), "no copy of the folder"
    assert any("folder of fragments" in p for p in _problems(text.replace('git cat-file -e "$MAIN_PIN:ci/required-suites.d"', "true"))), "copied even when main has none"


def test_a_judge_that_reads_main_after_the_suite_by_name_is_refused():
    """A wrapper pull request that merges while the suite runs raises the floors; a judge that reads main by name then is red with no failed test."""
    text = WORKFLOW.read_text(encoding="utf-8")
    by_name = text.replace('git show "$MAIN_PIN:ci/required-suites.json"', "git show origin/main:ci/required-suites.json")
    assert any("by name" in p for p in _problems(by_name)), _problems(by_name)
    unpinned = text.replace('echo "MAIN_PIN=$(git rev-parse --verify origin/main)" >> "$GITHUB_ENV"', "true")
    assert any("MAIN_PIN" in p for p in _problems(unpinned)), _problems(unpinned)


def test_the_unit_job_of_the_old_workflow_is_refused():
    problems = _problems(OLD_UNIT_JOB)
    assert any("judge with ci_verdict.py" in p for p in problems), problems
    assert any("write a junit" in p for p in problems), problems
    assert any("`Run pytest` also runs on Python 3.11" in p for p in problems), problems


def test_a_leg_left_out_of_the_matrix_without_the_jobs_that_stand_for_it_is_refused():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert FIRST_LEG in text and not _problems(text)
    for broken, said in ((text.replace("\n  unit-judge:\n", "\n  unit-judged:\n"), "run by no job"),
                         (text.replace("ci_unit_parts.py merge --of 5", "ci_unit_parts.py merge --of 4"), "five junit files"),
                         (text.replace("part: [1, 2, 3, 4, 5, 6]", "part: [1, 2, 3, 4, 5]"), "five parts")):
        assert any(said in p for p in _problems(broken)), (said, _problems(broken))
    judged = _job(text, "unit-judge")
    other = text.replace(judged, judged.replace("--main-required", "--required"))
    assert any("the commands `unit` judges with" in p for p in _problems(other)), _problems(other)


@pytest.mark.parametrize("os_name", ["linux", "windows"])
def test_the_row_the_job_judges_exists_and_is_exact(os_name):
    rows = json.loads(REQUIRED.read_text(encoding="utf-8"))
    rows = rows["suites"] if isinstance(rows, dict) else rows
    row = [r for r in rows if r["id"] == "wrapper.unit.all." + os_name]
    assert len(row) == 1 and row[0]["exact"] is True and os_name in row[0]["os"]


#: The steps that refuse a run in which too few tests ran, each with the report its pytest run writes.
COUNTS = [("tests.yml", "Refuse a run in which the suite deselected itself", "tests-report.txt"),
          ("user-install.yml", "Refuse a run in which nothing actually ran", "e2e-report.txt")]
COUNT_IDS = ["the-unit-legs", "the-release-e2e"]
# A test's name can hold a count (the suite has one with "14 passed" in its id), and pytest prints that name before its own final line.
NAMED = "tests/test_x.py::test_y[(1 failed, 14000 passed)] PASSED\n"


def _count(tmp_path, workflow, step, report, text):
    """The program of the step, run as it is written on a report written here."""
    source = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    program = source.split("- name: %s\n" % step)[1].split("<<'PY'\n")[1].split("\n          PY\n")[0]
    (tmp_path / report).write_text(text, encoding="utf-8")
    return subprocess.run([sys.executable, "-I", "-c", textwrap.dedent(program)], cwd=tmp_path, capture_output=True, text=True)


@pytest.mark.parametrize("workflow, step, report", COUNTS, ids=COUNT_IDS)
def test_the_count_of_a_run_is_the_one_of_the_final_line_of_pytest(tmp_path, workflow, step, report):
    done = _count(tmp_path, workflow, step, report, NAMED + "========== 13130 passed, 20 skipped, 13 warnings in 627.15s (0:10:27) ==========\n")
    assert done.returncode == 0 and "13130" in done.stdout, done.stdout + done.stderr


@pytest.mark.parametrize("workflow, step, report", COUNTS, ids=COUNT_IDS)
@pytest.mark.parametrize("last", ["", "============================ 400 skipped in 1.02s ============================\n"], ids=["no-final-line", "nothing-passed"])
def test_a_run_whose_final_line_counts_no_pass_is_red(tmp_path, workflow, step, report, last):
    done = _count(tmp_path, workflow, step, report, NAMED + last)
    assert done.returncode == 1, done.stdout + done.stderr
