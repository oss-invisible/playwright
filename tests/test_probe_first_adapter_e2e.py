"""PROBE, not for merge: the time of the first and second `requestAdapter` of a new browser, ours against the retail Firefox 159 of the same job."""
from __future__ import annotations

import json
import threading
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from _retail_reference import RetailSession, retail_executable

pytestmark = pytest.mark.e2e

SESSIONS = 5

PAGE = """<!doctype html><meta charset=utf-8><body><script>
setTimeout(async () => {
  const times = [];
  for (let i = 0; i < 3; i++) {
    const t = performance.now();
    let got;
    try { got = !navigator.gpu ? 'no gpu' : (await navigator.gpu.requestAdapter()) ? 'adapter' : 'null'; } catch (e) { got = e.name; }
    times.push([Math.round((performance.now() - t) * 10) / 10, got]);
  }
  document.body.dataset.result = JSON.stringify(times);
}, 1000);
</script>"""


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_first_request_adapter_takes_what_it_takes_on_retail(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://localhost:%d/" % server.server_address[1]
    ours, retail = [], []
    for _ in range(SESSIONS):
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_page()
            page.goto(url)
            page.wait_for_function("() => document.body.dataset.result", timeout=60000)
            ours.append(json.loads(page.evaluate("() => document.body.dataset.result")))
        with RetailSession(retail_executable(), 1.0) as session:
            session.call("content", "WebDriver:Navigate", {"url": url})
            raw = None
            for _ in range(600):
                raw = session.call("content", "WebDriver:ExecuteScript", {"script": "return document.body.dataset.result || null", "args": []})["value"]
                if raw:
                    break
                threading.Event().wait(0.1)
            retail.append(json.loads(raw))
    server.shutdown()
    first = lambda runs: sorted(run[0][0] for run in runs)[SESSIONS // 2]
    report = "P929 ours=%s\nP929 retail=%s\nP929 median first ours=%s retail=%s" % (ours, retail, first(ours), first(retail))
    warnings.warn(report)
    assert [t[1] for t in ours[0]] == [t[1] for t in retail[0]] and abs(first(ours) - first(retail)) <= max(10, first(retail)), report
