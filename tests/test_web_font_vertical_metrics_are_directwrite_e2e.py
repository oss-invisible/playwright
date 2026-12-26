"""The metrics of a web font are DirectWrite's, on every host: ``measureText``, the baselines, ``line-height: normal`` and the width of a text control.

A page that serves its own font chooses three sets of vertical metrics (hhea, sTypo, usWin) and reads back which one the browser used. Windows DirectWrite takes usWin, or the sTypo
trio when the font sets USE_TYPO_METRICS; FreeType's own ascender and descender are the hhea ones. The expectation is that rule written as a formula of the tables, measured on retail Firefox
with fonts whose sets all differ; it is the same on Windows and on Linux.
The overrides of a ``FontFace`` (``ascentOverride`` and its two siblings) replace those values, and a text input or textarea takes its width from the average and the widest advance.
"""
from __future__ import annotations

import base64
import math
from typing import Any, Dict

import pytest
from _synthetic_font import UPEM, build_font

pytestmark = pytest.mark.e2e

#        hhea (ascender, descender, gap)   sTypo (ascender, descender, gap)   usWin        USE_TYPO_METRICS
FONTS = {
    "win": ((700, -100, 30), (600, -300, 90), (900, 400), False),
    "typo": ((700, -100, 30), (600, -300, 90), (900, 400), True),
    "gap": ((900, -300, 0), (800, -200, 0), (700, 200), False),
    "absorbed": ((700, -200, 500), (800, -200, 0), (900, 250), False),
    "typogap": ((950, -350, 70), (750, -250, 333), (1100, 500), True),
    "negative": ((500, -100, 200), (500, -100, 0), (450, 100), False),
    "same": ((800, -200, 0), (800, -200, 0), (800, 200), False),
}
SIZES = (10.0, 13.333, 16.0, 37.0, 72.0)

READ = """async ([name, url, sizes, descriptors]) => {
  const face = new FontFace(name, "url(" + url + ")", descriptors || {});
  await face.load();
  document.fonts.add(face);
  return sizes.map(size => {
    const context = document.createElement("canvas").getContext("2d");
    context.font = size + "px " + name;
    const m = context.measureText("Xp");
    const box = document.createElement("div");
    box.style.cssText = "position:absolute;line-height:normal;font:" + size + "px " + name;
    box.innerHTML = '<span>Xp</span><img style="width:1px;height:1px">';
    document.body.appendChild(box);
    const top = box.getBoundingClientRect().top;
    const out = {ascent: m.fontBoundingBoxAscent, descent: m.fontBoundingBoxDescent, emAscent: m.emHeightAscent, emDescent: m.emHeightDescent,
                 ideographic: m.ideographicBaseline, lineBox: box.getBoundingClientRect().height, baseline: box.lastChild.getBoundingClientRect().bottom - top};
    box.remove();
    return out;
  });
}"""


@pytest.fixture(scope="module")
def page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4281, binary_path=firefox_binary, headless=True) as browser:
        yield browser.new_page()


def _round(value: float) -> int:
    return math.floor(value + 0.5)


def expected(size: float, em: float, hhea, typo, win, use_typo) -> Dict[str, float]:
    """``em`` is the em box the browser answers (ascent plus descent): the canvas keeps a fractional font size on its own grid, so 13.333 is answered as 13.383."""
    if use_typo:
        units = (typo[0], -typo[1], typo[2])
    else:
        units = (win[0], win[1], max(0, hhea[2] - (win[0] + win[1] - (hhea[0] - hhea[1]))))
    ascent, descent, gap = _round(units[0] * size / UPEM), _round(units[1] * size / UPEM), math.ceil(units[2] * size / UPEM)
    em_ascent = em * ascent / (ascent + descent)
    internal = max(ascent + descent - size, 0)
    line = size * 1.2 if not internal and not gap else size + internal + gap          # ReflowInput's normal line height
    return {"ascent": ascent, "descent": descent, "emAscent": em_ascent, "emDescent": em - em_ascent, "ideographic": -descent,
            "lineBox": line, "baseline": ascent + (line - ascent - descent) / 2}


