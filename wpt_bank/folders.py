"""folders.json: for each folder of the patch series, the folders of web-platform-tests that read what it changes, or why it has none.

`folders.py list` prints the folders to run. `folders.py check SERIES` is red when a folder of the series is not in the file, or the other way round."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def table() -> dict:
    return json.loads((HERE / "folders.json").read_text(encoding="utf-8"))


def run_folders() -> list:
    """The folders to run, without those already inside another of the list."""
    every = {folder for value in table().values() if isinstance(value, list) for folder in value}
    return sorted(folder for folder in every if not any(folder.startswith(other + "/") for other in every))


def main() -> int:
    if sys.argv[1] == "list":
        print("\n".join(run_folders()))
        return 0
    series = {line.strip() for line in Path(sys.argv[2]).read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")}
    absent, gone = sorted(series - set(table())), sorted(set(table()) - series)
    empty = sorted(key for key, value in table().items() if not value)
    for label, names in (("in the series and not in folders.json", absent), ("in folders.json and not in the series", gone), ("with neither a folder nor a reason", empty)):
        print("{}: {}".format(label, ", ".join(names) or "none"))
    return 1 if absent or gone or empty or not series else 0


if __name__ == "__main__":
    sys.exit(main())
