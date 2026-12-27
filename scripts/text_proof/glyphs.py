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
    ["", 14, "serif", "\u65e5\u672c\u8a9e\u00df"],
]
LANGUAGES = "de-DE, de, en-US, en"

CELLS_JS = """(async () => {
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

# The canvas of the ab page (scripts/host_gate/ab/realm.js, draw), five times over, on a canvas and on an OffscreenCanvas.
TWO_ROWS_JS = """(async () => {
  await document.fonts.ready;
  const draw = g => {
    g.fillStyle = '#fff'; g.fillRect(0, 0, 160, 40); g.fillStyle = '#036'; g.font = '16px sans-serif'; g.fillText('Hamburgefonstiv 0123 ZZ', 4, 16);
    g.font = '14px serif'; g.fillText('\\u65e5\\u672c\\u8a9e Stra\\u00dfe', 4, 34);
  };
  const pack = d => { let s = ''; for (let i = 0; i < d.length; i += 4) s += String.fromCharCode(d[i], d[i + 1], d[i + 2]); return btoa(s); };
  const out = {};
  for (let n = 0; n < 5; n++) {
    const c = document.createElement('canvas'); c.width = 160; c.height = 40;
    const g = c.getContext('2d'); draw(g); out['canvas' + n] = pack(g.getImageData(0, 0, 160, 40).data); out['url' + n] = c.toDataURL();
    const o = new OffscreenCanvas(160, 40); const h = o.getContext('2d'); draw(h); out['offscreen' + n] = pack(h.getImageData(0, 0, 160, 40).data);
  }
  return out;
})()"""

# The strings first: the first text a fresh browser draws.
PROBE = "(async () => ({rows: await %s, cells: await %s}))()" % (TWO_ROWS_JS, CELLS_JS)


def png_length(url: str) -> int:
    """The bytes of a data: URL without the per-launch deBG chunk, the number the ab page's reading starts with."""
    data = base64.b64decode(url.split(",")[1])
    total, i = 8, 8
    while i + 12 <= len(data):
        size = int.from_bytes(data[i:i + 4], "big") + 12
        if data[i + 4:i + 8] != b"deBG":
            total += size
        i += size
    return total


def apart(a: bytes, b: bytes, width: int):
    px = [(i // 3 % width, i // 3 // width, abs(a[i] - b[i])) for i in range(len(a)) if a[i] != b[i]]
    where = {(x, y) for x, y, _d in px}
    if not where:
        return "0 px"
    xs, ys = [x for x, _y in where], [y for _x, y in where]
    return "%d px, max %d, x %d..%d y %d..%d" % (len(where), max(d for _x, _y, d in px), min(xs), max(xs), min(ys), max(ys))


def two_rows(ours: dict, retail: dict) -> None:
    for name in ("canvas", "offscreen"):
        for n in range(5):
            print("ROWS %s draw %d: ours vs retail %s" % (name, n, apart(cell(ours[name + str(n)]), cell(retail[name + str(n)]), 160)))
        for who, got in (("ours", ours), ("retail", retail)):
            print("ROWS %s %s draw 0 vs draw 4: %s" % (who, name, apart(cell(got[name + "0"]), cell(got[name + "4"]), 160)))
    for n in (0, 4):
        print("ROWS png bytes draw %d: ours %d retail %d" % (n, png_length(ours["url%d" % n]), png_length(retail["url%d" % n])))
    a, b = cell(ours["canvas0"]), cell(retail["canvas0"])
    for who, data in (("ours", a), ("retail", b)):
        for y in range(20, 40):
            print("ART %-6s y%02d %s" % (who, y, "".join(" " if data[3 * (160 * y + x)] > 250 else "%d" % ((255 - data[3 * (160 * y + x)]) * 9 // 255) for x in range(2, 104))))
    for y in range(20, 40):
        print("ART differ y%02d %s" % (y, "".join("#" if a[3 * (160 * y + x):3 * (160 * y + x) + 3] != b[3 * (160 * y + x):3 * (160 * y + x) + 3] else "." for x in range(2, 104))))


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
        # As the test of the ab realms reads it: a browser of ja-JP, a context of de-DE.
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(binary_path=os.environ["FF"], **dict(test.LAUNCH_REFERENCE, locale="ja-JP")) as browser:
            page = browser.new_context(locale="de-DE").new_page()
            page.goto(url, wait_until="load", timeout=60000)
            ours = page.evaluate(PROBE)
        (out / "ours.json").write_text(json.dumps(ours), encoding="utf-8")
        binary = os.environ["INVPW_RETAIL_FIREFOX"]
        stock.RETAIL_PREFS = dict(stock.RETAIL_PREFS, **{"intl.accept_languages": LANGUAGES})
        stock.stock_launch(binary, PROBE, url)
        retail = [stock.stock_launch(binary, PROBE, url) for _ in (1, 2)]
        (out / "retail.json").write_text(json.dumps(retail[0]), encoding="utf-8")
        print("retail stable: %s" % (retail[0] == retail[1]), flush=True)
    finally:
        server.shutdown()
    two_rows(ours["rows"], retail[0]["rows"])
    report(ours["cells"], retail[0]["cells"])


if __name__ == "__main__":
    main()
