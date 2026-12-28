"""A release line follows invisible-core by itself: what `scripts/core_follow.py` writes and what it refuses."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("core_follow", ROOT / "scripts" / "core_follow.py")
cf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cf)

PYPROJECT = '[project]\nversion = "77.12.0"\ndependencies = [\n    "invisible_core==77.91.0",\n]\n'
CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n### Added\n- a thing\n\n## [77.12.0] - 2026-12-22\n"
LINE = (PYPROJECT, CHANGELOG)
HEAD = cf.follow(PYPROJECT, CHANGELOG, "77.92.0", "2026-12-24")[:2]
NAMES = ["CHANGELOG.md", "ci/py-lock/gate.in", "ci/py-lock/gate.txt", "pyproject.toml"]
WHEEL = [{"filename": "x.whl", "yanked": False}]


def test_the_follow_writes_the_pin_the_next_number_and_a_dated_entry():
    pyproject, changelog, number = cf.follow(PYPROJECT, CHANGELOG, "77.92.0", "2026-12-24")
    assert number == "77.13.0"
    assert pyproject == PYPROJECT.replace("77.12.0", "77.13.0").replace("77.91.0", "77.92.0")
    assert changelog == CHANGELOG.replace(
        "## [Unreleased]\n", "## [Unreleased]\n\n## [77.13.0] - 2026-12-24\n\nRequires invisible-core 77.92.0.\n")


def test_the_newest_core_is_of_the_same_engine_and_installable():
    releases = {"77.9.0": WHEEL, "77.92.0": WHEEL, "77.93.0": [{"filename": "x.whl", "yanked": True}],
                "77.94.0": [{"filename": "x.tar.gz"}], "78.1.0": WHEEL, "77.95.0rc1": WHEEL, "77.96.0": []}
    assert cf.newest(releases, "77") == "77.92.0"
    assert cf.newest(releases, "79") is None


def test_the_commit_that_is_the_follow_passes():
    cf.only_the_follow(NAMES, LINE, HEAD)


@pytest.mark.parametrize("names, head", [
    (NAMES + ["src/x.py"], HEAD),
    (["CHANGELOG.md", "pyproject.toml"], HEAD),
    (NAMES, (HEAD[0] + "# one more line\n", HEAD[1])),
    (NAMES, (HEAD[0], HEAD[1] + "- one more line\n")),
    (NAMES, (HEAD[0].replace("77.13.0", "77.20.0"), HEAD[1])),
    (NAMES, (HEAD[0].replace("77.92.0", "78.1.0"), HEAD[1])),
    (NAMES, (HEAD[0].replace("77.92.0", "77.90.0"), HEAD[1])),
])
def test_any_other_line_stops_it(names, head):
    with pytest.raises(cf.Refused):
        cf.only_the_follow(names, LINE, head)


@pytest.mark.parametrize("head", [("in\n# more\n", "txt\n"), ("in\n", "txt\nrequests==0.0.1\n")])
def test_a_lock_that_is_not_the_compiled_one_stops_it(head):
    cf.only_the_lock(("in\n", "txt\n"), ("in\n", "txt\n"))
    with pytest.raises(cf.Refused):
        cf.only_the_lock(head, ("in\n", "txt\n"))


def test_a_proposed_branch_is_left_to_its_round_and_a_red_round_is_refused():
    run = {"status": "completed", "conclusion": "success", "url": "u"}
    assert cf.proposed_again("b", None) == "b"
    assert cf.proposed_again("b", run) == ""
    assert cf.proposed_again("b", dict(run, status="in_progress", conclusion="")) == ""
    for ended in ("failure", "cancelled", "timed_out"):
        with pytest.raises(cf.Refused):
            cf.proposed_again("b", dict(run, conclusion=ended))


def test_the_line_moves_only_after_both_rounds_and_the_tag_after_the_line():
    text = (ROOT / ".github" / "workflows" / "core-follow.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
    head, steps = text.split("\n  advance:\n", 1)[1].split("\n    steps:\n", 1)
    assert "needs: [tests]" in head and not re.search(r"(?m)^    if:", head)
    order = [steps.index(s) for s in ("core_follow.py advance", "release_line.py decide", "gh workflow run publish.yml")]
    assert order == sorted(order)
    job = text.split("\n  tests:\n", 1)[1].split("\n\n", 1)[0]
    assert "startsWith(github.ref_name, 'follow/')" in job
    # the second round is inside the first: tests.yml calls e2e.yml on every full round, after the short check, and nothing else holds it back.
    # A dispatched round is a full one, which is what the follow branch gets.
    tests = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
    e2e = tests.split("\n  e2e:\n", 1)[1].split("\n\n", 1)[0]
    assert "uses: ./.github/workflows/e2e.yml" in e2e
    assert re.findall(r"(?m)^    needs: (.*)$", e2e) == ["[route, short]"]
    assert re.findall(r"(?m)^    if: (.*)$", e2e) == ["needs.short.result == 'success' && !cancelled() && needs.route.outputs.mode == 'full'"]


def test_it_waits_for_the_core_it_was_told_to_expect():
    text = (ROOT / ".github" / "workflows" / "core-follow.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
    triggers = text.split("\njobs:\n", 1)[0]
    assert "\n      expect:\n" in triggers
    assert "schedule:" not in triggers and "cron:" not in triggers, "nothing runs on a date: a person dispatches it, or the publication of a core once it does"
    propose = text.split("\n  propose:\n", 1)[1].split("\n  tests:\n", 1)[0]
    assert propose.index('ci_index_wait.py "invisible-core==$EXPECT"') < propose.index("core_follow.py propose")
