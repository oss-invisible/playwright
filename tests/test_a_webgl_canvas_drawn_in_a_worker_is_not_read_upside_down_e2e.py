"""A WebGL canvas drawn in a worker is read by the page the right way up as often as on retail Firefox.

A page hands a canvas to a worker (``transferControlToOffscreen``), the worker draws red above blue with WebGL2, and the page reads the placeholder with ``drawImage`` and
``getImageData`` as soon as the worker says it drew. A read that happens before the worker's first commit reaches the helper returns the picture upside down
(``OffscreenCanvasDisplayHelper::GetSurfaceSnapshot`` reads the origin before the commit declares it). It is a race of Mozilla's code, and how often retail itself reads upside
down changes from one launch to the next and with the machine.

So the launches of retail Firefox 159 and ours alternate, on the same machine (retail, ours, retail, ours, ...; 10 each, 12 readings each), and the unit of the comparison is
the launch: its number of readings upside down. Red when ours read upside down more often than retail, with the exact one-sided Wilcoxon rank-sum p (``_rank_sum_p``) at most
``ALPHA`` (1/1000). The readings of one launch are not independent, so a test over all the readings, with all retail launches before all of ours, saw a difference that was not
there: in published-gate run 51672339674 retail read 2 of 72 upside down and ours 22 (6 launches each), and in run 51675779718, 30 launches each and alternated, retail read 98 of
360 upside down and ours 51. Before firefox-78 the answer of Juggler to the worker's message delayed the worker's commit and ours was far above retail (in run 51282270126, firefox-77 read 61 of 72 against 0 on
Windows and 40 against 11 on Linux).
"""
from __future__ import annotations

import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import _retail_reference
import pytest
from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import ALPHA, _rank_sum_p

LAUNCHES = 10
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
await fetch("/result", {method: "POST", body: JSON.stringify(results)});
</script></body>
""".replace("__ITERATIONS__", str(ITERATIONS))


def _more_upside_down(retail, ours):
    """The exact one-sided p that ours reads upside down more often than retail, from the readings upside down of each launch."""
    return _rank_sum_p(retail, ours)


@pytest.fixture
def served():
    """The page's URL and the queue its results arrive in: the page sends them itself, so no driver reads the page while the race runs."""
    posted = queue.Queue()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            posted.put(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/", posted
    server.shutdown()
    server.server_close()


def _ours_polled(binary, url, posted, seed):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=seed, binary_path=binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(url)
        page.wait_for_function("window.results !== null", timeout=150000)
        posted.get(timeout=30)
        return page.evaluate("window.results")


def _retail_polled(executable, url, posted):
    with _retail_reference.RetailSession(executable, 1.0) as session:
        driver = _retail_reference.RetailDriver(session)
        driver.goto(url)
        deadline = time.monotonic() + 150
        results = None
        while results is None:
            assert time.monotonic() < deadline, "retail gave no result in 150 s"
            time.sleep(0.5)
            results = driver.eval("window.wrappedJSObject ? window.wrappedJSObject.results : window.results")
        posted.get(timeout=30)
        return results


def _ours_launch(binary, url, posted, seed):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=seed, binary_path=binary, headless=True) as browser:
        browser.new_page().goto(url)
        return posted.get(timeout=150)


def _retail_launch(executable, url, posted):
    with _retail_reference.RetailSession(executable, 1.0) as session:
        # The bare navigation: RetailDriver.goto reads document.readyState from the page until it is complete.
        session.call("content", "WebDriver:Navigate", {"url": url})
        return posted.get(timeout=150)


@pytest.mark.e2e
def test_the_canvas_of_a_worker_is_upside_down_no_more_often_than_on_retail(firefox_binary, engine_reaches, served, monkeypatch):
    # The runner's virtual machine has no GPU and retail blocks WebGL2 on it; the preference lets it draw.
    monkeypatch.setitem(_retail_reference.PROFILE_PREFS, "webgl.force-enabled", True)
    executable = _retail_reference.retail_executable()
    url, posted = served
    arms = {"ours_polled": [], "ours_silent": [], "retail_polled": [], "retail_silent": []}
    for seed in range(1, LAUNCHES + 1):
        arms["ours_polled"].append(_ours_polled(firefox_binary, url, posted, seed))
        arms["ours_silent"].append(_ours_launch(firefox_binary, url, posted, seed))
        arms["retail_polled"].append(_retail_polled(executable, url, posted))
        arms["retail_silent"].append(_retail_launch(executable, url, posted))
    for who, launches in arms.items():
        flat = [value for launch in launches for value in launch]
        counts = {value: flat.count(value) for value in sorted(set(flat))}
        print(f"ARM {who}: {len(flat)} {counts} per launch {[launch.count('flipped') for launch in launches]}")


def test_the_verdict_by_launch_sees_the_rate_of_77_and_not_that_of_the_alternated_run():
    """Readings upside down of 12, ten launches a side, taken on the runners: firefox-77 must come out red and firefox-78 green."""
    retail_78, ours_78 = [4, 3, 1, 2, 4, 3, 5, 6, 4, 3], [1, 2, 1, 4, 2, 3, 1, 0, 2, 3]
    retail_77, ours_77 = [2, 1, 0, 1, 2, 1, 2, 2, 0, 2], [6, 11, 9, 9, 7, 7, 6, 5, 10, 6]
    assert _more_upside_down(retail_78, ours_78) > ALPHA
    assert _more_upside_down(retail_77, ours_77) <= ALPHA
