"""The same page and the same movement with invisible-playwright's page.mouse.

    python run_ours.py --firefox firefox.exe --dpr 1.25 --out out
"""
from __future__ import annotations

import argparse
import json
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

    def humanised(page, ready, pump):
        readies["humanised"] = ready
        park = lambda: page.mouse.move(*common.START)
        for i in range(5):
            target = (common.END[0] - 30 * i, common.END[1] - 20 * i)
            segments.append(rec.run(f"humanised_{i}", park, lambda: page.mouse.move(*target), pump))

    def plain(page, ready, pump):
        readies["plain"] = ready
        dpr = ready["dpr"]
        park = lambda: page.mouse.move(*common.START)
        for rate in common.RATES:
            # the same physical pixels the device walks, in CSS px
            points = common.minimum_jerk(rate, common.START, common.END)
            css, at = [], None
            for x, y in points:
                p = (round(x * dpr) / dpr, round(y * dpr) / dpr)
                if p != at:
                    css.append(p)
                    at = p
            segments.append(rec.run(f"steps_{rate}", park,
                                    lambda: page.mouse.move(*common.END, steps=len(css)), pump))

            def replay():
                period = 1.0 / rate
                start = time.perf_counter() + 0.005
                sent = []
                for i, p in enumerate(css):
                    while time.perf_counter() < start + i * period:
                        pass
                    sent.append((time.perf_counter() * 1000, *p))
                    page.mouse.move(*p)
                return sent

            segments.append(rec.run(f"replay_{rate}", park, replay, pump))

        def dup():
            x, y = common.START
            for p in [(x + 10, y), (x + 10, y), (x + 10, y), (x + 20, y), (x + 20, y), (x + 30, y), (x + 20, y), (x + 30, y)]:
                page.mouse.move(*p)
                time.sleep(0.008)

        segments.append(rec.run("dup", park, dup, pump))

        def drag():
            page.mouse.down()
            page.mouse.move(*common.END, steps=300)
            page.mouse.up()

        segments.append(rec.run("drag", park, drag, pump))

    session(args, rec, True, humanised)
    session(args, rec, False, plain)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "ours.json").write_text(json.dumps({"ready": readies, "segments": segments}), encoding="utf-8")
    if not all(s["events"] for s in segments):
        raise SystemExit("blocked: a segment recorded no event")


if __name__ == "__main__":
    main()
