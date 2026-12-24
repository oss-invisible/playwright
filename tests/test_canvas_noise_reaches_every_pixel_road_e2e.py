"""PROBE, never merged: (1) exact colours under the canvas noise, ours against retail; (2) a perturbation of the varyings, emulated in the page.

Measurement only: no assertion about the product. Run: pytest tests/test_canvas_noise_reaches_every_pixel_road_e2e.py -m e2e -v
"""
from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

import _canvas_readers as cr
import _page_bytes as pb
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

// ---- measurement 1: what a real GPU returns exactly
const PLAIN_VS = 'attribute vec2 p; void main(){gl_Position=vec4(p,0.,1.);}';
const COLOUR_VS = 'attribute vec2 p; attribute vec3 c; varying vec3 v; void main(){v=c;gl_Position=vec4(p,0.,1.);}';
const UV_VS = 'attribute vec2 p; varying vec2 v; void main(){v=p*0.5+0.5;gl_Position=vec4(p,0.,1.);}';
const BIG = [-1, -1, 3, -1, -1, 3];

function scissorGrid(gl, n, data) {
  gl.enable(gl.SCISSOR_TEST);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const i = (y * n + x) * 4;
    gl.scissor(x, y, 1, 1); gl.clearColor(data[i] / 255, data[i + 1] / 255, data[i + 2] / 255, 1); gl.clear(gl.COLOR_BUFFER_BIT);
  }
  gl.disable(gl.SCISSOR_TEST);
}
// n x n pixels in squares of side `cell`, each drawn with one constant colour, from a uniform or from a varying that is constant
function shaderGrid(gl, n, cell, viaVarying) {
  const k = n / cell, base = randomRGBA(k * k, 77 + n + cell, true), data = new Uint8Array(n * n * 4);
  const pr = viaVarying ? program(gl, COLOUR_VS, 'precision mediump float; varying vec3 v; void main(){gl_FragColor=vec4(v,1.);}')
                        : program(gl, PLAIN_VS, 'precision mediump float; uniform vec3 u; void main(){gl_FragColor=vec4(u,1.);}');
  attrib(gl, 0, 2, BIG);
  for (let y = 0; y < k; y++) for (let x = 0; x < k; x++) {
    const i = (y * k + x) * 4, rgb = [base[i] / 255, base[i + 1] / 255, base[i + 2] / 255];
    if (viaVarying) gl.vertexAttrib3fv(1, rgb); else gl.uniform3fv(gl.getUniformLocation(pr, 'u'), rgb);
    gl.viewport(x * cell, y * cell, cell, cell); gl.drawArrays(gl.TRIANGLES, 0, 3);
    for (let dy = 0; dy < cell; dy++) for (let dx = 0; dx < cell; dx++)
      data.set(base.subarray(i, i + 4), ((y * cell + dy) * n + x * cell + dx) * 4);
  }
  return data;
}
function textured(gl, n, data, filter, fbo) {
  if (fbo) {
    const t = texture(gl, n, n, gl.UNSIGNED_BYTE, null, gl.NEAREST);
    const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
  }
  program(gl, UV_VS, 'precision highp float; uniform sampler2D t; varying vec2 v; void main(){gl_FragColor=texture2D(t,v);}');
  attrib(gl, 0, 2, BIG);
  texture(gl, n, n, gl.UNSIGNED_BYTE, data, filter);
  gl.viewport(0, 0, n, n); gl.drawArrays(gl.TRIANGLES, 0, 3);
}
function exact1() {
  const kind = kind1(), out = {kind: kind, cases: {}};
  const run = (name, n, canvasToo, f) => {
    try {
      const gl = ctx(n, n, kind);
      const want = f(gl);
      const got = {want: b64(want), readPixels: b64(read(gl, n, n)), n: n};
      if (canvasToo) got.png = gl.canvas.toDataURL('image/png').split(',')[1];
      got.glError = gl.getError();
      out.cases[name] = got;
    } catch (e) { out.cases[name] = {error: String(e).slice(0, 160)}; }
  };
  for (const n of [8, 64]) {
    run('a scissor+clear ' + n, n, true, gl => { const d = randomRGBA(n * n, 11 + n, true); scissorGrid(gl, n, d); return d; });
    run('b shader uniform ' + n, n, true, gl => shaderGrid(gl, n, 1, false));
    run('b shader varying ' + n, n, true, gl => shaderGrid(gl, n, 1, true));
  }
  run('b shader squares 4px 64', 64, true, gl => shaderGrid(gl, 64, 4, false));
  run('c texture NEAREST 64', 64, true, gl => { const d = randomRGBA(4096, 31, true); textured(gl, 64, d, gl.NEAREST); return d; });
  run('c texture LINEAR 64', 64, true, gl => { const d = randomRGBA(4096, 31, true); textured(gl, 64, d, gl.LINEAR); return d; });
  run('d data in user FBO 64', 64, false, gl => { const d = randomRGBA(4096, 41, false); textured(gl, 64, d, gl.NEAREST, true); return d; });
  return out;
}
async function webgpuExact() {
  try {
    const adapter = await navigator.gpu.requestAdapter();
    const device = await adapter.requestDevice();
    const out = {};
    const format = navigator.gpu.getPreferredCanvasFormat();
    for (const n of [8, 64]) {
      const canvas = document.createElement('canvas'); canvas.width = n; canvas.height = n;
      const context = canvas.getContext('webgpu');
      context.configure({device, format, alphaMode: 'opaque', usage: GPUTextureUsage.RENDER_ATTACHMENT | GPUTextureUsage.COPY_DST});
      const want = randomRGBA(n * n, 11 + n, true), up = want.slice();
      if (format === 'bgra8unorm') for (let i = 0; i < up.length; i += 4) { up[i] = want[i + 2]; up[i + 2] = want[i]; }
      device.queue.writeTexture({texture: context.getCurrentTexture()}, up, {bytesPerRow: n * 4}, [n, n]);
      device.queue.submit([]);
      out['e webgpu writeTexture ' + n] = {want: b64(want), png: canvas.toDataURL('image/png').split(',')[1], n: n, topDown: true};
    }
    return {cases: out};
  } catch (e) { return {cases: {'e webgpu writeTexture': {error: String(e).slice(0, 160)}}}; }
}

