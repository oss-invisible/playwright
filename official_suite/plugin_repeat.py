"""`-p plugin_repeat`: every test runs PROBE_REPEAT times in one process (pytest drops a repeated node id). Probe branch only."""
import os

import pytest


def pytest_generate_tests(metafunc):
    metafunc.fixturenames.append("probe_round")
    metafunc.parametrize("probe_round", range(int(os.environ["PROBE_REPEAT"])))


@pytest.fixture
def probe_round(request):
    return request.param
