"""The WebGL noise of the engine is in the interpolators: what a shader computes from a float varying differs from seed to seed, what a page reads
exactly stays exact (``fingerprint/webgl/interpolator-noise``).

The step reads every float varying of a fragment shader that no texture call depends on a part of a pixel away (at most 1/4096), where the direction
and the period of the part come from the noise seed. What a page can read of it, and what each test here holds:

* EXACTNESS: a clear, a uniform colour, a constant varying (also in perspective) and texels sampled through a coordinate are the same bytes with the
  noise on and declared off (``zoom.stealth.webgl.interpolator_noise`` false, nothing else changes);
* TWO VARYINGS WITH THE SAME VALUES stay equal (the offset depends on the position only);
* DECLARED LIMIT: except when one of the two is a texture coordinate: it is left as written and the other is moved;
* ESSL 1.00 ON A WEBGL2 CONTEXT compiles, links, draws and carries the noise (the step asks for the derivatives in the text);
* SEEDS: scenes that sites draw (the triangle and the star of the fingerprint scripts) are different images for different seeds; the same seed gives
  the same bytes in two launches. Linux and Windows rasterise differently with no noise at all (the two ``page_bytes`` references differ on the
  rasterised scenes), so "the same bytes" is held per system; the digests are recorded as evidence;
* DECLARED LIMIT: a smoothly lit sphere (one level at most) is told apart by far fewer seeds than the other scenes: 10 of 64 on Linux and 26 of 64 on
  Windows at this amplitude (run 51494314754). This test records how many it tells apart here;
* DECLARED LIMIT: a shader that compares a varying with the same value computed from ``gl_FragCoord`` reads the offset in the last bits: at most
  4 ulp over a canvas of 1024 pixels and 16 ulp over 256, against none on the software rasteriser of the runners;
* a shader that already uses the last varying of the machine still links (the step leaves it as written);
* ``getTranslatedShaderSource`` is the same text with the noise on and off;
* a seed changed in the persona file applies to the shaders compiled after it, not to a program already linked.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import _canvas_readers as cr
import pytest
from _persona_live import DEADLINE_S, edit, launched_values, other_than_born, serving
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: The seeds the persona file is changed to, one after the other, in one session.
SEEDS = tuple(range(1001, 1017))
ZONES = ("Europe/Paris", "Asia/Tokyo", "America/New_York")
#: Of the 16 seeds, the images of the triangle and of the star are all but a few different (run 51494314754: 62 and 63 of 64).
MIN_DISTINCT = 12

PAGE_JS = r"""
function rng(seed) { let s = seed; return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s; }; }
function randomRGBA(n, seed) {
  const r = rng(seed), a = new Uint8Array(n * 4);
  for (let i = 0; i < a.length; i++) a[i] = (i % 4 == 3) ? 255 : r() & 255;
  return a;
}
function ctx(w, h, attrs, kind = 'webgl') {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const gl = c.getContext(kind, attrs);
  if (!gl) throw new Error('no ' + kind + ' context');
  return gl;
}
function program(gl, vs, fs) {
  const p = gl.createProgram();
  for (const [t, s] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
    const sh = gl.createShader(t); gl.shaderSource(sh, s); gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh));
    gl.attachShader(p, sh);
  }
  gl.bindAttribLocation(p, 0, 'p'); gl.bindAttribLocation(p, 1, 'c');
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  gl.useProgram(p);
  return p;
}
function attrib(gl, index, size, data) {
  const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(index); gl.vertexAttribPointer(index, size, gl.FLOAT, false, 0, 0);
}
function texture(gl, filter, data) {
  const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 64, 64, 0, gl.RGBA, gl.UNSIGNED_BYTE, data);
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, filter], [gl.TEXTURE_MAG_FILTER, filter],
                        [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  return t;
}
const BIG = [-1, -1, 3, -1, -1, 3];
const HEAD = 'precision highp float;\n';

function sphere() {
  const out = [], N = 24, at = (i, j) => { const t = Math.PI * i / N, f = 2 * Math.PI * j / N;
    return [0.93 * Math.sin(t) * Math.cos(f), 0.93 * Math.cos(t), 0.93 * Math.sin(t) * Math.sin(f)]; };
  for (let i = 0; i < N; i++) for (let j = 0; j < N; j++)
    for (const q of [at(i, j), at(i + 1, j), at(i, j + 1), at(i, j + 1), at(i + 1, j), at(i + 1, j + 1)]) out.push(...q);
  return out;
}

