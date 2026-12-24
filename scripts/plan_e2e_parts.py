#!/usr/bin/env python3
"""The e2e parts of the whole-suite rows, computed from the measured seconds (``tests/gates/e2e_run_seconds.json``).

    plan_e2e_parts.py measure --run ID LINUX_1_DIR LINUX_2_DIR ... WINDOWS_1_DIR ...   # junits of a green run -> the seconds file
    plan_e2e_parts.py write                                                            # seconds + current rows -> the new rows

A part is one job of the gate and of ``e2e.yml``: ``scripts/run_e2e.py`` runs its files with ``procs`` browsers (``--dist loadfile``, so a FILE is the unit that
one worker holds) and then its ``wall_clock`` tests alone. The predicted time of a part is ``overhead + makespan(files on procs workers, more tests first, as
xdist schedules them) + wall_clock seconds``. The plan takes the files of the rows of a system and deals them, the longest first, to the part that would end
soonest; the number of parts is the smallest one whose longest part is within the goal: the target, or what the longest single file alone takes (no number of
parts goes under it), rounded up to a minute. No part may pass the limit. ``tests/test_the_e2e_suite_is_accounted_for.py`` runs ``plan`` again and compares it with the rows.
"""
from __future__ import annotations

import argparse
import ast
import collections
import heapq
import json
import math
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECONDS = ROOT / "tests" / "gates" / "e2e_run_seconds.json"
REQUIRED = ROOT / "ci" / "required-suites.json"
FRAGMENTS = ROOT / "ci" / "required-suites.d"
ROW_PREFIX = "wrapper.e2e.suite."
PROCS = 4
OVERHEAD_S = 100      # checkout, install, fetch of the builds: the measured job minus its two passes, rounded up
TARGET_S = 720        # 12 minutes per part
LIMIT_S = 900         # no part above 15 minutes
SYSTEMS = ("linux", "windows")


def part_rows(rows, system):
    """The whole-suite rows of a system, in the order of their number (the Control+A row is not one of them)."""
    pattern = re.compile(re.escape(ROW_PREFIX + system) + r"\.(\d+)$")
    found = [(int(m.group(1)), r) for r in rows for m in [pattern.match(r["id"])] if m]
    return [r for _, r in sorted(found, key=lambda x: x[0])]


def predicted(files, seconds, procs=PROCS, overhead=OVERHEAD_S):
    """Seconds of the job that runs ``files`` (a file with no measure weighs nothing: it was added after the measure)."""
    measured = [(f, seconds[f]) for f in files if f in seconds]
    workers = [0.0] * procs
    for _, (par, _wall, _count) in sorted(measured, key=lambda x: (-x[1][2], x[0])):
        heapq.heapreplace(workers, workers[0] + par)
    return overhead + max(workers) + sum(v[1] for _, v in measured)


def deal(files, seconds, count):
    parts = [[] for _ in range(count)]
    for f in sorted(files, key=lambda f: (-(seconds[f][0] + PROCS * seconds[f][1]), f)):
        best = min(range(count), key=lambda i: (predicted(parts[i] + [f], seconds), sum(seconds[x][0] + PROCS * seconds[x][1] for x in parts[i]), i))
        parts[best].append(f)
    return [sorted(p) for p in parts]


def plan(files, seconds, target=TARGET_S, limit=LIMIT_S):
    """``files`` -> the parts (lists of files). Only the measured files are dealt."""
    files = sorted(f for f in files if f in seconds)
    if not files:
        raise SystemExit("no measured file to deal")
    floor = max(predicted([f], seconds) for f in files)
    goal = 60 * math.ceil(max(target, floor) / 60)      # in whole minutes: the predicted seconds of one run are not more precise than that
    if goal > limit:
        raise SystemExit("one file alone takes %.0f s, over the limit of %d s: split the file" % (floor, limit))
    for count in range(1, len(files) + 1):
        parts = deal(files, seconds, count)
        if max(predicted(p, seconds) for p in parts) <= goal:
            return parts
    raise SystemExit("no number of parts holds %.0f s" % goal)


def _wall_clock(source):
    tree = ast.parse(source)
    marked = lambda nodes: any("wall_clock" in ast.dump(n) for n in nodes)
    whole = any(isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "pytestmark" for t in n.targets) and marked([n.value]) for n in tree.body)
    functions = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and marked(n.decorator_list)}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and marked(node.decorator_list):
            functions |= {n.name for n in node.body if hasattr(n, "name")}
    return whole, functions