def test_a_web_font_has_directwrites_vertical_metrics(page):
    wrong: Dict[str, Any] = {}
    for name, (hhea, typo, win, use_typo) in FONTS.items():
        url = "data:font/ttf;base64," + base64.b64encode(build_font(name, hhea=hhea, typo=typo, win=win, use_typo=use_typo)).decode()
        for size, got in zip(SIZES, page.evaluate(READ, ["v_" + name, url, list(SIZES)])):
            em = got["emAscent"] + got["emDescent"]
            want = expected(size, em, hhea, typo, win, use_typo)
            assert abs(em - size) < 0.1, "%s %s: the em box is %r" % (name, size, em)
            # Layout keeps lengths in sixtieths of a CSS pixel.
            off = {key: (got[key], want[key]) for key in want if abs(got[key] - want[key]) > (1 / 60 if key in ("lineBox", "baseline") else 1e-4)}
            if off:
                wrong["%s %s" % (name, size)] = off
    assert not wrong, "got, expected: %r" % wrong


#        extra glyphs ((codepoint, height), ...)   OS/2 version   sxHeight   sCapHeight
HEIGHTS = {
    "stated": (((0x78, 431), (0x48, 653)), 4, 500, 700),
    "old_table": (((0x78, 420), (0x48, 640)), 1, 0, 0),
    "zero": (((0x78, 420), (0x48, 640)), 4, 0, 0),
    "no_glyphs": ((), 4, 0, 0),
    "x_only": (((0x78, 420),), 1, 0, 0),
    "h_only": (((0x48, 640),), 1, 0, 0),
}

READ_UNITS = """async ([name, url, sizes]) => {
  const face = new FontFace(name, "url(" + url + ")");
  await face.load();
  document.fonts.add(face);
  return sizes.map(size => {
    const box = document.createElement("div");
    box.style.cssText = "position:absolute;font:" + size + "px " + name;
    box.innerHTML = '<div style="width:10ex"></div><div style="width:10cap"></div>';
    document.body.appendChild(box);
    const out = {ex: box.firstChild.getBoundingClientRect().width, cap: box.lastChild.getBoundingClientRect().width};
    box.remove();
    return out;
  });
}"""