// Each scene links its program and returns [width, height, draw]; the draw can run again later on the same program.
const RASTER = {
  star() {
    const gl = ctx(128, 128, {preserveDrawingBuffer: true, antialias: true});
    program(gl, 'attribute vec2 p; attribute vec3 c; varying vec3 v; void main(){v=c;gl_Position=vec4(p,0.,1.);}',
      HEAD + 'varying vec3 v; void main(){gl_FragColor=vec4(v,1.);}');
    const d = starVertices(), p = [], c = [];
    for (let i = 0; i < 30; i++) { p.push(d[i * 5], d[i * 5 + 1]); c.push(d[i * 5 + 2], d[i * 5 + 3], d[i * 5 + 4]); }
    attrib(gl, 0, 2, p); attrib(gl, 1, 3, c);
    return [gl, () => { gl.clearColor(1, 1, 1, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 30); }];
  },
  triangle(kind) {
    const gl = ctx(300, 150, {preserveDrawingBuffer: true, antialias: true}, kind);
    const pr = program(gl, 'attribute vec2 p; varying vec2 v; uniform vec2 off; void main(){v=p+off;gl_Position=vec4(p,0,1);}',
      HEAD + 'varying vec2 v; void main(){gl_FragColor=vec4(v,0,1);}');
    attrib(gl, 0, 2, [-0.2, -0.9, 0.4, -0.26, 0, 0.732134444]); gl.uniform2f(gl.getUniformLocation(pr, 'off'), 1, 1);
    return [gl, () => { gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 3); }];
  },
  // The same ESSL 1.00 shaders (no #version) on a webgl2 context: there the GL is ES 3, and the derivatives the step asks for need the
  // extension in the text of an ESSL 1.00 shader. A driver that refused it would break every such shader: it must compile, link and draw.
  'triangle ESSL 1.00 on webgl2'() { return RASTER.triangle('webgl2'); },
  sphere() {
    const gl = ctx(128, 128, {preserveDrawingBuffer: true, antialias: true});
    program(gl, 'attribute vec3 p; varying vec3 vn, vp; void main(){vn=p;vp=p;gl_Position=vec4(p.xy,p.z*0.5,1.);}',
      HEAD + 'varying vec3 vn, vp; void main(){ vec3 n=normalize(vn); vec3 l=normalize(vec3(0.4,0.6,0.9)-vp); float d=max(dot(n,l),0.0);'
      + ' float s=pow(max(dot(reflect(-l,n),vec3(0.,0.,1.)),0.0),32.0); gl_FragColor=vec4(vec3(0.15,0.3,0.6)*d+vec3(s)+0.05,1.0);}');
    const d = sphere(); attrib(gl, 0, 3, d); gl.enable(gl.DEPTH_TEST);
    return [gl, () => { gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, d.length / 3); }];
  },
};

