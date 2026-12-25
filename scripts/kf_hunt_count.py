"""Temporary (branch probe/79-key-hunt): how many copies of the held-key test ran in this job, and what the red ones said."""
import glob
import os
import sys
import xml.etree.ElementTree as ET

ran = red = skipped = others_red = 0
for path in glob.glob(os.path.join(sys.argv[1], "e2e-junit-*.xml")):
    for case in ET.parse(path).getroot().iter("testcase"):
        bad = [c for c in case if c.tag in ("failure", "error")]
        if "test_a_key_let_go_hunt_" not in (case.get("classname") or "") + (case.get("file") or ""):
            others_red += 1 if bad else 0
            continue
        if any(c.tag == "skipped" for c in case):
            skipped += 1
            continue
        ran += 1
        if bad:
            red += 1
            print("RED %s: %s" % (case.get("classname"), (bad[0].get("message") or "")[:900]))
print("HUNT ran=%d red=%d skipped=%d other_tests_red=%d" % (ran, red, skipped, others_red))
count = os.path.join(sys.argv[1], "invpw-evidence", "focus", "count.txt")
lines = open(count, encoding="utf-8").read().splitlines() if os.path.exists(count) else []
print("COUNT finished=%d red=%d" % (len(lines), sum(" red=1" in line for line in lines)))
