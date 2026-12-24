"""PROBE, never merged: the noise born in the interpolators (emulated in the page), the pixel roads against retail, and the WebGPU canvas.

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


const PLAIN_VS = 'attribute vec2 p; void main(){gl_Position=vec4(p,0.,1.);}';
const SCALE = 8;

async function webglCopy() {
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const gl = drawGL(c, 'webgl2');
  const direct = new Uint8Array(W * H * 4);
  gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, direct);
  const tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.copyTexImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 0, 0, W, H, 0);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
  // draw the copy into a framebuffer of the magnified size
  const target = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, target);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, W * SCALE, H * SCALE, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
  const fb = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, target, 0);
  const shader = (type, src) => {
    const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  };
  const pr = gl.createProgram();
  gl.attachShader(pr, shader(gl.VERTEX_SHADER, 'attribute vec2 p; void main(){gl_Position=vec4(p,0.,1.);}'));
  gl.attachShader(pr, shader(gl.FRAGMENT_SHADER, 'precision highp float; uniform sampler2D t; uniform vec2 size;'
    + ' void main(){gl_FragColor=texture2D(t, gl_FragCoord.xy / size);}'));
  gl.linkProgram(pr); gl.useProgram(pr);
  const quad = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, quad);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const p = gl.getAttribLocation(pr, 'p');
  gl.enableVertexAttribArray(p); gl.vertexAttribPointer(p, 2, gl.FLOAT, false, 8, 0);
  gl.uniform2f(gl.getUniformLocation(pr, 'size'), W * SCALE, H * SCALE);
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.viewport(0, 0, W * SCALE, H * SCALE);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  const wide = new Uint8Array(W * SCALE * H * SCALE * 4);
  gl.readPixels(0, 0, W * SCALE, H * SCALE, gl.RGBA, gl.UNSIGNED_BYTE, wide);
  const copied = new Uint8Array(W * H * 4);
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++)
      copied.set(wide.subarray(((y * SCALE + 4) * W * SCALE + x * SCALE + 4) * 4).subarray(0, 4), (y * W + x) * 4);
  const errorCopy = gl.getError();

  // the same pixels through blitFramebuffer: resolve the default framebuffer at its size, then enlarge with NEAREST
  const c2 = document.createElement('canvas'); c2.width = W; c2.height = H;
  const g2 = drawGL(c2, 'webgl2');
  const framebuffer = (w, h) => {
    const rb = g2.createRenderbuffer(); g2.bindRenderbuffer(g2.RENDERBUFFER, rb);
    g2.renderbufferStorage(g2.RENDERBUFFER, g2.RGBA8, w, h);
    const f = g2.createFramebuffer(); g2.bindFramebuffer(g2.FRAMEBUFFER, f);
    g2.framebufferRenderbuffer(g2.FRAMEBUFFER, g2.COLOR_ATTACHMENT0, g2.RENDERBUFFER, rb);
    return f;
  };
  const same = framebuffer(W, H), big = framebuffer(W * SCALE, H * SCALE);
  g2.bindFramebuffer(g2.READ_FRAMEBUFFER, null); g2.bindFramebuffer(g2.DRAW_FRAMEBUFFER, same);
  g2.blitFramebuffer(0, 0, W, H, 0, 0, W, H, g2.COLOR_BUFFER_BIT, g2.NEAREST);
  g2.bindFramebuffer(g2.READ_FRAMEBUFFER, same); g2.bindFramebuffer(g2.DRAW_FRAMEBUFFER, big);
  g2.blitFramebuffer(0, 0, W, H, 0, 0, W * SCALE, H * SCALE, g2.COLOR_BUFFER_BIT, g2.NEAREST);
  g2.bindFramebuffer(g2.READ_FRAMEBUFFER, big);
  const wide2 = new Uint8Array(W * SCALE * H * SCALE * 4);
  g2.readPixels(0, 0, W * SCALE, H * SCALE, g2.RGBA, g2.UNSIGNED_BYTE, wide2);
  const blitted = new Uint8Array(W * H * 4);
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++)
      blitted.set(wide2.subarray(((y * SCALE + 4) * W * SCALE + x * SCALE + 4) * 4).subarray(0, 4), (y * W + x) * 4);
  const errorBlit = g2.getError();
  g2.bindFramebuffer(g2.READ_FRAMEBUFFER, null);
  const direct2 = new Uint8Array(W * H * 4);
  g2.readPixels(0, 0, W, H, g2.RGBA, g2.UNSIGNED_BYTE, direct2);

  // the same pixels through a PIXEL_PACK_BUFFER
  const pack = g2.createBuffer(); g2.bindBuffer(g2.PIXEL_PACK_BUFFER, pack);
  g2.bufferData(g2.PIXEL_PACK_BUFFER, W * H * 4, g2.STREAM_READ);
  g2.readPixels(0, 0, W, H, g2.RGBA, g2.UNSIGNED_BYTE, 0);
  g2.finish();
  const packed = new Uint8Array(W * H * 4);
  g2.getBufferSubData(g2.PIXEL_PACK_BUFFER, 0, packed);
  const errorPack = g2.getError();

  return {direct: Array.from(direct), copied: Array.from(copied), blitted: Array.from(blitted), direct2: Array.from(direct2),
          packed: Array.from(packed), errors: [errorCopy, errorBlit, errorPack]};
}


const BIG = [-1, -1, 3, -1, -1, 3];
const UV_VS = 'attribute vec2 p; attribute vec4 c; varying vec2 v; varying vec4 k; void main(){v=p*0.5+0.5;k=c;gl_Position=vec4(p,0.,1.);}';
const COLOUR_VS = 'attribute vec2 p; attribute vec3 c; varying vec3 v; void main(){v=c;gl_Position=vec4(p,0.,1.);}';
// ---- the pm's formula: v + dFdx(v)*ex(p) + dFdy(v)*ey(p), ex and ey linear on the screen
const HEAD = 'uniform vec3 uA, uB;\n#define P(v) ((v) + dFdx(v)*dot(uA,vec3(1.,gl_FragCoord.xy)) + dFdy(v)*dot(uB,vec3(1.,gl_FragCoord.xy)))\n';
function fragment(body, on) {
  return (on ? '#extension GL_OES_standard_derivatives : enable\n' : '') + 'precision highp float;\n' + (on ? HEAD : '#define P(v) (v)\n') + body;
}
function coefficients(seed, m, w, h) {
  const r = rng(1000 + seed * 7919), u = () => ((r() / 4294967296) * 2 - 1) * m / 3;
  for (let i = 0; i < 8; i++) r();
  return [[u(), u() / w, u() / h], [u(), u() / w, u() / h]];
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
    if (on) { gl.uniform3fv(gl.getUniformLocation(pr, 'uA'), co[0]); gl.uniform3fv(gl.getUniformLocation(pr, 'uB'), co[1]); }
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
      const zero = [[0, 0, 0], [0, 0, 0]], base = setup(s, false).image(zero), p = setup(s, true);
      const bits = a => new Uint32Array(a.buffer), b = bits(base), words = s.float ? 4 : 1;
      const count = a => { let n = 0; for (let i = 0; i < b.length; i += words) for (let k = 0; k < words; k++) if (a[i + k] !== b[i + k]) { n++; break; } return n; };
      const row = {group: group, pixels: s.w * s.h, zero_e: count(bits(p.image(zero)))};
      if (s.want) row.base_vs_written = count(bits(s.want()));
      for (const k of [10, 12, 14]) {
        const m = Math.pow(2, -k), counts = [], images = new Set();
        let delta = 0, same = 0;
        for (let seed = 0; seed < 64; seed++) {
          const img = p.image(coefficients(seed, m, s.w, s.h)), u = bits(img), n = count(u);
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
// the lit sphere drawn twice with one seed, each time read by every road
function twice() {
  const two = !!document.createElement('canvas').getContext('webgl2'), W = 128, H = 128;
  const gl = ctx(W, H, two ? 'webgl2' : 'webgl', {preserveDrawingBuffer: true, antialias: true});
  if (!two) gl.getExtension('OES_standard_derivatives');
  const vs = 'attribute vec3 p; varying vec3 vn, vp; void main(){vn=p;vp=p;gl_Position=vec4(p.xy,p.z*0.5,1.);}';
  const fs = fragment('varying vec3 vn, vp; void main(){' + LIT_BODY + ' gl_FragColor=o;}', true);
  const pr = two ? program(gl, '#version 300 es\n' + vs.replace('attribute', 'in').replace('varying', 'out'),
      '#version 300 es\nprecision highp float; out vec4 colour;\n' + HEAD + 'in vec3 vn, vp; void main(){' + LIT_BODY + ' colour=o;}')
    : program(gl, vs, fs);
  const d = sphere(); attrib(gl, 0, 3, d); gl.enable(gl.DEPTH_TEST);
  const co = coefficients(5, Math.pow(2, -10), W, H);
  gl.uniform3fv(gl.getUniformLocation(pr, 'uA'), co[0]); gl.uniform3fv(gl.getUniformLocation(pr, 'uB'), co[1]);
  const read4 = () => { const o = new Uint8Array(W * H * 4); gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, o); return o; };
  const out = {context: two ? 'webgl2' : 'webgl', draws: []};
  for (let pass = 0; pass < 2; pass++) {
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, W, H);
    gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, d.length / 3);
    const roads = {readPixels: b64(read4())};
    roads.png = gl.canvas.toDataURL('image/png').split(',')[1];
    if (two) {
      const pack = gl.createBuffer(); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pack);
      gl.bufferData(gl.PIXEL_PACK_BUFFER, W * H * 4, gl.STREAM_READ);
      gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, 0); gl.finish();
      const o = new Uint8Array(W * H * 4); gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, o); roads.PBO = b64(o);
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
    }
    const t = texture(gl, W, H, gl.UNSIGNED_BYTE, null, gl.NEAREST);
    gl.copyTexImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 0, 0, W, H, 0);
    const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    roads.copyTexImage2D = b64(read4());
    if (two) {
      const rb = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, rb); gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA8, W, H);
      const g = gl.createFramebuffer(); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, g);
      gl.framebufferRenderbuffer(gl.DRAW_FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, rb);
      gl.bindFramebuffer(gl.READ_FRAMEBUFFER, null); gl.blitFramebuffer(0, 0, W, H, 0, 0, W, H, gl.COLOR_BUFFER_BIT, gl.NEAREST);
      gl.bindFramebuffer(gl.READ_FRAMEBUFFER, g); roads.blit = b64(read4());
    }
    roads.glError = gl.getError();
    out.draws.push(roads);
  }
  return out;
}
// WebGPU: what the canvas holds after each way of writing it, and what each way of reading gives back
async function webgpuRoads() {
  const out = {};
  try {
    const adapter = await navigator.gpu.requestAdapter(), device = await adapter.requestDevice();
    const format = navigator.gpu.getPreferredCanvasFormat(), n = 8;
    out.format = format;
    const want = randomRGBA(n * n, 19, true), up = want.slice();
    if (format === 'bgra8unorm') for (let i = 0; i < up.length; i += 4) { up[i] = want[i + 2]; up[i + 2] = want[i]; }
    out.want = b64(want); out.written = b64(up); out.cases = {};
    const U = GPUTextureUsage;
    for (const how of ['writeTexture', 'copyTextureToTexture', 'render clear']) for (const read of ['toDataURL', 'drawImage', 'toDataURL after onSubmittedWorkDone']) {
      const canvas = document.createElement('canvas'); canvas.width = n; canvas.height = n; document.body.appendChild(canvas);
      const context = canvas.getContext('webgpu');
      context.configure({device, format, alphaMode: 'opaque', usage: U.RENDER_ATTACHMENT | U.COPY_DST | U.COPY_SRC});
      device.pushErrorScope('validation');
      const target = context.getCurrentTexture(), encoder = device.createCommandEncoder();
      if (how === 'writeTexture') device.queue.writeTexture({texture: target}, up, {bytesPerRow: n * 4}, [n, n]);
      if (how === 'copyTextureToTexture') {
        const source = device.createTexture({size: [n, n], format, usage: U.COPY_SRC | U.COPY_DST});
        device.queue.writeTexture({texture: source}, up, {bytesPerRow: n * 4}, [n, n]);
        encoder.copyTextureToTexture({texture: source}, {texture: target}, [n, n]);
      }
      if (how === 'render clear') encoder.beginRenderPass({colorAttachments: [{view: target.createView(),
        clearValue: {r: 200 / 255, g: 100 / 255, b: 50 / 255, a: 1}, loadOp: 'clear', storeOp: 'store'}]}).end();
      const back = device.createBuffer({size: 256 * n, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ});
      encoder.copyTextureToBuffer({texture: target}, {buffer: back, bytesPerRow: 256}, [n, n]);
      device.queue.submit([encoder.finish()]);
      const got = {};
      try {
        if (read === 'toDataURL after onSubmittedWorkDone') await device.queue.onSubmittedWorkDone();
        if (read === 'drawImage') {
          const flat = document.createElement('canvas'); flat.width = n; flat.height = n;
          const two = flat.getContext('2d'); two.drawImage(canvas, 0, 0); got.rgba = b64(two.getImageData(0, 0, n, n).data);
        } else got.png = canvas.toDataURL('image/png').split(',')[1];
        await back.mapAsync(GPUMapMode.READ);
        const raw = new Uint8Array(back.getMappedRange()), bytes = new Uint8Array(n * n * 4);
        for (let y = 0; y < n; y++) bytes.set(raw.subarray(y * 256, y * 256 + n * 4), y * n * 4);
        got.texture = b64(bytes);
      } catch (e) { got.error = String(e).slice(0, 160); }
      const invalid = await device.popErrorScope(); if (invalid) got.validation = invalid.message.slice(0, 200);
      out.cases[how + ' / ' + read] = got;
      canvas.remove();
    }
  } catch (e) { out.error = String(e).slice(0, 160); }
  return out;
}
"""

