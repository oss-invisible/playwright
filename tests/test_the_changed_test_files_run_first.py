"""The job that runs the changed test files first: which files it picks, and that a red of it is a red of the round.

scripts/ci_changed_tests.py is run here on repositories written in tmp_path.
"""
import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ci_changed_tests", ROOT / "scripts" / "ci_changed_tests.py")
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@users.noreply.github.com", "-c", "commit.gpgsign=false",
                           "-c", "core.hooksPath=", *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo, *paths, delete=()):
    for path in paths:
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("a", encoding="utf-8") as handle:
            handle.write(f"# {path}\n")
    for path in delete:
        (repo / path).unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "c")
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    """main, then release/x one commit ahead of it, then the branch under test on release/x."""
    _git(tmp_path, "init", "-q", "-b", "main")
    main = _commit(tmp_path, "tests/test_old.py", "tests/test_gone.py", "src/a.py")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", main)
    _git(tmp_path, "checkout", "-q", "-b", "release/x")
    release = _commit(tmp_path, "tests/test_of_the_release.py")
    _git(tmp_path, "update-ref", "refs/remotes/origin/release/x", release)
    _git(tmp_path, "checkout", "-q", "-b", "work")
    _commit(tmp_path, "tests/test_old.py", "tests/test_new.py", "tests/unit/test_sub.py", "tests/_helper.py", "tests/data/test_data.py", "src/a.py", delete=("tests/test_gone.py",))
    return tmp_path


def test_a_branch_is_compared_with_the_line_it_was_cut_from(repo):
    base = script.nearest_base(repo, "work")
    assert base == _git(repo, "rev-parse", "release/x")
    assert script.changed_tests(repo, base) == ["tests/test_new.py", "tests/test_old.py", "tests/unit/test_sub.py"]


def test_a_push_of_a_release_line_is_not_compared_with_itself(repo):
    _git(repo, "checkout", "-q", "release/x")
    base = script.nearest_base(repo, "release/x")
    assert base == _git(repo, "rev-parse", "main")
    assert script.changed_tests(repo, base) == ["tests/test_of_the_release.py"]


def test_no_line_to_compare_with_is_a_failure_not_an_empty_list(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "work")
    _commit(tmp_path, "tests/test_a.py")
    with pytest.raises(SystemExit, match="FAIL"):
        script.nearest_base(tmp_path, "work")


def test_the_job_is_in_the_pr_round_and_its_red_is_a_red_of_the_gate():
    text = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    call = text[text.index("\n  changed-tests:\n"):text.index("\n  unit:\n")]
    assert "uses: ./.github/workflows/changed-tests.yml" in call
    gate = text[text.index("\n  gate:\n"):]
    needs = re.search(r"needs: \[([^\]]*)\]", gate).group(1)
    assert "changed-tests" in [name.strip() for name in needs.split(",")]
    assert re.search(r'case "\$\{\{ needs\.changed-tests\.result \}\}" in\s+failure\|cancelled\)\s*echo[^\n]*exit 1', gate)
    called = (ROOT / ".github" / "workflows" / "changed-tests.yml").read_text(encoding="utf-8")
    assert "os: [ubuntu-latest, windows-latest]" in called
    assert "fetch-depth: 0" in called
    assert "scripts/ci_changed_tests.py" in called
