#!/usr/bin/env python3
"""The verdict of the times of the start of a video, over the machines that measured them (tests/test_the_start_of_a_video_e2e.py).

    ci_video_start_judge.py FOLDER --required ci/required-suites.json

Every row ``wrapper.e2e.video_start.<n>`` of the list is one machine of each system: it runs the same test, which keeps its raw times and judges none. FOLDER
holds what those legs saved. On each machine, for each phase and each time, the visits of each browser are added in groups of ``GROUP`` and the median of the
sums is what the machine reads. The verdict takes the median, across the machines of a system, of the differences between ours and retail, and is red when it is
past ``MARGIN`` of the median of retail's AND a page can tell it apart (``told_apart``, scripts/ci_two_looks.py). A record missing or one too many is red."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_verdict  # noqa: E402
from ci_two_looks import told_apart  # noqa: E402
from ci_video_start_reading import BROWSERS, KEYS, RECORD, of_a_machine  # noqa: E402

#: The rows of the list that are this measure, one a machine: their number is the number of machines, written nowhere else.
ROW_PREFIX = "wrapper.e2e.video_start."
SYSTEMS = ("linux", "windows")
#: The margin of a time of a load: under it two times are the same.
MARGIN = 0.05


def machines(rows: List[Dict[str, Any]], system: str) -> int:
    """How many machines of ``system`` measure, by the rows of the list."""
    return sum(1 for row in rows if row["id"].startswith(ROW_PREFIX) and system in row["os"])


def judge(records: List[Dict[str, Any]], expected: Dict[str, int]) -> Tuple[List[str], List[str]]:
    """-> (what was read, why it is red: empty when it is green). ``expected`` is {system: the machines that measure it}."""
    lines: List[str] = []
    problems: List[str] = []
    for record in records:
        if record.get("system") not in expected:
            problems.append("a record of %r, a system no row measures" % record.get("system"))
    for system, wanted in sorted(expected.items()):
        if wanted < 1:
            problems.append("%s: no row %s<n> of the list measures it" % (system, ROW_PREFIX))
            continue
        mine = [record for record in records if record.get("system") == system]
        if len(mine) != wanted:
            problems.append("%s: %d record(s), %d machines measure it" % (system, len(mine), wanted))
            continue
        short = [record for record in mine if any(len(record["visits"].get(name, [])) != record["visits_wanted"] for name in BROWSERS)]
        if short:
            problems.append("%s: %d record(s) with visits missing" % (system, len(short)))
            continue
        readings = [of_a_machine(record["visits"]) for record in mine]
        for key in KEYS:
            differences = [ours - retail for ours, retail in (reading[key] for reading in readings)]
            difference = statistics.median(differences)
            reference = statistics.median(reading[key][1] for reading in readings)
            line = "%s %s: median of %d machines %+.2f ms (%+.1f%% of retail's %.1f ms); a machine: %s" % (
                system, key, wanted, difference, 100.0 * difference / reference, reference, " ".join("%+.2f" % value for value in sorted(differences)))
            lines.append(line)
            if abs(difference) > MARGIN * reference and told_apart(difference):
                problems.append(line)
    return lines, problems


def read_records(folder: Path) -> List[Dict[str, Any]]:
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(folder.rglob(RECORD))]


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder")
    parser.add_argument("--required", required=True)
    options = parser.parse_args(argv)
    rows = ci_verdict.effective_rows(options.required)
    lines, problems = judge(read_records(Path(options.folder)), {system: machines(rows, system) for system in SYSTEMS})
    print("\n".join(lines))
    for problem in problems:
        print("::error::the start of a video is not as on retail Firefox 162 (past %d%% and a step of the page's clock), or was not read: %s"
              % (round(100 * MARGIN), problem))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
