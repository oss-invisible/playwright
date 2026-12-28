#!/usr/bin/env python3
"""The e2e parts of the whole-suite rows, computed from the measured seconds (``tests/gates/e2e_run_seconds.json``).

    plan_e2e_parts.py measure --run ID LINUX_1_DIR LINUX_2_DIR ... WINDOWS_1_DIR ...   # junits of a green run -> the seconds file
    plan_e2e_parts.py write                                                            # seconds + current rows -> the new rows

A part is one job of the gate and of ``e2e.yml``: ``scripts/run_e2e.py`` runs its files with ``procs`` browsers (``--dist loadfile``, so a FILE is the unit that
one worker holds) and then its ``wall_clock`` tests alone. The predicted time of a part is ``overhead + extra + makespan(files on procs workers, more tests first,
as xdist schedules them) + wall_clock seconds``; ``extra`` is what the steps of ``e2e.yml`` that are bound to a part number (the ones that run as root) took in the
measured run. The plan takes the files of the rows of a system and deals them, the longest first, to the part whose end they move the least; the number of parts is the
smallest one in which every part is within the target, a part being over it only when one of its files alone takes longer, and then by nothing more (no number of
parts goes under a file: the list is judged against main's by exact entry, so a file that main names whole is not named by its tests). No file may pass the limit.
``tests/test_the_e2e_suite_is_accounted_for.py`` runs ``plan`` again and compares it with the rows. A file the seconds file does not measure weighs the mean file.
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
TARGET_S = 660        # 11 minutes per part
STEP_S = 30           # the goal is a whole number of these: the predicted seconds of one run are not more precise than that
LIMIT_S = 900         # a file that alone takes a job over 15 minutes has to be split
SYSTEMS = ("linux", "windows")
#: The part of e2e.yml whose job also runs the step that writes this junit (``if: matrix.part == N``); tests/test_the_e2e_suite_is_accounted_for.py holds it to the workflow.
#: A part with such a step holds few tests of the suite, so it is the number of a row with few fragments (a new row has none).
EXTRA_STEPS = {"root-e2e.xml": 7, "root-trap-e2e.xml": 7, "sandbox-e2e.xml": 7, "root-trap-context-e2e.xml": 4}


def part_rows(rows, system):
    """The whole-suite rows of a system, in the order of their number (the Control+A row is not one of them)."""
    pattern = re.compile(re.escape(ROW_PREFIX + system) + r"\.(\d+)$")
    found = [(int(m.group(1)), r) for r in rows for m in [pattern.match(r["id"])] if m]
    return [r for _, r in sorted(found, key=lambda x: x[0])]


def times(data, system):
    """The seconds file -> ``({file: [seconds of the parallel pass, seconds of the wall_clock pass, tests]}, {part number: seconds of its extra steps})``."""
    extra = collections.Counter()
    for junit, value in data.get("extra", {}).get(system, {}).items():
        if junit not in EXTRA_STEPS:
            raise SystemExit("%s: no part of e2e.yml is named for the step that writes this junit (EXTRA_STEPS)" % junit)
        extra[EXTRA_STEPS[junit]] += value
    return dict(data["seconds"][system]), dict(extra)


def predicted(files, seconds, procs=PROCS, overhead=OVERHEAD_S, extra=0.0, new=None):
    """Seconds of the job that runs ``files``. A file with no measure (added after it) weighs ``new``, or nothing."""
    measured = [(f, seconds.get(f, new)) for f in files]
    measured = [(f, value) for f, value in measured if value is not None]
    workers = [0.0] * procs
    for _, (par, _wall, _count) in sorted(measured, key=lambda x: (-x[1][2], x[0])):
        heapq.heapreplace(workers, workers[0] + par)
    return overhead + extra + max(workers) + math.fsum(v[1] for _, v in measured)


def bound(files, seconds, goal, extra=0.0):
    """The most a part that holds ``files`` may take: the goal, or what the longest of its files takes alone."""
    return max([goal, *(predicted([f], seconds, extra=extra) for f in files)])


def deal(files, seconds, count, goal, extra=None):
    """``files`` in ``count`` parts, the longest first: each to the part it takes over its bound the least; among those to the one whose end it moves the least
    (an idle browser costs nothing), and among those to the one that would end soonest."""
    extra = extra or {}
    parts = [[] for _ in range(count)]
    weight = lambda f: seconds[f][0] + PROCS * seconds[f][1]

    def cost(number, name):
        held, steps = parts[number - 1] + [name], extra.get(number, 0.0)
        took = predicted(held, seconds, extra=steps)
        over = max(0.0, took - bound(held, seconds, goal, steps))
        return over, took - predicted(parts[number - 1], seconds, extra=steps), took, math.fsum(map(weight, parts[number - 1])), number

    for name in sorted(files, key=lambda f: (-weight(f), f)):
        parts[min(range(1, count + 1), key=lambda n: cost(n, name)) - 1].append(name)
    return [sorted(p) for p in parts]


def plan(files, seconds, target=TARGET_S, limit=LIMIT_S, extra=None):
    """``files`` -> the parts (lists of files), the fewest whose every part is within the target; a part is over it only when one of its files alone takes longer,
    and then it takes no longer than that file. Only the measured files are dealt. ``extra``: ``{part number: seconds of its extra steps}``."""
    extra = extra or {}
    files = sorted(f for f in files if f in seconds)
    if not files:
        raise SystemExit("no measured file to deal")
    floor = max(predicted([f], seconds) for f in files)
    if floor > limit:
        raise SystemExit("one file alone takes %.0f s, over the limit of %d s: split the file" % (floor, limit))
    goal = STEP_S * math.ceil(target / STEP_S)
    for count in range(max([1, *extra]), len(files) + 1):
        parts = deal(files, seconds, count, goal, extra)
        if all(predicted(p, seconds, extra=extra.get(n, 0.0)) <= bound(p, seconds, goal, extra.get(n, 0.0)) for n, p in enumerate(parts, 1)):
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
    """Junits of the parts of one run (directories ``linux.N`` and ``windows.N``) -> ``{"seconds", "extra"}`` of the seconds file.

    ``seconds``: ``{system: {file: [seconds of the parallel pass, seconds of the wall_clock pass, tests]}}`` of the suite (``e2e-junit-*.xml``). A test that moved
    to another file since the run is counted in the file that defines it now. ``extra``: ``{system: {junit: seconds}}`` of the other junits of a part (the steps of
    e2e.yml that run as root or with user namespaces; ``EXTRA_STEPS`` says which part runs them)."""
    defined = collections.defaultdict(set)
    marks = {}
    for path in sorted(Path(tests).glob("test_*.py")):
        source = path.read_text(encoding="utf-8")
        marks[path.stem] = _wall_clock(source)
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                defined[node.name].add(path.stem)
    found = {s: collections.defaultdict(lambda: [0.0, 0.0, 0]) for s in SYSTEMS}
    extra = {s: collections.Counter() for s in SYSTEMS}
    for directory in directories:
        match = re.fullmatch(r"(linux|windows)\.\d+", os.path.basename(os.path.normpath(directory)))
        if not match:
            raise SystemExit("%s: the name of a directory of junits is linux.N or windows.N, N the number of the part" % directory)
        system = match.group(1)
        for xml in sorted(Path(directory).glob("*.xml")):
            for case in ET.parse(xml).getroot().iter("testcase"):
                if not xml.name.startswith("e2e-junit-"):
                    extra[system][xml.name] += float(case.get("time"))
                    continue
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
    seconds = {s: {f: [round(v[0], 1), round(v[1], 1), v[2]] for f, v in sorted(found[s].items())} for s in SYSTEMS}
    return {"seconds": seconds, "extra": {s: {j: round(v, 1) for j, v in sorted(extra[s].items())} for s in SYSTEMS if extra[s]}}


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


def launches_a_firefox_it_does_not_name(source):
    """-> the lines of ``source`` that launch a Firefox with no ``executable_path``: Playwright's own Firefox, or nothing."""
    return [n.lineno for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("launch", "launch_persistent_context")
            and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "firefox"
            and not any(k.arg in (None, "executable_path") for k in n.keywords)]


