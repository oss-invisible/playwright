"""The canvas metrics of every family of the Windows set, in its four styles, are those of retail Firefox 159 on the same machine.

WHAT A PAGE READS: ``measureText`` of a Latin string (width and the four ``actualBoundingBox*``) and of "Hg" (``fontBoundingBoxAscent`` and ``fontBoundingBoxDescent``). Bold asked of a family with no
bold face is synthesized: retail draws it with DirectWrite's bold simulation, and a bundled face treated as a web font is drawn with Gecko's double strike instead, which a page reads in the bold
metrics. The vertical metrics of a face whose font asks for the typographic ones are read in ``fontBoundingBox*``. Only retail's answer is the expectation.

The string is Latin on purpose: the face that draws a character the family does not have is another question, compared by its own test. Pixel hashes are not compared here: two runs of the same retail
gave different pixels for the same text, and the cause is not known.

DECLARED, LINUX ONLY (F358, same root as F100): the bold of a family with no bold face is made by FreeType there and by DirectWrite on retail,
so its bold and bold italic metrics differ. The families are found by that rule in the manifest, the test asks that each of those styles
differs (red when one no longer does), and every other style is that of retail. On Windows nothing is declared.

Retail must run on a Windows with the fonts of the reference (the job runs on windows-11-arm).
"""
from __future__ import annotations

import http.server
import sys
import threading
from typing import Any, Dict

import pytest
from _font_families import FAMILIES
from _font_loader import LOCAL_JS, load_fonts, read
from _font_names import bundle_manifest, synthetic_bold_families
from _retail_record import check_the_fonts_of_this_windows, keep_reading, kept, ours_alone, record_for
from _retail_reference import Driver, run_retail_twin

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
STYLES = {"regular": "", "bold": "bold ", "italic": "italic ", "bold italic": "italic bold "}

PAGE = """<!doctype html><meta charset="utf-8"><title>text metrics</title><body><script>
window.result = null;
__LOCAL_JS__window.readMetrics = async (families, styles) => {
  window.result = null;
  const x = document.createElement("canvas").getContext("2d");
  const out = {};
  for (const family of families) {
    for (const [style, css] of Object.entries(styles)) {
      x.font = css + '40px "' + family + '", monospace';
      const t = x.measureText("mmmmwwwwlli01 AVATo.fi");
      const h = x.measureText("Hg");
      out[family + " / " + style] = [t.width, t.actualBoundingBoxAscent, t.actualBoundingBoxDescent, t.actualBoundingBoxLeft, t.actualBoundingBoxRight,
                                     h.fontBoundingBoxAscent, h.fontBoundingBoxDescent];
    }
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
    # A name that is a family plus a space and more starts retail's font loader; ours answers as after it.
    load_fonts(driver)
    return {"scales": driver.scales(), "metrics": read(driver, "readMetrics", FAMILIES, STYLES)}


def _reading(measured: Dict[str, Any]) -> Dict[str, Any]:
    return {"metrics": measured["metrics"]}


def _same(record: Dict[str, Any], live: Dict[str, Any]) -> bool:
    return record == live


def test_the_text_metrics_are_those_of_retail(firefox_binary, monkeypatch, page_url):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    if sys.platform == "win32":
        fonts = check_the_fonts_of_this_windows(firefox_binary)
        retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _measure(driver, page_url))
        keep_reading("text_metrics_retail_159", fonts, _reading(retail))
        stale = kept("text_metrics_retail_159")
        assert stale is None or _same(stale["reading"], _reading(retail)), "tests/data/text_metrics_retail_159.json is not what retail reads here: take the file of this run's evidence"
    else:
        retail, ours = record_for("text_metrics_retail_159", firefox_binary), ours_alone(CASE, firefox_binary, lambda driver: _measure(driver, page_url))

    assert len(retail["metrics"]) == len(FAMILIES) * len(STYLES), "retail answered %d of %d" % (len(retail["metrics"]), len(FAMILIES) * len(STYLES))
    declared = set()
    if sys.platform != "win32":
        declared = {family + " / " + style for family in synthetic_bold_families(bundle_manifest(), FAMILIES) for style in ("bold", "bold italic")}
        assert declared, "no family of the set is without a bold face: the rule read nothing"
    gone = sorted(k for k in declared if retail["metrics"][k] == ours["metrics"].get(k))
    assert not gone, "%d synthetic bold styles no longer differ from retail, take them out of the declaration (F358): %r" % (len(gone), gone)
    differing = {k: (v, ours["metrics"].get(k)) for k, v in retail["metrics"].items() if k not in declared and v != ours["metrics"].get(k)}
    assert not differing, ("%d of %d family/style metrics differ from retail ([width, actual ascent, actual descent, actual left, actual right, font ascent, font descent] retail, ours): %r"
                           % (len(differing), len(retail["metrics"]), differing))
