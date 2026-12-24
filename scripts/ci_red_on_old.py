#!/usr/bin/env python3
"""red-on-old probe: plan (the matrix from ci/red-on-old-e2e.json) and verdict (the junit of the two arms of a row).

A row is proved only when an expected test FAILS (a <failure>, not an <error> of the setup) with the expected text while the
hook is off, and the same tests pass with it on."""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROWS = json.loads((Path(__file__).resolve().parents[1] / "ci" / "red-on-old-e2e.json").read_text(encoding="utf-8"))


def plan():
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
        for system in ("linux", "windows"):
            rows = [{"key": r["key"], "tests_text": " ".join(r["tests"])} for r in ROWS if system in r["os"]]
            fh.write("%s=%s\n" % (system, json.dumps(rows)))


def cases(folder):
    for path in Path(folder).rglob("*.xml"):
        for case in ET.parse(path).getroot().iter("testcase"):
            bad = [(c.tag, (c.get("message") or "") + "\n" + (c.text or "")) for c in case if c.tag in ("failure", "error", "skipped")]
            yield case.get("name"), bad[0] if bad else ("passed", "")


def verdict(work):
    key = os.environ["ROW"]
    expect = next(r["tests"] for r in ROWS if r["key"] == key)
    off, control = list(cases(Path(work) / "off")), list(cases(Path(work) / "control"))
    lines, proved, control_ok = [], [], True
    for node, pattern in expect.items():
        want = node.split("::")[1]
        same = lambda name: name == want or ("[" not in want and name.split("[")[0] == want)
        for name, (kind, text) in off:
            if same(name):
                hit = kind == "failure" and re.search(pattern, text)
                if hit:
                    proved.append(name)
                first = next((x for x in text.splitlines() if x.strip()), "")[:200]
                lines.append("off %s: %s%s %s" % (name, kind, " EXPECTED" if hit else "", "" if hit else first))
        seen = [kind for name, (kind, _) in control if same(name)]
        if not seen or "passed" not in seen or any(k in ("failure", "error") for k in seen):
            control_ok = False
        lines.append("control %s: %s" % (node.split("::")[1], seen))
    result = "PROVED" if proved and control_ok else "NOT PROVED"
    lines.append("ROW %s: %s (red with the hook off: %d, control %s)" % (key, result, len(proved), "green" if control_ok else "NOT green"))
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write("```\n" + "\n".join(lines) + "\n```\n")
    return 0 if result == "PROVED" else 1


if __name__ == "__main__":
    sys.exit(plan() if sys.argv[1] == "plan" else verdict(sys.argv[2]))
