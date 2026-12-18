#!/usr/bin/env python3
"""Rewrites ``tests/gates/dualstack_run_seconds.json``, the seconds each browser run of the dual-stack matrix took on the Linux legs of one run of the workflow, from the report artifacts of that run.

    python scripts/dualstack_run_seconds.py RUN_ID --zips-dir NEW_EMPTY_FOLDER [--repo OWNER/NAME] [--output FILE]

The zips of the artifacts ``dualstack-linux-*`` of the run are downloaded (``gh api``, one file each: ``gh run download`` extracts them and loses the times the zip keeps) into ``--zips-dir``, which must be new or
empty. In the zip of a leg each browser run ``<part>/runs/<name>`` has the file ``<name>.stderr.txt``, made when the run starts, and ``<name>.out.json``, made when it ends: the seconds of the run are the difference of
the two times as the zip keeps them (a step of 2 s). A run that two legs both made keeps the longer of the two. ``--no-download`` reads the zips already in ``--zips-dir``.

The names are those of the report files (``_dualstack_matrix.run_name``). The names the matrix runs on Linux (``plan_parts`` of ``cells_catalogue``) that the zips give no seconds for are printed, one by one, on
stderr: a run with no measure costs, in the division, the seconds of the longest measured run.
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "gates" / "dualstack_run_seconds.json"
REPO = "oss-invisible/playwright"
ARTIFACT_PREFIX = "dualstack-linux-"
PLATFORM = "linux"
STEP_SECONDS = 2
START, END = ".stderr.txt", ".out.json"

SOURCE = ("The Linux legs of run %(run)s of the dual-stack matrix (%(parts)d parts): the seconds each browser run took, read from the report artifacts of the legs. The file stderr.txt of a run is made when it "
          "starts and its out.json when it ends, so the seconds are the difference of the two times as the zip of the artifact keeps them (a step of %(step)d s); a run that two legs both made keeps the longer of "
          "the two. The names are those of the report files (``run_name``).")


def moment(info: zipfile.ZipInfo) -> datetime.datetime:
    return datetime.datetime(*info.date_time)


def read_zip(path: Path) -> Tuple[Dict[str, float], Set[str]]:
    """The seconds of each browser run in one zip (the longer one when the zip holds a name twice, in two parts) and the parts (folders ``part-<n>``) it holds runs of."""
    starts: Dict[Tuple[str, str], datetime.datetime] = {}
    ends: Dict[Tuple[str, str], datetime.datetime] = {}
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            folder, _, file = info.filename.rpartition("/")
            if not folder.endswith("/runs") and folder != "runs":
                continue
            for suffix, into in ((START, starts), (END, ends)):
                if file.endswith(suffix):
                    into[(folder, file[: -len(suffix)])] = moment(info)
    seconds: Dict[str, float] = {}
    parts: Set[str] = set()
    for key in sorted(starts.keys() & ends.keys()):
        folder, name = key
        taken = (ends[key] - starts[key]).total_seconds()
        seconds[name] = max(seconds.get(name, 0.0), taken)
        parts.add(folder.split("/")[-2] if "/" in folder else folder)
    return seconds, parts


def read_zips(paths: Iterable[Path]) -> Tuple[Dict[str, float], int]:
    """The seconds of every run in the zips (the longest when more than one made it) and the number of parts they hold runs of."""
    seconds: Dict[str, float] = {}
    parts: Set[str] = set()
    for path in paths:
        got, held = read_zip(path)
        for name, taken in got.items():
            seconds[name] = max(seconds.get(name, 0.0), taken)
        parts |= held
    return seconds, len(parts)


def document(run: str, seconds: Dict[str, float], parts: int) -> str:
    """The text of the file: the keys in the order of the first file (``source``, ``run``, ``platform``, ``step_seconds``, ``seconds``), the seconds by name."""
    data = {"source": SOURCE % {"run": run, "parts": parts, "step": STEP_SECONDS}, "run": run, "platform": PLATFORM, "step_seconds": STEP_SECONDS, "seconds": dict(sorted(seconds.items()))}
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def gh(*args: str) -> bytes:
    return subprocess.run(["gh", "api", *args], check=True, stdout=subprocess.PIPE).stdout


def download(repo: str, run: str, folder: Path) -> List[Path]:
    """The zips of the artifacts ``dualstack-linux-*`` of the run, each in ``folder`` as ``<name>.zip``."""
    found: List[dict] = []
    page = 1
    while True:
        listed = json.loads(gh("repos/%s/actions/runs/%s/artifacts?per_page=100&page=%d" % (repo, run, page)))["artifacts"]
        found += listed
        if len(listed) < 100:
            break
        page += 1
    wanted = [a for a in found if a["name"].startswith(ARTIFACT_PREFIX) and not a["expired"]]
    if not wanted:
        raise SystemExit("run %s has no artifact %s* that has not expired" % (run, ARTIFACT_PREFIX))
    paths = []
    for artifact in sorted(wanted, key=lambda a: a["name"]):
        path = folder / (artifact["name"] + ".zip")
        path.write_bytes(gh("repos/%s/actions/artifacts/%d/zip" % (repo, artifact["id"])))
        paths.append(path)
    return paths


def unmeasured(seconds: Dict[str, float]) -> List[str]:
    """The names of the browser runs the matrix makes on Linux (every part of the division in 8) that ``seconds`` does not hold."""
    sys.path.insert(0, str(ROOT / "tests"))
    import _dualstack_matrix as matrix
    names = dict.fromkeys(name for part in matrix.plan_parts(matrix.cells_catalogue(), 8, PLATFORM, measures=matrix.MEASURES) for name, _visits in part.named_runs)
    return [name for name in names if name not in seconds]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("run", help="the id of the run of the workflow")
    parser.add_argument("--zips-dir", required=True, type=Path, help="a new or empty folder for the zips")
    parser.add_argument("--repo", default=REPO)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--no-download", action="store_true", help="read the zips already in --zips-dir")
    args = parser.parse_args(argv)
    if args.no_download:
        zips = sorted(args.zips_dir.glob("*.zip"))
        if not zips:
            parser.error("--no-download: no zip in %s" % args.zips_dir)
    else:
        if args.zips_dir.exists() and any(args.zips_dir.iterdir()):
            parser.error("%s is not empty: the zips go in a new folder" % args.zips_dir)
        args.zips_dir.mkdir(parents=True, exist_ok=True)
        zips = download(args.repo, args.run, args.zips_dir)
    seconds, parts = read_zips(zips)
    if not seconds:
        raise SystemExit("the zips hold no browser run (no <name>%s with its <name>%s)" % (START, END))
    args.output.write_text(document(args.run, seconds, parts), encoding="utf-8", newline="\n")
    print("%s: %d runs from %d zips, %d parts" % (args.output, len(seconds), len(zips), parts))
    missing = unmeasured(seconds)
    for name in missing:
        print("no seconds for %s" % name, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
