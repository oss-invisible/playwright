"""Joins the junit reports of every job into one table: each test, its outcome on stock and on ours, per system and per repetition.

Artifacts are directories `r-<side>-<os>-<rep>-<part>`.
"""
import collections
import pathlib
import sys
import xml.etree.ElementTree as ET

RANK = {"passed": 0, "skipped": 1, "failed": 2, "error": 3}
SIDES = ("stock", "ours")


def read_report(path):
    for case in ET.parse(path).getroot().iter("testcase"):
        outcome, message = "passed", ""
        for tag in ("error", "failure", "skipped"):
            node = case.find(tag)
            if node is not None:
                outcome = "failed" if tag == "failure" else tag
                message = node.get("message") or ""
                break
        yield f"{case.get('classname')}::{case.get('name')}", outcome, " ".join(message.split())[:300]


def collect(root):
    """{(os, side, rep): {test: (outcome, message)}} and the lines of the files that did not end with 0 or 1."""
    results, broken = collections.defaultdict(dict), []
    for folder in sorted(pathlib.Path(root).glob("r-*")):
        _, side, system, rep, _part = folder.name.split("-")
        table = results[(system, side, int(rep))]
        for report in sorted(folder.glob("*.xml")):
            try:
                cases = list(read_report(report))
            except ET.ParseError:
                broken.append(f"{folder.name}\t{report.name}\tunreadable")
                continue
            for test, outcome, message in cases:
                old = table.get(test)
                if old is None or RANK[outcome] > RANK[old[0]]:
                    table[test] = (outcome, message)
        files = folder / "files.tsv"
        if files.exists():
            for line in files.read_text(encoding="utf-8").splitlines():
                if line.split("\t")[1] not in ("0", "1", "5"):
                    broken.append(f"{folder.name}\t{line}")
    return results, broken


def judge(stock, ours):
    """The kind of one test from its outcomes in each repetition."""
    if len(set(stock)) > 1 or len(set(ours)) > 1:
        return "unstable"
    if stock == ours:
        return "same"
    if ours[0] == "passed":
        return "ours_passes_stock_not"
    return "different"


def merge(results, reps):
    systems = sorted({key[0] for key in results})
    rows, totals = [], {}
    for system in systems:
        tests = sorted({test for key, table in results.items() if key[0] == system for test in table})
        counts = collections.Counter()
        for test in tests:
            got = {side: [results.get((system, side, rep), {}).get(test, ("missing", "")) for rep in reps] for side in SIDES}
            stock = [outcome for outcome, _ in got["stock"]]
            ours = [outcome for outcome, _ in got["ours"]]
            kind = judge(stock, ours)
            counts["total"] += 1
            counts[kind] += 1
            message = next((m for _, m in got["ours"] if m), "")
            rows.append([system, kind, test, ",".join(stock), ",".join(ours), message])
        totals[system] = counts
    return rows, totals


def main(root, out):
    results, broken = collect(root)
    rows, totals = merge(results, sorted({key[2] for key in results}))
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.tsv").write_text("".join("\t".join(row) + "\n" for row in [["system", "kind", "test", "stock", "ours", "ours_message"]] + rows),
                                     encoding="utf-8")
    (out / "broken_files.tsv").write_text("".join(line + "\n" for line in broken), encoding="utf-8")
    lines = [f"{system}: " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())) for system, counts in totals.items()]
    lines.append(f"files that did not end normally: {len(broken)}")
    (out / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
