"""The same pages and the same targets with invisible-playwright, and what one command of the client costs.

    python run_ours.py --firefox firefox --out out --what events|times

`hand` is the hand of the client as it is; `hand8` is the same hand reporting every 8 ms, as a mouse of 125 Hz does
(the core's persona is patched in this process: the pointer of the client lives in this process).
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import statistics
import time
from pathlib import Path

import common
from invisible_core.juggler import _behaviour
from invisible_playwright import InvisiblePlaywright


def launch(args, humanize: bool):
    return InvisiblePlaywright(seed=42, binary_path=args.firefox, headless=True, humanize=humanize,
                               locale="en-US", timezone="America/New_York")


def hand_case(args, rec, case: str) -> dict:
    with launch(args, True) as browser:
        page = browser.new_page()
        pump = lambda s: page.wait_for_timeout(s * 1000)
        rec.ready = None
        page.goto(rec.url(case))
        rec.wait_ready(pump=pump)
        if case == "frame-of-another-site":
            document = page.frames[1]
        else:
            document = page.main_frame
        if case == "pointer-lock":
            page.mouse.click(500, 60)
            end = time.time() + 20
            while not page.evaluate("document.pointerLockElement === document.body"):
                if time.time() > end:
                    raise SystemExit("blocked: no pointer lock")
                pump(0.1)
        page.mouse.move(*common.REST)

        def walk():
            for target in common.TARGETS:
                page.mouse.move(*target)

        return rec.segment(walk, pump=pump)


def events(args, rec) -> dict:
    original = _behaviour.PointerPersona.from_seed.__func__
    print("persona sample_ms", _behaviour.PointerPersona.from_seed(42).sample_ms, flush=True)
    out = {"hand": {c: hand_case(args, rec, c) for c in common.CASES}}
    _behaviour.PointerPersona.from_seed = classmethod(lambda cls, seed: dataclasses.replace(original(cls, seed), sample_ms=8.0))
    out["hand8"] = {c: hand_case(args, rec, c) for c in common.CASES}
    return out


def stats(values: list) -> dict:
    q = statistics.quantiles(values, n=4, method="inclusive")
    return {"n": len(values), "median": round(q[1], 1), "q25": round(q[0], 1), "q75": round(q[2], 1), "max": round(max(values), 1)}


def timed(action, n: int) -> dict:
    out = []
    for i in range(n):
        t = time.perf_counter()
        action(i)
        out.append((time.perf_counter() - t) * 1000)
    return stats(out)


def times(args, rec) -> dict:
    out: dict = {}
    spots = [(200, 200), (700, 400)]
    with launch(args, False) as browser:
        page = browser.new_page()
        page.goto("http://127.0.0.1:%d/times" % rec.port)
        page.mouse.move(*spots[0])
        out["move"] = timed(lambda i: page.mouse.move(*spots[(i + 1) % 2]), 40)
        out["click"] = timed(lambda i: page.mouse.click(*spots[(i + 1) % 2]), 20)
        for steps, n in ((10, 7), (50, 5), (200, 3)):
            out["steps=%d" % steps] = timed(lambda i: page.mouse.move(*spots[(i + 1) % 2], steps=steps), n)
            page.evaluate("window.moves = 0")
            page.mouse.move(*spots[(n + 1) % 2], steps=steps)
            out["steps=%d" % steps]["mousemove_of_one_command"] = page.evaluate("window.moves")

        def drag(_i):
            page.mouse.move(*spots[0])
            page.mouse.down()
            page.mouse.move(*spots[1], steps=10)
            page.mouse.up()

        out["drag_steps=10"] = timed(drag, 7)
        for steps in (1, 10):
            page.evaluate("getSelection().removeAllRanges()")
            page.mouse.move(52, 40)
            page.mouse.down()
            page.mouse.move(500, 40, steps=steps)
            page.mouse.up()
            out["selection_steps=%d" % steps] = page.evaluate("getSelection().toString()")
            page.evaluate("getSelection().removeAllRanges(); window.dnd = []")
            page.mouse.move(90, 340)
            page.mouse.down()
            page.mouse.move(500, 400, steps=steps)
            page.mouse.up()
            page.wait_for_timeout(500)
            out["drag_and_drop_steps=%d" % steps] = page.evaluate("window.dnd")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firefox", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--what", choices=("events", "times"), required=True)
    args = ap.parse_args()
    rec = common.Recorder()
    result = events(args, rec) if args.what == "events" else times(args, rec)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / ("ours-%s.json" % args.what)).write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main()
