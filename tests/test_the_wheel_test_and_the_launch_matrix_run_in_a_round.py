"""Two checks that no job ran before: the test of the built wheel, and the launch matrix on the package that goes out.

THE KNOWN-BAD INPUTS. ``tests/test_build.py`` (the wheel has no duplicate entry, which PyPI rejects) is marked ``slow``, ``addopts`` of pyproject.toml
deselects ``slow``, and no workflow passed ``-m slow``: the case never ran in any round. ``firefox-launch-matrix.yml`` started only by hand or on a push to
main that touched it, so nothing ran it on the packages that went out. A check that no job runs cannot be told from one that passes, and nothing but this
file would notice if either went back to that.

What is held, reading the workflows as text (no YAML library is a dependency of the tests; comment lines are left out):

  * the job ``wheel`` of ``tests.yml`` exists, its matrix has a Linux and a Windows leg and no ``exclude``, neither the job nor a step has
    ``continue-on-error``, one step runs ``python -m pytest tests/test_build.py`` with exactly ``-m slow`` and ``-p no:rerunfailures`` (a rerun turns a
    failing case into a pass) and with ``set -o pipefail`` when it pipes into ``tee``, a later step reads the report that ``tee`` wrote and counts the
    file with ``--collect-only``, and ``gate`` has ``wheel`` in its ``needs`` and fails on its ``failure|cancelled``;
  * ``firefox-launch-matrix.yml`` is called with the built package (``workflow_call`` with ``digests``) by the job ``launch-matrix`` of publish.yml, which
    the job ``upload`` needs: nothing goes out that it did not launch. It runs on a ``pull_request`` that touches the file. Its smoke installs the built
    wheel, a launch skipped or red is red for the call (job ``launched``), and with a built package the core comes from the index only;
  * every workflow that starts on a ``workflow_run`` refuses a publication of a fork: a fork can give a workflow of its own the name ``publish``. The ``if``
    of every job that needs no other, and of every job whose ``if`` reads the conclusion, asks for the conclusion ``success`` AND for
    ``head_repository.full_name == github.repository``;
  * the verdict of the launch matrix is never reused by the key of a round. On the published path ``fetch`` downloads the latest security state (the path of a
    user), which the key does not hold: the same code on another day is another verdict. So every job that calls the matrix sits in a workflow with no ``route``
    job (no reuse), or runs only on a line of the engine, which ``scripts/ci_round.py`` never reuses.
"""
import importlib.util
import re
import shlex
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
TESTS = WORKFLOWS / "tests.yml"
LAUNCH = WORKFLOWS / "firefox-launch-matrix.yml"
PUBLISH = WORKFLOWS / "publish.yml"
LAUNCH_PATH = ".github/workflows/firefox-launch-matrix.yml"
BUILD_FILE = "tests/test_build.py"
JOB = re.compile(r"^  ([\w-]+):\s*$")
PYTEST = re.compile(r"python -m pytest\s+" + re.escape(BUILD_FILE) + r"(?=\s|$)[^\n|]*(\|[^\n]*)?")
SUCCESS = "github.event.workflow_run.conclusion == 'success'"
CONCLUSION = "github.event.workflow_run.conclusion"
GUARD = f"({SUCCESS} && github.event.workflow_run.head_repository.full_name == github.repository)"