HTML = cr.page_html(PAGE_JS)


def _record(name: str, value) -> None:
    out = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence"
    out.mkdir(parents=True, exist_ok=True)
    (out / ("l07y-%s-%s.json" % (name, sys.platform))).write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


def _twice(got) -> dict:
    """Differing pixels of every road of both draws against readPixels of the first draw."""
    first = base64.b64decode(got["draws"][0]["readPixels"])
    top = b"".join(reversed([first[y * 512:(y + 1) * 512] for y in range(128)]))
    out = {"context": got["context"]}
    for number, roads in enumerate(got["draws"], 1):
        for name, value in roads.items():
            key = "draw %d %s" % (number, name)
            if name == "glError":
                out[key] = value
            elif name == "png":
                out[key] = cr.differing_pixels(top, cr.rgba_of_image(pb.unfiltered(base64.b64decode(value))))
            else:
                out[key] = cr.differing_pixels(first, base64.b64decode(value))
    return out


def _copies(got) -> dict:
    direct, direct2 = bytes(got["direct"]), bytes(got["direct2"])
    return {"pixels": len(direct) // 4,
            "copyTexImage2D_differ": cr.differing_pixels(direct, bytes(got["copied"])),
            "blitFramebuffer_differ": cr.differing_pixels(direct2, bytes(got["blitted"])),
            "pixel_pack_buffer_differ": cr.differing_pixels(direct2, bytes(got["packed"])),
            "gl_errors_copy_blit_pack": got["errors"]}


