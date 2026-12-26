"""`GPUDevice.prototype.importExternalTexture` exists on every operating system (firefox-68, Linux and Windows).

Hooks of `fingerprint/webgpu/adapter-declaration` (`modules/libpref/init/StaticPrefList.yaml`: `dom.webgpu.external-texture.enabled` is true on every OS;
`gfx/thebes/gfxPlatform.cpp`: the force-disable for a system that is not Windows or macOS is off) and of `fingerprint/webgpu/external-texture-vulkan` (the
Vulkan backend has external textures, so the API is real on Linux): upstream Firefox has the interface on Windows and macOS only, so a page could tell
a Linux engine from a Windows one by `typeof GPUDevice.prototype.importExternalTexture`. The method is `[Func=ExternalTexturePrefEnabled]`: present
when the pref (read once, at start) is true. A page reads it with no permission.

Negative control: the same read with the pref `dom.webgpu.external-texture.enabled` false (the stock value on Linux) has no such method.

The method being there is not the method working: the second test imports a VideoFrame of two known colours, samples it in a compute shader and reads
the colours back, on every operating system.
"""
from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.e2e

PREF = "dom.webgpu.external-texture.enabled"
PAGE = "/from-network"

READ = """() => ({
  interface: typeof GPUDevice,
  method: typeof GPUDevice === 'undefined' ? 'no GPUDevice' : typeof GPUDevice.prototype.importExternalTexture,
})"""


def read(binary, url, extra_prefs=None):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=binary, headless=True, humanize=False, locale="en-US",
                             timezone="America/New_York", extra_prefs=extra_prefs) as browser:
        page = browser.new_page()
        page.goto(url, timeout=60_000)
        return page.evaluate(READ)


def test_importexternaltexture_exists_on_every_os_e2e(firefox_binary, fixture_server):
    url = fixture_server + PAGE
    on = read(firefox_binary, url)
    assert on["interface"] == "function", on
    assert on["method"] == "function", on

    # Control: the pref false takes the method away, so the read above depends on the declaration and not on the page.
    off = read(firefox_binary, url, extra_prefs={PREF: False})
    assert off["interface"] == "function", off
    assert off["method"] == "undefined", off
    assert off["method"] != on["method"]


#: A 4x2 RGBA frame, red on the left and green on the right, imported as an external texture, sampled at one texel of each half by a compute shader
#: and copied out of its storage buffer.
SAMPLE = """async () => {
  const adapter = await navigator.gpu.requestAdapter();
  const device = await adapter.requestDevice();
  const red = [255, 0, 0, 255], green = [0, 255, 0, 255];
  const row = [...red, ...red, ...green, ...green];
  const frame = new VideoFrame(new Uint8Array([...row, ...row]),
                               {format: 'RGBA', codedWidth: 4, codedHeight: 2, timestamp: 0});
  device.pushErrorScope('validation');
  const module = device.createShaderModule({code: `
    @group(0) @binding(0) var frame: texture_external;
    @group(0) @binding(1) var smp: sampler;
    @group(0) @binding(2) var<storage, read_write> out: array<vec4f, 2>;
    @compute @workgroup_size(1) fn main() {
      out[0] = textureSampleBaseClampToEdge(frame, smp, vec2f(0.125, 0.25));
      out[1] = textureSampleBaseClampToEdge(frame, smp, vec2f(0.875, 0.75));
    }`});
  const pipeline = device.createComputePipeline({layout: 'auto', compute: {module, entryPoint: 'main'}});
  const storage = device.createBuffer({size: 32, usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC});
  const mapped = device.createBuffer({size: 32, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ});
  const group = device.createBindGroup({layout: pipeline.getBindGroupLayout(0), entries: [
    {binding: 0, resource: device.importExternalTexture({source: frame})},
    {binding: 1, resource: device.createSampler()},
    {binding: 2, resource: {buffer: storage}},
  ]});
  const encoder = device.createCommandEncoder();
  const pass = encoder.beginComputePass();
  pass.setPipeline(pipeline);
  pass.setBindGroup(0, group);
  pass.dispatchWorkgroups(1);
  pass.end();
  encoder.copyBufferToBuffer(storage, 0, mapped, 0, 32);
  device.queue.submit([encoder.finish()]);
  const error = await device.popErrorScope();
  await mapped.mapAsync(GPUMapMode.READ);
  const pixels = [...new Float32Array(mapped.getMappedRange())];
  frame.close();
  return {error: error && error.message, pixels};
}"""


def test_an_imported_video_frame_is_sampled_with_its_colours_on_every_os_e2e(firefox_binary, fixture_server):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False, locale="en-US",
                             timezone="America/New_York") as browser:
        page = browser.new_page()
        page.goto(fixture_server + PAGE, timeout=60_000)
        # In the page's realm, as a script of the page would run it.
        page.add_script_tag(content=(
            "(async () => { let out; try { out = await (%s)(); } catch (e) { out = {scriptError: String(e)}; }"
            " document.documentElement.setAttribute('data-read', JSON.stringify(out)); })();" % SAMPLE))
        page.wait_for_function("() => document.documentElement.hasAttribute('data-read')", timeout=60_000)
        answer = json.loads(page.evaluate("() => document.documentElement.getAttribute('data-read')"))

    assert "scriptError" not in answer, answer
    assert answer["error"] is None, answer
    # Red then green, within the rounding of the colour conversion.
    expected = [1.0, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0]
    assert answer["pixels"] == pytest.approx(expected, abs=0.02), answer
