"""The engine's repository is private. Its key is read only by code that somebody with write permission put in this repository.

A push, a run by hand, a round of a merge queue and a pull request from a branch of this repository are such code. No scheduled round of this
repository reads the engine, since a schedule runs on the default branch: a workflow that calls a reader does it under a guard that only a branch
``follow/`` passes, and one that is itself on a timer takes the key only where an engine line passes. A pull request from a fork is not, and neither is anything started by ``pull_request_target`` or ``workflow_run``. The condition is in one
place, ``.github/actions/engine-token``, which every read goes through; this repository has no merge queue that would run a skipped check later, so
there a pull request from a fork is red. The logs of this repository are public, so what is read from the engine prints verdicts only.
The core's engine-candidate action is called from one place, at one commit: ``.github/actions/engine-candidate``.
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

#: the reader of workflow files of this suite (the install job's lock holds no YAML library); a test of that module holds what it must read
from test_the_round_of_the_merge_queue_runs_the_jobs_of_a_pull_request import read

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
GITHUB = ROOT / ".github"
WORKFLOWS = GITHUB / "workflows"
ACTIONS = GITHUB / "actions"
SCRIPTS = ROOT / "scripts"
SECRET = "secrets.ENGINE_READ_APP_KEY"
KEY = "${{ secrets.ENGINE_READ_APP_KEY }}"
CLIENT = "${{ vars.ENGINE_READ_CLIENT_ID }}"
#: publish.yml is called on a pull request too: there its callers hand it the key only for code of this repository, and an empty one to a fork
KEY_FOR_TRUSTED_CODE = ("${{ (github.event_name == 'push' || github.event_name == 'workflow_dispatch' || github.event_name == 'merge_group' || "
                        "(github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository)) "
                        "&& secrets.ENGINE_READ_APP_KEY || '' }}")
HANDED = {"publish-dry-run.yml": KEY_FOR_TRUSTED_CODE, "publish-candidate.yml": KEY_FOR_TRUSTED_CODE}
ENGINE = "oss-invisible/engine"
PUBLIC = "oss-invisible/firefox_antidetect_patch"
ALLOWED = {"push", "workflow_dispatch", "merge_group", "pull_request", "workflow_call"}
REFUSED = ("github.event_name != 'push' && github.event_name != 'workflow_dispatch' && github.event_name != 'merge_group' && "
           "!(github.event_name == 'pull_request' && "
           "github.event.pull_request.head.repo.full_name == github.repository)")
SENTENCE = "a pull request from a fork cannot read it. A maintainer pushes your commit to a branch of this repository, where the check runs."
ONLY_A_FOLLOW_BRANCH = "startsWith(github.ref_name,'follow/')"
#: the actions that take the key; each one hands it on to the next, and only engine-token makes a token with it
ONLY_A_LINE = "startsWith(github.ref,'refs/heads/engine/')"
TAKERS = ("./.github/actions/engine", "./.github/actions/two-looks-arms", "./.github/actions/line-engine", "./.github/actions/engine-candidate",
          "./.github/actions/engine-token")


def _flat(text) -> str:
    return re.sub(r"\s+", "", str(text))


def _load(path: Path) -> dict:
    return read(path.read_text(encoding="utf-8"))


def _events(on) -> set:
    return {on} if isinstance(on, str) else set(on)


FILES = {path.name: _load(path) for path in sorted(WORKFLOWS.glob("*.yml"))}
READERS = sorted(name for name in FILES if SECRET in (WORKFLOWS / name).read_text(encoding="utf-8"))


def _callee(job: dict) -> str | None:
    uses = str(job.get("uses", ""))
    return uses.rsplit("/", 1)[1] if uses.startswith("./.github/workflows/") else None


def _started_by(name: str, seen=()) -> set:
    """The events that can start the jobs of a workflow: its own, and those of every workflow that calls it."""
    events = _events(FILES[name]["on"]) - {"workflow_call"}
    for other, spec in FILES.items():
        for job in spec["jobs"].values():
            if other in seen or _callee(job) != name:
                continue
            of_the_caller = _started_by(other, (*seen, name))
            if _flat(job.get("if", "")) == ONLY_A_FOLLOW_BRANCH:  # a schedule runs on the default branch, which is not one
                of_the_caller -= {"schedule"}
            events |= of_the_caller
    return events


def _a_timer_reaches_a_read(name: str) -> bool:
    """A schedule runs on the default branch: a step, or its job, that only an engine line passes is never reached by it."""
    return any(SECRET in str(step) and _flat(step.get("if", "")) != ONLY_A_LINE
               for job in FILES[name]["jobs"].values() if _flat(job.get("if", "")) != ONLY_A_LINE
               for step in job.get("steps", []))


def test_the_key_is_read_somewhere():
    assert {"e2e.yml", "publish.yml", "web-tests.yml", "linux-images.yml"} <= set(READERS), READERS


@pytest.mark.parametrize("name", READERS)
def test_only_an_event_of_trusted_code_starts_a_workflow_that_reads_the_key(name):
    events = _started_by(name)
    if not _a_timer_reaches_a_read(name):
        events -= {"schedule"}
    assert events and events <= ALLOWED, "%s reads the key of the engine and can be started by %s" % (name, sorted(events - ALLOWED))


@pytest.mark.parametrize("name", READERS)
def test_the_key_goes_only_to_the_actions_that_guard_it(name):
    for job_name, job in FILES[name]["jobs"].items():
        if "uses" in job:  # a call of another workflow of this repository: the called one is judged like this one
            if SECRET in str(job):
                assert _callee(job), "%s/%s hands the key to a workflow of another repository" % (name, job_name)
                assert job["secrets"]["ENGINE_READ_APP_KEY"] == HANDED.get(name, KEY), "%s/%s" % (name, job_name)
            continue
        assert SECRET not in str({k: v for k, v in job.items() if k != "steps"}), "%s/%s reads the key for the whole job" % (name, job_name)
        for step in job.get("steps", []):
            if SECRET not in str(step):
                continue
            where = "%s/%s/%s" % (name, job_name, step.get("name") or step.get("id") or step.get("uses"))
            assert step.get("uses") in TAKERS, "%s reads the key itself: only %s take it" % (where, ", ".join(TAKERS))
            assert SECRET not in str({k: v for k, v in step.items() if k != "with"}), "%s reads the key outside `with`" % where
            assert [k for k, v in step["with"].items() if SECRET in str(v)] == ["private-key"], "%s hands the key to another input" % where
            assert step["with"]["private-key"] == KEY and step["with"]["client-id"] == CLIENT, where


def test_every_call_that_can_need_the_engine_hands_over_the_key():
    calls = []
    for name, spec in FILES.items():
        for job_name, job in spec["jobs"].items():
            for step in job.get("steps", []):
                if step.get("uses") in TAKERS:
                    calls.append(name)
                    given = step.get("with", {})
                    assert given.get("client-id") == CLIENT and given.get("private-key") == KEY, (
                        "%s/%s calls %s without the key of the engine: a round of a line would be red there" % (name, job_name, step["uses"]))
    assert len(calls) >= 30, calls


def _needs_key(name: str) -> bool:
    return name in READERS


def test_a_workflow_called_with_a_list_of_secrets_is_handed_the_key_it_reads():
    for name, spec in FILES.items():
        for job_name, job in spec["jobs"].items():
            callee = _callee(job)
            if callee is None or not _needs_key(callee) or job.get("secrets") == "inherit":
                continue
            assert (job.get("secrets") or {}).get("ENGINE_READ_APP_KEY") == HANDED.get(name, KEY), (
                "%s/%s calls %s without the key it reads" % (name, job_name, callee))
            declared = (FILES[callee]["on"].get("workflow_call") or {}).get("secrets") or {}
            assert "ENGINE_READ_APP_KEY" in declared, "%s does not declare ENGINE_READ_APP_KEY" % callee


def test_the_actions_hand_the_key_on_and_only_one_makes_the_token():
    makers = [p for p in sorted(GITHUB.rglob("*.yml")) if "create-github-app-token" in p.read_text(encoding="utf-8")]
    assert makers == [ACTIONS / "engine-token" / "action.yml"], makers
    for path in sorted(ACTIONS.glob("*/action.yml")):
        for step in _load(path)["runs"]["steps"]:
            assert "inputs.private-key" not in str(step.get("run", "")), "%s puts the key in a script" % path.parent.name
            for value in step.get("env", {}).values():
                assert _flat(value) != "${{inputs.private-key}}", "%s puts the key in the environment of a step" % path.parent.name
            if "inputs.private-key" in str(step.get("with", {})):
                assert step["uses"] in TAKERS or str(step["uses"]).startswith("actions/create-github-app-token@"), (path.parent.name, step["uses"])
    maker = _load(makers[0])["runs"]["steps"][-1]
    assert maker["with"]["repositories"] == "engine" and maker["with"]["permission-contents"] == "read" and maker["with"]["permission-actions"] == "read"


def test_the_one_action_refuses_a_pull_request_from_a_fork_before_it_reads_anything():
    steps = _load(ACTIONS / "engine-token" / "action.yml")["runs"]["steps"]
    assert _flat(steps[0]["if"]) == _flat(REFUSED), steps[0]["if"]
    assert steps[0]["run"].rstrip().endswith("exit 1")
    done = subprocess.run([_bash(), "-c", steps[0]["run"]], capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and SENTENCE in done.stdout, done.stdout + done.stderr
    for step in steps[1:]:
        assert "always()" not in str(step.get("if", "")) and "failure()" not in str(step.get("if", "")), "a step runs after the refusal"


def test_the_identity_check_cannot_read_the_key():
    text = (WORKFLOWS / "noreply-identity.yml").read_text(encoding="utf-8")
    assert "ENGINE_READ" not in text and "engine-token" not in text


def test_the_series_is_read_from_the_engine_and_the_public_repository_only_for_releases():
    found = re.findall(r'^SERIES_REPO = "([^"]+)"', (SCRIPTS / "ci_engine_candidate.py").read_text(encoding="utf-8"), re.MULTILINE)
    assert found == [ENGINE], found
    forms = (r"repos/%s/(actions|contents|compare|git)", r"repository:\s*%s\b", r"githubusercontent\.com/%s", r"github\.com/%s\.git",
             r"run download[^\n]*-R %s")
    for path in [*GITHUB.rglob("*.yml"), *SCRIPTS.rglob("*.sh"), *SCRIPTS.rglob("*.py")]:
        text = path.read_text(encoding="utf-8")
        for form in forms:
            assert not re.search(form % re.escape(PUBLIC), text), "%s reads the series from the public repository (%s)" % (path.relative_to(ROOT), form)


def _bash() -> str:
    for candidate in (shutil.which("bash"), r"C:\Program Files\Git\bin\bash.exe"):
        if candidate and Path(candidate).exists() and "system32" not in candidate.lower():
            return candidate
    raise RuntimeError("no bash")


@pytest.mark.parametrize("pointer,answer", [(False, "present=no"), (True, "present=yes")])
def test_the_engine_action_makes_the_token_only_when_a_candidate_is_named(tmp_path, pointer, answer):
    steps = {s.get("id"): s for s in _load(ACTIONS / "engine" / "action.yml")["runs"]["steps"] if s.get("id")}
    if pointer:
        (tmp_path / "ci").mkdir()
        (tmp_path / "ci" / "engine-candidate.json").write_text("{}", encoding="utf-8")
    out = tmp_path / "out"
    out.write_text("", encoding="utf-8")
    done = subprocess.run([_bash(), "-c", steps["pointer"]["run"]], cwd=tmp_path, env={**os.environ, "GITHUB_OUTPUT": out.as_posix()},
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and out.read_text(encoding="utf-8").strip() == answer, done.stdout + done.stderr
    assert steps["series"]["if"] == "steps.pointer.outputs.present == 'yes'" and steps["series"]["uses"] == "./.github/actions/engine-token"
    for name in ("resolve", "candidate"):
        assert steps[name]["env"]["GH_TOKEN"] == "${{ steps.series.outputs.token }}", "%s reads the series with another token" % name
    assert steps["resolve"]["env"]["PACKAGES_TOKEN"] == "${{ github.token }}"


def test_the_token_of_the_engine_is_not_the_one_that_reads_the_core(monkeypatch):
    spec = importlib.util.spec_from_file_location("ci_engine_candidate_key", SCRIPTS / "ci_engine_candidate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("GH_TOKEN", "of-the-engine")
    monkeypatch.setenv("PACKAGES_TOKEN", "of-the-job")
    assert module._env_for("repos/oss-invisible/core/compare/a...b")["GH_TOKEN"] == "of-the-job"
    assert module._env_for("repos/%s/actions/runs/1" % ENGINE) is None, "the series is read with the token of the engine"
    monkeypatch.delenv("PACKAGES_TOKEN")
    assert module._env_for("repos/oss-invisible/core/compare/a...b") is None


#: the judge of the defect list writes to a file of the job, never to the log
_KEPT = '> "$RUNNER_TEMP/defects.txt" 2>&1 '
#: the lines that may name that file: the one that writes it, the wait of a candidate that reads it and says nothing, the ones that remove it
_MAY_NAME_THE_WORDS = (
    r'^> "\$RUNNER_TEMP/defects\.txt" 2>&1 python \S+open_defects\.py ',
    r'GITHUB_STEP_SUMMARY=/dev/null python scripts/publish_rehearsal\.py open-defects "\$RUNNER_TEMP/defects\.txt" > /dev/null 2>&1',
    r'^rm -rf (\.series )?"\$RUNNER_TEMP/defects\.txt"$',
)


def _printed(run: str) -> list[str]:
    """The lines of a step that would put what the engine's files say into the log or the summary."""
    out = []
    for line in (part.strip() for part in run.replace("\\\n", " ").splitlines()):
        if line.startswith("#"):
            continue
        judges = re.search(r"open_defects\.py|folders\.py check", line) and not line.startswith("echo")
        if judges and not (re.search(r">\s*/dev/null 2>&1", line) or line.startswith(_KEPT)):
            out.append(line)
        elif "defects.txt" in line and not any(re.search(form, line) for form in _MAY_NAME_THE_WORDS):
            out.append(line)
    return out


