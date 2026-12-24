"""PROBE, never merged: the periodic offset of the interpolators, emulated in the page.

Measurement only: no assertion about the product. Run: pytest tests/test_canvas_noise_reaches_every_pixel_road_e2e.py -m e2e -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

import _canvas_readers as cr
from _retail_reference import RetailDriver, RetailSession, retail_executable

pytestmark = pytest.mark.e2e

PAGE_JS = r"""
function rng(seed) { let s = seed; return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s; }; }
function randomRGBA(n, seed, opaque) {
  const r = rng(seed), a = new Uint8Array(n * 4);
  for (let i = 0; i < a.length; i++) a[i] = (opaque && i % 4 == 3) ? 255 : r() & 255;
  return a;
}
function ctx(w, h, kind, attrs) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const gl = c.getContext(kind, attrs || {preserveDrawingBuffer: true, antialias: false});
  if (!gl) throw new Error('no ' + kind + ' context');
  return gl;
}
function kind1() { return document.createElement('canvas').getContext('webgl2') ? 'webgl2' : 'webgl'; }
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
function texture(gl, w, h, type, data, filter, internal) {
  const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, internal || gl.RGBA, w, h, 0, gl.RGBA, type, data);
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, filter], [gl.TEXTURE_MAG_FILTER, filter],
                        [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  return t;
}
function read(gl, w, h) {
  const out = new Uint8Array(w * h * 4);
  gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, out);
  return out;
}


const PLAIN_VS = 'attribute vec2 p; void main(){gl_Position=vec4(p,0.,1.);}';

const BIG = [-1, -1, 3, -1, -1, 3];
const UV_VS = 'attribute vec2 p; attribute vec4 c; varying vec2 v; varying vec4 k; void main(){v=p*0.5+0.5;k=c;gl_Position=vec4(p,0.,1.);}';
const COLOUR_VS = 'attribute vec2 p; attribute vec3 c; varying vec3 v; void main(){v=c;gl_Position=vec4(p,0.,1.);}';
// ---- the pm's formula: v + dFdx(v)*ex(p) + dFdy(v)*ey(p), e = A*tri(dot(p,d)/P + f), a function of the position only
const HEAD = 'uniform vec4 uA, uB;\n#define E(u) ((u).w * (4.0 * abs(fract(dot(gl_FragCoord.xy, (u).xy) + (u).z) - 0.5) - 1.0))\n'
  + '#define P(v) ((v) + dFdx(v) * E(uA) + dFdy(v) * E(uB))\n';
function fragment(body, on) {
  return (on ? '#extension GL_OES_standard_derivatives : enable\n' : '') + 'precision highp float;\n' + (on ? HEAD : '#define P(v) (v)\n') + body;
}
const ZERO = [[0, 0, 0, 0], [0, 0, 0, 0]];
function coefficients(seed, A) {
  const r = rng(1000 + seed * 7919), u = () => r() / 4294967296;
  for (let i = 0; i < 8; i++) r();
  const one = () => { const angle = 2 * Math.PI * u(), period = 24 + 136 * u(), phase = u();
    return [Math.cos(angle) / period, Math.sin(angle) / period, phase, A]; };
  return [one(), one()];
}
function sphere() {
  const out = [], N = 24, at = (i, j) => { const t = Math.PI * i / N, f = 2 * Math.PI * j / N;
    return [0.93 * Math.sin(t) * Math.cos(f), 0.93 * Math.cos(t), 0.93 * Math.sin(t) * Math.sin(f)]; };
  for (let i = 0; i < N; i++) for (let j = 0; j < N; j++)
    for (const q of [at(i, j), at(i + 1, j), at(i, j + 1), at(i, j + 1), at(i + 1, j), at(i + 1, j + 1)]) out.push(...q);
  return out;
}
const LIT_BODY = 'vec3 n=normalize(P(vn)); vec3 l=normalize(vec3(0.4,0.6,0.9)-P(vp)); float d=max(dot(n,l),0.0);'
  + ' float s=pow(max(dot(reflect(-l,n),vec3(0.,0.,1.)),0.0),32.0); vec4 o=vec4(vec3(0.15,0.3,0.6)*d+vec3(s)+0.05,1.0);';
