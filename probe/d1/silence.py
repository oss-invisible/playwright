"""Turns off the notifications of a GitHub Windows runner before the measure, as the tests of the package do: while one
holds the front no window of a measure can take it. Does nothing anywhere else."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
import _runner_toasts

for line in _runner_toasts.before_the_tests(sys.platform, os.environ, False):
    print("[runner notifications] %s" % line)
