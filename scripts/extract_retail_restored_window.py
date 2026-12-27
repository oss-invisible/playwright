#!/usr/bin/env python3
"""Extracts, from a retail capture of the restored main window, what a page of retail Firefox 159 reads at each size of that window, into
ci/retail-restored-window.json.

``<captures>/restored/<run>/restored-window-dpr<scale>/restored.json`` holds one step per thing done to the window; each step has the page's
reading after it (``page``) and the events the page saw (``events``). The steps extracted are the ones whose window is in the normal state and
whose page fits the screen: the sizes a client can ask for as a viewport. Beside what the page reads, a row keeps the page's device pixel
ratio and its visual viewport (together they give the content in device pixels, which a CSS width alone does not) and the height of Firefox's
bar (``bar``), so that what the window has around its content is read from the capture too. ``build.json`` next to it names the browser. One command
regenerates the file, and the same without ``--write`` compares the committed file with the capture:

    python scripts/extract_retail_restored_window.py --captures <captures>/captures --run 51382518687 --commit <captures commit> --write
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "ci" / "retail-restored-window.json"
SCALES = ("1", "1.25", "1.5", "1.75")
PANEL = (1920, 1080)
#: The steps that leave a restored window with a page inside the screen; ``first`` is restored only on a screen where Firefox does not open maximized.
STEPS = ("first", "restore", "smaller", "bigger", "resize_to_small")
FIELDS = ("iw", "ih", "ow", "oh", "sx", "sy", "mx", "my")
DEVICE_FIELDS = ("dpr", "vw", "vh")


HOW_TO_CORRECT = (
    "To correct: give the arguments of the script's docstring and a complete, untouched capture of retail Firefox on Windows (capture it again if a file or a reading is missing or changed).\n"
    "Rule: a retail value is read from the capture or computed by its formula, never typed or invented."
)


class ExtractError(Exception):
    """What the capture does not give: nothing is invented in its place."""

    def __str__(self) -> str:
        return "%s\n%s" % (super().__str__(), HOW_TO_CORRECT)


def rows_of(capture: Dict[str, Any], where: str) -> Dict[str, Dict[str, Any]]:
    """``{step: {field: value, "events": [type, ...]}}`` of the normal-state steps of one restored.json."""
    rows: Dict[str, Dict[str, Any]] = {}
    for step in STEPS:
        try:
            found = capture["steps"][step]
            state = found["chrome"]["sizemode"]
        except (KeyError, TypeError):
            raise ExtractError("%s has no step %s with a window state" % (where, step))
        if state != "normal":
            continue
        try:
            row = {name: found["page"][name] for name in FIELDS + DEVICE_FIELDS}
            row["bar"] = found["chrome"]["toolboxH"]
            row["events"] = [event["type"] for event in found["events"]]
        except (KeyError, TypeError):
            raise ExtractError("%s: the step %s lacks a reading" % (where, step))
        rows[step] = row
    if not rows:
        raise ExtractError("%s has no step with a restored window" % where)
    return rows


def build(captures: Path, run: str, commit: str) -> Dict[str, Any]:
    folder = captures / "restored" / run
    browser = json.loads((folder / ("restored-window-dpr%s" % SCALES[0]) / "build.json").read_text(encoding="utf-8"))
    files: List[Dict[str, str]] = []
    scales: Dict[str, Any] = {}
    for scale in SCALES:
        path = folder / ("restored-window-dpr%s" % scale) / "restored.json"
        data = path.read_bytes()
        files.append({"path": path.relative_to(captures).as_posix(), "sha256": hashlib.sha256(data).hexdigest()})
        scales[str(float(scale))] = rows_of(json.loads(data), str(path))
    return {
        "about": "What a page of retail Firefox 159 reads in a restored main window on a 1920x1080 panel, per scale and step, read from the "
                 "capture by scripts/extract_retail_restored_window.py. Never edited by hand.",
        "capture": {"run": run, "retail_captures_commit": commit, "panel": list(PANEL),
                    "browser": {k: browser[k] for k in ("firefox_version", "build_id", "installer_sha256")}},
        "files": files,
        "scales": scales,
    }


def dumps(data: Dict[str, Any]) -> str:
    return json.dumps(data, indent=2) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--captures", required=True, type=Path, help="the captures folder of the captures repository")
    parser.add_argument("--run", required=True)
    parser.add_argument("--commit", required=True, help="the captures repository commit the run is in")
    parser.add_argument("--write", action="store_true", help="write ci/retail-restored-window.json; without it the committed file is compared")
    args = parser.parse_args(argv)
    text = dumps(build(args.captures, args.run, args.commit))
    if args.write:
        DATA_PATH.write_text(text, encoding="utf-8", newline="\n")
        return 0
    if DATA_PATH.read_text(encoding="utf-8") != text:
        print("ci/retail-restored-window.json differs from what the capture gives", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
