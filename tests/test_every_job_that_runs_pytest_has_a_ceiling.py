"""A pytest job that hangs ends at its own ceiling and leaves the stacks of its threads.

A job without ``timeout-minutes`` is cancelled by GitHub after six hours, and the log of a job cancelled that way is never uploaded:
in run 51255115203 one py3.13 leg stood mute for 44 minutes against a median of 8.8. Every job that runs pytest declares a ceiling,
and pytest dumps every thread's stack (``faulthandler_timeout``, which fails nothing) before the lowest of those ceilings.
"""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

# a step that calls pytest by name, and a script of ours that runs it (directly, or through the core's e2e runner)
_STEP = re.compile(r"-m pytest\b|(?:^|[;&|(]\s*)pytest\s", re.M)
_SCRIPT = re.compile(r"""["']-m["'],\s*["']pytest["']|pytest\.main\(|invisible_core\.testing\.e2e import""")


def _runs_pytest(step):
    run = step.get("run") or ""
    if _STEP.search(run):
        return True
    for script in re.findall(r"scripts/[\w/]+\.py", run):
        path = ROOT / script
        if path.is_file() and _SCRIPT.search(path.read_text(encoding="utf-8")):
            return True
    return False


def _pytest_jobs(document):
    return {name: job for name, job in document.get("jobs", {}).items() if any(_runs_pytest(s) for s in job.get("steps", []))}


def _without_a_ceiling(document):
    return sorted(name for name, job in _pytest_jobs(document).items() if not isinstance(job.get("timeout-minutes"), int))


def _documents():
    return [(path.name, yaml.safe_load(path.read_text(encoding="utf-8"))) for path in WORKFLOWS]


def test_every_job_that_runs_pytest_declares_timeout_minutes():
    missing = ["%s: %s" % (name, job) for name, document in _documents() for job in _without_a_ceiling(document)]
    assert not missing, "these jobs run pytest with no timeout-minutes, so a hang lasts six hours and keeps no log: %s" % missing


def test_the_stacks_of_a_hung_test_are_dumped_before_the_lowest_ceiling():
    configured = re.search(r"^faulthandler_timeout = (\d+)$", (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    assert configured, "pyproject.toml declares no faulthandler_timeout: a hung job says nothing about where it hangs"
    ceilings = [job["timeout-minutes"] for _, document in _documents() for job in _pytest_jobs(document).values()
                if isinstance(job.get("timeout-minutes"), int)]
    assert ceilings, "no job that runs pytest was found"
    assert int(configured.group(1)) < 60 * min(ceilings), "the dump would come after the job is already cancelled"


@pytest.mark.parametrize("command", ["python -m pytest tests -q", "xvfb-run -a python -u -m pytest -m e2e", "python scripts/ci_regressions_prove.py --x", "python scripts/run_e2e.py -k x"])
def test_a_job_with_no_ceiling_is_found(command):
    document = {"jobs": {"leg": {"steps": [{"run": command}]}, "other": {"steps": [{"run": "pip install pytest"}]}}}
    assert _without_a_ceiling(document) == ["leg"]
    document["jobs"]["leg"]["timeout-minutes"] = 35
    assert _without_a_ceiling(document) == []