def _code(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def job_spans(text: str) -> Dict[str, Tuple[int, int]]:
    """{job name: (start, end) offsets of its lines in ``text``}, for the jobs under ``jobs:``."""
    lines = text.splitlines(keepends=True)
    offsets, at = [], 0
    for line in lines:
        offsets.append(at)
        at += len(line)
    start = next((n for n, line in enumerate(lines) if re.match(r"^jobs:\s*$", line)), None)
    if start is None:
        return {}
    heads = [n for n in range(start + 1, len(lines)) if JOB.match(lines[n])]
    return {JOB.match(lines[h]).group(1): (offsets[h], offsets[heads[k + 1]] if k + 1 < len(heads) else len(text))
            for k, h in enumerate(heads)}


def jobs_of(text: str) -> Dict[str, str]:
    return {name: _code(text[a:b]) for name, (a, b) in job_spans(text).items()}


def block(text: str, key: str, indent: int) -> Optional[str]:
    """The lines under ``<indent spaces><key>:`` (the line itself included), up to the next line indented as much or less; None when absent."""
    lines = _code(text).splitlines()
    head = re.compile(r"^" + " " * indent + re.escape(key) + r":(\s.*)?$")
    for n, line in enumerate(lines):
        if head.match(line):
            end = next((m for m in range(n + 1, len(lines))
                        if lines[m].strip() and len(lines[m]) - len(lines[m].lstrip()) <= indent), len(lines))
            return "\n".join(lines[n:end])
    return None


def values(text: Optional[str], key: str) -> Optional[List[str]]:
    """The list of ``key:`` in a block, in the flow form ``[a, b]`` or the block form ``- a``; None when the key is absent."""
    if text is None:
        return None
    lines = text.splitlines()
    for n, line in enumerate(lines):
        m = re.match(r"^(\s*)" + re.escape(key) + r":\s*(.*)$", line)
        if not m:
            continue
        rest = m.group(2).strip()
        if rest.startswith("["):
            return [v.strip().strip("'\"") for v in rest.strip("[]").split(",") if v.strip()]
        if rest:
            return [rest.strip("'\"")]
        out = []
        for item in lines[n + 1:]:
            i = re.match(r"^\s*-\s*(.+)$", item)
            if not i:
                break
            out.append(i.group(1).strip().strip("'\""))
        return out
    return None


def _options(args: List[str], flag: str) -> List[str]:
    return [args[i + 1] for i, a in enumerate(args[:-1]) if a == flag]


def wheel_problems(tests_yml: str) -> List[str]:
    """What is wrong with the job that runs the test of the built wheel in this text of tests.yml (empty: nothing)."""
    jobs = jobs_of(tests_yml)
    body = jobs.get("wheel")
    if body is None:
        return [f"tests.yml has no job `wheel`: no job runs {BUILD_FILE}, which `addopts` deselects as slow"]
    out = []
    legs = values(body, "os") or []
    for system in ("ubuntu", "windows"):
        if not any(leg.startswith(system) for leg in legs):
            out.append(f"the matrix of the job is {legs}: it has no {system} leg")
    if re.search(r"^\s*exclude:", body, re.M):
        out.append("the matrix of the job has an `exclude`: a leg could be dropped")
    for line in body.splitlines():
        m = re.match(r"^\s*continue-on-error:\s*(.*)$", line)
        if m and m.group(1).strip() not in ("false", ""):
            out.append(f"the job holds `{line.strip()}`: the test could fail without failing the job")
    runs = list(PYTEST.finditer(body))
    if len(runs) != 1:
        out.append(f"the job has {len(runs)} pytest commands on {BUILD_FILE}, not one")
        return out
    run = runs[0]
    args = shlex.split(run.group(0).split("|", 1)[0])
    marks = [m for m in _options(args, "-m") if m != "pytest"]
    if marks != ["slow"]:
        out.append(f"the pytest command selects {marks} with -m, not exactly ['slow']: `addopts` deselects the test of the wheel")
    if "no:rerunfailures" not in _options(args, "-p"):
        out.append("the pytest command does not pass `-p no:rerunfailures`: a rerun would turn a failing case into a pass")
    report = None
    if run.group(1):
        if "set -o pipefail" not in body[:run.start()]:
            out.append("the pytest command pipes into another program without `set -o pipefail` before it: the step takes that program's exit code")
        tee = re.search(r"tee\s+(\S+)", run.group(1))
        report = tee.group(1) if tee else None
    after = body[run.end():]
    if report is None or report not in after or "--collect-only" not in after or BUILD_FILE not in after:
        out.append("no step after the test reads its report and counts the file with --collect-only: a deselected or skipped test would be green")
    gate = jobs.get("gate") or ""
    if "wheel" not in (values(gate, "needs") or []):
        out.append("the job `wheel` is not in the `needs` of `gate`: its verdict is not the one required")
    if not re.search(r'case "\$\{\{ needs\.wheel\.result \}\}" in\s*\n\s*failure\|cancelled\)[^\n]*exit 1', gate):
        out.append("`gate` has no arm that exits 1 on `failure|cancelled` of `needs.wheel.result`: it would pass with the job red")
    return out


def launch_matrix_problems(launch_yml: str, tests_yml: str) -> List[str]:
    """What is wrong with the way these texts of firefox-launch-matrix.yml and tests.yml launch the package that goes out (empty: nothing)."""
    out = []
    on = block(launch_yml, "on", 0) or block(launch_yml, '"on"', 0)
    if block(block(on or "", "workflow_call", 2) or "", "digests", 6) is None:
        out.append("the matrix is not called with `digests`: it cannot launch the built package before the upload")
    pull = block(on or "", "pull_request", 2)
    if pull is None:
        out.append("the matrix does not start on a `pull_request`: a change of its own file is not proved before it lands")
    else:
        paths = values(pull, "paths")
        if paths is not None and LAUNCH_PATH not in paths:
            out.append(f"the `pull_request` paths are {paths}, without {LAUNCH_PATH}: a change of the file does not start it")
    round_ = jobs_of(tests_yml)
    call = round_.get("launch-matrix") or ""
    if "uses: ./" + LAUNCH_PATH not in call or "digests: ${{ needs.build.outputs.digests }}" not in call:
        out.append("tests.yml does not call the matrix with the digests of its build")
    if "launch-matrix" not in (values(round_.get("gate") or "", "needs") or []):
        out.append("the `gate` of tests.yml does not need `launch-matrix`: the verdict would be signed without the launches")
    jobs = jobs_of(launch_yml)
    smoke = jobs.get("smoke") or ""
    if "uses: ./.github/actions/built-wheel" not in smoke or 'pip install "$BUILT_WHEEL"' not in smoke:
        out.append("the smoke does not install the built wheel: it would launch the checkout, not what goes out")
    launched = jobs.get("launched") or ""
    if (values(launched, "needs") != ["smoke"] or "if: always() && inputs.digests != ''" not in launched
            or 'test "$SMOKE" = success' not in launched):
        out.append("no job is red when the launches of a built package were skipped: the call would be green without them")
    if ("from-branch: ${{ startsWith(github.ref, 'refs/heads/engine/') || (inputs.digests == '' &&"
            not in (jobs.get("core-on-index") or "")):
        out.append("a built package may take its core from a branch: a user's install takes it from the index")
    return out


ENGINE_LINE_ONLY = "    if: startsWith(github.ref, 'refs/heads/engine/') && "


def launch_reuse_problems(workflows: Dict[str, str], mode_of) -> List[str]:
    """How a verdict of the launch matrix could stand for a later run of the same code, in {file name: text} with ``mode_of`` of the round (empty: no way)."""
    out, called = [], 0
    for file, text in sorted(workflows.items()):
        jobs = jobs_of(text)
        for name, body in jobs.items():
            if "uses: ./" + LAUNCH_PATH not in body:
                continue
            called += 1
            condition = next((line for line in body.splitlines() if line.startswith("    if:")), "")
            if "route" in jobs and (not condition.startswith(ENGINE_LINE_ONLY) or "||" in condition):
                out.append(f"{file}: the job `{name}` can run in a round that is reused later: its `if` is not `startsWith(github.ref, 'refs/heads/engine/') && ...`")
    if not called:
        out.append("no workflow calls the matrix: this check reads nothing")
    for event in ("push", "merge_group", "workflow_dispatch"):
        # 5 stands for a green run that judged the same key: the same code, whatever security state is served today.
        mode = mode_of(event, "refs/heads/engine/firefox-99", False, 5)
        if mode != "full":
            out.append(f"a {event} round of a line of the engine is `{mode}` with a green run of the same key: the matrix would not launch again")
    return out


def _mode_of():
    spec = importlib.util.spec_from_file_location("ci_round", ROOT / "scripts" / "ci_round.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.mode_of


def fork_guard_problems(workflows: Dict[str, str]) -> List[str]:
    """What, in {file name: text}, would run on a `workflow_run` that a fork started (empty: nothing)."""
    out = []
    for file, text in sorted(workflows.items()):
        on = block(text, "on", 0) or block(text, '"on"', 0)
        if block(on or "", "workflow_run", 2) is None:
            continue
        for name, body in jobs_of(text).items():
            condition = next((line for line in body.splitlines() if line.startswith("    if:")), "")
            needs_none = not re.search(r"^    needs:", body, re.M)
            if (needs_none or CONCLUSION in condition) and GUARD not in condition:
                out.append(f"{file}: the `if` of the job `{name}` lacks `{GUARD}`: a publication of a fork would start it")
    return out


def _workflows() -> Dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(WORKFLOWS.iterdir()) if p.suffix in (".yml", ".yaml")}


def test_the_tests_workflow_runs_the_slow_test_of_the_wheel_on_linux_and_windows_behind_the_gate():
    problems = wheel_problems(TESTS.read_text(encoding="utf-8"))
    assert not problems, f"tests.yml does not run {BUILD_FILE} in a round:\n  " + "\n  ".join(problems)


def test_the_launch_matrix_launches_the_built_package_before_the_upload_and_on_a_change_of_its_file():
    problems = launch_matrix_problems(LAUNCH.read_text(encoding="utf-8"), TESTS.read_text(encoding="utf-8"))
    assert not problems, "firefox-launch-matrix.yml does not run on what goes out:\n  " + "\n  ".join(problems)


def _break(text: str, job: Optional[str], old: str, new: str) -> str:
    a, b = job_spans(text)[job] if job else (0, len(text))
    region = text[a:b]
    assert region.count(old) == 1, f"the text this case breaks is no longer there once ({old!r})"
    return text[:a] + region.replace(old, new) + text[b:]


WHEEL_BREAKS = {
    "the job is gone": (None, "\n  wheel:\n", "\n  wheel-gone:\n"),
    "the matrix has no Windows leg": ("wheel", "os: [ubuntu-latest, windows-latest]", "os: [ubuntu-latest]"),
    "the matrix has no Linux leg": ("wheel", "os: [ubuntu-latest, windows-latest]", "os: [windows-latest]"),
    "the job may fail without failing the round": ("wheel", "    timeout-minutes: 10\n", "    timeout-minutes: 10\n    continue-on-error: true\n"),
    "pytest runs without -m slow": ("wheel", " -m slow", ""),
    "pytest selects what is not slow": ("wheel", " -m slow", " -m 'not slow'"),
    "pytest reruns a failing case": ("wheel", " -p no:rerunfailures |", " |"),
    "tee takes the exit code of pytest": ("wheel", "set -o pipefail", "true"),
    "nothing counts the file after the test": ("wheel", '"--collect-only", ', ""),
    "the gate does not wait for the job": ("gate", "unit, wheel, docs-api", "unit, docs-api"),
    "the gate passes a failed job": ("gate", 'case "${{ needs.wheel.result }}" in', 'case "${{ needs.unit.result }}${{ needs.wheel.result }}x" in'),
}


@pytest.mark.parametrize("what", sorted(WHEEL_BREAKS))
def test_the_wheel_check_is_red_on_each_way_to_lose_the_job(what):
    job, old, new = WHEEL_BREAKS[what]
    broken = _break(TESTS.read_text(encoding="utf-8"), job, old, new)
    assert wheel_problems(broken), f"the check stays green when {what}"


_PULL = "  pull_request:\n    paths:\n      - '.github/workflows/firefox-launch-matrix.yml'\n"
LAUNCH_BREAKS = {
    "the matrix cannot be called": (LAUNCH, None, "  workflow_call:\n", "  workflow_gone:\n"),
    "the round does not call it": (TESTS, "launch-matrix", "uses: ./.github/workflows/firefox-launch-matrix.yml", "uses: ./.github/workflows/fakeweb.yml"),
    "the gate does not wait for it": (TESTS, "gate", "[build, real-sites, launch-matrix,", "[build, real-sites,"),
    "no pull_request": (LAUNCH, None, _PULL, ""),
    "the pull_request is on another path": (LAUNCH, None, _PULL, "  pull_request:\n    paths:\n      - 'README.md'\n"),
    "the smoke installs the checkout": (LAUNCH, "smoke", 'pip install "$BUILT_WHEEL"', "pip install ."),
    "skipped launches are green": (LAUNCH, "launched", 'test "$SMOKE" = success', 'test "$SMOKE" != failure'),
    "the core may come from a branch": (LAUNCH, "core-on-index", "inputs.digests == '' && ", ""),
}


@pytest.mark.parametrize("what", sorted(LAUNCH_BREAKS))
def test_the_launch_matrix_check_is_red_on_each_way_to_lose_its_events(what):
    file, job, old, new = LAUNCH_BREAKS[what]
    texts = {LAUNCH: LAUNCH.read_text(encoding="utf-8"), TESTS: TESTS.read_text(encoding="utf-8")}
    texts[file] = _break(texts[file], job, old, new)
    assert launch_matrix_problems(texts[LAUNCH], texts[TESTS]), f"the check stays green when {what}"


def test_every_workflow_started_by_another_refuses_a_publication_of_a_fork():
    workflows = _workflows()
    problems = fork_guard_problems(workflows)
    assert not problems, "a workflow that starts after another one trusts a fork:\n  " + "\n  ".join(problems)


_AFTER = ("on:\n  workflow_run:\n    workflows: [publish]\n    types: [completed]\njobs:\n"
          "  first:\n    if: " + GUARD + "\n    runs-on: ubuntu-latest\n"
          "  after:\n    needs: first\n    if: " + GUARD + " && always()\n    runs-on: ubuntu-latest\n")
FORK_BREAKS = {
    "the job that needs no other": ("first", "    if: " + GUARD + "\n", "    if: " + SUCCESS + "\n"),
    "the job that reads the conclusion": ("after", GUARD, SUCCESS),
    "a job with no if at all": ("first", "    if: " + GUARD + "\n", ""),
}


@pytest.mark.parametrize("what", sorted(FORK_BREAKS))
def test_the_fork_check_is_red_when_a_job_loses_its_guard(what):
    job, old, new = FORK_BREAKS[what]
    assert not fork_guard_problems({"after.yml": _AFTER})
    assert fork_guard_problems({"after.yml": _break(_AFTER, job, old, new)}), f"the check stays green when {what} loses its guard"


def test_the_fork_check_is_red_on_a_new_workflow_with_no_guard():
    new = ("on:\n  workflow_run:\n    workflows: [publish]\n    types: [completed]\n"
           "jobs:\n  go:\n    runs-on: ubuntu-latest\n    steps:\n      - run: 'true'\n")
    assert fork_guard_problems({"new.yml": new}), "the check stays green on a new workflow with no guard"


def test_a_verdict_of_the_launch_matrix_is_never_reused():
    problems = launch_reuse_problems(_workflows(), _mode_of())
    assert not problems, "the launch matrix downloads a security state the key does not hold, so its verdict is never reused:\n  " + "\n  ".join(problems)


REUSE_BREAKS = {
    "the job runs in every full round": ("startsWith(github.ref, 'refs/heads/engine/') && !cancelled()", "!cancelled()"),
    "the job runs on a line or anywhere else": ("startsWith(github.ref, 'refs/heads/engine/') && !cancelled()",
                                                "startsWith(github.ref, 'refs/heads/engine/') || !cancelled()"),
}


@pytest.mark.parametrize("what", sorted(REUSE_BREAKS))
def test_the_reuse_check_is_red_when_the_matrix_may_run_in_a_round_that_is_reused(what):
    old, new = REUSE_BREAKS[what]
    workflows = _workflows()
    workflows[TESTS.name] = _break(workflows[TESTS.name], "launch-matrix", old, new)
    assert launch_reuse_problems(workflows, _mode_of()), f"the check stays green when {what}"


def test_the_reuse_check_is_red_when_a_line_of_the_engine_is_reused():
    def reuses(event, ref, short, proof):
        return "reuse" if proof else "full"

    assert launch_reuse_problems(_workflows(), reuses), "the check stays green on a round rule that reuses a line of the engine"
