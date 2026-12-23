"""What a page reads of a canvas in a form other than RGBA8 carries no canvas noise: a declared difference from the RGBA8 reads (e2e, every OS).
stock-test: tests/test_reads_outside_rgba8_are_not_noised_e2e.py::test_a_webgpu_canvas_copied_to_a_buffer_differs_from_its_todataurl_only_in_the_noise_of_edge_pixels

The engine noises the pixels of a WebGL or WebGPU canvas where a page reads them as RGBA8 (``gfx::StealthProjectPixels``: the low bit of
R, G and B of edge pixels, from the noise seed). Two other roads read what the GPU drew and are left as Firefox has them:

* ``readPixels`` of a format that is not RGBA8 (float here). An exact computation in the GPU (a copied float texture, a network run in the
  page) answers as on a retail Firefox; noise there would show with one draw and would break real pages.
* ``copyTextureToBuffer`` of the texture of a WebGPU canvas. The same canvas read with ``toDataURL`` is noised, so a page that compares the two
  roads reads that they differ on edge pixels, where a retail Firefox reads them equal. The retail reading is
  the leg with the noise declared off: our engine running Mozilla's code on both roads, the two equal. That leg is a control,
  not a measure on a retail or stock Firefox.
  stock-test: tests/test_reads_outside_rgba8_are_not_noised_e2e.py::test_a_webgpu_canvas_copied_to_a_buffer_differs_from_its_todataurl_only_in_the_noise_of_edge_pixels

Each test is red if what it declares changes: a float read that starts to depend on the noise seed, a copy that stops being exact, or a
difference between the two WebGPU roads that grows beyond the low bit of the edge pixels, reaches the copy, or disappears.

Run: pytest tests/test_reads_outside_rgba8_are_not_noised_e2e.py -m e2e -v
"""
from __future__ import annotations

import pytest

import _canvas_readers as cr
from _waits import wait_until

pytestmark = pytest.mark.e2e

PAGE_JS = r"""
function floatTarget() {
  const gl = document.createElement('canvas').getContext('webgl2', {antialias: false});
  if (!gl) throw new Error('no webgl2 context');
  if (!gl.getExtension('EXT_color_buffer_float')) throw new Error('no EXT_color_buffer_float');
  const target = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, target);
  gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA32F, W, H);
  gl.bindFramebuffer(gl.FRAMEBUFFER, gl.createFramebuffer());
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, target, 0);
  gl.viewport(0, 0, W, H);
  return gl;
}

function program(gl, vertex, fragment) {
  const pr = gl.createProgram();
  for (const [type, src] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    gl.attachShader(pr, s);
  }
  gl.linkProgram(pr);
  if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(pr));
  gl.useProgram(pr);
  return pr;
}

function readFloats(gl) {
  const out = new Float32Array(W * H * 4);
  gl.readPixels(0, 0, W, H, gl.RGBA, gl.FLOAT, out);
  return b64(new Uint8Array(out.buffer));
}

// the scene drawn into RGBA32F, and the same scene drawn on a canvas and read as RGBA8
function floatScene() {
  const gl = floatTarget();
  const pr = program(gl, 'attribute vec2 p; attribute vec3 c; varying vec3 v; void main(){v=c;gl_Position=vec4(p,0.,1.);}',
                     'precision highp float; varying vec3 v; void main(){gl_FragColor=vec4(v,1.);}');
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(starVertices()), gl.STATIC_DRAW);
  const pl = gl.getAttribLocation(pr, 'p'), cl = gl.getAttribLocation(pr, 'c');
  gl.enableVertexAttribArray(pl); gl.vertexAttribPointer(pl, 2, gl.FLOAT, false, 20, 0);
  gl.enableVertexAttribArray(cl); gl.vertexAttribPointer(cl, 3, gl.FLOAT, false, 20, 8);
  gl.clearColor(1, 1, 1, 1); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.drawArrays(gl.TRIANGLES, 0, 30);
  const rgba8 = document.createElement('canvas'); rgba8.width = W; rgba8.height = H;
  return {float: readFloats(gl), rgba8: b64(readGL(drawGL(rgba8)))};
}

// random floats uploaded to a texture, copied by a shader and read back
function floatCopy() {
  const gl = floatTarget();
  const data = new Float32Array(W * H * 4); let s = 1;
  for (let i = 0; i < data.length; i++) { s = (s * 1103515245 + 12345) & 0x7fffffff; data[i] = s / 0x7fffffff * 2000 - 1000; }
  const source = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, source);
  gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA32F, W, H);
  gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, W, H, gl.RGBA, gl.FLOAT, data);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
  program(gl, '#version 300 es\nvoid main(){gl_Position=vec4(vec2((gl_VertexID<<1)&2, gl_VertexID&2)*2.-1.,0.,1.);}',
          '#version 300 es\nprecision highp float; uniform highp sampler2D t; out vec4 o; void main(){o=texelFetch(t, ivec2(gl_FragCoord.xy), 0);}');
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  return {uploaded: b64(new Uint8Array(data.buffer)), read: readFloats(gl)};
}

const WGSL = `
struct VOut { @builtin(position) pos : vec4<f32>, @location(0) color : vec3<f32> };
@vertex fn vs(@location(0) p : vec2<f32>, @location(1) c : vec3<f32>) -> VOut {
  var o : VOut; o.pos = vec4<f32>(p, 0.0, 1.0); o.color = c; return o;
}
@fragment fn fs(@location(0) color : vec3<f32>) -> @location(0) vec4<f32> { return vec4<f32>(color, 1.0); }`;

// draws the scene into a WebGPU canvas, copies the canvas's texture in the same submit, then reads the canvas with toDataURL
async function gpuCopyAndURL() {
  const adapter = navigator.gpu && await navigator.gpu.requestAdapter();
  if (!adapter) throw new Error('no WebGPU adapter');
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
  const texture = context.getCurrentTexture();
  const copy = device.createBuffer({size: W * H * 4, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ});
  const encoder = device.createCommandEncoder();
  const pass = encoder.beginRenderPass({colorAttachments: [{
    view: texture.createView(), clearValue: {r: 1, g: 1, b: 1, a: 1}, loadOp: 'clear', storeOp: 'store'}]});
  pass.setPipeline(pipeline); pass.setVertexBuffer(0, vertices); pass.draw(30); pass.end();
  encoder.copyTextureToBuffer({texture}, {buffer: copy, bytesPerRow: W * 4}, [W, H]);
  device.queue.submit([encoder.finish()]);
  await copy.mapAsync(GPUMapMode.READ);
  const pixels = new Uint8Array(copy.getMappedRange()).slice();
  if (format.startsWith('bgra')) {
    for (let i = 0; i < pixels.length; i += 4) { const b = pixels[i]; pixels[i] = pixels[i + 2]; pixels[i + 2] = b; }
  }
  window.GPU_CANVAS = canvas;
  return {copy: b64(pixels)};
}
"""

