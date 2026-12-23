"""Proof only, never merged: 20 alternated launches (launch -> new_page -> about:blank) of two engine packages.

``python time_launch.py <before_firefox> <before_seal> <after_firefox> <after_seal>``; the median of ``after`` may exceed the
median of ``before`` by 2% at most. Each launch is a process of its own, with the seal of its package.
"""

import json
import os
import statistics
import subprocess
import sys

ONE = """
import sys, time
from invisible_playwright import InvisiblePlaywright
start = time.perf_counter()
with InvisiblePlaywright(seed=42, headless=True, binary_path=sys.argv[1]) as browser:
    browser.new_page().goto("about:blank")
    print("MS", (time.perf_counter() - start) * 1000)
"""


def launch(firefox, seal):
    done = subprocess.run([sys.executable, "-c", ONE, firefox], env=dict(os.environ, INVISIBLE_SEAL_FILE=seal),
                          capture_output=True, text=True, timeout=300)
    lines = [line for line in done.stdout.splitlines() if line.startswith("MS ")]
    if done.returncode or not lines:
        sys.exit("a launch failed (exit %s): %s" % (done.returncode, done.stderr[-2000:]))
    return float(lines[0][3:])


def main(before, before_seal, after, after_seal):
    sides = {"before": (before, before_seal), "after": (after, after_seal)}
    for firefox, seal in sides.values():
        launch(firefox, seal)  # not counted: fills the caches of the runner
    times = {name: [] for name in sides}
    for turn in range(20):
        for name in (("before", "after") if turn % 2 == 0 else ("after", "before")):
            times[name].append(launch(*sides[name]))
    medians = {name: statistics.median(values) for name, values in times.items()}
    delta = (medians["after"] / medians["before"] - 1) * 100
    print(json.dumps({"times_ms": times, "median_ms": medians, "delta_percent": delta}))
    sys.exit(0 if delta <= 2.0 else 1)


if __name__ == "__main__":
    main(*sys.argv[1:])
