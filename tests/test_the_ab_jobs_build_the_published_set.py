"""Every job of e2e.yml that runs an A/B oracle builds the published set first, with the one action `.github/actions/published-set`.

The control side of an A/B oracle is the published set in a venv of its own (scripts/ci_published_set.py), and its python is INVPW_PUBLISHED_PYTHON. The gate of the series builds the
house it is installed from in its py-deps job; a round of a branch of this repository has no such job (py-deps.yml reads its resolver from the repository that calls it), so the A/B
jobs of e2e.yml died with "INVPW_PUBLISHED_PYTHON names no python". The action builds the house (scripts/ci_branch_house.py), installs the set from it and exports the variable.

What is held here, by the text of the workflow and of the action (no YAML library is a dependency of the tests):

* the eight jobs that run an A/B test (network, host, page and page-final, each on Linux and on Windows) use the action once, AFTER the step of the core of the branch and the step that
  installs `.[dev]`, and BEFORE the step that runs the oracle, with the same step name and a limit of 5 minutes;
* a job of e2e.yml that runs a `tests/test_ab_*_e2e.py` and does not use the action is red here, by its name: a ninth A/B job has no set until it uses the action;
* the action builds the house with the script, installs the set with `ci_published_set.py install` from that house, and exports INVPW_PUBLISHED_PYTHON to `$GITHUB_ENV`; each of its two
  commands is red with an `::error::` that says what failed.
"""
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "e2e.yml"
ACTION = ROOT / ".github" / "actions" / "published-set" / "action.yml"
USE = "uses: ./.github/actions/published-set\n"
USE_CORE = "uses: ./.github/actions/core-from-branch\n"
PACKAGE = "python -m pip install \".[dev]\""
STEP_NAME = "name: The published set (the control of the A/B oracle, built for the branch round)\n"
AB_JOBS = ["e2e-network", "e2e-network-windows", "e2e-host", "e2e-host-windows", "e2e-page", "e2e-page-windows", "e2e-page-final", "e2e-page-final-windows"]
RUNS_AN_AB = re.compile(r"(?m)^[^#\n]*-m pytest tests/test_ab_\w+_e2e\.py\b")


def _jobs():
    text = WORKFLOW.read_text(encoding="utf-8")
    body = text[text.index("\njobs:\n"):]
    heads = list(re.finditer(r"(?m)^  ([A-Za-z0-9_-]+):[ ]*$", body))
    return {m.group(1): body[m.start():(heads[i + 1].start() if i + 1 < len(heads) else len(body))] for i, m in enumerate(heads)}


def _steps(job):
    return re.split(r"(?m)^      - ", job)[1:]


def test_the_jobs_that_run_an_ab_oracle_are_the_eight_of_the_network_host_and_page_oracles():
    found = sorted(name for name, job in _jobs().items() if RUNS_AN_AB.search(job))
    assert found == sorted(AB_JOBS), "the jobs of e2e.yml that run a tests/test_ab_*_e2e.py are %s: a job that runs an A/B oracle uses the published-set action and is added to AB_JOBS" % found


@pytest.mark.parametrize("name", AB_JOBS, ids=AB_JOBS)
def test_an_ab_job_builds_the_published_set_after_the_core_and_the_package_and_before_the_oracle(name):
    job = _jobs()[name]
    assert job.count(USE) == 1, "%s uses the published-set action %d times, once is expected" % (name, job.count(USE))
    assert job.count(USE_CORE) == 1
    oracle = RUNS_AN_AB.search(job)
    assert oracle, "%s has no step that runs an A/B oracle" % name
    assert job.index(USE_CORE) < job.index(PACKAGE) < job.index(USE) < oracle.start(), (
        "%s: the published set is built after the core of the branch (its wheel is the candidate's core) and the package (the wrapper is built from the checkout), before the oracle that reads INVPW_PUBLISHED_PYTHON" % name)
    step = next(s for s in _steps(job) if USE in s)
    assert step.startswith(STEP_NAME), "%s: the step is not named as in the other jobs: %r" % (name, step.splitlines()[0])
    assert "        timeout-minutes: 5\n" in step, "%s: the step has no limit of 5 minutes (the downloads of the house and the install of the venv)" % name
    # The budget of the oracle (tests/test_ab_oracle.py: its guard, the worker's 120 s, 60 s for the steps around it and 10 minutes for the setup, 2977 s of the job's 3000) counts the
    # setup as 10 minutes: the step's limit is part of them, not on top. The steps of the setup that have no limit took 54 s (Windows) and 40 s (Linux) in run 50667556562, so the
    # 5 minutes of this step and those 60 s are 6 of the 10 minutes, and the bound of the job stays 2977 of 3000 s with no minute added to the job.
    limit_s = int(re.search(r"(?m)^        timeout-minutes: (\d+)$", step).group(1)) * 60
    assert limit_s + 60 <= 10 * 60, "%s: the limit of the step (%d s) and the 60 s of the other steps of the setup do not fit in the 10 minutes the budget of the oracle counts for it" % (name, limit_s)


def test_an_ab_job_without_the_action_is_red_by_its_name():
    jobs = _jobs()
    broken = jobs["e2e-host"].replace(STEP_NAME, "name: something else\n").replace(USE, "run: echo nothing\n")
    missing = [name for name, job in dict(jobs, **{"e2e-host": broken}).items() if RUNS_AN_AB.search(job) and USE not in job]
    assert missing == ["e2e-host"]


def _action():
    assert ACTION.is_file(), ".github/actions/published-set/action.yml is missing: the A/B jobs have no published set"
    return ACTION.read_text(encoding="utf-8")


def test_the_action_builds_the_house_installs_the_set_from_it_and_exports_its_python():
    text = _action()
    build = text.index("python scripts/ci_branch_house.py build --house \"$HOUSE\"")
    install = text.index("python scripts/ci_published_set.py install --house \"$HOUSE\" --venv \"$RUNNER_TEMP/published-set\"")
    export = text.index("echo \"INVPW_PUBLISHED_PYTHON=$PUB\" >> \"$GITHUB_ENV\"")
    assert build < install < export, "the house is built, then the set is installed from it, then its python is exported"
    assert "HOUSE=\"$RUNNER_TEMP/py-deps\"" in text, "the house is where ci_ab_host.candidate_python reads it (INVPW_WHEELHOUSE, else $RUNNER_TEMP/py-deps)"
    assert "--core-wheel-dir \"$RUNNER_TEMP/core-wheel\"" in text, "the core of the branch is the wheel core-from-branch downloads there"
    assert "set -euo pipefail" in text and "shell: bash" in text
    assert text.count("::error::") >= 3 and "exit 1" in text, "each command that can fail is red with an ::error:: of its own"
    assert "continue-on-error" not in text and "|| true" not in text
