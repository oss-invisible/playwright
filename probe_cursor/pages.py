"""PROBE, never merged: the pages that read the clock of the frames, and their local server.

``/asks?slow=<ms>&after=<ms>``: from the head, until ``after`` ms past load, the page sleeps 300-400 ms (long enough for the frames to stop when nothing draws),
then takes three frames: [time of the ask, before load?, first frame - ask, first callback - ask, second - first, third - second], and one frame asked in the load handler.
``/cadence?slow=<ms>&after=<ms>``: a chain of frames from the head: the intervals before and after load.
With ``slow`` > 0 the load waits for an image the server holds that long.
"""
import base64
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler

import _servers

GIF = base64.b64decode("R0lGODlhAQABAIAAAP///wAAACH5BAEAAAAALAAAAAABAAEAAAICRAEAOw==")

ASKS = """<!doctype html><meta charset=utf-8><title>asks</title>
<script>
window.out = {asks: [], load: null, first: null, fcp: null, visibility: document.visibilityState, done: false};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const frame = () => new Promise(r => requestAnimationFrame(t => r([t, performance.now()])));
addEventListener('load', () => { const at = out.load = performance.now();
  requestAnimationFrame(t => { out.first = [t - at, performance.now() - at]; }); });
(async () => {
  while (out.load === null || performance.now() < out.load + %(after)d) {
    await sleep(300 + Math.random() * 100);
    const at = performance.now(), before = out.load === null, a = await frame(), b = await frame(), c = await frame();
    out.asks.push([at, before, a[0] - at, a[1] - at, b[0] - a[0], c[0] - b[0]]);
  }
  const paint = performance.getEntriesByName('first-contentful-paint')[0];
  out.fcp = paint ? paint.startTime : null;
  out.done = true;
})();
</script><p>asks</p>%(image)s"""

CADENCE = """<!doctype html><meta charset=utf-8><title>cadence</title>
<script>
window.out = {before: [], after: [], load: null, done: false};
addEventListener('load', () => { out.load = performance.now(); });
let last = null;
const tick = t => {
  if (last !== null) (out.load === null ? out.before : out.after).push(t - last);
  last = t;
  if (out.load === null || performance.now() < out.load + %(after)d) requestAnimationFrame(tick); else out.done = true;
};
requestAnimationFrame(tick);
</script><p>cadence</p>%(image)s"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        parts = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(parts.query))
        if parts.path == "/slow":
            time.sleep(int(query.get("ms", "0")) / 1000.0)
            self.answer(200, GIF, "image/gif")
        elif parts.path in ("/asks", "/cadence"):
            slow = int(query.get("slow", "0"))
            image = '<img src="/slow?ms=%d&n=%s" width=1 height=1>' % (slow, time.monotonic_ns()) if slow else ""
            body = (ASKS if parts.path == "/asks" else CADENCE) % {"after": int(query.get("after", "1500")), "image": image}
            self.answer(200, body.encode(), "text/html; charset=utf-8")
        else:
            self.answer(404, b"", "text/plain")

    def answer(self, status, body, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def serve():
    server = _servers.LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % server.server_address[1]
