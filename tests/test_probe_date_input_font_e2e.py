"""Probe, never merged: what makes the box of a date input, on Linux and on Windows, against the retail of ja and of en-US."""
from __future__ import annotations

import json
import sys
from typing import Any

import pytest
from _persona_live import serving
from _retail_record import keep_reading, kept
from _retail_reference import RetailDriver, RetailSession, localized_executable, retail_executable
from _stock_twin import BrokenControl
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S
from _windows_culture import FORMAT_OF, windows_regional_format

pytestmark = [pytest.mark.e2e] + ([pytest.mark.wall_clock] if sys.platform == "win32" else [])
CASE = "1920x1080-dpr1.0"
LANGUAGES = {"ja": "ja-JP", "en-US": "en-US"}
READ = "document.getElementById('readings').textContent"
PAGE = """<!doctype html><html lang="LANG"><meta charset="utf-8"><title>date</title><body><pre id="readings" hidden></pre>
<script>
const CANDIDATES = ['"MS Shell Dlg 2"', '"MS Shell Dlg"', '"Tahoma"', '"Segoe UI"', '"Arial"', '"MS UI Gothic"', '"MS PGothic"', '"Meiryo UI"', '"Meiryo"',
  '"Yu Gothic UI"', '"Yu Gothic"', 'sans-serif'];
const TEXTS = ['年/月/日', '年', '月', '日', '/', 'yyyy', 'mm', 'dd', '0123456789', ' '];
const out = {};
const box = e => { const r = e.getBoundingClientRect(); return [r.width, r.height]; };
const style = e => { const s = getComputedStyle(e); return [s.fontFamily, s.fontSize, s.fontWeight, s.lineHeight, s.padding, s.borderWidth, s.boxSizing, s.width, s.height].join(' | '); };
const add = (tag, set) => { const e = document.createElement(tag); set(e); document.body.appendChild(e); return e; };
const read = (name, tag, set) => { const e = add(tag, set); out[name] = [style(e), box(e)]; e.remove(); };
out['dpr'] = devicePixelRatio;
for (const kind of ['date', 'time', 'datetime-local', 'text', 'number', 'button', 'color'])
  read('input ' + kind, 'input', e => { e.type = kind; });
read('button', 'button', e => { e.textContent = TEXTS[0] + ' Ag'; });
read('select', 'select', e => { e.appendChild(new Option(TEXTS[0] + ' Ag')); });
read('textarea', 'textarea', e => {});
const field = add('input', e => { e.type = 'date'; });
const size = getComputedStyle(field).fontSize, own = getComputedStyle(field).fontFamily;
field.remove();
for (const word of ['-moz-field', '-moz-list', '-moz-button', 'caption', 'icon', 'menu', 'message-box', 'small-caption', 'status-bar'])
  read('keyword ' + word, 'span', e => { e.style.whiteSpace = 'pre'; e.style.font = word; e.textContent = TEXTS[0] + ' Ag0'; });
for (const family of [own, ...CANDIDATES]) {
  const widths = [];
  for (const text of TEXTS) {
    const e = add('span', s => { s.style.whiteSpace = 'pre'; s.style.font = size + ' ' + family; s.textContent = text; });
    widths.push(box(e));
    e.remove();
  }
  const line = add('div', s => { s.style.font = size + ' ' + family; s.textContent = TEXTS[0]; });
  widths.push(box(line)[1]);
  line.remove();
  out['spans ' + family] = widths;
  read('date in ' + family, 'input', e => { e.type = 'date'; e.style.fontFamily = family; });
  read('text in ' + family, 'input', e => { e.type = 'text'; e.style.fontFamily = family; });
}
for (const px of ['10px', '13px', '16px', '20px', '32px', '40px'])
  read('date at ' + px, 'input', e => { e.type = 'date'; e.style.fontSize = px; });
read('date lang=en', 'input', e => { e.type = 'date'; e.lang = 'en'; });
read('date lang=ja', 'input', e => { e.type = 'date'; e.lang = 'ja'; });
const later = add('input', e => { e.type = 'date'; });
requestAnimationFrame(() => requestAnimationFrame(() => {
  out['date after two frames'] = [style(later), box(later)];
  document.getElementById('readings').textContent = JSON.stringify(out);
}));
</script>"""


def _retail_reads(executable: str, url: str) -> dict[str, Any]:
    with RetailSession(executable, CASES[CASE][0]) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        if not wait_until(lambda: driver.eval(READ), DEADLINE_S, lambda: driver.wait_for_timeout(100)):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the page of retail read nothing in %d s" % DEADLINE_S)
        return json.loads(driver.eval(READ))


@pytest.mark.parametrize("language", list(LANGUAGES))
def test_probe_the_box_of_a_date_input(firefox_binary, language):
    from invisible_playwright import InvisiblePlaywright

    record = "date_probe_retail_162_" + language
    dpr, panel = CASES[CASE]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    routes = {"/": ("text/html; charset=utf-8", PAGE.replace("LANG", language).encode("utf-8"))}
    with serving(routes) as base:
        if sys.platform == "win32":
            executable = retail_executable() if language == "en-US" else localized_executable(language)
            with windows_regional_format(FORMAT_OF[language]):
                retail = _retail_reads(executable, base + "/")
            keep_reading(record, {}, retail, executable)
        else:
            stored = kept(record)
            if stored is None:
                raise BrokenControl("BROKEN CONTROL, no finding about ours: tests/data/%s.json is not there" % record)
            retail = stored["reading"]
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False, locale=LANGUAGES[language]) as browser:
            page = browser.new_page()
            page.goto(base + "/")
            page.wait_for_function(READ, timeout=DEADLINE_S * 1000, polling=100)
            ours = json.loads(page.evaluate(READ))

    for name in sorted(set(ours) | set(retail)):
        print("ROW %s %s ours=%s retail=%s" % ("SAME" if ours.get(name) == retail.get(name) else "DIFF", json.dumps(name), json.dumps(ours.get(name)), json.dumps(retail.get(name))))
    assert ours == retail, "differing rows: %d" % sum(ours.get(n) != retail.get(n) for n in set(ours) | set(retail))
