"""Compare what the cells of the "different Windows computers" matrix read: the same seed reads the same on every computer.

    python scripts/windows_machines_compare.py DIR CELL [CELL ...]

Red (exit 1) when a named cell has no file, has fewer than two launches, or a launch of any cell reads something another
launch does not. Every difference is printed with the reading and the two values.
"""
import json
import os
import sys


def differences(first, other, path=""):
    if isinstance(first, dict) and isinstance(other, dict):
        out = []
        for key in sorted(set(first) | set(other)):
            where = "%s.%s" % (path, key) if path else key
            if key not in first or key not in other:
                out.append((where, first.get(key, "<absent>"), other.get(key, "<absent>")))
            else:
                out += differences(first[key], other[key], where)
        return out
    return [] if first == other else [(path, first, other)]


def judge(directory, cells):
    problems, reference, reference_name = [], None, None
    for cell in cells:
        path = os.path.join(directory, cell + ".json")
        if not os.path.isfile(path):
            problems.append("%s: no readings (%s is missing)" % (cell, path))
            continue
        with open(path, encoding="utf-8") as handle:
            runs = json.load(handle).get("runs") or []
        if len(runs) < 2 or not all(runs):
            problems.append("%s: %d launches with readings, 2 are expected" % (cell, sum(1 for run in runs if run)))
            continue
        for number, run in enumerate(runs, 1):
            name = "%s launch %d" % (cell, number)
            if reference is None:
                reference, reference_name = run, name
                continue
            for where, a, b in differences(reference, run):
                problems.append("%s: %s reads %s, %s reads %s" % (where, reference_name, json.dumps(a)[:300], name, json.dumps(b)[:300]))
    if len(cells) < 2:
        problems.append("one cell compares nothing: name at least two")
    return problems


def main(argv):
    problems = judge(argv[0], argv[1:])
    for problem in problems:
        print("FAIL " + problem)
    if not problems:
        print("the same readings in %s" % ", ".join(argv[1:]))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