def measure(directories, tests=ROOT / "tests"):
    """Junits of the parts of one run -> ``{system: {file: [seconds of the parallel pass, seconds of the wall_clock pass, tests]}}``. A test that moved to another
    file since the run is counted in the file that defines it now."""
    defined = collections.defaultdict(set)
    marks = {}
    for path in sorted(Path(tests).glob("test_*.py")):
        source = path.read_text(encoding="utf-8")
        marks[path.stem] = _wall_clock(source)
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                defined[node.name].add(path.stem)
    found = {s: collections.defaultdict(lambda: [0.0, 0.0, 0]) for s in SYSTEMS}
    for directory in directories:
        name = os.path.basename(os.path.normpath(directory))
        system = name.split(".")[0]
        if system not in found:
            raise SystemExit("%s: the name of a directory of junits starts with linux. or windows." % directory)
        for xml in sorted(Path(directory).glob("*.xml")):
            for case in ET.parse(xml).getroot().iter("testcase"):
                module = case.get("classname").split(".")[1]
                function = case.get("name").split("[")[0]
                if module not in defined.get(function, ()):
                    candidates = defined.get(function, set())
                    if len(candidates) != 1:
                        continue
                    module = next(iter(candidates))
                whole, functions = marks[module]
                entry = found[system]["tests/%s.py" % module]
                entry[1 if whole or function in functions else 0] += float(case.get("time"))
                entry[2] += 1
    return {s: {f: [round(v[0], 1), round(v[1], 1), v[2]] for f, v in sorted(found[s].items())} for s in SYSTEMS}


def fragment_sums():
    sums = collections.Counter()
    for path in sorted(FRAGMENTS.glob("*.json")):
        if path.name != "consumed.json":
            sums.update({k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items() if k != "consumes"})
    return sums


def _collect():
    out = subprocess.run([sys.executable, "-m", "pytest", "tests", "--collect-only", "-q", "-m", "e2e", "-p", "no:cacheprovider", "-o", "addopts="],
                         cwd=str(ROOT), env=dict(os.environ, PYTHONIOENCODING="utf-8"), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if out.returncode != 0:
        raise SystemExit("the collection failed:\n" + out.stdout[-3000:] + out.stderr[-3000:])
    return [line.strip() for line in out.stdout.splitlines() if "::" in line and line.startswith("tests/")]


def write(rows, seconds, collected, fragments):
    """The rows with the parts of the plan: the same entries, the minimums recounted, the base minimum of a row its count less its fragments."""
    rows = [dict(r) for r in rows]
    for system in SYSTEMS:
        old = part_rows(rows, system)
        entries = collections.defaultdict(list)
        for row in old:
            for entry in row["tests"]:
                entries[entry.split("::")[0]].append(entry)
        unmeasured = sorted(f for f in entries if f not in seconds[system])
        if unmeasured:
            raise SystemExit("%s: no measure for %s: measure a run that holds them" % (system, ", ".join(unmeasured)))
        count = lambda part, entries=entries: sum(1 for node in collected for f in part for e in entries[f] if node == e or node.startswith(e + "::") or node.split("[")[0] == e)
        parts = plan(entries, seconds[system])
        ids = [ROW_PREFIX + "%s.%d" % (system, n) for n in range(1, max(len(parts), len(old)) + 1)]
        if len(parts) < len(old):
            raise SystemExit("%s: fewer parts than rows (%d < %d): a row does not leave the list" % (system, len(parts), len(old)))
        # the part with more tests goes to the row with more fragments, so no base minimum is below 1
        order = sorted(range(len(parts)), key=lambda i: (-fragments[ids[i]], i))
        dealt = dict(zip(order, sorted(parts, key=lambda p: (-count(p), p))))
        template = old[-1]
        for i, row_id in enumerate(ids):
            entry_list = sorted({e for f in dealt[i] for e in entries[f]})
            total = count(dealt[i])
            base = total - fragments[row_id]
            if base <= 0:
                raise SystemExit("%s: %d tests, %d in fragments: the base minimum is not above 0" % (row_id, total, fragments[row_id]))
            if i < len(old):
                target = next(r for r in rows if r["id"] == row_id)
            else:
                target = dict(template, id=row_id)
                rows.insert(next(n for n, r in enumerate(rows) if r["id"] == ids[i - 1]) + 1, target)
            target["min_tests"] = base
            target["tests"] = entry_list
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("measure")
    m.add_argument("--run", required=True, help="the id of the run the junits are from")
    m.add_argument("directories", nargs="+")
    sub.add_parser("write")
    args = parser.parse_args(argv)
    if args.command == "measure":
        data = {"run": args.run, "seconds": measure(args.directories)}
        SECONDS.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
        return 0
    seconds = json.loads(SECONDS.read_text(encoding="utf-8"))["seconds"]
    raw = REQUIRED.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    rows = write(json.loads(raw), seconds, _collect(), fragment_sums())
    text = json.dumps(rows, indent=1, ensure_ascii=False) + "\n"
    REQUIRED.write_bytes(text.replace("\n", newline).encode("utf-8"))
    for system in SYSTEMS:
        for row in part_rows(rows, system):
            files = {e.split("::")[0] for e in row["tests"]}
            print("%s: %d files, predicted %.1f min" % (row["id"], len(files), predicted(files, seconds[system]) / 60))
    return 0


if __name__ == "__main__":
    sys.exit(main())
