"""A 2D canvas reads back exactly as it was drawn, as on retail Firefox 151.

The engine changes no byte when a page reads a canvas. Its WebGL noise is inside
the shaders, so it is part of what is drawn (test_webgl_noise_active.py keeps that
side). A 2D canvas, on the page or offscreen, gives the page the pixels it drew, and
a WebGL canvas gives the same pixels by every road. Each property here has its
known-bad:

* The random-pixel test public fingerprinting pages run: 64 random opaque 1x1
  fills on an 8x8 canvas must read back byte for byte. invisible 0.41 changed
  6 of 64; retail 151 changes 0.
* The same grid on an OffscreenCanvas 2D context: its context type is not the
  page canvas's, and a gate that only knew the page's let it through.
* A canvas nobody drew on reads all zeros.
* Two seeds that declare the same display scale and ClearType tuning draw the
  same text canvas: what separates two machines is how they draw, never a
  per-seed change at readback.
* A toDataURL PNG carries the deBG chunk retail 151 writes.
* A WebGL canvas that is not premultiplied (premultipliedAlpha:false, half
  transparent) reads through toDataURL and toBlob exactly what readPixels reads,
  with the WebGL noise on (the engine on, hw_seed > 0) and, as the control, with
  only that noise declared off (zoom.stealth.webgl.interpolator_noise false, the
  same declared GPU and the engine's own GL); the two launches differ by one level
  at most. In both launches, on Linux, the engine's processes map the engine's own
  GL and no libEGL of the host's.

Runs against about:blank and a local http page, no network/proxy. Part of the
e2e release gate.
Run: pytest tests/test_canvas_reads_as_drawn.py -m e2e -v
"""
from __future__ import annotations

import hashlib
import threading
import types

import pytest

from _evidence_on_failure import FailureEvidence
from engine_process_tree import assert_the_gl_is_the_engines_own, gl_maps_of_this_test
from _webgl_unavailable import SECOND_ATTEMPT_AFTER_MS, split_probe, unavailable_message
from invisible_playwright import InvisiblePlaywright

_GRID_JS = """(offscreen) => {
  const c = offscreen ? new OffscreenCanvas(8, 8) : document.createElement('canvas');
  c.width = 8; c.height = 8;
  const x = c.getContext('2d');
  const want = []; let s = 7;
  const rnd = () => (s = (s * 1103515245 + 12345) & 0x7fffffff) % 256;
  for (let y = 0; y < 8; y++) for (let i = 0; i < 8; i++) {
    const p = [rnd(), rnd(), rnd()]; want.push(p);
    x.fillStyle = `rgba(${p[0]},${p[1]},${p[2]},1)`; x.fillRect(i, y, 1, 1);
  }
  const got = x.getImageData(0, 0, 8, 8).data; const bad = [];
  for (let i = 0; i < 64; i++)
    if (got[4*i] !== want[i][0] || got[4*i+1] !== want[i][1] || got[4*i+2] !== want[i][2])
      bad.push([i, want[i], [got[4*i], got[4*i+1], got[4*i+2]]]);
  return bad;
}"""

_BLANK_JS = """() => {
  const c = document.createElement('canvas'); c.width = 8; c.height = 8;
  return Math.max(...c.getContext('2d').getImageData(0, 0, 8, 8).data);
}"""

_TEXT_JS = """() => {
  const c = document.createElement('canvas'); c.width = 240; c.height = 60;
  const x = c.getContext('2d');
  x.textBaseline = 'alphabetic'; x.fillStyle = '#f60'; x.fillRect(100, 1, 62, 20);
  x.fillStyle = '#069'; x.font = '11pt "Times New Roman"';
  x.fillText('Cwm fjordbank gly', 2, 15);
  x.fillStyle = 'rgba(102, 204, 0, 0.2)'; x.font = '18pt Arial';
  x.fillText('Cwm fjordbank gly', 4, 45);
  return Array.from(x.getImageData(0, 0, 240, 60).data);
}"""

#: One display scale and one ClearType key for both seeds, so the only thing
#: left to differ between them is what this file forbids.
_SAME_MACHINE = {"screen.dpr": 1.0, "font.cleartype_gamma": 1800,
                 "font.cleartype_contrast": 100}


