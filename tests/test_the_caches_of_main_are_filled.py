"""`main` fills its own caches: when a push to main reuses the verdict of the pull request no suite runs there, and a pull request reads the caches of
its base branch. main-cache.yml asks for every package list any workflow asks linux-deps.yml for, and for the Python of every job that caches pip."""
import re

import pytest

from _round_workflows import called, every_workflow, jobs, labels, matrix_of, values

pytestmark = pytest.mark.unit

CACHE = "main-cache.yml"
PIP_JOBS = ("pip-linux", "pip-windows")
FAMILY = {"ubuntu": "Linux", "windows": "Windows"}


def _given(block, key):
    """What a call of a workflow gives for `key`, "" when it gives nothing."""
    found = re.search(r"(?m)^      %s:[ \t]*(.*?)[ \t]*$" % key, block)
    return found.group(1).strip("'\"") if found else ""


def _lists_asked(documents):
    """(packages, packages without recommends, with Playwright's roots) of every call of linux-deps.yml outside main-cache.yml."""
    return {(_given(block, "packages"), _given(block, "packages_no_recommends"), bool(_given(block, "playwright_wrapper_ref")))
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
