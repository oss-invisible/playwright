"""Probe: the page of a hundred scripts on the published package and retail on one machine, to measure how far the ratio of the two stands from one machine and one run to the next."""
import json
import os
import statistics
import sys
import tempfile
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "tests"
sys.path.insert(0, str(TESTS))
os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"

import _hundred_scripts
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _stock_twin import RETAIL_FOCUS_PREFS
from _two_looks_arm import Arm
from _window_origin import CASES
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _reference

ROUNDS = 30
NAMES = ("published", "retail")


def middle(values):
    values = sorted(values)
    cut = len(values) // 4
    return statistics.fmean(values[cut:len(values) - cut])


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    sites = {name: _hundred_scripts.Site() for name in NAMES}
    for site in sites.values():
        site.__enter__()
    loads = {name: {reading: [] for reading in _hundred_scripts.READINGS} for name in NAMES}
    session = RetailSession(retail_executable(), CASES[CASE][0], prefs=RETAIL_FOCUS_PREFS)
    _reference(session.__enter__)
    try:
        retail = _reference(lambda: RetailDriver(session))
        with tempfile.TemporaryDirectory(prefix="probe-noise-", ignore_cleanup_errors=True) as away:
            arm = Arm("published", sys.executable, None, dict(os.environ, PYTHONPATH=str(TESTS)), Path(away))
            try:
                print("published: %r" % arm.ready, flush=True)
                size = arm.ready["inner"]
                for reading in _hundred_scripts.READINGS:
                    listening = reading == "scripts_load_listening"
                    for round_ in range(ROUNDS):
                        for name in NAMES if round_ % 2 == 0 else NAMES[::-1]:
                            url = sites[name].url("/page")
                            if name == "retail":
                                got = _reference(lambda: _hundred_scripts.load(retail, url, False, size))
                            else:
                                got = arm.scripts(url, listening)
                            assert got["inner"] == size and got["count"] == _hundred_scripts.BODIES, (name, got, size)
                            loads[name][reading].append(got["load"])
                    means = {name: middle(loads[name][reading]) for name in NAMES}
                    print("%s published %.1f ms retail %.1f ms ratio %.4f size %r" % (reading, means["published"], means["retail"], means["published"] / means["retail"], size), flush=True)
            finally:
                arm.close()
    finally:
        _reference(lambda: session.__exit__(None, None, None))
        for site in sites.values():
            site.__exit__(None, None, None)
    system, machine = "windows" if sys.platform == "win32" else "linux", os.environ["PROBE_MACHINE"]
    (out / ("noise-%s-%s.json" % (system, machine))).write_text(json.dumps({"system": system, "machine": machine, "loads": loads}), encoding="utf-8")


if __name__ == "__main__":
    main()
