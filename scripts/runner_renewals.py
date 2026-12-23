"""What the program of GitHub on a runner wrote about renewing the lock of its job: times, kinds and host names, never a line of the log.

The program renews the job every minute and cancels it when the lock runs out. It writes what it did in the folder ``_diag`` of its installation (``Runner_*.log``, ``Worker_*.log``), which can hold tokens and URLs with
signatures: nothing is copied from a line but its time, its level, the kind of event and the host names of GitHub and Azure that stand in it (a pattern of names, so no path, query or header can be printed).

    python scripts/runner_renewals.py [--diag FOLDER]

It only reads and always exits 0: the lines are evidence for a job that was canceled, not a verdict.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List, Optional, Tuple

HEADER = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)Z (\w+)\s+([\w.]+)\]\s?(.*)$")
HOST = re.compile(r"\b(?:[a-z0-9-]+\.)+(?:githubusercontent\.com|githubapp\.com|github\.com|windows\.net|azure\.com|visualstudio\.com)\b", re.IGNORECASE)
RENEWED = re.compile(r"successfully renew", re.IGNORECASE)
KINDS: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("name-not-resolved", re.compile(r"no such host|could not be resolved|name or service not known|the requested name is valid", re.IGNORECASE)),
    ("renew-failed", re.compile(r"renew.*(?:fail|exception|error|cannot|unable|timeout)|(?:fail|exception|error|cannot|unable|timeout).*renew", re.IGNORECASE)),
    ("lock", re.compile(r"job (?:lock )?(?:is |has )?(?:expired|abandoned)|TaskOrchestrationJobNotFound|cancel(?:s|ed|led|ling|ation|lation)? (?:the )?job|job cancel(?:s|ed|led|ling|ation|lation)?\b|cancell?ation (?:request|message)|shutdown signal|the operation was canceled", re.IGNORECASE)),
)
MOST_EVENTS = 80


def events(text: str) -> Tuple[List[str], List[str]]:
    """``(renewed, failed)``: the times of the renewals that worked, and one line ``time level kind hosts`` for each event of ``KINDS``; a line without a header (the stack of an exception) takes the time of the line before.

    A ``lock`` event, the cancel of the job, also says which of the words of its own pattern stood in the line: they are the fixed words of the pattern, never the rest of the line.
    """
    renewed: List[str] = []
    failed: List[str] = []
    when, level = "?", "?"
    for line in text.splitlines():
        head = HEADER.match(line)
        if head:
            when, level, line = head.group(1), head.group(2), head.group(4)
        if RENEWED.search(line):
            renewed.append(when)
            continue
        for kind, pattern in KINDS:
            found = pattern.search(line)
            if found:
                hosts = sorted({h.lower() for h in HOST.findall(line)})
                row = "%sZ %s %s %s" % (when, level, kind, " ".join(hosts) or "-")
                if kind == "lock":
                    row += ' "%s"' % found.group(0).lower()
                if row not in failed:
                    failed.append(row)
                break
    return renewed, failed


def diag_folder() -> Optional[Path]:
    """The ``_diag`` folder of the installation that runs this job: beside the ``bin`` folder of ``Runner.Listener`` or ``Runner.Worker``."""
    import psutil

    for process in psutil.process_iter(["name", "exe"]):
        if (process.info["name"] or "").lower().removesuffix(".exe") in ("runner.listener", "runner.worker") and process.info["exe"]:
            folder = Path(process.info["exe"]).parent.parent / "_diag"
            if folder.is_dir():
                return folder
    return None


def report(folder: Path) -> List[str]:
    logs = sorted(folder.glob("Runner_*.log")) + sorted(folder.glob("Worker_*.log"))
    said = ["runner renewals: %d logs in the _diag folder of the program of GitHub" % len(logs)]
    for log in logs:
        renewed, failed = events(log.read_text(encoding="utf-8", errors="replace"))
        said.append("%s: %d renewals that worked%s, %d events" % (log.name, len(renewed), " (first %sZ, last %sZ)" % (renewed[0], renewed[-1]) if renewed else "", len(failed)))
        said.extend("  " + row for row in failed[:MOST_EVENTS])
        if len(failed) > MOST_EVENTS:
            said.append("  ... %d more" % (len(failed) - MOST_EVENTS))
    return said


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--diag", type=Path, help="the _diag folder; without it, the one of the runner that runs this job")
    folder = parser.parse_args(argv).diag or diag_folder()
    if folder is None:
        print("runner renewals: no _diag folder found beside a Runner.Listener or Runner.Worker process", flush=True)
        return 0
    print("\n".join(report(folder)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
