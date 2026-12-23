#!/usr/bin/env python3
"""Writes the extract of the names a diagnostic run of the Windows dual-stack jobs saw (``tests/data/dualstack_runner_names/run-<id>.json``), from the artifacts of that run, and holds the rule that turns it into ``RUNNER_NAMES``.

    python scripts/dualstack_runner_names.py FOLDER [FOLDER ...] [--output FILE]

Each FOLDER is an artifact of a job (``runner-names-<job>-<run>-<attempt>``, with ``runner-names.json`` in it) or a folder of such artifacts. The file ``runner-names.json`` of a job lists, for the names the system asked
while the lab was up, ``browser`` (the names ``firefox.exe`` asked) and ``runner`` (the names any other process asked: the runner's agent, its services, python, git), each as ``{name, process, pids, count}``. The extract keeps
the NAMES only: the names ``firefox.exe`` asked and the names the other processes asked, for each job, with the run id and the label of each job. No process id, no process name, no count, no path of the machine that read them.

THE RULE of ``RUNNER_NAMES`` (``_dualstack_lab.RUNNER_NAMES``; ``kept``): the names asked by a process that is not ``firefox.exe`` in at least one job, minus (a) the names of the lab's zone (``_dualstack_services.build_zone``:
the lab's DNS answers them), (b) the names ``firefox.exe`` also asks (a rule for them would send the browser's name to the resolvers of the runner), (c) local names (a single label, ``..localmachine``, ``ip6.arpa``).
To those names the list adds what GitHub declares needed for the runner's essential operations, seen in the run or not: the run sees only the names of its own minutes, and the runner asks others later (a job renews its
lock on ``run-actions-*.actions.githubusercontent.com`` when its connection has closed). The wildcard ``*.actions.githubusercontent.com``, from
https://docs.github.com/en/actions/reference/runners/self-hosted-runners#accessible-domains-by-function.
An entry of ``RUNNER_NAMES`` that starts with a dot is a suffix and stands for the names under it whose labels change from runner to runner (``wafj0o....dx.internal.cloudapp.net``).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_FOLDER = ROOT / "tests" / "data" / "dualstack_runner_names"
FILE = "runner-names.json"
FOLDER_NAME = re.compile(r"^runner-names-(?P<job>.+)-(?P<run>\d+)-(?P<attempt>\d+)$")
SOURCE = ("The names asked by the processes of the Windows jobs of run %(run)s of the dual-stack matrix (a diagnostic run, %(jobs)d jobs), while the lab was up: for each job the names firefox.exe asked and the names the "
          "other processes asked. Made by scripts/dualstack_runner_names.py from the artifacts runner-names-<job>-%(run)s-<attempt>; no process id, process name, count or path.")


def normal(name: str) -> str:
    """``name`` as the system compares it: lower case, no final dot."""
    return name.strip().lower().rstrip(".")


def _names(rows: Iterable[Dict[str, Any]]) -> List[str]:
    return sorted({normal(str(row["name"])) for row in rows if normal(str(row.get("name", "")))})


def job_folders(paths: Sequence[Path]) -> List[Path]:
    """The artifact folders of the jobs: each given folder that holds ``runner-names.json``, or each folder below it that does, sorted by name."""
    found: List[Path] = []
    for path in paths:
        if (path / FILE).is_file():
            found.append(path)
        else:
            found += sorted(child for child in path.iterdir() if child.is_dir() and (child / FILE).is_file())
    if not found:
        raise SystemExit("no folder holding %s in %s" % (FILE, ", ".join(str(p) for p in paths)))
    return found


def extract(folders: Sequence[Path]) -> Dict[str, Any]:
    """The extract of the jobs in ``folders``: ``{"source", "run", "jobs": {label: {"firefox": [...], "others": [...]}}}``. Folders of two runs, or two artifacts of one job, are refused."""
    jobs: Dict[str, Dict[str, List[str]]] = {}
    runs: Set[str] = set()
    for folder in folders:
        match = FOLDER_NAME.match(folder.name)
        if match is None:
            raise SystemExit("%s is no artifact of a job: its name is not runner-names-<job>-<run>-<attempt>" % folder.name)
        label = match.group("job")
        if label in jobs:
            raise SystemExit("the job %s is in two folders" % label)
        runs.add(match.group("run"))
        data = json.loads((folder / FILE).read_text(encoding="utf-8"))
        jobs[label] = {"firefox": _names(data.get("browser", [])), "others": _names(data.get("runner", []))}
    if len(runs) != 1:
        raise SystemExit("the folders are artifacts of %d runs (%s), one is wanted" % (len(runs), ", ".join(sorted(runs))))
    run = runs.pop()
    return {"source": SOURCE % {"run": run, "jobs": len(jobs)}, "run": run, "jobs": dict(sorted(jobs.items()))}


def document(data: Dict[str, Any]) -> str:
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the rule

def is_local(name: str) -> bool:
    """A name of the machine itself: a single label (``wpad``, the name of the runner), ``..localmachine``, a reverse name under ``ip6.arpa``."""
    labels = [label for label in normal(name).split(".") if label]
    return len(labels) <= 1 or normal(name).endswith(".ip6.arpa")


def kept(data: Dict[str, Any], zone: Iterable[str]) -> List[str]:
    """The names the rule keeps (see the module's text): asked by a process that is not ``firefox.exe`` in at least one job, and not in the zone, not asked by ``firefox.exe`` in any job, not local."""
    others: Set[str] = set()
    firefox: Set[str] = set()
    for job in data["jobs"].values():
        others |= set(job["others"])
        firefox |= set(job["firefox"])
    inside = {normal(name) for name in zone}
    return sorted(name for name in others if name not in inside and name not in firefox and not is_local(name))


def firefox_names(data: Dict[str, Any]) -> List[str]:
    """Every name ``firefox.exe`` asked in any job."""
    return sorted({name for job in data["jobs"].values() for name in job["firefox"]})


def covers(entry: str, name: str) -> bool:
    """Whether the entry of ``RUNNER_NAMES`` stands for ``name``: the same name, or, for an entry that starts with a dot, any name under it."""
    entry, name = normal(entry), normal(name)
    return name.endswith(entry) and name != entry if entry.startswith(".") else name == entry


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folders", nargs="+", type=Path, help="an artifact of a job (runner-names-<job>-<run>-<attempt>) or a folder of them")
    parser.add_argument("--output", type=Path, default=None, help="the file to write (default: tests/data/dualstack_runner_names/run-<run>.json)")
    args = parser.parse_args(argv)
    data = extract(job_folders(args.folders))
    output = args.output or OUTPUT_FOLDER / ("run-%s.json" % data["run"])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document(data), encoding="utf-8", newline="\n")
    print("wrote %s: %d jobs" % (output.name, len(data["jobs"])), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
