"""A WebGL canvas drawn in a worker is read by the page the right way up as often as on retail Firefox.

A page hands a canvas to a worker (``transferControlToOffscreen``), the worker draws red above blue with WebGL2, and the page reads the placeholder with ``drawImage`` and
``getImageData`` as soon as the worker says it drew. A read that happens before the worker's first commit reaches the helper returns the picture upside down
(``OffscreenCanvasDisplayHelper::GetSurfaceSnapshot`` reads the origin before the commit declares it). 6 launches of 12 iterations, 72 readings, for our product and for
retail Firefox 159 on the same machine: ours must not read upside down more often than retail does.
"""
from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import _retail_reference

LAUNCHES = 6
ITERATIONS = 12

PAGE = """<!doctype html>
<meta charset="utf-8">
<title>offscreen canvas</title>
<body><script type="module">
const SIZE = 64, ITERATIONS = %d;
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
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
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
      await sleep(100);
    }
  }
  w.terminate();
  placeholder.remove();
  return result;
}
window.results = null;
const results = [];
try {
  for (let i = 0; i < ITERATIONS; i++) { results.push(await iteration()); await sleep(50); }
} catch (e) { results.push("error " + e); }
window.results = results;
</script></body>
""" % ITERATIONS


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
    yield "http://127.0.0.1:%d/" % server.server_address[1]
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
def test_the_canvas_of_a_worker_is_upside_down_no_more_often_than_on_retail(firefox_binary, page_url, monkeypatch):
    # The runner's virtual machine has no GPU and retail blocks WebGL2 on it; the preference lets it draw.
    monkeypatch.setitem(_retail_reference.PROFILE_PREFS, "webgl.force-enabled", True)
    readings = {"retail": _retail(page_url), "ours": _ours(firefox_binary, page_url)}
    counts = {}
    for who, launches in readings.items():
        flat = [value for launch in launches for value in launch]
        counts[who] = {value: flat.count(value) for value in sorted(set(flat))}
        print("%s: %d readings %s, per launch flipped %s" % (who, len(flat), counts[who], [launch.count("flipped") for launch in launches]))
    out = os.environ.get("F125_EVIDENCE")
    if out:
        Path(out).write_text(json.dumps({"counts": counts, "readings": readings}, indent=1), encoding="utf-8")
    for who, per in counts.items():
        assert per.get("upright", 0) + per.get("flipped", 0) == LAUNCHES * ITERATIONS, "%s: a reading was neither upright nor flipped: %s" % (who, per)
    assert counts["ours"].get("flipped", 0) <= counts["retail"].get("flipped", 0), counts
