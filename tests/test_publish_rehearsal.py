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
import release_lock  # noqa: E402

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


# ----------------------------------------------------------------------------------------------- a candidate: what only the release day brings


@pytest.fixture
def summary(tmp_path, monkeypatch):
    path = tmp_path / "summary.md"
    path.write_text("", encoding="utf-8")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    return lambda: path.read_text(encoding="utf-8")


def test_the_waits_of_the_release_day_are_a_closed_list(summary):
    assert set(rehearsal.WAITS) == {"engine-published", "core-on-index", "open-defects", "tag-rule"}
    with pytest.raises(ValueError, match="not a wait of the release day"):
        rehearsal.wait("the-install-failed", version="1")
    assert summary() == ""


def test_an_engine_that_is_not_public_yet_is_a_wait_with_what_closes_it(summary, capsys):
    asked = []

    def nothing(path):
        asked.append(path)

    assert rehearsal.engine_public("firefox-80", api=nothing) is False
    assert asked == ["repos/oss-invisible/firefox_antidetect_patch/releases/tags/firefox-80"]
    assert "release day: engine-published: publish the release firefox-80 of oss-invisible/firefox_antidetect_patch" in summary()
    assert "::error::" not in capsys.readouterr().err


def test_an_engine_that_is_already_public_is_no_wait(summary):
    assert rehearsal.engine_public("firefox-79", api=lambda path: {"tag_name": "firefox-79"}) is True
    assert summary() == ""


def test_the_commands_of_a_candidate_answer_and_print_the_wait(summary, capsys, monkeypatch):
    monkeypatch.setattr(rehearsal, "gh", lambda path: None)
    assert rehearsal.main(["engine-public", "--tag", "firefox-80"]) == 0
    assert capsys.readouterr().out == "no\n"
    assert rehearsal.main(["core-wait", "--version", "80.93.0"]) == 0
    assert "publish invisible-core 80.93.0 to the index" in summary()


_HEAD = "open since 2026-12-01: F380 (mouse)\nopen since 2026-12-20: F394 (wheel) only in one job\n"
_OPEN = _HEAD + "RED: 2 known defects are open, and no release is made while one is\n"


def test_open_defects_are_a_wait_that_names_them(tmp_path, summary, capsys):
    (tmp_path / "judge.txt").write_text(_OPEN, encoding="utf-8")
    assert rehearsal.main(["open-defects", str(tmp_path / "judge.txt")]) == 0
    assert "RED: 2 known defects are open" in capsys.readouterr().out, "what the judge said is printed"
    assert "release day: open-defects: close each of F380, F394 " in summary()


@pytest.mark.parametrize("said", [
    "RED: the known defects cannot be read: no such file\n",
    "RED: tools/open-defects.json is wrong:\n  a row without an id\n",
    "Traceback (most recent call last):\nKeyError: 'rows'\n",
    "",
    _HEAD + "RED: 3 known defects are open, and no release is made while one is\n",
    "RED: something else\n" + _OPEN,
])
def test_any_other_red_of_the_defect_list_is_no_wait(tmp_path, summary, said):
    (tmp_path / "judge.txt").write_text(said, encoding="utf-8")
    assert rehearsal.main(["open-defects", str(tmp_path / "judge.txt")]) == 1
    assert "release day:" not in summary()




def test_a_tag_rule_that_does_not_admit_the_new_number_yet_is_a_wait(summary):
    api = _api(tagged=False)
    refused, _ = rehearsal.rules_findings("o/r", "80.1.0", "abc", replay=False, api=api)
    assert refused and all("tag_name_pattern" in line for line in refused), "without a candidate it is red"
    refused, _ = rehearsal.rules_findings("o/r", "80.1.0", "abc", replay=False, api=api, candidate=True)
    assert [line for line in refused if "tag_name_pattern" in line] == []
    assert "release day: tag-rule: let the tag rule of ruleset " in summary() and "v80.1.0" in summary()


