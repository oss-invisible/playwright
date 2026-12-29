"""F554: the two pages, the same for retail Firefox and for our engine. Each writes what it read into body[data-got] when done.
   a: context, <audio>.play() and resume() in the click.
   b: context made at load, resume() in a click 3 s later."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HEAD = """<!doctype html><meta charset=utf-8><button id=go>go</button><script>
const wall = () => performance.timeOrigin + performance.now();
const got = {};
const done = async (ctx) => {
  const again = new AudioContext(), s = performance.now();
  await again.resume();
  got.second = performance.now() - s;
  await new Promise(r => setTimeout(r, 300));
  got.outputLatency = ctx.outputLatency;
  got.rate = ctx.sampleRate;
  got.maxChannels = ctx.destination.maxChannelCount;
  got.currentTime = ctx.currentTime;
  document.body.dataset.got = JSON.stringify(got);
};
"""

A = HEAD + """const wav = () => {
  const rate = 48000, n = rate, b = new DataView(new ArrayBuffer(44 + n * 2));
  const text = (at, s) => { for (let i = 0; i < s.length; i++) b.setUint8(at + i, s.charCodeAt(i)); };
  text(0, 'RIFF'); b.setUint32(4, 36 + n * 2, true); text(8, 'WAVEfmt '); b.setUint32(16, 16, true);
  b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, rate, true); b.setUint32(28, rate * 2, true);
  b.setUint16(32, 2, true); b.setUint16(34, 16, true); text(36, 'data'); b.setUint32(40, n * 2, true);
  return URL.createObjectURL(new Blob([b.buffer], {type: 'audio/wav'}));
};
document.getElementById('go').onclick = () => {
  got.click = wall();
  const t0 = performance.now();
  const ctx = new AudioContext();
  got.made = performance.now() - t0;
  got.stateMade = ctx.state;
  const audio = new Audio(wav());
  audio.onplaying = () => { got.playing = performance.now() - t0; };
  audio.play().then(() => { got.played = performance.now() - t0; }, e => { got.played = String(e); });
  got.asked = performance.now() - t0;
  const t = performance.now();
  ctx.resume().then(() => { got.first = performance.now() - t; return done(ctx); });
};
</script>"""

B = HEAD + """got.load = wall();
const t0 = performance.now();
const ctx = new AudioContext();
got.made = performance.now() - t0;
got.stateMade = ctx.state;
document.getElementById('go').onclick = () => {
  got.click = wall();
  got.stateAtClick = ctx.state;
  got.timeAtClick = ctx.currentTime;
  const t = performance.now();
  ctx.resume().then(() => { got.first = performance.now() - t; return done(ctx); });
};
</script>"""

# seconds between the end of the load and the click
WAIT = {"a": 0.0, "b": 3.0}
PAGES = {"a": A, "b": B}


def serve() -> str:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = PAGES.get(self.path.strip("/"), "").encode("utf-8")
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % server.server_address[1]