def _eval(firefox_binary, seed, js, arg=None, pin=None):
    with InvisiblePlaywright(seed=seed, binary_path=firefox_binary,
                             headless=True, pin=pin) as b:
        p = b.new_context().new_page()
        p.goto("about:blank", timeout=30_000)
        return p.evaluate(js, arg) if arg is not None else p.evaluate(js)


@pytest.mark.e2e
@pytest.mark.parametrize("offscreen", [False, True], ids=["canvas", "offscreen"])
@pytest.mark.parametrize("seed", [1, 2])
def test_random_pixels_read_back_as_drawn(firefox_binary, seed, offscreen):
    bad = _eval(firefox_binary, seed, _GRID_JS, offscreen)
    assert not bad, (
        "%d of 64 pixels read back differently from what was drawn (index, "
        "drawn, read): %s. Retail Firefox never changes a 2D pixel at readback, "
        "and public fingerprinting tests draw exactly this grid" % (len(bad), bad[:5]))


@pytest.mark.e2e
def test_a_canvas_nobody_drew_on_reads_zero(firefox_binary):
    assert _eval(firefox_binary, 3, _BLANK_JS) == 0


_PNG_CHUNKS_JS = """() => {
  const c = document.createElement('canvas'); c.width = 16; c.height = 16;
  const x = c.getContext('2d'); x.fillStyle = '#069'; x.fillRect(2, 2, 9, 7);
  const bin = atob(c.toDataURL().split(',')[1]); const out = []; let i = 8;
  while (i < bin.length) {
    const n = (bin.charCodeAt(i) << 24 | bin.charCodeAt(i + 1) << 16 |
               bin.charCodeAt(i + 2) << 8 | bin.charCodeAt(i + 3)) >>> 0;
    out.push([bin.substr(i + 4, 4), n]); i += 12 + n;
  }
  return out;
}"""


@pytest.fixture
def http_page():
    """A page on a real http origin: the protection keys on the top-level site,
    and about:blank is not a site, so a page there gets no chunk, retail
    included."""
    import http.server
    import threading

    class _Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"<!doctype html><title>canvas</title><p>x"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()


@pytest.mark.e2e
def test_a_png_carries_the_chunk_retail_151_writes(firefox_binary, http_page):
    """Retail 151 ships baseline fingerprinting protection on, and its canvas
    target appends a 16-byte deBG chunk after IDAT to every toDataURL/toBlob PNG
    (measured on signed 151.0, BuildID 20260516144017). A PNG without it is a
    Firefox 151 PNG no real Firefox 151 writes."""
    with InvisiblePlaywright(seed=4, binary_path=firefox_binary, headless=True) as b:
        p = b.new_context().new_page()
        p.goto(http_page, timeout=30_000)
        chunks = p.evaluate(_PNG_CHUNKS_JS)
    names = [name for name, _ in chunks]
    assert ["deBG", 16] in chunks, chunks
    assert names.index("deBG") > names.index("IDAT"), names


@pytest.mark.e2e
def test_two_seeds_on_the_same_machine_draw_the_same_text(firefox_binary):
    a = _eval(firefox_binary, 11, _TEXT_JS, pin=_SAME_MACHINE)
    b = _eval(firefox_binary, 12, _TEXT_JS, pin=_SAME_MACHINE)
    assert hashlib.sha256(bytes(a)).digest() == hashlib.sha256(bytes(b)).digest(), (
        "two seeds declaring the same display scale and ClearType tuning read "
        "different text pixels: something per-seed still changes a 2D canvas")


