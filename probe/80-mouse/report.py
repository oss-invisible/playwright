"""One table of what a page read, per case and browser. `python -I report.py DIR` (retail.json, ours-*.json)."""
from __future__ import annotations

import collections
import json
import statistics
import sys
from pathlib import Path

TICK = 15.625


def q(values: list) -> str:
    if not values:
        return "-"
    if len(values) == 1:
        return "%.1f" % values[0]
    a, b, c = statistics.quantiles(values, n=4, method="inclusive")
    return "%.1f (%.1f-%.1f)" % (b, a, c)


def off_grid(stamps: list) -> float:
    """The largest distance of a stamp from a 15.625 ms grid whose phase fits them best."""
    best = None
    for k in range(0, 1563, 5):
        phase = k / 100.0
        worst = max(min((s - phase) % TICK, TICK - (s - phase) % TICK) for s in stamps)
        best = worst if best is None else min(best, worst)
    return best


def row(name: str, case: str, seg: dict) -> str:
    events = seg["events"]
    moves = [e for e in events if e["type"] == "pointermove"]
    raw = [e for e in events if e["type"] == "pointerrawupdate"]
    mouse = [e for e in events if e["type"] == "mousemove"]
    per_frame = collections.Counter(e["frame"] for e in moves)
    lengths = [len(e.get("c", [])) for e in moves]
    lat_move = [e["now"] - e["p"][0] for e in moves]
    lat_raw = [e["now"] - e["p"][0] for e in raw]
    ticks = seg.get("ticks") or []
    frame_ms = [b - a for a, b in zip(ticks, ticks[1:])]
    stamps = [pt[0] for e in moves for pt in e.get("c", [])]
    return "| %s | %s | %d | %d | %d | %d | %s | %d | %s | %s | %s | %s |" % (
        name, case, len(moves), len(mouse), len(raw), max(per_frame.values(), default=0), q(lengths), max(lengths, default=0),
        q(lat_move), q(lat_raw), "%.1f" % statistics.median(frame_ms) if frame_ms else "-",
        "%.2f" % off_grid(stamps) if stamps else "-")


def main() -> None:
    root = Path(sys.argv[1])
    print("| browser | case | pointermove | mousemove | rawupdate | max pointermove/frame | coalesced length med (q25-q75) | max | "
          "now-timeStamp pointermove ms | now-timeStamp rawupdate ms | frame ms | off the 15.625 grid ms |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for path in sorted(root.rglob("retail.json")):
        for case, seg in json.loads(path.read_text(encoding="utf-8")).items():
            print(row("retail", case, seg))
    for path in sorted(root.rglob("ours-events.json")):
        for hand, cases in json.loads(path.read_text(encoding="utf-8")).items():
            for case, seg in cases.items():
                print(row("ours " + hand, case, seg))
    for path in sorted(root.rglob("ours-times.json")):
        print()
        print("Times of one command of the client, ms: median (q25-q75), max")
        print()
        for key, value in json.loads(path.read_text(encoding="utf-8")).items():
            if isinstance(value, dict):
                extra = " mousemove of one command: %d" % value["mousemove_of_one_command"] if "mousemove_of_one_command" in value else ""
                print("- %s: %s (%s-%s), max %s, n=%d%s" % (key, value["median"], value["q25"], value["q75"], value["max"], value["n"], extra))
            else:
                print("- %s: %r" % (key, value))


if __name__ == "__main__":
    main()
