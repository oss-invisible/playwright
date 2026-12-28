"""`main` fills its own caches: when a push to main reuses the verdict of the pull request no suite runs there, and a pull request reads the caches of
its base branch. main-cache.yml asks for every package list any workflow asks linux-deps.yml for, and for the Python of every job that caches pip."""
import re

import pytest

from _round_workflows import called, every_workflow, jobs, labels, matrix_of, values

pytestmark = pytest.mark.unit

CACHE = "main-cache.yml"
PIP_JOBS = ("pip-linux", "pip-windows")
FAMILY = {"ubuntu": "Linux", "windows": "Windows"}
# A call may take its list from an output of a job of its own file. It is then the list of another call, and only while the step that writes the output
# runs the command named here: (file, the expression) -> (the file and the job of the call that owns the list, the writing job, its command).
# The command reads that list from the file itself (tests/test_a_try_run_is_never_a_verdict.py asks it).
TAKEN_FROM = {
    ("e2e-cells.yml", "${{ needs.plan.outputs.packages }}"): ("e2e.yml", "linux-deps-e2e", "plan", "python3 scripts/ci_e2e_cells.py plan"),
}


def _given(block, key):
    """What a call of a workflow gives for `key`, "" when it gives nothing."""
    found = re.search(r"(?m)^      %s:[ \t]*(.*?)[ \t]*$" % key, block)
    return found.group(1).strip("'\"") if found else ""


def _list_of(documents, name, block):
    """The packages a call asks for. An expression nobody declares stays as written, and no row of main-cache.yml is equal to it."""
    said = _given(block, "packages")
    if (name, said) not in TAKEN_FROM:
        return said
    owner, call, job, command = TAKEN_FROM[name, said]
    writer = jobs(documents[name])[job]
    wrote = any(step.startswith("id: plan\n") and re.search(r"(?m)^        run: %s$" % re.escape(command), step) for step in _steps(writer))
    if _given(writer, "packages") != "${{ steps.plan.outputs.packages }}" or not wrote:
        return said
    return _given(jobs(documents[owner])[call], "packages")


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


def test_a_list_taken_from_the_e2e_is_the_one_main_keeps():
    documents = dict(every_workflow(), **{"e2e-cells.yml": _cells()})
    assert _lists_asked(documents) == _lists_filled(documents[CACHE])


@pytest.mark.parametrize("cells", [_cells(command="echo packages=vim >> $GITHUB_OUTPUT"), _cells(output="vim")],
                         ids=["another-command", "another-output"])
def test_a_list_from_anywhere_else_is_a_list_main_does_not_keep(cells):
    documents = dict(every_workflow(), **{"e2e-cells.yml": cells})
    assert _lists_asked(documents) - _lists_filled(documents[CACHE])


def test_a_list_taken_by_a_file_nobody_declares_is_a_list_main_does_not_keep():
    documents = dict(every_workflow(), **{"e2e-other.yml": _cells()})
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
