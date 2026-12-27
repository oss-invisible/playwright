#!/usr/bin/env python3
"""Records leaves of the host-gate retail reference from a warm reading of retail Firefox with the page of the gate, never typed.

The host gate (``scripts/ci_host_gate.py``) holds each leg to what retail Firefox answered on ``scripts/host_gate/host_gate_page.html``. A page that asks a question in another way asks another question: its
leaf in ``scripts/host_gate/reference/firefox-162/dpr<x>.json.gz`` has to be read again on retail, with that page. This script writes such leaves from the warm readings of the ``retail-reference-pages``
study (the core repository): official Firefox on a Windows runner, one profile, the second and the third launch (``host-dpr<x>-warm1.json`` and ``-warm2.json``), with the ``build.json`` of the
fetched installer. It records in ``page-source.json``, next to the reference, the sha256 of the page the reading was made with, the retail build, the run, the readings and the leaves written.

What is refused rather than filled in: a reading of a page that is not the gate's page as it is now; a build that is not the reference's Firefox for win64 with a verified signature; a reading whose
user agent or device pixel ratio is not the reference's; a leaf the two warm reads do not agree on, or that the reading or the reference does not have; and, with ``--control ITEM PREFIX``, any other leaf
of that item whose name starts with PREFIX that the reading gives differently from the reference (the neighbours of the recorded leaf show that the reading is one of the same browser on the same
kind of machine). Only the leaves named with ``--leaf ITEM KEY`` are written, at every DPR of the reference. Without ``--write`` the committed files are compared with what the reading gives.

    python scripts/record_retail_host_gate_leaves.py --reading <artifact>/with --build <artifact>/build.json --page <page the run read> \\
        --commit <study commit> --run <run id> --leaf surface.media.capabilities audio.mp3 --control surface.media.capabilities audio. --write
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract_retail_syscolors as syscolors  # noqa: E402  (the format of the reference: how it is read and written)

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "scripts" / "host_gate" / "host_gate_page.html"
REFERENCE = syscolors.REFERENCE
SOURCE_PATH = REFERENCE / "page-source.json"
FIREFOX = "162.0.2"
ExtractError = syscolors.ExtractError


def page_sha256(path: Path) -> str:
    """The sha256 of a page with LF line endings, so that a checkout with CRLF is the same page."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_build(path: Path) -> Dict[str, Any]:
    build = json.loads(path.read_text(encoding="utf-8"))
    if build.get("firefox_version") != FIREFOX or build.get("platform") != "win64":
        raise ExtractError("%s is Firefox %r for %r, not %r for win64: not the retail of the reference" % (path, build.get("firefox_version"), build.get("platform"), FIREFOX))
    if not (build.get("signature") or {}).get("verified") or not re.fullmatch(r"[0-9a-f]{64}", str(build.get("installer_sha256"))):
        raise ExtractError("%s: no verified installer with its sha256" % path)
    return {key: build[key] for key in ("firefox_version", "platform", "build_id", "installer_sha256")}


def _warm(reading: Path, dpr: str, meta: Dict[str, Any]) -> List[Tuple[Path, Dict[str, Any]]]:
    out = []
    for launch in ("warm1", "warm2"):
        path = reading / ("host-dpr%s-%s.json" % (dpr, launch))
        if not path.is_file():
            raise ExtractError("missing %s" % path)
        data = json.loads(path.read_text(encoding="utf-8"))
        read = data.get("meta", {})
        if (read.get("userAgent"), read.get("devicePixelRatio")) != (meta.get("userAgent"), meta.get("devicePixelRatio")):
            raise ExtractError("%s is %r at DPR %r, the reference is %r at DPR %r" % (path, read.get("userAgent"), read.get("devicePixelRatio"), meta.get("userAgent"), meta.get("devicePixelRatio")))
        out.append((path, data["items"]))
    return out


