"""A pytest job that hangs ends at its own ceiling and leaves the stacks of its threads.

A job without ``timeout-minutes`` is cancelled by GitHub after six hours, and the log of a job cancelled that way is never uploaded:
in run 51255115203 one py3.13 leg stood mute for 44 minutes against a median of 8.8. Every job that runs pytest declares a ceiling,
and a test still running after ``tests/_unit_watchdog.DEFAULT_S`` seconds writes the stack of every thread to the log, which fails nothing,
before the lowest of those ceilings.
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

import _unit_watchdog

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

# a step that calls pytest by name, and a script of ours that runs it (directly, or through the core's e2e runner)
_STEP = re.compile(r"-m pytest\b|(?:^|[;&|(]\s*)pytest\s", re.M)
_SCRIPT = re.compile(r"""["']-m["'],\s*["']pytest["']|pytest\.main\(|invisible_core\.testing\.e2e import""")


def _runs_pytest(step):
    run = step.get("run") or ""
    if step.get("uses"):
        # an action of this repository: its commands are the job's
        action = (ROOT / step["uses"] / "action.yml").read_text(encoding="utf-8")
        run = "\n".join(line for line in action.splitlines() if not line.strip().startswith("#"))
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


def _jobs(text):
    """The jobs of a workflow read as text (the jobs of the suite install no YAML parser): for each, its ``timeout-minutes`` and the script
    of every ``run`` key, and the actions of this repository its steps use."""
    jobs, job, lines, at = {}, None, text.split("\n"), 0
    while at < len(lines):
        line, at = lines[at], at + 1
        if re.match(r"\S", line):
            job = {} if line.startswith("jobs:") else None
        elif job is not None:
            header = re.match(r"  ([\w-]+):\s*(?:#.*)?$", line)
            ceiling = re.match(r"    timeout-minutes:\s*(\d+)\s*(?:#.*)?$", line)
            run = re.match(r"(\s+(?:- )?)run:\s*(.*)$", line)
            local = re.match(r"\s+(?:- )?uses:\s*\./(\.github/actions/[\w-]+)\s*(?:#.*)?$", line)
            if header:
                job = jobs[header.group(1)] = {"steps": []}
            elif ceiling:
                job["timeout-minutes"] = int(ceiling.group(1))
            elif local:
                job["steps"].append({"uses": local.group(1)})
            elif run:
                script = [run.group(2)]
                if run.group(2)[:1] in ("|", ">"):
                    script = []
                    while at < len(lines) and (not lines[at].strip() or len(lines[at]) - len(lines[at].lstrip()) > len(run.group(1))):
                        script.append(lines[at].strip())
                        at += 1
                job["steps"].append({"run": "\n".join(script)})
    return {"jobs": jobs}


def _documents():
    return [(path.name, _jobs(path.read_text(encoding="utf-8"))) for path in WORKFLOWS]


def test_every_job_that_runs_pytest_declares_timeout_minutes():
    missing = ["%s: %s" % (name, job) for name, document in _documents() for job in _without_a_ceiling(document)]
    assert not missing, "these jobs run pytest with no timeout-minutes, so a hang lasts six hours and keeps no log: %s" % missing


def test_the_stacks_of_a_hung_test_are_dumped_before_the_lowest_ceiling():
    ceilings = [job["timeout-minutes"] for _, document in _documents() for job in _pytest_jobs(document).values()
                if isinstance(job.get("timeout-minutes"), int)]
    assert ceilings, "no job that runs pytest was found"
    assert _unit_watchdog.DEFAULT_S < 60 * min(ceilings), "the dump would come after the job is already cancelled"


@pytest.mark.timeout(60)
def test_the_child_that_hangs():
    """Returns at once, unless the test below runs it in a pytest of its own and holds it until the dump is read."""
    release = os.environ.get("INVPW_CEILING_HOLD")
    if release:
        end = time.monotonic() + 30
        while not os.path.exists(release) and time.monotonic() < end:
            time.sleep(0.05)


@pytest.mark.timeout(120)
@pytest.mark.parametrize("workers", [(), ("-n", "1")], ids=["one-process", "an-xdist-worker"])
def test_a_test_that_hangs_writes_its_stacks_to_the_stderr_of_the_run_and_does_not_fail(tmp_path, workers):
    release = tmp_path / "read"
    env = {**os.environ, "INVPW_UNIT_WATCHDOG_S": "0.2", "INVPW_CEILING_HOLD": str(release)}
    # its stdout goes to a file, so a child that ends before the dump says why in the message of the red
    stdout = tmp_path / "stdout.txt"
    with stdout.open("w", encoding="utf-8") as out:
        child = subprocess.Popen(
            [sys.executable, "-m", "pytest", "%s::test_the_child_that_hangs" % Path(__file__), "-q", "-s", "-p", "no:cacheprovider", "-o", "addopts=", *workers],
            cwd=ROOT, env=env, stdout=out, stderr=subprocess.PIPE, text=True, errors="replace")
        seen = []
        for line in child.stderr:
            seen.append(line)
            if "in test_the_child_that_hangs" in line:
                release.touch()
        code = child.wait()
    said = "".join(seen)
    ended = "exit %s, stderr %r, stdout %r" % (code, said[-2000:], stdout.read_text(encoding="utf-8", errors="replace")[-2000:])
    assert "in test_the_child_that_hangs" in said, "no stack of the hung test reached the stderr of the run: %s" % ended
    assert "::test_the_child_that_hangs ---" in said, ended
    assert code == 0, ended


def test_a_job_that_runs_pytest_through_an_action_of_this_repository_is_found():
    document = _jobs("jobs:\n  leg:\n    steps:\n      - name: read\n        uses: ./.github/actions/two-looks-read\n"
                     "  other:\n    steps:\n      - uses: ./.github/actions/two-looks-judge\n")
    assert _without_a_ceiling(document) == ["leg"]


@pytest.mark.parametrize("command", ["python -m pytest tests -q", "xvfb-run -a python -u -m pytest -m e2e", "python scripts/ci_regressions_prove.py --x", "python scripts/run_e2e.py -k x"])
def test_a_job_with_no_ceiling_is_found(command):
    document = {"jobs": {"leg": {"steps": [{"run": command}]}, "other": {"steps": [{"run": "pip install pytest"}]}}}
    assert _without_a_ceiling(document) == ["leg"]
    document["jobs"]["leg"]["timeout-minutes"] = 35
    assert _without_a_ceiling(document) == []
