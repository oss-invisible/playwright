"""An `exact` row of the required suites has, on the system the test runs on, a minimum equal to the number of cases its entries collect.

The rule, as it is written in the docstring of ``scripts/ci_verdict.py`` (the paragraph "AN EXACT ROW IS EXACT ON EVERY SYSTEM IT NAMES"):

    A file named by more than one `exact` row of the required suites has, in every row that names it, a minimum equal to the number of its cases collected on that row's system times the processes the row's job runs it in (`runs`, 1 when absent; a row with `runs` takes it from its job, and a unit test compares the two). A change to the number of cases of a file updates every row that names it, in the same commit; a unit test collects each exact row's files and compares them with the row's effective minimum.

This is that unit test. The judge of a round counts the cases of the junit and, for an `exact` row, wants exactly the minimum
(``scripts/ci_verdict.py``, ``judge``). A file that two or three exact rows name (the case that made the rule: one e2e file named by
``wrapper.e2e.context.sink`` and by one row of the whole-e2e suite on each system) moves the count of all of them when a case is added, and a change that
updates only some of the rows is red in the round, after a long run, with "collected 40 test(s), but the suite is exact: 36". Here that is red at once,
by assertion, in the unit round.

With no browser. For the system the test runs on (Linux or Windows), the rows taken are the effective rows (the list plus its fragments, the loader
``ci_verdict.effective_rows``) with ``exact: true`` whose ``os`` has that system. For each distinct marker one ``pytest --collect-only`` runs, over the union
of the entries of the rows that have it, and each row counts the collected node ids that belong to its entries: a file entry counts the nodes of that
file, a node id counts itself and its parameters, a folder (``x/``) counts the nodes under it. The comparison with the effective minimum is one assertion
at the end that lists EVERY row that is wrong (its id, the system, the collected count, the processes of its job (`runs`), the minimum, and the count of the
files that another exact row names too), so one red tells which rows to update. The collected count is multiplied by the optional ``runs`` of the row (1 when
absent): the job of a row that has it runs the files in that many processes at the same time and its step reads one junit of each, so the minimum is the
cases of one collection times ``runs``. The same test ties the field to its source, on every system and after the counts: for each row with
``runs``, the value is the number of prefixes of ``DUALSTACK_PREFIXES`` in the job ``e2e-dualstack-linux`` of ``.github/workflows/e2e.yml`` (one root
process, one lab, per prefix); a job or a variable that is not found is a red assertion, never a skip. (It is one test and not two, so that no `min_tests`
of the unit suites moves.) A collection that fails is a red assertion with the tail of its output, never a skip.

Known-bad input: the tree of 8dd16cc9, where a case added to a file named by three exact rows raised only two minimums; there the test is red with
"wrapper.e2e.context.sink (windows): collected 40, runs 1, the effective minimum is 36" (its row of ci/regressions.json proves it on that commit). The case of ``runs``: the four rows of the dual-stack matrix on Linux
(``wrapper.e2e.dualstack.linux.1`` to ``.4``) collect 3 cases in one process and their job runs two, so the minimum is 6; without ``runs`` this test said
"collected 3, the effective minimum is 6" on Linux, a red of the check and not of the rows. The green case is the state of the repository.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ROOT / "ci" / "required-suites.json"
E2E_WORKFLOW = ROOT / ".github" / "workflows" / "e2e.yml"
RUNS_JOB = "e2e-dualstack-linux"
sys.path.insert(0, str(ROOT / "scripts"))
import ci_verdict  # noqa: E402  (the loader of the rows: min_tests is the list plus its fragments)

SYSTEM = "windows" if sys.platform.startswith("win") else "linux"
COLLECT_TIMEOUT_SECONDS = 900
MAX_SHARED_LISTED = 12


def _norm(text):
    return text.strip().replace("\\", "/")


def _file_of(entry):
    """The file part of an entry: ``file`` or ``file::test[params]`` -> ``file``; a folder entry has none."""
    entry = _norm(entry)
    if entry.endswith("/"):
        return None
    return entry.split("::", 1)[0]


def _belongs(node, entry):
    """Whether a collected node id is under an entry of a row (file, node id with or without its parameters, folder)."""
    node, entry = _norm(node), _norm(entry)
    if entry.endswith("/"):
        return node.startswith(entry)
    if "::" not in entry:
        return node.split("::", 1)[0] == entry
    return node == entry or node.startswith(entry + "::") or node.startswith(entry + "[")


def _runs_of(row):
    """The processes the row's job runs its files in: the optional ``runs`` (1 when absent); a value that is not an integer above 0 is a red assertion."""
    runs = row.get("runs", 1)
    assert isinstance(runs, int) and not isinstance(runs, bool) and runs > 0, "%s: runs must be an integer above 0, not %r" % (row["id"], runs)
    return runs


