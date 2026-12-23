"""Temporary probe (never merged): one page whose harness result depends on whether a message of a cross-site iframe or the load of that
iframe reaches the parent first. Loaded again and again, one load per arm in turn: retail, ours driven as the bank drives it, and our browser
with no Juggler actors driven as retail is."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

import run  # first: it puts tests/ and this folder on the path
import collect

TARGET = "/fetch/fetch-later/quota/cross-origin-iframe/small-payload.https.window.html"
CALL = b"ActorManagerParent.addJSWindowActors("
NOTHING = b"void" + b" " * (len(CALL) - 5) + b"("
ACTOR_JS = """
const [resolve] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
try { win.gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.getActor("JugglerFrame"); resolve("registered"); }
catch (e) { resolve("absent " + e.name); }
"""


def unregister(omni: Path) -> None:
    """Rewrites juggler/components/Juggler.js inside omni.ja in place: the call that registers the actors becomes `void (...)`."""
    data = bytearray(omni.read_bytes())
    at, found = 0, []
    while True:
        at = data.find(b"PK\x01\x02", at)
        if at < 0:
            break
        method, = struct.unpack_from("<H", data, at + 10)
        csize, = struct.unpack_from("<I", data, at + 20)
        nlen, = struct.unpack_from("<H", data, at + 28)
        local, = struct.unpack_from("<I", data, at + 42)
        if bytes(data[at + 46:at + 46 + nlen]).endswith(b"juggler/components/Juggler.js"):
            found.append((at, local, method, csize))
        at += 4
    if len(found) != 1:
        raise RuntimeError(f"{omni} holds {len(found)} Juggler.js")
    at, local, method, csize = found[0]
    lnlen, lextra = struct.unpack_from("<HH", data, local + 26)
    start = local + 30 + lnlen + lextra
    raw = bytes(data[start:start + csize])
    text = zlib.decompress(raw, -15) if method == 8 else raw
    if text.count(CALL) != 1:
        raise RuntimeError(f"the call is in Juggler.js {text.count(CALL)} times")
    text = text.replace(CALL, NOTHING)
    if method == 8:
        pack = zlib.compressobj(9, zlib.DEFLATED, -15)
        out = pack.compress(text) + pack.flush()
    else:
        out = text
    if len(out) > csize:
        raise RuntimeError(f"the new entry is {len(out)} bytes, the old one {csize}")
    data[start:start + len(out)] = out
    for head in (local + 14, at + 16):
        struct.pack_into("<III", data, head, zlib.crc32(text), len(out), len(text))
    omni.write_bytes(bytes(data))


def load(go, reports: Path) -> dict:
    report = reports / (collect.key_of(run.address(TARGET)) + ".json")
    report.unlink(missing_ok=True)
    started = time.monotonic()
    go(run.address(TARGET))
    while time.monotonic() < started + 30 and not report.exists():
        time.sleep(0.02)
    seconds = round(time.monotonic() - started, 2)
    if not report.exists():
        return {"harness": None, "seconds": seconds}
    time.sleep(0.02)
    harness = json.loads(report.read_text(encoding="utf-8"))["harness"]
    return {"harness": harness[0], "message": harness[1][:200], "seconds": seconds}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--engine-name", required=True)
    parser.add_argument("--job", required=True, type=int)
    parser.add_argument("--minutes", type=float, default=20)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="invpw-wpt-"))
    reports = work / "reports"
    reports.mkdir()
    os.environ["INVPW_HUNT_REPORTS"] = str(reports)
    trust_model = work / "trust"
    run.cells.prepare_trust_model(run.retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    binary = args.binary.resolve()
    shutil.copytree(binary.parent, work / "noactors", symlinks=True)
    unregister(work / "noactors" / "omni.ja")
    noactors = str(work / "noactors" / binary.name)
    retail = run.retail.retail_executable()
    counts: dict = {}
    with run.server(args.wpt.resolve(), args.venv, reports, args.out / "server.log"), open(args.out / "hunt.jsonl", "w", encoding="utf-8") as results:
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, timezone=run.ZONE, locale=run.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        # one block: the three arms open at the same time and take one load each in turn, so a slow spell of the runner falls on all
        deadline = time.monotonic() + args.minutes * 60
        block = 0
        while time.monotonic() < deadline:
            try:
                with run.Retail(retail, dpr, trust_model) as theirs, run.Retail(noactors, dpr, trust_model) as bare:
                    for name, session in (("retail", theirs), ("noactors", bare)):
                        actor = session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": ACTOR_JS, "args": []})["value"]
                        print(f"block {block} {name}: JugglerFrame {actor}", flush=True)
                    ours_go = run.ours(trust_model, dpr)
                    with ours_go as mine:
                        arms = (("retail", theirs.go), ("ours", mine), ("noactors", bare.go))
                        end = min(deadline, time.monotonic() + 300)
                        turn = 0
                        while time.monotonic() < end:
                            for step in range(3):
                                name, go = arms[(turn + step) % 3]
                                line = {"side": name, "engine": args.engine_name, "block": block, **load(go, reports)}
                                counts.setdefault(name, []).append(line["harness"])
                                results.write(json.dumps(line) + "\n")
                            results.flush()
                            turn += 1
            except Exception as failure:  # noqa: BLE001  a block that dies is a reading, the hunt goes on
                print(f"block {block} died: {type(failure).__name__}: {str(failure)[:800]}", flush=True)
                results.write(json.dumps({"side": "block", "died": f"{type(failure).__name__}: {str(failure)[:800]}"}) + "\n")
            block += 1
    for name, got in counts.items():
        print(f"{name}: {len(got)} loads, harness OK {got.count(0)}, ERROR {got.count(1)}, no report {got.count(None)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
