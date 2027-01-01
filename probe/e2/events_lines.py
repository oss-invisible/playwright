"""``events_lines.py <junit.xml> <folder of events_tap> <label>``: for every test that failed, the last names and times of what
the client sent and got while it ran. Names, short ids and times only."""
import glob
import json
import sys
import xml.etree.ElementTree as ET

LAST = 120
records = []
for path in glob.glob(sys.argv[2] + "/*.jsonl"):
    with open(path, encoding="utf-8") as lines:
        for line in lines:
            try:
                records.append(json.loads(line))
            except ValueError:
                pass
label = sys.argv[3]
for case in ET.parse(sys.argv[1]).getroot().iter("testcase"):
    if not any(child.tag in ("failure", "error") for child in case):
        continue
    module, name = (case.get("classname") or "").split("."), case.get("name")
    mine = [r for r in records
            if r.get("test", "").endswith("::" + name) and any(part + ".py" in r["test"] for part in module)]
    mine.sort(key=lambda r: r["t"])
    shown = mine[-LAST:]
    print("EVENTS %s %s records=%d shown=%d" % (label, name[:90], len(mine), len(shown)))
    for r in shown:
        rest = " ".join("%s=%s" % (k, r[k]) for k in r if k not in ("t", "d", "m", "s", "test"))
        print("EVENTS %s %8.3f %s %s s=%s %s" % (label, r["t"] - shown[0]["t"], r["d"], r["m"], r["s"], rest))
