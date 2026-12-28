"""The identity of a push is judged by our workflow only where GitHub does not already refuse it.

A repository ruleset refuses on every branch, with no bypass, a commit whose author or committer email is not a noreply one,
so noreply-identity.yml runs on tags alone (the tagger of an annotated tag is no commit, and no rule of the ruleset reads it).
A pull request and the merge queue are judged by the same job of tests.yml, which `gate` waits for.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
OWN = (WORKFLOWS / "noreply-identity.yml").read_text(encoding="utf-8")
TESTS = (WORKFLOWS / "tests.yml").read_text(encoding="utf-8")
CALL = re.compile(r"uses: (oss-invisible/core/\.github/workflows/noreply-identity\.yml@[0-9a-f]{40})")


def problems(own: str, tests: str) -> list[str]:
    bad = []
    on = re.search(r"(?ms)^on:\n(.*?)^\S", own).group(1)
    if [line.strip() for line in on.splitlines() if line.strip()] != ["push:", 'tags: ["**"]']:
        bad.append("noreply-identity.yml starts on more than a push of a tag, or not on it")
    mine, theirs = CALL.search(own), CALL.search(tests)
    if not mine or not theirs or mine.group(1) != theirs.group(1):
        bad.append("tests.yml does not call the same judge of the identity as noreply-identity.yml")
    gate = re.search(r"(?ms)^  gate:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)", tests)
    if not gate or "noreply-identity" not in gate.group(1):
        bad.append("`gate` of tests.yml does not wait for the identity of a pull request")
    return bad


def test_the_workflow_runs_on_tags_and_the_round_judges_the_rest():
    assert problems(OWN, TESTS) == []


@pytest.mark.parametrize("own, tests, why", [
    (OWN.replace('tags: ["**"]', 'branches-ignore: [main]\n    tags: ["**"]'), TESTS, "more than a push of a tag"),
    (OWN.replace('tags: ["**"]', "branches: [main]"), TESTS, "or not on it"),
    (OWN, TESTS.replace("oss-invisible/core/.github/workflows/noreply-identity.yml@", "oss-invisible/core/.github/workflows/other.yml@"), "same judge"),
    (OWN, TESTS.replace("noreply-identity", "identity"), "does not wait"),
])
def test_each_hole_is_seen(own, tests, why):
    assert (own, tests) != (OWN, TESTS)
    found = problems(own, tests)
    assert any(why in line for line in found), found
