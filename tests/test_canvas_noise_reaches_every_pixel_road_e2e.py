"""The canvas noise reaches every road by which a page can read the pixels it drew, and costs no synchronous read (e2e, every OS).

``fingerprint/canvas/noise-projection`` applies the noise where a page READS a canvas. A copy made on the GPU keeps the
pixels as drawn, and reading that copy is another road: a page that compares the two sees two values for one pixel. And the noise of a
``readPixels`` into a ``PIXEL_PACK_BUFFER`` is computed from two reads that wait for the GPU, where retail returns at once.

Three measurements, each on one canvas, one scene (the scene of ``_canvas_readers``), with the noise declared on:

* WebGL2: ``readPixels`` of the canvas, against the same pixels copied with ``copyTexImage2D`` into a texture and drawn 8 times larger
  with ``NEAREST``, read at the middle of each block (a flat block holds no noise, so what is read is the copied pixel);
* WebGPU: ``toDataURL`` of the canvas, against ``copyTextureToBuffer`` of its current texture;
* the time of a ``readPixels`` into a ``PIXEL_PACK_BUFFER`` behind a slow draw, against the same with the noise declared off.

Run: pytest tests/test_canvas_noise_reaches_every_pixel_road_e2e.py -m e2e -v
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

const WGSL = `
struct VOut { @builtin(position) pos : vec4<f32>, @location(0) color : vec3<f32> };
@vertex fn vs(@location(0) p : vec2<f32>, @location(1) c : vec3<f32>) -> VOut {
  var o : VOut; o.pos = vec4<f32>(p, 0.0, 1.0); o.color = c; return o;
}
@fragment fn fs(@location(0) color : vec3<f32>) -> @location(0) vec4<f32> { return vec4<f32>(color, 1.0); }`;

async function webgpuCopy() {
  const adapter = await navigator.gpu.requestAdapter();
  const device = await adapter.requestDevice();
  const canvas = document.createElement('canvas'); canvas.width = W; canvas.height = H;
  document.body.appendChild(canvas);
  const context = canvas.getContext('webgpu');
  const format = navigator.gpu.getPreferredCanvasFormat();
  context.configure({device, format, alphaMode: 'opaque', usage: GPUTextureUsage.RENDER_ATTACHMENT | GPUTextureUsage.COPY_SRC});
  const data = new Float32Array(starVertices());
  const vertices = device.createBuffer({size: data.byteLength, usage: GPUBufferUsage.VERTEX, mappedAtCreation: true});
  new Float32Array(vertices.getMappedRange()).set(data);
  vertices.unmap();
  const module = device.createShaderModule({code: WGSL});
  const pipeline = device.createRenderPipeline({
    layout: 'auto',
    vertex: {module, entryPoint: 'vs', buffers: [{arrayStride: 20, attributes: [
      {shaderLocation: 0, offset: 0, format: 'float32x2'}, {shaderLocation: 1, offset: 8, format: 'float32x3'}]}]},
    fragment: {module, entryPoint: 'fs', targets: [{format}]},
    primitive: {topology: 'triangle-list'},
  });
  const stride = Math.ceil(W * 4 / 256) * 256;
  const back = device.createBuffer({size: stride * H, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ});
  const encoder = device.createCommandEncoder();
  const texture = context.getCurrentTexture();
  const pass = encoder.beginRenderPass({colorAttachments: [{
    view: texture.createView(), clearValue: {r: 1, g: 1, b: 1, a: 1}, loadOp: 'clear', storeOp: 'store'}]});
  pass.setPipeline(pipeline); pass.setVertexBuffer(0, vertices); pass.draw(30); pass.end();
  encoder.copyTextureToBuffer({texture}, {buffer: back, bytesPerRow: stride}, [W, H]);
  device.queue.submit([encoder.finish()]);
  const url = canvas.toDataURL('image/png').split(',')[1];
  await back.mapAsync(GPUMapMode.READ);
  const raw = new Uint8Array(back.getMappedRange());
  const copied = new Uint8Array(W * H * 4);
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) {
      const i = y * stride + x * 4, o = (y * W + x) * 4;
      const bgra = format === 'bgra8unorm';
      copied[o] = raw[i + (bgra ? 2 : 0)]; copied[o + 1] = raw[i + 1]; copied[o + 2] = raw[i + (bgra ? 0 : 2)]; copied[o + 3] = raw[i + 3];
    }
  return {readers: {'toDataURL.png': url}, copied: Array.from(copied)};
}

function pboTime() {
  const c = document.createElement('canvas'); c.width = 512; c.height = 512;
  const gl = drawGL(c, 'webgl2');
  const pr = gl.createProgram();
  const shader = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
  gl.attachShader(pr, shader(gl.VERTEX_SHADER, 'attribute vec2 p; void main(){gl_Position=vec4(p,0.,1.);}'));
  gl.attachShader(pr, shader(gl.FRAGMENT_SHADER, 'precision highp float; void main(){float a=gl_FragCoord.x;'
    + ' for(int i=0;i<200;i++){a=sin(a)+1.1;} gl_FragColor=vec4(fract(a),0.,0.,1.);}'));
  gl.linkProgram(pr); gl.useProgram(pr);
  const quad = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, quad);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const p = gl.getAttribLocation(pr, 'p');
  gl.enableVertexAttribArray(p); gl.vertexAttribPointer(p, 2, gl.FLOAT, false, 8, 0);
  const pbo = gl.createBuffer();
  gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo);
  gl.bufferData(gl.PIXEL_PACK_BUFFER, 512 * 512 * 4, gl.STREAM_READ);
  const times = [];
  for (let i = 0; i < 7; i++) {
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    const t0 = performance.now();
    gl.readPixels(0, 0, 512, 512, gl.RGBA, gl.UNSIGNED_BYTE, 0);
    times.push(performance.now() - t0);
    gl.finish();
  }
  times.sort((a, b) => a - b);
  return times[3];
}
"""

