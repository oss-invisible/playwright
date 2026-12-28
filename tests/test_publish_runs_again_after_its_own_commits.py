"""publish.yml started again after its own upload.

The upload writes two commits on the line: the ledger entry and the published set. Their trees were never proved, so a run
by hand (the tag was refused and the rule admits it now) judges and tags the commit under them. The same file pins what
the step of the known defects takes from the series: `open_defects.py` imports its neighbours and reads a decision file.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import release_line  # noqa: E402


def _commit(repo: Path, subject: str, *names: str) -> str:
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=publish-again-test", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    if not (repo / ".git").exists():
        git("init", "--quiet")
    for name in names:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{subject}\n", encoding="utf-8")
        git("add", "--", name)
    git("commit", "--quiet", "-m", subject)
    return git("rev-parse", "HEAD")


def test_the_released_commit_is_under_the_commits_of_the_publication(tmp_path, monkeypatch):
    released = _commit(tmp_path, "the release pull request", "pyproject.toml", "CHANGELOG.md")
    _commit(tmp_path, "record 79.67.0 as published", "PUBLISHED.json", "CHANGELOG.md")
    _commit(tmp_path, "ci: the published set after 79.67.0", "ci/py-lock/published.txt")
    monkeypatch.chdir(tmp_path)
    assert release_line.released_commit("HEAD") == released


def test_a_commit_that_carries_more_than_the_register_is_not_skipped(tmp_path, monkeypatch):
    _commit(tmp_path, "the release pull request", "pyproject.toml")
    head = _commit(tmp_path, "record 79.67.0 as published", "PUBLISHED.json", "src/code.py")
    monkeypatch.chdir(tmp_path)
    assert release_line.released_commit("HEAD") == head


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=publish-again-test", "-c", "commit.gpgsign=false", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def _merged_pull_request(repo: Path, line: str, *commits: tuple) -> str:
    """The commits, (subject, file, ...), on a branch off the line, merged as a pull request is: a commit of its own with two parents."""
    _git(repo, "checkout", "--quiet", "-b", "ledger-branch", line)
    for subject, *names in commits:
        _commit(repo, subject, *names)
    _git(repo, "checkout", "--quiet", "--detach", line)
    _git(repo, "merge", "--quiet", "--no-ff", "-m", "Merge pull request #7 from oss-invisible/ledger/79.67.0", "ledger-branch")
    return _git(repo, "rev-parse", "HEAD")


def test_the_released_commit_is_under_the_merged_pull_request_of_the_ledger(tmp_path, monkeypatch):
    released = _commit(tmp_path, "the release pull request", "pyproject.toml", "CHANGELOG.md")
    _merged_pull_request(tmp_path, released,
                         ("record 79.67.0 as published", "PUBLISHED.json", "CHANGELOG.md"),
                         ("ci: the published set after 79.67.0", "ci/py-lock/published.txt"))
    monkeypatch.chdir(tmp_path)
    assert release_line.released_commit("HEAD") == released


@pytest.mark.parametrize("commits", [
    (("record 79.67.0 as published", "PUBLISHED.json", "src/code.py"),),
    (("a change", "PUBLISHED.json"),),
    (("a change", "CHANGELOG.md"), ("record 79.67.0 as published", "PUBLISHED.json", "CHANGELOG.md")),
])
def test_a_merge_that_carries_more_than_the_register_is_not_skipped(tmp_path, monkeypatch, commits):
    released = _commit(tmp_path, "the release pull request", "pyproject.toml")
    head = _merged_pull_request(tmp_path, released, *commits)
    monkeypatch.chdir(tmp_path)
    assert release_line.released_commit("HEAD") == head


def _job(name: str) -> str:
    text = (ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
    return re.search(rf"^  {name}:\n(?:(?:    .*)?\n)+", text, re.M).group(0)


def test_the_proof_and_the_tag_work_on_the_released_commit():
    assert "release_line.py released" in _job("already-published")
    for name in ("verify", "tag"):
        # The fact, not the form: the job is told the sha, ends on it, and its checkout takes no ref from another job
        # (a computed ref in a checkout is what CodeQL reports as a way in for a poisoned cache).
        job = _job(name)
        # Read in the step that moves the tree: the step that makes the release has a `SHA:` of its own, which proves nothing here.
        step = re.search(r"^      - name: the tree of the commit the road named\n(?:(?:        .*)?\n)+", job, re.M).group(0)
        assert "SHA: ${{ needs.already-published.outputs.sha }}" in step, name
        assert 'test "$(git rev-parse HEAD)" = "$SHA"' in step, name
        assert "ref: ${{" not in job, name
    assert '--target "$SHA"' in _job("tag") and "GITHUB_SHA" not in _job("tag")


def test_the_defect_list_comes_with_what_it_imports_and_reads():
    listed = re.search(r"sparse-checkout: \|\n((?: {12}.*\n)+)", _job("verify")).group(1).split()
    assert listed == ["tools/", "docs/decisions/"]


def test_the_defect_list_is_judged_for_the_engine_of_the_version_that_goes_out():
    (command,) = [line.strip() for line in _job("verify").splitlines() if "open_defects.py" in line and "python" in line]
    assert command.endswith('--kind release --release "${VERSION%%.*}"')


def test_publication_asks_the_simple_index_that_the_installers_read():
    assert 'ci_index_wait.py "invisible-core==$WANT"' in _job("verify")
    assert "ci_index_wait.py --self" in _job("on-index")
