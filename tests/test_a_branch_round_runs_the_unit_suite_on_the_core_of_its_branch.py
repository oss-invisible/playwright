"""On a branch round the unit suite runs on GitHub even when the core this repository pins is not on the package index yet.

The rule (no network, no browser: the workflow files are read, and the script of the probe and the script of the core branch are run on stand-ins):

* `core-on-index.yml` answered "red" for a pin that the index lacks while the project is on it (pin 75.90.0, index up to 74.88.0), so `unit` and the
  jobs that install this package were skipped and the suite never ran for such a branch. On a branch round (a pull request, or a push or a manual run of
  any branch but main; tests.yml passes `from-branch`) the same case is not red: the core is built from the branch of oss-invisible/core with the SAME
  NAME as this one, or from the one a `core-ref: <branch>` line of the pull request's body declares (the grammar and the checks of the core's own
  `wrapper-ref:` line), and the wheel must build EXACTLY the pin; another version, or no such core branch, is red and says which.
* The unit job (both systems) and the six other jobs that install the package (the `wheel` job, which builds this package's own wheel, is one) install that wheel BEFORE the package, so the pin is satisfied without
  the index.
* Every workflow that calls `core-on-index.yml` (tests.yml, e2e.yml, fakeweb.yml, firefox-launch-matrix.yml) passes `from-branch` and its own `caller`: a caller
  that does not is a workflow that is red, or skipped, for a whole branch round whose pin is not on the index (fakeweb.yml was: the walks of the fake web never
  ran on a branch). fakeweb.yml and firefox-launch-matrix.yml install the wheel before the package, as the jobs of tests.yml and e2e.yml do.
* What stays red: a push to main, and publish.yml, which asks the index itself and does not call this. user-install.yml calls nothing of it: it proves the
  installation from the index, on purpose.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
ACTION = ROOT / ".github" / "actions" / "core-from-branch" / "action.yml"
SCRIPT = ROOT / "scripts" / "ci_core_branch.py"
USE_ACTION = "./.github/actions/core-from-branch"
JOBS_THAT_INSTALL = ("unit", "unit-first", "wheel", "finished-task", "english", "claims", "way-in", "install-job", "docs-api")


def _text(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def _job(text, name):
    """The block of the job `name` of a workflow text: from its line (two spaces of indent) to the next job, a line of the same indent that names one."""
    m = re.search(r"^  %s:[ ]*\n" % re.escape(name), text, re.M)
    assert m, "no job %r" % name
    nxt = re.search(r"^  [A-Za-z0-9_-]+:[ ]*\n", text[m.end():], re.M)
    return text[m.start():m.end() + nxt.start()] if nxt else text[m.start():]


def _steps(job):
    """The steps of a job block, each as its text without the leading dash (a step starts with six spaces and a dash)."""
    return re.split(r"(?m)^      - ", job)[1:]


def _script():
    assert SCRIPT.is_file(), "scripts/ci_core_branch.py is missing: nothing chooses and checks the core of a branch round"
    spec = importlib.util.spec_from_file_location("ci_core_branch_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------------------------------------- the wiring of the workflows


def test_the_branch_round_asks_for_the_core_of_its_branch_and_main_does_not():
    call = _job(_text("tests.yml"), "core-on-index")
    assert "uses: ./.github/workflows/core-on-index.yml" in call
    m = re.search(r"^      from-branch: (.*)$", call, re.M)
    assert m and "github.event_name == 'pull_request'" in m.group(1) and "github.ref != 'refs/heads/main'" in m.group(1), (
        "tests.yml must pass `from-branch` for a pull request and for any ref but main (a push to main keeps the index as the only source): %r" % (m and m.group(1)))
    on = _text("core-on-index.yml")
    declared = on[on.index("      from-branch:\n"):on.index("    outputs:\n")]
    assert re.search(r"^        type: boolean$", declared, re.M) and re.search(r"^        default: false$", declared, re.M), (
        "an input that is not given must mean the index alone: %r" % declared)
    assert "FROM_BRANCH: ${{ inputs.from-branch }}" in on


def test_the_release_keeps_the_index_as_the_only_source():
    release = _text("publish.yml")
    assert "core-on-index" not in release and "from-branch" not in release and "core-from-branch" not in release and "uses: ./.github/workflows/tests.yml" not in release, (
        "publish.yml asks the index itself and is not a branch round")
    step = release[release.index("- name: the pinned invisible-core is ON THE INDEX"):]
    step = step[:step.index("\n      - name:", 10)]
    assert 'pypi.org/pypi/invisible-core/$WANT/json' in step and "is not on the index (HTTP $CODE)" in step and "exit 1" in step, (
        "the release must stay red on a pin that is not on the index")


def test_the_job_that_builds_the_core_of_the_branch_checks_the_version_before_it_hands_the_wheel_on():
    job = _job(_text("core-on-index.yml"), "from-branch")
    assert "    needs: probe\n" in job and "    if: needs.probe.outputs.source == 'branch'\n" in job, "the job runs on a branch round that needs the core of its branch, and only then"
    steps = _steps(job)

    def at(needle):
        found = [i for i, s in enumerate(steps) if needle in s]
        assert len(found) == 1, "the job has %d step(s) with %r, one is expected" % (len(found), needle)
        return found[0]

    resolve, build, check, upload = at("ci_core_branch.py resolve"), at("pip wheel --no-deps"), at("ci_core_branch.py check-wheel"), at("actions/upload-artifact@")
    assert resolve < build < check < upload, "the order is: choose the branch, build, check the version, only then upload the wheel"
    core = steps[at("repository: oss-invisible/core")]
    assert "ref: ${{ steps.which.outputs.sha }}" in core, "the core is checked out at the commit the script resolved, not at a name that can move"
    assert "PR_BODY: ${{ github.event.pull_request.body }}" in steps[resolve], "the body reaches the script through env"
    assert job.count("github.event.pull_request.body") == 1, "the body is untrusted: it appears once, in `env:`, never in an interpolation in a `run:`"
    assert "PIN: ${{ needs.probe.outputs.pin }}" in steps[check]
    assert "name: ${{ needs.probe.outputs.artifact }}" in steps[upload] and "if-no-files-found: error" in steps[upload]


def _waits_for_the_core(name, job):
    needs = re.search(r"^    needs: \[(.*)\]$", job, re.M)
    assert needs and "core-on-index" in needs.group(1).split(", "), "job %s does not wait for the core of the round" % name


def test_the_unit_job_installs_the_built_wheel_before_the_package_on_both_systems():
    unit = _job(_text("tests.yml"), "unit")
    assert ("    if: needs.short.result == 'success' && !cancelled() && needs.route.outputs.mode == 'full' && needs.core-on-index.outputs.available == 'true'\n" in unit), (
        "unit runs on `available`, which a branch round answers `true` when the core comes from the branch")
    assert "os: [ubuntu-latest, windows-latest]" in unit
    _install_comes_after_the_wheel("unit", unit)


def _install_comes_after_the_wheel(name, job):
    steps = _steps(job)
    wheel = [i for i, s in enumerate(steps) if ("uses: " + USE_ACTION) in s]
    assert len(wheel) == 1, "job %s has %d step(s) that install the wheel of the core branch, one is expected" % (name, len(wheel))
    assert "artifact: ${{ needs.core-on-index.outputs.artifact }}" in steps[wheel[0]]
    installs = [i for i, s in enumerate(steps) if re.search(r"pip install -e", s)]
    assert installs, "job %s no longer installs the package: update this test with it" % name
    assert wheel[0] < installs[0], "job %s installs the package (step %d) before the wheel of the core branch (step %d): the pin would be asked of the index" % (name, installs[0], wheel[0])
    setups = [i for i, s in enumerate(steps) if "uses: actions/setup-python@" in s]
    assert setups and setups[0] < wheel[0], "job %s installs the wheel before Python is set up" % name


def test_every_other_job_that_installs_the_package_gets_the_same_wheel_first():
    text = _text("tests.yml")
    for name in JOBS_THAT_INSTALL:
        _waits_for_the_core(name, _job(text, name))
        _install_comes_after_the_wheel(name, _job(text, name))
    # `build` builds the package of the tree instead of installing it: the action comes first all the same, for the pin of a round asked for with `core_ref`
    _waits_for_the_core("build", _job(text, "build"))
    steps = _steps(_job(text, "build"))
    wheel = [i for i, s in enumerate(steps) if ("uses: " + USE_ACTION) in s]
    built = [i for i, s in enumerate(steps) if "run: python -m build" in s]
    assert len(wheel) == 1 and len(built) == 1 and wheel[0] < built[0], "build makes the package after the wheel of the core branch is installed"
    assert "artifact: ${{ needs.core-on-index.outputs.artifact }}" in steps[wheel[0]]
    jobs = re.findall(r"^  ([A-Za-z0-9_-]+):[ ]*\n", text, re.M)
    others = [n for n in jobs if n not in JOBS_THAT_INSTALL + ("build",) and "core-on-index" in _job(text, n).split("    steps:")[0]
              and _installs_without_the_wheel(_job(text, n))]
    assert others == [], "jobs of tests.yml that wait for core-on-index, install with pip and get no wheel of the core branch: %s" % others


def _installs_without_the_wheel(job):
    """Whether a step of the job installs with pip and no step before it installed the wheel of the core branch of this round."""
    for step in _steps(job):
        if ("uses: " + USE_ACTION) in step and "artifact: ${{ needs.core-on-index.outputs.artifact }}" in step:
            return False
        if "pip install" in step:
            return True
    return False


_WHEEL = "      - uses: %s\n        with:\n          artifact: ${{ needs.core-on-index.outputs.artifact }}\n" % USE_ACTION
_TOOL = "      - run: python -m pip install uv\n"


@pytest.mark.parametrize("steps, without", [(_WHEEL + _TOOL, False), (_TOOL, True), (_TOOL + _WHEEL, True),
                                            ("      - uses: %s\n" % USE_ACTION + _TOOL, True), (_WHEEL, False)],
                         ids=["wheel-first", "no-wheel", "wheel-after", "wheel-of-nothing", "no-install"])
def test_a_job_that_installs_before_the_wheel_of_the_round_is_named(steps, without):
    assert _installs_without_the_wheel("    needs: [core-on-index]\n    steps:\n" + steps) is without


def test_the_install_lab_installs_the_package_so_a_round_without_a_pointer_has_the_core_of_the_pin():
    """core-from-branch installs nothing when the pin is on the index, and the engine action acts only on a line round: the job installs the package itself."""
    steps = _steps(_job(_text("install-lab.yml"), "download"))
    wheel = [i for i, s in enumerate(steps) if ("uses: " + USE_ACTION) in s]
    installs = [i for i, s in enumerate(steps) if re.search(r"(?m)^\s+python -m pip install -e \.\s*$", s)]
    tests = [i for i, s in enumerate(steps) if "python -m pytest" in s]
    assert installs, "install-lab installs no package: on a round without an engine pointer its test process has no invisible_core"
    assert wheel and wheel[0] < installs[0] < tests[0], "install-lab installs the package after the wheel of the core branch and before the tests"


CALL = "uses: ./.github/workflows/core-on-index.yml"
BRANCH_EXPRESSION = ("github.event_name == 'pull_request'", "github.ref != 'refs/heads/main'")


def caller_problems(name, text):
    """One line for each job of the workflow `text` that calls core-on-index.yml without `from-branch` (a pull request, or any ref but main) or without a `caller`."""
    problems = []
    for job in re.findall(r"^  ([A-Za-z0-9_-]+):[ ]*\n", text, re.M):
        block = _job(text, job)
        if CALL not in block:
            continue
        m = re.search(r"^      from-branch: (.*)$", block, re.M)
        if not (m and all(part in m.group(1) for part in BRANCH_EXPRESSION)):
            problems.append("%s: job %s calls core-on-index.yml without `from-branch: ${{ github.event_name == 'pull_request' || github.ref != 'refs/heads/main' }}`: "
                            "on a branch whose pin is not on the index its jobs are red or skipped, and nothing it runs is measured" % (name, job))
        if not re.search(r"^      caller: [a-z][a-z0-9-]*$", block, re.M):
            problems.append("%s: job %s calls core-on-index.yml without a `caller: <name>` of its own (the artifact of the wheel is named by it: two callers of a round collide on a 409)" % (name, job))
    return problems


def test_every_workflow_that_calls_core_on_index_asks_for_the_core_of_its_branch_with_a_caller_of_its_own():
    callers = {}
    problems = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        if CALL not in text:
            continue
        problems += caller_problems(path.name, text)
        callers[path.name] = re.findall(r"^      caller: (\S+)$", text, re.M)
    assert {"tests.yml", "e2e.yml", "fakeweb.yml", "firefox-launch-matrix.yml"} <= set(callers), "the callers of core-on-index.yml changed: %s" % sorted(callers)
    assert "user-install.yml" not in callers and "publish.yml" not in callers, "user-install.yml and publish.yml take the core from the index, on purpose: %s" % sorted(callers)
    names = [c for found in callers.values() for c in found]
    assert len(names) == len(set(names)), "two callers share a `caller` name: %s" % callers
    assert not problems, "\n".join(problems)


def test_a_call_of_core_on_index_without_from_branch_or_a_caller_is_named_and_one_with_both_is_not():
    bad_no_branch = "jobs:\n  core-on-index:\n    uses: ./.github/workflows/core-on-index.yml\n\n  walk:\n    runs-on: x\n"
    bad_main_only = "jobs:\n  core-on-index:\n    uses: ./.github/workflows/core-on-index.yml\n    with:\n      from-branch: ${{ github.event_name == 'pull_request' }}\n      caller: a\n"
    bad_no_caller = ("jobs:\n  core-on-index:\n    uses: ./.github/workflows/core-on-index.yml\n    with:\n"
                     "      from-branch: ${{ github.event_name == 'pull_request' || github.ref != 'refs/heads/main' }}\n\n  walk:\n    runs-on: x\n")
    good = ("jobs:\n  core-on-index:\n    uses: ./.github/workflows/core-on-index.yml\n    with:\n"
            "      from-branch: ${{ github.event_name == 'pull_request' || github.ref != 'refs/heads/main' }}\n      caller: a\n\n  walk:\n    runs-on: x\n")
    assert len(caller_problems("x.yml", bad_no_branch)) == 2
    assert len(caller_problems("x.yml", bad_main_only)) == 1 and "from-branch" in caller_problems("x.yml", bad_main_only)[0]
    assert len(caller_problems("x.yml", bad_no_caller)) == 1 and "caller" in caller_problems("x.yml", bad_no_caller)[0]
    assert caller_problems("x.yml", good) == []
    assert caller_problems("x.yml", "jobs:\n  walk:\n    runs-on: x\n") == []


def test_fakeweb_and_the_launch_matrix_install_the_wheel_of_the_core_branch_first():
    for name, install, jobs in (("fakeweb.yml", 'pip install ".[dev]"', ("walk",)), ("firefox-launch-matrix.yml", "pip install .", ("smoke",))):
        text = _text(name)
        for job_name in jobs:
            job = _job(text, job_name)
            steps = _steps(job)
            wheel = [i for i, s in enumerate(steps) if ("uses: " + USE_ACTION) in s]
            assert len(wheel) == 1, "%s: job %s has %d step(s) that install the wheel of the core branch, one is expected" % (name, job_name, len(wheel))
            assert "artifact: ${{ needs.core-on-index.outputs.artifact }}" in steps[wheel[0]], (name, job_name)
            assert re.search(r"^    needs:.*\bcore-on-index\b", job, re.M), "%s: job %s reads the artifact of core-on-index without waiting for it" % (name, job_name)
            installs = [i for i, s in enumerate(steps) if install in s]
            assert installs and wheel[0] < installs[0], "%s: job %s installs the package (step %s) before the wheel of the core branch (step %d)" % (name, job_name, installs[:1], wheel[0])
            setups = [i for i, s in enumerate(steps) if "uses: actions/setup-python@" in s]
            assert setups and setups[0] < wheel[0], "%s: job %s installs the wheel before Python is set up" % (name, job_name)


def test_every_job_of_e2e_that_installs_the_package_gets_the_wheel_of_the_core_branch_first():
    text = _text("e2e.yml")
    call = _job(text, "core-on-index")
    m = re.search(r"^      from-branch: (.*)$", call, re.M)
    assert m and "github.event_name == 'pull_request'" in m.group(1) and "github.ref != 'refs/heads/main'" in m.group(1), (
        "e2e.yml must pass `from-branch` as tests.yml does, or every e2e job is skipped on a branch whose pin is not on the index: %r" % (m and m.group(1)))
    assert re.search(r"^      caller: e2e$", call, re.M), "e2e.yml names itself as the caller: its wheel has its own artifact name (tests.yml and e2e.yml run in the same round)"
    assert re.search(r"^      caller: tests$", _job(_text("tests.yml"), "core-on-index"), re.M), "tests.yml names itself as the caller"
    jobs = re.findall(r"^  ([A-Za-z0-9_-]+):[ ]*\n", text, re.M)
    installing = [n for n in jobs if re.search(r'pip install "\.\[dev\]"', _job(text, n))]
    assert len(installing) >= 13, "e2e.yml installs the package in 13 jobs: %s" % installing
    for name in installing:
        job = _job(text, name)
        steps = _steps(job)
        wheel = [i for i, s in enumerate(steps) if ("uses: " + USE_ACTION) in s]
        assert len(wheel) == 1, "job %s has %d step(s) that install the wheel of the core branch, one is expected" % (name, len(wheel))
        assert "artifact: ${{ needs.core-on-index.outputs.artifact }}" in steps[wheel[0]], name
        assert re.search(r"^    needs:.*\bcore-on-index\b", job, re.M), "job %s reads the artifact of core-on-index without waiting for it" % name
        installs = [i for i, s in enumerate(steps) if 'pip install ".[dev]"' in s]
        assert wheel[0] < installs[0], "job %s installs the package (step %d) before the wheel of the core branch (step %d): the pin would be asked of the index" % (name, installs[0], wheel[0])
        setups = [i for i, s in enumerate(steps) if "uses: actions/setup-python@" in s]
        assert setups and setups[0] < wheel[0], "job %s installs the wheel before Python is set up" % name


def test_the_installing_action_reads_the_artifact_of_the_round_and_does_nothing_without_one():
    assert ACTION.is_file(), ".github/actions/core-from-branch/action.yml is missing"
    text = ACTION.read_text(encoding="utf-8")
    assert "using: composite" in text
    steps = re.split(r"(?m)^    - ", text)[1:]
    assert len(steps) == 2 and all(s.startswith("if: inputs.artifact != ''\n") for s in steps), "with no artifact (the pin is on the index) the action changes nothing"
    # the download is the script that reads the error and tries again on a dropped connection (tests/test_the_download_of_the_core_wheel_is_tried_again_only_when_the_network_dropped_it.py)
    assert "bash scripts/ci_download_artifact.sh" in steps[0] and "ARTIFACT: ${{ inputs.artifact }}" in steps[0] and "RUN_ID: ${{ github.run_id }}" in steps[0]
    assert "python -m pip install" in steps[1] and "invisible_core-*.whl" in steps[1] and "--no-deps" not in steps[1], (
        "the wheel is installed with its dependencies, from the index: only the core itself is not there")
    assert "shell: bash" in steps[1]


# ---------------------------------------------------------------------------------------------------------- the probe, run on a stand-in index

_PRELUDE = '''
import io, json, sys, urllib.error, urllib.request

_ANSWER = json.loads(sys.argv.pop(1))


class _Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _urlopen(req, timeout=None):
    if _ANSWER is None:
        raise urllib.error.HTTPError(req.full_url, 404, "not found", {}, None)
    return _Reply(json.dumps({"versions": _ANSWER}).encode())


urllib.request.urlopen = _urlopen
'''


def _probe_script():
    text = _text("core-on-index.yml")
    m = re.search(r"python - <<'PY'\n(.*?)\n\s*PY\n", text, re.S)
    assert m, "the probe step has no python script"
    return textwrap.dedent(m.group(1)) + "\n"


def _run_probe(tmp_path, index, from_branch, attempt="1"):
    """Run the probe of core-on-index.yml with a pin of 75.90.0 against an index that lists ``index`` (None: the project is not on it)."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\ndependencies = ["invisible_core==75.90.0"]\n', encoding="utf-8")
    (tmp_path / "probe.py").write_text(_PRELUDE + _probe_script(), encoding="utf-8")
    out, summary = tmp_path / "output.txt", tmp_path / "summary.txt"
    for f in (out, summary):
        f.write_text("", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "FROM_BRANCH"))}
    env.update(GITHUB_OUTPUT=str(out), GITHUB_STEP_SUMMARY=str(summary), GITHUB_RUN_ATTEMPT=attempt, FROM_BRANCH="true" if from_branch else "false")
    done = subprocess.run([sys.executable, str(tmp_path / "probe.py"), json.dumps(index)], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    values = {}
    for line in out.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        values[key] = value
    return done, values, summary.read_text(encoding="utf-8")


def test_a_pin_the_index_lacks_is_red_unless_the_round_is_a_branch_round(tmp_path):
    done, values, _ = _run_probe(tmp_path, ["74.87.0", "74.88.0"], from_branch=False)
    assert done.returncode == 1 and "NOT the publish window" in done.stdout, (
        "main and every caller that does not pass from-branch stay red on a pin the index lacks: exit %s, %s" % (done.returncode, done.stdout[-400:]))
    assert values.get("available") != "true" and values.get("source") != "branch", values


def test_a_branch_round_takes_the_core_of_its_branch_when_the_pin_is_not_on_the_index(tmp_path):
    done, values, summary = _run_probe(tmp_path, ["74.87.0", "74.88.0"], from_branch=True, attempt="3")
    assert done.returncode == 0, "a branch round is not red because the pin is not on the index yet: %s%s" % (done.stdout[-400:], done.stderr[-400:])
    assert values.get("available") == "true" and values.get("source") == "branch" and values.get("artifact") == "core-wheel-3" and values.get("pin") == "75.90.0", (
        "the artifact name carries the run attempt (a re-run of the jobs must not meet the name of the first attempt, upload-artifact v4 answers 409): %s" % values)
    assert "75.90.0" in summary and "from-branch" in summary, "the run summary says where the core comes from: %r" % summary


def test_the_artifact_of_the_wheel_names_the_workflow_that_asks_for_it(tmp_path, monkeypatch):
    monkeypatch.setenv("CALLER", "e2e")
    done, values, _ = _run_probe(tmp_path, ["74.87.0", "74.88.0"], from_branch=True, attempt="2")
    assert done.returncode == 0 and values.get("artifact") == "core-wheel-e2e-2", (
        "tests.yml and e2e.yml call core-on-index.yml in the same run: with one name the second upload answers 409: %s" % values)


def test_a_pin_the_index_has_is_the_index_on_a_branch_round_too(tmp_path):
    done, values, _ = _run_probe(tmp_path, ["74.88.0", "75.90.0"], from_branch=True)
    assert done.returncode == 0 and values.get("available") == "true" and values.get("source") == "index" and values.get("artifact") == "", (
        "a pin that is on the index is installed from the index, on a branch round as on main: %s" % values)


def test_a_project_that_is_not_on_the_index_at_all_is_a_skip_for_main_and_a_branch_for_a_branch_round(tmp_path):
    (tmp_path / "main").mkdir()
    done, values, _ = _run_probe(tmp_path / "main", None, from_branch=False)
    assert done.returncode == 0 and values.get("available") == "false" and values.get("source") == "index", "the publish window is a skip, as before: %s" % values
    (tmp_path / "branch").mkdir()
    done, values, _ = _run_probe(tmp_path / "branch", None, from_branch=True)
    assert done.returncode == 0 and values.get("available") == "true" and values.get("source") == "branch", "a branch round builds the core of its branch: %s" % values


# ---------------------------------------------------------------------------------------------------------- the core branch and its wheel

SHA = "0123456789abcdef0123456789abcdef01234567"


def _heads(branch, sha=SHA):
    return lambda asked: "%s\trefs/heads/%s\n" % (sha, branch) if asked == branch else ""


def test_a_push_a_manual_run_and_a_pull_request_name_the_core_branch_of_the_same_name():
    s = _script()
    assert s.resolve("push", "e76/road", "", "", "75.90.0", _heads("e76/road"))[:2] == ("e76/road", SHA)
    assert s.resolve("workflow_dispatch", "ci/x", "", "", None, _heads("ci/x"))[:2] == ("ci/x", SHA)
    assert s.resolve("pull_request", "12/merge", "feature/y", "text\nno line", "75.90.0", _heads("feature/y"))[:2] == ("feature/y", SHA), (
        "a pull request is named by its head branch, not by `12/merge`")
    with pytest.raises(s.CoreBranchError, match="push to main is not a branch round"):
        s.choose_core_branch("push", "main")
    with pytest.raises(s.CoreBranchError, match="not one the core of a branch round is chosen for"):
        s.choose_core_branch("merge_group", "gh-readonly-queue/main/x")


def test_a_core_ref_line_of_the_body_names_another_branch_and_a_push_does_not_read_it():
    s = _script()
    assert s.choose_core_branch("pull_request", "1/merge", "head", "intro\r\ncore-ref: e76/other\r\nmore")[0] == "e76/other", "a CRLF body is read"
    assert s.resolve("pull_request", "1/merge", "head", "core-ref: other-core", None, _heads("other-core"))[:2] == ("other-core", SHA)
    assert s.choose_core_branch("push", "feature/z", "", "core-ref: other-core")[0] == "feature/z", "only a pull request reads its body"


def test_a_malformed_or_doubled_core_ref_line_is_an_error_not_an_ignored_line():
    s = _script()
    for body, why in (("core-ref:x", "malformed"), ("core-ref:  x", "malformed"), ("core-ref: x ", "malformed"), ("CORE-REF: x", "malformed"),
                      ("core-ref : x", "malformed"), ("core-ref: a..b", "not a valid branch name"), ("core-ref: -x", "malformed"),
                      ("core-ref: x/", "not a valid branch name"), ("core-ref: x.lock", "not a valid branch name"), ("core-ref: a//b", "not a valid branch name"),
                      ("core-ref: a\ncore-ref: b", "2 `core-ref:` lines")):
        with pytest.raises(s.CoreBranchError, match=why):
            s.choose_core_branch("pull_request", "1/merge", "head", body)
    with pytest.raises(s.CoreBranchError, match="cannot name a core branch"):
        s.choose_core_branch("pull_request", "1/merge", "bad branch", "")


def test_a_core_branch_that_does_not_exist_is_red_and_the_message_names_it():
    s = _script()
    with pytest.raises(s.CoreBranchError) as gone:
        s.resolve("push", "e76/road", "", "", "75.90.0", lambda asked: "")
    message = str(gone.value)
    assert "`e76/road`" in message and "refs/heads/e76/road" in message and "invisible_core==75.90.0 is not on the index" in message and "core-ref: <branch>" in message, message
    with pytest.raises(s.CoreBranchError, match="no branch `e76/road`"):
        s.resolve("push", "e76/road", "", "", None, lambda asked: "%s\trefs/heads/e76/road-on-the-wire\n" % SHA)
    with pytest.raises(s.CoreBranchError, match="not 40 lower-case hex"):
        s.resolve("push", "b", "", "", None, lambda asked: "XYZ\trefs/heads/b\n")


def _core_line(tmp_path, text="# why\n\nrelease/77.x\n"):
    path = tmp_path / "core-line"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_core_line_of_the_release_is_the_step_after_the_twin(tmp_path):
    s = _script()
    line = _core_line(tmp_path)
    both = lambda asked: "%s\trefs/heads/%s\n" % (SHA, asked) if asked in ("e77/road", "release/77.x", "other") else ""
    assert s.resolve("push", "e77/road", "", "", None, both, line_file=line)[0] == "e77/road", "the twin goes before the line"
    assert s.resolve("push", "r77/fix", "", "", None, both, line_file=line)[:2] == ("release/77.x", SHA)
    assert s.resolve("pull_request", "1/merge", "r77/fix", "", None, both, line_file=line)[0] == "release/77.x"
    assert s.resolve("pull_request", "1/merge", "r77/fix", "core-ref: other", None, both, line_file=line)[0] == "other", "a declared branch goes first"
    merged = s.resolve("push", "r77/fix", "", "", None, both, _pulls((9, "2026-12-20T10:00:00Z", "b" * 40)), line_file=line,
                       in_line=lambda sha, name: True)
    assert merged[:2] == ("r77/fix", "b" * 40), "a twin whose branch is gone goes before the line"
    with pytest.raises(s.CoreBranchError, match="no branch `gone`"):
        s.resolve("pull_request", "1/merge", "r77/fix", "core-ref: gone", None, both, line_file=line)


def test_with_no_twin_and_no_core_line_or_a_line_the_core_lacks_the_round_is_red(tmp_path):
    s = _script()
    nothing = lambda asked: ""
    with pytest.raises(s.CoreBranchError, match="no branch `r77/fix`"):
        s.resolve("push", "r77/fix", "", "", "77.92.0", nothing, line_file=tmp_path / "nowhere")
    with pytest.raises(s.CoreBranchError, match="no branch `release/77.x`"):
        s.resolve("push", "r77/fix", "", "", "77.92.0", nothing, line_file=_core_line(tmp_path))
    for text in ("# only comments\n", "a\nb\n", "main\n", "a..b\n"):
        with pytest.raises(s.CoreBranchError, match="core line file"):
            s.resolve("push", "r77/fix", "", "", None, nothing, line_file=_core_line(tmp_path, text))


def test_the_workflow_gives_the_command_the_core_line_and_the_file_of_this_repository_is_read():
    s = _script()
    assert "--line-file ci/core-line" in (ROOT / ".github" / "workflows" / "core-on-index.yml").read_text(encoding="utf-8")
    name = s.read_core_line(ROOT / "ci" / "core-line")
    assert name is None or name != "main"
    of_this_run = (os.environ.get(key, "") for key in ("GITHUB_REPOSITORY", "GITHUB_REF_NAME", "GITHUB_BASE_REF"))
    assert s.release_line_problem(name, *of_this_run) is None


def test_a_round_on_a_release_branch_takes_only_a_release_line_of_the_core():
    s = _script()
    judge_of_the_line = getattr(s, "release_line_problem", lambda *asked: None)  # a script with no such judge lets every line pass

    def problem(line, ref, base="", repository="oss-invisible/playwright"):
        return judge_of_the_line(line, repository, ref, base)

    work = "r80/core-port-union-7"
    queued = "gh-readonly-queue/main/pr-12-" + SHA
    for ref, base in (("main", ""), ("release/80.x", ""), ("engine/firefox-80", ""), (queued, ""), ("12/merge", "main"),
                      ("12/merge", "release/80.x"), ("12/merge", "engine/firefox-80")):
        found = problem(work, ref, base)
        assert found and work in found and "release/<N>.x" in found, (ref, base, found)
        assert problem("release/80.x", ref, base) is None, (ref, base)
    for ref, base in (("release/80.x", ""), ("engine/firefox-80", ""), ("12/merge", "release/80.x")):
        assert "release/80.x" in problem("release/79.x", ref, base), "a branch that names its number takes the line of that number"
    assert problem("release/79.x", "main") is None, "main names no number"
    for ref, base in (("r80/wrapper-port-union-7", ""), ("engine/firefox-80-prova", ""), ("12/merge", "r80/road")):
        assert problem(work, ref, base) is None, "a branch of work, and a trial of the engine, take any line"
    assert problem(None, "main") is None, "no line file is no line"
    assert problem(work, "main", repository="oss-invisible/core") is None, (
        "the core runs this suite on a tree of this repository: the branch of its round is not one of this repository")


def _pulls(*pulls, base="release/77.x"):
    return lambda asked: json.dumps([{"number": n, "merged_at": at, "head": {"sha": sha}, "base": {"ref": base}} for n, at, sha in pulls])


def test_a_core_branch_that_a_merge_removed_is_the_head_of_its_merged_pull_request(capsys, monkeypatch):
    s = _script()
    old, new, refused = "a" * 40, "b" * 40, "c" * 40
    pulls = _pulls((3, "2026-12-01T10:00:00Z", old), (9, "2026-12-20T10:00:00Z", new), (11, None, refused))
    branch, sha, why = s.resolve("push", "fix/x", "", "", "75.90.0", lambda asked: "", pulls)
    assert (branch, sha) == ("fix/x", new) and "#9" in why and "gone" in why
    assert s.resolve("push", "fix/x", "", "", None, _heads("fix/x"), pulls)[1] == SHA, "a branch that is there wins"
    for none in (_pulls(), _pulls((11, None, refused))):
        with pytest.raises(s.CoreBranchError, match="no branch `fix/x`"):
            s.resolve("push", "fix/x", "", "", None, lambda asked: "", none)
    for bad in ("not json", '[{"merged_at": "x"}]', '{"message": "rate limit"}'):
        with pytest.raises(s.CoreBranchError, match="cannot be read"):
            s.resolve("push", "fix/x", "", "", None, lambda asked: "", lambda asked, bad=bad: bad)
    asked = []
    monkeypatch.setattr(s, "_ls_remote_heads", lambda branch: "")
    monkeypatch.setattr(s, "_closed_pulls", lambda branch: asked.append(branch) or pulls(branch))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert s._main(["resolve", "--event", "push", "--ref-name", "fix/x"]) == 0
    assert asked == ["fix/x"] and new in capsys.readouterr().out


def test_a_merged_pull_request_goes_before_the_core_line_only_if_the_line_holds_its_head(tmp_path, monkeypatch):
    s = _script()
    merged = "d" * 40
    pulls = lambda base: _pulls((4, "2026-12-01T10:00:00Z", merged), base=base)
    line = _core_line(tmp_path)

    def chosen(base, held):
        return s.resolve("push", "fix/x", "", "", None, _heads("release/77.x"), pulls(base), line_file=line,
                         in_line=lambda sha, name: held and (sha, name) == (merged, "release/77.x"))[:2]

    assert chosen("release/77.x", True) == ("fix/x", merged)
    assert chosen("main", True) == ("release/77.x", SHA), "merged into another branch: a name used again, an old core"
    assert chosen("release/77.x", False) == ("release/77.x", SHA), "the line does not hold the commit"
    asked = []
    for status, held in (("ahead", True), ("identical", True), ("behind", False), ("diverged", False)):
        monkeypatch.setattr(s, "_ask_api", lambda url, unanswered, status=status: asked.append(url) or json.dumps({"status": status}))
        assert s._in_line(merged, "release/77.x") is held, status
    assert asked[0].endswith(f"/compare/{merged}...release/77.x?per_page=1")
    monkeypatch.setattr(s, "_ask_api", lambda url, unanswered: '{"message": "rate limit"}')
    with pytest.raises(s.CoreBranchError, match="cannot be read"):
        s._in_line(merged, "release/77.x")


def _wheel(directory, name):
    directory.mkdir(exist_ok=True)
    (directory / name).write_bytes(b"")


def test_the_wheel_of_the_core_branch_must_be_pure_python_and_exactly_the_pin(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)  # the red is written to the summary of a run; this run's is not its to write
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    s = _script()
    good = tmp_path / "good"
    _wheel(good, "invisible_core-75.90.0-py3-none-any.whl")
    assert s.check_wheel(good, "75.90.0", "e76/road", SHA).endswith("invisible_core-75.90.0-py3-none-any.whl")
    other = tmp_path / "other"
    _wheel(other, "invisible_core-74.88.0-py3-none-any.whl")
    with pytest.raises(s.CoreBranchError) as wrong:
        s.check_wheel(other, "75.90.0", "e76/road", SHA)
    message = str(wrong.value)
    assert "`e76/road`" in message and SHA in message and "builds invisible_core 74.88.0" in message and "pins invisible_core==75.90.0" in message, message
    longer = tmp_path / "longer"
    _wheel(longer, "invisible_core-75.90.0.post1-py3-none-any.whl")
    with pytest.raises(s.CoreBranchError, match="builds invisible_core 75.90.0.post1"):
        s.check_wheel(longer, "75.90.0", "b", SHA)
    native = tmp_path / "native"
    _wheel(native, "invisible_core-75.90.0-cp312-cp312-win_amd64.whl")
    with pytest.raises(s.CoreBranchError, match="not pure Python"):
        s.check_wheel(native, "75.90.0", "b", SHA)
    for count, directory in ((0, tmp_path / "none"), (2, tmp_path / "two")):
        directory.mkdir()
        for i in range(count):
            _wheel(directory, "invisible_core-75.90.%d-py3-none-any.whl" % i)
        with pytest.raises(s.CoreBranchError, match="%d wheel" % count):
            s.check_wheel(directory, "75.90.0", "b", SHA)
    assert s._main(["check-wheel", "--dir", str(other), "--pin", "75.90.0", "--branch", "e76/road", "--sha", SHA]) == 1
    assert "::error" in capsys.readouterr().out, "the red is an annotation of the run"


def test_a_build_asked_for_a_core_commit_has_no_pin_to_equal(tmp_path, capsys, monkeypatch):
    """A round started by hand with `core_ref` installs the version that commit builds: the wheel is still one and pure Python."""
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    s = _script()
    other = tmp_path / "other"
    _wheel(other, "invisible_core-74.88.0-py3-none-any.whl")
    assert s._main(["check-wheel", "--dir", str(other), "--branch", SHA, "--sha", SHA]) == 0, capsys.readouterr().out
    native = tmp_path / "native"
    _wheel(native, "invisible_core-75.90.0-cp312-cp312-win_amd64.whl")
    assert s._main(["check-wheel", "--dir", str(native), "--branch", SHA, "--sha", SHA]) == 1
    assert "not pure Python" in capsys.readouterr().out
    step = (ROOT / ".github" / "workflows" / "core-on-index.yml").read_text(encoding="utf-8")
    assert 'WANTED=(--pin "$PIN")' in step and 'if [ -n "$CORE_REF" ]; then WANTED=(); fi' in step, "only a round asked for a commit drops the pin"


def test_the_images_of_the_linux_suite_install_the_core_of_the_branch():
    """Run 51285689566: every cell was red on `No matching distribution found for invisible-core`, the pin of the line not being on the index."""
    text = _text("linux-images.yml")
    call = _job(text, "core-on-index")
    assert "uses: ./.github/workflows/core-on-index.yml" in call and "      caller: linux-images\n" in call and "from-branch:" in call
    for name in ("cell", "engine"):
        job = _job(text, name)
        assert re.search(r"^    needs: (core-on-index|\[cells, core-on-index\])$", job, re.M), name
        assert "uses: " + USE_ACTION in job and "artifact: ${{ needs.core-on-index.outputs.artifact }}" in job, name
        assert 'export INVPW_CORE_WHEEL="${wheels[0]}"' in job, name
    lab = (ROOT / "ci" / "linux-images" / "lab.py").read_text(encoding="utf-8")
    assert 'cell(sys.argv[2], sys.argv[3], core=os.environ.get("INVPW_CORE_WHEEL") or None)' in lab, "the wheel must reach the image"
