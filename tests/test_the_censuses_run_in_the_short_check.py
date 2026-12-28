"""The short check runs every test file, so a census is red there and not only at the end of the full round.

A census is a test that reads every workflow or every test file: what breaks it is mostly a change somewhere else, and a one-line mistake should be
seen in the short check. The short check runs the suite of Linux and Python 3.11 in the job `unit-first`: parts 1 to 5 run the files of the row of the
gate, part 6 every file outside that row. What is checked here: the two halves still add up to the whole of `tests/`, and the short check waits for
the job. A whole-tree check that is already a step of the short check (the regression registry) is not run a second time by a test: it takes longer
with every row and every test file, and a test with a limit of its own becomes red on a loaded runner with nothing wrong.
"""
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")


def _job(name):
    start = WORKFLOW.index("\n  %s:\n" % name)
    following = re.search(r"\n  [A-Za-z0-9_-]+:[ ]*\n", WORKFLOW[start + 1:])
    return WORKFLOW[start:start + 1 + following.start()] if following else WORKFLOW[start:]


def _step(job_text, name):
    start = job_text.index("      - name: %s\n" % name)
    following = re.search(r"\n      - (name|uses): ", job_text[start + 1:])
    return job_text[start:start + 1 + following.start()] if following else job_text[start:]


def test_the_short_check_runs_every_test_file():
    job = _job("unit-first")
    assert re.search(r"\n        part: \[1, 2, 3, 4, 5, 6\]\n", job), "five parts of the row of the gate and one of everything else"
    row = _step(job, "Run pytest (this part of the row of the gate)")
    assert "\n        if: matrix.part != 6\n" in row and "--part ${{ matrix.part }} --of 5 " in row
    rest = _step(job, "Run pytest (every file outside the row of the gate)")
    assert "\n        if: matrix.part == 6\n" in rest
    assert 'python -m pytest tests/ "@$RUNNER_TEMP/unit_ignore.txt" ' in rest
    # the only files part 6 leaves out are the whole files of the row, which parts 1 to 5 run
    assert rest.count("--ignore") == 1 and 'case "$a" in tests/*::*) ;; tests/*) printf -- \'--ignore=%s\\n\' "$a"' in rest
    assert "--deselect" not in rest and " -k " not in rest and "continue-on-error" not in job
    needs = re.search(r"\n    needs: \[([^\]]*)\]", _job("short")).group(1).replace(" ", "").split(",")
    assert "unit-first" in needs


#: A call that hands the registry of the repository to the checker: the whole check, run by a test.
THE_WHOLE_REGISTRY = re.compile(r"""_run_checker\(\s*REGISTRY\b|["']--registry["'],\s*(?:str\(\s*)?(?:REGISTRY\b|["']ci/regressions\.json["'])""")


@pytest.mark.parametrize("line, found", [
    ("    code, out = _run_checker(REGISTRY)", True),
    ('    [sys.executable, checker, "check", "--registry", str(REGISTRY), "--root", "."]', True),
    ('    run(["check", "--registry", "ci/regressions.json"])', True),
    ('    code, out = _run_checker(_written(tmp_path, []))', False),
    ('    return ["--registry", str(repo / "ci" / "regressions.json")]', False),
])
def test_the_reader_of_the_tests_knows_the_whole_check(line, found):
    assert bool(THE_WHOLE_REGISTRY.search(line)) is found


def test_no_test_repeats_the_whole_check_of_the_registry():
    repeating = [path.name for path in sorted((ROOT / "tests").rglob("*.py"))
                 if path.name != Path(__file__).name and THE_WHOLE_REGISTRY.search(path.read_text(encoding="utf-8"))]
    assert repeating == [], "the step `Check the regression registry` of the short check runs it: %s" % repeating
