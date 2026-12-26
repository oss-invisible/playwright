"""The drawings of the text matrix: what a page draws with canvas 2D (and SVG drawn into a canvas, and a worker's OffscreenCanvas) and what it measures.

One list of plain data, read by capture.py (which puts it in the page) and by compare.py (which names the differences). Sizes, positions and texts are decided
here, never from what a browser measures, so two readings of one drawing are the same pixels to compare, byte for byte.

    python scripts/text_matrix/matrix.py        # the groups and their counts
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from _font_families import FAMILIES  # noqa: E402

LATIN = "Hamburgefonstiv 0123"
LATIN_BIG = "Hamburg 01"
JAPANESE = "いろはにほへと漢字"
SCRIPTS = {
    "cyrillic": ("Съешь ещё этих булок", ["Arial", "Times New Roman", "sans-serif"]),
    "greek": ("Ξεσκεπάζω την ψυχή", ["Arial", "sans-serif"]),
    "japanese": (JAPANESE, ["Yu Gothic", "MS Gothic", "sans-serif"]),
    "chinese-simplified": ("汉字书写中文测试", ["Microsoft YaHei", "SimSun", "sans-serif"]),
    "chinese-traditional": ("漢字書寫中文測試", ["Microsoft JhengHei", "sans-serif"]),
    "korean": ("한국어 조선글 다람쥐", ["Malgun Gothic", "sans-serif"]),
    "arabic": ("مرحبا بالعالم", ["Arial", "Segoe UI", "sans-serif"]),
}
EMOJI = "\U0001F600\U0001F6CD\U0001F44D\U0001F3FD❤️"
MATH = "∑∫√∞≠"
#: the families whose face is made for a script: their own characters are drawn too, after a Latin prefix
OWN_SCRIPT = {
    "Ebrima": "ߒߞߏ ⵜⵉ", "Gadugi": "ᏣᎳᎩ", "Javanese Text": "ꦗꦮ", "Leelawadee UI": "สวัสดี ສະບາຍ", "Leelawadee UI Semilight": "สวัสดี", "MS Gothic": "漢字ひら",
    "MS PGothic": "漢字ひら", "MS UI Gothic": "漢字ひら", "MV Boli": "ދިވެހި", "Malgun Gothic": "한국어", "Malgun Gothic Semilight": "한국어",
    "Microsoft Himalaya": "བོད་ཡིག", "Microsoft JhengHei": "漢字", "Microsoft JhengHei Light": "漢字", "Microsoft JhengHei UI": "漢字", "Microsoft JhengHei UI Light": "漢字",
    "Microsoft New Tai Lue": "ᦎᦷᦑ", "Microsoft PhagsPa": "ꡏꡡꡃ", "Microsoft Tai Le": "ᥖᥭᥰ", "Microsoft YaHei": "汉字", "Microsoft YaHei Light": "汉字",
    "Microsoft YaHei UI": "汉字", "Microsoft YaHei UI Light": "汉字", "Microsoft Yi Baiti": "ꆈꌠꉙ", "MingLiU-ExtB": "\U00020000\U00020140",
    "MingLiU_HKSCS-ExtB": "\U00020000\U00020140", "MingLiU_MSCS-ExtB": "\U00020000\U00020140", "Mongolian Baiti": "ᠮᠣᠩᠭᠣᠯ", "Myanmar Text": "မင်္ဂလာ",
    "NSimSun": "汉字", "Nirmala Text": "नमस्ते தமிழ்", "Nirmala Text Semilight": "नमस्ते", "Nirmala UI": "नमस्ते বাংলা தமிழ்", "Nirmala UI Semilight": "नमस्ते",
    "PMingLiU-ExtB": "\U00020000\U00020140", "Segoe UI Emoji": EMOJI, "Segoe UI Historic": "\U00010330\U00010331 \U00013000", "Segoe UI Symbol": "☀☂★♠",
    "SimSun": "汉字", "SimSun-ExtB": "\U00020000\U00020140", "SimSun-ExtG": "\U00030000\U00030100", "Sylfaen": "ქართული Հայ", "Twemoji Mozilla": EMOJI,
    "Yu Gothic": "漢字ひら", "Yu Gothic Light": "漢字ひら", "Yu Gothic Medium": "漢字ひら", "Yu Gothic UI": "漢字ひら", "Yu Gothic UI Light": "漢字ひら",
    "Yu Gothic UI Semibold": "漢字ひら", "Yu Gothic UI Semilight": "漢字ひら",
}
GENERIC = {"sans-serif", "serif", "monospace"}
#: the families with one face of weight 400: a page asking them at 700 gets the bold the font library makes
ONE_FACE = ["Impact", "Lucida Console", "Lucida Sans Unicode", "Sylfaen", "MV Boli", "Gabriola"]
#: families without an italic face: the slant is made by the font library
NO_ITALIC = ["Tahoma", "Impact", "Lucida Console", "Sylfaen", "Gabriola", "MS Gothic"]
STYLES = {"regular": "", "bold": "bold ", "italic": "italic ", "bold-italic": "italic bold "}
METRICS_TEXTS = ["mmmmwwwwlli01 AVATo.fi", "Hg"]
BLEND = {"red": {"fill": "#d22"}, "alpha": {"fill": "rgba(0,0,0,.45)"}, "global": {"fill": "#226", "globalAlpha": 0.6},
         "overcolour": {"fill": "rgba(200,30,30,.7)", "under": "#9cf"}}


def css_family(name: str) -> str:
    return name if name in GENERIC else '"%s"' % name


def font(family: str, px: float, style: str = "") -> str:
    return "%s%spx %s" % (style, px, css_family(family))


def box(text: str, px: int) -> tuple:
    return min(2400, int(px * max(len(text), 1) * 1.15) + 24), int(px * 2.2) + 8


def drawing(name: str, group: str, family: str, px: int, text: str, style: str = "", bg: str = "t", dx: float = 0.0, dy: float = 0.0, kind: str = "canvas", **ops) -> dict:
    w, h = box(text, px)
    return dict(id="%s.%s" % (group, name), group=group, kind=kind, family=family, px=px, font=font(family, px, style), text=text,
                w=ops.pop("w", w), h=ops.pop("h", h), x=ops.pop("x", 4) + dx, y=ops.pop("y", int(px * 1.5) + 2) + dy, bg=bg, ops=ops)


def drawings() -> list:
    out = []
    add = out.append
    for f in ["Arial", "Times New Roman", "Segoe UI", "Calibri", "Consolas", "Verdana", "Georgia", "Courier New"]:
        for px in (9, 11, 13, 16, 24, 48, 96):
            add(drawing("%s.%d" % (f, px), "base", f, px, LATIN if px < 48 else LATIN_BIG))
    for f in FAMILIES:
        text = "Ag1 " + OWN_SCRIPT[f] if f in OWN_SCRIPT else LATIN
        add(drawing(f, "family", f, 16, text))
    for f in ["Arial", "Times New Roman", "Segoe UI", "Calibri"]:
        for style in ("bold", "italic", "bold-italic"):
            for px in (11, 16, 48):
                add(drawing("%s.%s.%d" % (f, style, px), "style", f, px, LATIN if px < 48 else LATIN_BIG, STYLES[style]))
    for f in ONE_FACE:
        for px in (12, 24, 48):
            add(drawing("%s.bold.%d" % (f, px), "synthetic", f, px, LATIN_BIG, "bold "))
    for f in NO_ITALIC:
        for px in (12, 24):
            add(drawing("%s.italic.%d" % (f, px), "synthetic", f, px, LATIN_BIG, "italic "))
    for f in ("Impact", "Sylfaen"):
        add(drawing("%s.bold-italic.16" % f, "synthetic", f, 16, LATIN_BIG, "italic bold "))
    for script, (text, families) in SCRIPTS.items():
        for f in families:
            for px in (12, 32):
                add(drawing("%s.%s.%d" % (script, f, px), "script", f, px, text))
    for f in ("Segoe UI Emoji", "sans-serif"):
        for px in (12, 16, 32):
            add(drawing("emoji.%s.%d" % (f, px), "script", f, px, EMOJI))
    for f in ["Arial", "Times New Roman", "Segoe UI"]:
        for px in (12, 16):
            for bg in ("t", "f", "o"):
                for dx in (0.0, 0.25, 0.5):
                    add(drawing("%s.%d.%s.x%s" % (f, px, bg, dx), "place", f, px, LATIN, bg=bg, dx=dx))
    for px in (12, 16):
        add(drawing("Arial.%d.t.y0.5" % px, "place", "Arial", px, LATIN, dy=0.5))
    # F367: the leaves of the host gate's page that ours does not read as retail, drawn the way that page draws them.
    for f in ("Arial", "sans-serif"):
        for text, sizes in (("0123456789", (7, 10, 11, 12, 16)), ("Hamburgefonstiv", (8, 9, 12, 16))):
            for px in sizes:
                add(drawing("%s.%d.%s" % (f, px, text[:3]), "f367", f, px, text, w=int(px * 16) + 24, h=px * 2 + 4, y=px + 2))
    for f in ("Times New Roman", "serif"):
        for px in (8, 11):
            add(drawing("%s.%d.word" % (f, px), "f367", f, px, "Hamburgefonstiv", w=int(px * 16) + 24, h=px * 2 + 4, y=px + 2))
    for f in ("monospace", "sans-serif", "serif"):
        add(drawing("math.%s" % f, "f367", f, 16, MATH, w=120, h=36, y=18))
    for f, px in (("Arial", 8), ("Arial", 16), ("Times New Roman", 8)):
        for mode, ops in BLEND.items():
            add(drawing("blend.%s.%d.%s" % (f, px, mode), "f367", f, px, "Hamburgefonstiv 0123", w=200, h=40, y=26, **ops))
    # single glyphs of those words, each at the pen position it has in the word (the prefix's advance, measured by the page itself)
    for f, px, word in (("Arial", 12, "0123456789"), ("Arial", 12, "Hamburgefonstiv"), ("Arial", 16, "0123456789"), ("Arial", 16, "Hamburgefonstiv"),
                        ("Times New Roman", 8, "Hamburgefonstiv")):
        for i, ch in enumerate(word):
            add(drawing("%s.%d.%s.%02d" % (f, px, word[:3], i), "glyph", f, px, ch, w=int(px * 16) + 24, h=px * 2 + 4, y=px + 2, prefix=word[:i]))
    for f in ["Arial", "Segoe UI", "Times New Roman", "serif"]:
        for style, attr in (("plain", ""), ("underline", 'text-decoration="underline"'), ("linethrough", 'text-decoration="line-through"'),
                            ("overline", 'text-decoration="overline"'), ("bold", 'font-weight="bold"'), ("italic", 'font-style="italic"')):
            add(drawing("%s.%s" % (f, style), "svg", f, 18, "Hamburgefonstiv", kind="svg", w=240, h=40, x=4, y=26, attr=attr))
    add(drawing("emoji", "svg", "Segoe UI Emoji", 18, EMOJI, kind="svg", w=160, h=40, y=26))
    add(drawing("japanese", "svg", "Yu Gothic", 18, JAPANESE, kind="svg", w=240, h=40, y=26))
    for f in ["Arial", "Segoe UI", "Times New Roman", "Consolas"]:
        for px in (12, 16):
            add(drawing("%s.%d" % (f, px), "worker", f, px, LATIN, kind="worker"))
    add(drawing("yahei", "worker", "Microsoft YaHei", 16, "汉字书写中文测试", kind="worker"))
    add(drawing("emoji", "worker", "Segoe UI Emoji", 16, EMOJI, kind="worker"))
    add(drawing("impact-bold", "worker", "Impact", 24, LATIN_BIG, "bold ", kind="worker"))
    add(drawing("stroke.16", "paths", "Arial", 16, LATIN, stroke=1))
    add(drawing("stroke.48", "paths", "Arial", 48, LATIN_BIG, stroke=1))
    add(drawing("gradient.48", "paths", "Arial", 48, LATIN_BIG, gradient=True))
    add(drawing("shadow.24", "paths", "Arial", 24, LATIN_BIG, shadow=3))
    add(drawing("large.200", "paths", "Arial", 200, "Hg1"))
    add(drawing("large.320", "paths", "Arial", 320, "Hg1"))
    add(drawing("rotate.16", "paths", "Arial", 16, LATIN, rotate=10, h=120, y=20))
    add(drawing("scale.16", "paths", "Arial", 16, LATIN, scale=1.5, w=420, h=60, y=20))
    add(drawing("geometric.16", "paths", "Arial", 16, LATIN, textRendering="geometricPrecision"))
    add(drawing("geometric.48", "paths", "Arial", 48, LATIN_BIG, textRendering="geometricPrecision"))
    add(drawing("spacing.16", "paths", "Arial", 16, LATIN, letterSpacing="1px", w=460))
    add(drawing("kerning-none.32", "paths", "Arial", 32, "AVATo. fi", fontKerning="none"))
    add(drawing("kerning-normal.32", "paths", "Arial", 32, "AVATo. fi", fontKerning="normal"))
    # Shapes, no text: they say whether two launches drew the canvas on the same rasteriser (Skia on the CPU or WebGL on the GPU).
    for name, side in (("shapes.256", 256), ("shapes.130", 130), ("shapes.100", 100)):
        add(drawing(name, "control", "Arial", 16, "x", w=side, h=side, shape=True))
    ids = [d["id"] for d in out]
    assert len(ids) == len(set(ids)), "two drawings have one id: %s" % sorted({i for i in ids if ids.count(i) > 1})
    return out


def metrics_only() -> list:
    """Every family of the Windows set in its four styles, measured and not drawn (F358: the bold of a family without one is made by the font library)."""
    return [dict(id="metrics.%s.%s" % (f, style), group="metrics", kind="metrics", family=f, px=40, font=font(f, 40, css), texts=METRICS_TEXTS)
            for f in FAMILIES for style, css in STYLES.items()]


if __name__ == "__main__":
    import collections

    groups = collections.Counter(d["group"] for d in drawings() + metrics_only())
    for name, n in sorted(groups.items()):
        print("%-10s %4d" % (name, n))
    print("drawings %d, measured only %d" % (len(drawings()), len(metrics_only())))