function textured(filter) {
  const gl = ctx(64, 64, {preserveDrawingBuffer: true, antialias: false});
  program(gl, 'attribute vec2 p; varying vec2 v; void main(){v=p*0.5+0.5;gl_Position=vec4(p,0.,1.);}',
    HEAD + 'uniform sampler2D t; varying vec2 v; void main(){gl_FragColor=texture2D(t,v);}');
  attrib(gl, 0, 2, BIG); texture(gl, filter(gl), randomRGBA(4096, 31));
  return [gl, () => gl.drawArrays(gl.TRIANGLES, 0, 3)];
}
function constant(ws) {
  const gl = ctx(64, 64, {preserveDrawingBuffer: true, antialias: false});
  program(gl, 'attribute vec3 p; attribute vec3 c; varying vec3 v; void main(){v=c;gl_Position=vec4(p.xy*p.z,0.,p.z);}',
    HEAD + 'varying vec3 v; void main(){gl_FragColor=vec4(v,1.);}');
  attrib(gl, 0, 3, [-1, -1, ws[0], 3, -1, ws[1], -1, 3, ws[2]]);
  const base = randomRGBA(4096, 78);
  return [gl, () => { for (let y = 0; y < 64; y += 4) for (let x = 0; x < 64; x += 4) {
    const i = (y * 64 + x) * 4, rgb = [base[i] / 255, base[i + 1] / 255, base[i + 2] / 255];
    gl.viewport(x, y, 4, 4);
    attrib(gl, 1, 3, [...rgb, ...rgb, ...rgb]); gl.drawArrays(gl.TRIANGLES, 0, 3); } }];
}
const EXACT = {
  'clear'() {
    const gl = ctx(64, 64, {preserveDrawingBuffer: true, antialias: false});
    return [gl, () => { gl.clearColor(77 / 255, 133 / 255, 201 / 255, 1); gl.clear(gl.COLOR_BUFFER_BIT); }];
  },
  'uniform'() {
    const gl = ctx(64, 64, {preserveDrawingBuffer: true, antialias: false});
    program(gl, 'attribute vec2 p; void main(){gl_Position=vec4(p,0.,1.);}',
      HEAD + 'uniform vec3 u; void main(){gl_FragColor=vec4(u,1.);}');
    attrib(gl, 0, 2, BIG);
    gl.uniform3f(gl.getUniformLocation(gl.getParameter(gl.CURRENT_PROGRAM), 'u'), 77 / 255, 133 / 255, 201 / 255);
    return [gl, () => gl.drawArrays(gl.TRIANGLES, 0, 3)];
  },
  'constant varying': () => constant([1, 1, 1]),
  'constant varying in perspective': () => constant([1, 3, 7]),
  'texture NEAREST 1:1': () => textured(gl => gl.NEAREST),
  'texture LINEAR 1:1': () => textured(gl => gl.LINEAR),
};

function read64(gl) {
  const w = gl.drawingBufferWidth, h = gl.drawingBufferHeight, out = new Uint8Array(w * h * 4);
  gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, out);
  if (gl.getError()) throw new Error('glError');
  let s = '';
  for (let i = 0; i < out.length; i += 4096) s += String.fromCharCode.apply(null, out.subarray(i, i + 4096));
  return btoa(s);
}
function drawn(group) {
  const out = {};
  for (const [name, scene] of Object.entries(group)) {
    const [gl, draw] = scene(); draw(); out[name] = read64(gl);
    gl.getExtension('WEBGL_lose_context').loseContext();    // a browser drops its oldest contexts past a count, and KEPT must live
  }
  return out;
}
function images(which) { return drawn(which === 'exact' ? EXACT : RASTER); }

// A program linked now and drawn again later.
function keep() { window.KEPT = RASTER.triangle(); KEPT[1](); return read64(KEPT[0]); }
function redraw() { KEPT[1](); return read64(KEPT[0]); }

// v.x == v.y: the same attribute through two varyings, and twice through one vec2. Red where a pixel finds a difference.
function ties() {
  const gl = ctx(256, 256, {preserveDrawingBuffer: true, antialias: false});
  program(gl, 'attribute vec2 p; attribute vec4 c; varying float a, b; varying vec2 w; void main(){a=c.x;b=c.x;w=c.xx;gl_Position=vec4(p,0.,1.);}',
    HEAD + 'varying float a, b; varying vec2 w; void main(){gl_FragColor=vec4(a==b?0.:1., w.x==w.y?0.:1., a==w.x?0.:1., 1.);}');
  attrib(gl, 0, 2, BIG); attrib(gl, 1, 4, [0.013, 0, 0, 1, 2.71, 0, 0, 1, 0.77, 0, 0, 1]);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  const o = new Uint8Array(256 * 256 * 4), n = [0, 0, 0];
  gl.readPixels(0, 0, 256, 256, gl.RGBA, gl.UNSIGNED_BYTE, o);
  for (let i = 0; i < o.length; i += 4) for (let j = 0; j < 3; j++) if (o[i + j]) n[j]++;
  return {two_varyings: n[0], vec2: n[1], across: n[2], glError: gl.getError()};
}

