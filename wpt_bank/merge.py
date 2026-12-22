"""Joins the jobs of the bank: for each sub-test the set of outcomes of each side over the passes. A difference is an outcome one side gave and the other never did."""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

SUBTEST = {0: "PASS", 1: "FAIL", 2: "TIMEOUT", 3: "NOTRUN", 4: "PRECONDITION_FAILED"}
HARNESS = {0: "OK", 1: "ERROR", 2: "TIMEOUT", 3: "PRECONDITION_FAILED"}


def outcomes(line: dict) -> dict:
    """sub-test name -> (status, message) of one page in one pass."""
    report = line["report"]
    if report is None:
        return {"(harness)": (line["outcome"].split(":")[0], line["outcome"])}
    out = {"(harness)": (HARNESS.get(report["harness"][0], str(report["harness"][0])), report["harness"][1])}
    seen = collections.Counter()
    for name, status, message in report["tests"]:
        seen[name] += 1
        key = name if seen[name] == 1 else "%s #%d" % (name, seen[name])
        out[key] = (SUBTEST.get(status, str(status)), message)
    return out


def clean(text: str) -> str:
    return " ".join(text.split())[:200].encode("ascii", "backslashreplace").decode()


def main() -> int:
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    target.mkdir(parents=True, exist_ok=True)
    expected, left_out, pages = {}, {}, collections.defaultdict(dict)
    for path in sorted(source.rglob("list-*.json")):
        listing = json.loads(path.read_text(encoding="utf-8"))
        for url in listing["tests"]:
            expected[(listing["system"], url)] = listing["passes"]
        left_out = listing["left_out"]
    for path in sorted(source.rglob("results-*.jsonl")):
        for text in path.read_text(encoding="utf-8").splitlines():
            line = json.loads(text)
            pages[(line["system"], line["url"])][(line["side"], line["pass"])] = outcomes(line)
    rows, missing, totals = [], [], collections.Counter()
    for (system, url), passes in sorted(expected.items()):
        got = pages.get((system, url), {})
        lost = [(side, n) for side in ("ours", "retail") for n in range(passes) if (side, n) not in got]
        if lost:
            missing.append("%s %s %s" % (system, url, lost))
            continue
        totals[system, "pages"] += 1
        names = sorted({name for result in got.values() for name in result})
        for name in names:
            sides = {side: [got[side, n].get(name, ("MISSING", "")) for n in range(passes)] for side in ("ours", "retail")}
            ours, real = ({status for status, _ in sides[side]} for side in ("ours", "retail"))
            if name != "(harness)":
                totals[system, "subtests"] += 1
            if ours != real:
                kind = "stable" if len(ours) == 1 and len(real) == 1 else "unstable"
            elif len(ours) > 1:
                kind = "unstable-on-both"
            else:
                first, second = ({message for _, message in sides[side]} for side in ("ours", "retail"))
                kind = "message" if len(first) == 1 and len(second) == 1 and first != second else None
            if kind:
                totals[system, kind] += 1
                rows.append((system, kind, url, clean(name), "/".join(sorted(ours)), "/".join(sorted(real)), clean(sides["ours"][0][1]), clean(sides["retail"][0][1])))
    (target / "differences.tsv").write_text("".join("\t".join(row) + "\n" for row in [("system", "kind", "url", "subtest", "ours", "retail", "ours message", "retail message")] + rows), encoding="utf-8")
    times = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(source.rglob("time-*.json"))]
    lines = []
    for system in sorted({system for system, _ in expected}):
        lines.append("%s: pages %d, subtests %d, stable differences %d, unstable differences %d, unstable on both %d, same status other message %d" % (
            system, *(totals[system, key] for key in ("pages", "subtests", "stable", "unstable", "unstable-on-both", "message"))))
    lines.append("left out (not run): " + ", ".join("%s %d" % (kind, len(urls)) for kind, urls in sorted(left_out.items())))
    lines.append("jobs finished %d, seconds per job %s" % (len(times), sorted(t["seconds"] for t in times)))
    lines.append("pages missing a pass on a side: %d" % len(missing))
    lines += missing[:20]
    for system in sorted({row[0] for row in rows}):
        for kind in ("stable", "unstable", "message"):
            found = [row for row in rows if row[0] == system and row[1] == kind]
            lines.append("--- %s %s: %d, by folder %s" % (system, kind, len(found), dict(collections.Counter(row[2].rsplit("/", 1)[0] for row in found).most_common(12))))
            lines += [" | ".join(row[2:]) for row in found[:15]]
    (target / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 1 if missing or not expected else 0


if __name__ == "__main__":
    sys.exit(main())
