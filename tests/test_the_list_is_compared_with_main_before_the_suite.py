"""The suite list is compared with main's in a short job, before the suite runs.

The defect (run 51089219545, job 157754767027): a fragment of main had been changed, and the comparison that says so ran in the judge of the suite, after
8 minutes and 10,816 passed tests. `ci_verdict.py list` is that comparison with no junit, and the job `list-against-main` of tests.yml runs it.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def lists(tmp_path):
    """Two copies of the list of this checkout: main's and the branch's."""
    for side in ("main", "branch"):
        (tmp_path / side).mkdir()
        shutil.copy(ROOT / "ci" / "required-suites.json", tmp_path / side)
        shutil.copytree(ROOT / "ci" / "required-suites.d", tmp_path / side / "required-suites.d")
    return tmp_path


def _compare(lists):
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "ci_verdict.py"), "list",
                           "--required", str(lists / "branch" / "required-suites.json"),
                           "--main-required", str(lists / "main" / "required-suites.json")],
                          cwd=ROOT, capture_output=True, text=True, timeout=120)
    return done.returncode, done.stdout + done.stderr


def test_the_same_list_as_mains_is_green(lists):
    code, said = _compare(lists)
    assert code == 0 and "LIST GREEN" in said, said


def test_a_changed_fragment_of_main_is_red(lists):
    # its own fragment in both lists: the real ones of the checkout are folded away at a release
    for side in ("main", "branch"):
        (lists / side / "required-suites.d" / "zz-of-this-test.json").write_text('{"wrapper.unit.all.linux": 2}', encoding="utf-8")
    assert _compare(lists)[0] == 0
    (lists / "branch" / "required-suites.d" / "zz-of-this-test.json").write_text('{"wrapper.unit.all.linux": 3}', encoding="utf-8")
    code, said = _compare(lists)
    assert code == 1 and "a fragment is never edited" in said, said


def test_a_minimum_lower_than_mains_is_red(lists):
    path = lists / "branch" / "required-suites.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data["suites"]
    row = next(r for r in rows if r.get("min_tests", 0) > 1)
    row["min_tests"] -= 1
    path.write_text(json.dumps(data), encoding="utf-8")
    code, said = _compare(lists)
    assert code == 1 and row["id"] in said, said


def _job(text, name):
    """The lines of one job of a workflow (the unit suite has no YAML module: the lock of its tests does not hold one)."""
    lines = text.split("\n")
    start = lines.index("  %s:" % name)
    end = next((n for n in range(start + 1, len(lines)) if re.match(r"  [^ #]", lines[n])), len(lines))
    return "\n".join(lines[start:end])


def test_the_workflow_compares_before_the_suite_and_the_gate_asks_for_success():
    text = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    job = _job(text, "list-against-main")
    assert not re.search(r"(?m)^    (needs|if):", job), "it starts at once, on every event"
    assert "list --required ci/required-suites.json --main-required" in job
    gate = _job(text, "gate")
    assert re.search(r"(?m)^    needs: \[.*\blist-against-main\b.*\]$", gate)
    assert 'needs.list-against-main.result }}" != "success"' in gate
