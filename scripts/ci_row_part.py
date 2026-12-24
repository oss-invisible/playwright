#!/usr/bin/env python3
"""One part of a row of ``ci/required-suites.json``, for a job of the branch round that runs the row whole in ``--of`` jobs.

    ci_row_part.py args   --required ci/required-suites.json --suite wrapper.e2e.doh --os linux --part 2 --of 4
    ci_row_part.py judge  --required ci/required-suites.json --suite wrapper.e2e.doh --os linux JUNIT [JUNIT ...]

``args`` prints the pytest arguments of the part (``-m``, the marker of the row, then the entries of the files of the part), one per line. The files are read from the row
and from nowhere else: a new file of the row runs without any change to a workflow. Every file is in exactly one part; a file's entries stay together. The parts are
balanced on the seconds of ``tests/gates/e2e_run_seconds.json`` (a file it does not measure counts as ``UNMEASURED``), the same way at every run of one commit.

``judge-folder`` judges every row that has junits in the folder of the downloaded artifacts.

``judge`` reads the junit of every part of the row on one OS and is red unless together they hold exactly the tests of the row (``min_tests`` with its fragments, more
is red only for a row that is ``exact``), none failed, in error or skipped.
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_verdict  # noqa: E402  (the row is read the way the judge reads it)

SECONDS = Path(__file__).resolve().parent.parent / "tests" / "gates" / "e2e_run_seconds.json"
#: What a file the measure does not know counts for when the parts are balanced, in seconds.
UNMEASURED = 60.0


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


def judge(required: str, suite: str, os_name: str, junits: list) -> list:
    """The problems of the row on this OS, read from the junits of its parts."""
    row = ci_verdict.find_suite(ci_verdict.effective_rows(required), suite, os_name)
    cases = [c for path in junits for c in ET.parse(path).getroot().iter("testcase")]
    problems = []
    for tag, word in (("failure", "failed"), ("error", "ended in error"), ("skipped", "were skipped")):
        n = sum(1 for c in cases if c.find(tag) is not None)
        if n:
            problems.append("%d test(s) %s" % (n, word))
    want = row["min_tests"]
    if len(cases) < want:
        problems.append("%d test(s) in the %d junit(s), fewer than the minimum %d of the row" % (len(cases), len(junits), want))
    elif row.get("exact") and len(cases) != want:
        problems.append("%d test(s) in the %d junit(s), the row is exact: %d" % (len(cases), len(junits), want))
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
    ns = parser.parse_args(argv)
    try:
        if ns.command == "args":
            print("\n".join(args(ns.required, ns.suite, ns.os, ns.part, ns.of)))
            return 0
        if ns.command == "judge-folder":
            return judge_folder(ns.required, ns.folder)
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
