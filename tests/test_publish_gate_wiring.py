"""This package must not be publishable without the gate.

Until 2026-07-27 it was. A release here was a bare `twine upload` of whatever
happened to be in a directory, and on that day invisible-playwright 0.4.4
reached the index built from a tree that predated the fix it was meant to carry.
A PyPI filename is never re-uploaded, so that artifact is wrong forever and the
only remedy was another version.

The gate lives in `invisible_core.release` - one implementation for every
package that publishes off it (three until invisible_firefox was deleted on
2026-08-18), importable because this package pins the core exactly. What makes it
work is not the digests or the ledger: it is that `publish` builds and uploads
WHAT IT JUST BUILT, so a stale directory cannot be the thing that ships.

These assert the wiring, not the gate. The gate's own known-bad inputs are
`invisible_core/tests/test_release_gate.py`, 73 cases.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys

import pytest

pytestmark = pytest.mark.unit

_REPO = pathlib.Path(__file__).resolve().parents[1]
_HOOK = _REPO / ".githooks" / "pre-push"


def test_the_gate_is_importable_from_the_pinned_core():
    """If this fails, the hook below refuses every release tag with a
    ModuleNotFoundError rather than a verdict."""
    from invisible_core import release

    assert hasattr(release, "main")
    assert hasattr(release, "resolve_project_identity")


def _own_distribution_name() -> str:
    """The name this project declares in ITS pyproject, read here independently of the gate."""
    import tomllib

    with (_REPO / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)["project"]["name"]


def test_the_gate_recognises_THIS_project_and_not_the_core():
    """One gate, several projects: the identity comes from our pyproject.
    Reading the core's would gate the wrong package and pass every time.

    The name is compared with what OUR pyproject declares, not with the name of the folder the checkout sits in:
    a worktree (``wrapper-p6``, ``wt/foo``) is the same project, and the folder name is nothing the gate reads."""
    from invisible_core.release import resolve_project_identity

    dist, pkg = resolve_project_identity(_REPO)
    assert dist == _own_distribution_name()
    assert dist.replace("-", "_") != "invisible_core", "the gate read the core's identity"
    assert (_REPO / "src" / pkg).is_dir()


def test_the_identity_does_not_depend_on_the_name_of_the_folder(tmp_path):
    """The same project under another folder name (what any worktree is) resolves to the same identity."""
    import shutil

    from invisible_core.release import resolve_project_identity

    moved = tmp_path / "some-worktree-with-another-name"
    moved.mkdir()
    shutil.copy(_REPO / "pyproject.toml", moved / "pyproject.toml")
    assert resolve_project_identity(moved) == resolve_project_identity(_REPO)
    assert moved.name != _own_distribution_name().replace("-", "_")


@pytest.mark.skipif(not _HOOK.exists(), reason="not a source checkout")
def test_the_pre_push_stub_hands_over_to_the_shared_policy_and_decides_nothing():
    """Read, because the property is the text of a stub: it finds an interpreter and hands over stdin.

    The pre-push hook keeps the name scan, the disclosure scan and the identity check, and all three are decided in `invisible_core.hooks`. The release
    gate is not run by the hook any more: it runs on GitHub, in publish.yml (the tests below read that file). So there is no release tag to drive through
    the policy, and what is left to assert about the stub is that it has not started deciding things again, and that git hands it out with LF endings.

    The policy tokens are the core's own list, not a copy of it: the same names in every core this package can be installed with."""
    from invisible_core.testing import _POLICY_TOKENS

    body = "\n".join(line for line in _HOOK.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
    assert "invisible_core.hooks" in body, ".githooks/pre-push does not hand over to the shared policy, so this repo has its own copy of the pre-push rules again"
    for token in _POLICY_TOKENS:
        assert token not in body, f".githooks/pre-push decides something about {token!r}; that belongs to invisible_core.hooks"
    eol = subprocess.run(["git", "-C", str(_REPO), "check-attr", "eol", "--", ".githooks/pre-push"], capture_output=True, text=True)
    if eol.returncode == 0 and eol.stdout.strip():
        assert eol.stdout.strip().endswith("eol: lf"), (
            f".githooks/pre-push is not pinned to LF ({eol.stdout.strip()}): a clone with core.autocrlf=true gets a shell script with CRLF endings "
            f"and the hook dies on its own shebang. Add `.githooks/** text eol=lf` to .gitattributes")


def test_the_pre_push_of_this_repository_runs_no_test_and_no_check_that_github_runs():
    """The block `[tool.invisible.hooks]` is accepted by the core that is installed, and it asks the hook for none of the checks GitHub runs.

    Read through `invisible_core.hooks.hook_config`, so both cores answer: the one this package pins defaults the retired keys ON and returns them,
    a newer one accepts them only when they are off and does not return them. Absent and off are the same here, hence `get`. A block that said
    `pytest = true` is a hook that runs the suite on every push, which GitHub already does, and that fails here, by this assertion."""
    from invisible_core import hooks

    cfg = hooks.hook_config(_REPO)
    assert not cfg.get("pytest", False), f"the pre-push runs pytest: {cfg!r}"
    assert not cfg.get("pin", False), f"the pre-push runs the pin check: {cfg!r}"
    assert not cfg.get("english", False), f"the pre-push runs the English gate: {cfg!r}"
    assert not cfg.get("release_tags"), f"the pre-push runs the version gate on tags {cfg.get('release_tags')!r}: {cfg!r}"
    assert not cfg.get("lint"), f"the pre-push runs a lint gate: {cfg!r}"


# ----------------------------------------- the version gate runs on GitHub, before the upload
#
# The hook used to run `python -m invisible_core.release check --verify-index` on a `v*` tag push. It does not any more, so the only thing between a tag and
# the index is publish.yml, and what this reads of it is what makes that true: the workflow starts on a tag `v*`, a step of it runs the check, and that
# step is in the job that uploads or in a job the upload job needs, and before the upload. PyYAML is not a dependency of this package (the unit job does not
# install it), so the workflow is read line by line, the way tests/test_the_install_job_has_every_module_its_tests_import.py reads the other one.

_PUBLISH = _REPO / ".github" / "workflows" / "publish.yml"
_GATE_COMMAND = "python -m invisible_core.release check --verify-index"
_UPLOAD_ACTION = "pypa/gh-action-pypi-publish"
_VERIFY_ACTION = "oss-invisible/core/.github/actions/verify-verdict@"


def _strip_comment(line: str) -> str:
    return re.sub(r"\s#.*$", "", line).rstrip()


def _parse_workflow(text: str) -> tuple[list[str], dict]:
    """(the branches the push of the workflow starts on, {job: {"needs": [...], "steps": [{"name", "uses", "run"}]}}), read line by line.

    Whole-line comments are dropped everywhere, a trailing comment only after the key of a job or a step: a `#` inside a script is the script's."""
    lines = [ln for ln in text.replace("\r\n", "\n").split("\n") if not ln.lstrip().startswith("#")]
    branches: list[str] = []
    jobs: dict = {}
    section = key2 = key4 = None
    job = None
    step = None          # the step being read: {"name", "uses", "run", "_open": the key whose block is being read}
    for line in lines:
        if line and not line[0].isspace():
            m = re.match(r"^(\w+):", line)
            section, key2, key4, job, step = (m.group(1) if m else None), None, None, None, None
            continue
        if not line.strip():
            if step is not None and step["_open"] == "run":
                step["run"] += "\n"
            continue
        indent = len(line) - len(line.lstrip())
        if section == "on":
            m = re.match(r"\s*([\w-]+):", line)
            if indent == 2:
                key2, key4 = (m.group(1) if m else None), None
            elif indent == 4 and key2 == "push":
                key4 = m.group(1) if m else None
            elif indent == 6 and key2 == "push" and key4 == "branches":
                m = re.match(r"\s*-\s*(.+?)\s*$", _strip_comment(line))
                if m:
                    branches.append(m.group(1).strip("\"'"))
        elif section == "jobs":
            if indent == 2:
                m = re.match(r"\s*([\w-]+):\s*$", line)
                job = m.group(1) if m else None
                if job:
                    jobs[job] = {"needs": [], "steps": []}
                key4, step = None, None
            elif job is None:
                continue
            elif indent == 4:
                m = re.match(r"\s*([\w-]+):\s*(.*)$", _strip_comment(line))
                key4 = m.group(1) if m else None
                step = None
                if m and key4 == "needs" and m.group(2):
                    jobs[job]["needs"] += [n.strip().strip("\"'") for n in m.group(2).strip("[]").split(",") if n.strip()]
            elif key4 == "needs" and indent == 6:
                m = re.match(r"\s*-\s*(.+?)\s*$", _strip_comment(line))
                if m:
                    jobs[job]["needs"].append(m.group(1).strip("\"'"))
            elif key4 == "steps":
                if indent == 6 and line.lstrip().startswith("- "):
                    step = {"name": "", "uses": "", "run": "", "_open": None}
                    jobs[job]["steps"].append(step)
                    line = " " * 8 + line.lstrip()[2:]
                    indent = 8
                if step is None:
                    continue
                if indent == 8:
                    m = re.match(r"\s*([\w-]+):\s*(.*)$", line)
                    step["_open"] = None
                    if m:
                        name, value = m.group(1), m.group(2)
                        if name == "run":
                            step["_open"] = "run"
                            step["run"] = "" if value.strip() in ("|", ">", "|-", ">-") else value.strip()
                        elif name in ("name", "uses"):
                            step[name] = _strip_comment(value).strip("\"'")
                elif indent > 8 and step["_open"] == "run":
                    step["run"] += line.strip() + "\n"
    return branches, jobs


def _needed(jobs: dict, job: str) -> set:
    """The jobs `job` waits for, directly or through others."""
    seen, todo = set(), list(jobs[job]["needs"])
    while todo:
        n = todo.pop()
        if n in seen or n not in jobs:
            continue
        seen.add(n)
        todo += jobs[n]["needs"]
    return seen


def publish_workflow_problems(text: str) -> list[str]:
    """Why this publish.yml does not run the version gate before the upload; empty when it does."""
    branches, jobs = _parse_workflow(text)
    out = []
    if branches != ["release/**"]:
        out.append(f"the workflow does not start on a push of the release branches and nothing else (the branches of its push trigger: {branches!r})")
    uploads = [(j, i) for j, d in jobs.items() for i, s in enumerate(d["steps"]) if _UPLOAD_ACTION in s["uses"]]
    gates = [(j, i) for j, d in jobs.items() for i, s in enumerate(d["steps"]) if _GATE_COMMAND in s["run"]]
    if len(uploads) != 1:
        return out + [f"expected exactly one step that uploads to the index ({_UPLOAD_ACTION}), found {len(uploads)}"]
    if not gates:
        return out + [f"no step runs `{_GATE_COMMAND}`"]
    up_job, up_step = uploads[0]
    if not any((j == up_job and i < up_step) or (j != up_job and j in _needed(jobs, up_job)) for j, i in gates):
        out.append(f"no step that runs `{_GATE_COMMAND}` is before the upload: it must be a step of job {up_job!r} before step {up_step + 1}, "
                   f"or in a job that {up_job!r} needs; found it in {sorted(gates)!r}")
    return out


_PUBLISH_OK = """\
on:
  push:
    branches:
      - "release/**"
jobs:
  gate:
    steps:
      - name: version gate
        run: |
          python -m pip install build
          python -m invisible_core.release check --verify-index
  upload:
    needs: [gate]
    steps:
      - uses: pypa/gh-action-pypi-publish@abc # v1
"""


@pytest.mark.skipif(not _PUBLISH.exists(), reason="not a source checkout")
def test_the_publish_workflow_starts_on_a_release_branch_and_runs_the_version_gate_before_the_upload():
    """The state of the repository: a push of a release branch starts publish.yml, the version gate is in front of the upload, and the upload waits for the check of the signed verdict."""
    assert publish_workflow_problems(_PUBLISH.read_text(encoding="utf-8")) == []
    _, jobs = _parse_workflow(_PUBLISH.read_text(encoding="utf-8"))
    assert "upload" in jobs and "gate" in _needed(jobs, "upload"), "the checker did not read the real file: " + repr(sorted(jobs))
    signed = [j for j, d in jobs.items() if any(_VERIFY_ACTION in s["uses"] for s in d["steps"])]
    assert signed and set(signed) <= _needed(jobs, "upload"), "the upload does not wait for the check of the signed verdict: " + repr(signed)


def test_the_checker_of_the_publish_workflow_accepts_the_gate_in_a_job_the_upload_needs_and_in_the_same_job_before_it():
    assert publish_workflow_problems(_PUBLISH_OK) == []
    same_job = """\
on:
  push:
    branches:
      - release/**
jobs:
  publish:
    steps:
      - run: python -m invisible_core.release check --verify-index
      - uses: pypa/gh-action-pypi-publish@abc
"""
    assert publish_workflow_problems(same_job) == []


def test_the_checker_of_the_publish_workflow_catches_a_workflow_without_the_gate():
    without = _PUBLISH_OK.replace("check --verify-index", "check")
    problems = publish_workflow_problems(without)
    assert problems and "no step runs" in problems[0], problems


def test_the_checker_of_the_publish_workflow_catches_the_gate_after_the_upload_in_the_same_job():
    after = """\
on:
  push:
    branches:
      - "release/**"
jobs:
  publish:
    steps:
      - uses: pypa/gh-action-pypi-publish@abc
      - run: python -m invisible_core.release check --verify-index
"""
    problems = publish_workflow_problems(after)
    assert problems and "is before the upload" in problems[0], problems


def test_the_checker_of_the_publish_workflow_catches_a_gate_in_a_job_the_upload_does_not_wait_for():
    unrelated = _PUBLISH_OK.replace("    needs: [gate]\n", "")
    problems = publish_workflow_problems(unrelated)
    assert problems and "is before the upload" in problems[0], problems


def test_the_checker_of_the_publish_workflow_catches_a_workflow_that_does_not_start_on_a_release_branch():
    other = _PUBLISH_OK.replace('      - "release/**"', '      - "**"')
    problems = publish_workflow_problems(other)
    assert problems and "does not start on a push of the release branches" in problems[0], problems


def _workers_of_the_suite(text: str) -> list[str]:
    """How each command of a workflow that runs the whole suite gives the files to the workers: ``-n``, ``--dist`` and ``--max-worker-restart`` with their values, in the order written."""
    commands = [line.split("run:", 1)[-1].strip() for line in map(_strip_comment, text.splitlines())]
    suites = [c for c in commands if re.match(r"(python -m )?pytest( -q| tests/ )", c + " ") and not re.search(r"tests/\w+\.py| -m ", c.split("pytest", 1)[1])]
    return [" ".join(m.group(0) for m in re.finditer(r"(?:-n|--dist|--max-worker-restart) \S+", c)) for c in suites]


def test_the_suite_before_the_upload_runs_on_the_workers_of_a_round():
    """What a round proves is the suite on its workers, and the upload takes the files of that signed round: publish.yml runs no suite of its own (one process gave a red on a version number that was then never published)."""
    workflows = _REPO / ".github" / "workflows"
    rounds = _workers_of_the_suite((workflows / "tests.yml").read_text(encoding="utf-8"))
    # `unit` (the whole suite, and what the row leaves out) and `unit-first` part 6 (what the row leaves out); parts 1-5 run the row by argument file
    assert len(rounds) == 3 and len(set(rounds)) == 1 and rounds[0].startswith("-n 4 --dist loadfile"), rounds
    parts = [line for line in (workflows / "tests.yml").read_text(encoding="utf-8").splitlines() if '"@$RUNNER_TEMP/unit_part.txt"' in line]
    assert len(parts) == 1 and rounds[0] in parts[0], "the parts of the row run on other workers than the suite: %r" % (parts,)
    assert _workers_of_the_suite((workflows / "publish.yml").read_text(encoding="utf-8")) == [], "publish.yml runs a suite of its own: what is uploaded is what the signed round proved"
    assert _workers_of_the_suite("        run: python -m pytest -q\n") == [""], "one process is seen as such"


@pytest.mark.skipif(not (_REPO / "PUBLISHED.json").exists(),
                    reason="not a source checkout")
def test_the_ledger_records_what_actually_shipped():
    """The gate compares against this. An absent or empty one is how a content
    change waves itself through as 'release 1'."""
    import json

    led = json.loads((_REPO / "PUBLISHED.json").read_text(encoding="utf-8"))
    released = led.get("released") or []
    assert released, "the ledger is empty; the gate has no memory to compare against"
    for entry in released:
        assert entry["version"] in entry["wheel_filename"].replace("_", "-") or \
               entry["version"] in entry["wheel_filename"], (
            f"entry {entry['version']} names a wheel from another version: "
            f"{entry['wheel_filename']}")
        assert entry["wheel"]["files"], f"{entry['version']}: no file table"


# ------------------------------------------------------- the clone is armed
