"""The canvas metrics of every family of the Windows set, in its four styles, are those of retail Firefox 159 on the same machine.

WHAT A PAGE READS: ``measureText`` of a Latin string (width and the four ``actualBoundingBox*``) and of "Hg" (``fontBoundingBoxAscent`` and ``fontBoundingBoxDescent``). Bold asked of a family with no
bold face is synthesized: retail draws it with DirectWrite's bold simulation, and a bundled face treated as a web font is drawn with Gecko's double strike instead, which a page reads in the bold
metrics. The vertical metrics of a face whose font asks for the typographic ones are read in ``fontBoundingBox*``. Only retail's answer is the expectation.

The string is Latin on purpose: the face that draws a character the family does not have is another question, compared by its own test. Pixel hashes are not compared here: two runs of the same retail
gave different pixels for the same text, and the cause is not known.

Retail must run on a Windows with the fonts of the reference (the job runs on windows-11-arm).
"""
from __future__ import annotations

import http.server
import json
import threading
from typing import Any, Dict

import pytest
from _font_families import FAMILIES
from _retail_reference import Driver, run_retail_twin
from _stock_twin import BrokenControl
from _waits import wait_until

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
STYLES = {"regular": "", "bold": "bold ", "italic": "italic ", "bold italic": "italic bold "}

PAGE = """<!doctype html><meta charset="utf-8"><title>text metrics</title><body><script>
window.result = null;
window.readMetrics = async (families, styles) => {
  window.result = null;
  // A name that is a family plus a space and more starts retail's font loader; ours answers as after it.
  const s = document.createElement("span");
  s.style.fontFamily = '"Arial Nome"';
  s.textContent = "a";
  document.body.appendChild(s);
  s.getBoundingClientRect();
  await new Promise(r => setTimeout(r, 4000));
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


def _measure(driver: Driver, url: str) -> Dict[str, Any]:
    driver.goto(url)
    driver.eval("(window.readMetrics(%s, %s), 1)" % (json.dumps(FAMILIES), json.dumps(STYLES)))
    if not wait_until(lambda: driver.eval("window.result !== null"), 120, lambda: driver.wait_for_timeout(200)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the metrics did not end on %s" % driver.kind)
    return {"scales": driver.scales(), "metrics": driver.eval("window.result")}


def test_the_text_metrics_are_those_of_retail(firefox_binary, monkeypatch, page_url):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _measure(driver, page_url))

    assert len(retail["metrics"]) == len(FAMILIES) * len(STYLES), "retail answered %d of %d" % (len(retail["metrics"]), len(FAMILIES) * len(STYLES))
    differing = {k: (v, ours["metrics"].get(k)) for k, v in retail["metrics"].items() if v != ours["metrics"].get(k)}
    assert not differing, ("%d of %d family/style metrics differ from retail ([width, actual ascent, actual descent, actual left, actual right, font ascent, font descent] retail, ours): %r"
                           % (len(differing), len(retail["metrics"]), differing))