@pytest.mark.parametrize("line", [
    'cat "$RUNNER_TEMP/defects.txt"',
    'echo "$(cat "$RUNNER_TEMP/defects.txt")"',
    'python scripts/publish_rehearsal.py open-defects "$RUNNER_TEMP/defects.txt"',
    "python .series/tools/open_defects.py --kind release",
    "python .series/tools/folders.py check",
])
def test_a_line_that_would_print_what_the_engine_says_is_seen(line):
    assert _printed(line) == [line]


@pytest.mark.parametrize("name,job_name,step_name", [
    ("publish.yml", "verify", "open-defects (no known defect is open)"),
    ("web-tests.yml", "verdict", "Every folder of the patch series"),
])
def test_what_is_read_from_the_engine_prints_a_verdict_only(name, job_name, step_name):
    jobs = FILES[name]["jobs"]
    found = [s for job in jobs.values() for s in job.get("steps", []) if step_name in str(s.get("name", ""))]
    assert len(found) == 1, "%s has %d steps named like %r" % (name, len(found), step_name)
    run = found[0]["run"].replace("\\\n", " ")
    lines = [line.strip() for line in run.splitlines() if re.search(r"open_defects\.py|folders\.py check", line) and not line.strip().startswith(("#", "echo"))]
    assert lines, run
    assert _printed(found[0]["run"]) == [], "%s prints what the engine's files say" % name


