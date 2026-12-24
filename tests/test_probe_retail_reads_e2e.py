"""PROBE, not for merge: reads of ours against the retail Firefox 159 of the same job (recursion depth, ArrayBuffer errors, rAF under screencast, screen.* under zoom)."""
from __future__ import annotations

import json
import threading
import time
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from _retail_reference import RetailSession, retail_executable

pytestmark = pytest.mark.e2e

LIMITS = """
function depth() { let d = 0; function f() { d++; f(); } try { f(); } catch (e) { return [d, e.name, e.message]; } }
function buffers() {
  return [2**30, 2**31, 2**32, 2**33, 2**34, 2**34 + 1, 2**35, 2**53].map(n => {
    try { new ArrayBuffer(n); return 'ok'; } catch (e) { return e.name + ': ' + e.message; } });
}
function resizable() {
  return [2**31, 2**34, 2**34 + 1, 2**53].map(n => {
    try { new ArrayBuffer(0, {maxByteLength: n}); return 'ok'; } catch (e) { return e.name + ': ' + e.message; } });
}
function all() { return {depth: [depth(), depth(), depth(), depth(), depth()], buffers: buffers(), resizable: resizable()}; }
"""

PAGE = """<!doctype html><meta charset=utf-8><body><script>
%s
const worker = new Worker(URL.createObjectURL(new Blob([`%s; postMessage(all())`], {type: 'text/javascript'})));
const main = all();
worker.onmessage = e => { document.body.dataset.result = JSON.stringify({main, worker: e.data}); };
</script>""" % (LIMITS, LIMITS)

RESULT = "return document.body.dataset.result || null"

FRAMES = """() => new Promise(done => { const t = []; (function f(now) { t.push(now); if (t.length < 121) requestAnimationFrame(f); else {
  const d = t.slice(1).map((v, i) => v - t[i]).sort((a, b) => a - b);
  done({median: d[60], p95: d[114], visibility: document.visibilityState, focus: document.hasFocus()}); } })(performance.now()); })"""

SCREEN = """() => ({w: screen.width, h: screen.height, aw: screen.availWidth, ah: screen.availHeight, dpr: devicePixelRatio,
  iw: innerWidth, ow: outerWidth, sx: screenX, mq: matchMedia(`(device-width: ${screen.width}px)`).matches,
  mqh: matchMedia(`(device-height: ${screen.height}px)`).matches})"""


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = (PAGE if self.path == "/limits" else "<!doctype html><title>blank</title><p>x</p>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def base():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://localhost:%d" % server.server_address[1]
    server.shutdown()


def _retail_eval(session, script, context="content"):
    return session.call(context, "WebDriver:ExecuteScript", {"script": script, "args": []})["value"]


def _retail_async(session, function):
    script = "const done = arguments[arguments.length - 1]; const w = window.wrappedJSObject || window; w.eval(%s).then(v => done(JSON.stringify(v)));" % json.dumps("(%s)()" % function)
    return json.loads(session.call("content", "WebDriver:ExecuteAsyncScript", {"script": script, "args": []})["value"])


def _ours(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True)


def test_recursion_and_arraybuffer(firefox_binary, base):
    with _ours(firefox_binary) as browser:
        page = browser.new_page()
        page.goto(base + "/limits")
        page.wait_for_function("() => document.body.dataset.result", timeout=60000)
        ours = json.loads(page.evaluate("() => document.body.dataset.result"))
    with RetailSession(retail_executable(), 1.0) as session:
        session.call("content", "WebDriver:Navigate", {"url": base + "/limits"})
        for _ in range(600):
            raw = _retail_eval(session, RESULT)
            if raw:
                break
            time.sleep(0.1)
        retail = json.loads(raw)
    report = "A116 ours=%s\nA116 retail=%s" % (json.dumps(ours), json.dumps(retail))
    warnings.warn(report)
    assert ours == retail, report


def test_frames_under_screencast(firefox_binary, base):
    with _ours(firefox_binary) as browser:
        page = browser.new_page()
        page.goto(base + "/blank")
        off = page.evaluate(FRAMES)
        page.screencast.start(on_frame=lambda frame: None, fps=25)
        on = page.evaluate(FRAMES)
        page.screencast.stop()
    with RetailSession(retail_executable(), 1.0) as session:
        session.call("content", "WebDriver:Navigate", {"url": base + "/blank"})
        retail = _retail_async(session, FRAMES)
    report = "P917 off=%s on=%s retail=%s" % (off, on, retail)
    warnings.warn(report)
    assert on["visibility"] == off["visibility"] == retail["visibility"] and abs(on["median"] - off["median"]) < 2, report


def test_screen_under_zoom(firefox_binary, base):
    with _ours(firefox_binary) as browser:
        page = browser.new_page()
        page.goto(base + "/blank")
        before = page.evaluate(SCREEN)
        for _ in range(3):
            page.keyboard.press("Control+Equal")
        page.wait_for_timeout(2000)
        after = page.evaluate(SCREEN)
    with RetailSession(retail_executable(), 1.0) as session:
        session.call("content", "WebDriver:Navigate", {"url": base + "/blank"})
        retail_before = json.loads(_retail_eval(session, "return JSON.stringify(window.wrappedJSObject.eval(%s))" % json.dumps("(%s)()" % SCREEN)))
        _retail_eval(session, "Services.wm.getMostRecentWindow('navigator:browser').ZoomManager.zoom = %f; return 1" % (before["dpr"] and after["dpr"] / before["dpr"] if after["dpr"] != before["dpr"] else 1.5), "chrome")
        time.sleep(2)
        retail_after = json.loads(_retail_eval(session, "return JSON.stringify(window.wrappedJSObject.eval(%s))" % json.dumps("(%s)()" % SCREEN)))
    report = "B19 ours before=%s after=%s\nB19 retail before=%s after=%s" % (before, after, retail_before, retail_after)
    warnings.warn(report)
    assert after["dpr"] != before["dpr"], "B19 the keys did not zoom ours: " + report
    assert after["mq"] == retail_after["mq"] and after["mqh"] == retail_after["mqh"], report
    for key in ("w", "h", "aw", "ah"):
        assert abs(after[key] * after["dpr"] / before["dpr"] - before[key]) <= 1.5 or retail_after[key] == retail_before[key], report
