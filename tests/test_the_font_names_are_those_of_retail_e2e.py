"""Every font name a page can ask for resolves as on retail Firefox 159, with the same text width.

THE NAMES below are what is asked, not what is expected: the families and the aliases of the Windows set, and ten names asked by ``local()``. The answer of retail Firefox 159 on the same
machine is the only expectation. Retail must run on a Windows with the fonts of the reference (the job runs on windows-11-arm, whose 143 files are byte for byte those of the reference).

THE REFERENCE IS THE WARM RETAIL, and ours must give it from the first page. Until its font loader has run, retail answers ``local()`` from the names DirectWrite gives each face; afterwards from
the name table. The loader starts 60 s after the browser (``gfx.font_loader.delay``), or at once when a page asks for a family that does not exist whose name is a family plus a space and more
("Arial Nome"): gfx/thebes/gfxPlatformFontList.cpp FindAndAddFamiliesLocked (lines 1753-1777) -> InitOtherFamilyNames -> InitOtherFamilyNamesInternal (lines 3082-3085, StartLoader(0));
SharedFontList.cpp line 1312 is a second road. Ours declares the delay 0, so the two differ only for the first page of a retail just opened. The inference that most users' sessions are already
in the second state (any earlier page with such a name started the loader) is an inference, not a measurement.

The localized names are what ours reads before anything else on the first page: a family asked by its name in another language is found only once the loader has read the name table. Retail is
read after its loader, when it draws the typographic families too (a condition, never a time).

THE OPTICAL NAMES OF A VARIABLE FAMILY ("Sitka Small", "Segoe UI Variable Display") are answered by retail by the order of the questions:
asked before their family ("Sitka", "Segoe UI Variable") they draw it, asked after it they fall back. Ours answers them always. The first
page here asks them before the family and ours is that of retail. A second browser asks the family first: DECLARED DIFFERENCE (F357),
retail falls back and ours draws them as before; red when retail no longer falls back.
stock-test: tests/test_the_font_names_are_those_of_retail_e2e.py::test_the_font_names_are_those_of_retail

The test also reads retail before the trigger, and fails when retail stops changing: the declaration above would be stale.
"""
from __future__ import annotations

import http.server
import json
import sys
import threading
from typing import Any, Dict

import pytest
from _font_families import FAMILIES
from _font_loader import LOCAL_NAMES, TRIGGER, load_fonts
from _retail_record import check_the_fonts_of_this_windows, keep_reading, kept, ours_alone, record_for
from _retail_reference import Driver, run_retail_twin
from _stock_twin import BrokenControl
from _waits import wait_until

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
ALIASES = [
    "Arabic Transparent", "Arabic Transparent Bold", "Arial Baltic", "Arial CE", "Arial CYR", "Arial Greek", "Arial TUR", "Courier", "Courier New Baltic", "Courier New CE",
    "Courier New CYR", "Courier New Greek", "Courier New TUR", "Helv", "Helvetica", "MS Sans Serif", "MS Serif", "MS Shell Dlg", "MS Shell Dlg 2", "Roman", "Script",
    "Segoe UI Variable Display", "Segoe UI Variable Small", "Segoe UI Variable Text", "Sitka Banner", "Sitka Display", "Sitka Heading", "Sitka Small", "Sitka Subheading", "Small Fonts",
    "Tahoma Armenian", "Times", "Times New Roman Baltic", "Times New Roman CE", "Times New Roman CYR", "Times New Roman Greek", "Times New Roman TUR", "Tms Rmn",
]
#: Families asked by their name in Simplified Chinese, Korean, Traditional Chinese and Japanese.
LOCALIZED = ["\u5b8b\u4f53", "\u5fae\u8f6f\u96c5\u9ed1", "\ub9d1\uc740 \uace0\ub515", "\u5fae\u8edf\u6b63\u9ed1\u9ad4", "\u6e38\u30b4\u30b7\u30c3\u30af"]
#: Names retail draws only after its loader, and a name no font has.
WARM = ["Segoe UI Semibold", "Sitka", "Segoe UI Variable"]
NONE = "nosuchfamily"
#: The optical names retail drops when their family was asked first ("Segoe UI Variable Text" is not one: retail keeps it).
FAMILY_FIRST = ["Segoe UI Variable Display", "Segoe UI Variable Small", "Sitka Banner", "Sitka Display", "Sitka Heading", "Sitka Small", "Sitka Subheading"]
#: The one retail keeps in both orders.
KEPT_AFTER_THE_FAMILY = "Segoe UI Variable Text"
#: A face with a weight below 400 in a family without a variable font: its weight is the one DirectWrite gives it.
FACES = [["Candara", 300, "normal"], ["Candara", 300, "italic"], ["Candara", 400, "normal"], ["Candara", 400, "italic"]]
PAGE = """<!doctype html><meta charset="utf-8"><title>font names</title><body><script>
let id = 0;
async function local(name) {
  const face = new FontFace("f" + (id++), 'local("' + name + '")');
  return face.load().then(() => true, () => false);
}
function width(name, weight, style) {
  const s = document.createElement("span");
  s.style.cssText = "position:absolute;white-space:pre;font-size:32px";
  s.style.fontFamily = '"' + name + '",monospace';
  s.style.fontWeight = weight || 400;
  s.style.fontStyle = style || "normal";
  s.textContent = "mmmmwwwwlli01";
  document.body.appendChild(s);
  const w = s.getBoundingClientRect().width;
  s.remove();
  return w;
}
window.result = null;
window.readLocal = async names => {
  window.result = null;
  const out = {};
  for (const n of names) out[n] = await local(n);
  window.result = out;
};
window.readAll = async names => {
  window.result = null;
  const out = {};
  for (const n of names) out[n] = [await local(n), width(n)];
  window.result = out;
};
window.readFaces = async faces => {
  window.result = null;
  const out = {};
  for (const [n, weight, style] of faces) out[n + " " + weight + " " + style] = width(n, weight, style);
  window.result = out;
};
</script>"""