HTML = cr.page_html(PAGE_JS)


def _measure(firefox_binary, call: str, noised: bool = True):
    with cr.launched(firefox_binary, HTML, noised=noised) as page:
        return cr.run(page, call)


def _record(name: str, value) -> None:
    """The numbers of a measurement, printed and left beside the evidence the run uploads."""
    out = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence"
    out.mkdir(parents=True, exist_ok=True)
    (out / ("l07-%s-%s.json" % (name, sys.platform))).write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    print("L07 %s %s %s" % (name, sys.platform, json.dumps(value, sort_keys=True)))


@pytest.mark.timeout(400, method="thread")
def test_record_the_roads_of_a_webgl_canvas(firefox_binary):
    table = {}
    direct_reads = {}
    for noised in (True, False):
        got = _measure(firefox_binary, "webglCopy()", noised=noised)
        direct, direct2 = bytes(got["direct"]), bytes(got["direct2"])
        direct_reads[noised] = direct
        table["noise on" if noised else "noise declared off"] = {
            "pixels": len(direct) // 4,
            "copyTexImage2D_differ": cr.differing_pixels(direct, bytes(got["copied"])),
            "blitFramebuffer_differ": cr.differing_pixels(direct2, bytes(got["blitted"])),
            "pixel_pack_buffer_differ": cr.differing_pixels(direct2, bytes(got["packed"])),
            "gl_errors_copy_blit_pack": got["errors"],
        }
    table["readPixels_noise_on_vs_off_differ"] = cr.differing_pixels(direct_reads[True], direct_reads[False])
    _record("webgl-roads", table)
    on = table["noise on"]
    assert on["gl_errors_copy_blit_pack"] == [0, 0, 0], table
    assert on["copyTexImage2D_differ"] == on["blitFramebuffer_differ"] == on["pixel_pack_buffer_differ"] == 0, (
        "two values for one pixel: %s" % table)


@pytest.mark.timeout(400, method="thread")
def test_record_the_webgpu_copy(firefox_binary):
    table = {}
    for noised in (True, False):
        got = _measure(firefox_binary, "webgpuCopy()", noised=noised)
        url = cr.decode(got["readers"])["toDataURL.png"]
        table["noise on" if noised else "noise declared off"] = {
            "pixels": len(url) // 4, "copyTextureToBuffer_differ": cr.differing_pixels(url, bytes(got["copied"]))}
    _record("webgpu-copy", table)
    assert table["noise on"]["copyTextureToBuffer_differ"] == 0, "two values for one pixel: %s" % table


@pytest.mark.timeout(600, method="thread")
def test_record_the_time_of_readpixels_into_a_pixel_pack_buffer(firefox_binary):
    table = {"ours noise on": _measure(firefox_binary, "pboTime()"),
             "ours noise declared off": _measure(firefox_binary, "pboTime()", noised=False)}
    try:
        with cr.serve(HTML) as url, RetailSession(retail_executable(), 1.0) as session:
            retail = RetailDriver(session)
            retail.goto(url)
            table["retail 159"] = retail.eval("pboTime()")
    except Exception as error:  # a runner with no webgl2 in the retail browser still records ours
        table["retail 159"] = "no number: %s" % str(error)[:200]
    _record("pbo-time-ms-median-of-7", table)
    assert table["ours noise on"] <= 5 * table["ours noise declared off"] + 2, "the read waits: %s" % table
