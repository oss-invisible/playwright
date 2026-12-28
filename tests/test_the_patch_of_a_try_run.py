"""The `patch` input of .github/workflows/e2e-cells.yml (scripts/ci_try_patch.py): what it takes, what it refuses, and
that what a run then tests is the content the difference was taken from.

A workflow input does not pass the push protection of the repository, so the check of the patch is what stands in for it.
The samples of tokens below are built from pieces: a whole one in this file would be refused by that protection.
"""
from __future__ import annotations

import base64
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ci_try_patch as tp  # noqa: E402


def diff_of(path: str, added: str, removed: str = "old") -> bytes:
    return ("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1 +1 @@\n-%s\n+%s\n" % (path, path, path, path, removed, added)).encode()


SAMPLES = [
    "gh" + "p_" + "a1" * 18,
    "github_" + "pat_" + "A1" * 41,
    "-----BEGIN " + "PRIVATE KEY-----",
    "-----BEGIN RSA " + "PRIVATE KEY-----",
    "AK" + "IA" + "ABCDEFGH12345678",
    "sk-" + "ant-" + "a1B2" * 12,
    "xox" + "b-" + "1234567890-" * 3,
    "AI" + "za" + "a" * 35,
    "pypi-" + "AgEI" * 16,
]


@pytest.mark.unit
def test_a_patch_comes_out_as_it_went_in():
    diff = diff_of("tests/test_x.py", "x = 'é'")
    assert tp.unpack(tp.pack(diff)) == diff
    assert tp.problems(diff) == []


@pytest.mark.unit
def test_a_patch_larger_than_the_input_takes_is_refused():
    packed = tp.pack(os.urandom(60_000))
    assert len(packed) > tp.MAX_CHARS
    with pytest.raises(SystemExit, match="65000"):
        tp.unpack(packed)


@pytest.mark.unit
def test_a_patch_that_grows_without_end_when_opened_is_refused():
    with pytest.raises(SystemExit, match="bytes when opened"):
        tp.unpack(base64.b64encode(gzip.compress(b"0" * (tp.MAX_BYTES + 1))).decode())


@pytest.mark.unit
@pytest.mark.parametrize("text", ["not base64 at all!", base64.b64encode(b"not gzip").decode()])
def test_a_patch_that_is_not_gzip_in_base64_is_refused(text):
    with pytest.raises(SystemExit, match="gzip"):
        tp.unpack(text)


@pytest.mark.unit
@pytest.mark.parametrize("sample", SAMPLES)
def test_a_line_that_adds_a_secret_is_refused_and_the_value_is_not_printed(sample):
    found = tp.problems(diff_of("tests/test_x.py", "KEY = '%s'" % sample))
    assert len(found) == 1 and "tests/test_x.py" in found[0]
    assert sample not in found[0]


@pytest.mark.unit
@pytest.mark.parametrize("head", ["++ b/", "++ /dev/null "])
def test_an_added_line_that_looks_like_the_header_of_a_file_is_read_like_any_other(head):
    found = tp.problems(diff_of("tests/test_x.py", head + SAMPLES[0]))
    assert len(found) == 1 and SAMPLES[0] not in found[0]


@pytest.mark.unit
def test_a_line_that_takes_a_secret_away_is_not_refused():
    assert tp.problems(diff_of("tests/test_x.py", "KEY = None", removed="KEY = '%s'" % SAMPLES[0])) == []


@pytest.mark.unit
def test_a_binary_change_is_refused_because_it_cannot_be_read():
    diff = b"diff --git a/a.bin b/a.bin\nindex 1..2 100644\nBinary files a/a.bin and b/a.bin differ\n"
    assert "binary" in tp.problems(diff)[0]


@pytest.mark.unit
def test_a_change_of_the_pinned_core_is_refused():
    pin = '    "invisible-core' + '==99.0.0",'
    assert "pin" in tp.problems(diff_of("pyproject.toml", pin))[0]
    assert tp.problems(diff_of("tests/test_x.py", pin)) == []


def git(root: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@users.noreply.github.com", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@users.noreply.github.com")
    return subprocess.run(["git", "-C", str(root), "-c", "core.autocrlf=false"] + list(args), check=True, env=env,
                          capture_output=True).stdout.decode()


@pytest.fixture
def repo(tmp_path):
    """A repository with two commits, and the difference a change of the first one would send."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "core.autocrlf", "false")
    (root / "a.txt").write_bytes(b"one\n")
    git(root, "add", "a.txt")
    git(root, "commit", "-q", "-m", "first")
    first = git(root, "rev-parse", "HEAD").strip()
    (root / "a.txt").write_bytes(b"two\n")
    (root / "new.txt").write_bytes(b"new\n")
    git(root, "add", "-A")
    diff = subprocess.run(["git", "-C", str(root), "diff", "--cached"], check=True, capture_output=True).stdout
    git(root, "reset", "-q", "--hard", first)
    (root / "later.txt").write_bytes(b"later\n")
    git(root, "add", "later.txt")
    git(root, "commit", "-q", "-m", "second")
    return root, first, diff


def event(tmp_path: Path, **inputs: str) -> Path:
    path = tmp_path / "event.json"
    path.write_text(json.dumps({"inputs": inputs}), encoding="utf-8")
    return path


@pytest.mark.integration
def test_the_patch_is_applied_to_the_commit_of_the_run(repo, tmp_path):
    root, _, diff = repo
    tp.apply(event(tmp_path, patch=tp.pack(diff)), root)
    assert (root / "a.txt").read_bytes() == b"two\n" and (root / "new.txt").read_bytes() == b"new\n"
    assert (root / "later.txt").is_file()


@pytest.mark.integration
def test_the_patch_is_applied_to_the_base_it_names(repo, tmp_path):
    root, first, diff = repo
    tp.apply(event(tmp_path, patch=tp.pack(diff), base=first), root)
    assert (root / "a.txt").read_bytes() == b"two\n"
    assert git(root, "rev-parse", "HEAD").strip() == first and not (root / "later.txt").exists()


@pytest.mark.integration
@pytest.mark.parametrize("inputs, why", [({}, "no patch"), ({"base": "0" * 40}, "no patch"), ({"patch": "x", "base": "main"}, "40")])
def test_an_apply_without_what_it_needs_ends_red(repo, tmp_path, inputs, why):
    with pytest.raises(SystemExit, match=why):
        tp.apply(event(tmp_path, **inputs), repo[0])


@pytest.mark.integration
def test_a_patch_that_does_not_apply_ends_red(repo, tmp_path):
    root = repo[0]
    with pytest.raises(SystemExit, match="does not apply"):
        tp.apply(event(tmp_path, patch=tp.pack(diff_of("a.txt", "three", removed="not there"))), root)
    assert (root / "a.txt").read_bytes() == b"one\n"


@pytest.mark.integration
def test_a_refused_patch_changes_nothing(repo, tmp_path):
    root, first, diff = repo
    bad = diff + diff_of("a.txt", SAMPLES[0], removed="two")
    with pytest.raises(SystemExit, match="refused"):
        tp.apply(event(tmp_path, patch=tp.pack(bad), base=first), root)
    assert (root / "a.txt").read_bytes() == b"one\n" and (root / "later.txt").is_file()
