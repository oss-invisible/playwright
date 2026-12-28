"""`main` fills its own caches: when a push to main reuses the verdict of the pull request no suite runs there, and a pull request reads the caches of
its base branch. main-cache.yml asks for every package list any workflow asks linux-deps.yml for, and for the Python of every job that caches pip."""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from _round_workflows import WORKFLOWS, called, every_workflow, jobs, labels, matrix_of, values

pytestmark = pytest.mark.unit

CACHE = "main-cache.yml"
PIP_JOBS = ("pip-linux", "pip-windows")
FAMILY = {"ubuntu": "Linux", "windows": "Windows"}
# The one shape of a computed list this test can follow to its source.
FROM_A_JOB = re.compile(r"\$\{\{ needs\.([\w-]+)\.outputs\.([\w-]+) \}\}")
FROM_A_STEP = re.compile(r"\$\{\{ steps\.([\w-]+)\.outputs\.([\w-]+) \}\}")
SCRIPT_STEP = r"id: %s\n        run: python3 scripts/(\w+)\.py (\w+)\s*"


def _given(block, key):
    """What a call of a workflow gives for `key`, "" when it gives nothing."""
    found = re.search(r"(?m)^      %s:[ \t]*(.*?)[ \t]*$" % key, block)
    return found.group(1).strip("'\"") if found else ""


def _written_by(script, command, documents):
    """{output: value} the script writes when it runs over these workflows, in a tree of its own that holds nothing else."""
    with tempfile.TemporaryDirectory() as folder:
        tree = Path(folder)
        for part in ("scripts", "tests", ".github/workflows"):
            (tree / part).mkdir(parents=True)
        (tree / "scripts" / script.name).write_bytes(script.read_bytes())
        (tree / "tests" / "named.py").write_text("", encoding="utf-8")
        for name, text in documents.items():
            (tree / ".github" / "workflows" / name).write_text(text, encoding="utf-8")
        written = tree / "written"
        written.write_text("", encoding="utf-8")
        env = dict(os.environ, GITHUB_OUTPUT=str(written), CELLS_TESTS="tests/named.py", CELLS_OS="both", CELLS_REPEAT="1")
        subprocess.run([sys.executable, str(tree / "scripts" / script.name), command], env=env, capture_output=True, check=False, timeout=60)
        return dict(line.split("=", 1) for line in written.read_text(encoding="utf-8").splitlines() if "=" in line)


def _list_of(documents, name, block):
    """The packages a call asks for. A computed list is followed to where it comes from: the output of a job of the same file, the one step that
    writes it, and the script that step runs, run here over the same workflows. Any other way stays as written, and no row of main-cache.yml is
    equal to an expression."""
    said = _given(block, "packages")
    from_job = FROM_A_JOB.fullmatch(said)
    if not from_job:
        return said
    writer = jobs(documents[name]).get(from_job.group(1), "")
    from_step = FROM_A_STEP.fullmatch(_given(writer, from_job.group(2)))
    if not from_step:
        return said
    step, output = from_step.groups()
    ran = [found for found in (re.fullmatch(SCRIPT_STEP % re.escape(step), one) for one in _steps(writer)) if found]
    if len(ran) != 1:
        return said
    script = WORKFLOWS.parents[1] / "scripts" / (ran[0].group(1) + ".py")
    return _written_by(script, ran[0].group(2), documents).get(output, said)


def _lists_asked(documents):
    """(packages, packages without recommends, with Playwright's roots) of every call of linux-deps.yml outside main-cache.yml."""
    return {(_list_of(documents, name, block), _given(block, "packages_no_recommends"), bool(_given(block, "playwright_wrapper_ref")))
            for name, text in documents.items() if name != CACHE for block in jobs(text).values() if called(block) == "linux-deps.yml"}


def _lists_filled(text):
    block = jobs(text)["debs"]
    rows = re.findall(r"(?m)^          - \{ name: [\w-]+, packages: '([^']*)', playwright: (true|false) \}$", block)
    assert len(rows) == len(re.findall(r"(?m)^          - ", block)), "a row of debs in a shape this test does not read"
    return {(packages, "", playwright == "true") for packages, playwright in rows}


def _steps(block):
    return re.split(r"(?m)^      - ", block)


def _pythons(block):
    """(system family, Python) of every leg of a job that caches pip. An exclude that names a key of its own (the copy of the unit suite) drops
    only some legs of a pair, so it drops none of the pairs."""
    cached = [step for step in _steps(block) if re.search(r"(?m)^          cache: pip[ \t]*$", step)]
    if not cached:
        return set()
    said = re.search(r"(?m)^          python-version:[ \t]*(.+?)[ \t]*$", cached[0]).group(1)
    key = re.fullmatch(r"\$\{\{\s*matrix\.(\w+)\s*\}\}", said)
    pythons = values(block, key.group(1)) if key else [said.strip("'\"")]
    assert pythons and all(re.fullmatch(r"3\.\d+", p) for p in pythons), "a python-version this test does not read: %s" % said
    rows = [dict(re.findall(r"(\w+):[ \t]*['\"]?([\w.-]+)", row)) for row in re.findall(r"\{([^}]*)\}", matrix_of(block).partition("exclude:")[2])]
    excluded = [row for row in rows if set(row) <= {"os", "python"}]
    return {(FAMILY[label.split("-")[0]], python) for label in labels(block) for python in pythons
            if not any(row.get("os", label) == label and row.get("python", python) == python for row in excluded)}