// The declared limit: one attribute in two varyings, one used as a texture coordinate (left as written) and one not (moved).
function tiesTexture() {
  const gl = ctx(256, 256, {preserveDrawingBuffer: true, antialias: false});
  program(gl, 'attribute vec2 p; attribute vec4 c; varying vec2 a, b; void main(){a=c.xy;b=c.xy;gl_Position=vec4(p,0.,1.);}',
    HEAD + 'uniform sampler2D t; varying vec2 a, b; void main(){float s=texture2D(t,a).r; gl_FragColor=vec4(a.x==b.x?0.:1., s*0., 0., 1.);}');
  attrib(gl, 0, 2, BIG); attrib(gl, 1, 4, [0.013, 0.4, 0, 1, 2.71, 0.1, 0, 1, 0.77, 0.9, 0, 1]);
  texture(gl, gl.NEAREST, randomRGBA(4096, 31));
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  const o = new Uint8Array(256 * 256 * 4);
  gl.readPixels(0, 0, 256, 256, gl.RGBA, gl.UNSIGNED_BYTE, o);
  let differ = 0;
  for (let i = 0; i < o.length; i += 4) if (o[i]) differ++;
  return {differ: differ, glError: gl.getError()};
}

// The declared limit: a shader that reads back the offset. A full-screen triangle carries v = (pixel + 0.5) / size in each component, the value
// gl_FragCoord.xy / size gives exactly; the floats read back are compared with it bit for bit, in the upper half [0.5, 1), where one ulp is 2^-24.
function deviation() {
  const out = {};
  for (const size of [1024, 256]) {
    const gl = ctx(size, size, {preserveDrawingBuffer: true, antialias: false});
    for (const e of ['OES_texture_float', 'WEBGL_color_buffer_float']) if (!gl.getExtension(e)) throw new Error('no ' + e);
    const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, size, size, 0, gl.RGBA, gl.FLOAT, null);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.bindFramebuffer(gl.FRAMEBUFFER, gl.createFramebuffer());
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    program(gl, 'attribute vec2 p; varying vec2 v; void main(){v=p*0.5+0.5;gl_Position=vec4(p,0.,1.);}',
      HEAD + 'varying vec2 v; void main(){gl_FragColor=vec4(v,0.,1.);}');
    attrib(gl, 0, 2, BIG);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    const img = new Float32Array(size * size * 4), bits = new Int32Array(img.buffer), want = new Float32Array(1), wantBits = new Int32Array(want.buffer);
    gl.readPixels(0, 0, size, size, gl.RGBA, gl.FLOAT, img);
    let ulp = 0;
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) for (let c = 0; c < 2; c++) {
      want[0] = ((c ? y : x) + 0.5) / size;
      if (want[0] >= 0.5) ulp = Math.max(ulp, Math.abs(bits[(y * size + x) * 4 + c] - wantBits[0]));
    }
    out[size] = {ulp: ulp, glError: gl.getError()};
    gl.getExtension('WEBGL_lose_context').loseContext();
  }
  return out;
}

// Shaders that use ``spare`` vec4 varyings fewer than the machine has: they must compile and link.
function fullVaryings(spare) {
  const gl = ctx(16, 16, {antialias: false});
  const n = gl.getParameter(gl.MAX_VARYING_VECTORS) - spare;
  const names = Array.from({length: n}, (_, i) => 'v' + i);
  const vs = 'attribute vec2 p; ' + names.map(v => 'varying vec4 ' + v + ';').join('') + 'void main(){'
    + names.map(v => v + '=vec4(p,0.,1.);').join('') + 'gl_Position=vec4(p,0.,1.);}';
  const fs = HEAD + names.map(v => 'varying vec4 ' + v + ';').join('') + 'void main(){gl_FragColor=(' + names.join('+') + ')/' + n + '.;}';
  program(gl, vs, fs);
  attrib(gl, 0, 2, BIG); gl.drawArrays(gl.TRIANGLES, 0, 3);
  return {varyings: n, glError: gl.getError()};
}

