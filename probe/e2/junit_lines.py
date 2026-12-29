"""``junit_lines.py <junit.xml> <label>``: the outcome of every test, without the text of any error (the copies run texts that are not published:
of a failure only the type of the error and the lines of the test files it passed through)."""
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter

PHRASES = ("BrowserType.launch", "has been closed", "Connection closed", "seal", "GeoIP", "tracking", "certificate", "executable",
           "crashed", "Protocol error", "NS_ERROR", "timed out", "Timeout", "not found", "fixture", "security state", "profile",
           "permission", "proxy", "version", "setup", "teardown", "No module named")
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
        # only class names, names of Python files and fixed phrases leave the machine: never the words of an error
        classes = sorted(set(re.findall(r"\b[A-Za-z_]*(?:Error|Exception|Timeout|Failed|Closed|Refused|Mismatch)\b", text)))
        files = re.findall(r"([A-Za-z0-9_]+\.py):(\d+)", text)
        said = [p for p in PHRASES if p.lower() in text.lower()]
        extra = " %s %s classes=%s files=%s phrases=%s" % (kind.group(0) if kind else "?", ",".join("%s:%s" % hit for hit in lines[:6]),
                                                         ",".join(classes[:8]), ",".join("%s:%s" % hit for hit in files[-6:]), "|".join(said))
    if outcome != "passed" or "right_after_goto" in name:
        print("TEST %s %s %s%s" % (label, outcome, name, extra))
print("TEST %s total %s" % (label, dict(found)))
