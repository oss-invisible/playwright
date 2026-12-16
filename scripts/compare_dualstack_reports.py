#!/usr/bin/env python3
"""Compares two reports of the dual-stack matrix reading by reading, cell by cell, and prints every reading that differs.

The matrix writes one JSON report for each part (``dualstack-matrix-<system>-<i>of<n>.json``: the ``cells`` of the part, each with ``readings_ours`` and ``readings_retail``, its ``references`` and its verdict
``rows``, and the ``red`` list). A change of the lab must change nothing a page can read of the browsers outside the columns it is about (the third question of the repository's CLAUDE.md): this script is the
comparison between the report of main and the report of the branch, in the same cells.

    python scripts/compare_dualstack_reports.py MAIN BRANCH [--allowed tcp.dual tcp.h3hint he.control]

``MAIN`` and ``BRANCH`` are each a report file or a folder of them (the files of the two folders, found at any depth, are paired by name). The output lists, for each cell present in both: each reading whose value differs
(``<cell> <side> <column>: <main> -> <branch>``), each reading present on one side only, each verdict row and each ``red`` entry that one side has and the other has not, and the cells and files that only one
side has. A reading whose column is in ``--allowed`` is listed apart ("allowed"). The exit status is 0 when nothing differs outside ``--allowed``, 1 otherwise, 2 for a usage error. A report compared with
itself prints nothing and exits 0. When the two reports are of two dispatches that differ in the input ``mozilla_unreachable`` (proof (a) of the closed lab, ``.github/workflows/e2e.yml``), the first line, ``# the runs differ in the
input mozilla_unreachable: MAIN reachable, BRANCH unreachable``, says which is which; it is information and never changes the exit status.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SIDES = ("readings_ours", "readings_retail")


def load(path: Path) -> Dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("cells"), dict):
        raise ValueError("%s is not a report of the matrix: no \"cells\" object" % path)
    return data


def pair_files(main: Path, branch: Path) -> Tuple[List[Tuple[str, Path, Path]], List[str]]:
    """``(the pairs (name, main file, branch file), the lines that say a file has no partner)``: two files are one pair; two folders are paired by the name of their reports."""
    if main.is_file() and branch.is_file():
        return [(main.name, main, branch)], []
    if main.is_dir() and branch.is_dir():
        a = {p.name: p for p in sorted(main.rglob("dualstack-matrix-*.json"))}
        b = {p.name: p for p in sorted(branch.rglob("dualstack-matrix-*.json"))}
        notes = ["report %s: only in %s" % (n, "main" if n in a else "the branch") for n in sorted(set(a) ^ set(b))]
        return [(n, a[n], b[n]) for n in sorted(set(a) & set(b))], notes
    raise ValueError("MAIN and BRANCH must both be report files or both be folders")


def rows_of(cell: Dict[str, Any]) -> List[str]:
    return sorted("%s | %s | %s" % (r.get("column"), r.get("signature"), r.get("status")) for r in cell.get("rows") or [])


def compare_reports(main: Dict[str, Any], branch: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """Each difference as ``(column, line, kind)``: ``column`` is the column it is about ("" for a cell or a verdict entry), ``kind`` ``reading`` or ``other``."""
    found: List[Tuple[str, str, str]] = []
    for cell in sorted(set(main["cells"]) | set(branch["cells"])):
        if cell not in main["cells"] or cell not in branch["cells"]:
            found.append(("", "cell %s: only in %s" % (cell, "main" if cell in main["cells"] else "the branch"), "other"))
            continue
        a, b = main["cells"][cell], branch["cells"][cell]
        for side in SIDES:
            left, right = a.get(side) or {}, b.get(side) or {}
            for column in sorted(set(left) | set(right)):
                if column not in left or column not in right:
                    where = "main" if column in left else "the branch"
                    found.append((column, "%s %s %s: only in %s (%s)" % (cell, side[len("readings_"):], column, where, left.get(column, right.get(column))), "reading"))
                elif left[column] != right[column]:
                    found.append((column, "%s %s %s: %s -> %s" % (cell, side[len("readings_"):], column, left[column], right[column]), "reading"))
        for entry in sorted(set(rows_of(a)) ^ set(rows_of(b))):
            found.append((entry.split(" | ")[0], "%s verdict row %s: only in %s" % (cell, entry, "main" if entry in rows_of(a) else "the branch"), "other"))
        if (a.get("references") or []) != (b.get("references") or []):
            found.append(("", "%s references: %s -> %s" % (cell, a.get("references"), b.get("references")), "other"))
    for entry in sorted(set(main.get("red") or []) ^ set(branch.get("red") or [])):
        found.append(("", "red: %s only in %s" % (entry[:300], "main" if entry in (main.get("red") or []) else "the branch"), "other"))
    return found


def mozilla_note(main: Dict[str, Any], branch: Dict[str, Any]) -> str:
    """The line that says which of two reports is the run with Mozilla unreachable from the runner (the field ``mozilla_unreachable`` of the report, absent in an older one: reachable), when they are not the same; "" when they are.
    It is information for the proof (a) of the closed lab, never a difference."""
    left, right = bool(main.get("mozilla_unreachable")), bool(branch.get("mozilla_unreachable"))
    if left == right:
        return ""
    return "the runs differ in the input mozilla_unreachable: MAIN %s, BRANCH %s" % ("unreachable" if left else "reachable", "unreachable" if right else "reachable")


def run(main: Path, branch: Path, allowed: Iterable[str]) -> Tuple[List[str], List[str], List[str]]:
    """``(the differences outside allowed, the differences in allowed, the notes about files)``."""
    pairs, notes = pair_files(main, branch)
    allowed_set = set(allowed)
    outside: List[str] = []
    inside: List[str] = []
    for name, left, right in pairs:
        for column, line, _kind in compare_reports(load(left), load(right)):
            (inside if column in allowed_set else outside).append("%s: %s" % (name, line))
    return outside, inside, notes


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("main", type=Path)
    parser.add_argument("branch", type=Path)
    parser.add_argument("--allowed", nargs="*", default=[], help="the columns the change is about: their differences are listed apart and do not make the exit status 1")
    args = parser.parse_args(argv)
    try:
        outside, inside, notes = run(args.main, args.branch, args.allowed)
    except (OSError, ValueError) as failure:
        print("compare_dualstack_reports: %s" % failure, file=sys.stderr)
        return 2
    for line in sorted({mozilla_note(load(left), load(right)) for _name, left, right in pair_files(args.main, args.branch)[0]} - {""}):
        print("# " + line)
    for line in notes + outside:
        print(line)
    if inside:
        print("allowed (%s):" % ", ".join(args.allowed))
        for line in inside:
            print("  " + line)
    return 1 if outside or notes else 0


if __name__ == "__main__":
    raise SystemExit(main())
