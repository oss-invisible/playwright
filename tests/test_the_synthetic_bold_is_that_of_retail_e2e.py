"""The bold of a family that has no bold face, and the optical sizes, are those of retail Firefox on the same Windows.

THE BOLD. Impact, Lucida Console, Lucida Sans Unicode, Sylfaen, MV Boli and Gabriola ship one face, weight 400. A page that asks them at
700 gets a bold that the font library makes (DirectWrite simulation on retail), so the width ``measureText`` gives and the pixels
``fillText`` draws are both readings of how it is made. A 2D canvas of ours reads back what it drew, so the pixels are compared as they are.

THE OPTICAL SIZES. The families of one variable font, one per range of the ``opsz`` axis ("Sitka Small", "Segoe UI Variable Text"), asked
at four sizes. Retail is read several times in the run and ours must be one of the answers retail gave: no tolerance is written here.
Both are read after retail's font loader has run (a name that is a family plus a space and more starts it), the state ours answers in.
"""
from __future__ import annotations

import http.server
import json
import threading
from typing import Any, Dict

import pytest
from _retail_reference import Driver, run_retail_twin
from _stock_twin import BrokenControl
from _waits import wait_until
from test_the_font_names_are_those_of_retail_e2e import LOCAL_NAMES, TRIGGER

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
ONE_FACE = ["Impact", "Lucida Console", "Lucida Sans Unicode", "Sylfaen", "MV Boli", "Gabriola"]
BOLD_SIZES = [12, 24, 48]
OPTICAL = ["Sitka Small", "Sitka Text", "Sitka Display", "Segoe UI Variable Small", "Segoe UI Variable Text", "Segoe UI Variable Display"]
OPTICAL_SIZES = [8, 16, 36, 72]
RETAIL_READS = 5

PAGE = """<!doctype html><meta charset="utf-8"><title>synthetic bold</title><body><script>
window.result = null;
const TEXT = "mmmmwwwwlli01 AVATo.fi";
let id = 0;
async function local(name) {
  const face = new FontFace("f" + (id++), 'local("' + name + '")');
  return face.load().then(() => true, () => false);
}
window.readLocal = async names => {
  window.result = null;
  const out = {};
  for (const n of names) out[n] = await local(n);
  window.result = out;
};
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
window.readPresence = async (families, size) => {
  const out = {};
  for (const family of families) out[family] = width(size + 'px "' + family + '", monospace') !== width(size + "px monospace");
  window.result = out;
};
window.readBold = async (families, sizes) => {
  window.result = null;
  const out = {};
  for (const family of families) {
    for (const size of sizes) {
      for (const weight of [400, 700]) {
        const font = weight + " " + size + 'px "' + family + '", monospace';
        out[family + " / " + size + " / " + weight] = [width(font), ...drawn(font, size)];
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


def _read(driver: Driver, function: str, *args: Any) -> Any:
    driver.eval("(window.result = null, window.%s(%s), 1)" % (function, ", ".join(json.dumps(a) for a in args)))
    if not wait_until(lambda: driver.eval("window.result !== null"), 120, lambda: driver.wait_for_timeout(200)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: %s did not end on %s" % (function, driver.kind))
    return driver.eval("window.result")


def _load_fonts(driver: Driver) -> None:
    """Start retail's font loader and wait until its answers to local() change. Ours never changes: only retail is waited for."""
    before = _read(driver, "readLocal", LOCAL_NAMES)
    driver.eval("(document.body.style.fontFamily = %s, document.body.offsetWidth, 1)" % json.dumps('"%s",monospace' % TRIGGER))
    if driver.kind == "retail" and not wait_until(lambda: _read(driver, "readLocal", LOCAL_NAMES) != before, 30, lambda: driver.wait_for_timeout(500)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail's answers did not change after %r" % TRIGGER)


def _measure(driver: Driver, url: str) -> Dict[str, Any]:
    driver.goto(url)
    _load_fonts(driver)
    reads = RETAIL_READS if driver.kind == "retail" else 1
    present = _read(driver, "readPresence", ONE_FACE + OPTICAL, 72)
    return {"scales": driver.scales(), "present": present, "bold": _read(driver, "readBold", ONE_FACE, BOLD_SIZES),
            "optical": [_read(driver, "readOptical", OPTICAL, OPTICAL_SIZES) for _ in range(reads)]}


def test_the_synthetic_bold_and_the_optical_sizes_are_those_of_retail(firefox_binary, monkeypatch, page_url):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _measure(driver, page_url))

    # Known-bad control: a family retail does not have would be the monospace fallback on both sides, equal and meaningless.
    absent = [family for family, present in retail["present"].items() if not present]
    if absent:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail draws these families as monospace: %r" % absent)

    bold = retail["bold"]
    assert len(bold) == len(ONE_FACE) * len(BOLD_SIZES) * 2, "retail answered %d readings" % len(bold)
    # Known-bad control: if 700 drew as 400 on retail, the family has no bold to compare and the reading is void.
    same = [k for k, v in bold.items() if k.endswith(" / 700") and v == bold[k[:-3] + "400"]]
    assert not same, "retail draws 700 as 400, the families or the reading are wrong: %r" % same
    differing = {k: (v, ours["bold"].get(k)) for k, v in bold.items() if v != ours["bold"].get(k)}
    assert not differing, "%d readings differ from retail ([width, pixel hash, inked pixels] retail, ours): %r" % (len(differing), differing)

    seen = {k: {read[k] for read in retail["optical"]} for k in retail["optical"][0]}
    unstable = {k: sorted(v) for k, v in seen.items() if len(v) > 1}
    print("optical sizes: %d of %d readings of retail changed across %d reads: %r" % (len(unstable), len(seen), RETAIL_READS, unstable))
    outside = {k: (sorted(v), ours["optical"][0].get(k)) for k, v in seen.items() if ours["optical"][0].get(k) not in v}
    assert not outside, "%d optical readings are none of retail's (retail, ours): %r" % (len(outside), outside)
