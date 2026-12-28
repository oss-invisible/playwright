"""The dry run of publish.yml walks the whole road of a publication, or a release can still fail on the day for a check nothing had run.

On an engine line that has not gone out yet (a candidate) the same road is walked with the engine of the train. What only the day of the release brings
is then waited for instead of judged, and only the four things of ``publish_rehearsal.WAITS``; the publication itself stays what it was.

Four releases of these projects stopped on publication day at a check that runs only there, with everything else green. publish.yml is now also called by
publish-dry-run.yml with ``dry_run: true``: the same jobs and the same checks, without the upload, the tag and the release. This file holds the two roads
together. What is only in the real road is a closed list, each entry under one of the three things of ``publish_rehearsal.NOT_REHEARSED``; what the real road
skips or does differently in the dry run is a second closed list, with its reason. A check added to the publication alone is red here.

The road reads the engine, which is private, and the install of it drives a browser that tracks. The dry run therefore holds two keys, by name and no
other, and a caller hands them only to code of this repository: on a pull request from a fork the steps that read the engine are skipped, they say
so, and the run does not end in the job that says the road was whole.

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
    ("published-set", "the branch that took the ledger entry"): ("upload",),
    ("published-set", "write the published set, and commit it"): ("upload",),
    ("tag", "tag v<version> and its GitHub release, with the signed files"): ("tag", "release"),
}

# Where a job of both roads reads which road it is on. Nothing else may.
DIFFERENT_IN_THE_DRY_RUN = {
    ("already-published", "the commit that is released (a replay walks the last release again)"): "the dry run can replay the last release",
    ("verify", "the tree of the commit the road named"): "a replay moves the tree to the last release",
    ("verify", "open-defects (no known defect is open)"): "a replay reports an open defect and goes on: the list judges a new publication",
    ("verify", "version gate"): "a replay does not ask the index whether the version is free: it is not",
    ("verify", "engine-published (the release of the engine exists and its seal is the released file)"):
        "a candidate takes the seal of its train while the engine is not public",
    ("verify", "the pinned invisible-core is ON THE INDEX"): "a candidate takes the core of its line while the index does not have it",
    ("gate", "verify and user-install passed"): "the dry run always asks for the install, whatever the index serves",
}


# What says that this is a candidate: a dry run, of its own commit, on an engine line. Never true in a publication.
CANDIDATE = "${{ inputs.dry_run && !inputs.replay && startsWith(github.ref, 'refs/heads/engine/firefox-') }}"
# The steps a candidate alone runs, each with its whole condition. Everything else runs on both roads without one.
ONLY_ON_A_CANDIDATE = {
    ("verify", "the seal and the core wheel of the train (a candidate)"): "env.CANDIDATE == 'true' && hashFiles('ci/engine-candidate.json') != ''",
}


# Code somebody with write permission put in this repository: a push, a run by hand, a round of a merge queue, a pull request from one of its branches.
TRUSTED = ("github.event_name == 'push' || github.event_name == 'workflow_dispatch' || github.event_name == 'merge_group' || "
           "(github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository)")
# The steps of the read of the engine, each with its whole condition: on both roads they run for trusted code, and a fork is told what was skipped.
ONLY_FOR_TRUSTED_CODE = {
    ("verify", "the steps that read the engine are skipped on a pull request from a fork"): f"!({TRUSTED})",
    ("verify", "the action that reads the engine, where the walked tree has none"): TRUSTED,
    ("verify", "The token of the engine's repository"): TRUSTED,
    ("verify", "The defect list of the series"): TRUSTED,
    ("verify", "open-defects (no known defect is open)"): TRUSTED,
}
# The two keys the dry run holds: the one the engine is read with, and the laboratory's, which user-install.yml hands to the browser it opens.
KEYS_OF_THE_DRY_RUN = {key: f"${{{{ secrets.{key} }}}}" for key in ("ENGINE_READ_APP_KEY", "TRACKING_LAB_KEY")}
# What a caller of publish.yml hands it: the engine's key only for trusted code, an empty one to a pull request from a fork. The laboratory's is
# written as every job that opens the engine writes it (test_lab_key_in_workflows.py): GitHub hands a fork's pull request no secret.
KEYS_HANDED_BY_A_CALLER = {
    "ENGINE_READ_APP_KEY": f"${{{{ ({TRUSTED}) && secrets.ENGINE_READ_APP_KEY || '' }}}}",
    "TRACKING_LAB_KEY": KEYS_OF_THE_DRY_RUN["TRACKING_LAB_KEY"],
}
# The one step of a job of the dry run that may name a secret itself.
SECRETS_READ_IN_A_STEP = {("verify", "The token of the engine's repository"): ["secrets.ENGINE_READ_APP_KEY"]}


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
_READS_THE_ROAD = re.compile(r"\binputs\.|github\.event_name|GITHUB_EVENT_NAME|github\.ref\b|GITHUB_REF\b|\bCANDIDATE\b")
_SECRET = re.compile(r"\bsecrets\.\w+")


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
        may_write = (not isinstance(permissions, dict) or "write" in permissions.values() or "environment" in job
                     or job.get("secrets") not in (None, KEYS_OF_THE_DRY_RUN if name == "user-install" else None)
                     or any(_SECRET.findall(str(s)) not in ([], SECRETS_READ_IN_A_STEP.get((name, label(s)), [])) for s in job.get("steps", [])))
        if may_write and in_dry is not False:
            out.append(f"job {name!r} can write or holds a secret, and it runs in the dry run")
    env = dict(workflow.get("env") or {})
    if env.get("CANDIDATE") == CANDIDATE:
        del env["CANDIDATE"]
    if "write" in str(workflow.get("permissions", "")) or _READS_THE_ROAD.search(str(env)):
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
    if install.get("secrets") != KEYS_OF_THE_DRY_RUN:
        out.append("job 'user-install' is not handed exactly the two keys of the dry run, by name")

    seen_different, seen_candidate, seen_trusted = set(), [], []
    for name, job in both.items():
        rest = {k: v for k, v in job.items() if k not in ("if", "steps", "needs")}
        if _READS_THE_ROAD.search(str(rest)):
            out.append(f"job {name!r} reads which road it is on outside its `if` and its steps")
        if "continue-on-error" in job:
            out.append(f"job {name!r} has continue-on-error")
        for step in job.get("steps", []):
            key = (name, label(step))
            if key in ONLY_ON_A_CANDIDATE and step.get("if") == ONLY_ON_A_CANDIDATE[key] and "continue-on-error" not in step:
                seen_candidate.append(key)
                continue
            if key in ONLY_FOR_TRUSTED_CODE and step.get("if") == ONLY_FOR_TRUSTED_CODE[key] and "continue-on-error" not in step:
                seen_trusted.append(key)
                step = {k: v for k, v in step.items() if k != "if"}
            if "if" in step or "continue-on-error" in step:
                out.append(f"step {key[1]!r} of job {name!r} can be skipped or can fail unnoticed")
            if _READS_THE_ROAD.search(str(step)):
                if key in DIFFERENT_IN_THE_DRY_RUN:
                    seen_different.add(key)
                else:
                    out.append(f"step {key[1]!r} of job {name!r} reads which road it is on: a check that differs in the dry run proves nothing")
    assert shared_steps, "no job is on both roads: the reader did not read the file"
    out += [f"the step {key[1]!r} of job {key[0]!r} is not there once, with its condition" for key in ONLY_ON_A_CANDIDATE if seen_candidate.count(key) != 1]
    out += [f"the step {key[1]!r} of job {key[0]!r} is not there once, for trusted code" for key in ONLY_FOR_TRUSTED_CODE if seen_trusted.count(key) != 1]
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
            if job.get("secrets") != KEYS_HANDED_BY_A_CALLER:
                out.append(f"{file}: job {name!r} does not hand publish.yml exactly the two keys of the dry run, the engine's for code of this repository alone")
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


@pytest.mark.parametrize("old, new, job", [
    ("      ENGINE_READ_APP_KEY: ${{ secrets.ENGINE_READ_APP_KEY }}\n",
     "      ENGINE_READ_APP_KEY: ${{ secrets.ENGINE_READ_APP_KEY }}\n      PYPI_TOKEN: ${{ secrets.PYPI_TOKEN }}\n", "user-install"),
    ("      - name: twine check\n", "      - name: twine check\n        env:\n          KEY: ${{ secrets.ENGINE_READ_APP_KEY }}\n", "verify"),
    ("          private-key: ${{ secrets.ENGINE_READ_APP_KEY }}\n", "          private-key: ${{ secrets.OTHER_KEY }}\n", "verify"),
])
def test_another_secret_in_the_dry_run_is_red(old, new, job):
    assert f"job {job!r} can write or holds a secret, and it runs in the dry run" in dry_run_problems(_changed(old, new))


@pytest.mark.parametrize("condition", ["        if: github.event_name == 'push'\n", ""])
def test_a_read_of_the_engine_under_another_condition_is_red(condition):
    step = "      - name: The token of the engine's repository\n"
    found = dry_run_problems(_changed(f"{step}        if: {TRUSTED}\n", step + condition))
    assert "the step \"The token of the engine's repository\" of job 'verify' is not there once, for trusted code" in found, found


def _third_key(text: str) -> str:
    return text.replace("    secrets:\n", "    secrets:\n      OTHER_KEY: ${{ secrets.OTHER_KEY }}\n")


def _a_key_missing(text: str) -> str:
    return re.sub(r"\n      TRACKING_LAB_KEY: .*", "", text)


def _every_key(text: str) -> str:
    return re.sub(r"    secrets:\n(      .*\n)+", "    secrets: inherit\n", text)


def _no_condition(text: str) -> str:
    return text.replace(KEYS_HANDED_BY_A_CALLER["ENGINE_READ_APP_KEY"], KEYS_OF_THE_DRY_RUN["ENGINE_READ_APP_KEY"])


@pytest.mark.parametrize("change", [_third_key, _a_key_missing, _every_key, _no_condition])
def test_a_caller_that_hands_other_keys_or_a_key_to_a_fork_is_red(change):
    callers = {name: text.replace("\r\n", "\n") for name, text in _callers().items()}
    changed = {name: change(text) for name, text in callers.items()}
    assert all(changed[name] != callers[name] for name in callers), "the red case changes nothing"
    found = caller_problems(_PUBLISH.read_text(encoding="utf-8"), changed)
    assert len([p for p in found if "exactly the two keys of the dry run" in p]) == len(callers), found


def test_a_fork_s_dry_run_does_not_look_like_a_whole_one():
    job = read_workflow((_WORKFLOWS / "publish-dry-run.yml").read_text(encoding="utf-8"))["jobs"]["whole-road"]
    assert job["needs"] == "dry-run" and job["if"] == TRUSTED


# The laboratory key is handed to user-install.yml, which opens a browser: one step of it holds the key.
_LAB = "secrets.TRACKING_LAB_KEY"
_BROWSER_STEP = ("install", "The user path, end to end")


def lab_key_problems(text: str) -> list[str]:
    """Why user-install.yml gives the laboratory key to more than the step that opens the browser."""
    workflow = read_workflow(text)
    out, held = [], 0
    if _LAB in str(workflow.get("env", "")):
        out.append("the laboratory key is in the environment of the whole workflow")
    for name, job in workflow["jobs"].items():
        if _LAB in str({k: v for k, v in job.items() if k != "steps"}):
            out.append(f"job {name!r} holds the laboratory key for all its steps")
        for step in job.get("steps", []):
            if _LAB not in str(step):
                continue
            held += 1
            if (name, label(step)) != _BROWSER_STEP:
                out.append(f"step {label(step)!r} of job {name!r} is given the laboratory key: only the one that opens the browser is")
            elif (step.get("env") or {}).get("TRACKING_LAB_KEY") != KEYS_OF_THE_DRY_RUN["TRACKING_LAB_KEY"] or str(step).count(_LAB) != 1:
                out.append("the browser step is not given the laboratory key by name")
    if not held:
        out.append("no step of user-install.yml is given the laboratory key")
    return out


def _user_install() -> str:
    return (_WORKFLOWS / "user-install.yml").read_text(encoding="utf-8").replace("\r\n", "\n")


def test_the_laboratory_key_reaches_the_step_that_opens_the_browser_and_no_other():
    assert lab_key_problems(_user_install()) == []


_HELD = "      TRACKING_LAB_KEY: ${{ secrets.TRACKING_LAB_KEY }}\n"


@pytest.mark.parametrize("old, new, problem", [
    ("\nenv:\n", "\nenv:\n  TRACKING_LAB_KEY: ${{ secrets.TRACKING_LAB_KEY }}\n", "the whole workflow"),
    ("\n  install:\n", "\n  other:\n    runs-on: ubuntu-latest\n    env:\n" + _HELD + "    steps:\n      - run: true\n\n  install:\n",
     "job 'other' holds the laboratory key for all its steps"),
    ("      - name: Test harness only\n",
     "      - name: Test harness only\n        env:\n          TRACKING_LAB_KEY: ${{ secrets.TRACKING_LAB_KEY }}\n",
     "only the one that opens the browser"),
    ("          TRACKING_LAB_KEY: ${{ secrets.TRACKING_LAB_KEY }}\n",
     "          TRACKING_LAB_KEY: ${{ secrets.TRACKING_LAB_KEY }}\n          SECOND: ${{ secrets.TRACKING_LAB_KEY }}\n", "not given the laboratory key by name"),
    ("          TRACKING_LAB_KEY: ${{ secrets.TRACKING_LAB_KEY }}\n", "", "no step of user-install.yml is given the laboratory key"),
])
def test_a_laboratory_key_given_more_widely_is_red(old, new, problem):
    text = _user_install()
    assert text.count(old) == 1, f"the anchor of this red case is not in user-install.yml exactly once: {old!r}"
    found = lab_key_problems(text.replace(old, new))
    assert any(problem in p for p in found), found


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


def test_no_job_the_dry_run_walks_checks_out_a_computed_ref():
    # A checkout of a ref that comes out of an expression, followed by code that runs from it, is what a poisoned cache comes through
    # (CodeQL, actions/cache-poisoning). The tree moves to the commit it has to walk with a step of its own.
    jobs = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]
    computed = [(name, step["with"]["ref"]) for name, job in jobs.items() if evaluate(job.get("if", ""), True) is not False
                for step in job.get("steps", [])
                if str(step.get("uses", "")).startswith("actions/checkout@") and "${{" in str((step.get("with") or {}).get("ref", ""))]
    assert computed == []


def _git_in(repo):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*args):
        base = ["git", "-c", "user.name=test", "-c", "user.email=test@users.noreply.github.com", "-c", "commit.gpgsign=false",
                "-c", "tag.gpgsign=false", "-c", "core.hooksPath=no-hooks"]
        return subprocess.run(base + list(args), cwd=repo, env=env, capture_output=True, text=True, check=True, timeout=60).stdout.strip()

    return git, env


_TREE_STEP = "the tree of the commit the road named"


# `head` is what the checkout without a ref leaves, `named` is what already-published called the released commit, `walked` is where the step ends.
# `records` is a publication run by hand after the upload: the register commits sit on top of the released commit.
@pytest.mark.parametrize("replay, head, named, walked", [
    ("", "change", "change", "change"),
    ("", "records", "change", "change"),
    ("true", "change", "v79.10.0", "v79.10.0"),
    ("", "change", "v79.10.0", None),
])
def test_the_tree_moves_to_the_commit_the_road_named(tmp_path, replay, head, named, walked):
    steps = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["verify"]["steps"]
    assert label(steps[0]) == "actions/checkout" and steps[0]["with"] == {"fetch-depth": "0"}
    step = steps[1]
    assert label(step) == _TREE_STEP
    assert step["env"]["SHA"] == "${{ needs.already-published.outputs.sha }}"
    # The tag, which only a publication makes, gets to its tree by the same two steps: what is walked here is what it does.
    assert read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["tag"]["steps"][:2] == steps[:2]

    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "ci" / "py-lock").mkdir(parents=True)
    git, env = _git_in(repo)

    def commit(subject, path, text):
        (repo / path).write_text(text, encoding="utf-8", newline="\n")
        git("add", "-A")
        git("commit", "-q", "-m", subject)
        return git("rev-parse", "HEAD")

    git("init", "-q", "-b", "main")
    shutil.copy(_REPO / "scripts" / "release_line.py", repo / "scripts" / "release_line.py")
    commits = {}
    for tag in ("v79.9.0", "v79.10.0"):
        commits[tag] = commit(tag, "a.txt", tag)
        git("tag", tag)
    commits["change"] = commit("a change", "a.txt", "the change")
    commit("record 79.11.0 as published", "CHANGELOG.md", "79.11.0")
    commits["records"] = commit("ci: the published set after 79.11.0", "ci/py-lock/published.txt", "79.11.0")
    git("checkout", "-q", "--detach", commits[head])

    (tmp_path / "step.sh").write_text(step["run"], encoding="utf-8", newline="\n")
    (tmp_path / "stub.sh").write_text(f'python3() {{ "{pathlib.Path(sys.executable).as_posix()}" "$@"; }}\n', encoding="utf-8", newline="\n")
    ran = subprocess.run([_bash(), (tmp_path / "step.sh").as_posix()], cwd=repo,
                         env=dict(env, BASH_ENV=(tmp_path / "stub.sh").as_posix(), REPLAY=replay, SHA=commits[named]),
                         capture_output=True, text=True, timeout=60)
    if walked is None:
        assert ran.returncode != 0, "the step goes on in a tree that is not the one the road named"
        # A red that says why: the two commits, not a silent `test`.
        assert f"the tree is at {commits[head]}, not at the commit the road named, {commits[named]}" in ran.stdout + ran.stderr, ran.stdout + ran.stderr
    else:
        assert ran.returncode == 0, ran.stdout + ran.stderr
        assert git("rev-parse", "HEAD") == commits[walked]


def test_the_published_set_lands_on_the_branch_that_took_the_ledger_entry(tmp_path):
    # The job moves to that branch with a step of its own, from a checkout of the commit of the run that is one commit deep. It is the branch of the
    # publication, `ledger/<version>`, for both commits: one pull request brings them to the line.
    steps = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["published-set"]["steps"]
    assert label(steps[0]) == "actions/checkout" and not steps[0].get("with")
    by_name = {label(s): s for s in steps}
    move, write = by_name["the branch that took the ledger entry"], by_name["write the published set, and commit it"]
    assert move["env"]["VERSION"] == write["env"]["VERSION"] == "${{ needs.already-published.outputs.version }}"
    assert write["env"]["BRANCH"] == "${{ needs.upload.outputs.branch }}", "the line the messages of the step name"

    origin, seed, work = tmp_path / "origin.git", tmp_path / "seed", tmp_path / "work"
    seed.mkdir()
    git, env = _git_in(seed)
    git("init", "-q", "-b", "main")
    (seed / "scripts").mkdir()
    shutil.copy(_REPO / "scripts" / "ci_git_network.py", seed / "scripts" / "ci_git_network.py")
    (seed / "ci" / "py-lock").mkdir(parents=True)

    def commit(subject, text):
        (seed / "ci" / "py-lock" / "published.txt").write_text(text, encoding="utf-8", newline="\n")
        git("add", "-A")
        git("commit", "-q", "-m", subject)
        return git("rev-parse", "HEAD")

    released = commit("the release pull request", "old\n")
    git("branch", "release/79.x")
    git("checkout", "-q", "-b", "ledger/79.70.0")
    ledger = commit("record 79.70.0 as published", "older\n")
    git("checkout", "-q", "main")
    git("clone", "-q", "--bare", str(seed), str(origin))
    git("clone", "-q", "--depth=1", "--branch=main", origin.as_uri(), str(work))
    work_git, work_env = _git_in(work)

    (tmp_path / "step.sh").write_text(move["run"] + "\n" + write["run"], encoding="utf-8", newline="\n")
    real = pathlib.Path(sys.executable).as_posix()
    (tmp_path / "stub.sh").write_text(
        'python() { case "$1" in scripts/ci_published_set.py) printf "new\\n" > ci/py-lock/published.txt;; *) "%s" "$@";; esac; }\n' % real,
        encoding="utf-8", newline="\n")
    ran = subprocess.run([_bash(), (tmp_path / "step.sh").as_posix()], cwd=work,
                         env=dict(work_env, BASH_ENV=(tmp_path / "stub.sh").as_posix(), BRANCH="release/79.x", VERSION="79.70.0"),
                         capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    served = _git_in(origin)[0]
    assert served("rev-parse", "ledger/79.70.0^") == ledger, "the set is not committed on top of the ledger entry"
    assert served("show", "ledger/79.70.0:ci/py-lock/published.txt") == "new"
    assert served("rev-parse", "release/79.x") == served("rev-parse", "main") == released, "a line is pushed"


def test_the_ledger_entry_goes_on_a_branch_of_its_own_and_the_run_says_its_pull_request(tmp_path):
    steps = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["upload"]["steps"]
    (step,) = [s for s in steps if label(s) == "push the ledger entry"]
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    work.mkdir()
    git, env = _git_in(work)
    git("init", "-q", "-b", "release/79.x")
    git("commit", "-q", "--allow-empty", "-m", "the release pull request")
    released = git("rev-parse", "HEAD")
    git("clone", "-q", "--bare", str(work), str(origin))
    git("remote", "add", "origin", origin.as_uri())
    git("commit", "-q", "--allow-empty", "-m", "record 79.70.0 as published")
    ledger = git("rev-parse", "HEAD")
    (tmp_path / "step.sh").write_text("set -e\n" + step["run"], encoding="utf-8", newline="\n")
    summary = tmp_path / "summary.md"
    ran = subprocess.run([_bash(), (tmp_path / "step.sh").as_posix()], cwd=work,
                         env=dict(env, BRANCH="release/79.x", VERSION="79.70.0", GITHUB_REPOSITORY="o/r", GITHUB_STEP_SUMMARY=summary.as_posix()),
                         capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    served = _git_in(origin)[0]
    assert served("rev-parse", "ledger/79.70.0") == ledger
    assert served("rev-parse", "release/79.x") == released, "the line is pushed"
    said = summary.read_text(encoding="utf-8")
    assert ('gh pr create -R o/r --base release/79.x --head ledger/79.70.0 --title "record 79.70.0 as published" --body ""') in said
    upload = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["upload"]
    assert "pull-requests" not in upload["permissions"] and "api.github.com" not in step["run"] and "secrets." not in step["run"]


def test_a_replay_installs_from_the_lock_of_the_change_and_says_which_files_are_of_it(tmp_path):
    # A replay walks the tree of the last release. The lock and the scripts of this run are beside it, so a locked list that the change edits is the
    # one that gets installed, and the step says which files are not those of the walked tree.
    steps = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["verify"]["steps"]
    (step,) = [s for s in steps if label(s) == "the scripts and the lock of this run, out of the tree"]
    repo = tmp_path / "repo"
    repo.mkdir()
    git, env = _git_in(repo)
    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "the last release")
    for root, release in ((repo, "old\n"), (repo / ".road", "new\n")):
        (root / "ci" / "py-lock").mkdir(parents=True)
        (root / "scripts").mkdir()
        shutil.copy(_REPO / "scripts" / "ci_py_lock.py", root / "scripts" / "ci_py_lock.py")
        (root / "ci" / "py-lock" / "gate.txt").write_text("same\n", encoding="utf-8", newline="\n")
        (root / "ci" / "py-lock" / "release.txt").write_text(release, encoding="utf-8", newline="\n")
    (repo / ".road" / "scripts" / "new_tool.py").write_text("new\n", encoding="utf-8", newline="\n")
    runner = tmp_path / "runner"
    runner.mkdir()
    (tmp_path / "step.sh").write_text(step["run"], encoding="utf-8", newline="\n")
    ran = subprocess.run([_bash(), (tmp_path / "step.sh").as_posix()], cwd=repo,
                         env=dict(env, RUNNER_TEMP=runner.as_posix(), GITHUB_SHA="the-sha-of-the-run"), capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    said = [line.split(": ", 1)[1] for line in ran.stdout.splitlines() if line.startswith("from the commit of this run: ")]
    assert said == ["ci/py-lock/release.txt", "scripts/new_tool.py"], ran.stdout
    assert "the-sha-of-the-run" in ran.stdout and git("rev-parse", "HEAD") in ran.stdout, ran.stdout
    # The workflow that runs these steps is not a file of the walked tree, and the log does not say it is.
    assert "publish.yml itself, is that of the commit of this run" in ran.stdout and "Every other file" not in ran.stdout, ran.stdout

    road = runner / "road"
    asked = "import sys; sys.path.insert(0, sys.argv[1]); import ci_py_lock; print((ci_py_lock.LOCK_DIR / 'release.txt').read_text())"
    read = subprocess.run([sys.executable, "-B", "-c", asked, str(road / "scripts")], cwd=repo, env=env, capture_output=True, text=True, timeout=60)
    assert read.stdout.strip() == "new", read.stdout + read.stderr
    installers = [line.strip() for s in steps for line in s.get("run", "").split("\n") if _BY_THE_LOCK in line]
    assert installers and all('"$RUNNER_TEMP/road/scripts/release_lock.py"' in line for line in installers), installers


_FETCH_STEP = "the action that reads the engine, where the walked tree has none"


def test_the_action_that_reads_the_engine_comes_from_this_run_where_the_walked_tree_has_none(tmp_path):
    # A replay walks a release that can be older than the action, and the step after this one is that action.
    names = [label(s) for s in read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["verify"]["steps"]]
    assert names.index(_TREE_STEP) < names.index(_FETCH_STEP) < names.index("The token of the engine's repository")
    step = _verify_step(_FETCH_STEP)
    repo = tmp_path / "repo"
    repo.mkdir()
    git, env = _git_in(repo)
    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "a release without the action")
    old = git("rev-parse", "HEAD")
    action = repo / ".github" / "actions" / "engine-token" / "action.yml"
    action.parent.mkdir(parents=True)
    action.write_text("of this run\n", encoding="utf-8", newline="\n")
    git("add", "-A")
    git("commit", "-q", "-m", "the commit of this run")
    new = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", old)
    (tmp_path / "step.sh").write_text(step["run"], encoding="utf-8", newline="\n")

    def run():
        ran = subprocess.run([_bash(), "-eo", "pipefail", (tmp_path / "step.sh").as_posix()], cwd=repo, env=dict(env, GITHUB_SHA=new),
                             capture_output=True, text=True, timeout=60)
        assert ran.returncode == 0, ran.stdout + ran.stderr
        assert git("rev-parse", "HEAD") == old, "the walked tree stays the release"

    run()
    assert action.read_text(encoding="utf-8") == "of this run\n"
    action.write_text("of the walked tree\n", encoding="utf-8", newline="\n")
    run()
    assert action.read_text(encoding="utf-8") == "of the walked tree\n", "a tree that has the action keeps its own"


# What GitHub gives the step: `inputs` is empty on a push and on a dispatch, so REPLAY is empty there.
@pytest.mark.parametrize("replay, judge, passes", [
    ("", 1, False), ("false", 1, False), ("true", 1, True), ("", 0, True), ("true", 0, True),
])
def test_an_open_defect_stops_every_road_but_a_replay(tmp_path, replay, judge, passes):
    steps = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["verify"]["steps"]
    (step,) = [s for s in steps if label(s) == "open-defects (no known defect is open)"]
    stubs = f'python() {{ echo judged >> "$CALLS"; echo "what the engine says"; return {judge}; }}\n'
    ran, read = _run_step(tmp_path, step["run"], stubs, REPLAY=replay, VERSION="79.67.0")
    assert read["calls"] == "judged\n", ran.stdout + ran.stderr
    assert "what the engine says" not in ran.stdout + ran.stderr, "the judge's words are the engine's, and this log is public"
    assert not (tmp_path / "defects.txt").exists()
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
    # As GitHub reads a paths filter: `**` crosses directories, `*` stays within one.
    patterns = [re.escape(p).replace(r"\*\*", ".*").replace(r"\*", "[^/]*") for p in paths]
    return sorted(f for f in files if not any(re.fullmatch(p, f) for p in patterns))


def _paths_of_the_dry_run() -> list[str]:
    return read_workflow((_WORKFLOWS / "publish-dry-run.yml").read_text(encoding="utf-8"))["on"]["pull_request"]["paths"]


def test_a_pattern_of_one_directory_does_not_cover_a_file_below_it():
    assert uncovered(["tests/*.py", "scripts/**"], {"tests/deep/a.py", "tests/a.py", "scripts/deep/b.py"}) == ["tests/deep/a.py"]


def test_a_change_of_any_file_of_the_road_starts_the_dry_run():
    files = files_of_the_road()
    assert {".github/workflows/linux-deps.yml", ".github/actions/built-wheel/action.yml", ".github/actions/line-engine/action.yml",
            "scripts/built_wheel.py", "scripts/release_lock.py", "ci/py-lock/release.txt"} <= files, files
    assert uncovered(_paths_of_the_dry_run(), files) == []


@pytest.mark.parametrize("dropped, missed", [
    (".github/actions/**", ".github/actions/built-wheel/action.yml"),
    (".github/workflows/linux-deps.yml", ".github/workflows/linux-deps.yml"),
    ("tests/test_release_*.py", "tests/test_release_e2e.py"),
])
def test_a_file_of_the_road_outside_the_paths_is_red(dropped, missed):
    paths = _paths_of_the_dry_run()
    assert dropped in paths
    assert missed in uncovered([p for p in paths if p != dropped], files_of_the_road())


# ----------------------------------------------------------------------------------------------- a candidate


_ENGINE = "engine-published (the release of the engine exists and its seal is the released file)"
_CORE = "the pinned invisible-core is ON THE INDEX"
_TRAIN = "the seal and the core wheel of the train (a candidate)"


def _verify_step(name: str) -> dict:
    steps = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["verify"]["steps"]
    (step,) = [s for s in steps if label(s) == name]
    return step


def _run_step(tmp_path, script: str, stubs: str, **env):
    """The script of a step as GitHub runs a `shell: bash` one (`-eo pipefail`), with `stubs` in place of the programs it calls."""
    (tmp_path / "step.sh").write_text(script, encoding="utf-8", newline="\n")
    (tmp_path / "stubs.sh").write_text(stubs, encoding="utf-8", newline="\n")
    for name in ("output.txt", "env.txt", "calls.txt"):
        (tmp_path / name).write_text("", encoding="utf-8")
    base = {k: v for k, v in os.environ.items() if k not in ("CANDIDATE", "REPLAY", "GH_TOKEN")}
    env = dict(base, BASH_ENV=(tmp_path / "stubs.sh").as_posix(), RUNNER_TEMP=tmp_path.as_posix(), GITHUB_OUTPUT=(tmp_path / "output.txt").as_posix(),
               GITHUB_ENV=(tmp_path / "env.txt").as_posix(), CALLS=(tmp_path / "calls.txt").as_posix(), **env)
    ran = subprocess.run([_bash(), "-eo", "pipefail", "step.sh"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    read = {name: (tmp_path / f"{name}.txt").read_text(encoding="utf-8") for name in ("output", "env", "calls")}
    return ran, read


def test_candidate_is_never_true_in_a_publication_or_in_a_replay():
    assert read_workflow(_PUBLISH.read_text(encoding="utf-8"))["env"]["CANDIDATE"] == CANDIDATE
    for weaker in ("inputs.dry_run && ", "!inputs.replay && "):
        text = _changed("  CANDIDATE: " + CANDIDATE, "  CANDIDATE: " + CANDIDATE.replace(weaker, ""))
        assert "the workflow-wide `permissions` or `env` differ between the two roads or can write" in dry_run_problems(text), weaker


@pytest.mark.parametrize("added, problem", [
    ("        if: env.CANDIDATE == 'true'\n", "can be skipped"),
    ("        env:\n          LINE: ${{ env.CANDIDATE }}\n", "reads which road it is on"),
])
def test_another_check_that_a_candidate_weakens_is_red(added, problem):
    found = dry_run_problems(_changed("      - name: twine check\n", "      - name: twine check\n" + added))
    assert any(problem in f and "twine check" in f for f in found), found


def test_the_step_of_the_train_runs_on_a_candidate_and_on_nothing_else():
    condition = ONLY_ON_A_CANDIDATE[("verify", _TRAIN)]
    found = dry_run_problems(_changed("        if: " + condition + "\n", "        if: hashFiles('ci/engine-candidate.json') != ''\n"))
    assert any("can be skipped" in f and _TRAIN in f for f in found) and any("is not there once" in f for f in found), found


def test_the_seal_and_the_core_of_the_train_come_from_the_run_the_pointer_names(tmp_path):
    step = _verify_step(_TRAIN)
    assert step["shell"] == "bash"
    seal = '{"tag": "firefox-80"}'
    maker = ("import sys, zipfile\n"
             "with zipfile.ZipFile(sys.argv[1] + '/invisible_core-80.93.0-py3-none-any.whl', 'w') as wheel:\n"
             f"    wheel.writestr('invisible_core/seal.json', {seal!r})\n")
    (tmp_path / "maker.py").write_text(maker, encoding="utf-8")
    python = f'"{pathlib.Path(sys.executable).as_posix()}"'
    stubs = ('python() { case "$1" in *ci_engine_candidate.py) echo "$2 $3" >> "$CALLS"; [ "$FAILS" != yes ] && mkdir -p "$4" && '
             + python + ' "$RUNNER_TEMP/maker.py" "$4";; *) ' + python + ' "$@";; esac; }\n')
    ran, read = _run_step(tmp_path, step["run"], stubs, FAILS="no")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert read["calls"] == "core-wheel --dest\n"
    assert (tmp_path / "train" / "seal.json").read_text(encoding="utf-8") == seal
    shutil.rmtree(tmp_path / "train")
    ran, _ = _run_step(tmp_path, step["run"], stubs, FAILS="yes")
    assert ran.returncode != 0 and not (tmp_path / "train" / "seal.json").exists(), ran.stdout


_ENGINE_STUBS = ('gh() { echo "gh $1 $2" >> "$CALLS"; }\n'
                 'python() { echo "python ${1##*/} ${*:2}" >> "$CALLS"; echo "$PUBLIC"; return "${FAILS:-0}"; }\n')
_FROM_THE_RELEASE = ["gh release download", "gh release verify-asset"]


@pytest.mark.parametrize("candidate, public, asked", [
    ("", "no", _FROM_THE_RELEASE),
    ("false", "no", _FROM_THE_RELEASE),
    ("true", "yes", ["python publish_rehearsal.py engine-public --tag firefox-80"] + _FROM_THE_RELEASE),
    ("true", "no", ["python publish_rehearsal.py engine-public --tag firefox-80"]),
])
def test_the_engine_comes_from_its_release_unless_a_candidate_finds_none(tmp_path, candidate, public, asked):
    (tmp_path / "train").mkdir()
    (tmp_path / "train" / "seal.json").write_text("the seal of the train", encoding="utf-8")
    ran, read = _run_step(tmp_path, _verify_step(_ENGINE)["run"], _ENGINE_STUBS, CANDIDATE=candidate, PUBLIC=public, VERSION="80.1.0")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert read["calls"].splitlines() == asked
    assert read["env"] == "ENGINE_TAG=firefox-80\n"
    seal = tmp_path / "engine" / "seal.json"
    assert (seal.read_text(encoding="utf-8") if seal.exists() else None) == ("the seal of the train" if public == "no" and candidate == "true" else None)


@pytest.mark.parametrize("train, public, fails", [(False, "no", "0"), (True, "no", "1"), (True, "perhaps", "0"), (True, "", "0")])
def test_a_candidate_without_an_engine_to_read_is_red(tmp_path, train, public, fails):
    if train:
        (tmp_path / "train").mkdir()
        (tmp_path / "train" / "seal.json").write_text("seal", encoding="utf-8")
    ran, read = _run_step(tmp_path, _verify_step(_ENGINE)["run"], _ENGINE_STUBS, CANDIDATE="true", PUBLIC=public, FAILS=fails, VERSION="80.1.0")
    assert ran.returncode != 0 and read["env"] == "", ran.stdout + ran.stderr


_CORE_STUBS = 'curl() { echo "$CODE"; }\npython() { echo "${1##*/} ${*:2}" >> "$CALLS"; }\n'


@pytest.mark.parametrize("candidate, code, wheel, passes, calls, taken", [
    ("", "200", True, True, ["ci_index_wait.py invisible-core==80.93.0"], False),
    ("true", "200", True, True, ["ci_index_wait.py invisible-core==80.93.0"], False),
    ("", "404", True, False, [], False),
    ("false", "404", True, False, [], False),
    ("true", "404", True, True, ["publish_rehearsal.py core-wait --version 80.93.0"], True),
    ("true", "404", False, False, [], False),
    ("true", "500", True, False, [], False),
])
def test_a_core_that_is_not_on_the_index_is_waited_for_on_a_candidate_alone(tmp_path, candidate, code, wheel, passes, calls, taken):
    step = _verify_step(_CORE)
    assert step["id"] == "core"
    (tmp_path / "pyproject.toml").write_text('dependencies = [\n  "invisible-core==80.93.0",\n]\n', encoding="utf-8")
    if wheel:
        (tmp_path / "core-dist").mkdir()
        (tmp_path / "core-dist" / "invisible_core-80.93.0-py3-none-any.whl").write_bytes(b"")
    ran, read = _run_step(tmp_path, step["run"], _CORE_STUBS, CANDIDATE=candidate, CODE=code)
    assert (ran.returncode == 0) is passes, ran.stdout + ran.stderr
    assert read["calls"].splitlines() == calls
    assert read["output"] == (f"wheels={tmp_path.as_posix()}/core-dist\n" if taken else "")


@pytest.mark.parametrize("wheels, install", [("", "install --core"), ("/tmp/core-dist", "install --core-wheel /tmp/core-dist")])
def test_the_version_gate_installs_the_core_of_the_road(tmp_path, wheels, install):
    step = _verify_step("version gate")
    assert step["env"]["CORE_WHEELS"] == "${{ steps.core.outputs.wheels }}"
    ran, read = _run_step(tmp_path, step["run"], 'python() { echo "${1##*/} ${*:2}" >> "$CALLS"; }\n', CORE_WHEELS=wheels, REPLAY="false")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert read["calls"].splitlines() == ["release_lock.py " + install, "-m invisible_core.release check --verify-index"]


@pytest.mark.parametrize("candidate, judge, rehearsal, passes, excused", [
    ("true", "0", "0", True, False),
    ("true", "1", "0", True, True),
    ("true", "1", "1", False, True),
    ("", "1", "0", False, False),
])
def test_an_open_defect_is_waited_for_on_a_candidate_alone(tmp_path, candidate, judge, rehearsal, passes, excused):
    stubs = ('python() { case "$1" in *open_defects.py) echo "the judge spoke"; return "$JUDGE";; '
             '*) echo "${1##*/} $2 $(cat "$3")" >> "$CALLS"; return "$REHEARSAL";; esac; }\n')
    ran, read = _run_step(tmp_path, _verify_step("open-defects (no known defect is open)")["run"], stubs,
                          CANDIDATE=candidate, REPLAY="false", JUDGE=judge, REHEARSAL=rehearsal, VERSION="80.1.0")
    assert (ran.returncode == 0) is passes, ran.stdout + ran.stderr
    assert read["calls"].splitlines() == (["publish_rehearsal.py open-defects the judge spoke"] if excused else [])
    assert "the judge spoke" not in ran.stdout + ran.stderr, "the judge's words are the engine's, and this log is public"
    assert not (tmp_path / "defects.txt").exists()


def test_the_rules_are_asked_for_a_candidate_as_for_one(tmp_path):
    rehearse = read_workflow(_PUBLISH.read_text(encoding="utf-8"))["jobs"]["rehearse"]
    (step,) = [s for s in rehearse["steps"] if label(s) == "the rules of GitHub that will judge the tag and the upload"]
    assert step["env"]["CANDIDATE_FLAG"] == "${{ env.CANDIDATE == 'true' && '--candidate' || '' }}"
    assert "$CANDIDATE_FLAG" in step["run"]


def test_the_install_of_a_candidate_takes_the_engine_of_the_line_or_is_red():
    steps = read_workflow((_WORKFLOWS / "user-install.yml").read_text(encoding="utf-8"))["jobs"]
    used = [s for job in steps.values() for s in job.get("steps", []) if s.get("uses") == "./.github/actions/line-engine"]
    assert used and all("startsWith(github.ref, 'refs/heads/engine/')" in s["if"] and "continue-on-error" not in s for s in used)


# ----------------------------------------------------------------------------------------------- the candidate walks it by itself


def _dry_run_workflow() -> dict:
    return read_workflow((_WORKFLOWS / "publish-dry-run.yml").read_text(encoding="utf-8"))


_WAIT = "the round of this commit on its line is green"


def candidate_start_problems(workflow: dict) -> list[str]:
    """Why a push to an engine line would not walk the dry run of its own commit once its round is green."""
    out = []
    on = workflow.get("on") or {}
    push = on.get("push")
    if not isinstance(push, dict) or "engine/firefox-*" not in str(push.get("branches")) or "paths" in push:
        out.append("publish-candidate.yml does not start on every push to an engine line")
    if "pull_request" in on:
        out.append("publish-candidate.yml walks a pull request, which publish-dry-run.yml already does")
    job = workflow["jobs"]["round"]
    if (job.get("permissions") or {}).get("actions") != "read" or "write" in str(job.get("permissions")):
        out.append("the job that waits reads the runs, and writes nothing")
    wait = [s for s in job["steps"] if label(s) == _WAIT]
    if len(wait) != 1 or "continue-on-error" in wait[0]:
        return out + ["the job `round` does not wait for the round of the line"]
    if wait[0].get("if") != "steps.tree.outputs.candidate == 'true'":
        out.append("the wait is not for every candidate and nothing else")
    if "publish_rehearsal.py line-round" not in wait[0].get("run", ""):
        out.append("the wait does not ask for the round of the line")
    if [label(s) for s in job["steps"]].index(_WAIT) < [s.get("id") for s in job["steps"]].index("tree"):
        out.append("the wait comes before it is known whether there is a candidate")
    # A full round takes about 26 minutes, and it may queue first.
    if int(job.get("timeout-minutes", "0")) < 90:
        out.append("the job ends before a full round that queued can")
    walk = workflow["jobs"]["dry-run"]
    (dry,) = [j for j in _dry_run_workflow()["jobs"].values() if "uses" in j]
    if walk.get("needs") != "round" or walk.get("if") != "needs.round.outputs.candidate == 'true'":
        out.append("the dry run does not wait for the round, or walks without a candidate")
    with_ = walk.get("with") or {}
    if walk.get("uses") != dry["uses"] or str(with_.get("dry_run")).lower() != "true" or str(with_.get("replay")).lower() != "false":
        out.append("the candidate does not walk publish.yml dry, on its own tree")
    if walk.get("permissions") != dry["permissions"]:
        out.append("the permissions of the walk are not the ones of the dry run")
    return out


def _candidate_workflow() -> dict:
    return read_workflow((_WORKFLOWS / "publish-candidate.yml").read_text(encoding="utf-8"))


def test_a_push_to_an_engine_line_walks_the_road_after_its_round():
    assert candidate_start_problems(_candidate_workflow()) == []


def test_a_candidate_run_that_does_not_wait_or_does_not_start_is_red():
    workflow = _candidate_workflow()
    del workflow["on"]["push"]
    workflow["jobs"]["round"]["steps"] = [s for s in workflow["jobs"]["round"]["steps"] if label(s) != _WAIT]
    assert candidate_start_problems(workflow) == ["publish-candidate.yml does not start on every push to an engine line",
                                                  "the job `round` does not wait for the round of the line"]


@pytest.mark.parametrize("key, value, problem", [
    ("if", "always()", "the dry run does not wait for the round, or walks without a candidate"),
    ("with", {"dry_run": "false", "replay": "false"}, "the candidate does not walk publish.yml dry, on its own tree"),
    ("with", {"dry_run": "true", "replay": "true"}, "the candidate does not walk publish.yml dry, on its own tree"),
    ("permissions", {"contents": "write"}, "the permissions of the walk are not the ones of the dry run"),
])
def test_a_candidate_walk_that_is_not_the_dry_run_is_red(key, value, problem):
    workflow = _candidate_workflow()
    workflow["jobs"]["dry-run"][key] = value
    assert candidate_start_problems(workflow) == [problem]


@pytest.mark.parametrize("tagged, candidate", [(False, "true"), (True, "false")])
def test_a_line_is_a_candidate_until_its_version_has_a_tag(tmp_path, tagged, candidate):
    (step,) = [s for s in _candidate_workflow()["jobs"]["round"]["steps"] if s.get("id") == "tree"]
    stubs = 'git() { [ "$1 $4" = "rev-parse refs/tags/v80.1.0" ] || return 9; [ "$TAGGED" = yes ]; }\n'
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "80.1.0"\n', encoding="utf-8")
    ran, read = _run_step(tmp_path, step["run"], stubs, TAGGED="yes" if tagged else "no")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert read["output"] == f"candidate={candidate}\n", ran.stdout


@pytest.mark.parametrize("base, asks, replay", [("main", "no", "true"), ("release/80.x", "yes", "false"), ("", "no", "true")])
def test_what_the_dry_run_walks(tmp_path, base, asks, replay):
    (step,) = [s for s in _dry_run_workflow()["jobs"]["plan"]["steps"] if s.get("id") == "plan"]
    stubs = 'git() { case "$1" in for-each-ref) echo v79.67.0;; *) return 9;; esac; }\n'
    ran, read = _run_step(tmp_path, step["run"], stubs, BASE=base, ASKS=asks)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert read["output"] == f"replay={replay}\n", ran.stdout
