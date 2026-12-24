"""``createPattern`` of a canvas reads what the canvas holds: what is drawn is read back the same (e2e, every OS).

The engine changes no byte when a page reads a canvas. Its WebGL noise is inside the shaders (it moves interpolated values), so it is part of
what is drawn: every road that reads one canvas, ``createPattern`` among them, gives the same bytes, and a clear, which no shader draws, reads
exactly as cleared. ``CanvasRenderingContext2D::CreatePattern`` is Mozilla's code. Source of the expected values: retail Firefox, which reads a
canvas as drawn, and the decision of the 78 (the readback projection is removed; at most one level from the render without noise).

One page builds a source (a WebGL canvas, a WebGL OffscreenCanvas, or a 2D canvas), reads its own pixels (``readPixels`` / ``getImageData``),
fills a 2D canvas with ``createPattern(source, 'no-repeat')`` and reads it, then clears it and draws the source with ``drawImage`` and reads that.
The WebGL render is a triangle with per-vertex colours and antialiased edges on an opaque clear of a known colour; the 2D source is a gradient,
an antialiased arc and a rotated rectangle.

The second launch is the same with the WebGL noise declared off (``zoom.stealth.webgl.interpolator_noise`` false, the engine still on, the same
declared GPU, the engine's own GL): a 2D canvas is the same bytes in both, a WebGL one differs by one level at most. No launch of this file has
the engine off: that would draw on the host's GL, which a runner may not serve. On Linux, in both launches, the maps of the engine's processes
hold the engine's own GL and no libEGL of the host's. WebGL being unavailable on the runner is a failure, not a skip.

Run: pytest tests/test_canvas_create_pattern_projection_e2e.py -m e2e -v
"""
from __future__ import annotations

import pytest

from engine_process_tree import assert_the_gl_is_the_engines_own, gl_maps_of_this_test
from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

SIZE = 64
#: The clear colour of the WebGL source, in bytes: no shader draws it, so every road reads exactly these.
CLEARED = (37, 91, 200, 255)

READ = """(args) => {
  const [kind, size] = args;
  let source, own;
  if (kind === 'webgl' || kind === 'offscreen-webgl') {
    source = kind === 'webgl' ? document.createElement('canvas') : new OffscreenCanvas(size, size);
    source.width = size; source.height = size;
    const gl = source.getContext('webgl', {preserveDrawingBuffer: true, antialias: true});
    if (!gl) return {error: 'no webgl context for ' + kind};
    const vs = gl.createShader(gl.VERTEX_SHADER);
    gl.shaderSource(vs, 'attribute vec2 p; attribute vec3 c; varying vec3 v; void main(){v=c;gl_Position=vec4(p,0.,1.);}');
    gl.compileShader(vs);
    const fs = gl.createShader(gl.FRAGMENT_SHADER);
    gl.shaderSource(fs, 'precision mediump float; varying vec3 v; void main(){gl_FragColor=vec4(v,1.);}');
    gl.compileShader(fs);
    const pr = gl.createProgram(); gl.attachShader(pr, vs); gl.attachShader(pr, fs);
    gl.linkProgram(pr); gl.useProgram(pr);
    const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(
      [-0.9, -0.8, 1, 0, 0,  0.85, -0.6, 0, 1, 0,  0.1, 0.9, 0, 0, 1]), gl.STATIC_DRAW);
    const pl = gl.getAttribLocation(pr, 'p'), cl = gl.getAttribLocation(pr, 'c');
    gl.enableVertexAttribArray(pl); gl.vertexAttribPointer(pl, 2, gl.FLOAT, false, 20, 0);
    gl.enableVertexAttribArray(cl); gl.vertexAttribPointer(cl, 3, gl.FLOAT, false, 20, 8);
    gl.clearColor(37 / 255, 91 / 255, 200 / 255, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.finish();
    const buf = new Uint8Array(size * size * 4);
    gl.readPixels(0, 0, size, size, gl.RGBA, gl.UNSIGNED_BYTE, buf);
    own = [];
    for (let y = size - 1; y >= 0; y--) own.push(...buf.subarray(y * size * 4, (y + 1) * size * 4));
  } else {
    source = document.createElement('canvas'); source.width = size; source.height = size;
    const s = source.getContext('2d');
    const g = s.createLinearGradient(0, 0, size, size);
    g.addColorStop(0, '#f60'); g.addColorStop(0.5, '#069'); g.addColorStop(1, '#6c0');
    s.fillStyle = g; s.fillRect(0, 0, size, size);
    s.strokeStyle = 'rgba(20, 20, 20, 0.8)'; s.lineWidth = 3.3;
    s.beginPath(); s.arc(size * 0.5, size * 0.45, size * 0.31, 0, 2 * Math.PI * 0.83); s.stroke();
    s.save(); s.translate(size * 0.6, size * 0.6); s.rotate(0.37); s.fillStyle = 'rgba(255, 255, 255, 0.6)';
    s.fillRect(-size * 0.2, -size * 0.1, size * 0.4, size * 0.2); s.restore();
    own = Array.from(s.getImageData(0, 0, size, size).data);
  }
  const dst = document.createElement('canvas'); dst.width = size; dst.height = size;
  const d = dst.getContext('2d');
  d.fillStyle = d.createPattern(source, 'no-repeat');
  d.fillRect(0, 0, size, size);
  const viaPattern = Array.from(d.getImageData(0, 0, size, size).data);
  d.clearRect(0, 0, size, size);
  d.drawImage(source, 0, 0);
  const viaDraw = Array.from(d.getImageData(0, 0, size, size).data);
  return {own: own, viaPattern: viaPattern, viaDraw: viaDraw};
}"""

