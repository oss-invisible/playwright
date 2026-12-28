"""The workflows that run the wrapper's tests launch with the ready security state of ci/security-state/, so the core asks Mozilla for nothing and runs no generation.

Without STEALTHFOX_SECURITY_STATE the core downloads Mozilla's security-state collections on a cold cache (`invisible_playwright fetch` and the first launch) and has the
engine generate the state from them. tests.yml, fakeweb.yml and e2e.yml (its Linux parts, its Windows parts and the Windows job of Control+A) set the variable
(scripts/ci_lab_security_state.py set) ONCE, before the step that runs pytest and, where the leg has one, before the step that fetches the engine (`fetch` makes the state
present, so it would be the first to download and generate).
user-install.yml proves the installation a user gets and is left as it is.
"""
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
SET = "python scripts/ci_lab_security_state.py set --pin ci/security-state.pin.json"
#: The step that makes the engine present, by workflow: e2e.yml and fakeweb.yml take it from the action of the round (the candidate's on a line, the published one
#: otherwise; the action runs `fetch` for the published one).
FETCH = {"e2e.yml": "      - name: The engine of the round\n",
         "fakeweb.yml": "      - name: The engine of the round\n"}
RUNS_PYTEST = {
    "regressions-prove.yml": "      - name: Every row this change adds fails on the code before its fix\n",
    "tests.yml#unit": "      - name: Run pytest\n",
    "tests.yml#unit-first": "      - name: Run pytest (this part of the row of the gate)\n",
    "install-lab.yml": "      - name: Run the first installs",
    "e2e.yml": "      - name: Run this part of the e2e under a virtual display, without the root ones\n",
    "e2e.yml#windows": "      - name: Run this part of the e2e\n",
    "e2e.yml#control-a": "      - name: The keyboard shortcut selects all",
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
    "fakeweb.yml": "      - name: Profile P2, stock first and ours second",
}


JOBS = {"e2e.yml": "e2e-linux", "e2e.yml#windows": "e2e-windows", "e2e.yml#control-a": "e2e-windows-control-a", "e2e.yml#network": "e2e-network",
        "e2e.yml#network-windows": "e2e-network-windows", "e2e.yml#network-cells": "e2e-network-cells", "e2e.yml#network-cells-doh": "e2e-network-cells", "e2e.yml#network-cells-slow-doh": "e2e-network-cells", "e2e.yml#network-cells-speak": "e2e-network-cells", "e2e.yml#network-cells-connect-https-rr": "e2e-network-cells",
        "e2e.yml#network-cells-windows": "e2e-network-cells-windows", "e2e.yml#network-cells-windows-doh": "e2e-network-cells-windows", "e2e.yml#network-cells-windows-slow-doh": "e2e-network-cells-windows", "e2e.yml#network-cells-windows-speak": "e2e-network-cells-windows", "e2e.yml#network-cells-windows-connect-https-rr": "e2e-network-cells-windows", "e2e.yml#fakeweb": "e2e-fakeweb", "e2e.yml#fakeweb-windows": "e2e-fakeweb-windows",
        "e2e.yml#host": "e2e-host", "e2e.yml#host-windows": "e2e-host-windows",
        "e2e.yml#page": "e2e-page", "e2e.yml#page-windows": "e2e-page-windows"}


def _scope(name):
    """The text of one workflow, or of one leg of it: `e2e.yml` is its Linux parts and their check, `e2e.yml#windows` its Windows parts, `e2e.yml#control-a` the
    Windows job of the keyboard shortcut (it fetches and launches too)."""
    file, _, leg = name.partition("#")
    text = (WORKFLOWS / file).read_text(encoding="utf-8")
    if file != "e2e.yml" and not (file == "tests.yml" and leg):
        return text
    start = text.index("\n  %s:\n" % (leg if file == "tests.yml" else JOBS[name]))
    following = re.search(r"\n  [A-Za-z0-9_-]+:[ ]*\n", text[start + 1:])
    return text[start:start + 1 + following.start()] if following else text[start:]


@pytest.mark.parametrize("name, pytest_step", sorted(RUNS_PYTEST.items()))
def test_the_security_state_is_set_once_before_the_step_that_runs_the_tests(name, pytest_step):
    text = _scope(name)
    assert text.count(SET) == 1, "%s sets the security state %d times" % (name, text.count(SET))
    assert pytest_step in text, "the step that runs the tests of %s moved: update this test with it" % name
    assert text.index(SET) < text.index(pytest_step), "%s sets the security state after the tests started" % name


@pytest.mark.parametrize("name", ["e2e.yml", "e2e.yml#windows", "e2e.yml#control-a", "e2e.yml#network", "e2e.yml#network-windows", "e2e.yml#network-cells", "e2e.yml#network-cells-windows", "e2e.yml#fakeweb", "e2e.yml#fakeweb-windows", "e2e.yml#host", "e2e.yml#host-windows", "e2e.yml#page", "e2e.yml#page-windows", "fakeweb.yml"])
def test_the_security_state_is_set_before_the_engine_is_fetched(name):
    text = _scope(name)
    fetch = FETCH[name.partition("#")[0]]
    assert fetch in text, "the fetch step of %s moved: update this test with it" % name
    assert text.index(SET) < text.index(fetch), "%s fetches before the security state is set: `fetch` would download Mozilla's and generate" % name


def test_tests_yml_sets_the_security_state_in_the_two_jobs_that_run_the_suite_and_nowhere_else():
    assert (WORKFLOWS / "tests.yml").read_text(encoding="utf-8").count(SET) == 2


def test_the_workflow_that_proves_the_installation_is_left_alone():
    assert SET not in (WORKFLOWS / "user-install.yml").read_text(encoding="utf-8")
