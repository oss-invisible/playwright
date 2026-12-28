"""The jobs of changed-browser.yml that a change can skip are declared to the verdict of the gate.

Its parts run for the systems whose browser tests the change holds, so a change for one system, or with no browser test, skips the rest. This
file reads the two workflows and nothing else, so it also runs on a tree that has no copy of the script of the verdict; the verdict itself is run
on the same skips by test_the_changed_browser_tests_run_fifteen_times.py.
"""
import fnmatch
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def _read(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8").replace("\r\n", "\n")


def _declared_on_every_event():
    """The patterns of `declared-skips` that no expression decides: a line each, or several separated by commas, `#` starting a comment."""
    block = re.search(r"\n( +)declared-skips: \|\n((?:\1 .*\n| *\n)+)", _read("tests.yml")).group(2)
    lines = [line.split("#", 1)[0] for line in block.splitlines() if "${{" not in line]
    return [part.strip() for line in lines for part in line.split(",") if part.strip()]


def test_every_job_of_changed_browser_that_a_change_can_skip_is_declared():
    jobs = re.split(r"(?m)^  (?=[\w-]+:$)", _read("changed-browser.yml").split("\njobs:\n", 1)[1])
    names = [re.search(r"(?m)^    name: (.+)$", job).group(1) for job in jobs if re.search(r"(?m)^    if: ", job)]
    assert len(names) >= 4, "the jobs with a condition were not found: %s" % names
    declared = _declared_on_every_event()
    missing = ["changed-browser / " + n for n in names if not any(fnmatch.fnmatchcase("changed-browser / " + n, p) for p in declared)]
    assert not missing, "the gate reds a skip it does not declare, and a change can skip these jobs: %s" % missing