const SCENES = {
  star: {w: 128, h: 128, aa: true, draw(gl, on) {
    const pr = program(gl, COLOUR_VS, fragment('varying vec3 v; void main(){gl_FragColor=vec4(P(v),1.);}', on));
    const d = starVertices(), p = [], c = [];
    for (let i = 0; i < 30; i++) { p.push(d[i * 5], d[i * 5 + 1]); c.push(d[i * 5 + 2], d[i * 5 + 3], d[i * 5 + 4]); }
    attrib(gl, 0, 2, p); attrib(gl, 1, 3, c);
    return [pr, () => { gl.clearColor(1, 1, 1, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 30); }];
  }},
  fingerprintTriangle: {w: 300, h: 150, aa: true, draw(gl, on) {
    const pr = program(gl, 'attribute vec2 p; varying vec2 v; uniform vec2 off; void main(){v=p+off;gl_Position=vec4(p,0,1);}',
      fragment('varying vec2 v; void main(){gl_FragColor=vec4(P(v),0,1);}', on));
    attrib(gl, 0, 2, [-0.2, -0.9, 0.4, -0.26, 0, 0.732134444]); gl.uniform2f(gl.getUniformLocation(pr, 'off'), 1, 1);
    return [pr, () => { gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 3); }];
  }},
  litSphere: {w: 128, h: 128, aa: true, draw(gl, on) {
    const pr = program(gl, 'attribute vec3 p; varying vec3 vn, vp; void main(){vn=p;vp=p;gl_Position=vec4(p.xy,p.z*0.5,1.);}',
      fragment('varying vec3 vn, vp; void main(){' + LIT_BODY + ' gl_FragColor=o;}', on));
    const d = sphere(); attrib(gl, 0, 3, d); gl.enable(gl.DEPTH_TEST);
    return [pr, () => { gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, d.length / 3); }];
  }},
};
const floats = () => { const r = rng(91), a = new Float32Array(4096 * 4); for (let i = 0; i < a.length; i++) a[i] = (r() >>> 8) / 16777.216; return a; };