def _webgpu(got) -> dict:
    """The raw answers, and for each case the differing pixels of the texture and of the image against what was written."""
    if "error" in got:
        return got
    want, written = base64.b64decode(got["want"]), base64.b64decode(got["written"])
    clear_rgba = bytes((200, 100, 50, 255)) * 64
    clear_stored = bytes((50, 100, 200, 255)) * 64 if got["format"] == "bgra8unorm" else clear_rgba
    for name, case in got["cases"].items():
        rgba, stored = (clear_rgba, clear_stored) if name.startswith("render") else (want, written)
        if "texture" in case:
            case["texture_differ"] = cr.differing_pixels(stored, base64.b64decode(case["texture"]))
        if "png" in case:
            image = cr.rgba_of_image(pb.unfiltered(base64.b64decode(case["png"])))
            case["image_differ"] = cr.differing_pixels(rgba, image)
            case["image_first"] = list(image[:16])
        if "rgba" in case:
            image = base64.b64decode(case["rgba"])
            case["image_differ"] = cr.differing_pixels(rgba, image)
            case["image_first"] = list(image[:16])
        case["wanted_first"] = list(rgba[:16])
    return got


@pytest.mark.timeout(500, method="thread")
def test_record_the_interpolators(firefox_binary):
    with cr.launched(firefox_binary, HTML, noised=False) as page:
        _record("interpolators", cr.run(page, "interpolators()", 400))
        _record("twice-ours", _twice(cr.run(page, "twice()")))
        _record("copies-ours", _copies(cr.run(page, "webglCopy()")))


@pytest.mark.timeout(400, method="thread")
def test_record_the_retail_roads(firefox_binary):
    with cr.serve(HTML) as url, RetailSession(retail_executable(), 1.0) as session:
        retail = RetailDriver(session)
        retail.goto(url)

        def call(expression):
            value = session.call("content", "WebDriver:ExecuteScript", {
                "script": "return Promise.resolve(%s).then(r => JSON.stringify(r));" % expression, "args": []})["value"]
            return json.loads(value)

        for name, expression, table in (("twice", "twice()", _twice), ("copies", "webglCopy()", _copies)):
            try:
                _record(name + "-retail", table(call(expression)))
            except Exception as error:
                _record(name + "-retail", {"error": str(error)[:300]})


@pytest.mark.timeout(400, method="thread")
def test_record_the_webgpu_canvas(firefox_binary):
    for noised in (False, True):
        with cr.launched(firefox_binary, HTML, noised=noised) as page:
            _record("webgpu-%s" % ("noise-on" if noised else "noise-off"), _webgpu(cr.run(page, "webgpuRoads()")))
