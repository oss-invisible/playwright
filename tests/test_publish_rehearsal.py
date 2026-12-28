"""The judgements of the dry run of a publication: each of the things the index or GitHub would refuse is red, and the state of today is not.

The answers of GitHub here are the shape the real ones have (the rulesets and the ``pypi`` environment of this repository, read with ``gh api``)."""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import sys
import tarfile
import zipfile

import pytest

pytestmark = pytest.mark.unit

_REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "scripts"))

import built_wheel  # noqa: E402
import ci_py_lock  # noqa: E402
import publish_rehearsal as rehearsal  # noqa: E402

_KNOWN = {"Programming Language :: Python :: 3"}


def _dist(tmp_path: pathlib.Path, version: str = "79.70.0", metadata: str | None = None, name: str = "invisible_playwright") -> pathlib.Path:
    """A wheel and a source archive carrying `metadata`, under the file names a build gives them."""
    text = metadata if metadata is not None else (f"Metadata-Version: 2.1\nName: invisible-playwright\nVersion: {version}\n"
                                                  "Classifier: Programming Language :: Python :: 3\nRequires-Dist: invisible-core==79.90.0\n\nbody\n")
    dist = tmp_path / "dist"
    dist.mkdir()
    with zipfile.ZipFile(dist / f"{name}-{version}-py3-none-any.whl", "w") as wheel:
        wheel.writestr(f"invisible_playwright-{version}.dist-info/METADATA", text)
    with tarfile.open(dist / f"{name}-{version}.tar.gz", "w:gz") as source:
        info = tarfile.TarInfo(f"invisible_playwright-{version}/PKG-INFO")
        info.size = len(text.encode())
        source.addfile(info, io.BytesIO(text.encode()))
    return dist


def test_the_files_a_build_gives_are_accepted(tmp_path):
    assert rehearsal.package_problems(_dist(tmp_path), "79.70.0", _KNOWN) == []


@pytest.mark.parametrize("metadata, said", [
    ("Name: another-project\nVersion: 79.70.0\n", "names the project"),
    ("Name: invisible-playwright\nVersion: 79.69.0\n", "declares version"),
    ("Name: invisible-playwright\nVersion: 79.70.0\nRequires-Dist: invisible-core @ https://example.org/c.whl\n", "given by URL"),
    ("Name: invisible-playwright\nVersion: 79.70.0\nClassifier: Topic :: Nothing\n", "classifier"),
])
def test_metadata_the_index_would_refuse_is_red(tmp_path, metadata, said):
    found = rehearsal.package_problems(_dist(tmp_path, metadata=metadata), "79.70.0", _KNOWN)
    assert len(found) == 2 and all(said in f for f in found), found


def test_a_file_name_the_index_would_refuse_is_red(tmp_path):
    found = rehearsal.package_problems(_dist(tmp_path, name="invisible-playwright"), "79.70.0", _KNOWN)
    assert len(found) == 1 and "the index takes" in found[0], found


def test_a_file_over_the_limit_is_red(tmp_path, monkeypatch):
    monkeypatch.setattr(rehearsal, "SIZE_LIMIT", 10)
    assert any("over the 10" in f for f in rehearsal.package_problems(_dist(tmp_path), "79.70.0", _KNOWN))


def test_the_version_must_be_free_for_a_publication_and_present_for_a_replay():
    assert rehearsal.free_problems(False, "79.70.0", replay=False) == []
    assert rehearsal.free_problems(True, "79.70.0", replay=True) == []
    assert "already on the index" in rehearsal.free_problems(True, "79.70.0", replay=False)[0]
    assert "does not have it" in rehearsal.free_problems(False, "79.70.0", replay=True)[0]


# ----------------------------------------------------------------------------------------------- the rules

_NOREPLY = {"operator": "regex", "negate": False, "pattern": r"(@users\.noreply\.github\.com|^noreply@github\.com)$"}
_RULESETS = [
    {"id": 1, "name": "version tags", "target": "tag", "enforcement": "active",
     "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
     "rules": [{"type": "tag_name_pattern", "parameters": {"operator": "regex", "negate": False, "pattern": r"^v79\.[0-9]+\.[0-9]+$"}}]},
    {"id": 2, "name": "noreply", "target": "tag", "enforcement": "active", "conditions": {"ref_name": {"include": ["~ALL"], "exclude": []}},
     "rules": [{"type": "commit_author_email_pattern", "parameters": _NOREPLY}, {"type": "committer_email_pattern", "parameters": _NOREPLY}]},
    {"id": 3, "name": "fixed tags", "target": "tag", "enforcement": "active",
     "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
     "rules": [{"type": "deletion"}, {"type": "update"}, {"type": "non_fast_forward"}]},
]
_COMMIT = {"author": {"email": "1+someone@users.noreply.github.com"}, "committer": {"email": "2+merger@users.noreply.github.com"}, "message": "release"}


