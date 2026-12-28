#!/usr/bin/env python3
"""One part of a row of ``ci/required-suites.json``, for a job of the branch round that runs the row whole in ``--of`` jobs.

    ci_row_part.py args   --required ci/required-suites.json --suite wrapper.e2e.doh --os linux --part 2 --of 4
    ci_row_part.py judge  --required ci/required-suites.json --suite wrapper.e2e.doh --os linux JUNIT [JUNIT ...]
    ci_row_part.py judge-suite --required ci/required-suites.json --run-id 1234 [--copy -copy2] FOLDER

``args`` prints the pytest arguments of the part (``-m``, the marker of the row, then the entries of the files of the part), one per line. The files are read from the row
and from nowhere else: a new file of the row runs without any change to a workflow. Every file is in exactly one part; a file's entries stay together. The parts are
balanced on the seconds of ``tests/gates/e2e_run_seconds.json`` (a file it does not measure counts as ``UNMEASURED``), the same way at every run of one commit.

``judge-folder`` judges every row that has junits in the folder of the downloaded artifacts.

``judge`` reads the junit of every part of the row on one OS and is red unless together they hold exactly the tests of the row (``min_tests`` with its fragments, more
is red only for a row that is ``exact``), each test once, none failed, in error or skipped.

``judge-suite`` judges the parts of the whole suite (the rows ``wrapper.e2e.suite.<os>.<n>``, each run by its own job) from the folder of the downloaded
``e2e-junit-<os>-<n>-<run>-<attempt>`` artifacts (the highest attempt of each part counts; the ``e2e-junit-*.xml`` of the main passes, not the junits of the
root and sandbox steps, which run some tests of a part a second time). It is red unless every part of the list left its junit, no other part did, each part holds
the tests of its row, none failed or skipped, and no test ran in two parts.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_verdict  # noqa: E402  (the row is read the way the judge reads it)

SECONDS = Path(__file__).resolve().parent.parent / "tests" / "gates" / "e2e_run_seconds.json"
#: What a file the measure does not know counts for when the parts are balanced, in seconds.
UNMEASURED = 60.0
#: A part of the whole suite: the row of the list, and the artifact its job uploads (e2e.yml).
SUITE_ROW = re.compile(r"wrapper\.e2e\.suite\.(linux|windows)\.(\d+)")
SUITE_ARTIFACT = re.compile(r"e2e-junit-(linux|windows)-(\d+)-(\d+)-(\d+)(.*)")


def seconds_of(os_name: str, path: Path = SECONDS) -> dict:
    if not path.is_file():
        return {}
    return {name: row[0] for name, row in json.loads(path.read_text(encoding="utf-8")).get("seconds", {}).get(os_name, {}).items()}


def split(entries: list, of: int, seconds: dict) -> list:
    """The entries of a row in ``of`` parts: the files heaviest first, each to the lightest part so far."""
    by_file: dict = {}
    for entry in entries:
        by_file.setdefault(entry.split("::")[0], []).append(entry)
    if of < 1 or of > len(by_file):
        raise ci_verdict.Usage("%d parts for %d files: a part would be empty" % (of, len(by_file)))
    load = [0.0] * of
    parts: list = [[] for _ in range(of)]
    for name in sorted(by_file, key=lambda f: (-seconds.get(f, UNMEASURED), f)):
        lightest = load.index(min(load))
        load[lightest] += seconds.get(name, UNMEASURED)
        parts[lightest] += by_file[name]
    return parts


def args(required: str, suite: str, os_name: str, part: int, of: int, seconds: dict | None = None) -> list:
    row = ci_verdict.find_suite(ci_verdict.effective_rows(required), suite, os_name)
    if not 1 <= part <= of:
        raise ci_verdict.Usage("part %d of %d" % (part, of))
    mine = split(list(row["tests"]), of, seconds_of(os_name) if seconds is None else seconds)[part - 1]
    return (["-m", row["marker"]] if row.get("marker") else []) + mine


def _cases(junits: list) -> list:
    return [c for path in junits for c in ET.parse(path).getroot().iter("testcase")]


def _count(row: dict, cases: list, junits: int) -> list:
    """What is wrong with the cases of one row: a red or skipped test, and a count that is not the row's."""
    problems = []
    for tag, word in (("failure", "failed"), ("error", "ended in error"), ("skipped", "were skipped")):
        n = sum(1 for c in cases if c.find(tag) is not None)
        if n:
            problems.append("%d test(s) %s" % (n, word))
    want = row["min_tests"]
    if len(cases) < want:
        problems.append("%d test(s) in the %d junit(s), fewer than the minimum %d of the row" % (len(cases), junits, want))
    elif row.get("exact") and len(cases) != want:
        problems.append("%d test(s) in the %d junit(s), the row is exact: %d" % (len(cases), junits, want))
    return problems


