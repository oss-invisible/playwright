"""The width of a run of spaces and the width a text input gains with each character of its ``size`` are those of retail Firefox 162 on the same machine.

WHAT A PAGE READS: ``getBoundingClientRect`` of a span of spaces and of a text input, and ``measureText`` of the same spaces. DirectWrite hands layout the float product of
the font size and the design advance: the space width is that product, the shaper truncates it to 16.16 and a variable font rounds it. A formula that rounds somewhere
else moves one app unit (1/60 px) at some sizes and not at others, so the sizes here are ones where the two answers differ. Bahnschrift, a variable face, takes the other
branch. Only retail's answer is the expectation.
"""
from __future__ import annotations

import json
import sys
from typing import Any, Dict

import pytest
from _persona_live import serving
from _retail_record import check_the_fonts_of_this_windows, keep_reading, kept, ours_alone, record_for
from _retail_reference import Driver, run_retail_twin

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
RECORD = "widths_of_spaces_and_inputs_retail_162"
#: Family and font size in thirds of a CSS px: the space and the character of a text input are read for each.
FACES = [("Microsoft Sans Serif", 40), ("MS Shell Dlg", 40), ("Tahoma", 34), ("Tahoma", 38), ("Times New Roman", 40), ("Times New Roman", 25), ("Bahnschrift", 40)]
KINDS = ("span of spaces", "canvas of spaces", "text input")
PAGE = """<!doctype html><meta charset="utf-8"><title>widths</title><body><script>
window.readWidths = faces => {
  const out = {};
  const canvas = document.createElement('canvas').getContext('2d');
  const width = element => {
    document.body.appendChild(element);
    const w = element.getBoundingClientRect().width;
    element.remove();
    return w;
  };
  const appUnits = px => Math.round(px * 60 * 1000) / 1000;
  for (const [family, thirds] of faces) {
    const font = (thirds / 3) + 'px "' + family + '"';
    const name = family + ' ' + thirds + '/3 px';
    const span = document.createElement('span');
    span.style.cssText = 'position:absolute;white-space:pre';
    span.style.font = font;
    span.textContent = ' '.repeat(100);
    out[name + ' span of spaces'] = appUnits(width(span) / 100);
    canvas.font = font;
    out[name + ' canvas of spaces'] = appUnits(canvas.measureText(' '.repeat(100)).width / 100);
    const input = size => {
      const e = document.createElement('input');
      e.size = size;
      e.style.cssText = 'position:absolute;padding:0;border:0';
      e.style.font = font;
      return width(e);
    };
    out[name + ' text input'] = appUnits((input(101) - input(1)) / 100);
  }
  return out;
};
</script>"""
ROUTES = {"/": ("text/html; charset=utf-8", PAGE.encode("utf-8"))}


def _measure(driver: Driver, url: str) -> Dict[str, Any]:
    driver.goto(url)
    return {"scales": driver.scales(), "widths": driver.eval("window.readWidths(%s)" % json.dumps(FACES))}


def _reading(measured: Dict[str, Any]) -> Dict[str, Any]:
    return {"widths": measured["widths"]}


def test_the_widths_of_spaces_and_text_inputs_are_those_of_retail(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    with serving(ROUTES) as base:
        url = base + "/"
        if sys.platform == "win32":
            fonts = check_the_fonts_of_this_windows(firefox_binary)
            retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _measure(driver, url))
            keep_reading(RECORD, fonts, _reading(retail))
            stale = kept(RECORD)
            assert stale is None or stale["reading"] == _reading(retail), "tests/data/%s.json is not what retail reads here: take the file of this run's evidence" % RECORD
        else:
            retail, ours = record_for(RECORD, firefox_binary), ours_alone(CASE, firefox_binary, lambda driver: _measure(driver, url))

    assert len(retail["widths"]) == len(FACES) * len(KINDS), "retail answered %d of %d" % (len(retail["widths"]), len(FACES) * len(KINDS))
    differing = ["%s: retail %r, ours %r" % (name, value, ours["widths"].get(name)) for name, value in retail["widths"].items() if value != ours["widths"].get(name)]
    assert not differing, "%d of %d widths in app units differ from retail:\n%s" % (len(differing), len(retail["widths"]), "\n".join(differing))
