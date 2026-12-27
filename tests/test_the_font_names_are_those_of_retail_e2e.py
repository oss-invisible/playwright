"""Every font name a page can ask for resolves as on retail Firefox 162, with the same text width.

THE NAMES below are what is asked, not what is expected: the families and the aliases of the Windows set, and ten names asked by ``local()``. The answer of retail Firefox 162 on the same
machine is the only expectation. Retail must run on a Windows with the fonts of the reference (the job runs on windows-11-arm, whose 143 files are byte for byte those of the reference).

THE REFERENCE IS THE WARM RETAIL, and ours must give it from the first page. Until its font loader has run, retail answers ``local()`` from the names DirectWrite gives each face; afterwards from
the name table. The loader starts 60 s after the browser (``gfx.font_loader.delay``), or at once when a page asks for a family that does not exist whose name is a family plus a space and more
("Arial Nome"): gfx/thebes/gfxPlatformFontList.cpp FindAndAddFamiliesLocked (lines 1753-1777) -> InitOtherFamilyNames -> InitOtherFamilyNamesInternal (lines 3082-3085, StartLoader(0));
SharedFontList.cpp line 1312 is a second road. Ours declares the delay 0, so the two differ only for the first page of a retail just opened. The inference that most users' sessions are already
in the second state (any earlier page with such a name started the loader) is an inference, not a measurement.

The localized names are what ours reads before anything else on the first page: a family asked by its name in another language is found only once the loader has read the name table. Retail is
read after its loader, when it draws the typographic families too (a condition, never a time).

THE OPTICAL NAMES OF A VARIABLE FAMILY ("Sitka Small", "Segoe UI Variable Display") are answered by retail by the order of the questions, in
each content process: asked before their family ("Sitka", "Segoe UI Variable") they draw it, asked after it they fall back, all but the one in
the family the family name stands for ("Sitka Text", "Segoe UI Variable Text"). The first page here asks them before the family. A second
browser asks the family first and then reads them in the page, in a worker of the same process and in a frame of another site, which is
another process.

THE AXES. Each face of those families, and of Bahnschrift, is one weight and one width: a weight between two faces is answered by one of them
and drawn at its weight. Width and canvas pixels at four weights and two widths. Text pixels on Linux are FreeType's (F100, declared and tested
in tests/test_the_synthetic_bold_is_that_of_retail_e2e.py), so only the widths are compared there.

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
#: The ones retail keeps in both orders.
KEPT_AFTER_THE_FAMILY = ["Sitka Text", "Segoe UI Variable Text"]
#: The variable families whose weights and widths are drawn, and what is asked of them.
AXIS_FAMILIES = ["Segoe UI Variable", "Bahnschrift"]
AXIS_WEIGHTS = [400, 500, 550, 600]
AXIS_STRETCHES = ["normal", "condensed"]
AXES = [[n, weight, stretch] for n in AXIS_FAMILIES for weight in AXIS_WEIGHTS for stretch in AXIS_STRETCHES]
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
window.readAxes = async faces => {
  window.result = null;
  const out = {};
  for (const [n, weight, stretch] of faces) {
    const c = document.createElement("canvas");
    c.width = 600;
    c.height = 96;
    const x = c.getContext("2d");
    x.font = stretch + " " + weight + ' 48px "' + n + '",monospace';
    x.fillText("mmmmwwwwlli01", 4, 64);
    let hash = 2166136261;
    const data = x.getImageData(0, 0, c.width, c.height).data;
    for (let i = 0; i < data.length; i++) hash = Math.imul(hash ^ data[i], 16777619) >>> 0;
    out[n + " " + weight + " " + stretch] = [x.measureText("mmmmwwwwlli01").width, hash];
  }
  window.result = out;
};
const WORKER = `onmessage = e => {
  const x = new OffscreenCanvas(1, 1).getContext("2d");
  const out = {};
  for (const n of e.data) {
    x.font = '32px "' + n + '",monospace';
    out[n] = x.measureText("mmmmwwwwlli01").width;
  }
  postMessage(out);
};`;
window.readWorker = async names => {
  window.result = null;
  const worker = new Worker(URL.createObjectURL(new Blob([WORKER], {type: "text/javascript"})));
  window.result = await new Promise(done => { worker.onmessage = e => done(e.data); worker.postMessage(names); });
  worker.terminate();
};
// The same page on another host name is another site, in a process of its own.
addEventListener("message", e => {
  if (window.parent === window) return;
  const out = {};
  for (const n of e.data) out[n] = width(n);
  e.source.postMessage(out, "*");
});
window.readFrame = async names => {
  window.result = null;
  const frame = document.createElement("iframe");
  const loaded = new Promise(done => { frame.onload = done; });
  frame.src = "http://localhost:" + location.port + "/";
  document.body.appendChild(frame);
  await loaded;
  const answer = new Promise(done => addEventListener("message", e => done(e.data), {once: true}));
  frame.contentWindow.postMessage(names, "*");
  window.result = await answer;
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
            "names": _read(driver, "readAll", ALIASES + FAMILIES + WARM), "faces": _read(driver, "readFaces", FACES),
            # After the names: it asks "Segoe UI Variable", which decides what its optical names answer later.
            "axes": _read(driver, "readAxes", AXES)}


def _measure_family_first(driver: Driver, url: str) -> Dict[str, Any]:
    """A browser of its own: it asks the variable families first, then their optical names."""
    driver.goto(url)
    load_fonts(driver)

    read: Dict[str, Any] = {}

    def warm() -> bool:
        read.update(_read(driver, "readAll", WARM + [NONE]))
        return all(read[n][1] != read[NONE][1] for n in WARM)

    if not wait_until(warm, 60, lambda: driver.wait_for_timeout(500)):
        cold = [n for n in WARM if read[n][1] == read[NONE][1]]
        if driver.kind == "retail":
            raise BrokenControl("BROKEN CONTROL, no finding about ours: retail does not draw %r after %r" % (cold, TRIGGER))
        # Retail draws them after its loader (on Windows the run reads retail, on Linux the kept record): ours not drawing them is a difference, not a control that failed.
        raise AssertionError("ours does not draw %r after %r, as retail does" % (cold, TRIGGER))
    asked =FAMILY_FIRST + KEPT_AFTER_THE_FAMILY + [NONE]
    return {"scales": driver.scales(), "names": _read(driver, "readAll", asked), "worker": _read(driver, "readWorker", asked),
            "frame": _read(driver, "readFrame", asked)}


def _reading(measured: Dict[str, Any]) -> Dict[str, Any]:
    return {k: measured[k] for k in ("before", "after", "localized", "names", "faces", "axes", "family_first", "family_first_worker", "family_first_frame")}


def _same(record: Dict[str, Any], live: Dict[str, Any]) -> bool:
    return record == live


def test_the_font_names_are_those_of_retail(firefox_binary, monkeypatch, page_url):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    if sys.platform == "win32":
        # The names this test asks: every other one it reads (the warm ones, the axes, local()) is a face of one of these families.
        fonts = check_the_fonts_of_this_windows(firefox_binary, FAMILIES + ALIASES + LOCALIZED)
        retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _measure(driver, page_url))
        retail_first, ours_first = run_retail_twin(CASE, firefox_binary, lambda driver: _measure_family_first(driver, page_url))
        retail["family_first"] = retail_first["names"]
        retail["family_first_worker"] = retail_first["worker"]
        retail["family_first_frame"] = retail_first["frame"]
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
    for key in ("axes", "family_first_worker", "family_first_frame"):
        assert key in retail, "the record has no reading of %r: take the file of a Windows run's evidence" % key
    # Known-bad control: the order must still decide something on retail, or the second browser reads nothing.
    first = retail["family_first"]
    kept_by_retail = [n for n in FAMILY_FIRST if first[n][1] != first[NONE][1]]
    assert not kept_by_retail, "retail draws these after their family as before it, read what decides them again: %r" % kept_by_retail
    for label, live, record in (("in the page", ours_first["names"], first), ("in a worker", ours_first["worker"], retail["family_first_worker"]),
                                ("in a frame of another site", ours_first["frame"], retail["family_first_frame"])):
        differing = {n: (v, live[n]) for n, v in record.items() if live[n] != v}
        assert not differing, "%d names asked after their family differ from retail %s (retail, ours): %r" % (len(differing), label, differing)
    axes = retail["axes"]
    # Known-bad control: the weights and the widths reach the drawing on retail.
    for family in AXIS_FAMILIES:
        assert axes["%s 400 normal" % family] != axes["%s 600 normal" % family], "retail draws %r at 400 as at 600" % family
    assert axes["Bahnschrift 400 normal"] != axes["Bahnschrift 400 condensed"], "retail draws Bahnschrift condensed as normal"
    # The pixels are [width, hash]; on Linux only the width is compared (F100).
    compared = 2 if sys.platform == "win32" else 1
    differing = {k: (v[:compared], ours["axes"][k][:compared]) for k, v in axes.items() if v[:compared] != ours["axes"][k][:compared]}
    assert not differing, "%d weights or widths differ from retail (retail, ours): %r" % (len(differing), differing)
    faces = {n: (v, ours["faces"][n]) for n, v in retail["faces"].items() if v != ours["faces"][n]}
    assert not faces, "%d faces differ from retail (width retail, ours): %r" % (len(faces), faces)
