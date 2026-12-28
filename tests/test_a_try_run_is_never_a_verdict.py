"""A run of .github/workflows/e2e-cells.yml, with a `patch` or without, is never a verdict: it runs what was asked, on content
no commit may hold, so no judge of this repository can take it for one.

The judges read a commit by the names of its check-runs (the required check `gate` of main, and scripts/e2e_is_green.py for
every name that starts with `e2e`, in any segment of `<caller job> / <job>`), and a release reads the runs of tests.yml on a
push. Each rule here has a case that breaks it.

The log of a run is public, and two things would print the text of a patch in it. A step or a job that is handed
`inputs.patch`. And a job of a CALLED workflow: its first lines list the inputs of the dispatch, unless that workflow
declares an input of the same name, whose value (empty, by default) is then the one listed (measured on runs of this
repository).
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
#: A whole context holds the patch too.
WHOLE_CONTEXT = re.compile(r"toJSON\(\s*(?:inputs|github(?:\.event(?:\.inputs)?)?)\s*\)", re.IGNORECASE)
CALL = re.compile(r"(?m)^    uses: \./\.github/workflows/(\S+)$")


def read_workflow(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def jobs_of(text: str) -> dict[str, str]:
    body = text[text.index("\njobs:\n") + len("\njobs:\n"):]
    parts = re.split(r"(?m)^  ([A-Za-z0-9_-]+):\n", body)
    return dict(zip(parts[1::2], parts[2::2]))


def job_name(job: str, code: str) -> str:
    found = re.search(r"(?m)^    name: (.+)$", code)
    return found.group(1).strip() if found else job


def check_names(text: str, read=read_workflow) -> list[str]:
    """The names of the check-runs a run leaves on its commit."""
    names = []
    for job, code in jobs_of(text).items():
        called = CALL.search(code)
        if not called:
            names.append(job_name(job, code))
            continue
        inner = read(called.group(1))
        names += ["%s / %s" % (job_name(job, code), job_name(j, c)) for j, c in jobs_of(inner).items()]
    return names


def declares_an_empty_patch(text: str) -> bool:
    """Whether a called workflow has an input `patch` of its own, empty when nothing is passed."""
    call = re.search(r"(?m)^  workflow_call:\n((?:(?:    .*)?\n)*)", text)
    inputs = call and re.search(r"(?m)^    inputs:\n((?:(?:      .*)?\n)*)", call.group(1))
    patch = inputs and re.search(r"(?m)^      patch:\n((?:        .*\n)*)", inputs.group(1))
    return bool(patch and re.search(r"(?m)^        default: (?:''|\"\")$", patch.group(1)))


def calls_of(text: str, read) -> list[str]:
    """Every workflow a run of `text` calls, however deep."""
    found = []
    for name in CALL.findall(text):
        found += [name] + calls_of(read(name), read)
    return found


def problems(text: str, read=read_workflow) -> list[str]:
    bad = []
    for name in sorted(set(calls_of(text, read))):
        if not declares_an_empty_patch(read(name)):
            bad.append("%s declares no empty input `patch`: the log of each of its jobs prints the one of the dispatch" % name)
    for job, code in jobs_of(text).items():
        if not re.search(r"(?m)^    uses: ", code):
            continue
        if not CALL.search(code):
            bad.append("the job %s calls a workflow that is not of this tree: nothing says what its log prints" % job)
        needs = re.search(r"(?m)^    needs: (.+)$", code)
        if not needs or "plan" not in re.findall(r"[A-Za-z0-9_-]+", needs.group(1)):
            bad.append("the job %s calls a workflow without `needs: plan`: it starts before the patch is checked" % job)
        if re.search(r"(?m)^    if: .*\b(?:always|failure|cancelled)\(\)", code):
            bad.append("the job %s calls a workflow and starts even when the patch is refused" % job)
    on = re.search(r"(?ms)^on:\n(.*?)^\S", text)
    triggers = re.findall(r"(?m)^  ([a-z_]+):", on.group(1)) if on else []
    if triggers != ["workflow_dispatch"]:
        bad.append("it starts on %s: only a dispatch" % triggers)
    title = re.search(r"(?m)^run-name: (.+)$", text)
    if not title or "(inputs.patch != '' || inputs.base != '') && 'try'" not in title.group(1):
        bad.append("the title of a run with a patch does not start with `try`")
    for name in check_names(text, read):
        segments = name.split(" / ")
        if "gate" in segments:
            bad.append("the check-run %r has the name of the required check of main" % name)
        if e2e_is_green.verdict([{"name": name, "conclusion": "success"}], "e2e")[0] != e2e_is_green.REFUSED_ABSENT:
            bad.append("the check-run %r is read by the release gate as an e2e" % name)
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        if "inputs.patch" in line.replace(ASKS_IF_THERE, "") or WHOLE_CONTEXT.search(line):
            bad.append("the text of the patch is handed on, and the log prints what is handed on: %s" % line.strip())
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
    ("  CELLS_TESTS:", "  CELLS_PATCH: ${{ inputs.patch }}\n  CELLS_TESTS:", "is handed on"),
    ("  CELLS_TESTS:", "  CELLS_ALL: ${{ toJSON(inputs) }}\n  CELLS_TESTS:", "is handed on"),
    (APPLY, "true", "before the patch is applied"),
    ("  core-on-index:\n    needs: plan\n", "  core-on-index:\n", "without `needs: plan`"),
    ("    if: needs.plan.outputs.linux == 'true'\n    cache-mode: read\n    uses:",
     "    if: always()\n    cache-mode: read\n    uses:", "even when the patch is refused"),
    ("    uses: ./.github/workflows/linux-deps.yml\n", "    uses: o/r/.github/workflows/linux-deps.yml@main\n",
     "not of this tree"),
])
def test_each_way_of_passing_for_a_verdict_is_seen(old, new, why):
    assert old in CELLS
    found = problems(CELLS.replace(old, new, 1))
    assert any(why in line for line in found), found


@pytest.mark.parametrize("called", ["core-on-index.yml", "linux-deps.yml"])
@pytest.mark.parametrize("line, broken", [
    (r"      patch:\n", "      other:\n"),
    (r"      patch:\n        type: string\n        default: ''", "      patch:\n        type: string\n        default: x"),
], ids=["renamed", "a default that is not empty"])
def test_a_called_workflow_without_its_own_empty_patch_is_seen(called, line, broken):
    def read(name):
        text = read_workflow(name)
        if name != called:
            return text
        text, hits = re.subn("(?m)^" + line, lambda _: broken, text)
        assert hits == 1
        return text

    found = problems(CELLS, read)
    assert any(line.startswith(called + " declares no empty input `patch`") for line in found), found


def test_a_new_called_workflow_without_a_patch_input_is_seen():
    text = CELLS + "\n  more:\n    needs: plan\n    cache-mode: read\n    uses: ./.github/workflows/new.yml\n"
    new = "name: new\non:\n  workflow_call:\njobs:\n  one:\n    runs-on: ubuntu-latest\n"
    found = problems(text, lambda name: new if name == "new.yml" else read_workflow(name))
    assert [line for line in found if line.startswith("new.yml declares no empty input `patch`")], found


def test_the_packages_of_a_cell_are_those_the_linux_e2e_asks():
    """One list, read from e2e.yml and never copied: the same Linux, and the same cache entry, which the rounds of main save."""
    e2e = (WORKFLOWS / "e2e.yml").read_text(encoding="utf-8")
    packages = cells.deps_packages(e2e)
    assert "xvfb" in packages.split() and "packages: %s\n" % packages in e2e
    assert "packages: ${{ needs.plan.outputs.packages }}" in jobs_of(CELLS)["linux-deps-cells"]
    with pytest.raises(SystemExit, match="linux-deps"):
        cells.deps_packages(e2e.replace("uses: ./.github/workflows/linux-deps.yml", "uses: ./.github/workflows/other.yml"))
