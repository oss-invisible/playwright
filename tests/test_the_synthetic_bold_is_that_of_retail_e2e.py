"""The bold of a family that has no bold face, and the optical sizes, are those of retail Firefox on the same Windows.

THE BOLD. Impact, Lucida Console, Lucida Sans Unicode, Sylfaen, MV Boli and Gabriola ship one face, weight 400. A page that asks them at
700 gets a bold that the font library makes (DirectWrite simulation on retail), so the width ``measureText`` gives, the width the layout
gives a span of the same text and font (``offsetWidth``, ``getBoundingClientRect``) and the pixels ``fillText`` draws are all readings of how
it is made. A 2D canvas of ours reads back what it drew, so the pixels are compared as they are. The two widths are of one advance: the
canvas rounds it to the nearest layout unit, the layout rounds it up, so they are at most one unit (1/60 of a CSS pixel at this scale) apart.
The expectation is the same on Windows and Linux: what retail reads on Windows.

THE OPTICAL SIZES. The families of one variable font, one per range of the ``opsz`` axis ("Sitka Small", "Segoe UI Variable Text"), asked
at four sizes. Retail is read several times in the run and ours must be one of the answers retail gave: no tolerance is written here.

Both are read after retail's font loader has run (a name that is a family plus a space and more starts it), the state ours answers in.
"""
from __future__ import annotations

import http.server
import sys
import threading
from typing import Any, Dict

import pytest
from _font_loader import LOCAL_JS, load_fonts, read
from _font_names import bundle_manifest, synthetic_bold_families
from _retail_record import check_the_fonts_of_this_windows, keep_reading, kept, ours_alone, record_for
from _retail_reference import Driver, run_retail_twin
from _stock_twin import BrokenControl

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
ONE_FACE = ["Impact", "Lucida Console", "Lucida Sans Unicode", "Sylfaen", "MV Boli", "Gabriola"]
BOLD_SIZES = [12, 24, 48]
OPTICAL = ["Sitka Small", "Sitka Text", "Sitka Display", "Segoe UI Variable Small", "Segoe UI Variable Text", "Segoe UI Variable Display"]
OPTICAL_SIZES = [8, 16, 36, 72]
RETAIL_READS = 5
RECORD = "synthetic_bold_retail_162"
#: One layout unit in CSS pixels at a scale of 1: how far the canvas width (rounded) and the layout width (rounded up) of one advance can be.
LAYOUT_UNIT = 1 / 60

PAGE = """<!doctype html><meta charset="utf-8"><title>synthetic bold</title><body><script>
window.result = null;
const TEXT = "mmmmwwwwlli01 AVATo.fi";
__LOCAL_JS__
function width(font) {
  const x = document.createElement("canvas").getContext("2d");
  x.font = font;
  return x.measureText(TEXT).width;
}
function drawn(font, size) {
  const c = document.createElement("canvas");
  c.width = size * 24;
  c.height = size * 3;
  const x = c.getContext("2d");
  x.font = font;
  x.fillText(TEXT, 4, size * 2);
  let hash = 2166136261, ink = 0;
  const data = x.getImageData(0, 0, c.width, c.height).data;
  for (let i = 0; i < data.length; i++) {
    hash = Math.imul(hash ^ data[i], 16777619) >>> 0;
    if (i % 4 === 3 && data[i]) ink++;
  }
  return [hash, ink];
}
function laid(font) {
  const span = document.createElement("span");
  span.style.cssText = "position:absolute;white-space:nowrap";
  span.style.font = font;
  span.textContent = TEXT;
  document.body.appendChild(span);
  const widths = [span.offsetWidth, span.getBoundingClientRect().width];
  span.remove();
  return widths;
}
window.readPresence = async (families, size) => {
  const out = {};
  for (const family of families) {
    const font = size + 'px "' + family + '", monospace';
    out[family] = width(font) !== width(size + "px monospace") && laid(font)[1] !== laid(size + "px monospace")[1];
  }
  window.result = out;
};
window.readBold = async (families, sizes) => {
  window.result = null;
  const out = {};
  for (const family of families) {
    for (const size of sizes) {
      for (const weight of [400, 700]) {
        const font = weight + " " + size + 'px "' + family + '", monospace';
        out[family + " / " + size + " / " + weight] = [width(font), ...drawn(font, size), ...laid(font)];
      }
    }
  }
  window.result = out;
};
window.readOptical = async (families, sizes) => {
  window.result = null;
  const out = {};
  for (const family of families) {
    for (const size of sizes) out[family + " / " + size] = width(size + 'px "' + family + '", monospace');
  }
  window.result = out;
};
</script>""".replace("__LOCAL_JS__", LOCAL_JS)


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