// exactness: coordinates are not touched; every other varying is a constant and IS rewritten
function textureScene(seed, filter, fbo, float) {
  const data = () => float ? floats() : randomRGBA(4096, seed, !fbo);
  return {w: 64, h: 64, aa: false, float: float, want: data, draw(gl, on) {
    if (float) for (const e of ['OES_texture_float', 'OES_texture_float_linear', 'WEBGL_color_buffer_float'])
      if (!gl.getExtension(e)) throw new Error('no ' + e);
    if (fbo || float) {
      const t = texture(gl, 64, 64, float ? gl.FLOAT : gl.UNSIGNED_BYTE, null, gl.NEAREST);
      const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    }
    const pr = program(gl, UV_VS, fragment('uniform sampler2D t; varying vec2 v; varying vec4 k; void main(){gl_FragColor=texture2D(t,v)*P(k);}', on));
    attrib(gl, 0, 2, BIG); attrib(gl, 1, 4, new Array(12).fill(1));
    texture(gl, 64, 64, float ? gl.FLOAT : gl.UNSIGNED_BYTE, data(), filter(gl));
    return [pr, () => gl.drawArrays(gl.TRIANGLES, 0, 3)];
  }};
}
const EXACT = {
  'clear': {w: 64, h: 64, aa: false, draw(gl, on) {
    const pr = program(gl, PLAIN_VS, fragment('void main(){gl_FragColor=vec4(0.);}', on));
    return [pr, () => { gl.clearColor(77 / 255, 133 / 255, 201 / 255, 1); gl.clear(gl.COLOR_BUFFER_BIT); }];
  }},
  'uniform': {w: 64, h: 64, aa: false, draw(gl, on) {
    const pr = program(gl, PLAIN_VS, fragment('uniform vec2 z; void main(){gl_FragColor=vec4(77./255.,133./255.,201./255.,1.+z.x);}', on));
    attrib(gl, 0, 2, BIG);
    return [pr, () => gl.drawArrays(gl.TRIANGLES, 0, 3)];
  }},
  'constant varying': {w: 64, h: 64, aa: false, draw(gl, on) { return constant(gl, on, [1, 1, 1]); }},
  'constant varying in perspective': {w: 64, h: 64, aa: false, draw(gl, on) { return constant(gl, on, [1, 3, 7]); }},
  'data in user FBO': textureScene(41, gl => gl.NEAREST, true),
  'texture NEAREST 1:1': textureScene(31, gl => gl.NEAREST),
  'texture LINEAR 1:1': textureScene(31, gl => gl.LINEAR),
  'float LINEAR at texel centres': textureScene(91, gl => gl.LINEAR, false, true),
};
function constant(gl, on, ws) {
  const pr = program(gl, 'attribute vec3 p; attribute vec3 c; varying vec3 v; void main(){v=c;gl_Position=vec4(p.xy*p.z,0.,p.z);}',
    fragment('varying vec3 v; void main(){gl_FragColor=vec4(P(v),1.);}', on));
  attrib(gl, 0, 3, [-1, -1, ws[0], 3, -1, ws[1], -1, 3, ws[2]]);
  const base = randomRGBA(4096, 78, true);
  attrib(gl, 1, 3, new Array(9).fill(0)); gl.disableVertexAttribArray(1);
  return [pr, () => { for (let y = 0; y < 64; y += 4) for (let x = 0; x < 64; x += 4) {
    const i = (y * 64 + x) * 4, rgb = [base[i] / 255, base[i + 1] / 255, base[i + 2] / 255];
    gl.viewport(x, y, 4, 4);
    attrib(gl, 1, 3, [...rgb, ...rgb, ...rgb]); gl.drawArrays(gl.TRIANGLES, 0, 3); } }];
}
function setup(s, on) {
  const gl = ctx(s.w, s.h, 'webgl', {preserveDrawingBuffer: true, antialias: s.aa});
  if (!gl.getExtension('OES_standard_derivatives')) throw new Error('no derivatives');
  gl.viewport(0, 0, s.w, s.h);
  const [pr, draw] = s.draw(gl, on);
  const image = co => {
    if (on) { gl.uniform4fv(gl.getUniformLocation(pr, 'uA'), co[0]); gl.uniform4fv(gl.getUniformLocation(pr, 'uB'), co[1]); }
    draw();
    const out = s.float ? new Float32Array(s.w * s.h * 4) : new Uint8Array(s.w * s.h * 4);
    gl.readPixels(0, 0, s.w, s.h, gl.RGBA, s.float ? gl.FLOAT : gl.UNSIGNED_BYTE, out);
    return out;
  };
  return {gl, image};
}
function interpolators() {
  const out = {};
  for (const [group, scenes] of [['scene', SCENES], ['exact', EXACT]]) for (const [name, s] of Object.entries(scenes)) {
    try {
      const zero = ZERO, base = setup(s, false).image(zero), p = setup(s, true);
      const bits = a => new Uint32Array(a.buffer), b = bits(base), words = s.float ? 4 : 1;
      const count = a => { let n = 0; for (let i = 0; i < b.length; i += words) for (let k = 0; k < words; k++) if (a[i + k] !== b[i + k]) { n++; break; } return n; };
      const row = {group: group, pixels: s.w * s.h, zero_e: count(bits(p.image(zero)))};
      if (s.want) row.base_vs_written = count(bits(s.want()));
      for (const k of [12, 13, 14, 16]) {
        const m = Math.pow(2, -k), counts = [], images = new Set();
        let delta = 0, same = 0;
        for (let seed = 0; seed < 64; seed++) {
          const img = p.image(coefficients(seed, m)), u = bits(img), n = count(u);
          counts.push(n); if (!n) same++;
          if (!s.float) for (let i = 0; i < img.length; i++) delta = Math.max(delta, Math.abs(img[i] - base[i]));
          let h = 2166136261; for (let i = 0; i < u.length; i++) h = Math.imul(h ^ u[i], 16777619);
          images.add(h >>> 0);
        }
        counts.sort((x, y) => x - y);
        row['2^-' + k] = {min: counts[0], med: counts[32], max: counts[63], distinct: images.size, same_as_base: same, max_level: delta};
      }
      row.glError = p.gl.getError();
      out[name] = row;
    } catch (e) { out[name] = {group: group, error: String(e).slice(0, 160)}; }
  }
  return out;
}
// v.x == v.y: the same attribute through two varyings, and twice through one vec2
function ties() {
  const out = {};
  const gl = ctx(256, 256, 'webgl', {preserveDrawingBuffer: true, antialias: false});
  gl.getExtension('OES_standard_derivatives');
  const pr = program(gl, 'attribute vec2 p; attribute vec4 c; varying float a, b; varying vec2 w; void main(){a=c.x;b=c.x;w=c.xx;gl_Position=vec4(p,0.,1.);}',
    fragment('varying float a, b; varying vec2 w; void main(){vec2 q=P(w); gl_FragColor=vec4(P(a)==P(b)?0.:1., q.x==q.y?0.:1., P(a)==q.x?0.:1., 1.);}', true));
  attrib(gl, 0, 2, BIG); attrib(gl, 1, 4, [0.013, 0, 0, 1, 2.71, 0, 0, 1, 0.77, 0, 0, 1]);
  gl.viewport(0, 0, 256, 256);
  for (const k of [12, 13, 14, 16]) {
    const worst = [0, 0, 0];
    for (let seed = 0; seed < 64; seed++) {
      const co = coefficients(seed, Math.pow(2, -k));
      gl.uniform4fv(gl.getUniformLocation(pr, 'uA'), co[0]); gl.uniform4fv(gl.getUniformLocation(pr, 'uB'), co[1]);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      const o = read(gl, 256, 256), n = [0, 0, 0];
      for (let i = 0; i < o.length; i += 4) for (let j = 0; j < 3; j++) if (o[i + j]) n[j]++;
      for (let j = 0; j < 3; j++) worst[j] = Math.max(worst[j], n[j]);
    }
    out['2^-' + k] = {two_varyings: worst[0], vec2: worst[1], across: worst[2]};
  }
  out.glError = gl.getError();
  return out;
}
// a full square: the varying against the value computed from gl_FragCoord, in ulp of a float
function deviation(noised) {
  const out = {};
  for (const size of [256, 1024]) {
    const gl = ctx(size, size, 'webgl', {preserveDrawingBuffer: true, antialias: false});
    for (const e of ['OES_texture_float', 'WEBGL_color_buffer_float']) if (!gl.getExtension(e)) throw new Error('no ' + e);
    if (noised) gl.getExtension('OES_standard_derivatives');
    const t = texture(gl, size, size, gl.FLOAT, null, gl.NEAREST);
    const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    const pr = program(gl, UV_VS, fragment('varying vec2 v; varying vec4 k; void main(){gl_FragColor=vec4(P(v),0.,1.);}', noised));
    attrib(gl, 0, 2, BIG); attrib(gl, 1, 4, new Array(12).fill(1));
    gl.viewport(0, 0, size, size);
    const img = new Float32Array(size * size * 4), bits = new Int32Array(img.buffer), want = new Float32Array(1), wantBits = new Int32Array(want.buffer);
    const measure = co => {
      if (noised) { gl.uniform4fv(gl.getUniformLocation(pr, 'uA'), co[0]); gl.uniform4fv(gl.getUniformLocation(pr, 'uB'), co[1]); }
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.readPixels(0, 0, size, size, gl.RGBA, gl.FLOAT, img);
      const row = {ulp: 0, ulp_upper_half: 0, pixels_of_size: 0, values_off: 0};
      for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) for (let c = 0; c < 2; c++) {
        const i = (y * size + x) * 4 + c; want[0] = ((c ? y : x) + 0.5) / size;
        const d = Math.abs(bits[i] - wantBits[0]); if (!d) continue;
        row.values_off++; row.ulp = Math.max(row.ulp, d); if (want[0] >= 0.5) row.ulp_upper_half = Math.max(row.ulp_upper_half, d);
        row.pixels_of_size = Math.max(row.pixels_of_size, Math.abs(img[i] - want[0]) * size);
      }
      return row;
    };
    const rows = {};
    if (!noised) rows.plain = measure();
    else for (const k of [12, 13, 14, 16]) {
      const worst = {ulp: 0, ulp_upper_half: 0, pixels_of_size: 0, values_off: 0};
      for (let seed = 0; seed < (size > 256 ? 8 : 64); seed++) {
        const row = measure(coefficients(seed, Math.pow(2, -k)));
        for (const key in worst) worst[key] = Math.max(worst[key], row[key]);
      }
      rows['2^-' + k] = worst;
    }
    rows.glError = gl.getError();
    out[size] = rows;
  }
  return out;
}
"""

HTML = cr.page_html(PAGE_JS)


def _record(name: str, value) -> None:
    out = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence"
    out.mkdir(parents=True, exist_ok=True)
    (out / ("l07y-%s-%s.json" % (name, sys.platform))).write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


@pytest.mark.timeout(500, method="thread")
def test_record_the_interpolators(firefox_binary):
    with cr.launched(firefox_binary, HTML, noised=False) as page:
        _record("interpolators", cr.run(page, "interpolators()", 400))


@pytest.mark.timeout(500, method="thread")
def test_record_the_ties_and_the_distance(firefox_binary):
    with cr.launched(firefox_binary, HTML, noised=False) as page:
        _record("ties", cr.run(page, "ties()", 200))
        _record("distance-plain", cr.run(page, "deviation(false)", 100))
        _record("distance-noised", cr.run(page, "deviation(true)", 200))


@pytest.mark.timeout(400, method="thread")
def test_record_the_retail_distance(firefox_binary):
    with cr.serve(HTML) as url, RetailSession(retail_executable(), 1.0) as session:
        retail = RetailDriver(session)
        retail.goto(url)
        try:
            value = session.call("content", "WebDriver:ExecuteScript", {
                "script": "return Promise.resolve(deviation(false)).then(r => JSON.stringify(r));", "args": []})["value"]
            _record("distance-retail", json.loads(value))
        except Exception as error:
            _record("distance-retail", {"error": str(error)[:300]})
