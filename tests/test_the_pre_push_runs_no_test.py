"""The pre-push runs no test: the unit suite, the pin check and the language gate run on GitHub.

The rule: a push does not wait for a local run of the unit suite, of the `invisible-core==` pin check or of the language gate. They run on GitHub, in
`.github/workflows/tests.yml`: the pytest (`unit`) job, `core-on-index` and `english`. The hook keeps the forbidden-name scan, the disclosure scan, the
identity check and the version gate on a release tag (`release_tags = ["v"]`, which the core's `assert_pre_push_policy_is_wired` needs, see
tests/test_publish_gate_wiring.py).

Driven, not read: `invisible_core.hooks.main` runs in-process on this repository's own root, for an ordinary branch push, with a recording runner (the
pattern of `assert_pre_push_policy_is_wired` in the core). The pin check is pointed at an empty stand-in, so that a hook that still asked for it would
record the call instead of skipping it; the language gate is called in-process, so it is recorded by replacing `invisible_core.english.main`. Red on the
parent of the commit that switched the three keys off (`pytest = true`, `pin = true`, `english` defaulted on), green after.
"""
from __future__ import annotations

import pathlib
import re

import pytest

pytestmark = pytest.mark.unit

_REPO = pathlib.Path(__file__).resolve().parents[1]
_WORKFLOW = _REPO / ".github" / "workflows" / "tests.yml"


def _job(text: str, name: str) -> str:
    start = text.index("\n  %s:\n" % name)
    following = re.search(r"\n  [A-Za-z0-9_-]+:[ ]*\n", text[start + 1:])
    return text[start:start + 1 + following.start()] if following else text[start:]


def test_an_ordinary_push_runs_no_test_no_pin_check_and_no_language_gate(tmp_path, monkeypatch):
    from invisible_core import english, hooks

    checker = tmp_path / "sync_core_pin.py"        # the stand-in of the pin check, and its own cases beside it: the hook runs both when it asks for the gate
    checker.write_text("", encoding="utf-8")
    (tmp_path / "test_sync_core_pin.py").write_text("", encoding="utf-8")

    language: list[list[str]] = []
    monkeypatch.setattr(english, "main", lambda argv=None: language.append(list(argv or [])) or 0)
    calls: list[list[str]] = []

    def record(cmd, cwd):
        calls.append([str(c) for c in cmd])
        return 0

    env = {"INVISIBLE_PIN_CHECK": str(checker), "INVISIBLE_NAME_CHECK": "skip", "INVISIBLE_DISCLOSURE_CHECK": "skip"}
    rc = hooks.main(root=_REPO, run=record, env=env, python="PY", push_refs="refs/heads/main NEW refs/heads/main OLD\n")

    assert rc == 0, f"the push was refused: {calls!r}"
    assert not [c for c in calls if "pytest" in c], f"the pre-push runs the test suite: {calls!r}"
    assert not [c for c in calls if any(str(checker) in part or "sync_core_pin" in part for part in c)], f"the pre-push runs the pin check: {calls!r}"
    assert language == [], f"the pre-push runs the language gate: {language!r}"


def test_the_block_of_this_repository_switches_the_three_checks_off_and_keeps_the_release_tag_gate():
    from invisible_core import hooks

    cfg = hooks.hook_config(_REPO)
    assert not cfg.get("pytest", False), f"the pre-push runs pytest: {cfg!r}"
    assert not cfg.get("pin", False), f"the pre-push runs the pin check: {cfg!r}"
    assert not cfg.get("english", False), f"the pre-push runs the language gate: {cfg!r}"
    assert not cfg.get("lint"), f"the pre-push runs a lint gate: {cfg!r}"
    assert cfg.get("identity", True), f"the pre-push no longer checks the identity of the commits: {cfg!r}"
    assert cfg["release_tags"] == ["v"], f"the version gate on a release tag changed: {cfg!r}"


def test_the_checks_the_pre_push_does_not_run_run_in_jobs_of_tests_yml():
    text = _WORKFLOW.read_text(encoding="utf-8")
    unit = _job(text, "unit")
    assert "      - name: Run pytest\n" in unit, "the unit suite is no longer run by the unit job of tests.yml, and the pre-push does not run it either"
    assert "\n  core-on-index:\n    uses: ./.github/workflows/core-on-index.yml\n" in text, "the pin is no longer checked against the index by tests.yml"
    english = _job(text, "english")
    assert "python -m invisible_core.english\n" in english, "the language gate is no longer run by the english job of tests.yml"