def test_a_web_font_has_directwrites_x_height_and_cap_height(page):
    """``ex`` and ``cap``: the OS/2 field when stated, else the top of the ``x`` or ``H`` outline, else half the em and seven tenths of it."""
    wrong: Dict[str, Any] = {}
    for name, (glyphs, version, xh, caph) in HEIGHTS.items():
        data = build_font(name, hhea=(700, -300, 0), typo=(600, -400, 0), win=(1100, 500), use_typo=False, extra=glyphs, version=version, xh=xh, caph=caph)
        url = "data:font/ttf;base64," + base64.b64encode(data).decode()
        tops = dict(glyphs)
        units = {"ex": (xh if version >= 2 else 0) or tops.get(0x78) or UPEM // 2,
                 "cap": (caph if version >= 2 else 0) or tops.get(0x48) or UPEM * 7 // 10}
        for size, got in zip(SIZES, page.evaluate(READ_UNITS, ["h_" + name, url, list(SIZES)])):
            want = {key: 10 * size * value / UPEM for key, value in units.items()}
            # Layout rounds one unit to sixtieths of a CSS pixel before the ten.
            off = {key: (got[key], want[key]) for key in want if abs(got[key] - want[key]) > 10 / 60}
            if off:
                wrong["%s %s" % (name, size)] = off
    assert not wrong, "got, expected: %r" % wrong


OVERRIDE_SIZES = (16.0, 20.0, 37.0, 40.0, 72.0)
#            ascent, descent, line gap as fractions of the size; one box taller than the em, one shorter
OVERRIDES = {"tall": (1.5, 0.5, 0.25), "short": (0.5, 0.25, 0.125)}


def test_a_web_font_with_metric_overrides_answers_them(page):
    """``measureText`` and the line box take the overridden ascent, descent and line gap; the em box keeps the proportion of the font's own tables."""
    hhea, typo, win, use_typo = FONTS["win"]
    url = "data:font/ttf;base64," + base64.b64encode(build_font("over", hhea=hhea, typo=typo, win=win, use_typo=use_typo)).decode()
    wrong: Dict[str, Any] = {}
    for name, fractions in OVERRIDES.items():
        descriptors = dict(zip(("ascentOverride", "descentOverride", "lineGapOverride"), ("%g%%" % (100 * f) for f in fractions)))
        for size, got in zip(OVERRIDE_SIZES, page.evaluate(READ, ["o_" + name, url, list(OVERRIDE_SIZES), descriptors])):
            ascent, descent, gap = (f * size for f in fractions)
            own_ascent, own_descent = _round(win[0] * size / UPEM), _round(win[1] * size / UPEM)
            em_ascent = size * own_ascent / (own_ascent + own_descent)
            line = ascent + descent + gap      # 162 keeps a negative internal leading under an override
            want = {"ascent": ascent, "descent": descent, "emAscent": em_ascent, "emDescent": size - em_ascent, "ideographic": -descent,
                    "lineBox": line, "baseline": _round(ascent) + (line - _round(ascent) - _round(descent)) / 2}      # layout places the baseline with whole pixels
            off = {key: (got[key], want[key]) for key in want if abs(got[key] - want[key]) > (1 / 60 if key in ("lineBox", "baseline") else 1e-4)}
            if off:
                wrong["%s %s" % (name, size)] = off
    assert not wrong, "got, expected: %r" % wrong


#           xAvgCharWidth, hhea advanceWidthMax. In the edge fonts the widest advance passes the average by about one pixel,
#           where rounding it to a whole pixel changes whether a text control adds room for it.
ADVANCES = {"edge_up": (520, 572), "edge_down": (480, 528), "wide": (500, 2000)}
CONTROL_SIZES = (16, 20, 37, 40, 72)
COLUMNS = 20

READ_CONTROLS = """async ([name, url, sizes, columns]) => {
  const face = new FontFace(name, "url(" + url + ")");
  await face.load();
  document.fonts.add(face);
  return sizes.map(size => {
    const out = {};
    for (const [tag, attribute] of [["input", "size"], ["textarea", "cols"]]) {
      const control = document.createElement(tag);
      control.setAttribute(attribute, columns);
      control.style.cssText = "border:0;padding:0;overflow:hidden;font:" + size + "px " + name;
      document.body.appendChild(control);
      out[tag] = control.getBoundingClientRect().width;
      control.remove();
    }
    return out;
  });
}"""


def expected_width(size: int, average: int, widest: int) -> float:
    """nsTextControlFrame, in sixtieths of a CSS pixel: columns times the average advance, plus, when the widest one passes it by more than a pixel, the widest (at most
    twice the average) less 4px, rounded to a pixel."""
    char, most = (-(-units * size * 60 // UPEM) for units in (average, widest))
    padding = 0
    if most - char > 60:
        padding = (max(0, min(most, 2 * char) - 240) + 30) // 60 * 60
    return (COLUMNS * char + padding) / 60


def test_a_text_control_in_a_web_font_takes_its_width_from_directwrites_advances(page):
    hhea, typo, win, use_typo = FONTS["win"]
    wrong: Dict[str, Any] = {}
    for name, (average, widest) in ADVANCES.items():
        data = build_font(name, hhea=hhea, typo=typo, win=win, use_typo=use_typo, avg=average, widest=widest)
        url = "data:font/ttf;base64," + base64.b64encode(data).decode()
        for size, got in zip(CONTROL_SIZES, page.evaluate(READ_CONTROLS, ["a_" + name, url, list(CONTROL_SIZES), COLUMNS])):
            want = expected_width(size, average, widest)
            off = {tag: (width, want) for tag, width in got.items() if abs(width - want) > 1 / 120}
            if off:
                wrong["%s %s" % (name, size)] = off
    assert not wrong, "got, expected: %r" % wrong
