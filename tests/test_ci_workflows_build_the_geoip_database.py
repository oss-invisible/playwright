"""The workflows that run the wrapper's tests launch with the GeoIP database of ci/geoip.json; the release alone looks at the real one.

Without STEALTHFOX_GEOIP_MMDB the core asks GitHub which database is the latest on every call (run 43211837926). tests.yml and e2e.yml (its Linux parts and its Windows parts) make
the database (scripts/ci_lab_geoip.py: the same bytes every run, no download) BEFORE the step that runs pytest. user-install.yml proves the installation a user
gets and is left as it is. publish.yml is the release: it runs the three checks on the REAL database (scripts/ci_real_geoip_check.py) before it uploads, and
nothing else touches it.
"""
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
BUILD = "scripts/ci_lab_geoip.py build"
REAL = "scripts/ci_real_geoip_check.py"
RUNS_PYTEST = {
    "regressions-prove.yml": "      - name: Every row this change adds fails on the code before its fix\n",
    "tests.yml": "      - name: Run pytest\n",
    "tests.yml#first": "      - name: Run pytest (this part of the row of the gate)\n",
    "tests.yml#first-rest": "      - name: Run pytest (every file outside the row of the gate)\n",
    "e2e.yml": "      - name: Run this part of the e2e under a virtual display, without the root ones\n",
    "e2e.yml#windows": "      - name: Run this part of the e2e\n",
    "e2e.yml#control-a": "      - name: The keyboard shortcut selects all (the browser opens on the runner's desktop, as in e2e-hunt.yml)\n",
    "e2e.yml#arm-fonts": "      - name: Run the font tests\n",
    "e2e.yml#network": "      - name: Run the network oracle's A/A\n",
    "e2e.yml#network-windows": "      - name: Run the network oracle's A/A\n",
    "e2e.yml#network-cells": "      - name: Run the CONNECTs to a proxy that asks for credentials, retail and ours\n",
    "e2e.yml#network-cells-doh": "      - name: Run the DoH questions of a visit, retail connected directly and ours behind a proxy\n",
    "e2e.yml#network-cells-slow-doh": "      - name: Run the slow DoH in TRR mode 3, retail connected directly and ours behind a proxy\n",
    "e2e.yml#network-cells-speak": "      - name: Run speak() of an utterance, retail and ours\n",
    "e2e.yml#network-cells-windows": "      - name: Run the CONNECTs to a proxy that asks for credentials, retail and ours\n",
    "e2e.yml#network-cells-windows-doh": "      - name: Run the DoH questions of a visit, retail connected directly and ours behind a proxy\n",
    "e2e.yml#network-cells-windows-slow-doh": "      - name: Run the slow DoH in TRR mode 3, retail connected directly and ours behind a proxy\n",
    "e2e.yml#network-cells-windows-speak": "      - name: Run speak() of an utterance, retail and ours\n",
    "e2e.yml#network-cells-connect-https-rr": "      - name: Run an http page in a CONNECT to its origin, retail in the absolute form and ours behind an HTTP proxy\n",
    "e2e.yml#network-cells-windows-connect-https-rr": "      - name: Run an http page in a CONNECT to its origin, retail in the absolute form and ours behind an HTTP proxy\n",
    "e2e.yml#fakeweb": "      - name: Run the fake web e2e (wrapper.e2e.fakeweb), exactly the tests of its row\n",
    "e2e.yml#fakeweb-windows": "      - name: Run the fake web e2e (wrapper.e2e.fakeweb), exactly the tests of its row\n",
    "e2e.yml#host": "      - name: Run the host oracle's A/A\n",
    "e2e.yml#host-windows": "      - name: Run the host oracle's A/A\n",
    "e2e.yml#page": "      - name: Run the page oracle's A/A\n",
    "e2e.yml#page-windows": "      - name: Run the page oracle's A/A\n",
}


JOBS = {"e2e.yml": "e2e-linux", "e2e.yml#windows": "e2e-windows", "e2e.yml#control-a": "e2e-windows-control-a", "e2e.yml#arm-fonts": "e2e-windows-arm-fonts", "e2e.yml#network": "e2e-network",
        "e2e.yml#network-windows": "e2e-network-windows", "e2e.yml#network-cells": "e2e-network-cells", "e2e.yml#network-cells-doh": "e2e-network-cells", "e2e.yml#network-cells-slow-doh": "e2e-network-cells", "e2e.yml#network-cells-speak": "e2e-network-cells", "e2e.yml#network-cells-connect-https-rr": "e2e-network-cells",
        "e2e.yml#network-cells-windows": "e2e-network-cells-windows", "e2e.yml#network-cells-windows-doh": "e2e-network-cells-windows", "e2e.yml#network-cells-windows-slow-doh": "e2e-network-cells-windows", "e2e.yml#network-cells-windows-speak": "e2e-network-cells-windows", "e2e.yml#network-cells-windows-connect-https-rr": "e2e-network-cells-windows", "e2e.yml#fakeweb": "e2e-fakeweb", "e2e.yml#fakeweb-windows": "e2e-fakeweb-windows",
        "e2e.yml#host": "e2e-host", "e2e.yml#host-windows": "e2e-host-windows",
        "e2e.yml#page": "e2e-page", "e2e.yml#page-windows": "e2e-page-windows"}