def _measure(driver: Driver, url: str) -> Dict[str, Any]:
    driver.goto(url)
    load_fonts(driver)
    reads = RETAIL_READS if driver.kind == "retail" else 1
    present = read(driver, "readPresence", ONE_FACE + OPTICAL, 72)
    return {"scales": driver.scales(), "present": present, "bold": read(driver, "readBold", ONE_FACE, BOLD_SIZES),
            "optical": [read(driver, "readOptical", OPTICAL, OPTICAL_SIZES) for _ in range(reads)]}


def _reading(measured: Dict[str, Any]) -> Dict[str, Any]:
    return {k: measured[k] for k in ("present", "bold", "optical")}


def _same(record: Dict[str, Any], live: Dict[str, Any]) -> bool:
    """The optical sizes of retail change between reads: the record and the live reads must share an answer for each of them."""
    return (record["present"], record["bold"]) == (live["present"], live["bold"]) and all(
        {read[k] for read in record["optical"]} & {read[k] for read in live["optical"]} for k in live["optical"][0])


def _apart(bold: Dict[str, Any]) -> Dict[str, Any]:
    """The readings whose layout width is not the canvas width or one layout unit above it (the floats of the page are single precision)."""
    return {k: (v[0], v[4]) for k, v in bold.items() if not -1e-4 <= v[4] - v[0] <= LAYOUT_UNIT + 1e-4}


def test_the_synthetic_bold_and_the_optical_sizes_are_those_of_retail(firefox_binary, monkeypatch, page_url):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    if sys.platform == "win32":
        fonts = check_the_fonts_of_this_windows(firefox_binary)
        retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _measure(driver, page_url), warm_measure=True,
                                       warm_holds=lambda before, now: (before["present"], before["bold"]) == (now["present"], now["bold"]))     # the optical sizes change by themselves (_same)
        keep_reading(RECORD, fonts, _reading(retail))
        stale = kept(RECORD)
        assert stale is None or _same(stale["reading"], _reading(retail)), "tests/data/%s.json is not what retail reads here: take the file of this run's evidence" % RECORD
    else:
        retail, ours = record_for(RECORD, firefox_binary), ours_alone(CASE, firefox_binary, lambda driver: _measure(driver, page_url))

    # Known-bad control: a family retail does not have would be the monospace fallback on both sides, equal and meaningless.
    absent = [family for family, present in retail["present"].items() if not present]
    if absent:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail draws these families as monospace: %r" % absent)

    bold = retail["bold"]
    assert len(bold) == len(ONE_FACE) * len(BOLD_SIZES) * 2, "retail answered %d readings" % len(bold)
    # Known-bad control: if 700 drew as 400 on retail, the family has no bold to compare and the reading is void.
    same = [k for k, v in bold.items() if k.endswith(" / 700") and v[:3] == bold[k[:-3] + "400"][:3]]
    assert not same, "retail draws 700 as 400, the families or the reading are wrong: %r" % same
    # Known-bad control: the span is laid out in the font the canvas measured, one advance for both.
    apart = _apart(bold)
    if apart:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: on retail the canvas and the layout widths are not of one advance ([canvas, layout]): %r" % apart)
    # Known-bad control: the families have no bold face, so their 700 is a synthesized bold.
    assert synthetic_bold_families(bundle_manifest(), ONE_FACE) == ONE_FACE, "a family of ONE_FACE has a bold face in the manifest"
    apart = _apart(ours["bold"])
    assert not apart, "the canvas and the layout widths of ours are not of one advance ([canvas, layout]): %r" % apart
    differing = {k: (v, ours["bold"].get(k)) for k, v in bold.items() if v != ours["bold"].get(k)}
    assert not differing, "%d readings differ from retail ([canvas width, pixel hash, inked pixels, offsetWidth, layout width] retail, ours): %r" % (len(differing), differing)

    seen = {k: {read[k] for read in retail["optical"]} for k in retail["optical"][0]}
    unstable = {k: sorted(v) for k, v in seen.items() if len(v) > 1}
    print("optical sizes: %d of %d readings of retail changed across %d reads: %r" % (len(unstable), len(seen), RETAIL_READS, unstable))
    outside = {k: (sorted(v), ours["optical"][0].get(k)) for k, v in seen.items() if ours["optical"][0].get(k) not in v}
    assert not outside, "%d optical readings are none of retail's (retail, ours): %r" % (len(outside), outside)