def legs(files, system):
    """What the leg of a row that holds ``files`` installs -> ``(the retail Firefox, Playwright's own Firefox)``, by the rules the tests of the rows check."""
    sys.path.insert(0, str(ROOT / "tests"))
    import test_a_row_that_runs_a_test_of_the_retail_declares_it as retail

    asking = retail.entry_points({p.stem: p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("_*.py")})
    texts = [(ROOT / name).read_text(encoding="utf-8") for name in files]
    return any(system in retail.systems_asked(t, asking) for t in texts), any(launches_a_firefox_it_does_not_name(t) for t in texts)


def covers(entry, node):
    """Whether the entry of a row (a file, or a test of it without parameters) holds the collected node."""
    return node == entry or node.startswith(entry + "::") or node.split("[")[0] == entry


NOTE = ("Part %d of %d of the whole e2e suite of the wrapper on %s (every test that opens the browser: what e2e.yml runs on the published engine), on the engine "
        "under test, as two passes through scripts/ci_suite_run.py (4 browsers at once, then the wall_clock tests alone; no rerun). Written by "
        "scripts/plan_e2e_parts.py from the seconds of tests/gates/e2e_run_seconds.json; "
        "tests/test_the_e2e_suite_is_accounted_for.py holds the rows to that plan. A new file is added by hand to a row of each system and the minimum of the row "
        "goes up by hand. Left out of every row, with the reason in the accounting test: the files and tests of wrapper.e2e.udp.exit and wrapper.e2e.udp.sandbox "
        "(root and user namespaces, their own rows), the files of the round after the publication (tests/_post_publication.py), and the tests that skip on %s (a "
        "skip is red in the verdict).")


