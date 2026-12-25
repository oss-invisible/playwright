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


def test_a_proposed_branch_is_left_to_its_round_and_a_red_round_is_refused():
    run = {"status": "completed", "conclusion": "success", "url": "u"}
    assert cf.proposed_again("b", None) == "b"
    assert cf.proposed_again("b", run) == ""
    assert cf.proposed_again("b", dict(run, status="in_progress", conclusion="")) == ""
    for ended in ("failure", "cancelled", "timed_out"):
        with pytest.raises(cf.Refused):
            cf.proposed_again("b", dict(run, conclusion=ended))


def test_the_follow_only_proposes_a_pull_request():
    text = (ROOT / ".github" / "workflows" / "core-follow.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
    run = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert 'gh pr create --base "$LINE"' in run and 'gh workflow run tests.yml --ref "$BRANCH"' in run
    for never in ("publish.yml", "git/refs", "refs/tags", "git push", "core_follow.py advance", "gh pr merge"):
        assert never not in run, never
