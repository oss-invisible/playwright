"""A cache entry is read by every run and saved only by a run of main.

GitHub gives a branch its own entries and the ones of the default branch: an entry a branch saves is read by that branch
alone, and the copies of one key filled the repository's cache (38 entries for 15 keys). So every save asks for main, and
no step uses `actions/cache`, which saves from every ref. (The `cache: pip` of actions/setup-python is its own and is not
looked at here.)
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
MAIN = "github.ref == 'refs/heads/main'"
FILES = sorted((ROOT / ".github" / "workflows").glob("*.yml")) + sorted((ROOT / ".github" / "actions").glob("*/action.yml"))


def problems(name: str, text: str) -> list[str]:
    bad = []
    for step in re.split(r"(?m)^ +- ", text)[1:]:
        if "uses: actions/cache@" in step:
            bad.append("%s: `actions/cache` saves from every ref: use restore and save" % name)
        if "uses: actions/cache/save@" in step:
            asked = re.search(r"(?m)^\s*if: (.+)$", step)
            if not asked or MAIN not in asked.group(1) or "||" in asked.group(1):
                bad.append("%s: a save that is not only of main: %s" % (name, step.splitlines()[0].strip()))
    return bad


def test_every_save_of_a_cache_entry_is_of_main():
    found = [line for path in FILES for line in problems(path.name, path.read_text(encoding="utf-8"))]
    assert found == []
    assert any("uses: actions/cache/save@" in path.read_text(encoding="utf-8") for path in FILES), "no save left: the rounds of main keep nothing"


SAVE = "    steps:\n      - name: Keep\n        if: %s\n        uses: actions/cache/save@0000000000000000000000000000000000000000\n"


@pytest.mark.parametrize("text, why", [
    (SAVE % "steps.restore.outputs.cache-hit != 'true'", "not only of main"),
    (SAVE % ("%s || github.event_name == 'pull_request'" % MAIN), "not only of main"),
    ("    steps:\n      - uses: actions/cache@0000000000000000000000000000000000000000\n", "saves from every ref"),
])
def test_each_save_outside_main_is_seen(text, why):
    found = problems("x.yml", text)
    assert any(why in line for line in found), found


def test_a_save_of_main_passes():
    assert problems("x.yml", SAVE % ("steps.restore.outputs.cache-hit != 'true' && " + MAIN)) == []
