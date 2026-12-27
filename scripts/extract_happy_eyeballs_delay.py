#!/usr/bin/env python3
"""Extracts the resolution delay of Happy Eyeballs of Firefox 162, and whether it is on by default, from its list of preferences, into ci/firefox-happy-eyeballs-delay.json.

The dual-stack lab holds the answer of one address family of a name for a multiple of this delay (``tests/_dualstack_latency.py``), so that the family that arrives first is the one the lab chose and not
the one the machine's DNS client happened to send first. The delay is a number of Firefox, never one of ours: it is read from ``modules/libpref/init/StaticPrefList.yaml`` of the tag of the retail
build, with the line it is on and the sha256 of the file. One command writes the file; without ``--write`` it compares what the list says with what the file holds:

    git show FIREFOX_162_0_2_RELEASE:modules/libpref/init/StaticPrefList.yaml > StaticPrefList.yaml
    python scripts/extract_happy_eyeballs_delay.py --yaml StaticPrefList.yaml --tag FIREFOX_162_0_2_RELEASE --commit 240969af5975604545e2a230c17bcb3868808f45 --write
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "ci" / "firefox-happy-eyeballs-delay.json"
PREF = "network.http.happy_eyeballs_resolution_delay"
ENABLED_PREF = "network.http.happy_eyeballs_enabled"
SOURCE = "modules/libpref/init/StaticPrefList.yaml"


class ExtractError(RuntimeError):
    """The list has no such preference, or its value is not a whole number of milliseconds."""


def _entry(lines, pref: str) -> Dict[str, Any]:
    for index, line in enumerate(lines):
        if line.strip() != "- name: " + pref:
            continue
        entry: Dict[str, Any] = {"type": None, "value": None, "line": index + 1}
        for follower in lines[index + 1:index + 8]:
            if follower.startswith("- name:"):
                break
            found = re.match(r"\s+(type|value):\s*(.+?)\s*$", follower)
            if found:
                entry[found.group(1)] = found.group(2)
        return entry
    raise ExtractError("%s has no entry for %s" % (SOURCE, pref))


def extract(text: str) -> Dict[str, Any]:
    """``{"pref", "value_ms", "line", "type"}`` of ``PREF`` in the text of the list: the entry is ``- name: <pref>`` and its ``value:`` line, in the lines that follow it."""
    entry = _entry(text.splitlines(), PREF)
    if entry["value"] is None or not re.fullmatch(r"[0-9]+", str(entry["value"])):
        raise ExtractError("%s of %s has no whole-number value in the lines after line %d: %r" % (PREF, SOURCE, entry["line"], entry["value"]))
    return {"pref": PREF, "value_ms": int(str(entry["value"])), "line": entry["line"], "type": entry["type"]}


def extract_enabled(text: str) -> Dict[str, Any]:
    """``{"pref", "value", "line"}`` of ``ENABLED_PREF``: ``value`` is the text of the list (``true``, ``false`` or ``@IS_NIGHTLY_BUILD@``, which a release build reads as false)."""
    entry = _entry(text.splitlines(), ENABLED_PREF)
    if entry["value"] not in ("true", "false", "@IS_NIGHTLY_BUILD@"):
        raise ExtractError("%s of %s has the value %r, which this script does not know how to read (line %d)" % (ENABLED_PREF, SOURCE, entry["value"], entry["line"]))
    return {"pref": ENABLED_PREF, "value": entry["value"], "line": entry["line"]}


def record(text: str, tag: str, commit: str) -> Dict[str, Any]:
    found = extract(text)
    return {"about": "The resolution delay of Happy Eyeballs of Firefox 162, and whether Happy Eyeballs is on by default, read from its list of preferences by scripts/extract_happy_eyeballs_delay.py; tests/_dualstack_latency.py holds an answer of the lab for a multiple of the delay, and tests/_dualstack_heorder.py judges a run that has no Happy Eyeballs line by the default. Never edited by hand.",
            "enabled_by_default": extract_enabled(text),
            "source": {"file": SOURCE, "tag": tag, "commit": commit, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "line": found["line"]},
            "pref": found["pref"], "type": found["type"], "value_ms": found["value_ms"]}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--yaml", type=Path, required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    data = record(args.yaml.read_bytes().decode("utf-8"), args.tag, args.commit)
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if args.write:
        DATA_PATH.write_text(text, encoding="utf-8")
        print("wrote %s: %s = %d ms (line %d), %s = %s (line %d)" % (DATA_PATH.relative_to(ROOT), PREF, data["value_ms"], data["source"]["line"], ENABLED_PREF, data["enabled_by_default"]["value"], data["enabled_by_default"]["line"]))
        return 0
    held = DATA_PATH.read_text(encoding="utf-8") if DATA_PATH.is_file() else ""
    if held != text:
        print("%s differs from what %s says" % (DATA_PATH.relative_to(ROOT), SOURCE), file=sys.stderr)
        return 1
    print("%s is what %s says" % (DATA_PATH.relative_to(ROOT), SOURCE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