def _pythons_asked(documents):
    return set().union(*(_pythons(block) for name, text in documents.items() if name != CACHE for block in jobs(text).values()))


def _filled(text):
    return set().union(*(_pythons(jobs(text)[job]) for job in PIP_JOBS))


def test_it_runs_on_a_push_to_main_and_by_hand_and_judges_no_pull_request():
    on = every_workflow()[CACHE].split("\non:\n")[1].split("\n\n")[0]
    assert re.findall(r"(?m)^  (\w+):", on) == ["push", "workflow_dispatch"]
    assert "    branches: [main]" in on


def test_every_package_list_a_workflow_asks_for_is_kept_by_main():
    documents = every_workflow()
    asked = _lists_asked(documents)
    assert asked, "no workflow asks linux-deps.yml for anything: the reading is wrong"
    assert _lists_filled(documents[CACHE]) == asked

    short = re.sub(r"(?m)^          - \{ name: hunt, .*\n", "", documents[CACHE])
    assert _lists_filled(short) != asked, "a list dropped from main-cache.yml must not pass"


def _cells(command="python3 scripts/ci_e2e_cells.py plan", output="${{ steps.plan.outputs.packages }}"):
    """e2e-cells.yml as far as its list goes."""
    return ("name: e2e cells\njobs:\n  plan:\n    outputs:\n      packages: %s\n    steps:\n      - uses: actions/checkout@v4\n"
            "      - id: plan\n        run: %s\n  linux-deps-cells:\n    uses: ./.github/workflows/linux-deps.yml\n    with:\n"
            "      name: cells\n      packages: ${{ needs.plan.outputs.packages }}\n      playwright_wrapper_ref: ${{ github.sha }}\n") % (output, command)


def _asked_by_the_cells(documents):
    return _list_of(documents, "e2e-cells.yml", jobs(documents["e2e-cells.yml"])["linux-deps-cells"])


def test_a_computed_list_is_what_its_script_writes_and_main_keeps_it():
    documents = every_workflow()
    kept = {packages for packages, _, _ in _lists_filled(documents[CACHE])}
    source = _given(jobs(documents["e2e.yml"])["linux-deps-e2e"], "packages").strip("'\"")
    assert _asked_by_the_cells(documents) == source and source in kept
    assert _asked_by_the_cells(dict(documents, **{"e2e-cells.yml": _cells()})) == source

    moved = dict(documents, **{"e2e.yml": documents["e2e.yml"].replace(source, source + " vim")})
    assert _asked_by_the_cells(moved) == source + " vim", "the list is read from its source, not from a row of this test"
    assert _asked_by_the_cells(moved) not in kept


@pytest.mark.parametrize("cells", [
    _cells(command="echo packages=vim >> $GITHUB_OUTPUT"),
    _cells(command="python3 scripts/ci_e2e_cells.py pinned-core"),  # a script that writes no list
    _cells(output="vim"),
    _cells(command="python3 scripts/ci_e2e_cells.py plan\n        env:\n          X: y"),
], ids=["another-command", "a-command-that-writes-none", "another-output", "a-step-with-more-than-its-command"])
def test_a_list_from_anywhere_else_is_a_list_main_does_not_keep(cells):
    documents = dict(every_workflow(), **{"e2e-cells.yml": cells})
    assert _lists_asked(documents) - _lists_filled(documents[CACHE])


def test_every_python_a_job_caches_pip_for_is_filled_on_main():
    documents = every_workflow()
    asked = _pythons_asked(documents)
    assert ("Linux", "3.11") in asked and ("Windows", "3.11") in asked and ("Windows", "3.12") in asked
    assert asked <= _filled(documents[CACHE]), "main-cache.yml does not fill: %s" % sorted(asked - _filled(documents[CACHE]))

    for job in PIP_JOBS:
        block = jobs(documents[CACHE])[job]
        short = documents[CACHE].replace(block, block.replace("python: ['3.11', ", "python: ["))
        assert not asked <= _filled(short), "a Python dropped from %s must not pass" % job


def test_the_download_happens_only_when_the_entry_is_missing():
    documents = every_workflow()
    for job in PIP_JOBS:
        steps = _steps(jobs(documents[CACHE])[job])
        cached = next(step for step in steps if "cache: pip" in step)
        fill = next(step for step in steps if "pip install" in step)
        assert "if: steps.%s.outputs.cache-hit != 'true'" % re.search(r"(?m)^        id: (\w+)$", cached).group(1) in fill, job
        assert "--require-hashes" in fill, job
