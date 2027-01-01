"""The workflows that open the engine pass the laboratory secret, and no other job does.

A browser of this version starts only with a key. The rule is ``invisible_core.testing.workflows``; the lists are of the
jobs of this repository.
"""
from __future__ import annotations

import pathlib

import pytest
from invisible_core.testing import workflows

#: the reader of workflow files of this suite (the install job's lock holds no YAML library)
from test_the_round_of_the_merge_queue_runs_the_jobs_of_a_pull_request import read

ROOT = pathlib.Path(__file__).resolve().parents[1]
_ROWS = ["e2e-linux", "e2e-windows", "e2e-windows-control-a", "engine-cost", "e2e-windows-arm-fonts", "e2e-network", "e2e-network-cells",
         "e2e-network-windows", "e2e-network-cells-windows", "e2e-rows", "e2e-rows-windows", "e2e-fakeweb", "e2e-fakeweb-windows", "e2e-load",
         "e2e-load-windows", "e2e-host", "e2e-host-windows", "e2e-page", "e2e-page-windows", "e2e-page-final", "e2e-page-final-windows",
         "e2e-dualstack-linux", "e2e-f94-linux", "e2e-dualstack-windows"]
OPENS = {
    "bench.yml": ["measure"],
    "e2e.yml": _ROWS,
    "changed-browser.yml": ["run-linux", "run-windows"],
    "e2e-cells.yml": ["linux", "windows"],
    "e2e-hunt.yml": ["hunt"],
    "fakeweb.yml": ["walk"],
    "firefox-launch-matrix.yml": ["smoke"],
    "install-lab.yml": ["download"],
    "linux-images.yml": ["cell", "engine"],
    "official-suite.yml": ["part"],
    "real-sites.yml": ["round"],
    "regressions-prove.yml": ["regressions-prove"],
    "two-looks.yml": ["look", "more"],
    "web-tests-part.yml": ["bank"],
}
#: The test of this job makes the key of the browser it drives.
OWN_KEY = {"user-install.yml": ["install"]}
#: The jobs whose text reads like a start and open no command channel: the key is not theirs.
CLOSED = {
    "real-sites.yml": {"admit": "opens the sites with stock Firefox only"},
    "tests.yml": {"gate": "the verdict and the signature of the other jobs: no engine"},
}


def test_every_job_that_opens_the_engine_passes_the_key_and_no_other():
    assert workflows.problems(ROOT / ".github" / "workflows", opens=OPENS, own_key=OWN_KEY, closed=CLOSED) == []


#: A run of these holds the repository's secrets while what it runs can come from outside: no workflow that holds the laboratory key starts on them.
OUTSIDERS = {"pull_request_target", "workflow_run"}
LAB = "secrets.TRACKING_LAB_KEY"


def started_by_outsiders(texts):
    """The workflows that hold the laboratory key and can start, themselves or through a caller, on an event of an outsider."""
    specs = {name: read(text) for name, text in texts.items()}

    def events(name, seen=()):
        on = specs[name]["on"]
        out = {on} if isinstance(on, str) else set(on)
        for other, spec in specs.items():
            if other not in seen and any(str(job.get("uses", "")).endswith("/workflows/" + name) for job in spec["jobs"].values()):
                out |= events(other, (*seen, name))
        return out

    return ["%s holds the laboratory key and can be started by %s" % (name, ", ".join(sorted(events(name) & OUTSIDERS)))
            for name, text in sorted(texts.items()) if LAB in text and events(name) & OUTSIDERS]


def test_no_workflow_that_holds_the_laboratory_key_starts_on_an_event_of_an_outsider():
    texts = {path.name: path.read_text(encoding="utf-8") for path in sorted((ROOT / ".github" / "workflows").glob("*.yml"))}
    assert sum(LAB in text for text in texts.values()) >= 10
    assert started_by_outsiders(texts) == []


_HOLDER = "on:\n  workflow_call:\njobs:\n  look:\n    runs-on: ubuntu-latest\n    env:\n      TRACKING_LAB_KEY: ${{ secrets.TRACKING_LAB_KEY }}\n    steps:\n      - run: true\n"
_CALLER = "on:\n  %s:\njobs:\n  look:\n    uses: ./.github/workflows/holder.yml\n"


@pytest.mark.parametrize("texts, red", [
    ({"holder.yml": _HOLDER.replace("workflow_call", "pull_request_target")}, "pull_request_target"),
    ({"holder.yml": _HOLDER, "caller.yml": _CALLER % "workflow_run"}, "workflow_run"),
    ({"holder.yml": _HOLDER, "middle.yml": _CALLER % "workflow_call", "far.yml": (_CALLER % "pull_request_target").replace("holder", "middle")}, "pull_request_target"),
])
def test_a_laboratory_key_behind_an_event_of_an_outsider_is_red(texts, red):
    assert started_by_outsiders(texts) == ["holder.yml holds the laboratory key and can be started by %s" % red]


def test_a_laboratory_key_behind_a_pull_request_is_no_problem():
    assert started_by_outsiders({"holder.yml": _HOLDER, "caller.yml": _CALLER % "pull_request"}) == []