// ---- measurement 2: every varying v read as v + dFdx(v)*ex + dFdy(v)*ey, emulated in the shader
const P = '#define P(v) ((v) + dFdx(v)*uE.x + dFdy(v)*uE.y)\n';
function fragment(body, on) {
  return (on ? '#extension GL_OES_standard_derivatives : enable\n' : '') + 'precision highp float;\n'
    + (on ? 'uniform vec2 uE;\n' + P : '#define P(v) (v)\n') + body;
}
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
  texturedQuad: {w: 128, h: 128, aa: true, draw(gl, on) {
    const pr = program(gl, UV_VS, fragment('uniform sampler2D t; varying vec2 v; void main(){gl_FragColor=texture2D(t,P(v));}', on));
    attrib(gl, 0, 2, BIG); texture(gl, 64, 64, gl.UNSIGNED_BYTE, randomRGBA(4096, 55, true), gl.LINEAR);
    return [pr, () => gl.drawArrays(gl.TRIANGLES, 0, 3)];
  }},
};
function quadScene(seed, filter, fbo) {
  return {w: 64, h: 64, aa: false, want: () => randomRGBA(4096, seed, !fbo), draw(gl, on) {
    if (fbo) {
      const t = texture(gl, 64, 64, gl.UNSIGNED_BYTE, null, gl.NEAREST);
      const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    }
    const pr = program(gl, UV_VS, fragment('uniform sampler2D t; varying vec2 v; void main(){gl_FragColor=texture2D(t,P(v));}', on));
    attrib(gl, 0, 2, BIG); texture(gl, 64, 64, gl.UNSIGNED_BYTE, this.want(), filter(gl));
    return [pr, () => gl.drawArrays(gl.TRIANGLES, 0, 3)];
  }};
}
const floats = () => { const r = rng(91), a = new Float32Array(4096 * 4); for (let i = 0; i < a.length; i++) a[i] = (r() >>> 8) / 16777.216; return a; };
const EXACT = {
  'b constant varying 64': {w: 64, h: 64, aa: false, draw(gl, on) {
    const pr = program(gl, COLOUR_VS, fragment('varying vec3 v; void main(){gl_FragColor=vec4(P(v),1.);}', on));
    attrib(gl, 0, 2, BIG);
    const base = randomRGBA(4096, 78, true);
    return [pr, () => { for (let y = 0; y < 64; y += 4) for (let x = 0; x < 64; x += 4) {
      const i = (y * 64 + x) * 4; gl.vertexAttrib3f(1, base[i] / 255, base[i + 1] / 255, base[i + 2] / 255);
      gl.viewport(x, y, 4, 4); gl.drawArrays(gl.TRIANGLES, 0, 3); } }];
  }},
  'c texture NEAREST 1:1': quadScene(31, gl => gl.NEAREST, false),
  'c texture LINEAR 1:1': quadScene(31, gl => gl.LINEAR, false),
  'd data in user FBO': quadScene(41, gl => gl.NEAREST, true),
  'float texture LINEAR at texel centres': {w: 64, h: 64, aa: false, float: true, want: floats, draw(gl, on) {
    for (const e of ['OES_texture_float', 'OES_texture_float_linear', 'WEBGL_color_buffer_float'])
      if (!gl.getExtension(e)) throw new Error('no ' + e);
    const t = texture(gl, 64, 64, gl.FLOAT, null, gl.NEAREST);
    const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    const pr = program(gl, UV_VS, fragment('uniform sampler2D t; varying vec2 v; void main(){gl_FragColor=texture2D(t,P(v));}', on));
    attrib(gl, 0, 2, BIG); texture(gl, 64, 64, gl.FLOAT, floats(), gl.LINEAR);
    return [pr, () => gl.drawArrays(gl.TRIANGLES, 0, 3)];
  }},
};
function setup(s, on) {
  const gl = ctx(s.w, s.h, 'webgl', {preserveDrawingBuffer: true, antialias: s.aa});
  if (!gl.getExtension('OES_standard_derivatives')) throw new Error('no derivatives');
  const [pr, draw] = s.draw(gl, on);
  gl.viewport(0, 0, s.w, s.h);
  const image = (ex, ey) => {
    if (on) gl.uniform2f(gl.getUniformLocation(pr, 'uE'), ex, ey);
    draw();
    const out = s.float ? new Float32Array(s.w * s.h * 4) : new Uint8Array(s.w * s.h * 4);
    gl.readPixels(0, 0, s.w, s.h, gl.RGBA, s.float ? gl.FLOAT : gl.UNSIGNED_BYTE, out);
    return new Uint32Array(out.buffer);
  };
  return {gl, image, draw};
}
// pixels of a that differ from b, a pixel being 1 word (bytes) or 4 words (floats)
function diff(a, b, words) {
  let n = 0;
  for (let i = 0; i < a.length; i += words) for (let k = 0; k < words; k++) if (a[i + k] !== b[i + k]) { n++; break; }
  return n;
}
function measure2() {
  const out = {};
  for (const [group, scenes] of [['scene', SCENES], ['exact', EXACT]]) for (const [name, s] of Object.entries(scenes)) {
    try {
      const words = s.float ? 4 : 1, base = setup(s, false).image(0, 0), p = setup(s, true);
      const row = {group: group, pixels: s.w * s.h, zeroE_vs_base: diff(p.image(0, 0), base, words)};
      if (s.want) { const w = s.want(); row.base_vs_written = diff(base, new Uint32Array(w.buffer), words); }
      for (const k of [8, 10, 12]) {
        const m = Math.pow(2, -k), counts = [], images = new Set();
        for (let d = 0; d < 64; d++) {
          const a = 2 * Math.PI * (d + 0.5) / 64, img = p.image(m * Math.cos(a), m * Math.sin(a));
          counts.push(diff(img, base, words));
          let h = 2166136261; for (let i = 0; i < img.length; i++) h = Math.imul(h ^ img[i], 16777619);
          images.add(h >>> 0);
        }
        counts.sort((x, y) => x - y);
        row['2^-' + k] = {min: counts[0], med: counts[32], max: counts[63], distinct: images.size};
      }
      row.glError = p.gl.getError();
      out[name] = row;
    } catch (e) { out[name] = {group: group, error: String(e).slice(0, 160)}; }
  }
  return out;
}
function cost() {
  const out = {};
  for (const name of ['star', 'texturedQuad']) {
    const s = Object.assign({}, SCENES[name], {w: 512, h: 512});
    for (const on of [false, true]) {
      const q = setup(s, on), one = new Uint8Array(4), times = [];
      if (on) q.image(0.001, 0.001);
      for (let r = 0; r < 7; r++) {
        const t0 = performance.now();
        for (let i = 0; i < 20; i++) q.draw();
        q.gl.readPixels(0, 0, 1, 1, q.gl.RGBA, q.gl.UNSIGNED_BYTE, one);
        times.push((performance.now() - t0) / 20);
      }
      times.sort((a, b) => a - b);
      out[name + (on ? ' perturbed' : ' base')] = times[3];
    }
  }
  return out;
}
"""

HTML = cr.page_html(PAGE_JS)


def _record(name: str, value) -> None:
    out = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence"
    out.mkdir(parents=True, exist_ok=True)
    (out / ("l07x-%s-%s.json" % (name, sys.platform))).write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    print("L07X %s %s %s" % (name, sys.platform, json.dumps(value, sort_keys=True)))


def _count(cases) -> dict:
    """Pixels that are not the value written, by readPixels (bottom row first) and by toDataURL (top row first)."""
    out = {}
    for name, got in cases.items():
        if "error" in got:
            out[name] = got
            continue
        n = got["n"]
        want = base64.b64decode(got["want"])
        rows = [want[y * n * 4:(y + 1) * n * 4] for y in range(n)]
        row = {"pixels": n * n}
        if "readPixels" in got:
            row["readPixels"] = cr.differing_pixels(want, base64.b64decode(got["readPixels"]))
        if "png" in got:
            image = pb.unfiltered(base64.b64decode(got["png"]))
            top = want if got.get("topDown") else b"".join(reversed(rows))
            row["toDataURL"] = cr.differing_pixels(top, cr.rgba_of_image(image))
        if got.get("glError"):
            row["glError"] = got["glError"]
        out[name] = row
    return out


def _ours(firefox_binary, noised):
    with cr.launched(firefox_binary, HTML, noised=noised) as page:
        first = cr.run(page, "exact1()")
        second = cr.run(page, "webgpuExact()")
    return {"context": first["kind"], **_count(first["cases"]), **_count(second["cases"])}


@pytest.mark.timeout(400, method="thread")
def test_record_the_exact_colours(firefox_binary):
    table = {"noise on": _ours(firefox_binary, True), "noise declared off": _ours(firefox_binary, False)}
    try:
        with cr.serve(HTML) as url, RetailSession(retail_executable(), 1.0) as session:
            retail = RetailDriver(session)
            retail.goto(url)

            def call(expression):
                value = session.call("content", "WebDriver:ExecuteScript", {
                    "script": "return Promise.resolve(%s).then(r => JSON.stringify(r));" % expression, "args": []})["value"]
                return json.loads(value)

            first, second = call("exact1()"), call("webgpuExact()")
            table["retail 159"] = {"context": first["kind"], **_count(first["cases"]), **_count(second["cases"])}
    except Exception as error:
        table["retail 159"] = "no number: %s" % str(error)[:300]
    for who, value in table.items():
        _record("exact-%s" % who.replace(" ", "-"), value)


@pytest.mark.timeout(400, method="thread")
def test_record_the_perturbed_varyings(firefox_binary):
    with cr.launched(firefox_binary, HTML, noised=False) as page:
        for name, row in cr.run(page, "measure2()", 300).items():
            _record("perturb-%s" % name.replace(" ", "-").replace(":", ""), row)
        _record("perturb-cost-ms-per-draw", cr.run(page, "cost()", 120))
