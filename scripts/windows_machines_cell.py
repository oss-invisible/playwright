"""One cell of the "different Windows computers" matrix: the same seed, launched twice, read by a local page.

    python scripts/windows_machines_cell.py --binary FF --cell NAME --out DIR

Writes DIR/NAME.json with what the page read in both launches; scripts/windows_machines_compare.py compares the cells.
"""
import argparse
import http.server
import json
import os
import platform
import threading

from invisible_playwright import InvisiblePlaywright

SEED = 4242

PAGE = b"<!doctype html><meta charset=utf-8><title>cell</title><h1>local page</h1>"

READ = r"""async () => {
  const sha = async data => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', data)))
    .map(b => b.toString(16).padStart(2, '0')).join('');
  const out = {};
  const pick = (o, names) => Object.fromEntries(names.map(n => [n, o[n]]));
  out.navigator = pick(navigator, ['userAgent', 'platform', 'oscpu', 'appVersion', 'hardwareConcurrency', 'language',
    'languages', 'maxTouchPoints', 'doNotTrack', 'cookieEnabled', 'webdriver', 'pdfViewerEnabled']);
  out.screen = pick(screen, ['width', 'height', 'availWidth', 'availHeight', 'availLeft', 'availTop', 'colorDepth', 'pixelDepth']);
  out.window = pick(window, ['innerWidth', 'innerHeight', 'outerWidth', 'outerHeight', 'screenX', 'screenY', 'devicePixelRatio']);
  out.media = ['(prefers-color-scheme: dark)', '(prefers-reduced-motion: reduce)', '(forced-colors: active)', '(pointer: fine)',
    '(any-pointer: coarse)', '(hover: hover)', '(color-gamut: p3)', '(dynamic-range: high)', '(inverted-colors: inverted)']
    .map(q => q + ' ' + matchMedia(q).matches);
  out.intl = {date: Intl.DateTimeFormat().resolvedOptions(), number: Intl.NumberFormat().resolvedOptions().locale,
    offset: new Date(Date.UTC(2020, 6, 1)).getTimezoneOffset(), text: new Date(0).toString()};
  out.math = [Math.tan(-1e300), Math.acos(0.5), Math.exp(100), Math.cbrt(Math.PI), Math.log1p(10)].map(String);
  const c = document.createElement('canvas');
  c.width = 300; c.height = 80;
  const x = c.getContext('2d');
  out.fonts = ['Arial', 'Segoe UI', 'Times New Roman', 'Consolas', 'Calibri', 'MS Gothic', 'no such family'].map(f => {
    x.font = '32px "' + f + '", monospace';
    return f + ' ' + x.measureText('mmmmmmmmmmlli Ww 0123 éαж漢').width;
  });
  x.fillStyle = '#f60'; x.fillRect(10, 10, 100, 40);
  x.font = '18px Arial'; x.fillStyle = '#069'; x.fillText('Cell text 0123 \u{1F600}', 4, 40);
  x.beginPath(); x.arc(200, 40, 30, 0, 5); x.stroke();
  out.canvas = await sha(x.getImageData(0, 0, c.width, c.height).data);
  // Firefox ends the PNG of a page served over HTTP with a `deBG` chunk that differs from one launch to the next, so it is left out of the file's hash.
  const png = Uint8Array.from(atob(c.toDataURL().split(',')[1]), ch => ch.charCodeAt(0));
  const kept = [];
  for (let at = 8; at < png.length;) {
    const end = at + 12 + new DataView(png.buffer).getUint32(at);
    if (String.fromCharCode(...png.subarray(at + 4, at + 8)) !== 'deBG') kept.push(...png.subarray(at, end));
    at = end;
  }
  out.canvasPng = await sha(new Uint8Array(kept));
  for (const kind of ['webgl', 'webgl2']) {
    const g = document.createElement('canvas').getContext(kind);
    if (!g) { out[kind] = null; continue; }
    const debug = g.getExtension('WEBGL_debug_renderer_info');
    const program = g.createProgram();
    for (const [type, source] of [[g.VERTEX_SHADER, 'attribute vec2 p;void main(){gl_Position=vec4(p,0,1);}'],
      [g.FRAGMENT_SHADER, 'precision mediump float;void main(){gl_FragColor=vec4(sin(gl_FragCoord.x*0.7),0.3,cos(gl_FragCoord.y),1);}']]) {
      const shader = g.createShader(type);
      g.shaderSource(shader, source); g.compileShader(shader); g.attachShader(program, shader);
    }
    g.linkProgram(program); g.useProgram(program);
    g.bindBuffer(g.ARRAY_BUFFER, g.createBuffer());
    g.bufferData(g.ARRAY_BUFFER, new Float32Array([-0.9, -0.8, 0.95, -0.7, 0.1, 0.9]), g.STATIC_DRAW);
    g.enableVertexAttribArray(0);
    g.vertexAttribPointer(0, 2, g.FLOAT, false, 0, 0);
    g.drawArrays(g.TRIANGLES, 0, 3);
    const pixels = new Uint8Array(300 * 150 * 4);
    g.readPixels(0, 0, 300, 150, g.RGBA, g.UNSIGNED_BYTE, pixels);
    out[kind] = {vendor: debug && g.getParameter(debug.UNMASKED_VENDOR_WEBGL),
      renderer: debug && g.getParameter(debug.UNMASKED_RENDERER_WEBGL),
      limits: ['MAX_TEXTURE_SIZE', 'MAX_VIEWPORT_DIMS', 'MAX_VARYING_VECTORS', 'MAX_FRAGMENT_UNIFORM_VECTORS', 'ALIASED_LINE_WIDTH_RANGE']
        .map(n => { const v = g.getParameter(g[n]); return n + ' ' + (v && v.length ? Array.from(v).join(',') : v); }),
      extensions: g.getSupportedExtensions(), image: await sha(pixels)};
  }
  const audio = new OfflineAudioContext(1, 44100, 44100);
  const osc = audio.createOscillator(), comp = audio.createDynamicsCompressor();
  osc.type = 'triangle'; osc.frequency.value = 10000; osc.connect(comp); comp.connect(audio.destination); osc.start(0);
  out.audio = await sha((await audio.startRendering()).getChannelData(0).buffer);
  let voices = speechSynthesis.getVoices();
  if (!voices.length) {
    await new Promise(done => { speechSynthesis.onvoiceschanged = done; setTimeout(done, 5000); });
    voices = speechSynthesis.getVoices();
  }
  out.voices = voices.map(v => [v.name, v.lang, v.default, v.localService].join(' '));
  out.devices = (await navigator.mediaDevices.enumerateDevices()).map(d => d.kind);
  out.quota = (await navigator.storage.estimate()).quota;
  return out;
}"""


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def read_once(binary, url):
    with InvisiblePlaywright(seed=SEED, binary_path=binary, humanize=False, headless=False,
                             timezone="America/New_York", locale="en-US") as browser:
        page = browser.new_page()
        page.goto(url)
        return page.evaluate(READ)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_port
    runs = [read_once(args.binary, url) for _ in range(2)]
    os.makedirs(args.out, exist_ok=True)
    host = "%s %s" % (platform.system(), platform.version())
    with open(os.path.join(args.out, args.cell + ".json"), "w", encoding="utf-8") as handle:
        json.dump({"cell": args.cell, "host": host, "runs": runs}, handle, indent=1, sort_keys=True)
    print("cell %s on %s: %d launches read" % (args.cell, host, len(runs)))


if __name__ == "__main__":
    main()
