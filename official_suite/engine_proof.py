"""Proves which browser the `ours` side of a round ran. Each launch writes the BuildID and the sha256 of the application.ini next to the
executable it starts into OFFICIAL_ENGINE_LOG; `check` compares every record with the application.ini inside the archive of the browser
the round was made for, and is red when a part has no record or a record is of another browser.

    python official_suite/engine_proof.py check <reports> <linux archive> <windows archive> --parts 14
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import sys
import tarfile
import zipfile

LOG = "OFFICIAL_ENGINE_LOG"
NAME = "application.ini"
FILE = "engine.jsonl"


def of_bytes(data: bytes) -> dict:
    build = re.search(rb"(?m)^BuildID=([^\r\n]+)", data)
    if not build:
        raise ValueError(f"{NAME} has no BuildID")
    return {"buildid": build.group(1).decode(), "sha256": hashlib.sha256(data).hexdigest()}


def identity(executable) -> dict:
    """The identity of the browser `executable` belongs to."""
    return of_bytes((pathlib.Path(executable).resolve().parent / NAME).read_bytes())


def record(executable) -> None:
    """One line for the launch of `executable`, when the round asks for it."""
    path = os.environ.get(LOG)
    if not path:
        return
    found = identity(executable)
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as log:
        log.write(json.dumps({"executable": str(executable), **found}) + "\n")


def of_archive(archive) -> dict:
    """The identity of the browser in a release archive (its application.ini is at the root)."""
    if str(archive).endswith(".zip"):
        with zipfile.ZipFile(archive) as packed:
            return of_bytes(packed.read(NAME))
    with tarfile.open(archive) as packed:
        for member in packed:
            if member.name.removeprefix("./") == NAME:
                return of_bytes(packed.extractfile(member).read())
    raise ValueError(f"{archive} has no {NAME}")


def check(reports, archives: dict, parts: int) -> list:
    """The reds of the proof: `archives` is system -> the archive of the candidate browser."""
    reds = []
    for system, archive in archives.items():
        expected = of_archive(archive)
        print(f"{system}: the candidate is BuildID {expected['buildid']}, {NAME} sha256 {expected['sha256']}")
        for part in range(parts):
            name = f"r-ours-{system}-{part}"
            log = pathlib.Path(reports) / name / FILE
            records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line] if log.is_file() else []
            if not records:
                reds.append(f"{name}: no launch is recorded, nothing proves which browser it ran")
                continue
            others = sorted({(r.get("buildid"), r.get("sha256"), r.get("executable")) for r in records
                             if (r.get("buildid"), r.get("sha256")) != (expected["buildid"], expected["sha256"])}, key=str)
            reds += [f"{name}: ran BuildID {build}, {NAME} sha256 {digest} at {executable}, not the candidate" for build, digest, executable in others]
    return reds


def main(argv) -> int:
    if len(argv) != 6 or argv[0] != "check" or argv[4] != "--parts":
        print(__doc__)
        return 2
    reds = check(argv[1], {"linux": argv[2], "windows": argv[3]}, int(argv[5]))
    print(f"the proof of the browser: {len(reds)} red")
    print("\n".join(reds))
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
