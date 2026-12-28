"""Every pytest run of the unit jobs of tests.yml goes on four workers, one file to a worker, and no run is repeated.

The unit suite ran in one process: 16 to 26 minutes a leg, the longest job of a round of a branch. The runs now carry ``-n 4 --dist loadfile``: the same files, the same
marker, the same junit that ``scripts/ci_verdict.py judge`` reads (the controller writes one file), and a worker that dies is not replaced (``--max-worker-restart 0``: with ``loadfile`` the replacement gets a file already run and nothing after, and the run stands still until the limit of the job), and a file is never split between workers. This file holds the
workflow to that: a run of a unit job (`unit`, and `unit-first` with the same suite cut in parts) without the option goes back to the single process (and the round back to its old time), and a run that is repeated on a red
(``--reruns``) would hide a test that fails under xdist. The workers' own record of what the core asked GitHub is in ``tests/test_geoip_used.py``.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "tests.yml"
WORKERS = "-n 4 --dist loadfile --max-worker-restart 0"
#: A pytest command of the unit jobs: the run of a whole folder (`pytest tests/`), of the files of the row (`"@$RUNNER_TEMP/unit_args.txt"`) or of one part of them (`"@$RUNNER_TEMP/unit_part.txt"`). The `version` and the wheel jobs name one file (`tests/test_version_is_not_taken.py`, `tests/test_build.py`).
RUN = re.compile(r"python -m pytest (tests/ |\"@\$RUNNER_TEMP/unit_(args|part)\.txt)|^\s*pytest tests/ ")


def runs(text: str) -> list:
    return [line.strip() for line in text.splitlines() if RUN.search(line)]


def without_workers(lines: list) -> list:
    return [line for line in lines if WORKERS not in line]


def test_every_pytest_run_of_the_unit_job_is_on_four_workers_by_file():
    found = runs(WORKFLOW.read_text(encoding="utf-8"))
    assert len(found) == 5, "the runs of the unit jobs: the others, the row of the gate, a part of the row, and the files outside the row (twice): %s" % found
    assert without_workers(found) == []


def test_no_pytest_run_of_the_unit_job_is_repeated_on_a_red():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "--reruns" not in text
    gate = [line for line in runs(text) if "--junitxml" in line]
    assert len(gate) == 2 and all("-p no:rerunfailures" in line for line in gate), gate


def test_a_run_without_the_workers_is_refused():
    text = "pytest tests/ -v --tb=short -rs | tee r.txt\npython -m pytest tests/ \"${IGNORE[@]}\" -n 4 --dist loadfile --max-worker-restart 0 -v\npython -m pytest -q tests/test_version_is_not_taken.py\n"
    assert without_workers(runs(text)) == ["pytest tests/ -v --tb=short -rs | tee r.txt"]
    # a run that has the workers but may replace one that died is refused too: the replacement gets a file already run and the run stands still
    text = "python -m pytest tests/ \"${IGNORE[@]}\" -n 4 --dist loadfile -v\n"
    assert without_workers(runs(text)) == ["python -m pytest tests/ \"${IGNORE[@]}\" -n 4 --dist loadfile -v"]
