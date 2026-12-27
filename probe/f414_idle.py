"""Probe F414, third round (study, never merged): does our first load time out as often when the new page has gone idle before it navigates.

Every arm opens a new browser for every load. ours: the gesture of the bank (context.new_page() and goto at once). ours-idle: the same,
with two requestIdleCallback of the blank page between the two. retail: the gesture of the bank by Marionette (WebDriver:NewWindow and
navigation at once).
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "probe"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "wpt_bank"))

import _dualstack_cells as cells
import _retail_reference as retail
import f414_cold as first
import run as bank

ARMS = ("ours", "ours-idle", "retail")
IDLE = "() => new Promise(done => requestIdleCallback(() => requestIdleCallback(() => done())))"


@contextlib.contextmanager
def ours_idle(trust_model: Path, dpr: float, waited: list):
    """bank.ours, with the wait for the idle of the new blank page between new_page() and goto."""
    from invisible_playwright import InvisiblePlaywright

    profile = Path(tempfile.mkdtemp(prefix="invpw-ours-profile-"))
    try:
        cells.copy_trust_model(trust_model, profile)
        with InvisiblePlaywright(seed=bank.SEED, binary_path=bank.ENGINE, headless=True, humanize=False, show_cursor=False, profile_dir=profile, timezone=bank.ZONE, locale=bank.LANGUAGE) as context:
            open_page = context.pages[0] if context.pages else context.new_page()

            def go(url):
                nonlocal open_page
                context.clear_cookies()
                page = context.new_page()
                open_page.close()
                open_page = page
                started = time.monotonic()
                page.evaluate(IDLE)
                waited.append(round((time.monotonic() - started) * 1000, 1))
                page.goto(url, wait_until="commit", timeout=30000)

            yield go
    finally:
        shutil.rmtree(profile, ignore_errors=True)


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
        waited: list = []
        launchers = {
            "ours": lambda: bank.ours(trust_model, dpr),
            "ours-idle": lambda: ours_idle(trust_model, dpr, waited),
            "retail": lambda: bank.real(trust_model, dpr),
        }
        for rep in range(args.reps):
            turn = (rep + args.shard) % len(ARMS)
            for arm in ARMS[turn:] + ARMS[:turn]:
                waited.clear()
                started = time.monotonic()
                try:
                    with launchers[arm]() as go:
                        row = first.once(go, reports)
                except Exception as failure:  # noqa: BLE001  the failure of one launch is its outcome
                    row = {"outcome": f"{type(failure).__name__}: {str(failure)[:300]}"}
                lines.write(json.dumps({"mode": "cold", "arm": arm, "rep": rep, "seconds": round(time.monotonic() - started, 2), "idle_ms": waited[0] if waited else None, **row}) + "\n")
                lines.flush()
                totals[arm][first.label(row)] += 1
    for arm, counted in sorted(totals.items()):
        print(arm, dict(counted), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