#: What one job of the unit suite runs: a leg of the matrix, a part 1 to 5 of the row (unit-first), or the files outside the row (its part 6).
#: The other step of unit-first never runs in the same job, so it is not part of the scope.
OTHER_PART = {"tests.yml#first": "        if: matrix.part == 6\n", "tests.yml#first-rest": "        if: matrix.part != 6\n"}


def _unit_scope(name, text):
    job = "unit-first" if name in OTHER_PART else "unit"
    body = re.search(r"(?ms)^  %s:\n.*?(?=^  [A-Za-z0-9_-]+:[ ]*\n)" % job, text).group(0)
    if name in OTHER_PART:
        steps = re.split(r"(?m)^(?=      - )", body)
        other = [s for s in steps if "- name: Run pytest (" in s and OTHER_PART[name] in s]
        assert len(other) == 1, "%s: unit-first runs one step of pytest in a part and another in the last one" % name
        body = "".join(s for s in steps if s != other[0])
    return body


def _scope(name):
    """The text of one workflow, or of one leg of it: `e2e.yml` is its Linux parts and their check, `e2e.yml#windows` its Windows parts."""
    file, _, leg = name.partition("#")
    text = (WORKFLOWS / file).read_text(encoding="utf-8")
    if file == "tests.yml":
        return _unit_scope(name, text.replace("\r\n", "\n"))
    if file != "e2e.yml":
        return text
    start = text.index("\n  %s:\n" % JOBS[name])
    following = re.search(r"\n  [A-Za-z0-9_-]+:[ ]*\n", text[start + 1:])
    return text[start:start + 1 + following.start()] if following else text[start:]


