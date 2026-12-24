"""The same page and the same movement with invisible-playwright's page.mouse.

    python run_ours.py --firefox firefox.exe --dpr 1.25 --out out
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import common
from invisible_playwright import InvisiblePlaywright


def session(args, rec, humanize: bool, body) -> None:
    pin = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": args.dpr}
    with InvisiblePlaywright(seed=args.seed, pin=pin, headless=False, humanize=humanize,
                             locale="en-US", timezone="America/New_York", binary_path=args.firefox) as browser:
        page = browser.new_page()
        rec.ready = None
        page.goto(rec.url)
        ready = rec.wait_ready(pump=lambda s: page.wait_for_timeout(s * 1000))
        print("ready", ready, flush=True)
        body(page, ready, lambda s: page.wait_for_timeout(s * 1000))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firefox", required=True)
    ap.add_argument("--dpr", type=float, required=True)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    rec = common.Recorder()
    segments, readies = [], {}

    def grid(page, ready, pump):
        readies["grid"] = ready
        rnd = random.Random(1)
        pause = lambda: time.sleep(rnd.uniform(0.004, 0.05))
        x, y = common.START

        def action():
            for _ in range(60):
                for step in (lambda: page.mouse.move(x + 1, y), page.mouse.down, page.mouse.up,
                             lambda: page.keyboard.down("a"), lambda: page.keyboard.up("a"),
                             lambda: page.mouse.wheel(0, 100)):
                    pause()
                    step()
                pause()
                page.mouse.move(x, y)
            return []

        segments.append(rec.run("grid", lambda: page.mouse.move(x, y), action, pump))

    session(args, rec, False, grid)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "ours.json").write_text(json.dumps({"ready": readies, "segments": segments}), encoding="utf-8")
    if not all(s["events"] for s in segments):
        raise SystemExit("blocked: a segment recorded no event")


if __name__ == "__main__":
    main()