def apply(reference: Path, reading: Path, leaves: Sequence[Tuple[str, str]], controls: Sequence[Tuple[str, str]]) -> Tuple[Dict[Path, Dict[str, Any]], Dict[str, Any], Dict[str, str]]:
    """Each reference file as it is with ``leaves`` replaced by the warm reading: (files, {item: {key: value}} written, {reading file: sha256})."""
    if not leaves or not controls:
        raise ExtractError("name at least one --leaf to record and one --control that the reading has to agree on")
    files, written, shas = {}, {}, {}
    for path in syscolors.reference_files(reference):
        dpr = path.name[len("dpr"):-len(".json.gz")]
        data = copy.deepcopy(syscolors._load(path))
        reads = _warm(reading, dpr, data["meta"])
        shas.update((p.name, syscolors.sha256_of(p)) for p, _ in reads)
        for item, prefix in controls:
            old = data["items"].get(item, {})
            neighbours = [k for k in old if k.startswith(prefix) and (item, k) not in leaves]
            if not neighbours:
                raise ExtractError("%s: %s has no leaf %s* apart from the recorded ones: nothing to control the reading with" % (path.name, item, prefix))
            for key in neighbours:
                for p, items in reads:
                    if items.get(item, {}).get(key, "<missing>") != old[key]:
                        raise ExtractError("%s reads the control %s %s as %r, the reference has %r: not a reading like the reference's" % (p.name, item, key, items.get(item, {}).get(key, "<missing>"), old[key]))
        for item, key in leaves:
            seen = [items.get(item, {}).get(key, "<missing>") for _, items in reads]
            if "<missing>" in seen or key not in data["items"].get(item, {}):
                raise ExtractError("%s: %s %s is not both in the reading and in the reference: nothing is invented" % (path.name, item, key))
            if seen[0] != seen[1]:
                raise ExtractError("%s: the two warm reads of %s %s disagree: %r and %r, none is chosen" % (path.name, item, key, seen[0], seen[1]))
            if written.setdefault(item, {}).setdefault(key, seen[0]) != seen[0]:
                raise ExtractError("%s %s reads %r at one DPR and %r at another: it does not depend on the DPR, none is chosen" % (item, key, written[item][key], seen[0]))
            data["items"][item][key] = seen[0]
        files[path] = data
    return files, written, shas


def record(build: Dict[str, Any], page: Path, gate_page: Path, commit: str, run: int, controls: Sequence[Tuple[str, str]], written: Dict[str, Any], shas: Dict[str, str]) -> Dict[str, Any]:
    if page_sha256(page) != page_sha256(gate_page):
        raise ExtractError("%s is not the page of the gate (%s): a reading of another page is not a reading of its questions" % (page, gate_page))
    return {"about": "The page the reference was last read with, and the leaves written then by scripts/record_retail_host_gate_leaves.py from a warm reading of retail Firefox. Never edited by hand. "
                     "A change of the page makes the reference stale: it is read again on retail.",
            "page_sha256": page_sha256(gate_page), "retail": build, "reading": {"commit": commit, "run": run, "files": dict(sorted(shas.items()))},
            "controls": [list(c) for c in controls], "leaves": written}


def dumps(source: Dict[str, Any]) -> str:
    return json.dumps(source, indent=2) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--reading", required=True, type=Path, help="the folder of the warm readings (host-dpr<x>-warm1.json and -warm2.json)")
    parser.add_argument("--build", required=True, type=Path, help="the build.json of the installer the reading ran")
    parser.add_argument("--page", required=True, type=Path, help="the page the run read (scripts/retail/reference_pages/host_gate_page.html at --commit)")
    parser.add_argument("--commit", required=True, help="the study commit of the run")
    parser.add_argument("--run", required=True, type=int, help="the GitHub run of the reading")
    parser.add_argument("--leaf", required=True, action="append", nargs=2, metavar=("ITEM", "KEY"), help="a leaf to record")
    parser.add_argument("--control", required=True, action="append", nargs=2, metavar=("ITEM", "PREFIX"), help="leaves that the reading has to give as the reference does")
    parser.add_argument("--write", action="store_true", help="write the reference and its record; without it they are compared with the reading")
    args = parser.parse_args(argv)
    leaves, controls = [tuple(x) for x in args.leaf], [tuple(x) for x in args.control]
    try:
        files, written, shas = apply(REFERENCE, args.reading, leaves, controls)
        source = record(read_build(args.build), args.page, PAGE, args.commit, args.run, controls, written, shas)
    except ExtractError as exc:
        print("RECORDING FAILED: %s" % exc, file=sys.stderr)
        return 2
    if args.write:
        for path, data in files.items():
            path.write_bytes(syscolors._dump(data))
        SOURCE_PATH.write_text(dumps(source), encoding="utf-8", newline="\n")
        print("wrote %s and %s" % (", ".join(p.name for p in files), SOURCE_PATH.name))
        return 0
    stale = [p.name for p in files if syscolors._load(p) != files[p]]
    if not SOURCE_PATH.is_file() or SOURCE_PATH.read_text(encoding="utf-8") != dumps(source):
        stale.append(SOURCE_PATH.name)
    if stale:
        print("%s: not what the reading gives" % ", ".join(stale), file=sys.stderr)
        return 1
    print("the reference is what the reading gives")
    return 0


if __name__ == "__main__":
    sys.exit(main())
