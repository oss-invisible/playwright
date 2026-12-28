"""The dry run of publish.yml walks the whole road of a publication, or a release can still fail on the day for a check nothing had run.

Four releases of these projects stopped on publication day at a check that runs only there, with everything else green. publish.yml is now also called by
publish-dry-run.yml with ``dry_run: true``: the same jobs and the same checks, without the upload, the tag and the release. This file holds the two roads
together. What is only in the real road is a closed list, each entry under one of the three things of ``publish_rehearsal.NOT_REHEARSED``; what the real road
skips or does differently in the dry run is a second closed list, with its reason. A check added to the publication alone is red here.

PyYAML is not a dependency of this package, so the workflows are read by the small block reader below, which understands what they are written in."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

pytestmark = pytest.mark.unit

_REPO = pathlib.Path(__file__).resolve().parents[1]
_WORKFLOWS = _REPO / ".github" / "workflows"
_PUBLISH = _WORKFLOWS / "publish.yml"
_CALL = "./.github/workflows/publish.yml"

sys.path.insert(0, str(_REPO / "scripts"))

# Steps of the jobs that exist only in the real road, each under what it does: the upload and all that records it, the tag, the release.
ONLY_IN_THE_REAL_ROAD = {
    ("upload", "actions/checkout"): ("upload",),
    ("upload", "pypa/gh-action-pypi-publish"): ("upload",),
    ("upload", "record what was published, and commit it back"): ("upload",),
    ("upload", "push the ledger entry"): ("upload",),
    ("on-index", "actions/checkout"): ("upload",),
    ("on-index", "the index serves this version with the sha256 of the signed files"): ("upload",),
    ("on-index", "the simple index lists this version"): ("upload",),
    ("counters", "start the counters of this repository"): ("upload",),
    ("published-set", "actions/checkout"): ("upload",),
    ("published-set", "write the published set, and commit it"): ("upload",),
    ("tag", "tag v<version> and its GitHub release, with the signed files"): ("tag", "release"),
}

# Where a job of both roads reads which road it is on. Nothing else may.
DIFFERENT_IN_THE_DRY_RUN = {
    ("already-published", "the commit that is released (a replay walks the last release again)"): "the dry run can replay the last release",
    ("verify", "open-defects (no known defect is open)"): "a replay reports an open defect and goes on: the list judges a new publication",
    ("verify", "version gate"): "a replay does not ask the index whether the version is free: it is not",
    ("gate", "verify and user-install passed"): "the dry run always asks for the install, whatever the index serves",
}


# The comparison of the two roads cannot see what is taken from both, or what decides when the publication runs: these two are written out.

# The `if` of every job that publishes, whole. A change to when a publication uploads or tags is a change here too.
CONDITIONS_OF_THE_JOBS_THAT_PUBLISH = {
    "upload": "${{ !inputs.dry_run && needs.already-published.outputs.present != 'yes' }}",
    "on-index": "${{ !inputs.dry_run && needs.already-published.outputs.present != 'yes' }}",
    "counters": "${{ !inputs.dry_run && !cancelled() && needs.on-index.result == 'success' }}",
    "published-set": "${{ !inputs.dry_run && needs.already-published.outputs.present != 'yes' && needs.upload.outputs.branch != '' }}",
    "tag": "${{ !inputs.dry_run && !cancelled() && needs.gate.result == 'success' && needs.already-published.outputs.tagged != 'yes' "
           "&& (needs.on-index.result == 'success' || needs.already-published.outputs.present == 'yes') }}",
}

# The steps a publication cannot lose, each with what it must still say.
_VERIFY_VERDICT = "verify (the signed verdict, field by field)"
_SIGNED_FILES = "the sha256 the signed verdict lists, and dist/ holds exactly those files"
_STILL_SIGNED = "the files are still the signed ones"
REQUIRED_ON_BOTH_ROADS = {
    ("verify", "open-defects (no known defect is open)"): ("tools/open_defects.py",),
    ("verify", "engine-published (the release of the engine exists and its seal is the released file)"): ('gh release verify-asset "$TAG"',),
    ("verify", "version gate"): ("python -m invisible_core.release check --verify-index",),
    ("verify", "Find the signed run of this tree"): ('-q .tree.sha)" = "$TREE"',),
    ("verify", _VERIFY_VERDICT): ("oss-invisible/core/.github/actions/verify-verdict@", "tree: ${{ steps.signed.outputs.tree }}",
                                  "seal: ${{ runner.temp }}/engine/seal.json", "engine-tag: ${{ env.ENGINE_TAG }}", "dist/*.whl", "dist/*.tar.gz"),
    ("verify", _SIGNED_FILES): ('built_wheel.py" signed "$PREDICATE" dist', "PREDICATE: ${{ steps.verdict.outputs.predicate }}"),
    ("verify", "twine check"): ("twine check dist/*",),
    ("verify", _STILL_SIGNED): ('built_wheel.py" check dist "$DIGESTS"', "DIGESTS: ${{ steps.files.outputs.digests }}"),
    ("gate", "verify and user-install passed"): ('"$VERIFY" != success', '"$INSTALL" != success'),
}

# What installs a package. The publication installs through scripts/release_lock.py alone, from the lock with hashes.
_INSTALLS = re.compile(r"\b(?:pip3?\s+(?:install|download)|uv\s+(?:pip|tool)|pipx\s|uvx\s|npm\s+(?:i|ci|install)\b)")
_BY_THE_LOCK = "release_lock.py"


# ----------------------------------------------------------------------------------------------- reading a workflow


def _uncomment(line: str) -> str:
    """The line without a trailing comment, when the `#` is outside quotes."""
    quote = ""
    for i, ch in enumerate(line):
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'" and (i == 0 or line[i - 1] in " :[{,"):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] == " "):
            return line[:i].rstrip()
    return line.rstrip()


def read_workflow(text: str) -> dict:
    """The workflow as nested dicts, lists and strings. Block scalars are kept whole; flow lists and `{}` stay as their text."""
    lines = text.replace("\r\n", "\n").split("\n")
    pos = 0

    def indent_of(line: str) -> int:
        return len(line) - len(line.lstrip(" "))

    def peek() -> tuple[int, str] | None:
        nonlocal pos
        while pos < len(lines):
            if lines[pos].strip() and not lines[pos].lstrip().startswith("#"):
                return indent_of(lines[pos]), _uncomment(lines[pos]).strip()
            pos += 1
        return None

    def scalar(rest: str, indent: int) -> str:
        nonlocal pos
        if rest[:1] in "|>":
            block = []
            while pos < len(lines) and (not lines[pos].strip() or indent_of(lines[pos]) > indent):
                block.append(lines[pos])
                pos += 1
            inner = min((indent_of(b) for b in block if b.strip()), default=0)
            body = [b[inner:] for b in block]
            return ("\n" if rest[0] == "|" else " ").join(body).strip()
        if len(rest) >= 2 and rest[0] == rest[-1] and rest[0] in "\"'":
            return rest[1:-1]
        return rest

    def node(indent: int):
        nonlocal pos
        item = peek()
        if item is None:
            return ""
        is_list = item[1] == "-" or item[1].startswith("- ")
        result: list | dict = [] if is_list else {}
        while True:
            item = peek()
            if item is None or item[0] < indent:
                return result
            own, content = item
            if is_list:
                if own != indent or not (content == "-" or content.startswith("- ")):
                    return result
                value = content[1:].strip()
                if re.match(r"^[\w.-]+:(\s|$)", value):
                    lines[pos] = " " * (indent + 2) + lines[pos].lstrip()[2:]
                    result.append(node(indent + 2))
                else:
                    pos += 1
                    result.append(scalar(value, own))
                continue
            key, _, rest = content.partition(":")
            key, rest = key.strip().strip("\"'"), rest.strip()
            pos += 1
            if rest:
                result[key] = scalar(rest, own)
                continue
            child = peek()
            if child and (child[0] > own or (child[0] == own and child[1].startswith("- "))):
                result[key] = node(child[0])
            else:
                result[key] = ""

    return node(0)


def label(step: dict) -> str:
    """How a step is named in the two lists above: its name, else its action without the version, else the first line of its script."""
    if step.get("name"):
        return step["name"]
    if step.get("uses"):
        return step["uses"].split("@")[0]
    return step.get("run", "").split("\n")[0]


# ----------------------------------------------------------------------------------------------- which road a job is on

_TOKEN = re.compile(r"\s*(&&|\|\||!(?!=)|cancelled\(\)|always\(\)|\(|\)|(?:!=|[^&|()!])+)")


def evaluate(condition: str, dry_run: bool):
    """True, False or None (it depends on the state of the world) for a job `if` on the green path: nothing cancelled, every needed job successful."""
    text = condition.strip()
    if text.startswith("${{"):
        text = text[3:-2].strip()
    if not text:
        return True
    tokens = [t.strip() for t in _TOKEN.findall(text) if t.strip()]
    pos = 0

    def atom():
        nonlocal pos
        token = tokens[pos]
        pos += 1
        if token == "!":
            value = atom()
            return None if value is None else not value
        if token == "(":
            value = either()
            pos += 1
            return value
        if token == "inputs.dry_run":
            return dry_run
        if token == "cancelled()":
            return False
        if token == "always()" or re.fullmatch(r"needs\.[\w-]+\.result == 'success'", token):
            return True
        return None

    def both():
        nonlocal pos
        values = [atom()]
        while pos < len(tokens) and tokens[pos] == "&&":
            pos += 1
            values.append(atom())
        return False if False in values else (None if None in values else True)

    def either():
        nonlocal pos
        values = [both()]
        while pos < len(tokens) and tokens[pos] == "||":
            pos += 1
            values.append(both())
        return True if True in values else (None if None in values else False)

    return either()


# The road a step reads: the inputs of the call, or the event that started the run.
_READS_THE_ROAD = re.compile(r"\binputs\.|github\.event_name|GITHUB_EVENT_NAME|github\.ref\b|GITHUB_REF\b")
_WRITES = re.compile(r"\bsecrets\.")


def dry_run_problems(text: str) -> list[str]:
    """Why the dry run of this publish.yml does not walk the road of the publication; empty when it does."""
    workflow = read_workflow(text)
    call = (workflow.get("on") or {}).get("workflow_call")
    if not isinstance(call, dict) or (call.get("inputs") or {}).get("dry_run", {}).get("default") != "true":
        return ["publish.yml is not callable as a dry run: `on.workflow_call.inputs.dry_run` with `default: true` is missing"]
    out = []
    jobs = workflow["jobs"]
    both, real = {}, {}
    for name, job in jobs.items():
        in_dry, in_real = evaluate(job.get("if", ""), True), evaluate(job.get("if", ""), False)
        if in_dry is None:
            out.append(f"job {name!r}: whether it runs in the dry run depends on the index or on an earlier answer; say `inputs.dry_run` in its `if`")
        elif in_dry is False:
            real[name] = job
        elif in_real is not False:
            both[name] = job
        permissions = job.get("permissions") or {}
        may_write = (not isinstance(permissions, dict) or "write" in permissions.values() or "environment" in job or "secrets" in job
                     or any(_WRITES.search(str(s)) for s in job.get("steps", [])))
        if may_write and in_dry is not False:
            out.append(f"job {name!r} can write or holds a secret, and it runs in the dry run")
    if "write" in str(workflow.get("permissions", "")) or _READS_THE_ROAD.search(str(workflow.get("env", ""))):
        out.append("the workflow-wide `permissions` or `env` differ between the two roads or can write")

    shared_steps = [s for job in both.values() for s in job.get("steps", [])]
    # A step of the dry run proves a step of the real road only when it is the same action or script with the same inputs and no condition of its own.
    proven = [(s.get("uses"), s.get("with"), s.get("run")) for j, job in jobs.items() if evaluate(job.get("if", ""), True) is True
              for s in job.get("steps", []) if s.get("if", "") in ("", "needs.verify.result == 'success'")]

    seen_real: dict = {}
    for name, job in real.items():
        if "uses" in job:
            out.append(f"job {name!r} calls a workflow and runs only in the real road")
        for step in job.get("steps", []):
            key = (name, label(step))
            if key in ONLY_IN_THE_REAL_ROAD:
                seen_real[key] = seen_real.get(key, 0) + 1
            elif (step.get("uses"), step.get("with"), step.get("run")) not in proven:
                out.append(f"step {key[1]!r} of job {name!r} runs only on the day of the publication: run it in the dry run too")
    out += [f"ONLY_IN_THE_REAL_ROAD names {key!r}, which is not a step of a real-only job" for key in ONLY_IN_THE_REAL_ROAD if key not in seen_real]
    out += [f"step {key[1]!r} of job {key[0]!r} is there {times} times: the closed list admits it once" for key, times in seen_real.items() if times > 1]
    for name, condition in CONDITIONS_OF_THE_JOBS_THAT_PUBLISH.items():
        if " ".join(str(jobs.get(name, {}).get("if", "")).split()) != condition:
            out.append(f"the `if` of job {name!r} is not the one written here: it decides when the publication does it")
    for (job, step_name), said in REQUIRED_ON_BOTH_ROADS.items():
        found = [s for s in both.get(job, {}).get("steps", []) if label(s) == step_name]
        if len(found) != 1:
            out.append(f"the step {step_name!r} of job {job!r} is required on both roads and is there {len(found)} times")
            continue
        text_of_step = "\n".join([str(found[0].get("uses", "")), str(found[0].get("run", ""))]
                                 + [f"{k}: {v}" for part in ("with", "env") for k, v in (found[0].get(part) or {}).items()])
        out += [f"the step {step_name!r} of job {job!r} no longer says {words!r}" for words in said if words not in text_of_step]
    install = both.get("user-install", {})
    if install.get("uses") != "./.github/workflows/user-install.yml" or (install.get("with") or {}).get("digests") != "${{ needs.verify.outputs.digests }}":
        out.append("job 'user-install' is required on both roads, installing the files of the digests of verify")

    seen_different = set()
    for name, job in both.items():
        rest = {k: v for k, v in job.items() if k not in ("if", "steps", "needs")}
        if _READS_THE_ROAD.search(str(rest)):
            out.append(f"job {name!r} reads which road it is on outside its `if` and its steps")
        if "continue-on-error" in job:
            out.append(f"job {name!r} has continue-on-error")
        for step in job.get("steps", []):
            key = (name, label(step))
            if "if" in step or "continue-on-error" in step:
                out.append(f"step {key[1]!r} of job {name!r} can be skipped or can fail unnoticed")
            if _READS_THE_ROAD.search(str(step)):
                if key in DIFFERENT_IN_THE_DRY_RUN:
                    seen_different.add(key)
                else:
                    out.append(f"step {key[1]!r} of job {name!r} reads which road it is on: a check that differs in the dry run proves nothing")
    assert shared_steps, "no job is on both roads: the reader did not read the file"
    out += [f"DIFFERENT_IN_THE_DRY_RUN names {key!r}, which does not read the road" for key in DIFFERENT_IN_THE_DRY_RUN if key not in seen_different]
    return out


def caller_problems(publish: str, callers: dict[str, str]) -> list[str]:
    """Why the workflows that call publish.yml are not a dry run that starts on a pull request."""
    wanted: dict[str, str] = {}
    for job in read_workflow(publish)["jobs"].values():
        for scope, level in (job.get("permissions") or {}).items():
            wanted[scope] = "write" if "write" in (level, wanted.get(scope)) else level
    out, on_pull_request = [], []
    for file, text in callers.items():
        workflow = read_workflow(text)
        for name, job in workflow["jobs"].items():
            if job.get("uses") != _CALL:
                continue
            if (job.get("with") or {}).get("dry_run") != "true":
                out.append(f"{file}: job {name!r} calls publish.yml without `dry_run: true`")
            if "secrets" in job:
                out.append(f"{file}: job {name!r} passes secrets to publish.yml")
            # GitHub checks the permissions of EVERY job of the called file before it starts, the skipped ones too: one short and the run never starts.
            granted = job.get("permissions") or {}
            short = sorted(s for s, level in wanted.items() if granted.get(s) != "write" and granted.get(s) != level)
            if short:
                out.append(f"{file}: job {name!r} does not grant {short}, so the run would not start (startup_failure)")
            if "pull_request" in workflow["on"]:
                on_pull_request.append(file)
    if not on_pull_request:
        out.append("no workflow that starts on a pull request calls publish.yml as a dry run")
    return out


def _callers() -> dict[str, str]:
    found = {}
    for path in sorted(_WORKFLOWS.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        if _CALL in text:
            found[path.name] = text
    return found


# ----------------------------------------------------------------------------------------------- the repository


def test_every_step_of_the_publication_is_in_the_dry_run_or_in_the_closed_list():
    assert dry_run_problems(_PUBLISH.read_text(encoding="utf-8")) == []


def test_the_dry_run_is_started_by_a_pull_request_and_granted_what_the_called_file_declares():
    assert caller_problems(_PUBLISH.read_text(encoding="utf-8"), _callers()) == []


def test_what_is_not_rehearsed_is_three_things_each_with_its_reason():
    from publish_rehearsal import NOT_REHEARSED

    assert set(NOT_REHEARSED) == {"upload", "tag", "release"}
    assert all(reason.strip() and usual.strip() for reason, usual in NOT_REHEARSED.values())
    assert {k for keys in ONLY_IN_THE_REAL_ROAD.values() for k in keys} <= set(NOT_REHEARSED)


# ----------------------------------------------------------------------------------------------- the red cases


def _changed(old: str, new: str) -> str:
    text = _PUBLISH.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text.count(old) == 1, f"the anchor of this red case is not in publish.yml exactly once: {old!r}"
    return text.replace(old, new)


def test_a_check_added_to_the_upload_alone_is_red():
    text = _changed("      - uses: pypa/gh-action-pypi-publish@", "      - name: a new check\n        run: python scripts/new_check.py\n"
                    "      - uses: pypa/gh-action-pypi-publish@")
    assert dry_run_problems(text) == ["step 'a new check' of job 'upload' runs only on the day of the publication: run it in the dry run too"]


def test_a_new_job_that_only_the_publication_runs_is_red():
    text = _changed("\n  upload:\n", "\n  last-look:\n    needs: verify\n    if: ${{ !inputs.dry_run }}\n    runs-on: ubuntu-latest\n    steps:\n"
                    "      - name: one more look\n        run: python scripts/new_check.py\n\n  upload:\n")
    assert dry_run_problems(text) == ["step 'one more look' of job 'last-look' runs only on the day of the publication: run it in the dry run too"]


def test_a_job_that_forgets_the_dry_run_is_red():
    text = _changed("\n  upload:\n", "\n  last-look:\n    needs: verify\n    if: needs.already-published.outputs.present != 'yes'\n"
                    "    runs-on: ubuntu-latest\n    steps:\n      - run: python scripts/new_check.py\n\n  upload:\n")
    assert dry_run_problems(text) == [
        "job 'last-look': whether it runs in the dry run depends on the index or on an earlier answer; say `inputs.dry_run` in its `if`"]


@pytest.mark.parametrize("added, problem", [
    ("        if: ${{ !inputs.dry_run }}\n", "can be skipped"),
    ("        continue-on-error: true\n", "can be skipped"),
    ("        env:\n          DRY: ${{ inputs.dry_run }}\n", "reads which road it is on"),
])
def test_a_check_that_is_weaker_in_the_dry_run_is_red(added, problem):
    text = _changed("      - name: twine check\n", "      - name: twine check\n" + added)
    found = dry_run_problems(text)
    assert any(problem in f and "twine check" in f for f in found), found


def test_a_job_that_can_write_may_not_run_in_the_dry_run():
    text = _changed("      attestations: read\n    env:", "      attestations: read\n      contents: write\n    env:")
    assert "job 'verify' can write or holds a secret, and it runs in the dry run" in dry_run_problems(text)


def test_a_caller_that_grants_less_than_the_called_file_declares_is_red():
    publish = _PUBLISH.read_text(encoding="utf-8")
    callers = {name: text.replace("      id-token: write\n", "") for name, text in _callers().items()}
    assert any("startup_failure" in p for p in caller_problems(publish, callers))


def test_a_caller_without_dry_run_is_red():
    publish = _PUBLISH.read_text(encoding="utf-8")
    callers = {name: text.replace("dry_run: true", "dry_run: false") for name, text in _callers().items()}
    assert any("without `dry_run: true`" in p for p in caller_problems(publish, callers))


@pytest.mark.parametrize("condition, dry, real", [
    ("", True, True),
    ("${{ !inputs.dry_run && needs.already-published.outputs.present != 'yes' }}", False, None),
    ("inputs.dry_run || needs.already-published.outputs.present != 'yes'", True, None),
    ("${{ !cancelled() && (inputs.dry_run || needs.a.outputs.x != 'yes') }}", True, None),
    ("${{ inputs.dry_run && !cancelled() && needs.already-published.result == 'success' }}", True, False),
    ("${{ !inputs.dry_run && needs.x.outputs.y == 'a' || needs.z.outputs.w == 'b' }}", None, None),
])
def test_the_reader_of_a_job_condition(condition, dry, real):
    assert (evaluate(condition, True), evaluate(condition, False)) == (dry, real)


def _bash():
    if os.name == "nt":  # never the bash.exe of the Windows subsystem for Linux that sits in System32: the one of Git for Windows is on every runner
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), "C:/Program Files"):
            candidate = pathlib.Path(base or "C:/Program Files") / "Git" / "bin" / "bash.exe"
            if candidate.is_file():
                return str(candidate)
    found = shutil.which("bash")
    assert found, "no bash on this machine, and every runner of the rounds has one"
    return found


def test_a_replay_waits_for_the_version_it_walks(tmp_path):
    # The rehearse job checks out the tree of the pull request, which may declare a version that is not out: a wait on the version of that tree
    # never ends. What is waited for is the version the road was called on.
    steps = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["rehearse"]["steps"]
    (step,) = [s for s in steps if label(s) == "the index serves the signed files (a version already out)"]
    (tmp_path / "step.sh").write_text(step["run"], encoding="utf-8", newline="\n")
    (tmp_path / "stub.sh").write_text('python() { echo "asked: $*"; }\n', encoding="utf-8", newline="\n")
    env = dict(os.environ, BASH_ENV=(tmp_path / "stub.sh").as_posix(), VERSION="79.67.0", DIGESTS="{}")
    ran = subprocess.run([_bash(), "step.sh"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    (waited,) = [line.split() for line in ran.stdout.splitlines() if "ci_index_wait.py" in line]
    assert waited[2:] == ["invisible-playwright==79.67.0"], waited


def test_no_input_chooses_the_code_the_road_checks_out():
    # publish.yml runs what it checks out, and by hand it runs in the context of the default branch: a ref taken from a caller would be any code at
    # all, with the cache of that branch open to it. What a dry run may walk besides its own commit is decided here, inside the file.
    jobs = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]
    chosen = [(name, step["with"]["ref"]) for name, job in jobs.items() for step in job.get("steps", [])
              if str(step.get("uses", "")).startswith("actions/checkout@") and "inputs." in str((step.get("with") or {}).get("ref", ""))]
    assert chosen == []


@pytest.mark.parametrize("replay, walked", [("", "main"), ("false", "main"), ("true", "v79.10.0")])
def test_a_replay_walks_the_last_release(tmp_path, replay, walked):
    steps = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["already-published"]["steps"]
    (step,) = [s for s in steps if label(s) == "the commit that is released (a replay walks the last release again)"]
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args):
        base = ["git", "-c", "user.name=test", "-c", "user.email=test@users.noreply.github.com", "-c", "commit.gpgsign=false",
                "-c", "tag.gpgsign=false", "-c", "core.hooksPath=no-hooks"]
        return subprocess.run(base + list(args), cwd=repo, env=env, capture_output=True, text=True, check=True, timeout=60).stdout.strip()

    git("init", "-q", "-b", "main")
    commits = {}
    for name in ("v79.9.0", "v79.10.0", "main"):
        git("commit", "-q", "--allow-empty", "-m", name)
        commits[name] = git("rev-parse", "HEAD")
        if name != "main":
            git("tag", name)
    (tmp_path / "step.sh").write_text(step["run"], encoding="utf-8", newline="\n")
    (tmp_path / "stub.sh").write_text('python3() { echo "walked $(git rev-parse HEAD)"; }\n', encoding="utf-8", newline="\n")
    ran = subprocess.run([_bash(), (tmp_path / "step.sh").as_posix()], cwd=repo, env=dict(env, BASH_ENV=(tmp_path / "stub.sh").as_posix(), REPLAY=replay),
                         capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert f"walked {commits[walked]}" in ran.stdout, ran.stdout


# What GitHub gives the step: `inputs` is empty on a push and on a dispatch, so REPLAY is empty there.
@pytest.mark.parametrize("replay, judge, passes", [
    ("", 1, False), ("false", 1, False), ("true", 1, True), ("", 0, True), ("true", 0, True),
])
def test_an_open_defect_stops_every_road_but_a_replay(tmp_path, replay, judge, passes):
    steps = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["verify"]["steps"]
    (step,) = [s for s in steps if label(s) == "open-defects (no known defect is open)"]
    (tmp_path / "step.sh").write_text(step["run"], encoding="utf-8", newline="\n")
    (tmp_path / "judge.sh").write_text(f"python() {{ echo judged; return {judge}; }}\n", encoding="utf-8", newline="\n")
    env = dict(os.environ, BASH_ENV=(tmp_path / "judge.sh").as_posix(), REPLAY=replay, VERSION="79.67.0")
    ran = subprocess.run([_bash(), "step.sh"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert "judged" in ran.stdout, ran.stderr
    assert (ran.returncode == 0) is passes, ran.stdout + ran.stderr
    assert ("would be refused today" in ran.stdout) is (replay == "true" and judge == 1)


# ----------------------------------------------------------------------------------------------- what leaves both roads alike, or changes when


def test_every_job_of_the_closed_list_has_its_condition_written():
    assert set(CONDITIONS_OF_THE_JOBS_THAT_PUBLISH) == {job for job, _ in ONLY_IN_THE_REAL_ROAD}


@pytest.mark.parametrize("added", [
    "      - name: push the ledger entry\n        run: python scripts/new_check.py\n",
    "      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4 (v4.4.0)\n        with:\n          ref: main\n",
])
def test_a_second_step_under_a_name_of_the_closed_list_is_red(added):
    text = _changed("      - uses: pypa/gh-action-pypi-publish@", added + "      - uses: pypa/gh-action-pypi-publish@")
    found = dry_run_problems(text)
    assert len(found) == 1 and "is there 2 times" in found[0] and "'upload'" in found[0], found


def test_a_check_taken_from_both_roads_is_red():
    text = _changed("      - name: twine check\n        run: twine check dist/*\n", "")
    assert dry_run_problems(text) == ["the step 'twine check' of job 'verify' is required on both roads and is there 0 times"]


@pytest.mark.parametrize("old, new, said", [
    ("run: twine check dist/*\n", "run: echo checked\n", "no longer says 'twine check dist/*'"),
    ("          tree: ${{ steps.signed.outputs.tree }}\n", "", "no longer says 'tree: ${{ steps.signed.outputs.tree }}'"),
])
def test_a_required_step_that_is_emptied_is_red(old, new, said):
    found = dry_run_problems(_changed(old, new))
    assert any(said in f for f in found), found


def test_a_changed_condition_of_the_upload_is_red():
    text = _changed("    needs: [already-published, verify, gate]\n    if: ${{ !inputs.dry_run && needs.already-published.outputs.present != 'yes' }}\n",
                    "    needs: [already-published, verify, gate]\n    if: ${{ !inputs.dry_run }}\n")
    assert dry_run_problems(text) == ["the `if` of job 'upload' is not the one written here: it decides when the publication does it"]


# ----------------------------------------------------------------------------------------------- what is installed, and when the digests are fixed


def unlocked_installs(text: str) -> list[str]:
    jobs = read_workflow(text)["jobs"]
    return [f"step {label(step)!r} of job {name!r} installs outside the lock" for name, job in jobs.items() for step in job.get("steps", [])
            if _INSTALLS.search(str(step.get("run", "")))]


def digest_problems(text: str) -> list[str]:
    """Why the digests the later jobs compare with could be those of files something installed has rewritten."""
    verify = read_workflow(text)["jobs"]["verify"]
    steps = verify["steps"]
    if (verify.get("outputs") or {}).get("digests") != "${{ steps.files.outputs.digests }}":
        return ["the digests of verify are not those the signed verdict lists"]
    where = {step.get("id"): at for at, step in enumerate(steps) if step.get("id")}
    if "files" not in where or "verdict" not in where or not where["verdict"] < where["files"]:
        return ["the signed files are not read after the verification of the signature"]
    installs = [at for at, step in enumerate(steps) if _INSTALLS.search(str(step.get("run", ""))) or _BY_THE_LOCK in str(step.get("run", ""))]
    if installs and min(installs) < where["files"]:
        return ["something is installed before the digests are fixed"]
    return []


def test_the_publication_installs_only_from_the_lock():
    assert unlocked_installs(_PUBLISH.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("install", ["python -m pip install twine", "pip download build", "uvx twine check dist/*"])
def test_an_install_outside_the_lock_is_red(install):
    found = unlocked_installs(_changed("run: twine check dist/*\n", f"run: {install}\n"))
    assert found == ["step 'twine check' of job 'verify' installs outside the lock"]


def test_the_digests_are_fixed_before_anything_is_installed():
    assert digest_problems(_PUBLISH.read_text(encoding="utf-8")) == []


def test_an_install_before_the_digests_are_fixed_is_red():
    text = _changed("      - name: Find the signed run of this tree\n",
                    "      - name: an early tool\n        run: python \"$RUNNER_TEMP/road/scripts/release_lock.py\" install\n"
                    "      - name: Find the signed run of this tree\n")
    assert digest_problems(text) == ["something is installed before the digests are fixed"]


def test_a_dist_rewritten_between_the_verification_and_the_upload_stops_the_publication(tmp_path):
    steps = {label(s): s for s in read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["verify"]["steps"]}
    road = tmp_path / "road" / "scripts"
    road.mkdir(parents=True)
    shutil.copy(_REPO / "scripts" / "built_wheel.py", road)
    dist = tmp_path / "dist"
    dist.mkdir()
    files = {}
    for name in ("invisible_playwright-79.70.0-py3-none-any.whl", "invisible_playwright-79.70.0.tar.gz"):
        (dist / name).write_bytes(name.encode())
        files[name] = hashlib.sha256(name.encode()).hexdigest()
    (tmp_path / "predicate.json").write_text(json.dumps({"package": {"files": files}}), encoding="utf-8")
    (tmp_path / "stub.sh").write_text(f'python() {{ "{pathlib.Path(sys.executable).as_posix()}" "$@"; }}\n', encoding="utf-8", newline="\n")

    def run(step_name, **env):
        (tmp_path / "step.sh").write_text(steps[step_name]["run"], encoding="utf-8", newline="\n")
        out = tmp_path / "output.txt"
        out.write_text("", encoding="utf-8")
        env = dict(os.environ, BASH_ENV=(tmp_path / "stub.sh").as_posix(), RUNNER_TEMP=tmp_path.as_posix(), GITHUB_OUTPUT=out.as_posix(), **env)
        ran = subprocess.run([_bash(), "step.sh"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
        return ran, out.read_text(encoding="utf-8")

    ran, output = run(_SIGNED_FILES, PREDICATE=(tmp_path / "predicate.json").as_posix())
    assert ran.returncode == 0, ran.stdout + ran.stderr
    digests = output.strip().removeprefix("digests=")
    assert json.loads(digests) == files
    ran, _ = run(_STILL_SIGNED, DIGESTS=digests)
    assert ran.returncode == 0, ran.stdout + ran.stderr

    (dist / "invisible_playwright-79.70.0.tar.gz").write_bytes(b"rewritten by a tool")
    ran, _ = run(_STILL_SIGNED, DIGESTS=digests)
    assert ran.returncode != 0 and "not what was built" in ran.stdout, ran.stdout + ran.stderr
    ran, output = run(_SIGNED_FILES, PREDICATE=(tmp_path / "predicate.json").as_posix())
    assert ran.returncode != 0 and "digests=" not in output, ran.stdout + ran.stderr


def test_every_job_that_takes_the_files_compares_them_with_the_digests_of_verify():
    jobs = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]
    for name, job in jobs.items():
        for step in job.get("steps", []):
            uses = str(step.get("uses", ""))
            assert not uses.startswith("actions/download-artifact@") or name == "verify", f"{name} takes the files without their sha256"
            if uses == "./.github/actions/built-wheel":
                assert step["with"]["digests"] == "${{ needs.verify.outputs.digests }}", name
    upload = [str(s.get("uses", "")).split("@")[0] for s in jobs["upload"]["steps"]]
    assert upload.index("./.github/actions/built-wheel") == upload.index("pypa/gh-action-pypi-publish") - 1


# ----------------------------------------------------------------------------------------------- the pull request that changes the road walks it


_A_FILE_OF_THE_ROAD = re.compile(r"(?:^|[\s\"'=<(]|road/|linux-deps-pin/)((?:scripts|ci/py-lock|tests)/[\w.-]+\.(?:py|txt|sh))")


def files_of_the_road() -> set[str]:
    """The files of this repository a publication runs: the workflows and actions reached from publish.yml, and the files they name."""
    todo, seen = [".github/workflows/publish.yml"], set()
    while todo:
        path = todo.pop()
        if path in seen or not (_REPO / path).is_file():
            continue
        seen.add(path)
        text = (_REPO / path).read_text(encoding="utf-8")
        if path.endswith(".yml"):
            code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
            for used in re.findall(r"uses:\s+\./(\S+)", code):
                todo.append(used if used.endswith(".yml") else used + "/action.yml")
            todo += _A_FILE_OF_THE_ROAD.findall(code)
        elif path.startswith("scripts/") and path.endswith(".py"):
            todo += [f"scripts/{module}.py" for module in re.findall(r"^\s*(?:import|from)\s+(\w+)", text, re.M)]
    if "scripts/release_lock.py" in seen:
        seen.add("ci/py-lock/release.txt")
    return seen


def uncovered(paths: list[str], files: set[str]) -> list[str]:
    return sorted(f for f in files if not any(f.startswith(p[:-2]) if p.endswith("/**") else f == p for p in paths))


def _paths_of_the_dry_run() -> list[str]:
    return read_workflow((_WORKFLOWS / "publish-dry-run.yml").read_text(encoding="utf-8"))["on"]["pull_request"]["paths"]


def test_a_change_of_any_file_of_the_road_starts_the_dry_run():
    files = files_of_the_road()
    assert {".github/workflows/linux-deps.yml", ".github/actions/built-wheel/action.yml", ".github/actions/line-engine/action.yml",
            "scripts/built_wheel.py", "scripts/release_lock.py", "ci/py-lock/release.txt"} <= files, files
    assert uncovered(_paths_of_the_dry_run(), files) == []


@pytest.mark.parametrize("dropped, missed", [
    (".github/actions/**", ".github/actions/built-wheel/action.yml"),
    (".github/workflows/linux-deps.yml", ".github/workflows/linux-deps.yml"),
])
def test_a_file_of_the_road_outside_the_paths_is_red(dropped, missed):
    paths = _paths_of_the_dry_run()
    assert dropped in paths
    assert missed in uncovered([p for p in paths if p != dropped], files_of_the_road())
