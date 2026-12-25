"""wpt_bank/ and official_suite/ each hold a judge.py, and the unit suite loads both in one process: each runner gets its own whatever was
imported before it."""
import importlib
import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
NAMES = ("judge", "run", "plugin_trace", "collect", "folders", "webfont_probe", "wpt_bank_run", "wpt_bank_judge", "official_suite_judge")


@pytest.fixture
def clean():
    """No module of either suite is loaded, and the process gets its path and its modules back."""
    path, held = sys.path[:], {name: sys.modules.pop(name) for name in NAMES if name in sys.modules}
    try:
        yield
    finally:
        sys.path[:] = path
        for name in NAMES:
            sys.modules.pop(name, None)
        sys.modules.update(held)


def _web_tests():
    spec = importlib.util.spec_from_file_location("wpt_bank_run", REPO / "wpt_bank" / "run.py")
    module = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.judge


def _upstream_suite():
    sys.path.insert(0, str(REPO / "official_suite"))
    importlib.import_module("judge")      # the bare name, as the tests of official_suite/ import it
    return importlib.import_module("plugin_trace").judge


@pytest.mark.parametrize("order", [(_web_tests, _upstream_suite), (_upstream_suite, _web_tests)], ids=["web-tests-first", "upstream-suite-first"])
def test_each_runner_gets_the_judge_of_its_own_folder(clean, order):
    got = {load: load() for load in order}
    assert Path(got[_web_tests].__file__) == REPO / "wpt_bank" / "judge.py"
    assert Path(got[_upstream_suite].__file__) == REPO / "official_suite" / "judge.py"
