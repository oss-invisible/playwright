"""A font with CJK bitmap strikes, and any font with no smoothing, measures as Firefox on Windows measures it.

Windows takes such a font without subpixel positioning: GDI compatible advances and, for a CJK strike font, the whole pixel size, which moves the ascent, the
descent and the line height with it. MS Gothic, MS PGothic, MS UI Gothic, SimSun and NSimSun are the strike families a page asks for by name; Courier New has a strike
and is not CJK, Arial, Yu Gothic and Microsoft YaHei are measured in design space. With no smoothing (``font.system_text_quality`` 0) no font is positioned in design space.

THE READINGS. For each family at four sizes, one of which has no strike: ``measureText`` of five strings and the box of a ``<span>``; and the box of a date input.

THE REFERENCE is the official Japanese Firefox, with the smoothing of the runner on and off. Windows reads it live and writes what it read into the evidence of the job
(``retail_records/<name>.json``). Linux has no retail for Windows: it compares ours with that record, kept in ``tests/data``, and a missing record is red.
"""
from __future__ import annotations

import json
import sys
from typing import Any

import pytest
from _persona_live import serving
from _retail_record import keep_reading, kept
from _retail_reference import RetailDriver, RetailSession, localized_executable
from _runner_smoothing import without_font_smoothing
from _settled_fallback import SETTLED_FALLBACK
from _stock_twin import BrokenControl
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S
from _windows_culture import FORMAT_OF, windows_regional_format

#: On Windows the retail reading sets the regional format and the smoothing of the machine, which every browser started on it reads: the file has the machine alone there.
pytestmark = [pytest.mark.e2e] + ([pytest.mark.wall_clock] if sys.platform == "win32" else [])

#: the localized builds the file asks for: the rows list them in retail_locales
LOCALIZED_LANGUAGES = ("ja",)

CASE = "1920x1080-dpr1.0"
#: The smoothing of the reading and the persona's text quality for it: 5 is ClearType, 0 is no smoothing.
QUALITY = {"cleartype": 5, "no-smoothing": 0}
RECORDS = {"cleartype": "bitmap_strikes_retail_162_ja", "no-smoothing": "bitmap_strikes_no_smoothing_retail_162_ja"}
READ = "document.getElementById('readings').textContent"
PAGE = """<!doctype html><html lang="ja"><meta charset="utf-8"><title>strikes</title><body><pre id="readings" hidden></pre>
<script>
const FAMILIES = ['MS Gothic', 'MS PGothic', 'MS UI Gothic', 'SimSun', 'NSimSun', 'Courier New', 'Arial', 'Yu Gothic', 'Microsoft YaHei'];
const SIZES = [13, 13.333, 16, 40.5];
const out = {};
for (const family of FAMILIES) {
  for (const size of SIZES) {
    const pen = document.createElement('canvas').getContext('2d');
    pen.font = size + 'px "' + family + '"';
    const span = document.createElement('span');
    span.style.cssText = 'white-space: pre; font: ' + size + 'px "' + family + '"';
    span.textContent = '0000aaWW年年';
    document.body.appendChild(span);
    const box = span.getBoundingClientRect();
    span.remove();
    out[family + ' ' + size] = {canvas: ['0', 'a', 'W', '年', '2026年12月27日'].map(text => pen.measureText(text).width), span: [box.width, box.height]};
  }
}
const date = document.createElement('input');
date.type = 'date';
document.body.appendChild(date);
const box = date.getBoundingClientRect();
out['date input'] = {span: [box.width, box.height]};
document.getElementById('readings').textContent = JSON.stringify(out);
</script>""".encode("utf-8")
ROUTES = {"/": ("text/html; charset=utf-8", PAGE)}


def _retail_reads(executable: str, url: str) -> dict[str, Any]:
    with RetailSession(executable, CASES[CASE][0], prefs=SETTLED_FALLBACK) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        if not wait_until(lambda: driver.eval(READ), DEADLINE_S, lambda: driver.wait_for_timeout(100)):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the page of retail read nothing in %d s" % DEADLINE_S)
        return json.loads(driver.eval(READ))


@pytest.mark.parametrize("smoothing", list(QUALITY))
def test_a_font_with_cjk_bitmap_strikes_measures_as_on_windows(firefox_binary, smoothing):
    from invisible_playwright import InvisiblePlaywright

    record = RECORDS[smoothing]
    dpr, panel = CASES[CASE]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr, "font.system_text_quality": QUALITY[smoothing]}
    with serving(ROUTES) as base:
        if sys.platform == "win32":
            executable = localized_executable("ja")
            with windows_regional_format(FORMAT_OF["ja"]):
                retail = _retail_reads(executable, base + "/")
                if smoothing == "no-smoothing":
                    with without_font_smoothing():
                        smooth, retail = retail, _retail_reads(executable, base + "/")
                    if retail == smooth:
                        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail reads the same with the smoothing of the runner off")
            keep_reading(record, {}, retail, executable)        # before ours is read: a red run leaves the record in its evidence too
        else:
            stored = kept(record)
            if stored is None:
                raise BrokenControl("BROKEN CONTROL, no finding about ours: tests/data/%s.json is not there; a Windows leg of this test writes it in its evidence" % record)
            retail = stored["reading"]

        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False, locale="ja-JP",
                                 extra_prefs=SETTLED_FALLBACK) as browser:
            page = browser.new_page()
            page.goto(base + "/")
            page.wait_for_function(READ, timeout=DEADLINE_S * 1000, polling=100)
            ours = json.loads(page.evaluate(READ))

    assert set(ours) == set(retail), "the page read other rows than retail did: %r" % (set(ours) ^ set(retail))
    differing = ["%s: ours %r, retail %r" % (row, ours[row], retail[row]) for row in retail if ours[row] != retail[row]]
    assert not differing, "%d of %d rows differ from the retail of ja (%s):\n%s" % (len(differing), len(retail), smoothing, "\n".join(differing))
    if sys.platform == "win32":
        stale = kept(record)
        assert stale is None or stale["reading"] == retail, "tests/data/%s.json is not what retail reads here: take the file of this run's evidence" % record