def test_the_tag_of_today_is_admitted():
    assert rehearsal.tag_rule_problems(_RULESETS, "v79.70.0", _COMMIT) == []


def test_a_number_the_tag_rule_does_not_admit_is_red():
    found = rehearsal.tag_rule_problems(_RULESETS, "v80.71.0", _COMMIT)
    assert len(found) == 1 and "tag_name_pattern" in found[0] and "v80.71.0" in found[0], found


def test_a_commit_with_an_email_the_rules_refuse_is_red():
    found = rehearsal.tag_rule_problems(_RULESETS, "v79.70.0", {**_COMMIT, "committer": {"email": "someone@example.org"}})
    assert len(found) == 1 and "committer_email_pattern" in found[0], found


@pytest.mark.parametrize("rule, said", [
    ({"type": "creation"}, "restricts who creates"),
    ({"type": "required_signatures"}, "signed commit"),
    ({"type": "required_status_checks", "parameters": {}}, "cannot judge"),
])
def test_a_new_kind_of_rule_on_the_tag_is_red(rule, said):
    added = [*_RULESETS, {"id": 4, "name": "new", "target": "tag", "enforcement": "active",
                          "conditions": {"ref_name": {"include": ["~ALL"], "exclude": []}}, "rules": [rule]}]
    found = rehearsal.tag_rule_problems(added, "v79.70.0", _COMMIT)
    assert len(found) == 1 and said in found[0], found


def test_reading_no_tag_ruleset_is_red():
    assert "no active tag ruleset" in rehearsal.tag_rule_problems([], "v79.70.0", _COMMIT)[0]


