"""The browser tests a change adds or touches run fifteen times in its pull request (changed-browser.yml).

Ten runs in a row on one machine and five more, each on a machine of its own with browsers of its own, on each
system whose suite holds the file. A test that does not give the same outcome every time on the same code is a
defect, and so is one that fails every time.

    ci_changed_browser.py pick --base SHA      the files to repeat per system, written to $GITHUB_OUTPUT
    ci_changed_browser.py judge DIR --os NAME  the junit files of every leg, DIR/changed-browser-NAME-LEG/
    ci_changed_browser.py gate --os NAME --judged RESULT  for the gate: a system that was chosen has been judged

Which files: the changed test files that a row of the required suites runs in the ordinary browser environment
(the engine under a display, the retail and the stock Firefox at hand, no root). A browser test that only a
job with a lab of its own can run is named in the log as not repeated, never passed over in silence.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYSTEMS = ("linux", "windows")
#: The ten in a row, then the five machines of their own.
IN_A_ROW = 10
LEGS = ("row", "new-1", "new-2", "new-3", "new-4", "new-5")
RUNS = IN_A_ROW + len(LEGS) - 1
#: The rows e2e.yml runs in its ordinary environment: the parts of the suite and the rows of its `e2e-rows` job that need no root.
ORDINARY = ("wrapper.e2e.suite.", "wrapper.e2e.stock_twin.", "wrapper.e2e.distributions.", "wrapper.e2e.coherence.")
#: Two rows of those families have a job of their own, on another machine or with another control.
OWN_JOB = ("wrapper.e2e.stock_twin.fonts", "wrapper.e2e.suite.windows.control_a")


def _sibling(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ordinary(row) -> bool:
    return row["id"].startswith(ORDINARY) and row["id"] not in OWN_JOB and not row.get("needs_root")


def pick(changed, rows):
    """({system: files to repeat}, {system: {file: the rows that run it}} of the browser tests not repeated)."""
    files, elsewhere = {}, {}
    for system in SYSTEMS:
        browser = [r for r in rows if r.get("marker") == "e2e" and system in r["os"]]
        files[system], elsewhere[system] = [], {}
        for path in changed:
            holding = [r for r in browser if path in r["tests"]]
            if any(ordinary(r) for r in holding):
                files[system].append(path)
            elif holding:
                elsewhere[system][path] = sorted(r["id"] for r in holding)
    return files, elsewhere


def cmd_pick(args) -> int:
    root = Path(args.root)
    changed = _sibling("ci_changed_tests").changed_tests(root, args.base) if args.base else []
    rows = _sibling("ci_verdict").load_required(str(root / "ci" / "required-suites.json"))
    files, elsewhere = pick(changed, rows)
    lines = []
    for system in SYSTEMS:
        for path, ids in sorted(elsewhere[system].items()):
            print("::warning::%s on %s is run only by %s, which needs a job of its own: it is not repeated here" % (path, system, ", ".join(ids)))
        print("%s: %d browser test file(s) to repeat: %s" % (system, len(files[system]), " ".join(files[system]) or "none"))
        lines.append("%s=%s" % (system, " ".join(files[system])))
    lines.append("systems=%s" % " ".join(s for s in SYSTEMS if files[s]))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write("\n".join(lines) + "\n")
    return 0


def outcomes(folder: Path):
    """[(test, passed|failed|skipped)] of every junit file of a leg."""
    found = []
    for path in sorted(folder.rglob("*.xml")):
        for case in ET.parse(path).getroot().iter("testcase"):
            kinds = {child.tag for child in case}
            outcome = "failed" if kinds & {"failure", "error"} else "skipped" if "skipped" in kinds else "passed"
            found.append(("%s::%s" % (case.get("classname"), case.get("name")), outcome))
    return found


def judge(folder: Path, systems):
    """The faults of the repeated runs, one line each; empty when every test gave the same good outcome every time."""
    faults, ran = [], {}
    if not systems:
        return faults
    for system in systems:
        seen = {}
        for leg in LEGS:
            name = "changed-browser-%s-%s" % (system, leg)
            found = outcomes(folder / name)
            if not found:
                faults.append("%s ran nothing, or left no junit file" % name)
            for test, outcome in found:
                seen.setdefault(test, []).append(outcome)
        for test, got in sorted(seen.items()):
            count = Counter(got)
            said = ", ".join("%d %s" % (n, o) for o, n in sorted(count.items()))
            if len(count) > 1:
                faults.append("%s on %s gives different outcomes on the same code (%s): that is a defect" % (test, system, said))
            elif "failed" in count:
                faults.append("%s on %s fails every time (%s)" % (test, system, said))
            elif len(got) != RUNS:
                faults.append("%s on %s ran %d times, %d are expected" % (test, system, len(got), RUNS))
            ran[test] = ran.get(test, False) or "passed" in count
    faults += ["%s is skipped on every system that repeats it: it proved nothing" % test
               for test, passed in sorted(ran.items()) if not passed and not any(f.startswith(test + " ") for f in faults)]
    return faults


def cmd_judge(args) -> int:
    faults = judge(Path(args.dir), args.os.split())
    for line in faults:
        print("::error::" + line)
    print("repeated browser tests: %d fault(s)" % len(faults))
    return 1 if faults else 0


def cmd_gate(args) -> int:
    if args.os.split() and args.judged != "success":
        print("::error::changed-browser chose %s and its judge is %r, not success" % (args.os, args.judged))
        return 1
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("pick")
    one.add_argument("--base", default="", help="the base commit of the pull request or of the queue entry; empty repeats nothing")
    one.add_argument("--root", default=str(ROOT))
    one.set_defaults(run=cmd_pick)
    two = sub.add_parser("judge")
    two.add_argument("dir")
    two.add_argument("--os", required=True, help="the systems that had files to repeat")
    two.set_defaults(run=cmd_judge)
    three = sub.add_parser("gate")
    three.add_argument("--os", required=True, help="the systems `pick` chose, empty when it chose none")
    three.add_argument("--judged", required=True, help="the result of the judge job")
    three.set_defaults(run=cmd_gate)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
