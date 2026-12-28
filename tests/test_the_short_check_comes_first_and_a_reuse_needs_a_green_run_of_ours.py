"""A round runs the short check before anything else, and only a green run of ours can stand in for another one.

``scripts/ci_round.py`` decides what a round runs (``full``, ``short`` or ``reuse``) and what its gate asks first; ``scripts/ci_unit_parts.py`` splits the
unit suite of one Linux Python into the parts of the short check and puts their junit files back together. Held here:

* a short check that failed, with every long job skipped after it, is red, and so is every job of a full round that did not succeed;
* a skip the round does not declare is red, and a reuse without the run that proves it is red;
* only a run of ``tests.yml`` of this repository, of a pull request or of the merge queue, concluded with success, proves a key, never a run of a fork;
* a part of the key that is unknown gives no key, so the round runs;
* a part of the unit suite that is missing or ran nothing is red, and the job that runs the parts is set up like the job it stands for.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import textwrap
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def _module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ROUND = _module("ci_round")
PARTS = _module("ci_unit_parts")

WORKFLOW = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
PR = ("pull_request", "refs/pull/7/merge")
MAIN = ("push", "refs/heads/main")
OF_A_BRANCH = ("push", "refs/heads/fix/x")


def _job(name):
    return re.search(r"(?ms)^  %s:\n.*?(?=^  [A-Za-z0-9_-]+:\n|\Z)" % re.escape(name), WORKFLOW).group(0)


def _ok(*jobs, **outputs):
    needs = {job: {"result": "success"} for job in jobs}
    for job, values in outputs.items():
        needs[job.replace("_", "-")] = {"result": "success", "outputs": values}
    return needs


def test_a_short_check_that_failed_with_every_long_job_skipped_is_red(capsys):
    needs = {"route": {"result": "success", "outputs": {"mode": "full"}}, "short": {"result": "failure"}, "unit": {"result": "skipped"}}
    assert ROUND.gate_faults(needs, *PR) == ["short: failure"]
    assert ROUND._judge(["gate"], {"NEEDS": json.dumps(needs), "ROUND_EVENT": PR[0], "ROUND_REF": PR[1]}) == 1
    assert "::error::short: failure" in capsys.readouterr().out


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped", None])
def test_a_short_check_that_is_not_success_is_red(result):
    needs = {"route": {"result": "success", "outputs": {"mode": "short"}}, "short": {"result": result}}
    assert ROUND.gate_faults(needs, *OF_A_BRANCH)


def test_a_round_without_a_route_is_red():
    assert ROUND.gate_faults({"route": {"result": "failure"}, "short": {"result": "success"}}, *PR) == ["route: failure"]


def test_every_job_the_gate_needs_is_asked_for_success_in_a_full_round():
    gate = _job("gate")
    needed = [n.strip() for n in re.search(r"^    needs: \[([^\]]*)\]$", gate, re.M).group(1).split(",")]
    pairs = dict(re.findall(r'"([a-z0-9-]+)=\$\{\{ needs\.([a-z0-9-]+)\.result \}\}"', gate))
    assert all(name == job for name, job in pairs.items()), "a result under the name of another job"
    assert 'if [ "${pair#*=}" != "success" ]' in gate
    # the ones that may be skipped by the kind of the round have a refusal of their own
    elsewhere = {"changed-tests", "version", "regressions-prove", "regressions-first", "real-sites", "launch-matrix", "real-geoip-database", "copy-2", "copy-3"}
    assert set(needed) - set(pairs) == elsewhere, "a job the gate needs and does not ask for: its skip would read green"
    for job in elsewhere:
        assert "needs.%s.result" % job in gate, job


def test_the_gate_asks_the_route_before_anything_else():
    gate = _job("gate")
    first = gate.index("run: python3 scripts/ci_round.py gate")
    assert first < gate.index("refuse unless nothing failed") and "if: always()" in gate


@pytest.mark.parametrize("event, ref, core, job", [
    (*PR, True, "version"),
    (*PR, True, "docs-api"),
    (*PR, False, "unit-judge"),
    (*OF_A_BRANCH, True, "changed-tests"),
    (*OF_A_BRANCH, False, "wheel"),
    (*OF_A_BRANCH, True, "regressions-first"),
    (*MAIN, True, "unit-first"),
])
def test_a_skip_the_round_does_not_declare_is_red(event, ref, core, job):
    needs = {"core-on-index": {"result": "success", "outputs": {"available": "true" if core else "false"}}, job: {"result": "skipped"}}
    assert ROUND.short_faults(needs, event, ref) == ["%s: skipped" % job]


@pytest.mark.parametrize("event, ref, core, job", [
    (*OF_A_BRANCH, True, "version"),
    (*MAIN, True, "version"),
    (*MAIN, True, "changed-tests"),
    (*MAIN, True, "regressions-first"),
    (*MAIN, False, "docs-api"),
    (*MAIN, False, "wheel"),
    (*MAIN, False, "unit-first"),
    (*MAIN, False, "unit-judge"),
])
def test_a_skip_the_round_declares_is_green(event, ref, core, job):
    needs = {"core-on-index": {"result": "success", "outputs": {"available": "true" if core else "false"}}, job: {"result": "skipped"}}
    assert ROUND.short_faults(needs, event, ref) == []


@pytest.mark.parametrize("result", ["failure", "cancelled"])
def test_a_declared_skip_never_covers_a_failure(result):
    needs = {"core-on-index": {"result": "success", "outputs": {"available": "false"}}, "wheel": {"result": result}}
    assert ROUND.short_faults(needs, *MAIN) == ["wheel: %s" % result]


QUEUE = ("merge_group", "refs/heads/gh-readonly-queue/main/pr-7")


def test_a_reused_round_still_asks_what_is_not_part_of_the_key():
    needs = _ok("core-on-index", "noreply-identity", "list-against-main", "build", "user-install", "install-feed", route={"mode": "reuse", "run": "5"})
    assert ROUND.gate_faults(needs, *MAIN) == []
    assert ROUND.gate_faults(needs, *QUEUE) == ["version: missing"]
    needs["list-against-main"] = {"result": "failure"}
    assert ROUND.gate_faults(needs, *MAIN) == ["list-against-main: failure"]


@pytest.mark.parametrize("of_the_round", [MAIN, QUEUE])
def test_the_install_from_the_index_is_never_reused(of_the_round):
    needs = _ok("core-on-index", "noreply-identity", "list-against-main", "version", route={"mode": "reuse", "run": "5"})
    needs.update({"build": {"result": "skipped"}, "user-install": {"result": "skipped"}, "install-feed": {"result": "skipped"}})
    assert ROUND.gate_faults(needs, *of_the_round) == ["build: skipped", "install-feed: skipped", "user-install: skipped"]


def test_a_reused_push_of_a_branch_installs_nothing():
    assert ROUND.never_reused(*OF_A_BRANCH) == []


def test_the_build_of_a_reused_round_runs_where_the_gate_asks_for_it():
    condition = re.search(r'(?m)^    if: "(.*)"$', _job("build")).group(1)
    assert condition.endswith("|| needs.route.outputs.install == 'true')")
    assert re.search(r"(?m)^      install: \$\{\{ steps\.route\.outputs\.install \}\}$", _job("route"))
    assert re.search(r"(?m)^    needs: \[build, core-on-index\]\n    if: \"!cancelled\(\) && needs\.build\.result == 'success'\"$", _job("user-install"))


def _holds(condition, short, mode, install):
    """What GitHub makes of the `if` of a job of a round that nobody cancelled and whose other needs answered yes."""
    values = {"short.result": short, "route.outputs.mode": mode, "route.outputs.install": install, "core-on-index.outputs.available": "true"}
    text = condition.replace("!cancelled()", "True").replace("&&", "and").replace("||", "or")
    return eval(re.sub(r"needs\.([\w.-]+)", lambda found: repr(values[found.group(1)]), text))


@pytest.mark.parametrize("job", ["build", "install-feed"])
def test_a_job_excused_from_the_wait_still_cannot_start_after_a_red_short_check(job):
    """The workflow rules excuse these two from waiting on the short check, for the reused round alone: nothing else may let them start."""
    condition = re.search(r'(?m)^    if: "(.*)"$', _job(job)).group(1)
    for short in ("failure", "cancelled", "skipped"):
        assert not _holds(condition, short, "full", ""), short
    assert not _holds(condition, "skipped", "short", "")
    assert _holds(condition, "success", "full", "")
    assert _holds(condition, "skipped", "reuse", "true")
    assert _holds("!cancelled()", "failure", "full", "")  # the reading is not one that always says no


@pytest.mark.parametrize("job", ["real-sites", "launch-matrix", "real-geoip-database"])
def test_the_real_sites_and_their_like_run_on_a_line_only_and_a_line_never_reuses(job):
    assert "startsWith(github.ref, 'refs/heads/engine/')" in re.search(r"(?m)^    if: .*$", _job(job)).group(0)
    assert ROUND.mode_of("push", "refs/heads/engine/firefox-81", False, 5) == "full"


def test_the_hunt_reads_no_key():
    hunt = (ROOT / ".github" / "workflows" / "e2e-hunt.yml").read_text(encoding="utf-8")
    assert "ci_round" not in hunt and "round-key" not in hunt


def test_a_reuse_without_the_run_that_proves_it_is_red():
    needs = _ok("core-on-index", "noreply-identity", "list-against-main", route={"mode": "reuse", "run": ""})
    assert ROUND.gate_faults(needs, *MAIN) == ["route: a reuse without the run that proves it"]


@pytest.mark.parametrize("event, ref, short, proof, mode", [
    ("workflow_dispatch", "refs/heads/main", False, 5, "full"),
    ("push", "refs/heads/engine/firefox-80", False, 5, "full"),
    ("push", "refs/heads/main", False, 5, "reuse"),
    ("merge_group", "refs/heads/gh-readonly-queue/main/pr-7", False, 5, "reuse"),
    ("push", "refs/heads/fix/x", True, 5, "reuse"),
    ("pull_request", "refs/pull/7/merge", False, 5, "full"),
    ("push", "refs/heads/fix/x", True, None, "short"),
    ("push", "refs/heads/main", False, None, "full"),
])
def test_the_mode_of_a_round(event, ref, short, proof, mode):
    assert ROUND.mode_of(event, ref, short, proof) == mode


ORIGIN = {"id": 11, "head_repository_id": 1, "repository_id": 1}


def _called(number, sha, repo="o/r", workflow="core-on-index.yml"):
    """A workflow of the repository that a pull request run called, as GitHub names it: at the merge commit the run executed."""
    return {"path": "%s/.github/workflows/%s@%s" % (repo, workflow, sha), "sha": sha, "ref": "refs/pull/%d/merge" % number}


RUN = {"id": 11, "path": ".github/workflows/tests.yml@refs/heads/x", "event": "pull_request", "conclusion": "success",
       "head_repository": {"full_name": "o/r"}, "head_commit": {"tree_id": "TREE"}, "head_sha": "HEAD", "head_branch": "x",
       "referenced_workflows": [_called(7, "MERGE"), _called(7, "MERGE", workflow="e2e.yml")]}
# A run of the queue of main: the commit it ran is its head, so GitHub's tree of the head is the tree that ran.
OF_THE_QUEUE = {"event": "merge_group", "head_branch": "gh-readonly-queue/main/pr-7-abc", "referenced_workflows": []}
# What the fake GitHub holds: the base of its pull requests today, the two parents of its merge commits (the base, then the head), and where main
# stands against each base commit. Pull request 9 is a twin of 7: the same head, toward a line whose tests.yml was rewritten.
PULLS = {7: "main", 9: "release/9"}
PARENTS = {"MERGE": ["MAIN", "HEAD"], "TWIN": ["LINE", "HEAD"], "OTHERS": ["MAIN", "ANOTHER"]}
MAIN_AGAINST = {"MAIN": "ahead", "TIP": "identical", "LINE": "diverged"}


def _base(path, pulls=PULLS, parents=PARENTS):
    """The answer about the base of a pull request run."""
    if path.startswith("repos/o/r/pulls/"):
        return {"base": {"ref": pulls[int(path.rsplit("/", 1)[1])]}}
    if path.startswith("repos/o/r/git/commits/"):
        return {"parents": [{"sha": sha} for sha in parents[path.rsplit("/", 1)[1]]]}
    assert path.startswith("repos/o/r/compare/") and path.endswith("...main?per_page=1"), path
    return {"status": MAIN_AGAINST[path[len("repos/o/r/compare/"):].split("...")[0]]}
PROOF_STEP = "the proof of this round, under its key"
# A full green round: jobs that succeeded, a job the round declared skipped, and the gate that uploaded the proof.
FULL_ROUND = [{"name": "short check", "conclusion": "success"}, {"name": "launch-matrix", "conclusion": "skipped"},
              {"name": "gate", "conclusion": "success", "steps": [{"name": PROOF_STEP, "conclusion": "success"}]}]


def _page(jobs, path):
    """The answer of the list of the jobs of a run, one hundred a page, as GitHub gives it."""
    page = int(path.rsplit("&page=", 1)[1])
    return {"total_count": len(jobs), "jobs": jobs[(page - 1) * 100:page * 100]}


def _proof(artifact=None, jobs=FULL_ROUND, pulls=PULLS, parents=PARENTS, **run):
    def api(path):
        if path.startswith("repos/o/r/actions/artifacts?name=round-key-KEY&"):
            return {"artifacts": [dict({"expired": False, "workflow_run": ORIGIN}, **(artifact or {}))]}
        if path.startswith("repos/o/r/actions/runs/11/jobs?filter=latest&per_page=100&page="):
            return _page(jobs, path)
        if path == "repos/o/r/actions/runs/11":
            return dict(RUN, **run)
        return _base(path, pulls, parents)
    return ROUND.prove("o/r", "KEY", "TREE", api)


@pytest.mark.parametrize("run", [{}, OF_THE_QUEUE])
def test_a_green_run_of_ours_proves_its_key(run):
    assert _proof(**run) == 11


@pytest.mark.parametrize("artifact, run", [
    ({"expired": True}, {}),
    ({"workflow_run": dict(ORIGIN, head_repository_id=2)}, {}),
    (None, {"head_repository": {"full_name": "a-fork/r"}}),
    (None, {"path": ".github/workflows/other.yml"}),
    (None, {"event": "push"}),
    (None, {"event": "workflow_dispatch"}),
    (None, {"conclusion": "failure"}),
    (None, {"conclusion": None}),
    (None, {"head_commit": {"tree_id": "OTHER"}}),
    (None, {"head_commit": None}),
])
def test_no_other_run_proves_a_key(artifact, run):
    assert _proof(artifact, **run) is None


@pytest.mark.parametrize("asked", [
    {"referenced_workflows": [_called(9, "TWIN")]},
    {"referenced_workflows": [_called(9, "TWIN")], "pulls": {9: "main"}},
    {"referenced_workflows": [_called(9, "MERGE")]},
    {"referenced_workflows": [_called(7, "MERGE"), _called(9, "TWIN")]},
    {"referenced_workflows": [_called(7, "OTHERS")]},
    {"referenced_workflows": []},
    {"referenced_workflows": None},
    {"referenced_workflows": [dict(_called(7, "MERGE"), ref=None)]},
    {"referenced_workflows": [_called(7, "MERGE", repo="another/r")]},
    {"referenced_workflows": [dict(_called(7, "MERGE"), ref="refs/heads/refs/pull/7/merge")]},
    dict(OF_THE_QUEUE, head_branch="gh-readonly-queue/release/9/pr-7-abc"),
    dict(OF_THE_QUEUE, head_branch="x"),
], ids=["twin-toward-a-line", "twin-retargeted-to-main-after-its-run", "base-is-not-main-today", "two-merge-commits", "the-merge-of-another-head",
        "no-workflow-called", "none-said", "called-at-a-pinned-commit", "a-workflow-of-another-repository", "a-branch-named-like-a-merge-ref",
        "the-queue-of-a-line", "a-queue-run-off-the-queue"])
def test_only_a_run_of_a_change_toward_main_proves_a_key(asked):
    assert _proof(**asked) is None


def test_a_base_that_is_the_tip_of_main_is_on_main():
    assert _proof(parents={"MERGE": ["TIP", "HEAD"]}) == 11


def _gate(step="success", job="success"):
    return {"name": "gate", "conclusion": job, "steps": [{"name": PROOF_STEP, "conclusion": step}]}


@pytest.mark.parametrize("jobs", [
    [],
    [{"name": "short check", "conclusion": "success"}],
    FULL_ROUND + [{"name": "wheel", "conclusion": "failure"}],
    FULL_ROUND + [{"name": "wheel", "conclusion": "cancelled"}],
    FULL_ROUND + [{"name": "wheel", "conclusion": None}],
    [_gate(step="skipped")],
    [_gate(job="failure")],
    [{"name": "gate", "conclusion": "success", "steps": []}],
    [{"name": "another job", "conclusion": "success", "steps": [{"name": PROOF_STEP, "conclusion": "success"}]}],
], ids=["no-job", "no-gate", "a-job-failed", "a-job-cancelled", "a-job-not-ended", "a-reused-or-short-round", "gate-failed", "no-proof-step",
        "proof-step-of-another-job"])
def test_a_run_that_is_not_a_whole_green_round_proves_nothing(jobs):
    assert _proof(jobs=jobs) is None


def test_the_jobs_of_a_run_are_read_to_the_last_page():
    many = [{"name": "leg %d" % number, "conclusion": "success"} for number in range(250)]
    assert _proof(jobs=many + [_gate()]) == 11
    assert _proof(jobs=many + [_gate(), {"name": "the last one", "conclusion": "failure"}]) is None


def test_the_step_a_proof_is_known_by_is_the_one_only_a_full_round_runs():
    gate = _job("gate")
    assert "\n    name:" not in gate  # GitHub names the job by its id
    step = gate.split("      - name: %s\n" % PROOF_STEP)[1].split("      - name:", 1)[0]
    assert step.startswith("        if: needs.route.outputs.mode == 'full' && needs.route.outputs.key != ''\n")
    assert "name: round-key-${{ needs.route.outputs.key }}" in step


FULL_KEY = {"tree": "t", "core_source": "index", "core_sha": "1.0.0", "images": {"ubuntu-latest": "u1", "windows-latest": "w1"}, "lists": {"a": "b"}, "versions": ["x==1"]}


@pytest.mark.parametrize("part, unknown", [("tree", ""), ("core_source", ""), ("images", {"ubuntu-latest": "u1", "windows-latest": ""}), ("images", {}), ("versions", [])])
def test_a_part_of_the_key_that_is_unknown_gives_no_key(part, unknown):
    assert ROUND.key_of(**dict(FULL_KEY, **{part: unknown})) == ""


@pytest.mark.parametrize("part, other", [
    ("tree", "u"), ("core_source", "branch"), ("core_sha", "1.0.1"), ("images", {"ubuntu-latest": "u2", "windows-latest": "w1"}), ("lists", {"a": "c"}),
    ("versions", ["x==2"]),
])
def test_every_part_of_the_key_changes_it(part, other):
    assert ROUND.key_of(**FULL_KEY) != ROUND.key_of(**dict(FULL_KEY, **{part: other}))


def _repository(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@users.noreply.github.com", *args], check=True,
                       capture_output=True)
    git("init", "-q")
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\ndependencies = []\n", encoding="utf-8")
    git("add", "pyproject.toml")
    git("commit", "-q", "-m", "one")
    git("commit", "-q", "--allow-empty", "-m", "two")
    return tmp_path


def _env(**extra):
    return dict({"ROUND_EVENT": "push", "ROUND_REF": "refs/heads/main", "REPO": "o/r", "CORE_SOURCE": "index", "CORE_SHA": "1.0.0",
                 "IMAGES": "ubuntu-latest=u\nwindows-latest=w\n"}, **extra)


def _tree(repository):
    return subprocess.run(["git", "-C", str(repository), "rev-parse", "HEAD^{tree}"], check=True, capture_output=True, text=True).stdout.strip()


def _proving(repository, **run):
    """A GitHub where one green run of a pull request, on the tree of `repository` unless `run` says otherwise, uploaded the proof."""
    proved = {**RUN, "head_commit": {"tree_id": _tree(repository)}, **run}

    def api(path):
        if "/artifacts?" in path:
            return {"artifacts": [{"expired": False, "workflow_run": ORIGIN}]}
        if "/jobs?" in path:
            return _page(FULL_ROUND, path)
        if "/actions/runs/" in path:
            return proved
        return _base(path)
    return api


def test_a_push_of_main_whose_key_a_pull_request_judged_is_reused(tmp_path):
    repository = _repository(tmp_path)
    found = ROUND.route(_env(), repository, _proving(repository), lambda root: ["x==1"])
    assert (found["mode"], found["run"], found["base"]) == ("reuse", "11", "main") and len(found["key"]) == 64
    assert found["install"] == "true"


def test_a_reused_round_starts_the_install_only_where_it_is_never_reused(tmp_path):
    repository = _repository(tmp_path)
    subprocess.run(["git", "-C", str(repository), "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)
    branch = ROUND.route(_env(ROUND_REF=OF_A_BRANCH[1], ROUND_BRANCH="fix/x"), repository, _proving(repository), lambda root: ["x==1"])
    assert (branch["mode"], branch["install"]) == ("reuse", "")
    unproved = ROUND.route(_env(), repository, lambda path: {"artifacts": []}, lambda root: ["x==1"])
    assert (unproved["mode"], unproved["install"]) == ("full", "")


def test_an_artifact_another_branch_uploaded_under_our_key_proves_nothing(tmp_path):
    # A branch of this repository may rewrite the workflow and upload `round-key-<key>` from a green run of it: that run is of another tree.
    repository = _repository(tmp_path)
    forged = _proving(repository, head_branch="another-branch", head_commit={"tree_id": "0" * 40})
    found = ROUND.route(_env(), repository, forged, lambda root: ["x==1"])
    assert (found["mode"], found["run"]) == ("full", "")


def test_a_twin_pull_request_toward_another_branch_proves_nothing(tmp_path):
    # Two pull requests of one head: the run of the one toward a line executed the workflow of that line, and GitHub names the same head and tree.
    repository = _repository(tmp_path)
    found = ROUND.route(_env(), repository, _proving(repository, referenced_workflows=[_called(9, "TWIN")]), lambda root: ["x==1"])
    assert (found["mode"], found["run"]) == ("full", "")


@pytest.mark.parametrize("question", ["/pulls/", "/git/commits/", "/compare/"])
def test_a_base_that_cannot_be_read_runs_the_round(tmp_path, question, capsys):
    repository = _repository(tmp_path)
    answering = _proving(repository)

    def api(path):
        if question in path:
            raise subprocess.CalledProcessError(1, ["gh", "api", path])
        return answering(path)
    found = ROUND.route(_env(), repository, api, lambda root: ["x==1"])
    assert (found["mode"], found["run"]) == ("full", "")
    assert "the round runs" in capsys.readouterr().out


def test_every_full_round_calls_a_workflow_of_this_repository_which_is_how_its_merge_commit_is_read():
    job = _job("core-on-index")
    assert "    uses: ./.github/workflows/core-on-index.yml\n" in job and "\n    if:" not in job


def test_a_route_that_cannot_compute_its_key_runs_the_round(tmp_path, capsys):
    def broken(root):
        raise OSError("the index is down")
    repository = _repository(tmp_path)
    found = ROUND.route(_env(), repository, _proving(repository), broken)
    assert (found["mode"], found["run"], found["key"], found["install"]) == ("full", "", "", "")
    assert "the round runs" in capsys.readouterr().out


def _checks(*answers):
    answered = iter(answers)

    def api(path):
        assert path == "repos/o/r/commits/abc/check-runs?check_name=short%20check&per_page=100"
        found = next(answered)
        if isinstance(found, Exception):
            raise found
        return {"check_runs": found}
    return api


def _check(number, conclusion, app="github-actions"):
    return {"id": number, "conclusion": conclusion, "app": {"slug": app}}


def _wait(*answers, step=30):
    now = [0.0]
    return ROUND.wait_for_short("o/r", "abc", _checks(*answers), sleep=lambda s: now.__setitem__(0, now[0] + step), clock=lambda: now[0], limit=60)


def test_the_wait_answers_the_conclusion_of_the_newest_short_check():
    assert _wait([], [_check(1, None)], [_check(1, "failure"), _check(2, "success")]) == "success"
    assert _wait([_check(2, "failure"), _check(1, "success")]) == "failure"


def test_a_check_of_another_app_and_an_unreadable_answer_are_waited_through():
    assert _wait([_check(9, "success", "someone-else")], OSError("502"), [_check(3, "success")]) == "success"


def test_a_short_check_that_never_ends_is_not_success():
    assert _wait([], [], [], [], step=31) == ""
    assert _job_of_release_pr().count("scripts/ci_round.py wait") == 1


def _job_of_release_pr():
    return (ROOT / ".github" / "workflows" / "release-pr.yml").read_text(encoding="utf-8")


def test_the_short_check_the_wait_looks_for_is_the_one_of_tests_yml():
    assert "    name: %s\n" % ROUND.SHORT_JOB in _job("short")


def test_the_proof_of_a_round_says_what_it_ran_and_on_what(tmp_path):
    root = tmp_path / "tree"
    shutil.copytree(ROOT / "ci", root / "ci")
    (root / "ci" / "engine-candidate.json").unlink(missing_ok=True)
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    with zipfile.ZipFile(wheels / "invisible_core-1.0.0-py3-none-any.whl", "w") as packed:
        packed.writestr("invisible_core/seal.json", json.dumps({"tag": "firefox-80", "assets": {"a.zip": {"sha256": "s"}}}))
    asked = []

    def api(path):
        asked.append(path)
        return {"tree": {"sha": "T"}}

    env = {"CORE_SOURCE": "branch", "CORE_SHA": "C", "ROUND_TREE": "P", "ROUND_LISTS": '{"a": "b"}', "WHEELS": str(wheels)}
    assert ROUND.record(env, tmp_path / "out", root, api) == {"core_tree": "T"}
    proved = json.loads((tmp_path / "out" / "key" / "round.json").read_text(encoding="utf-8"))
    assert (proved["package_tree"], proved["core_sha"], proved["core_tree"], proved["lists"]) == ("P", "C", "T", {"a": "b"})
    assert proved["engine"] == {"tag": "firefox-80", "source": "published", "assets": {"a.zip": "s"}}
    assert proved["rows"] and set(proved["rows"].values()) == {"executed"} and "wrapper.unit.all.linux/linux" in proved["rows"]
    assert json.loads((tmp_path / "out" / "core" / "round.json").read_text(encoding="utf-8")) == {k: v for k, v in proved.items() if k != "rows"}
    assert asked == ["repos/oss-invisible/core/git/commits/C"]


def test_a_round_on_the_core_of_the_index_leaves_no_proof_for_a_core_commit(tmp_path):
    root = tmp_path / "tree"
    shutil.copytree(ROOT / "ci", root / "ci")
    (root / "ci" / "engine-candidate.json").write_text(json.dumps({"seal_tag": "firefox-81", "systems": {"l": {"artifact": "b.tar", "sha256": "z"}}}),
                                                       encoding="utf-8")
    ROUND.record({"CORE_SOURCE": "index", "CORE_PIN": "1.0.0", "ROUND_TREE": "P", "ROUND_LISTS": "{}", "WHEELS": str(tmp_path)}, tmp_path / "out", root,
                 lambda path: {"sha": "C", "commit": {"tree": {"sha": "T"}}})
    proved = json.loads((tmp_path / "out" / "key" / "round.json").read_text(encoding="utf-8"))
    assert proved["engine"] == {"tag": "firefox-81", "source": "candidate", "assets": {"b.tar": "z"}}
    assert not (tmp_path / "out" / "core").exists()


def test_the_round_records_its_proof_only_in_a_full_round_and_after_the_verdict():
    gate = _job("gate")
    assert gate.index("id: verdict") < gate.index('run: python3 scripts/ci_round.py record "$RUNNER_TEMP/proof"')
    step = gate[:gate.index("run: python3 scripts/ci_round.py record")].rsplit("      - name:", 1)[1]
    assert "if: needs.route.outputs.mode == 'full'\n" in step


LINES = ["-n", "4", "tests/a.py::t1", "tests/a.py::t2", "tests/b.py::t3", "tests/c.py::t4", "tests/c.py::t5", "tests/d.py::t6", "tests/e.py::t7"]


def test_the_parts_hold_every_entry_once_and_every_option():
    parts = [PARTS.split(LINES, part, 5) for part in range(1, 6)]
    assert all(p[:2] == ["-n", "4"] for p in parts)
    assert sorted(entry for p in parts for entry in p[2:]) == sorted(LINES[2:])


@pytest.mark.parametrize("part, of", [(0, 5), (6, 5), (2, 9)])
def test_a_part_that_does_not_exist_or_is_empty_is_refused(part, of):
    with pytest.raises(SystemExit):
        PARTS.split(LINES[:3], part, of)


def _junit(path, *cases, root="testsuites"):
    suite = "<testsuite name='pytest'>%s</testsuite>" % "".join("<testcase classname='c' name='%s'/>" % name for name in cases)
    path.write_text("<testsuites>%s</testsuites>" % suite if root == "testsuites" else suite, encoding="utf-8")
    return path


def test_the_parts_are_judged_as_one_run(tmp_path):
    paths = [_junit(tmp_path / "1.xml", "a", "b"), _junit(tmp_path / "2.xml", "c", root="testsuite")]
    merged = PARTS.merge(paths, 2).getroot()
    assert merged.tag == "testsuites" and [s.tag for s in merged] == ["testsuite", "testsuite"]
    assert sorted(case.get("name") for case in merged.iter("testcase")) == ["a", "b", "c"]


def test_a_part_that_is_missing_or_ran_nothing_is_red(tmp_path):
    one = _junit(tmp_path / "1.xml", "a")
    with pytest.raises(SystemExit, match="2 parts run"):
        PARTS.merge([one], 2)
    with pytest.raises(SystemExit, match="ran nothing"):
        PARTS.merge([one, _junit(tmp_path / "2.xml")], 2)


def _setup(job):
    """The steps a job runs before its first pytest, comments and the spelling of the Python aside."""
    steps = []
    for step in re.split(r"(?m)^(?=      - )", _job(job))[1:]:
        if "- name: Run pytest" in step:
            break
        steps.append("\n".join(line for line in step.split("\n") if line.strip() and not line.strip().startswith("#")))
    text = "\n".join(steps).replace("${{ matrix.python }}", "3.11").replace("${{ matrix.os }}", "ubuntu-latest")
    return re.sub(r"name: Set up Python.*", "name: Set up Python", text).replace('python-version: "3.11"', "python-version: 3.11")


def test_the_parts_of_the_short_check_are_set_up_like_the_leg_they_stand_for():
    assert _setup("unit-first") == _setup("unit")


# ------------------------------------------------------------------------------------------------- a round asked by hand for a commit of the core

def _pin_rewrite():
    """The script core-from-branch runs when the round was asked for a commit of the core."""
    action = (ROOT / ".github" / "actions" / "core-from-branch" / "action.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
    body = re.search(r"(?ms)^          python - \"\$1\" <<'PY'\n(.*?)^        PY$", action)
    assert body, "the action no longer rewrites the pin of the checkout"
    return textwrap.dedent(body.group(1))


def _rewrite(tmp_path, project):
    (tmp_path / "pyproject.toml").write_text(project, encoding="utf-8", newline="\n")
    done = subprocess.run([sys.executable, "-I", "-", "core/invisible_core-80.95.0-py3-none-any.whl"], input=_pin_rewrite(), cwd=tmp_path,
                          capture_output=True, text=True)
    return done, (tmp_path / "pyproject.toml").read_text(encoding="utf-8")


def test_a_round_asked_for_a_core_commit_pins_the_version_that_commit_builds(tmp_path):
    """On the real pyproject.toml, which also says `invisible-core==` in a comment."""
    real = (ROOT / "pyproject.toml").read_text(encoding="utf-8").replace("\r\n", "\n")
    done, after = _rewrite(tmp_path, real)
    assert done.returncode == 0, done.stderr
    changed = [(a, b) for a, b in zip(real.split("\n"), after.split("\n")) if a != b]
    assert [b.strip() for _, b in changed] == ['"invisible_core==80.95.0",'], changed


@pytest.mark.parametrize("project, times", [('dependencies = ["invisible_core>=1"]\n', 0),
                                            ('a = ["invisible_core==1.0.0"]\nb = ["invisible-core==1.0.0"]\n', 2)])
def test_a_project_without_exactly_one_pin_is_refused(tmp_path, project, times):
    done, after = _rewrite(tmp_path, project)
    assert done.returncode != 0 and "names invisible-core== %d times" % times in done.stderr, done.stderr
    assert after == project
