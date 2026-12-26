"""folders.json: for each folder of the patch series, the folders of web-platform-tests that read what it changes, or why it has none.

`folders.py list` prints the folders to run. `folders.py check SERIES` is red when a folder of the series is not in the file, or the other way round.
`folders.py ref` prints the commit of the series to read SERIES at. `folders.py kept MAIN BRANCH` is red when the file BRANCH no longer runs a folder that
the file MAIN runs: the folders of the round only grow."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
POINTER = HERE.parent / "ci" / "engine-candidate.json"


def table() -> dict:
    return json.loads((HERE / "folders.json").read_text(encoding="utf-8"))


def run_folders(rows: dict | None = None) -> list:
    """The folders to run, without those already inside another of the list."""
    every = {folder for value in (table() if rows is None else rows).values() if isinstance(value, list) for folder in value}
    return sorted(folder for folder in every if not any(folder.startswith(other + "/") for other in every))


def series_ref(pointer: Path = POINTER) -> str:
    """The commit of the patch series this round's engine is built from: the pointer's `series_sha` on a line round, `main` with no pointer."""
    if not pointer.is_file():
        return "main"
    sha = json.loads(pointer.read_text(encoding="utf-8"))["series_sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", str(sha)):
        raise ValueError("{}: series_sha is not a commit: {!r}".format(pointer, sha))
    return sha


def dropped(before: dict, after: dict) -> list:
    """The folders the table `before` runs and the table `after` no longer runs, by itself or inside a folder that holds it."""
    held = run_folders(after)
    return [folder for folder in run_folders(before) if not any(folder == kept or folder.startswith(kept + "/") for kept in held)]


def main() -> int:
    if sys.argv[1] == "list":
        print("\n".join(run_folders()))
        return 0
    if sys.argv[1] == "ref":
        print(series_ref())
        return 0
    if sys.argv[1] == "kept":
        gone = dropped(*(json.loads(Path(path).read_text(encoding="utf-8")) for path in sys.argv[2:4]))
        print("folders of the suite that main runs and this branch does not: {}".format(", ".join(gone) or "none"))
        return 1 if gone else 0
    series = {line.strip() for line in Path(sys.argv[2]).read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")}
    absent, gone = sorted(series - set(table())), sorted(set(table()) - series)
    empty = sorted(key for key, value in table().items() if not value)
    for label, names in (("in the series and not in folders.json", absent), ("in folders.json and not in the series", gone), ("with neither a folder nor a reason", empty)):
        print("{}: {}".format(label, ", ".join(names) or "none"))
    return 1 if absent or gone or empty or not series else 0


if __name__ == "__main__":
    sys.exit(main())
