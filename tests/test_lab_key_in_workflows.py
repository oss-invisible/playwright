"""The workflows that open the engine pass the laboratory secret, and no other job does.

A browser of this version starts only with a key. The rule is ``invisible_core.testing.workflows``; the lists are of the
jobs of this repository.
"""
from __future__ import annotations

import pathlib

from invisible_core.testing import workflows

ROOT = pathlib.Path(__file__).resolve().parents[1]
_ROWS = ["e2e-linux", "e2e-windows", "e2e-windows-control-a", "engine-cost", "e2e-windows-arm-fonts", "e2e-network", "e2e-network-cells",
         "e2e-network-windows", "e2e-network-cells-windows", "e2e-rows", "e2e-rows-windows", "e2e-fakeweb", "e2e-fakeweb-windows", "e2e-load",
         "e2e-load-windows", "e2e-host", "e2e-host-windows", "e2e-page", "e2e-page-windows", "e2e-page-final", "e2e-page-final-windows",
         "e2e-dualstack-linux", "e2e-f94-linux", "e2e-dualstack-windows"]
OPENS = {
    "e2e.yml": _ROWS,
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