def job_prefixes(workflow_text, job):
    """The prefixes of ``DUALSTACK_PREFIXES`` in the ``env`` of the job ``job`` of a workflow, read from its text (the labs the job runs at the same time).

    A job or a variable that is not there is a red assertion, never an empty list.
    """
    lines = workflow_text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.fullmatch(r"  %s:\s*" % re.escape(job), line)), None)
    assert start is not None, "the workflow has no job %r: the `runs` of the rows cannot be tied to their job" % job
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"  [A-Za-z0-9_-]+:\s*$", lines[i])), len(lines))
    for line in lines[start:end]:
        found = re.fullmatch(r'\s+DUALSTACK_PREFIXES:\s*["\']([^"\']*)["\']\s*(#.*)?', line)
        if found:
            prefixes = found.group(1).split()
            assert prefixes, "DUALSTACK_PREFIXES of the job %r is empty" % job
            return prefixes
    raise AssertionError("the job %r has no DUALSTACK_PREFIXES in its env: the `runs` of the rows cannot be tied to their job" % job)


def runs_problems(rows, workflow_text):
    """One line per row with ``runs`` whose value is not the number of prefixes of DUALSTACK_PREFIXES in the job RUNS_JOB; a source not found is an assertion."""
    with_runs = [r for r in rows if "runs" in r]
    assert with_runs, "no row of the required suites has `runs`: the four rows of the dual-stack matrix on Linux run their file in two processes"
    prefixes = job_prefixes(workflow_text, RUNS_JOB)
    return ["%s: runs is %r, the job %s runs %d process(es) (DUALSTACK_PREFIXES: %s)" % (r["id"], r["runs"], RUNS_JOB, len(prefixes), " ".join(prefixes))
            for r in with_runs if _runs_of(r) != len(prefixes)]


def _collect(marker, entries):
    """Every node id ``pytest --collect-only`` finds for the marker over the entries; a failed collection is a red assertion."""
    args = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-o", "addopts="]
    if marker:
        args += ["-m", marker]
    args += sorted(entries)
    done = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=COLLECT_TIMEOUT_SECONDS)
    assert done.returncode == 0, "the collection of the marker %r failed (exit %s): %s" % (
        marker, done.returncode, (done.stdout[-1500:] + done.stderr[-500:]))
    return [_norm(line) for line in done.stdout.splitlines() if "::" in line]


def test_every_exact_row_collects_its_minimum():
    """Each exact row of this system collects exactly its effective ``min_tests``; the message lists every row that does not."""
    all_exact = [r for r in ci_verdict.effective_rows(REQUIRED) if r.get("exact")]
    rows = [r for r in all_exact if SYSTEM in r.get("os", [])]
    assert rows, "no exact row runs on %s: the list cannot be empty" % SYSTEM

    entries_by_marker = {}
    for row in rows:
        entries_by_marker.setdefault(row.get("marker") or "", set()).update(row["tests"])
    collected = {marker: _collect(marker, entries) for marker, entries in entries_by_marker.items()}

    wrong = []
    for row in rows:
        nodes = [n for n in collected[row.get("marker") or ""] if any(_belongs(n, e) for e in row["tests"])]
        runs = _runs_of(row)
        if len(nodes) * runs == row["min_tests"]:
            continue
        shared = []
        for entry in row["tests"]:
            file = _file_of(entry)
            others = sorted(o["id"] for o in all_exact if o["id"] != row["id"] and file in {_file_of(e) for e in o["tests"]})
            if file and others:
                shared.append("%s: %d case(s) in this row, also named by %s" % (
                    file, sum(1 for n in nodes if n.split("::", 1)[0] == file), ", ".join(others)))
        shared = sorted(set(shared))
        if len(shared) > MAX_SHARED_LISTED:  # a row that lists hundreds of files (the whole unit suite) would bury the message
            shared = shared[:MAX_SHARED_LISTED] + ["... and %d more file(s) that other exact rows name" % (len(shared) - MAX_SHARED_LISTED)]
        wrong.append("%s (%s): collected %d, runs %d, the effective minimum is %d%s" % (
            row["id"], SYSTEM, len(nodes), runs, row["min_tests"], ("; " + "; ".join(shared)) if shared else ""))
    assert not wrong, ("%d exact row(s) of %s do not collect their minimum; update every row that names the file, in the same commit (a fragment of "
                       "ci/required-suites.d for each):\n  %s" % (len(wrong), SYSTEM, "\n  ".join(wrong)))

    # The source of `runs`, after the counts (a tree whose rows are wrong in their counts says so first).
    bad_runs = runs_problems(all_exact, E2E_WORKFLOW.read_text(encoding="utf-8"))
    assert not bad_runs, "the `runs` of a row is the number of processes of its job:\n  " + "\n  ".join(bad_runs)