_NON_PREMULTIPLIED_JS = """async () => {
  const c = document.createElement('canvas'); c.width = 128; c.height = 128;
  const statusMessages = [];
  c.addEventListener('webglcontextcreationerror', e => statusMessages.push(e.statusMessage));
  const gl = c.getContext('webgl', {premultipliedAlpha: false, alpha: true,
                                    preserveDrawingBuffer: true, antialias: true});
  if (!gl) return {unavailable: true, statusMessages,
                   webglInterface: typeof WebGLRenderingContext, webgl2Interface: typeof WebGL2RenderingContext};
  const alpha = 128 / 255;
  const vs = gl.createShader(gl.VERTEX_SHADER);
  gl.shaderSource(vs, 'attribute vec2 p; attribute vec3 c; varying vec3 v;'
    + ' void main(){v=c;gl_Position=vec4(p,0.,1.);}');
  gl.compileShader(vs);
  const fs = gl.createShader(gl.FRAGMENT_SHADER);
  gl.shaderSource(fs, 'precision mediump float; varying vec3 v; void main(){gl_FragColor=vec4(v,'
    + alpha.toFixed(8) + ');}');
  gl.compileShader(fs);
  const pr = gl.createProgram(); gl.attachShader(pr, vs); gl.attachShader(pr, fs);
  gl.linkProgram(pr); gl.useProgram(pr);
  const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(
    [-0.9, -0.8, 1, 0, 0,  0.85, -0.6, 0, 1, 0,  0.1, 0.9, 0, 0, 1]), gl.STATIC_DRAW);
  const pl = gl.getAttribLocation(pr, 'p'), cl = gl.getAttribLocation(pr, 'c');
  gl.enableVertexAttribArray(pl); gl.vertexAttribPointer(pl, 2, gl.FLOAT, false, 20, 0);
  gl.enableVertexAttribArray(cl); gl.vertexAttribPointer(cl, 3, gl.FLOAT, false, 20, 8);
  gl.clearColor(1, 1, 1, alpha); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 3);
  gl.finish();
  const url = c.toDataURL();
  const blob = await new Promise(resolve => c.toBlob(resolve, 'image/png'));
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let binary = '';
  for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
  const read = new Uint8Array(128 * 128 * 4);
  gl.readPixels(0, 0, 128, 128, gl.RGBA, gl.UNSIGNED_BYTE, read);
  let top = '';
  for (let y = 127; y >= 0; y--) top += String.fromCharCode.apply(null, read.subarray(y * 512, (y + 1) * 512));
  return {url, blob: btoa(binary), direct: btoa(top), premultipliedAlpha: gl.getContextAttributes().premultipliedAlpha};
}"""


#: A second attempt at a context, on a fresh canvas, made 2 s after a first one that gave none: it only records (what the page heard, and the
#: renderer if a context exists); the verdict stays the first attempt's.
_SECOND_ATTEMPT_JS = """() => {
  const out = {};
  try {
    const c = document.createElement('canvas'); c.width = 128; c.height = 128;
    const statusMessages = [];
    c.addEventListener('webglcontextcreationerror', e => statusMessages.push(e.statusMessage));
    const gl = c.getContext('webgl', {premultipliedAlpha: false, alpha: true,
                                      preserveDrawingBuffer: true, antialias: true});
    out.statusMessages = statusMessages;
    out.created = !!gl;
    if (gl) {
      out.renderer = gl.getParameter(gl.RENDERER);
      out.vendor = gl.getParameter(gl.VENDOR);
      const info = gl.getExtension('WEBGL_debug_renderer_info');
      if (info) {
        out.unmaskedRenderer = gl.getParameter(info.UNMASKED_RENDERER_WEBGL);
        out.unmaskedVendor = gl.getParameter(info.UNMASKED_VENDOR_WEBGL);
      }
    }
  } catch (e) { out.error = String(e); }
  return out;
}"""


#: A hw_seed no runner has by accident (the engine is on when it is positive). Both launches of the test below keep the engine ON with the
#: same declared GPU, so on the engine's own GL: a launch with hw_seed 0 would run WebGL on the host's Mesa, which a runner may not serve.
_HW_SEED = 12345


def _launch_prefs(noise_on: bool) -> dict:
    """The prefs of one launch of the test below: the engine always on (the same declared GPU, the engine's own GL), with the WebGL noise
    on, or with only the WebGL noise declared off (``zoom.stealth.webgl.interpolator_noise`` false: the shaders as the page wrote them)."""
    prefs = {"zoom.stealth.fpp.hw_seed": _HW_SEED}
    if not noise_on:
        prefs["zoom.stealth.webgl.interpolator_noise"] = False
    return prefs