def write(rows, data, collected, fragments, installs=legs):
    """The rows with the parts of the plan: the same entries, the minimums recounted, the base minimum of a row its count less its fragments."""
    rows = [dict(r) for r in rows]
    for system in SYSTEMS:
        old = part_rows(rows, system)
        template = dict(old[-1])
        seconds, extra = times(data, system)
        entries = collections.defaultdict(set)
        for row in old:
            for entry in row["tests"]:
                entries[entry.split("::")[0]].add(entry)
        new = [math.fsum(v[i] for v in seconds.values()) / len(seconds) for i in range(3)]
        parts = plan(entries, seconds, extra=extra)
        for name in sorted(f for f in entries if f not in seconds):
            best = min(range(len(parts)), key=lambda i: (predicted(parts[i] + [name], seconds, extra=extra.get(i + 1, 0.0), new=new), i))
            parts[best] = sorted(parts[best] + [name])
        count = lambda part, entries=entries: sum(1 for node in collected for f in part for e in entries[f] if covers(e, node))
        ids = [ROW_PREFIX + "%s.%d" % (system, n) for n in range(1, max(len(parts), len(old)) + 1)]
        if len(parts) < len(old):
            raise SystemExit("%s: fewer parts than rows (%d < %d): a row does not leave the list" % (system, len(parts), len(old)))
        # a part with extra steps keeps its number; of the others, the part with more tests goes to the row with more fragments, so no base minimum is below 1
        free = [i for i in range(len(parts)) if not extra.get(i + 1)]
        order = sorted(free, key=lambda i: (-fragments[ids[i]], i))
        dealt = dict(zip(order, sorted((parts[i] for i in free), key=lambda p: (-count(p), p))))
        dealt.update({i: parts[i] for i in range(len(parts)) if i not in free})
        for i, row_id in enumerate(ids):
            entry_list = sorted(set().union(*(entries[f] for f in dealt[i])))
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
            target["note"] = NOTE % (i + 1, len(parts), system, system)
            retail, stock = installs(sorted({e.split("::")[0] for e in entry_list}), system)
            for field, value in (("needs_retail", [system] if retail else None), ("stock_firefox", True if stock else None)):
                if value is None:
                    target.pop(field, None)
                else:
                    target[field] = value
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
        data = {"run": args.run, **measure(args.directories)}
        SECONDS.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
        return 0
    data = json.loads(SECONDS.read_text(encoding="utf-8"))
    raw = REQUIRED.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    rows = write(json.loads(raw), data, _collect(), fragment_sums())
    text = json.dumps(rows, indent=1, ensure_ascii=False) + "\n"
    REQUIRED.write_bytes(text.replace("\n", newline).encode("utf-8"))
    for system in SYSTEMS:
        seconds, extra = times(data, system)
        for n, row in enumerate(part_rows(rows, system), 1):
            files = {e.split("::")[0] for e in row["tests"]}
            print("%s: %d files, %d tests, predicted %.1f min" % (row["id"], len(files), row["min_tests"], predicted(files, seconds, extra=extra.get(n, 0.0)) / 60))
    return 0


if __name__ == "__main__":
    sys.exit(main())
