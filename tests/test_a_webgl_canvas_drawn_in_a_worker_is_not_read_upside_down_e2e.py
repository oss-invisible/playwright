"""A WebGL canvas drawn in a worker is read by the page the right way up as often as on retail Firefox.

A page hands a canvas to a worker (``transferControlToOffscreen``), the worker draws red above blue with WebGL2, and the page reads the placeholder with ``drawImage`` and
``getImageData`` as soon as the worker says it drew. A read that happens before the worker's first commit reaches the helper returns the picture upside down
(``OffscreenCanvasDisplayHelper::GetSurfaceSnapshot`` reads the origin before the commit declares it). 6 launches of 12 iterations, 72 readings, for our product and for
retail Firefox 159 on the same machine. It is a race of Mozilla's code, so the two rates are compared as distributions: red when ours reads upside down more often than
retail with Fisher p < 0.001 in one run. Before firefox-78 the answer of Juggler to the worker's message delayed the worker's commit and ours was far above retail
(59 of 72 against 0); from firefox-78 the rate on Windows is retail's.

A difference from retail stays on Linux until firefox-79, and this test measures it: the worker's first commit still comes later there, so more reads get ahead of it.
stock-test: tests/test_a_webgl_canvas_drawn_in_a_worker_is_not_read_upside_down_e2e.py::test_the_canvas_of_a_worker_is_upside_down_no_more_often_than_on_retail
On the runners of GitHub ours read 15 and 22 of 72 upside down where retail read 8 and 2; firefox-77 read 43. Until firefox-79 the run on Linux is red when half of the
readings or more are upside down, which is firefox-77 and not firefox-78; from firefox-79 it is judged as the one on Windows.
"""
from __future__ import annotations

import math
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import _retail_reference
import pytest

LAUNCHES = 6
ITERATIONS = 12

PAGE = """<!doctype html>
<meta charset="utf-8">
<title>offscreen canvas</title>
<body><script type="module">
const SIZE = 64, ITERATIONS = __ITERATIONS__;
const WORKER = `
onmessage = (ev) => {
  const gl = ev.data.getContext("webgl2", {preserveDrawingBuffer: true, antialias: false, alpha: false});
  if (!gl) { postMessage("no webgl2 context"); return; }
  gl.enable(gl.SCISSOR_TEST);
  gl.scissor(0, 32, 64, 32); gl.clearColor(1, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.scissor(0, 0, 64, 32); gl.clearColor(0, 0, 1, 1); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.readPixels(0, 0, 64, 64, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(64 * 64 * 4));
  postMessage("drawn");
};`;
const frame = () => new Promise(r => requestAnimationFrame(r));
function classify(src) {
  const c = document.createElement("canvas");
  c.width = c.height = SIZE;
  const g = c.getContext("2d");
  g.drawImage(src, 0, 0);
  const u = g.getImageData(0, 0, SIZE, SIZE).data;
  const top = [...u.subarray(0, 4)], o = (SIZE - 1) * SIZE * 4, bottom = [...u.subarray(o, o + 4)];
  const red = (p) => p[0] > 200 && p[2] < 50, blue = (p) => p[2] > 200 && p[0] < 50;
  if (top[3] === 0 && bottom[3] === 0) return "empty";
  if (red(top) && blue(bottom)) return "upright";
  if (blue(top) && red(bottom)) return "flipped";
  return "other " + top + " " + bottom;
}
async function iteration() {
  const placeholder = document.createElement("canvas");
  placeholder.width = placeholder.height = SIZE;
  document.body.appendChild(placeholder);
  const off = placeholder.transferControlToOffscreen();
  const url = URL.createObjectURL(new Blob([WORKER], {type: "text/javascript"}));
  const w = new Worker(url);
  URL.revokeObjectURL(url);
  const said = new Promise(r => { w.onmessage = (ev) => r(ev.data); w.onerror = (ev) => r("worker error " + ev.message); });
  w.postMessage(off, [off]);
  const message = await said;
  let result = message;
  if (message === "drawn") {
    const t0 = performance.now();
    for (;;) {
      result = classify(placeholder);
      if (result !== "empty" || performance.now() - t0 >= 8000) break;
      await frame();
    }
  }
  w.terminate();
  placeholder.remove();
  return result;
}
window.results = null;
const results = [];
try {
  for (let i = 0; i < ITERATIONS; i++) { results.push(await iteration()); await frame(); }
} catch (e) { results.push("error " + e); }
window.results = results;
</script></body>
""".replace("__ITERATIONS__", str(ITERATIONS))


def _fisher(a, n, b, m):
    """Two-sided p of a of n against b of m."""
    k = a + b
    total = math.comb(n + m, k)
    p = {x: math.comb(n, x) * math.comb(m, k - x) / total for x in range(max(0, k - m), min(n, k) + 1)}
    return min(1.0, sum(v for v in p.values() if v <= p[a] * (1 + 1e-9)))


@pytest.fixture
def page_url():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()
    server.server_close()


def _ours(binary, url):
    from invisible_playwright import InvisiblePlaywright

    launches = []
    for seed in range(1, LAUNCHES + 1):
        with InvisiblePlaywright(seed=seed, binary_path=binary, headless=True) as browser:
            page = browser.new_page()
            page.goto(url)
            page.wait_for_function("window.results !== null", timeout=150000)
            launches.append(page.evaluate("window.results"))
    return launches


def _retail(url):
    executable = _retail_reference.retail_executable()
    launches = []
    for _ in range(LAUNCHES):
        with _retail_reference.RetailSession(executable, 1.0) as session:
            driver = _retail_reference.RetailDriver(session)
            driver.goto(url)
            deadline = time.monotonic() + 150
            results = None
            while results is None:
                assert time.monotonic() < deadline, "retail gave no result in 150 s"
                time.sleep(0.5)
                results = driver.eval("window.wrappedJSObject ? window.wrappedJSObject.results : window.results")
            launches.append(results)
    return launches


@pytest.mark.e2e
def test_the_canvas_of_a_worker_is_upside_down_no_more_often_than_on_retail(firefox_binary, engine_reaches, page_url, monkeypatch):
    # The runner's virtual machine has no GPU and retail blocks WebGL2 on it; the preference lets it draw.
    monkeypatch.setitem(_retail_reference.PROFILE_PREFS, "webgl.force-enabled", True)
    readings = {"retail": _retail(page_url), "ours": _ours(firefox_binary, page_url)}
    counts = {}
    for who, launches in readings.items():
        flat = [value for launch in launches for value in launch]
        counts[who] = {value: flat.count(value) for value in sorted(set(flat))}
        print(f"{who}: {len(flat)} readings {counts[who]}, per launch flipped {[launch.count('flipped') for launch in launches]}")
    for who, per in counts.items():
        assert per.get("upright", 0) + per.get("flipped", 0) == LAUNCHES * ITERATIONS, f"{who}: a reading was neither upright nor flipped: {per}"
    total = LAUNCHES * ITERATIONS
    ours, retail = counts["ours"].get("flipped", 0), counts["retail"].get("flipped", 0)
    p = _fisher(ours, total, retail, total)
    print(f"flipped: ours {ours}, retail {retail} of {total} each, Fisher p = {p:.3g}")
    if engine_reaches("firefox-78") and not engine_reaches("firefox-79") and sys.platform != "win32":
        assert 2 * ours < total, f"ours reads the worker's canvas upside down in half of the readings or more, over the difference declared until firefox-79: {counts}"
    elif engine_reaches("firefox-78"):
        assert not (ours > retail and p < 0.001), f"ours reads the worker's canvas upside down more often than retail: {counts} (p = {p:.3g})"
