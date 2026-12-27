"""Probe F414 (study, never merged): the web-platform page redirect-keepalive as the bank runs it, the first page of a new browser.

Arms: retail by Marionette; ours by Juggler; our binary by Marionette with the retail profile (no Juggler); our binary by Marionette
with the prefs ours writes (no Juggler); retail by Marionette with the prefs ours writes. "cold" opens a browser for every load,
"warm" (retail and ours only) loads the page again and again in one browser.
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "wpt_bank"))

import _dualstack_cells as cells
import _retail_reference as retail
import collect
import run as bank

URL = "/fetch/api/redirect/redirect-keepalive.https.any.html"
PREF = re.compile(r'^user_pref\("([^"]+)",\s*(.*)\);\s*$')
ARMS = ("retail", "ours", "engine", "engine-prefs", "retail-prefs")


def our_prefs(trust_model: Path) -> dict:
    """The prefs a launch of ours writes into user.js of its profile."""
    from invisible_playwright import InvisiblePlaywright

    profile = Path(tempfile.mkdtemp(prefix="invpw-prefs-"))
    found, lost = {}, 0
    try:
        cells.copy_trust_model(trust_model, profile)
        with InvisiblePlaywright(seed=bank.SEED, binary_path=bank.ENGINE, headless=True, profile_dir=profile, timezone=bank.ZONE, locale=bank.LANGUAGE):
            for line in (profile / "user.js").read_text(encoding="utf-8").splitlines():
                match = PREF.match(line)
                if not match:
                    continue
                try:
                    found[match.group(1)] = json.loads(match.group(2))
                except ValueError:
                    lost += 1
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    print(f"prefs of ours: {len(found)} read, {lost} not read", flush=True)
    return found


@contextlib.contextmanager
def marionette(executable: str, extra: dict, dpr: float, trust_model: Path):
    before = retail.PROFILE_PREFS
    retail.PROFILE_PREFS = {**extra, **before}
    try:
        session = bank.Retail(executable, dpr, trust_model)
        session.__enter__()
    finally:
        retail.PROFILE_PREFS = before
    try:
        yield session.go
    finally:
        session.__exit__(None, None, None)


def once(go, reports: Path) -> dict:
    url = bank.address(URL)
    report = reports / (collect.key_of(url) + ".json")
    report.unlink(missing_ok=True)
    go(url)
    end = time.monotonic() + 40
    while not report.exists() and time.monotonic() < end:
        time.sleep(0.02)
    if not report.exists():
        return {"outcome": "NO_RESULT"}
    data = json.loads(bank.written(report))
    return {"harness": data["harness"], "tests": data["tests"]}


def label(row: dict) -> str:
    if "outcome" in row:
        return row["outcome"][:60]
    return " ".join(f"{name.split(']')[-1].strip()[:30]}={status}" for name, status, _ in row["tests"]) or f"harness={row['harness'][0]}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--shard", required=True, type=int)
    parser.add_argument("--reps", type=int, default=20)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="invpw-f414-"))
    reports = work / "reports"
    reports.mkdir()
    trust_model = work / "trust"
    cells.prepare_trust_model(retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    totals: dict = collections.defaultdict(collections.Counter)
    with bank.server(args.wpt.resolve(), args.venv, reports, args.out / "server.log"), open(args.out / "cold.jsonl", "w", encoding="utf-8") as lines:
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=bank.SEED, binary_path=bank.ENGINE, headless=True, timezone=bank.ZONE, locale=bank.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        prefs = our_prefs(trust_model)
        (args.out / "prefs.json").write_text(json.dumps(prefs, indent=1, sort_keys=True), encoding="utf-8")
        real = retail.retail_executable()
        launchers = {
            "retail": lambda: marionette(real, {}, dpr, trust_model),
            "ours": lambda: bank.ours(trust_model, dpr),
            "engine": lambda: marionette(bank.ENGINE, {}, dpr, trust_model),
            "engine-prefs": lambda: marionette(bank.ENGINE, prefs, dpr, trust_model),
            "retail-prefs": lambda: marionette(real, prefs, dpr, trust_model),
        }

        def record(mode: str, arm: str, rep: int, seconds: float, row: dict) -> None:
            lines.write(json.dumps({"mode": mode, "arm": arm, "rep": rep, "seconds": round(seconds, 2), **row}) + "\n")
            lines.flush()
            totals[mode, arm][label(row)] += 1

        for rep in range(args.reps):
            turn = (rep + args.shard) % len(ARMS)
            for arm in ARMS[turn:] + ARMS[:turn]:
                started = time.monotonic()
                try:
                    with launchers[arm]() as go:
                        row = once(go, reports)
                except Exception as failure:  # noqa: BLE001  the failure of one launch is its outcome
                    row = {"outcome": f"{type(failure).__name__}: {str(failure)[:300]}"}
                record("cold", arm, rep, time.monotonic() - started, row)
        for arm in ("retail", "ours"):
            with launchers[arm]() as go:
                for rep in range(args.reps):
                    started = time.monotonic()
                    record("warm", arm, rep, time.monotonic() - started, once(go, reports))
    for (mode, arm), counted in sorted(totals.items()):
        print(mode, arm, dict(counted), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