KINDS = ["webgl", "offscreen-webgl", "2d"]


#: A hw_seed no runner has by accident (the engine is on when it is positive), the one both launches of this file declare: the same GPU, so
#: the engine's own GL in both. The control declares only the WebGL noise off.
_HW_SEED = 12345


def _launch_prefs(noise_on: bool) -> dict:
    """The prefs of one launch of this file: the engine always on (the same declared GPU, the engine's own GL), with the WebGL noise on, or
    with only that noise declared off (``zoom.stealth.webgl.interpolator_noise`` false: the shaders as the page wrote them)."""
    prefs = {"zoom.stealth.fpp.hw_seed": _HW_SEED}
    if not noise_on:
        prefs["zoom.stealth.webgl.interpolator_noise"] = False
    return prefs


def _read(firefox_binary, noise_on):
    out = {}
    with InvisiblePlaywright(seed=21, binary_path=firefox_binary, headless=True,
                             extra_prefs=_launch_prefs(noise_on)) as browser:
        page = browser.new_context().new_page()
        page.goto("about:blank", timeout=30_000)
        for kind in KINDS:
            got = page.evaluate(READ, [kind, SIZE])
            assert "error" not in got, got["error"]
            out[kind] = {name: bytes(values) for name, values in got.items()}
        gl_maps = gl_maps_of_this_test(firefox_binary)
    assert_the_gl_is_the_engines_own(firefox_binary, gl_maps)
    return out


@pytest.fixture(scope="module")
def readings(firefox_binary):
    """kind -> {own, viaPattern, viaDraw} bytes, with the WebGL noise on and off (the engine on in both). The browsers are closed before the tests run."""
    noised = _read(firefox_binary, True)
    control = _read(firefox_binary, False)
    for mode, rows in (("noise on", noised), ("noise off", control)):
        for kind, row in rows.items():
            assert len(row["own"]) == SIZE * SIZE * 4 and len(set(row["own"])) > 1, (
                "%s: the %s canvas read back is blank or has the wrong size: the source was not drawn" % (mode, kind))
    return {"noised": noised, "control": control}


def _differing(a, b):
    return sum(1 for i in range(0, len(a), 4) if a[i:i + 4] != b[i:i + 4])


@pytest.mark.parametrize("kind", KINDS)
def test_a_pattern_of_a_canvas_reads_what_the_canvas_holds(readings, kind):
    for mode in ("noised", "control"):
        row = readings[mode][kind]
        assert len(row["viaPattern"]) == len(row["own"]) == len(row["viaDraw"])
        assert row["viaPattern"] == row["own"], (
            "%s %s: createPattern + fill reads %d pixels unlike the canvas's own read" % (mode, kind, _differing(row["viaPattern"], row["own"])))
        assert row["viaDraw"] == row["own"], (
            "%s %s: drawImage reads %d pixels unlike the canvas's own read" % (mode, kind, _differing(row["viaDraw"], row["own"])))
    if kind == "2d":
        assert readings["noised"][kind]["own"] == readings["control"][kind]["own"], (
            "a 2D canvas differs between the noise on and off: nothing of the WebGL noise reaches it")


@pytest.mark.parametrize("kind", ["webgl", "offscreen-webgl"])
def test_the_clear_reads_as_cleared_and_the_noise_moves_a_level_at_most(readings, kind):
    noised, control = readings["noised"][kind], readings["control"][kind]
    for mode, row in (("noise on", noised), ("noise off", control)):
        for road, pixels in row.items():
            assert tuple(pixels[:4]) == CLEARED, "%s %s %s: the cleared corner reads %s, not %s" % (mode, kind, road, tuple(pixels[:4]), CLEARED)
    worst = max(abs(a - b) for a, b in zip(noised["own"], control["own"]))
    assert worst <= 1, "%s: the noise moves a byte by %d levels" % (kind, worst)
