"""A branch of probe/**, proof/**, study/**, caccia/**, tmp/**, retail/** or e78/** starts no round on its pushes, and no pull request from
one goes without a round."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
SCRATCH = ("probe", "proof", "study", "caccia", "tmp", "retail", "e78")


def _text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def ignored_branches(text: str) -> list[str]:
    found = re.search(r"^  push:\n(?:    #.*\n)*    branches-ignore: \[(.*)\]$", text, re.MULTILINE)
    return [x.strip().strip("'\"") for x in found.group(1).split(",")] if found else []


def test_branch_round_ignores_the_scratch_branches_and_no_real_branch():
    assert ignored_branches(_text("branch.yml")) == [
        "main", "gh-readonly-queue/**", "release/**", *[f"{p}/**" for p in SCRATCH], "engine/**"]


def test_a_pull_request_into_main_has_its_own_round():
    assert re.search(r"^  pull_request:\n    branches: \[main\]$", _text("tests.yml"), re.MULTILINE)
    # the e2e of a pull request is the one tests.yml calls
    assert re.search(r"^    uses: \./\.github/workflows/e2e\.yml$", _text("tests.yml"), re.MULTILINE)


def refuses_the_scratch_branches(text: str) -> bool:
    on = re.search(r"^  pull_request:\n    branches: \['release/\*\*'\]$", text, re.MULTILINE)
    case = re.search(r"^ +" + r"\|".join(f"{p}/\\*" for p in SCRATCH) + r"\)\n +echo .*\n +exit 1$", text, re.MULTILINE)
    return bool(on and case)


def test_a_pull_request_into_a_release_line_from_a_scratch_branch_is_refused():
    text = _text("scratch-branches.yml")
    assert refuses_the_scratch_branches(text)
    assert "HEAD: ${{ github.head_ref }}" in text
    for broken in (text.replace("|study/*", ""), text.replace("|caccia/*", ""), text.replace("|e78/*", ""), text.replace("exit 1", "exit 0"),
                   text.replace("['release/**']", "[main]")):
        assert not refuses_the_scratch_branches(broken)
