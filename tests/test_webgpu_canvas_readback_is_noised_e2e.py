"""A WebGPU canvas reads back as it was drawn, the same by every road (e2e, every OS).

The engine puts no noise on WebGPU and changes no byte when a page reads a canvas (decision of the 78: the readback projection is removed, the
noise is in the WebGL shaders only). Retail Firefox reads a WebGPU canvas as drawn, so the reference here is what ``copyTextureToBuffer`` gives
of the frame, taken in the submit that draws it, and ``toDataURL``, ``toBlob``, ``drawImage`` and ``createImageBitmap`` of the canvas give those bytes.

The page draws the scene of ``tests/_canvas_readers.py`` (ten triangles with random vertex colours over a white clear) with a render pipeline of
WGSL into a canvas configured ``opaque``, with the engine on and a noise seed declared.

NO SKIP: the core declares a GPU, so ``navigator.gpu.requestAdapter()`` answers an adapter on every runner. A page that gets ``null`` is a result
of this test (the declaration did not reach WebGPU, or the runner has no way to give one), not a reason to leave it unrun.

The frame of a WebGPU canvas reaches the readers after the submit, in the page's own time: the test reads again, with a deadline, until every
road holds the opaque scene (the middle pixel has alpha 255; a canvas not yet presented reads transparent).

Run: pytest tests/test_webgpu_canvas_readback_is_noised_e2e.py -m e2e -v
"""
from __future__ import annotations

import pytest

import _canvas_readers as cr
from _waits import wait_until

pytestmark = pytest.mark.e2e

PAGE_JS = r"""
const WGSL = `
struct VOut { @builtin(position) pos : vec4<f32>, @location(0) color : vec3<f32> };
@vertex fn vs(@location(0) p : vec2<f32>, @location(1) c : vec3<f32>) -> VOut {
  var o : VOut; o.pos = vec4<f32>(p, 0.0, 1.0); o.color = c; return o;
}
@fragment fn fs(@location(0) color : vec3<f32>) -> @location(0) vec4<f32> { return vec4<f32>(color, 1.0); }`;

async function gpuStart() {
  if (!navigator.gpu) return {state: 'navigator.gpu is missing'};
  const adapter = await navigator.gpu.requestAdapter();
  if (!adapter) return {state: 'requestAdapter() answered null'};
  const device = await adapter.requestDevice();
  const canvas = document.createElement('canvas'); canvas.width = W; canvas.height = H;
  document.body.appendChild(canvas);
  const context = canvas.getContext('webgpu');
  if (!context) return {state: 'getContext("webgpu") answered null'};
  const format = navigator.gpu.getPreferredCanvasFormat();
  context.configure({device, format, alphaMode: 'opaque',
    usage: GPUTextureUsage.RENDER_ATTACHMENT | GPUTextureUsage.COPY_SRC});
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
  const encoder = device.createCommandEncoder();
  const texture = context.getCurrentTexture();
  const pass = encoder.beginRenderPass({colorAttachments: [{
    view: texture.createView(), clearValue: {r: 1, g: 1, b: 1, a: 1}, loadOp: 'clear', storeOp: 'store'}]});
  pass.setPipeline(pipeline); pass.setVertexBuffer(0, vertices); pass.draw(30); pass.end();
  // W * 4 is a multiple of 256, so the rows of the buffer are packed
  const copy = device.createBuffer({size: W * H * 4, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ});
  encoder.copyTextureToBuffer({texture}, {buffer: copy, bytesPerRow: W * 4}, [W, H]);
  device.queue.submit([encoder.finish()]);
  await copy.mapAsync(GPUMapMode.READ);
  const drawn = new Uint8Array(copy.getMappedRange()).slice();
  copy.unmap();
  if (format === 'bgra8unorm') for (let i = 0; i < drawn.length; i += 4) { const b = drawn[i]; drawn[i] = drawn[i + 2]; drawn[i + 2] = b; }
  window.GPU_DRAWN = drawn;
  window.GPU_CANVAS = canvas;
  return {state: 'drawn', format};
}

async function gpuRead() {
  return readersOf(window.GPU_CANVAS, () => window.GPU_DRAWN, makeElement, false);
}
"""

HTML = cr.page_html(PAGE_JS)
MIDDLE_ALPHA = ((cr.SIZE // 2) * cr.SIZE + cr.SIZE // 2) * 4 + 3


@pytest.mark.timeout(300, method="thread")
def test_a_webgpu_canvas_reads_as_drawn_through_every_road(firefox_binary):
    with cr.launched(firefox_binary, HTML) as page:
        started = cr.run(page, "gpuStart()")
        assert started["state"] == "drawn", (
            "the page could not draw with WebGPU: %s. The core declares a GPU, so requestAdapter() must answer one on every runner" % started["state"])
        seen = {}

        def holds_the_scene():
            seen.clear()
            seen.update(cr.decode(page.evaluate("() => gpuRead()")))
            return all(pixels[MIDDLE_ALPHA] == 255 for pixels in seen.values())

        assert wait_until(holds_the_scene, 120, lambda: page.wait_for_timeout(200)), (
            "the WebGPU canvas never read as the opaque scene it was drawn with: the middle pixel's alpha is %r"
            % {name: pixels[MIDDLE_ALPHA] for name, pixels in seen.items()})

    assert {"direct", "drawImage", "createImageBitmap", "toDataURL.png", "toBlob.png"} <= set(seen), sorted(seen)
    assert cr.distinct_colours(seen["direct"]) > 10, "the copy of the frame holds no scene"
    cr.assert_agree("WebGPU canvas", seen, "direct")
