"""The rows of E and F as one line per measure, arm and quantity: how many, median, p90, worst, how many over 20 s."""
from __future__ import annotations

import math
import re
import statistics
import sys

got, bad = {}, {}
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    m = re.match(r"ROW (close|small|big) (\w+) block=\d+ n=(\d+) (.*)", line.rstrip())
    if not m:
        continue
    mode, arm, n, rest = m.group(1), m.group(2), int(m.group(3)), m.group(4)
    if "raised=" in rest or "whole=False" in rest:
        bad[(mode, arm)] = bad.get((mode, arm), 0) + 1
    for name, value in re.findall(r"(\w+_ms)=(\d+)", rest):
        # the first download of a browser also builds Firefox's list: it is shown apart
        first = ":first" if mode == "small" and n == 1 else ""
        got.setdefault((mode, arm, name + first), []).append(int(value))

for (mode, arm, name), values in sorted(got.items()):
    values.sort()
    print("ROW sum %s %s %s count=%d median=%d p90=%d max=%d over20s=%d bad=%d" % (
        mode, arm, name, len(values), statistics.median(values), values[math.ceil(len(values) * 0.9) - 1], values[-1],
        sum(v > 20000 for v in values), bad.get((mode, arm), 0)))
for key in sorted(set(bad) - {(m, a) for m, a, _ in got}):
    print("ROW sum %s %s no values bad=%d" % (key[0], key[1], bad[key]))
