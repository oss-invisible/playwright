"""The tables of the text matrix from the downloaded artifacts of text-matrix.yml.

    python scripts/text_matrix/compare.py <folder of the artifacts> [--reference windows-2025] [--json out.json]

Each artifact is a sub-folder with ``<label>.json.gz`` (what the page posted) and ``meta-<label>.json``. Three questions: does retail read the same bytes
launch after launch, and on the three runners; does the product read the same bytes with two seeds; where does the product differ from the retail of the
reference runner, and how (metrics, pixels, a shift of one pixel, only coverage values).
"""
from __future__ import annotations

import argparse
import base64
import collections
import gzip
import json
import re
import sys
import zlib
from pathlib import Path

TM = ["width", "actualBoundingBoxLeft", "actualBoundingBoxRight", "actualBoundingBoxAscent", "actualBoundingBoxDescent", "fontBoundingBoxAscent",
      "fontBoundingBoxDescent", "emHeightAscent", "emHeightDescent", "hangingBaseline", "alphabeticBaseline", "ideographicBaseline"]


def load(root: Path) -> dict:
    """(who, runner, scale, repeat) -> {id: item}; `who` retail or ours, `repeat` the launch or the seed."""
    out = {}
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        m = re.fullmatch(r"text-(retail|ours)-(.+?)(?:-(\d))?", folder.name)
        if not m:
            continue
        who, runner, run = m.group(1), m.group(2), m.group(3)
        for path in sorted(folder.glob("*.json.gz")):
            meta = json.loads((folder / ("meta-%s.json" % path.name[: -len(".json.gz")])).read_text(encoding="utf-8"))
            with gzip.open(path, "rt", encoding="utf-8") as f:
                read = json.load(f)
            repeat = "r%s.l%s" % (run, meta["launch"]) if who == "retail" else "seed%s" % meta["seed"]
            out[(who, runner, meta["scale"], repeat)] = read["items"]
    return out


def pixels(item: dict) -> bytes:
    return zlib.decompress(base64.b64decode(item["z"]), -15)


def metric_diffs(a: dict, b: dict) -> list:
    """(field, a, b) of the measureText fields that differ; a metrics-only item holds one row per text."""
    ra, rb = a.get("m"), b.get("m")
    if ra is None or rb is None:
        return []
    if ra and isinstance(ra[0], list):
        return [("%d.%s" % (i, TM[j]), x[j], y[j]) for i, (x, y) in enumerate(zip(ra, rb)) for j in range(len(TM)) if x[j] != y[j]]
    return [(TM[j], ra[j], rb[j]) for j in range(len(TM)) if ra[j] != rb[j]]


def shifted_equal(a: bytes, b: bytes, w: int, h: int) -> tuple:
    """(dx, dy, differing pixels) of the best move of b by at most one pixel."""
    best = None
    pa = memoryview(a).cast("I")
    pb = memoryview(b).cast("I")
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            n = 0
            for y in range(max(0, dy), min(h, h + dy)):
                row_a, row_b = y * w, (y - dy) * w
                for x in range(max(0, dx), min(w, w + dx)):
                    if pa[row_a + x] != pb[row_b + x - dx]:
                        n += 1
            if best is None or n < best[2]:
                best = (dx, dy, n)
    return best