_ENVIRONMENT = {"deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}, "protection_rules": [{"type": "branch_policy"}]}
_POLICIES = [{"name": "v*", "type": "tag"}, {"name": "release/*", "type": "branch"}]


def test_the_environment_admits_the_release_branch_and_says_what_the_upload_waits_for():
    assert rehearsal.environment_findings(_ENVIRONMENT, _POLICIES, "release/79.x") == ([], [])
    approved = {**_ENVIRONMENT, "protection_rules": [{"type": "required_reviewers"}, {"type": "wait_timer", "wait_timer": 30}]}
    assert len(rehearsal.environment_findings(approved, _POLICIES, "release/79.x")[1]) == 2


def test_an_environment_that_does_not_admit_the_release_branch_is_red():
    refused, _ = rehearsal.environment_findings(_ENVIRONMENT, [{"name": "main", "type": "branch"}], "release/79.x")
    assert refused and "does not admit the branch release/79.x" in refused[0]
    assert rehearsal.environment_findings(None, [], "release/79.x")[0]


def _api(tagged: bool):
    answers = {
        "repos/o/r/rulesets?includes_parents=true&targets=tag&per_page=100": [{"id": r["id"]} for r in _RULESETS],
        **{f"repos/o/r/rulesets/{r['id']}?includes_parents=true": r for r in _RULESETS},
        "repos/o/r/git/commits/abc": _COMMIT,
        "repos/o/r/environments/pypi": _ENVIRONMENT,
        "repos/o/r/environments/pypi/deployment-branch-policies?per_page=100": {"branch_policies": _POLICIES},
    }
    if tagged:
        answers |= {"repos/o/r/git/ref/tags/v79.70.0": {}, "repos/o/r/releases/tags/v79.70.0": {}}
    return answers.get


def test_the_rules_are_read_from_github_and_the_tag_must_not_exist_yet():
    assert rehearsal.rules_findings("o/r", "79.70.0", "abc", replay=False, api=_api(tagged=False)) == ([], [])
    assert rehearsal.rules_findings("o/r", "79.70.0", "abc", replay=True, api=_api(tagged=True)) == ([], [])
    assert "already exists" in rehearsal.rules_findings("o/r", "79.70.0", "abc", replay=False, api=_api(tagged=True))[0][0]
    assert "replayed" in rehearsal.rules_findings("o/r", "79.70.0", "abc", replay=True, api=_api(tagged=False))[0][0]


def test_what_is_not_tried_is_printed_with_its_usual_time(capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert rehearsal.main(["outside"]) == 0
    printed = capsys.readouterr().out
    assert all(f"**{what}**" in printed and usual in printed for what, (_, usual) in rehearsal.NOT_REHEARSED.items())


# ----------------------------------------------------------------------------------------------- the digests of the signed verdict


def _signed(tmp_path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, dict]:
    """A dist/ with one wheel and one sdist, and the predicate of a signed verdict that lists exactly them."""
    dist = tmp_path / "dist"
    dist.mkdir()
    files = {}
    for name in ("invisible_playwright-79.70.0-py3-none-any.whl", "invisible_playwright-79.70.0.tar.gz"):
        (dist / name).write_bytes(name.encode())
        files[name] = hashlib.sha256(name.encode()).hexdigest()
    predicate = tmp_path / "predicate.json"
    predicate.write_text(json.dumps({"package": {"files": files}}), encoding="utf-8")
    return dist, predicate, files


def test_the_digests_are_those_the_signed_verdict_lists(tmp_path, capsys):
    dist, predicate, files = _signed(tmp_path)
    assert built_wheel.main(["signed", str(predicate), str(dist)]) == 0
    said = capsys.readouterr().out.strip().splitlines()[-1]
    assert said.startswith("digests=") and json.loads(said.removeprefix("digests=")) == files


@pytest.mark.parametrize("touch, said", [
    (lambda dist: (dist / "invisible_playwright-79.70.0.tar.gz").write_bytes(b"rewritten"), "sha256"),
    (lambda dist: (dist / "extra-1.0-py3-none-any.whl").write_bytes(b"more"), "not one of the files"),
    (lambda dist: (dist / "invisible_playwright-79.70.0.tar.gz").unlink(), "missing"),
])
def test_a_dist_that_is_not_what_was_signed_is_red(tmp_path, capsys, touch, said):
    dist, predicate, _ = _signed(tmp_path)
    touch(dist)
    assert built_wheel.main(["signed", str(predicate), str(dist)]) == 1
    out = capsys.readouterr().out
    assert said in out and "digests=" not in out


@pytest.mark.parametrize("predicate_of_no_package", [{}, {"package": None}, {"package": {"files": {}}}])
def test_a_verdict_that_lists_no_file_of_a_package_is_red(tmp_path, capsys, predicate_of_no_package):
    dist, predicate, _ = _signed(tmp_path)
    predicate.write_text(json.dumps(predicate_of_no_package), encoding="utf-8")
    assert built_wheel.main(["signed", str(predicate), str(dist)]) == 1
    assert "digests=" not in capsys.readouterr().out


# ----------------------------------------------------------------------------------------------- the lock of the tools of the publication


def _lock(name: str) -> str:
    return (_REPO / "ci" / "py-lock" / name).read_text(encoding="utf-8")


def test_the_release_lock_is_what_its_sources_say():
    import release_lock

    meta = ci_py_lock.read_in(_lock("release.in"))["meta"]
    assert _lock("release.in").replace("\r\n", "\n") == release_lock.make_in(_lock("gate.in"), meta["exclude-newer"])
    assert "# input: ci/py-lock/release.in sha256 %s" % ci_py_lock.sha256_text(_lock("release.in")) in _lock("release.txt")
    locked = {ci_py_lock.norm(name) for name, _, _, _ in ci_py_lock.parse_lock(_lock("release.txt"))}  # an entry without a hash raises
    wanted = {ci_py_lock.base_name(r) for r in ci_py_lock.read_in(_lock("release.in"))["requirements"]}
    assert {"build", "hatchling", "twine", "trove-classifiers"} <= wanted <= locked
    assert "invisible-core" not in locked


def test_a_new_dependency_of_the_core_is_red_until_the_release_lock_holds_it():
    import release_lock

    gate = _lock("gate.in")
    moved = gate.replace("# core-requires: ", "# core-requires: something-new>=1 | ")
    assert moved != gate
    meta = ci_py_lock.read_in(_lock("release.in"))["meta"]
    assert "something-new>=1" in release_lock.make_in(moved, meta["exclude-newer"]).splitlines()


def test_the_publication_installs_the_lock_with_hashes_and_the_pinned_core_alone():
    import release_lock

    pyproject = (_REPO / "pyproject.toml").read_text(encoding="utf-8")
    pin = ci_py_lock.wrapper_sources(pyproject)["core_version"]
    tools, = release_lock.commands(pyproject, core=False)
    assert tools[1:5] == ["-m", "pip", "install", "--require-hashes"] and "--only-binary=:all:" in tools
    assert pathlib.Path(tools[-1]) == _REPO / "ci" / "py-lock" / "release.txt" and tools[-2] == "-r"
    with_core = release_lock.commands(pyproject, core=True)
    assert with_core[0] == tools
    assert with_core[1][1:] == ["-m", "pip", "install", "--no-deps", "--only-binary=:all:", "invisible_core==%s" % pin]
    assert with_core[2][1:] == ["-m", "pip", "check"]


def test_an_install_that_fails_stops_the_publication(monkeypatch):
    import release_lock

    ran = []

    def run(command, check=False, **_):
        ran.append(command)
        assert check, "a command that can fail unnoticed"

    monkeypatch.setattr(release_lock.subprocess, "run", run)
    monkeypatch.chdir(_REPO)
    assert release_lock.main(["install", "--core"]) == 0
    assert ran == release_lock.commands((_REPO / "pyproject.toml").read_text(encoding="utf-8"), core=True)