# the core's action: one place, one commit, and a token only when there is something to read

CORE_ACTION = re.compile(r"oss-invisible/core/\.github/actions/engine-candidate@(\S+)")
PLACE = ACTIONS / "engine-candidate" / "action.yml"


def test_the_core_s_engine_action_is_called_from_one_place_at_one_commit():
    found = [(path.relative_to(ROOT).as_posix(), ref) for path in sorted(GITHUB.rglob("*.yml"))
             for ref in CORE_ACTION.findall(path.read_text(encoding="utf-8"))]
    assert [where for where, _ in found] == [PLACE.relative_to(ROOT).as_posix()], found
    assert re.fullmatch(r"[0-9a-f]{40}", found[0][1]), found


def test_the_core_s_action_is_handed_a_token_only_when_a_candidate_is_named(tmp_path):
    steps = {s["id"]: s for s in _load(PLACE)["runs"]["steps"]}
    for pointer, answer in ((False, "present=no"), (True, "present=yes")):
        tree = tmp_path / answer
        (tree / "ci").mkdir(parents=True)
        if pointer:
            (tree / "ci" / "engine-candidate.json").write_text("{}", encoding="utf-8")
        out = tree / "out"
        out.write_text("", encoding="utf-8")
        done = subprocess.run([_bash(), "-c", steps["pointer"]["run"]], cwd=tree, env={**os.environ, "GITHUB_OUTPUT": out.as_posix()},
                              capture_output=True, text=True, timeout=60)
        assert done.returncode == 0 and out.read_text(encoding="utf-8").strip() == answer, done.stdout + done.stderr
    assert steps["series"]["if"] == "steps.pointer.outputs.present == 'yes'" and steps["series"]["uses"] == "./.github/actions/engine-token"
    assert steps["core"]["with"]["token"] == "${{ steps.series.outputs.token }}"


def test_the_script_writes_the_commit_in_that_place_and_nothing_else(tmp_path):
    script = tmp_path / "scripts" / "pin_engine_candidate.py"
    place = tmp_path / PLACE.relative_to(ROOT)
    script.parent.mkdir(parents=True)
    place.parent.mkdir(parents=True)
    shutil.copy(SCRIPTS / script.name, script)
    shutil.copy(PLACE, place)
    before = place.read_bytes()
    old = CORE_ACTION.findall(before.decode("utf-8"))[0]
    for wrong in ((), ("main",), ("b" * 39,), ("b" * 40, "c" * 40)):
        done = subprocess.run([sys.executable, str(script), *wrong], capture_output=True, text=True, timeout=60)
        assert done.returncode != 0 and place.read_bytes() == before, (wrong, done.stdout)
    done = subprocess.run([sys.executable, str(script), "b" * 40], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert place.read_bytes() == before.replace(old.encode("utf-8"), b"b" * 40)
