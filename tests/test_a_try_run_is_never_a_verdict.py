"""A run of .github/workflows/e2e-cells.yml, with a `patch` or without, is never a verdict: it runs what was asked, on content
no commit may hold, so no judge of this repository can take it for one.

The judges read a commit by the names of its check-runs (the required check `gate` of main, and scripts/e2e_is_green.py for
every name that starts with `e2e`, in any segment of `<caller job> / <job>`), and a release reads the runs of tests.yml on a
push. Each rule here has a case that breaks it.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ci_e2e_cells as cells  # noqa: E402
import e2e_is_green  # noqa: E402

pytestmark = pytest.mark.unit

WORKFLOWS = ROOT / ".github" / "workflows"
CELLS = (WORKFLOWS / "e2e-cells.yml").read_text(encoding="utf-8")
APPLY = 'python "$RUNNER_TEMP/ci_try_patch.py" apply'
#: The only places the input `patch` may be named: whether it is there. Its text is read from the event file, never passed
#: to an env, a command or an action, which the log of a run prints.
ASKS_IF_THERE = "inputs.patch != ''"


def jobs_of(text: str) -> dict[str, str]:
    body = text[text.index("\njobs:\n") + len("\njobs:\n"):]
    parts = re.split(r"(?m)^  ([A-Za-z0-9_-]+):\n", body)
    return dict(zip(parts[1::2], parts[2::2]))


def job_name(job: str, code: str) -> str:
    found = re.search(r"(?m)^    name: (.+)$", code)
    return found.group(1).strip() if found else job


def check_names(text: str) -> list[str]:
    """The names of the check-runs a run leaves on its commit."""
    names = []
    for job, code in jobs_of(text).items():
        called = re.search(r"(?m)^    uses: \./\.github/workflows/(\S+)$", code)
        if not called:
            names.append(job_name(job, code))
            continue
        inner = (WORKFLOWS / called.group(1)).read_text(encoding="utf-8")
        names += ["%s / %s" % (job_name(job, code), job_name(j, c)) for j, c in jobs_of(inner).items()]
    return names


def problems(text: str) -> list[str]:
    bad = []
    on = re.search(r"(?ms)^on:\n(.*?)^\S", text)
    triggers = re.findall(r"(?m)^  ([a-z_]+):", on.group(1)) if on else []
    if triggers != ["workflow_dispatch"]:
        bad.append("it starts on %s: only a dispatch" % triggers)
    title = re.search(r"(?m)^run-name: (.+)$", text)
    if not title or "(inputs.patch != '' || inputs.base != '') && 'try'" not in title.group(1):
        bad.append("the title of a run with a patch does not start with `try`")
    for name in check_names(text):
        segments = name.split(" / ")
        if "gate" in segments:
            bad.append("the check-run %r has the name of the required check of main" % name)
        if e2e_is_green.verdict([{"name": name, "conclusion": "success"}], "e2e")[0] != e2e_is_green.REFUSED_ABSENT:
            bad.append("the check-run %r is read by the release gate as an e2e" % name)
    for line in text.splitlines():
        if not line.lstrip().startswith("#") and "inputs.patch" in line.replace(ASKS_IF_THERE, ""):
            bad.append("the text of the patch reaches the log: %s" % line.strip())
    for job, code in jobs_of(text).items():
        if "\n    cache-mode: read\n" not in "\n" + code:
            bad.append("the job %s may save a cache entry: no `cache-mode: read`" % job)
        if "uses: actions/checkout@" not in code:
            continue
        # The apply comes before anything of the repository runs: its own actions and its scripts are of the patched tree.
        first_of_the_tree = re.search(r"uses: \./\.github/|scripts/(?!ci_try_patch\.py)", code)
        if APPLY not in code or (first_of_the_tree and code.index(APPLY) > first_of_the_tree.start()):
            bad.append("the job %s runs the tree before the patch is applied to it" % job)
    return bad


def test_a_try_run_cannot_be_read_as_a_verdict():
    assert problems(CELLS) == []


def test_the_release_gate_refuses_a_commit_that_only_has_the_checks_of_a_try_run():
    runs = [{"name": name, "conclusion": "success"} for name in check_names(CELLS)]
    assert len(runs) >= 5
    assert e2e_is_green.verdict(runs, "e2e")[0] == e2e_is_green.REFUSED_ABSENT


@pytest.mark.parametrize("old, new, why", [
    ("on:\n  workflow_dispatch:\n", "on:\n  push:\n  workflow_dispatch:\n", "only a dispatch"),
    ("name: cells (linux, not a gate)", "name: e2e (linux, xvfb)", "read by the release gate"),
    ("name: cells (linux, not a gate)", "name: gate", "required check"),
    ("&& 'try' ||", "&& 'e2e cells' ||", "does not start with `try`"),
    ("    cache-mode: read\n", "", "may save a cache entry"),
    ("  CELLS_TESTS:", "  CELLS_PATCH: ${{ inputs.patch }}\n  CELLS_TESTS:", "reaches the log"),
    (APPLY, "true", "before the patch is applied"),
])
def test_each_way_of_passing_for_a_verdict_is_seen(old, new, why):
    assert old in CELLS
    found = problems(CELLS.replace(old, new, 1))
    assert any(why in line for line in found), found


def test_the_packages_of_a_cell_are_those_the_linux_e2e_asks():
    """One list, read from e2e.yml and never copied: the same Linux, and the same cache entry, which the rounds of main save."""
    e2e = (WORKFLOWS / "e2e.yml").read_text(encoding="utf-8")
    packages = cells.deps_packages(e2e)
    assert "xvfb" in packages.split() and "packages: %s\n" % packages in e2e
    assert "packages: ${{ needs.plan.outputs.packages }}" in jobs_of(CELLS)["linux-deps-cells"]
    with pytest.raises(SystemExit, match="linux-deps"):
        cells.deps_packages(e2e.replace("uses: ./.github/workflows/linux-deps.yml", "uses: ./.github/workflows/other.yml"))
