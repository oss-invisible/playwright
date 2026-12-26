"""The row `wrapper.e2e.fakeweb` of ci/required-suites.json runs in a job of e2e.yml, on both systems, exactly as the row says (no browser here).

The row (seven files, the fragments that add to its minimum, `stock_firefox: true`) was run by one place only: the gate of the candidate of the engine, on the engine under
test. No job of this repository's own rounds ran it: the whole-suite rows (`wrapper.e2e.suite.*`) leave out the file of the fake web behind a double of a proxy BY NAME
(tests/test_the_e2e_suite_is_accounted_for.py: it needs Playwright's own Firefox, which the whole-suite jobs do not install), and fakeweb.yml runs the two profiles' walks
(`scripts/run_fakeweb.py`, the row's extra step `fakeweb_profiles`), not these tests. So a change that broke the third file was green in every round until a candidate. The jobs
`e2e-fakeweb` (Linux, under xvfb) and `e2e-fakeweb-windows` of e2e.yml, which branch.yml calls on every push of a branch and which counts in the verdict of the workflow
(`needs.e2e.result` is `success` only when every job of the file succeeded or was skipped by its `if:`), run it. This test holds each of them to the row, reading the row from
the list (with its fragments, ci_verdict) and the workflow as text (PyYAML is not a dependency of this package):

* the job is on the system of the row, with the same `if:` as the jobs of the network oracle on that system (the core on the index, `inputs.only`), and does not forgive
  a failure (`continue-on-error`);
* its files come from `scripts/ci_verdict.py args --suite wrapper.e2e.fakeweb --os <system>`, in a step of their own, never from a list written in the workflow;
* the control is installed (the row says `stock_firefox`): `python -m playwright install firefox`, after the stock client at the pin and before the run;
* the run is pytest on those files with `-m e2e`, no options from outside (`-o addopts=`, and `env -u PYTEST_ADDOPTS` on Linux), no rerun plugin (`-p no:rerunfailures`,
  no `--reruns`), no `-n`, a junit of the xunit2 family, and nothing forgiven (`|| rc=$?` only: the step ends with that exit code);
* the step reads its own junit and refuses anything but exactly the number of tests of the EFFECTIVE row (`ci_verdict.effective_rows`: the list and its fragments), with no
  failure, error or skip: the number is read, never written in the step; and the row is `exact`, so that number is the number of tests the files collect on that system
  (tests/test_every_exact_row_collects_its_minimum.py);
* the junit and what the tests saved are uploaded with `if: always()`.

Known-bad inputs: a job on the other system, with another `if:`, with `continue-on-error`, with the files in the workflow, with no control installed or installed after the
run, a run with a rerun plugin, with `-n`, with no `-m e2e`, with `|| true`, a count written by hand, a count that forgives a skip, an upload that is not `if: always()`.
The green case is the state of the repository.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ci_verdict  # noqa: E402  (the loader of the rows: min_tests is the list plus its fragments)
from test_the_fake_web_asks_nothing_of_the_internet import files_of_the_fake_web_row  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "e2e.yml"
ROW = "wrapper.e2e.fakeweb"
#: system -> (the job of this row, the runner, the job of the network oracle on that system: the `if:` to copy)
JOBS = {
    "linux": ("e2e-fakeweb", "ubuntu-24.04", "e2e-network"),
    "windows": ("e2e-fakeweb-windows", "windows-latest", "e2e-network-windows"),
}
ARGS = "python scripts/ci_verdict.py args --required ci/required-suites.json --suite %s --os %s"
CONTROL = "python -m playwright install firefox"


def _row() -> dict:
    return next(r for r in ci_verdict.effective_rows(ROOT / "ci" / "required-suites.json") if r["id"] == ROW)


def _job(text: str, name: str) -> str:
    found = re.search(r"^  %s:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)" % re.escape(name), text, re.M | re.S)
    assert found, "e2e.yml has no job %r" % name
    return found.group(1)


def _code(text: str) -> str:
    """The text without its comment lines."""
    return "\n".join(ln for ln in text.split("\n") if not ln.strip().startswith("#"))


def _steps(job: str) -> list[str]:
    body = job.split("\n    steps:\n", 1)[1]
    return [p for p in re.split(r"(?m)^(?=      - )", body) if p.startswith("      - ")]


def _job_if(job: str) -> str:
    found = re.search(r"^    if: (.+)$", job, re.M)
    return found.group(1).strip() if found else ""


def _step_if(step: str) -> str:
    found = re.search(r"^        if: (.+)$", step.partition("run:")[0], re.M)
    return found.group(1).strip() if found else ""


def problems(text: str, row: dict, system: str) -> list[str]:
    name, runner, twin = JOBS[system]
    job = _job(text, name)
    code = _code(job)
    out: list[str] = []
    if system not in row["os"] or row.get("exact") is not True or row.get("marker") != "e2e":
        out.append("the row %s is not an exact e2e row on %s" % (ROW, system))
    flag = row.get("stock_firefox")
    if not (flag is True or (isinstance(flag, list) and system in flag)):
        out.append("the row does not say stock_firefox on %s: this test knows the job installs the control for it" % system)
    if "fakeweb_profiles" not in row.get("extra_steps", []):
        out.append("the row has no extra step fakeweb_profiles: this test says fakeweb.yml runs the walks, and the row says who does")
    if not re.search(r"^    runs-on: %s$" % re.escape(runner), job, re.M):
        out.append("%s does not run on %s" % (name, runner))
    if not _job_if(job) or _job_if(job) != _job_if(_job(text, twin)):
        out.append("the `if:` of %s is not the one of %s (the core on the index, inputs.only): %r" % (name, twin, _job_if(job)))
    if "continue-on-error" in code or re.search(r"\|\|\s*true\b", code):
        out.append("%s forgives something (continue-on-error or `|| true`): the job counts in the verdict" % name)
    steps = _steps(job)
    names = [s.split("\n", 1)[0] for s in steps]
    args = [i for i, s in enumerate(steps) if ARGS % (ROW, system) in _code(s)]
    run = [i for i, s in enumerate(steps) if "-m pytest" in _code(s)]
    control = [i for i, s in enumerate(steps) if CONTROL in _code(s)]
    client = [i for i, s in enumerate(steps) if 'pip install "playwright==$(cat scripts/playwright_pin.txt)"' in _code(s)]
    if len(args) != 1:
        out.append("%s: %d steps read the files of the row with ci_verdict.py args --suite %s --os %s, expected 1" % (name, len(args), ROW, system))
    if len(run) != 1:
        return out + ["%s: %d steps run pytest, expected 1" % (name, len(run))]
    run_at, step = run[0], _code(steps[run[0]])
    if len(args) == 1 and args[0] >= run_at:
        out.append("%s: the files are read after the run" % name)
    if len(control) != 1 or control[0] > run_at:
        out.append("%s: the control (%s) is not installed once, before the run" % (name, CONTROL))
    if len(client) != 1 or (control and client[0] > control[0]):
        out.append("%s: the stock client at the pin is not installed once, before the control" % name)
    if not re.search(r'mapfile -t ARGS < <\(tr -d .\\r. < "\$RUNNER_TEMP/fakeweb_args\.txt"\)', step) or '"${ARGS[@]}"' not in step or "fakeweb_args.txt" not in _code(steps[args[0]] if args else ""):
        out.append("%s: the run does not take its files from the step that read the row" % name)
    for need in ("-m e2e", "-o addopts=", "-o junit_family=xunit2", "-p no:rerunfailures", "-p no:cacheprovider", "--junitxml="):
        if need not in step:
            out.append("%s: the run lacks `%s`" % (name, need))
    if system == "linux" and not re.search(r'xvfb-run -a -s "-screen 0 1280x1024x24 -noreset" env -u PYTEST_ADDOPTS ', step):
        out.append("%s: the run is not under xvfb-run with -noreset and `env -u PYTEST_ADDOPTS`" % name)
    if re.search(r"--reruns|-p rerunfailures|\bflaky\b|(?<![\w-])-n\s+\S|--dist|-p xdist", step):
        out.append("%s: the run has a rerun plugin or workers" % name)
    if "|| rc=$?" not in step or 'exit "$rc"' not in step or re.search(r"\|\|\s*true\b", step):
        out.append("%s: the run does not end with the exit code of pytest (`|| rc=$?` then `exit \"$rc\"`)" % name)
    # the count: read from the effective row, never written; nothing forgiven
    if "ci_verdict.effective_rows" not in step or '"wrapper.e2e.fakeweb"' not in step or 'rows[0]["min_tests"]' not in step:
        out.append("%s: the step does not read the number of tests from the effective row (the list and its fragments)" % name)
    if re.search(r'"tests":\s*\d', step):
        out.append("%s: the number of tests is written in the step" % name)
    if not re.search(r'"failures": 0, "errors": 0, "skipped": 0', step) or "counts != want" not in step:
        out.append("%s: the step does not refuse failures, errors and skips, or does not compare the counts with the row" % name)
    uploads = [s for s in steps if "actions/upload-artifact" in _code(s)]
    kinds = {"junit": 0, "evidence": 0}
    for s in uploads:
        if "fakeweb-e2e.xml" in s:
            kinds["junit"] += 1
        if "invpw-evidence" in _code(s).replace("name: invpw-evidence-", ""):
            kinds["evidence"] += 1
        if _step_if(s) != "always()":
            out.append("%s: an upload (%s) is not `if: always()`" % (name, s.split("\n", 1)[0].strip()))
    if kinds != {"junit": 1, "evidence": 1}:
        out.append("%s: the junit and the evidence are not each uploaded once: %s" % (name, kinds))
    geoip = [s for s in steps if "ci_lab_geoip.py verify" in _code(s)]
    if len(geoip) != 1 or _step_if(geoip[0]) != "always()" or names.index(geoip[0].split("\n", 1)[0]) < run_at:
        out.append("%s: the GeoIP evidence is not verified once, after the run, `if: always()`" % name)
    return out


@pytest.mark.parametrize("system", sorted(JOBS))
def test_the_row_runs_in_its_job_as_the_row_says(system):
    assert problems(WORKFLOW.read_text(encoding="utf-8"), _row(), system) == []


def test_the_row_runs_on_both_systems_and_both_jobs_exist():
    row = _row()
    assert sorted(row["os"]) == ["linux", "windows"] and sorted(JOBS) == ["linux", "windows"]
    text = WORKFLOW.read_text(encoding="utf-8")
    for name, _runner, _twin in JOBS.values():
        assert re.search(r"^  %s:\n" % re.escape(name), text, re.M), name


@pytest.mark.parametrize("system, cells", [("linux", "e2e-network-cells"), ("windows", "e2e-network-cells-windows")])
def test_the_jobs_of_the_network_cells_have_the_same_if_as_the_job_of_the_network_oracle_that_the_fake_web_copies(system, cells):
    """The cells of the network (their own jobs, one part for each cell) run when the network oracle's job of their system runs: the `if:` the fake web copies is theirs too."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert _job_if(_job(text, cells)) and _job_if(_job(text, cells)) == _job_if(_job(text, JOBS[system][2]))


