"""A release of a line is cut and recorded by the workflows: what `scripts/release_line.py` decides and what it refuses."""
from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("release_line", ROOT / "scripts" / "release_line.py")
rl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rl)

ASKS = dict(branch="release/77.x", sha="a" * 40, version="77.66.0", published={"77.65.2"}, dated=True, pin_on_index=True,
            tag_commit=None, tag_is_ancestor=False)


def test_a_new_number_with_its_dated_section_is_cut():
    assert rl.decide(**ASKS)[0] is True
    assert rl.decide(**{**ASKS, "tag_commit": "a" * 40})[0] is True


@pytest.mark.parametrize("changed", [
    {"published": {"77.66.0"}},
    {"dated": False},
    {"tag_commit": "b" * 40, "tag_is_ancestor": True},
])
def test_a_commit_that_asks_for_nothing_cuts_nothing(changed):
    assert rl.decide(**{**ASKS, **changed})[0] is False


@pytest.mark.parametrize("changed", [
    {"branch": "release/78.x"},
    {"branch": "main"},
    {"tag_commit": "b" * 40},
    {"pin_on_index": False},
])
def test_a_state_that_needs_a_person_is_refused(changed):
    with pytest.raises(rl.Refused):
        rl.decide(**{**ASKS, **changed})


def test_only_a_dated_section_asks():
    assert rl.has_dated_section("## [77.66.0] - 2026-12-23\n", "77.66.0")
    assert not rl.has_dated_section("## [77.66.0]\n## [77.65.2] - 2026-12-22\n", "77.66.0")


def test_the_record_goes_to_the_line_the_tag_was_cut_from():
    pick = dict(version="77.66.0", default="main")
    assert rl.ledger_branch(**pick, on_default=False, on_line=True) == "release/77.x"
    assert rl.ledger_branch(**pick, on_default=True, on_line=True) == "main"
    assert rl.ledger_branch(**pick, on_default=False, on_line=False) == "main"


@pytest.mark.parametrize("names", [[], ["CHANGELOG.md"], ["PUBLISHED.json", "pyproject.toml"]])
def test_a_record_commit_that_is_not_the_record_is_refused(names):
    with pytest.raises(rl.Refused):
        rl.only_the_record(names)


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=cwd,
                          capture_output=True, text=True, check=True).stdout


def test_the_record_commit_lands_on_the_head_of_a_line_that_moved(tmp_path, monkeypatch, capsys):
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    _git(tmp_path, "init", "--quiet", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "clone", "--quiet", str(origin), str(work))
    _git(work, "config", "core.autocrlf", "false")
    work.mkdir(exist_ok=True)
    (work / rl.CHANGELOG).write_bytes(b"## [77.66.0] - 2026-12-23\n")
    (work / rl.LEDGER).write_text(json.dumps({"released": [{"version": "78.93.0"}]}, indent=1), encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "--quiet", "-m", "base")
    _git(work, "push", "--quiet", "origin", "HEAD:main")
    (work / "tagged").write_text("t")
    _git(work, "add", "-A")
    _git(work, "commit", "--quiet", "-m", "tagged")
    tagged = _git(work, "rev-parse", "HEAD").strip()
    (work / "later").write_text("l")
    _git(work, "add", "-A")
    _git(work, "commit", "--quiet", "-m", "later")
    _git(work, "push", "--quiet", "origin", "HEAD:release/77.x")
    _git(work, "checkout", "--quiet", "--detach", tagged)
    (work / rl.LEDGER).write_text(json.dumps({"released": [{"version": "77.66.0"}, {"version": "78.93.0"}]}, indent=1),
                                  encoding="utf-8")
    (work / rl.CHANGELOG).write_bytes(b"## [77.66.0] - 2026-12-24\n")
    monkeypatch.chdir(work)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    for name in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(name, "t")
    for name in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(name, "t@example.invalid")
    assert rl.main(["ledger", "--default", "main"]) == 0
    assert "branch=release/77.x" in capsys.readouterr().out
    assert _git(work, "diff", "--name-only", "HEAD~1").split() == [rl.CHANGELOG, rl.LEDGER]
    assert (work / "later").exists(), "the commit sits on the head of the line"
    assert (work / rl.CHANGELOG).read_bytes() == b"## [77.66.0] - 2026-12-24\n"


def _workflow(name):
    spec = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
    spec["on"] = spec.pop(True, spec.get("on"))
    return spec


def test_the_tag_is_cut_only_after_the_round_and_starts_publish_on_it():
    job = _workflow("release-line.yml")["jobs"]["tag"]
    assert job["needs"] == ["tests", "e2e", "verdict"] and "if" not in job
    assert job["permissions"] == {"contents": "write", "actions": "write"}
    run = "\n".join(step.get("run", "") for step in job["steps"])
    assert "release_line.py decide" in run and 'gh workflow run publish.yml --ref "$TAG"' in run


def test_publish_judges_a_tag_started_by_hand_and_records_with_the_script():
    text = (ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
    assert "release_line.py ledger" in text
    steps = yaml.safe_load(text)["jobs"]["gate"]["steps"]
    by_name = {step.get("name"): step for step in steps}
    # A dispatch on a tag must be judged like a pushed tag: the condition is on the ref.
    for name in ("the tag names the version being built", "the e2e is GREEN on the commit being tagged",):
        assert by_name[name]["if"] == "startsWith(github.ref, 'refs/tags/')", name
    assert not [step for step in steps if "event_name == 'push'" in str(step.get("if", ""))]
    assert "does not name the version" in by_name["the tag names the version being built"]["run"]