def pixel_diff(a: dict, b: dict) -> dict:
    """Empty when the two drawings are the same bytes."""
    if "z" not in a or "z" not in b:
        return {}
    pa, pb = pixels(a), pixels(b)
    if pa == pb:
        return {}
    w, h = a["w"], a["h"]
    va, vb = memoryview(pa).cast("I"), memoryview(pb).cast("I")
    where = [i for i in range(w * h) if va[i] != vb[i]]
    delta = max(abs(pa[4 * i + c] - pb[4 * i + c]) for i in where for c in range(4))
    ink_a = sum(1 for i in range(w * h) if va[i])
    edge = sum(1 for i in where if 0 < pa[4 * i + 3] < 255)
    colour = any(pa[4 * i] != pa[4 * i + 1] or pa[4 * i + 1] != pa[4 * i + 2] for i in where)
    values_a = set(pa[3::4])
    out = {"pixels": len(where), "ink": ink_a, "max": delta, "edge_of_reference": edge, "coloured": colour,
           "new_alpha_values": len(set(pb[3::4]) - values_a), "bbox": [min(i % w for i in where), min(i // w for i in where), max(i % w for i in where), max(i // w for i in where)]}
    if len(where) > 20 and w * h <= 200_000:
        dx, dy, n = shifted_equal(pa, pb, w, h)
        if (dx, dy) != (0, 0) and n < len(where) / 5:
            out["moved"] = [dx, dy, n]
    return out


def kind_of(d: dict, metrics: list) -> str:
    if not d:
        return "metrics only" if metrics else "same"
    if "moved" in d:
        return "moved"
    share = d["pixels"] / max(d["ink"], 1)
    if d["pixels"] <= 4:
        return "few pixels"
    if d["max"] <= 16:
        return "small values"
    if share > 0.3:
        return "mask"
    return "edges"


def differ(a: dict, b: dict) -> dict:
    """id -> what differs between two readings."""
    out = {}
    for name in sorted(set(a) | set(b)):
        x, y = a.get(name), b.get(name)
        if x is None or y is None or "err" in x or "err" in y:
            if x != y:
                out[name] = {"error": [None if v is None else v.get("err", "read") for v in (x, y)]}
            continue
        metrics, drawing = metric_diffs(x, y), pixel_diff(x, y)
        if metrics or drawing:
            out[name] = {"metrics": metrics, "pixels": drawing, "kind": kind_of(drawing, metrics)}
    return out


def summary(title: str, diff: dict, total: int) -> None:
    by_group = collections.defaultdict(collections.Counter)
    for name, d in diff.items():
        by_group[name.split(".")[0]][d.get("kind", "error")] += 1
    print("\n== %s: %d of %d differ" % (title, len(diff), total))
    for group, kinds in sorted(by_group.items()):
        print("   %-10s %s" % (group, ", ".join("%s %d" % kv for kv in kinds.most_common())))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--reference", default="windows-2025")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--names", action="store_true", help="print the ids that differ too")
    args = parser.parse_args()
    reads = load(args.root)
    if not reads:
        sys.exit("no readings under %s" % args.root)
    result = {}

    def report(title, a, b):
        d = differ(a, b)
        summary(title, d, len(set(a) | set(b)))
        if args.names and d:
            for name, v in sorted(d.items()):
                print("     %s %s %s" % (name, v.get("kind", "error"), v.get("pixels", v.get("error"))))
        result[title] = d

    scales = sorted({k[2] for k in reads})
    runners = sorted({k[1] for k in reads if k[0] == "retail"})
    for scale in scales:
        for runner in runners:
            keys = sorted(k for k in reads if k[:3] == ("retail", runner, scale))
            for other in keys[1:]:
                report("retail %s s%s %s vs %s" % (runner, scale, keys[0][3], other[3]), reads[keys[0]], reads[other])
        first = {r: reads[sorted(k for k in reads if k[:3] == ("retail", r, scale))[0]] for r in runners}
        for runner in runners:
            if runner != args.reference:
                report("retail s%s %s vs %s" % (scale, args.reference, runner), first[args.reference], first[runner])
        for runner in sorted({k[1] for k in reads if k[0] == "ours"}):
            keys = sorted(k for k in reads if k[:3] == ("ours", runner, scale))
            if not keys:
                continue
            for other in keys[1:]:
                report("ours %s s%s %s vs %s" % (runner, scale, keys[0][3], other[3]), reads[keys[0]], reads[other])
            report("ours %s s%s vs retail %s" % (runner, scale, args.reference), first[args.reference], reads[keys[0]])
    if args.json:
        args.json.write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main()