def _non_premultiplied(firefox_binary, noise_on, attempts=None):
    """(the pixels of toDataURL, of toBlob and of readPixels, top row first) of one half-transparent, non-premultiplied WebGL canvas,
    as 128x128 RGBA bytes, with the WebGL noise on or off (``_launch_prefs``): the engine is on in both.

    When the page gets no context the first time, the assertion carries why: what the page heard on
    `webglcontextcreationerror` and, after a pause of 2 s, what a second attempt on a fresh canvas heard (and its
    renderer if it got one). The second attempt changes no verdict. `attempts`, a record the evidence keeps, gets both.
    On Linux, once the page has its context, the maps of the engine's processes say the GL is the engine's own."""
    import base64

    from _page_bytes import unfiltered

    with InvisiblePlaywright(
        seed=7, binary_path=firefox_binary, headless=True,
        extra_prefs=_launch_prefs(noise_on),
    ) as b:
        p = b.new_context().new_page()
        p.goto("about:blank", timeout=30_000)
        got, first = split_probe(p.evaluate(_NON_PREMULTIPLIED_JS))
        second = None
        if got is None:
            p.wait_for_timeout(SECOND_ATTEMPT_AFTER_MS)
            try:
                second = p.evaluate(_SECOND_ATTEMPT_JS)
            except Exception as problem:         # only a note: the first attempt is the verdict
                second = {"error": repr(problem)}
        gl_maps = gl_maps_of_this_test(firefox_binary)
    if attempts is not None:
        with attempts.lock:
            attempts.records.append({"noise_on": noise_on, "context": got is not None, "first": first, "second": second})
    assert got is not None, unavailable_message(first, second)
    assert got["premultipliedAlpha"] is False, "the context is premultiplied: %r" % got["premultipliedAlpha"]
    assert_the_gl_is_the_engines_own(firefox_binary, gl_maps)
    images = [unfiltered(base64.b64decode(got["url"].split(",", 1)[1])), unfiltered(base64.b64decode(got["blob"]))]
    for png in images:
        assert (png["w"], png["h"], png["channels"]) == (128, 128, 4), png
    return images[0]["data"], images[1]["data"], base64.b64decode(got["direct"])


@pytest.mark.e2e
def test_a_non_premultiplied_webgl_canvas_reads_the_same_through_todataurl_and_toblob(firefox_binary):
    """toDataURL and toBlob of a premultipliedAlpha:false WebGL canvas give the pixels readPixels gives.

    A context that is not premultiplied stores the colours as drawn, and Mozilla encodes them without a conversion, so the PNG is exact. The
    canvas is half transparent (alpha 128/255, colours as drawn), so a premultiplied reading would change the bytes. Negative control, in the
    same test: the same engine, the same declared GPU and the engine's own GL, with only the WebGL noise declared off
    (``zoom.stealth.webgl.interpolator_noise`` false): the same equality holds, and the two launches differ by one level at most."""
    with FailureEvidence("canvas-webgl-non-premultiplied") as evidence:
        attempts = types.SimpleNamespace(lock=threading.Lock(), records=[])
        evidence.note_records("webgl-attempts", attempts)
        # One arming before both launches (noise on, then off): the variables it sets stay for the second launch, and the
        # engine writes one log file per process (MOZ_LOG_FILE has %PID), so both are covered; a second arm() would lose
        # the first one's patch. gfx2d is the module of gfxCriticalNote (gfx/2d/Factory.cpp, LazyLogModule "gfx2d"); the
        # engine has no log module named GfxInfo or WebGL (none in widget/ or dom/canvas), so none is asked for.
        evidence.arm(moz_log="timestamp,gfx2d:5")
        on = _non_premultiplied(firefox_binary, True, attempts)
        off = _non_premultiplied(firefox_binary, False, attempts)
        _the_noise_off_and_on_readings_agree(on, off)


def _the_noise_off_and_on_readings_agree(on, off):
    differing = lambda a, b: sum(1 for x, y in zip(a, b) if x != y)
    for mode, (url, blob, direct) in (("noise on", on), ("noise off", off)):
        assert len(url) == len(blob) == len(direct) == 128 * 128 * 4
        alphas = {direct[i] for i in range(3, len(direct), 4)}
        assert alphas <= set(range(126, 131)), "%s: the alpha read is %s, not the 128 that was drawn" % (mode, sorted(alphas))
        assert url == direct, "%s: %d of %d bytes of toDataURL differ from readPixels" % (mode, differing(url, direct), len(direct))
        assert blob == direct, "%s: %d of %d bytes of toBlob differ from readPixels" % (mode, differing(blob, direct), len(direct))
    worst = max(abs(a - b) for a, b in zip(on[2], off[2]))
    assert worst <= 1, "the noise moves a byte by %d levels" % worst