def test_the_effective_minimum_of_the_row_is_the_list_plus_its_fragments():
    row = _row()
    assert row["min_tests"] > 0 and sorted(row["tests"]) == files_of_the_fake_web_row()
    base = next(r for r in ci_verdict.read_required(ROOT / "ci" / "required-suites.json").base if r["id"] == ROW)
    assert row["min_tests"] >= base["min_tests"], "the effective minimum is the list plus its fragments, never less"


@pytest.mark.parametrize(
    "system, mutate, expected",
    [
        ("linux", lambda j: j.replace("-p no:rerunfailures", "-p rerunfailures --reruns 2", 1), "lacks `-p no:rerunfailures`"),
        ("linux", lambda j: j.replace("-p no:rerunfailures", "-p no:rerunfailures --reruns 2", 1), "rerun plugin or workers"),
        ("linux", lambda j: j.replace("-m e2e ", "", 1), "lacks `-m e2e`"),
        ("linux", lambda j: j.replace("-o addopts=", "", 1), "lacks `-o addopts=`"),
        ("linux", lambda j: j.replace("env -u PYTEST_ADDOPTS ", "", 1), "not under xvfb-run"),
        ("linux", lambda j: j.replace("-noreset", "", 1), "not under xvfb-run"),
        ("linux", lambda j: j.replace('python -u -m pytest "${ARGS[@]}"', 'python -u -m pytest -n 4 "${ARGS[@]}"', 1), "rerun plugin or workers"),
        ("linux", lambda j: j.replace("|| rc=$?", "|| true", 1), "forgives something"),
        ("linux", lambda j: j.replace('exit "$rc"', "true", 1), "does not end with the exit code"),
        ("linux", lambda j: j.replace("--suite wrapper.e2e.fakeweb --os linux", "--suite wrapper.e2e.doh --os linux", 1), "read the files of the row"),
        ("linux", lambda j: j.replace('"${ARGS[@]}"', "tests/test_fakeweb_p2_e2e.py", 1), "does not take its files"),
        ("linux", lambda j: j.replace("      - name: Playwright's own Firefox (the control)\n        run: python -m playwright install firefox\n", "", 1), "control"),
        ("linux", lambda j: j.replace('want = {"tests": rows[0]["min_tests"],', 'want = {"tests": 14,', 1), "written in the step"),
        ("linux", lambda j: j.replace('rows[0]["min_tests"]', "14", 1), "does not read the number of tests"),
        ("linux", lambda j: j.replace('"skipped": 0}', '"skipped": counts["skipped"]}', 1), "refuse failures, errors and skips"),
        ("linux", lambda j: j.replace("    runs-on: ubuntu-24.04\n", "    runs-on: ubuntu-latest\n", 1), "does not run on ubuntu-24.04"),
        ("linux", lambda j: j.replace("    timeout-minutes: 35\n", "    timeout-minutes: 35\n    continue-on-error: true\n", 1), "forgives something"),
        ("linux", lambda j: j.replace(" && inputs.only != 'dualstack' && inputs.only != 'font-package'\n    runs-on", " && inputs.only != 'font-package'\n    runs-on", 1), "the `if:` of e2e-fakeweb"),
        ("linux", lambda j: j.replace("      - name: Upload the junit of the run\n        if: always()\n", "      - name: Upload the junit of the run\n", 1), "is not `if: always()`"),
        ("linux", lambda j: j.replace("      - name: The leg ran with the pinned GeoIP database\n        if: always()\n", "      - name: The leg ran with the pinned GeoIP database\n", 1), "GeoIP evidence"),
        ("windows", lambda j: j.replace("    runs-on: windows-latest\n", "    runs-on: ubuntu-24.04\n", 1), "does not run on windows-latest"),
        ("windows", lambda j: j.replace("--suite wrapper.e2e.fakeweb --os windows", "--suite wrapper.e2e.fakeweb --os linux", 1), "read the files of the row"),
        ("windows", lambda j: j.replace("-p no:rerunfailures", "-p rerunfailures", 1), "lacks `-p no:rerunfailures`"),
    ],
)
def test_known_bad_jobs_are_refused(system, mutate, expected):
    text = WORKFLOW.read_text(encoding="utf-8")
    job = _job(text, JOBS[system][0])
    bad = mutate(job)
    assert bad != job, "the mutation did not apply: this test is stale"
    found = problems(text.replace(job, bad, 1), _row(), system)
    assert any(expected in p for p in found), found


def test_a_row_that_loses_its_control_or_its_exactness_is_refused():
    text = WORKFLOW.read_text(encoding="utf-8")
    row = dict(_row(), stock_firefox=False)
    assert any("stock_firefox" in p for p in problems(text, row, "linux"))
    row = dict(_row(), exact=False)
    assert any("not an exact e2e row" in p for p in problems(text, row, "linux"))
    row = dict(_row(), extra_steps=[])
    assert any("extra step" in p for p in problems(text, row, "windows"))
