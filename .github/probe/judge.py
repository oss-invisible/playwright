"""Reads one junit of this probe. ``new``: every test passed. ``old``: both tests of the new file failed by their own assertion."""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET


def outcomes(path):
    seen = {}
    for case in ET.parse(path).getroot().iter("testcase"):
        bad = [child for child in case if child.tag in ("failure", "error", "skipped")]
        key = "%s::%s" % (case.get("classname"), case.get("name"))
        seen[key] = (bad[0].tag, (bad[0].get("message") or "") + (bad[0].text or "")) if bad else ("passed", "")
    return seen


def main(junit, how, count="0"):
    seen = outcomes(junit)
    for key in sorted(seen):
        print("%-8s %s" % (seen[key][0], key))
    print("tests %d, not passed %d" % (len(seen), sum(1 for o, _ in seen.values() if o != "passed")))
    if how == "list":
        return 0
    if how == "all":
        return 0 if len(seen) == int(count) and all(o == "passed" for o, _ in seen.values()) else 1
    if how == "new":
        return 0 if len(seen) == 2 and all(o == "passed" for o, _ in seen.values()) else 1
    wrong = [k for k, (o, text) in seen.items() if o != "failure" or "BROKEN CONTROL:" in text.split("assert", 1)[0]]
    return 0 if len(seen) == 2 and not wrong else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