@pytest.mark.parametrize("name, pytest_step", sorted(RUNS_PYTEST.items()))
def test_the_database_is_made_before_the_step_that_runs_the_tests(name, pytest_step):
    text = _scope(name)
    if name.startswith("tests.yml"):
        whole = (WORKFLOWS / "tests.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
        whole = re.sub(r"(?ms)^  real-geoip-database:\n.*?(?=^  \S)", "", whole)
        assert whole.count(BUILD) == 2 and REAL not in whole, "the two jobs of the unit suite make the database, and no other job of tests.yml"
    assert text.count(BUILD) == 1, "%s makes the GeoIP database %d times" % (name, text.count(BUILD))
    assert pytest_step in text, "the step that runs the tests of %s moved: update this test with it" % name
    assert text.index(BUILD) < text.index(pytest_step), "%s makes the database after the tests started" % name
    assert REAL not in text, "the real database is the release's alone"


def test_the_workflow_that_proves_the_installation_is_left_alone():
    text = (WORKFLOWS / "user-install.yml").read_text(encoding="utf-8")
    assert BUILD not in text and REAL not in text


def test_the_line_round_checks_the_real_database_before_it_signs_and_makes_no_lab_one():
    text = (WORKFLOWS / "tests.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text.count("python " + REAL) == 1
    job = re.search(r"(?ms)^  real-geoip-database:\n.*?(?=^  \S)", text)
    assert job and "python " + REAL in job.group(0) and BUILD not in job.group(0)
    gate = re.search(r"(?m)^  gate:\n(?:    #.*\n)*    needs: \[([^\]]*)\]", text)
    assert gate and "real-geoip-database" in gate.group(1).split(", "), "the verdict is signed without the real database"
    # and no other workflow runs the real checks
    for other in sorted(WORKFLOWS.glob("*.yml")):
        if other.name != "tests.yml":
            assert REAL not in other.read_text(encoding="utf-8"), "%s runs the checks of the release" % other.name


@pytest.mark.parametrize("name, pytest_step", sorted(RUNS_PYTEST.items()))
def test_the_leg_verifies_after_the_tests_that_it_ran_with_the_pinned_database(name, pytest_step):
    text = _scope(name)
    step = "      - name: The leg ran with the pinned GeoIP database\n        if: always()\n"
    assert text.count(step) == 1 and "ci_lab_geoip.py verify" in text, name
    assert text.index(pytest_step) < text.index(step), "%s verifies before the tests ran" % name
    # Two runs of pytest in one step of the leg of the gate: each writes a record of its own, and each record is verified. With one file the second
    # run wrote over what the first had asked GitHub.
    runs = re.findall(r'(?m)^\s*(?:GEOIP_USED_OUT="([^"\n]+)"(?: \\\n\s*| ))?python -m pytest (?:tests/ )?"@\$RUNNER_TEMP', text)
    assert len(runs) == len(set(runs)), "%s: two runs of pytest write the same record of use" % name
    for record in runs:
        assert '--used "%s"' % (record or "$GEOIP_USED_OUT") in text, "%s: the record %s is never verified" % (name, record)


#: Legs whose browser is not started by the pytest of this repository (the web platform suite, the suite of upstream, the snippet of the launch matrix): no record of
#: use is written there (tests/geoip_used.py), and the published version runs in an environment of its own, so the last step of the leg also looks at what stayed on
#: the machine: a database in the cache of the core is there only when a process of the leg went to GitHub for it.
OUTSIDE_PYTEST = {
    "web-tests-part.yml": "      - name: This part, on every side\n",
    "official-suite.yml": "      - name: This part of the suite\n",
    "firefox-launch-matrix.yml": "      - name: Run reporter's exact InvisiblePlaywright snippet\n",
}
#: The database is made before this step: `fetch`, in the action of the engine or in the step of the published version, reads the variable too.
ENGINE_STEP = "      - name: The engine of the round\n"


@pytest.mark.parametrize("name, browser_step", sorted(OUTSIDE_PYTEST.items()))
def test_a_leg_outside_pytest_makes_the_database_first_and_looks_for_a_download_last(name, browser_step):
    text = (WORKFLOWS / name).read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text.count(BUILD) == 1 and REAL not in text, name
    assert text.index(BUILD) < text.index(ENGINE_STEP) < text.index(browser_step), name
    assert "invisible_playwright fetch" not in text.split(BUILD)[0], "%s fetches before the database is made" % name
    steps = [s for s in re.split(r"(?m)^(?=      - )", text) if s.startswith("      - name: The leg ran with the pinned GeoIP database\n")]
    assert len(steps) == 1 and "        if: always()" in steps[0], name
    assert "ci_lab_geoip.py verify --evidence " in steps[0] and " --no-download" in steps[0], name
    assert text.index(browser_step) < text.index(steps[0]), "%s verifies before the browser ran" % name


def test_every_workflow_that_takes_the_engine_of_a_round_makes_the_database():
    texts = {p.name: p.read_text(encoding="utf-8").replace("\r\n", "\n") for p in WORKFLOWS.glob("*.yml")}
    taking = sorted(name for name, text in texts.items() if "uses: ./.github/actions/engine\n" in text)
    assert {"e2e.yml", "web-tests-part.yml", "official-suite.yml", "firefox-launch-matrix.yml"} <= set(taking), "the reader of the workflows lost some"
    assert [name for name in taking if BUILD not in texts[name]] == []


def _jobs_of(text):
    """{job: its lines without comments} of a workflow (PyYAML is not a dependency of this package)."""
    body = "\n".join(line for line in text.split("\njobs:\n", 1)[-1].split("\n") if not line.lstrip().startswith("#"))
    return {m.group(1): m.group(0) for m in re.finditer(r"(?ms)^  ([A-Za-z0-9_-]+):[ ]*\n.*?(?=^  [A-Za-z0-9_-]+:[ ]*\n|\Z)", body)}


def _engine_jobs_without_the_database(text):
    return sorted(job for job, body in _jobs_of(text).items() if "uses: ./.github/actions/engine\n" in body and BUILD not in body)


def test_every_job_that_takes_the_engine_of_a_round_makes_the_database():
    """Judged job by job: a database made by a neighbour job of the same file does nothing for the job that launches."""
    found = {}
    for path in sorted(WORKFLOWS.glob("*.yml")):
        without = _engine_jobs_without_the_database(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
        if without:
            found[path.name] = without
    assert found == {}


def test_a_job_that_takes_the_engine_and_makes_no_database_is_caught_beside_one_that_does():
    text = ("on: push\njobs:\n  made:\n    steps:\n      - uses: ./.github/actions/engine\n      - run: python %s\n"
            "  new:\n    steps:\n      # %s\n      - uses: ./.github/actions/engine\n" % (BUILD, BUILD))
    assert _engine_jobs_without_the_database(text) == ["new"]