class _Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def page_url():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _read(driver: Driver, function: str, names: list) -> Dict[str, Any]:
    driver.eval("(window.%s(%s), 1)" % (function, json.dumps(names)))
    if not wait_until(lambda: driver.eval("window.result !== null"), 120, lambda: driver.wait_for_timeout(100)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: %s of %d names did not end on %s" % (function, len(names), driver.kind))
    return driver.eval("window.result")


def _plain(names: list) -> list:
    """Widths only: a local() lookup loads name tables of its own."""
    return [[n, 400, "normal"] for n in names]


def _measure(driver: Driver, url: str) -> Dict[str, Any]:
    driver.goto(url)
    # Ours only, and first of all: nothing else of the page may have asked a font yet.
    first = _read(driver, "readFaces", _plain(LOCALIZED)) if driver.kind != "retail" else None
    before = _read(driver, "readLocal", LOCAL_NAMES)
    driver.eval("(document.body.style.fontFamily = %s, document.body.offsetWidth, 1)" % json.dumps('"%s",monospace' % TRIGGER))
    def changed() -> bool:
        return _read(driver, "readLocal", LOCAL_NAMES) != before

    # Not a variable family: asking one here would change what retail answers for its optical names.
    def warm() -> bool:
        read = _read(driver, "readAll", WARM[:1] + [NONE])
        return read[WARM[0]][1] != read[NONE][1]

    # Ours never changes: only retail is waited for.
    if driver.kind == "retail":
        wait_until(changed, 30, lambda: driver.wait_for_timeout(500))
        # The read that shows the change may straddle the loader publishing every name at once: it only says the loader ended, a new one is kept.
        after = _read(driver, "readLocal", LOCAL_NAMES)
        if not wait_until(warm, 60, lambda: driver.wait_for_timeout(500)):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: retail does not draw %r after %r" % (WARM[0], TRIGGER))
    else:
        after = _read(driver, "readLocal", LOCAL_NAMES)
    localized = _read(driver, "readFaces", _plain(LOCALIZED))
    return {"scales": driver.scales(), "before": before, "after": after, "first": first, "localized": localized,
            "names": _read(driver, "readAll", ALIASES + FAMILIES + WARM), "faces": _read(driver, "readFaces", FACES)}


def _measure_family_first(driver: Driver, url: str) -> Dict[str, Any]:
    """A browser of its own: it asks the variable families first, then their optical names."""
    driver.goto(url)
    load_fonts(driver)

    def warm() -> bool:
        read = _read(driver, "readAll", WARM + [NONE])
        return all(read[n][1] != read[NONE][1] for n in WARM)

    if not wait_until(warm, 60, lambda: driver.wait_for_timeout(500)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: %s does not draw %r after %r" % (driver.kind, WARM, TRIGGER))
    return {"scales": driver.scales(), "names": _read(driver, "readAll", FAMILY_FIRST + [KEPT_AFTER_THE_FAMILY, NONE])}


def _reading(measured: Dict[str, Any]) -> Dict[str, Any]:
    return {k: measured[k] for k in ("before", "after", "localized", "names", "faces", "family_first")}


def _same(record: Dict[str, Any], live: Dict[str, Any]) -> bool:
    return record == live


def test_the_font_names_are_those_of_retail(firefox_binary, monkeypatch, page_url):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    if sys.platform == "win32":
        fonts = check_the_fonts_of_this_windows(firefox_binary)
        retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _measure(driver, page_url))
        retail_first, ours_first = run_retail_twin(CASE, firefox_binary, lambda driver: _measure_family_first(driver, page_url))
        retail["family_first"] = retail_first["names"]
        keep_reading("font_names_retail_159", fonts, _reading(retail))
        stale = kept("font_names_retail_159")
        assert stale is None or _same(stale["reading"], _reading(retail)), "tests/data/font_names_retail_159.json is not what retail reads here: take the file of this run's evidence"
    else:
        retail, ours = record_for("font_names_retail_159", firefox_binary), ours_alone(CASE, firefox_binary, lambda driver: _measure(driver, page_url))
        ours_first = ours_alone(CASE, firefox_binary, lambda driver: _measure_family_first(driver, page_url))

    assert retail["before"] != retail["after"], (
        "retail no longer changes its answer after %r: the two states declared at the top of this test are stale, read them again" % TRIGGER)
    assert ours["before"] == ours["after"], "ours changes its answer between the two reads: %r -> %r" % (ours["before"], ours["after"])
    local = {n: (retail["after"][n], ours["after"][n]) for n in LOCAL_NAMES if retail["after"][n] != ours["after"][n]}
    assert not local, "local() answers otherwise than retail after its loader (retail, ours): %r" % local
    for label, read in (("on the first page", ours["first"]), ("later", ours["localized"])):
        localized = {n: (v, read[n]) for n, v in retail["localized"].items() if v != read[n]}
        # stock-test: tests/test_the_font_names_are_those_of_retail_e2e.py::test_the_font_names_are_those_of_retail
        assert not localized, "%d localized names %s are not those of retail (width retail, ours): %r" % (len(localized), label, localized)
    differing = {n: (retail["names"][n], ours["names"][n]) for n in FAMILIES + ALIASES + WARM if retail["names"][n] != ours["names"][n]}
    assert not differing, "%d names differ from retail ([local, width] retail, ours): %r" % (len(differing), differing)
    first = retail["family_first"]
    kept_by_retail = [n for n in FAMILY_FIRST if first[n][1] != first[NONE][1]]
    assert not kept_by_retail, "retail draws these after their family, take them out of the declaration (F357): %r" % kept_by_retail
    dropped = {n: (retail["names"][n], ours_first["names"][n]) for n in FAMILY_FIRST if ours_first["names"][n] != retail["names"][n]}
    assert not dropped, "ours answers after the family otherwise than before it (retail asked first, ours): %r" % dropped
    assert ours_first["names"][KEPT_AFTER_THE_FAMILY] == first[KEPT_AFTER_THE_FAMILY], (
        "%s after its family (retail, ours): %r" % (KEPT_AFTER_THE_FAMILY, (first[KEPT_AFTER_THE_FAMILY], ours_first["names"][KEPT_AFTER_THE_FAMILY])))
    faces = {n: (v, ours["faces"][n]) for n, v in retail["faces"].items() if v != ours["faces"][n]}
    assert not faces, "%d faces differ from retail (width retail, ours): %r" % (len(faces), faces)
