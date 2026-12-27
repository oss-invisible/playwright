"""Where the 2D text of the candidate differs from retail: one glyph a canvas, at four horizontal quarter pixels, ours and retail on the same runner.

    python scripts/text_proof/glyphs.py <cand-wrapper> <out directory>

Each cell is black text on white, so a differing pixel is a differing coverage. The launchers are those of page_bytes.py.
"""
from __future__ import annotations

import base64
import collections
import json
import os
import sys
from pathlib import Path

SIDE = 56
SETS = [
    ["", 10.5, "Arial", "0123456789v"], ["", 12, "Arial", "0123456789v"], ["", 15, "Arial", "0123456789v"],
    ["", 16.5, "Arial", "0123456789v"], ["", 18, "Arial", "0123456789v"], ["", 24, "Arial", "0123456789v"],
    ["", 12, "serif", "0123456789vHamburgefonstiv"], ["", 16.5, "serif", "0123456789vHamburgefonstiv"],
    ["italic ", 34, "serif", "Hamburgefonstiv"], ["italic ", 24, "serif", "Hamburgefonstiv"], ["italic ", 34, "Arial", "Hamburgefonstiv"],
    ["", 34, "serif", "Hamburgefonstiv"], ["", 24, "serif", "\u2211\u222b\u221a\u2264\u2260\u221e\u2202\u2206"],
]

PROBE = """(async () => {
  const SIDE = %d, out = {};
  await document.fonts.ready;
  for (const [style, px, family, glyphs] of %s) {
    for (const ch of [...new Set([...glyphs])]) {
      for (let k = 0; k < 4; k++) {
        const c = document.createElement("canvas"); c.width = SIDE; c.height = SIDE;
        const g = c.getContext("2d");
        g.fillStyle = "#fff"; g.fillRect(0, 0, SIDE, SIDE);
        g.fillStyle = "#000"; g.font = style + px + "px " + family; g.fillText(ch, 8 + k / 4, 40);
        const d = g.getImageData(0, 0, SIDE, SIDE).data;
        let s = ""; for (let i = 0; i < SIDE * SIDE; i++) s += String.fromCharCode(d[4 * i], d[4 * i + 1], d[4 * i + 2]);
        out[style + px + "|" + family + "|" + ch + "|" + k] = btoa(s);
      }
    }
  }
  return out;
})()""" % (SIDE, json.dumps(SETS))


def cell(value: str) -> bytes:
    return base64.b64decode(value)


def report(ours: dict, retail: dict) -> None:
    differing = []
    for key in sorted(retail):
        a, b = cell(ours[key]), cell(retail[key])
        if a != b:
            px = [(i // 3 % SIDE, i // 3 // SIDE, i % 3, a[i], b[i]) for i in range(len(a)) if a[i] != b[i]]
            differing.append((key, px))
    print("CELLS %d of %d differ" % (len(differing), len(retail)), flush=True)
    by_set, by_offset = collections.Counter(), collections.Counter()
    totals = collections.Counter(k.rsplit("|", 2)[0] for k in retail)
    for key, _ in differing:
        by_set[key.rsplit("|", 2)[0]] += 1
        by_offset[key.rsplit("|", 1)[1]] += 1
    for name in sorted(totals):
        print("SET %-22s %3d of %3d cells" % (name, by_set[name], totals[name]), flush=True)
    print("OFFSET quarter pixel -> differing cells: %s" % dict(sorted(by_offset.items())), flush=True)
    for key, px in differing[:40]:
        where = sorted({(x, y) for x, y, _c, _a, _b in px})
        print("DIFF %-28s %2d px: %s" % (key.encode("ascii", "backslashreplace").decode(), len(where),
                                        "; ".join("(%d,%d) c%d ours %d retail %d" % p for p in px[:6])), flush=True)


def main() -> None:
    wrapper, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(wrapper / "tests"))
    import _page_bytes_stock as stock
    import test_software_compositing_is_declared_e2e as test

    server, url = test._a_page_server("<!doctype html><meta charset=utf-8><title>probe</title><body></body>")
    try:
        ours = stock.ours_launch(os.environ["FF"], PROBE, url, test.LAUNCH_REFERENCE)
        (out / "ours.json").write_text(json.dumps(ours), encoding="utf-8")
        binary = os.environ["INVPW_RETAIL_FIREFOX"]
        stock.stock_launch(binary, PROBE, url)
        retail = [stock.stock_launch(binary, PROBE, url) for _ in (1, 2)]
        (out / "retail.json").write_text(json.dumps(retail[0]), encoding="utf-8")
        print("retail stable: %s" % (retail[0] == retail[1]), flush=True)
    finally:
        server.shutdown()
    report(ours, retail[0])


if __name__ == "__main__":
    main()
