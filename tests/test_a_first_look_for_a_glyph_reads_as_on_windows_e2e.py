"""The first ``measureText`` of a browser for a character the page's font does not have reads as in Firefox on Windows, and so does the later one (F654, F660).

Firefox asks Windows which family has the character. Ours answers that question from the declared fonts, with the rule of Windows, where Firefox asks it: so the family is
the one Windows picks, it comes at once where Windows gives it at once, and where Windows gives none the first reading is the missing glyph and the text is drawn again
when the character maps are read, as on retail.

THE READINGS. Seventeen rows (a font and a text), read by the first script of the first page of a new browser, and read again until they are settled. Two arms, each
launch on a new profile: one row alone in its browser, and all rows in one script (``page``), where a row finds the character maps the rows before it asked for.

THE REFERENCE is Firefox 162.0.2, read in the same job, with its default preferences. The settled reading is the one retail gives with the asynchronous fallback off
(tests/_settled_fallback.py); every browser waits until its readings are that one. Windows reads retail live and writes what it read into the evidence of the job
(``retail_records/first_look_retail_162.json``). Linux has no retail for Windows: it compares ours with that record, kept in ``tests/data``, and a missing record is red.

THE TIME. On Windows the first reading of a row alone takes what it takes on retail in the same job: the best of the launches of each side, equal within 10 ms or 10%.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest
from _persona_live import serving
from _retail_record import check_the_fonts_of_this_windows, keep_reading, record_for
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _settled_fallback import SETTLED_FALLBACK
from _stock_twin import BrokenControl
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S, launch_case

#: On Windows the time of a first reading is judged: the file has the machine alone there.
pytestmark = [pytest.mark.e2e] + ([pytest.mark.wall_clock] if sys.platform == "win32" else [])

CASE = "1920x1080-dpr1.0"
RECORD = "first_look_retail_162"
#: Launches of each arm on each side. The widths of every launch are compared; the time of a row is the smallest one, what the machine takes when nothing else delays it.
LAUNCHES = 2
ARABIC = "مرحبا بالعالم"
LIGATURES = "ÀÉÎÕÜ ß ﬁ ﬂ ffl"
ROWS = [
    ["khmer", "16px Arial", "ខ្មែរ"],
    ["lao", "16px Arial", "ພາສາລາວ"],
    ["syriac", "16px Arial", "ܣܘܪܝܝܐ"],
    ["coptic", "16px Arial", "ⲘⲉⲧⲢⲉⲙ"],
    ["cjk-ext-g", "16px Arial", "\U00030000\U00030001"],
    ["e5-arabic", "italic 15px 'Segoe UI'", ARABIC],
    ["e5-yahei", "16px 'Microsoft YaHei'", LIGATURES],
    ["flag", "16px Arial", "\U0001f1ee\U0001f1f9"],
    ["cyrillic-ext-b", "16px Arial", "Ꙁ"],
    ["arabic-form", "16px Arial", "ﰈ"],
    ["cyr-a642", "16px Arial", "Ꙃ"],
    ["cyr-a662", "16px Arial", "Ꙣ"],
    ["cyr-a684", "16px Arial", "Ꚅ"],
    ["cyr-a698", "16px Arial", "Ꚙ"],
    ["music-a-1d1aa", "16px Arial", "a\U0001d1aa"],
    ["music-a-1d1ad", "16px Arial", "a\U0001d1ad"],
    ["music-alone", "16px Arial", "\U0001d1aa"],
]
#: The arms: every row alone, then all of them in one page.
ARMS = [(row[0], [row]) for row in ROWS] + [("page", ROWS)]
PAGE = """<!doctype html><meta charset="utf-8"><title>first look</title><body><pre id="first" hidden></pre><pre id="latest" hidden></pre><script>
const ROWS = %s;
const pen = document.createElement('canvas').getContext('2d');
const read = () => ROWS.map(([name, font, text]) => {
  pen.font = font;
  const start = performance.now();
  const width = pen.measureText(text).width;
  return [name, width, performance.now() - start];
});
document.getElementById('first').textContent = JSON.stringify(read());
document.addEventListener('again', () => { document.getElementById('latest').textContent = JSON.stringify(read()); });
</script>"""
FIRST = "document.getElementById('first').textContent"
#: Asks the page to read its rows again, and gives what it read.
LATEST = "(document.dispatchEvent(new Event('again')), document.getElementById('latest').textContent)"


def _widths(readings: str) -> dict[str, float]:
    return {name: width for name, width, _ms in json.loads(readings)} if readings else {}


def _read(evaluate: Any, pump: Any, settled: dict[str, float] | None) -> dict[str, Any]:
    """What one browser read on the page: the first reading with its times and, when ``settled`` is given, the readings after it waited for that one."""
    wait_until(lambda: evaluate(FIRST), DEADLINE_S, pump)
    first = evaluate(FIRST)
    if not first:
        raise BrokenControl("the page read nothing in %d s" % DEADLINE_S)
    later = None
    if settled is not None:
        want = {name: settled[name] for name, _width, _ms in json.loads(first)}
        wait_until(lambda: _widths(evaluate(LATEST)) == want, DEADLINE_S / 2, pump)
        later = _widths(evaluate(LATEST))
    return {"first": _widths(first), "ms": {name: ms for name, _width, ms in json.loads(first)}, "settled": later}


def _retail_reads(executable: str, url: str, settled: dict[str, float] | None, prefs: dict[str, Any] | None = None) -> dict[str, Any]:
    with RetailSession(executable, CASES[CASE][0], prefs=prefs, hidden=True) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        return _read(driver.eval, pump=lambda: driver.wait_for_timeout(100), settled=settled)


def _ours_reads(firefox_binary: str, url: str, settled: dict[str, float]) -> dict[str, Any]:
    with launch_case(firefox_binary, CASE, locale="en-US") as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=DEADLINE_S * 1000)
        return _read(page.evaluate, pump=lambda: page.wait_for_timeout(100), settled=settled)


def test_a_first_look_for_a_glyph_reads_as_on_windows(firefox_binary):
    routes = {"/" + arm: ("text/html; charset=utf-8", (PAGE % json.dumps(rows)).encode("utf-8")) for arm, rows in ARMS}
    retail: dict[str, list] = {}
    ours: dict[str, list] = {}
    with serving(routes) as base:
        if sys.platform == "win32":
            fonts = check_the_fonts_of_this_windows(firefox_binary)
            executable = retail_executable()
            settled = _retail_reads(executable, base + "/page", None, SETTLED_FALLBACK)["first"]
        else:
            record = record_for(RECORD, firefox_binary)
            settled = record["settled"]
        for _launch in range(LAUNCHES):
            for arm, _rows in ARMS:
                if sys.platform == "win32":
                    retail.setdefault(arm, []).append(_retail_reads(executable, base + "/" + arm, settled))
                ours.setdefault(arm, []).append(_ours_reads(firefox_binary, base + "/" + arm, settled))

    if sys.platform == "win32":
        for arm, readings in retail.items():
            if any(one["first"] != readings[0]["first"] or any(one["settled"][name] != settled[name] for name in one["first"]) for one in readings):
                raise BrokenControl("BROKEN CONTROL, no finding about ours: retail does not read the same twice, or does not settle, in the arm %s: %r" % (arm, readings))
        first = {arm: readings[0]["first"] for arm, readings in retail.items()}
        keep_reading(RECORD, fonts, {"first": first, "settled": settled}, executable)
    else:
        first = record["first"]
    evidence = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "first_look_readings.json").write_text(json.dumps({"retail": retail, "ours": ours}, indent=1), encoding="utf-8")

    differing = []
    for arm, rows in ARMS:
        for name, _font, _text in rows:
            for launch, one in enumerate(ours[arm], 1):
                if one["first"][name] != first[arm][name] or one["settled"][name] != settled[name]:
                    differing.append("%s, arm %s, launch %d: ours first %r settled %r, retail first %r settled %r"
                                     % (name, arm, launch, one["first"][name], one["settled"][name], first[arm][name], settled[name]))
            if sys.platform == "win32" and arm != "page":
                took, want = min(one["ms"][name] for one in ours[arm]), min(one["ms"][name] for one in retail[arm])
                if abs(took - want) > max(10.0, 0.1 * want):
                    differing.append("%s: the first reading takes %.1f ms on ours and %.1f ms on retail" % (name, took, want))
    assert not differing, "%d readings differ from retail:\n%s" % (len(differing), "\n".join(differing))
