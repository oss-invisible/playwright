"""``junit_lines.py <junit.xml> <label>``: the outcome of every test, without the text of any error (the copies run texts that are not published:
of a failure only the type of the error and the lines of the test files it passed through)."""
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter

found, label = Counter(), sys.argv[2]
for case in ET.parse(sys.argv[1]).getroot().iter("testcase"):
    name = "%s::%s" % (case.get("classname"), case.get("name"))
    bad = [child for child in case if child.tag in ("failure", "error", "skipped")]
    outcome = bad[0].tag if bad else "passed"
    found[outcome] += 1
    extra = ""
    if outcome in ("failure", "error"):
        text = (bad[0].get("message") or "") + "\n" + (bad[0].text or "")
        kind = re.match(r"[A-Za-z_.]*(?:Error|Exception|Timeout|Failed)", text)
        lines = sorted(set(re.findall(r"tests[\\/]([A-Za-z0-9_]+\.py):(\d+)", text)))
        extra = " %s %s" % (kind.group(0) if kind else "?", ",".join("%s:%s" % hit for hit in lines[:6]))
    if outcome != "passed" or "right_after_goto" in name:
        print("TEST %s %s %s%s" % (label, outcome, name, extra))
print("TEST %s total %s" % (label, dict(found)))