def test_the_other_refusals_of_the_tag_stay_red_on_a_candidate(summary):
    answers = dict(_api(tagged=False).__self__)
    answers["repos/o/r/git/commits/abc"] = {**_COMMIT, "committer": {"email": "someone@example.org"}}
    refused, _ = rehearsal.rules_findings("o/r", "80.1.0", "abc", replay=False, api=answers.get, candidate=True)
    assert len(refused) == 1 and "committer_email_pattern" in refused[0], refused
    refused, _ = rehearsal.rules_findings("o/r", "79.70.0", "abc", replay=False, api=_api(tagged=True), candidate=True)
    assert len(refused) == 1 and "already exists" in refused[0], refused
    answers["repos/o/r/rulesets?includes_parents=true&targets=tag&per_page=100"] = []
    refused, _ = rehearsal.rules_findings("o/r", "80.1.0", "abc", replay=False, api=answers.get, candidate=True)
    assert any("no active tag ruleset" in line for line in refused), refused


def test_the_core_of_a_line_is_installed_from_the_wheel_of_its_run(tmp_path, monkeypatch):
    pyproject = (_REPO / "pyproject.toml").read_text(encoding="utf-8")
    pin = ci_py_lock.wrapper_sources(pyproject)["core_version"]
    wheel = tmp_path / f"invisible_core-{pin}-py3-none-any.whl"
    with pytest.raises(SystemExit, match=f"not invisible_core {pin}"):
        release_lock.commands(pyproject, core=True, wheels=tmp_path)
    wheel.write_bytes(b"")
    (tmp_path / "invisible_core-0.0.1-py3-none-any.whl").write_bytes(b"")
    tools, core, check = release_lock.commands(pyproject, core=True, wheels=tmp_path)
    assert core[-1] == str(wheel) and "--no-deps" in core and check[-1] == "check"
    assert release_lock.commands(pyproject, core=True)[1][-1] == f"invisible_core=={pin}", "without a wheel the pin is taken from the index"


# ----------------------------------------------------------------------------------------------- the round of the line a candidate waits for


def _rounds(*answers):
    """An `api` that answers the list of runs one poll at a time, the last answer for ever; an exception is raised."""
    left, asked = list(answers), []

    def api(path):
        asked.append(path)
        answer = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(answer, Exception):
            raise answer
        return {"workflow_runs": answer}

    return api, asked


def _run(status, conclusion=None, number=7, branch="engine/firefox-80"):
    return {"id": number, "head_branch": branch, "status": status, "conclusion": conclusion}


def _waited(api, limit=600):
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    return rehearsal.line_round("o/r", "abc", "engine/firefox-80", api=api, sleep=sleep, clock=lambda: now[0], limit=limit)


def test_the_round_of_the_line_is_waited_for_until_it_ends():
    api, asked = _rounds([], [_run("queued")], RuntimeError("gh api: HTTP 502"), [_run("in_progress")], [_run("completed", "success")])
    assert _waited(api) == "success"
    assert len(asked) == 5
    assert asked[0] == "repos/o/r/actions/workflows/tests.yml/runs?head_sha=abc&event=push&per_page=30"


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "timed_out"])
def test_a_line_that_is_not_green_ends_the_wait_at_once(conclusion):
    api, asked = _rounds([_run("completed", conclusion)])
    assert _waited(api) == conclusion and len(asked) == 1


def test_the_newest_run_of_this_branch_is_the_one_that_counts():
    api, _ = _rounds([_run("completed", "success", number=5), _run("completed", "failure", number=9),
                      _run("completed", "success", number=11, branch="engine/firefox-80-prova")])
    assert _waited(api) == "failure"


def test_a_round_that_never_ends_is_not_waited_for_past_the_limit():
    api, asked = _rounds([_run("in_progress")])
    assert _waited(api, limit=600) == ""
    assert 5 < len(asked) < 20, len(asked)


@pytest.mark.parametrize("conclusion, code, said", [
    ("success", 0, "the line is green"),
    ("failure", 1, "::error::the line is not green (failure), nothing to try"),
    ("", 1, "::error::the line is not green (not finished), nothing to try"),
])
def test_the_command_of_the_wait(monkeypatch, capsys, conclusion, code, said):
    monkeypatch.setattr(rehearsal, "line_round", lambda repo, sha, branch: conclusion)
    assert rehearsal.main(["line-round", "--repo", "o/r", "--sha", "abc", "--branch", "engine/firefox-80"]) == code
    assert said in capsys.readouterr().out
