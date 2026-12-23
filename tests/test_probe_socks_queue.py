"""Study only, on a probe branch: runs ``scripts/probe_queue/probe.py`` under the conftest of the suite, so that the launches declare the lab's exit as the e2e do."""
import os
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts" / "probe_queue"))


@pytest.mark.e2e
def test_probe():
    import probe

    probe.main(os.environ["PROBE_WHAT"], os.environ["PROBE_ARM"], os.environ["PROBE_FF"], int(os.environ["PROBE_TURNS"]))