HTML = cr.page_html(PAGE_JS)
MIDDLE_ALPHA = ((cr.SIZE // 2) * cr.SIZE + cr.SIZE // 2) * 4 + 3


def _inside_one_colour(image: bytes, pixel: int) -> bool:
    """True if the 3x3 neighbourhood of ``pixel`` holds one colour only."""
    y, x = divmod(pixel, cr.SIZE)
    around = {image[4 * (cr.SIZE * j + i):4 * (cr.SIZE * j + i) + 4]
              for j in range(max(y - 1, 0), min(y + 2, cr.SIZE)) for i in range(max(x - 1, 0), min(x + 2, cr.SIZE))}
    return len(around) == 1


@pytest.mark.timeout(300, method="thread")
def test_a_float_read_does_not_depend_on_the_noise_seed_and_a_copied_float_texture_comes_back_exact(firefox_binary):
    seen = {}
    for seed in (cr.HW_SEED, cr.HW_SEED + 1):
        with cr.launched(firefox_binary, HTML, hw_seed=seed) as page:
            seen[seed] = cr.run(page, "floatScene()")
            copied = cr.run(page, "floatCopy()")
            assert copied["read"] == copied["uploaded"], (
                "noise seed %d: a float texture copied by a shader does not read back bit for bit; a retail Firefox reads exactly what "
                "was uploaded" % seed)
    one, other = seen[cr.HW_SEED], seen[cr.HW_SEED + 1]
    assert one["rgba8"] != other["rgba8"], "the RGBA8 read of the scene is the same with two noise seeds: the noise is not on, nothing is compared"
    assert one["float"] == other["float"], (
        "the float read of the scene depends on the noise seed: readPixels of a format other than RGBA8 is declared not noised")


def _copy_and_url(firefox_binary, noised):
    """The copy of the WebGPU canvas's texture and the PNG of the canvas, the PNG read again until it holds the scene."""
    with cr.launched(firefox_binary, HTML, noised=noised) as page:
        copy = cr.rgba("copy", cr.run(page, "gpuCopyAndURL()")["copy"])
        seen = {}

        def holds_the_scene():
            url = page.evaluate("() => window.GPU_CANVAS.toDataURL('image/png').split(',')[1]")
            seen["url"] = cr.rgba("toDataURL.png", url)
            return seen["url"][MIDDLE_ALPHA] == 255

        assert wait_until(holds_the_scene, 120, lambda: page.wait_for_timeout(200)), "toDataURL never read the opaque scene of the WebGPU canvas"
        return copy, seen["url"]


@pytest.mark.timeout(300, method="thread")
def test_a_webgpu_canvas_copied_to_a_buffer_differs_from_its_todataurl_only_in_the_noise_of_edge_pixels(firefox_binary):
    copy_off, url_off = _copy_and_url(firefox_binary, False)
    assert copy_off == url_off, (
        "with the noise declared off, %d pixels of the texture copy differ from toDataURL: the two roads read one canvas"
        % cr.differing_pixels(copy_off, url_off))

    copy_on, url_on = _copy_and_url(firefox_binary, True)
    assert copy_on == copy_off, "%d pixels of the texture copy change with the noise: the copy is declared not noised" % cr.differing_pixels(
        copy_on, copy_off)
    differing = [i // 4 for i in range(0, len(url_on), 4) if url_on[i:i + 4] != copy_on[i:i + 4]]
    # stock-test: tests/test_reads_outside_rgba8_are_not_noised_e2e.py::test_a_webgpu_canvas_copied_to_a_buffer_differs_from_its_todataurl_only_in_the_noise_of_edge_pixels
    assert differing, "toDataURL reads the same pixels as the texture copy with the noise on: the declared difference is gone"
    beyond = cr.only_the_low_bit_of_rgb(url_on, copy_on)
    assert not beyond, "%d pixels differ by more than the low bit of R, G and B (first: %r)" % (len(beyond), beyond[:5])
    flat = [p for p in differing if _inside_one_colour(url_off, p)]
    assert not flat, "%d differing pixels are inside an area of one colour, not on an edge (first: %r)" % (len(flat), flat[:5])