function translated() {
  const gl = ctx(16, 16, {antialias: false});
  const dbg = gl.getExtension('WEBGL_debug_shaders');
  if (!dbg) throw new Error('no WEBGL_debug_shaders');
  const out = {};
  for (const [name, type, source] of [
    ['vertex', gl.VERTEX_SHADER, 'attribute vec2 p; varying vec2 v; void main(){v=p;gl_Position=vec4(p,0.,1.);}'],
    ['moved', gl.FRAGMENT_SHADER, HEAD + 'varying vec2 v; void main(){gl_FragColor=vec4(v,0.,1.);}'],
    ['texture', gl.FRAGMENT_SHADER, HEAD + 'uniform sampler2D t; varying vec2 v; void main(){gl_FragColor=texture2D(t,v);}']]) {
    const sh = gl.createShader(type); gl.shaderSource(sh, source); gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh));
    out[name] = dbg.getTranslatedShaderSource(sh);
  }
  return out;
}
"""

HTML = cr.page_html(PAGE_JS)


def _record(name: str, value) -> None:
    out = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence"
    out.mkdir(parents=True, exist_ok=True)
    (out / ("interpolators-%s-%s.json" % (name, sys.platform))).write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


def _images(page, which: str) -> dict:
    return {name: base64.b64decode(value) for name, value in cr.run(page, "images(%r)" % which).items()}


def _digests(images: dict) -> dict:
    return {name: hashlib.sha256(data).hexdigest() for name, data in images.items()}


def _all_of(firefox_binary, noised: bool) -> dict:
    with cr.launched(firefox_binary, HTML, noised=noised) as page:
        return {"exact": _images(page, "exact"), "raster": _images(page, "raster"), "ties": cr.run(page, "ties()"),
                "ties_texture": cr.run(page, "tiesTexture()"), "deviation": cr.run(page, "deviation()"),
                "translated": cr.run(page, "translated()"), "full": [cr.run(page, "fullVaryings(%d)" % spare) for spare in (0, 1, 2)]}


@pytest.fixture(scope="module")
def reads(firefox_binary):
    """One launch with the noise on, one with it declared off."""
    both = {"on": _all_of(firefox_binary, True), "off": _all_of(firefox_binary, False)}
    _record("deviation", {state: both[state]["deviation"] for state in both})
    return both


def test_what_a_page_reads_exactly_stays_exact(reads):
    bad = {name: cr.differing_pixels(reads["off"]["exact"][name], data)
           for name, data in reads["on"]["exact"].items() if data != reads["off"]["exact"][name]}
    assert not bad, "the noise changed pixels of scenes it must leave exact: %r" % bad


def test_the_scenes_computed_from_a_varying_carry_the_noise_and_by_one_level_at_most(reads):
    """The control of the test above: an engine without the step leaves every scene identical."""
    on, off = reads["on"]["raster"], reads["off"]["raster"]
    same = [name for name in on if on[name] == off[name]]
    assert not same, "the noise changed nothing in %r" % same
    far = {name: len(cr.more_than_one_level(off[name], on[name])) for name in on}
    assert not any(far.values()), "pixels moved by more than one level: %r" % far


def test_two_varyings_with_the_same_values_stay_equal(reads):
    for state in ("on", "off"):
        assert reads[state]["ties"] == {"two_varyings": 0, "vec2": 0, "across": 0, "glError": 0}, "noise %s: %r" % (state, reads[state]["ties"])


def test_an_attribute_in_a_texture_coordinate_and_in_a_plain_varying_differs_which_is_declared(reads):
    """The declared limit of the step (FEATURE.md of ``fingerprint/webgl/interpolator-noise``). A retail Firefox, which draws the shaders as
    written (the noise declared off here), reads a == b in every pixel; with the noise on the plain one is moved and the coordinate is not.
    Red if either side changes."""
    off, on = reads["off"]["ties_texture"], reads["on"]["ties_texture"]
    assert off == {"differ": 0, "glError": 0}, "as written: %r" % off
    assert on["glError"] == 0 and on["differ"] > 0, "the declared limit is gone, or the draw failed: %r" % on


def test_a_shader_that_compares_a_varying_with_its_value_reads_the_offset_which_is_declared(reads):
    """The declared limit of the step (FEATURE.md of ``fingerprint/webgl/interpolator-noise``). The bound is the step's formula, not a measure: the
    varying is read as v + dFdx(v) * ex + dFdy(v) * ey with |ex|, |ey| at most 2^-12 pixel (a triangle wave in [-1, 1] times that amplitude);
    v goes from 0 to 1 over ``size`` pixels, so dFdx(v.x) = dFdy(v.y) = 1 / size and v moves by at most 2^-12 / size. In [0.5, 1) one ulp of a
    float is 2^-24: at most 2^12 / size ulp, that is 4 at 1024 pixels and 16 at 256. With the noise declared off the value read is the value."""
    for size in (1024, 256):
        bound = 2 ** 24 // 2 ** 12 // size
        off, on = reads["off"]["deviation"][str(size)], reads["on"]["deviation"][str(size)]
        assert off == {"ulp": 0, "glError": 0}, "as written, %d pixels: %r" % (size, off)
        assert on["glError"] == 0 and 0 < on["ulp"] <= bound, "%d pixels: %r, at most %d ulp is declared" % (size, on, bound)


def test_a_shader_with_every_varying_of_the_machine_still_links(reads):
    assert reads["on"]["full"] == reads["off"]["full"], "the noise changed what links: %r, %r" % (reads["on"]["full"], reads["off"]["full"])
    assert [row["glError"] for row in reads["on"]["full"]] == [0, 0, 0], reads["on"]["full"]


def test_the_translated_source_is_the_same_text_with_the_noise_on_and_off(reads):
    assert reads["on"]["translated"] == reads["off"]["translated"], "getTranslatedShaderSource shows the noise"
    assert all(reads["on"]["translated"].values()), "an empty translation: %r" % reads["on"]["translated"]


def test_the_same_seed_gives_the_same_bytes_in_another_launch(firefox_binary, reads):
    with cr.launched(firefox_binary, HTML) as page:
        again = _digests(_images(page, "raster"))
    first = _digests(reads["on"]["raster"])
    _record("same-seed", {"seed": cr.HW_SEED, "digests": first})
    assert again == first, "two launches with seed %d read different bytes" % cr.HW_SEED


@pytest.mark.timeout(500, method="thread")
def test_each_seed_of_the_persona_file_draws_its_own_image_and_a_linked_program_keeps_its_own(firefox_binary, tmp_path):
    """One session: the persona file is changed to one seed after the other. A change of the zone, saved with the seed, is the barrier: the watcher
    reads the file whole, so a page that reads the new zone runs with the new seed."""
    from invisible_playwright import InvisiblePlaywright

    profile = tmp_path / "profile"
    with serving({"/": ("text/html", HTML.encode("utf-8"))}) as base, InvisiblePlaywright(
            seed=cr.SEED, binary_path=firefox_binary, headless=True, humanize=False, profile_dir=profile) as context:
        page = context.new_page()
        page.goto(base + "/", timeout=60_000)
        born = launched_values(profile)
        first = other_than_born("zone", born.timezone, ZONES)
        zones = (first, other_than_born("zone", born.timezone, ZONES, apart=(first,)))
        before = cr.run(page, "keep()")
        seen = {}
        for index, seed in enumerate(SEEDS):
            zone = zones[index % 2]
            edit(profile, canvas_noise_seed=seed, timezone=zone)
            assert wait_until(lambda zone=zone: page.evaluate("() => new Intl.DateTimeFormat().resolvedOptions().timeZone") == zone, DEADLINE_S,
                              lambda: page.wait_for_timeout(50)), "the page did not read the zone %s of the file" % zone
            seen[seed] = _digests(_images(page, "raster"))
        kept = cr.run(page, "redraw()")

    distinct = {name: len({digests[name] for digests in seen.values()}) for name in ("triangle", "star", "sphere")}
    _record("seeds", {"seeds": SEEDS, "distinct": distinct, "digests": seen})
    assert kept == before, "a program linked before the change of the seed draws another image after it"
    assert distinct["triangle"] >= MIN_DISTINCT and distinct["star"] >= MIN_DISTINCT, "%d seeds, distinct images: %r" % (len(SEEDS), distinct)
    # The declared limit: the lit sphere tells fewer seeds apart (10 of 64 on Linux, 26 of 64 on Windows); it is not blind to the seed.
    assert distinct["sphere"] >= 2, "%d seeds, distinct images of the sphere: %r" % (len(SEEDS), distinct)