def _repeated(cases_by_where: list) -> list:
    """The tests that ran more than once: ``cases_by_where`` is (the place, its cases)."""
    seen: dict = collections.defaultdict(list)
    for where, cases in cases_by_where:
        for case in cases:
            seen["%s::%s" % (case.get("classname"), case.get("name"))].append(where)
    return ["%s ran %d times (%s)" % (name, len(places), ", ".join(places)) for name, places in sorted(seen.items()) if len(places) > 1]


def judge(required: str, suite: str, os_name: str, junits: list) -> list:
    """The problems of the row on this OS, read from the junits of its parts."""
    row = ci_verdict.find_suite(ci_verdict.effective_rows(required), suite, os_name)
    cases = _cases(junits)
    return _count(row, cases, len(junits)) + _repeated([(Path(path).parent.name, _cases([path])) for path in junits])


def judge_suite(required: str, folder: str, run_id: str, copy: str = "") -> list:
    """The problems of the parts of the whole suite of both systems, read from the artifacts of one run (and one copy of e2e.yml) under ``folder``."""
    rows = {}
    for row in ci_verdict.effective_rows(required):
        found = SUITE_ROW.fullmatch(row.get("id", "")) if isinstance(row, dict) else None
        if found:
            rows[(found.group(1), int(found.group(2)))] = row
    if not rows:
        return ["the list names no part of the suite (no row wrapper.e2e.suite.<os>.<n>)"]
    latest: dict = {}
    for directory in Path(folder).iterdir():
        found = SUITE_ARTIFACT.fullmatch(directory.name)
        if not found or found.group(3) != str(run_id) or found.group(5) != copy:
            continue
        key, attempt = (found.group(1), int(found.group(2))), int(found.group(4))
        if key not in latest or attempt > latest[key][0]:
            latest[key] = (attempt, directory)
    problems = ["%s part %d left a junit and the list names no such part" % key for key in sorted(set(latest) - set(rows))]
    for system in sorted({key[0] for key in rows}):
        ran = []
        for key in sorted(k for k in rows if k[0] == system):
            where = "%s part %d" % key
            junits = sorted(str(p) for p in latest[key][1].glob("e2e-junit-*.xml")) if key in latest else []
            if not junits:
                problems.append("%s left no junit: it did not run to its end" % where)
                continue
            cases = _cases(junits)
            problems += ["%s: %s" % (where, line) for line in _count(rows[key], cases, len(junits))]
            ran.append((where, cases))
        problems += _repeated(ran)
    return problems


def judge_folder(required: str, folder: str) -> int:
    """Judge every (row, OS) that has junits under ``folder``: one directory per artifact, named ``e2e-row-junit__<suite>__<os>__...``."""
    groups: dict = {}
    for directory in sorted(Path(folder).iterdir()):
        name = directory.name.split("__")
        if len(name) >= 3 and name[0] == "e2e-row-junit":
            groups.setdefault((name[1], name[2]), []).extend(sorted(str(p) for p in directory.glob("*.xml")))
    if not groups:
        print("::error::no junit of a row under %s: no part reported" % folder)
        return 1
    red = 0
    for (suite, os_name), junits in sorted(groups.items()):
        problems = judge(required, suite, os_name, junits)
        for line in problems:
            print("::error::%s on %s: %s" % (suite, os_name, line))
        print("%s on %s, %d junit(s): %s" % (suite, os_name, len(junits), "green" if not problems else "red"))
        red = red or (1 if problems else 0)
    return red


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("args", "judge"):
        p = sub.add_parser(name)
        p.add_argument("--required", required=True)
        p.add_argument("--suite", required=True)
        p.add_argument("--os", required=True, choices=ci_verdict.OSES)
        if name == "args":
            p.add_argument("--part", type=int, required=True)
            p.add_argument("--of", type=int, required=True)
        else:
            p.add_argument("junit", nargs="+")
    f = sub.add_parser("judge-folder")
    f.add_argument("--required", required=True)
    f.add_argument("folder")
    u = sub.add_parser("judge-suite")
    u.add_argument("--required", required=True)
    u.add_argument("--run-id", required=True)
    u.add_argument("--copy", default="")
    u.add_argument("folder")
    ns = parser.parse_args(argv)
    try:
        if ns.command == "args":
            print("\n".join(args(ns.required, ns.suite, ns.os, ns.part, ns.of)))
            return 0
        if ns.command == "judge-folder":
            return judge_folder(ns.required, ns.folder)
        if ns.command == "judge-suite":
            problems = judge_suite(ns.required, ns.folder, ns.run_id, ns.copy)
            for line in problems:
                print("::error::%s" % line)
            print("the parts of the suite: %s" % ("green" if not problems else "red"))
            return 1 if problems else 0
        problems = judge(ns.required, ns.suite, ns.os, ns.junit)
    except (ci_verdict.Usage, ci_verdict.BadList, ET.ParseError, OSError) as exc:
        print("ci_row_part.py: %s" % exc, file=sys.stderr)
        return 2
    for line in problems:
        print("::error::%s on %s: %s" % (ns.suite, ns.os, line))
    print("%s on %s: %s" % (ns.suite, ns.os, "green" if not problems else "red"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
