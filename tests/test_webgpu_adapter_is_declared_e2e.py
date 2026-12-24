"""The WebGPU adapter a page sees is the one the core declares, never the host's (firefox-68, Linux and Windows).

Hooks of `fingerprint/webgpu/adapter-declaration` (`dom/webgpu/Adapter.cpp`, `Instance.cpp`, `StealthWebGPUDeclaration.cpp`, `WebGPUParent.cpp`): while the
engine is active (`zoom.stealth.fpp.hw_seed` > 0) the features, the limits and `isFallbackAdapter` of `navigator.gpu.requestAdapter()` come from the
prefs `zoom.stealth.webgpu.features`, `zoom.stealth.webgpu.limits` and `zoom.stealth.webgpu.adapter` (the core declares 12 features and 35 limits of
retail Firefox's Direct3D 12 backend for every persona, and the engine adds `core-features-and-limits` itself); `isFallbackAdapter` is true only for an
adapter asked for with `forceFallbackAdapter`; `RequestDevice` is clamped to the real adapter, so a page that asks for the declared maxima gets a device;
and a declared GPU without Direct3D 12 (`zoom.stealth.webgpu.adapter` = `none`) makes `requestAdapter()` resolve null. A page reads all of it with no
permission (a secure context: the page is served from 127.0.0.1). The adapter of the host is a Vulkan driver on Linux (our own, bundled) and WARP or a
GPU on Windows, and its features and limits differ from retail's.

Nothing is skipped: a runner with no adapter is a red test (the engine must give one: the bundled Vulkan on Linux, WARP on Windows).

Negative controls: in the first test the same read with the engine off (`hw_seed` 0) does not give the declared adapter (the host's, or null); in the second
the same call with the declared adapter `d3d12` gives an adapter where `none` gives null (the pref is what decides), and an unknown `featureLevel` gives
null on both.
"""
from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.e2e

HW_SEED = "zoom.stealth.fpp.hw_seed"
ADAPTER = "zoom.stealth.webgpu.adapter"
PAGE = "/from-network"

#: The adapter as a page reads it: its features, its limits, `info.isFallbackAdapter`, whether a device at the declared maxima resolves, and the adapter
#: asked for with `forceFallbackAdapter`. null when the page gets no adapter.
READ_ADAPTER = """async () => {
  if (!navigator.gpu) return {gpu: false};
  const describe = async (adapter) => {
    if (!adapter) return null;
    const limits = {};
    for (const name in adapter.limits) limits[name] = adapter.limits[name];
    return {features: [...adapter.features], limits, fallback: adapter.info.isFallbackAdapter};
  };
  const adapter = await navigator.gpu.requestAdapter();
  const out = {gpu: true, adapter: await describe(adapter)};
  if (adapter) {
    const maxima = ['maxBufferSize', 'maxStorageBufferBindingSize', 'maxTextureDimension2D', 'maxBindGroups',
                    'maxComputeWorkgroupStorageSize'];
    const required = {};
    for (const name of maxima) required[name] = adapter.limits[name];
    try {
      const device = await adapter.requestDevice({requiredLimits: required});
      const got = {};
      for (const name of maxima) got[name] = device.limits[name];
      out.device = {asked: required, got};
    } catch (e) {
      out.device = {error: String(e)};
    }
  }
  out.forced = await describe(await navigator.gpu.requestAdapter({forceFallbackAdapter: true}));
  return out;
}"""

READ_NO_ADAPTER = """async () => {
  if (!navigator.gpu) return {gpu: false};
  const answer = async (options) => (await navigator.gpu.requestAdapter(options)) === null ? null : 'adapter';
  return {
    gpu: true,
    plain: await answer(),
    unknown_level: await answer({featureLevel: 'no-such-level'}),
    xr: await answer({xrCompatible: true}),
  };
}"""


#: A device at the declared maxBindingsPerBindGroup (u32::MAX, as retail on Direct3D 12) binds a buffer at the highest index there is and writes it.
HIGHEST_BINDING = """async () => {
  const adapter = await navigator.gpu.requestAdapter();
  const limit = adapter.limits.maxBindingsPerBindGroup;
  const device = await adapter.requestDevice({requiredLimits: {maxBindingsPerBindGroup: limit}});
  const at = limit - 1;
  device.pushErrorScope('validation');
  const module = device.createShaderModule({code:
      `@group(0) @binding(${at}) var<storage, read_write> o: u32; @compute @workgroup_size(1) fn main() { o = 7u; }`});
  const layout = device.createBindGroupLayout({entries: [{binding: at, visibility: GPUShaderStage.COMPUTE, buffer: {type: 'storage'}}]});
  const pipeline = device.createComputePipeline({
      layout: device.createPipelineLayout({bindGroupLayouts: [layout]}), compute: {module, entryPoint: 'main'}});
  const written = device.createBuffer({size: 4, usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC});
  const mapped = device.createBuffer({size: 4, usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST});
  const group = device.createBindGroup({layout, entries: [{binding: at, resource: {buffer: written}}]});
  const encoder = device.createCommandEncoder();
  const pass = encoder.beginComputePass();
  pass.setPipeline(pipeline);
  pass.setBindGroup(0, group);
  pass.dispatchWorkgroups(1);
  pass.end();
  encoder.copyBufferToBuffer(written, 0, mapped, 0, 4);
  device.queue.submit([encoder.finish()]);
  const error = await device.popErrorScope();
  if (error) return {limit, error: error.message};
  await mapped.mapAsync(GPUMapMode.READ);
  return {limit, value: new Uint32Array(mapped.getMappedRange())[0]};
}"""


def read(binary, url, expression, extra_prefs=None):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=binary, headless=True, humanize=False, locale="en-US",
                             timezone="America/New_York", extra_prefs=extra_prefs) as browser:
        page = browser.new_page()
        page.goto(url, timeout=60_000)
        # The expression runs in the PAGE's realm, as a script of the page would: `page.evaluate` runs in the caller's world, where Firefox
        # cannot wrap the iterator of `adapter.features` (a set-like): "Xray wrapping of iterators not supported". The answer is written as
        # JSON into the DOM and the test waits on that condition.
        page.add_script_tag(content=(
            "(async () => { let out; try { out = await (%s)(); } catch (e) { out = {scriptError: String(e)}; }"
            " document.documentElement.setAttribute('data-read', JSON.stringify(out)); })();" % expression))
        page.wait_for_function("() => document.documentElement.hasAttribute('data-read')", timeout=60_000)
        answer = json.loads(page.evaluate("() => document.documentElement.getAttribute('data-read')"))
        assert not (isinstance(answer, dict) and "scriptError" in answer), answer
        return answer


#: The order a page lists `adapter.features` in is the order of insertion into the setlike, and Firefox's constructor inserts one feature per bit
#: of the adapter's word, from the lowest (`dom/webgpu/Adapter.cpp`, FEATURE_BY_BIT), then `core-features-and-limits`. The number here is the shift
#: of `WEBGPU_FEATURE_*` in `third_party/rust/wgpu-types/src/features.rs`, for the features the core declares; a new one is a KeyError until added.
WGPU_BIT = {
    "depth-clip-control": 0,
    "depth32float-stencil8": 1,
    "texture-compression-bc": 2,
    "texture-compression-bc-sliced-3d": 3,
    "timestamp-query": 7,
    "indirect-first-instance": 8,
    "shader-f16": 9,
    "rg11b10ufloat-renderable": 10,
    "bgra8unorm-storage": 11,
    "float32-filterable": 12,
    "float32-blendable": 13,
    "dual-source-blending": 14,
}


def declared():
    """What the core declares, read from the core (the one place that holds it), its features in the order a page lists them."""
    from invisible_core.prefs.media import _WIN_WEBGPU_FEATURES, _WIN_WEBGPU_LIMITS

    features = sorted(_WIN_WEBGPU_FEATURES.split(chr(10)), key=WGPU_BIT.__getitem__) + ["core-features-and-limits"]
    limits = {name: int(value) for name, value in (line.split("=") for line in _WIN_WEBGPU_LIMITS.split(chr(10)))}
    return features, limits


def test_the_page_sees_the_declared_adapter_e2e(firefox_binary, fixture_server):
    url = fixture_server + PAGE
    features, limits = declared()
    assert len(limits) == 35, len(limits)

    on = read(firefox_binary, url, READ_ADAPTER)
    assert on["gpu"] is True, "navigator.gpu is missing: %r" % (on,)
    adapter = on["adapter"]
    assert adapter is not None, "requestAdapter() gave no adapter with the engine on: the engine must give one on every runner"
    assert adapter["features"] == features, adapter["features"]
    differing = {k: (adapter["limits"].get(k), limits.get(k)) for k in set(limits) | set(adapter["limits"])
                 if adapter["limits"].get(k) != limits.get(k)}
    assert adapter["limits"] == limits, differing
    assert adapter["fallback"] is False
    # RequestDevice at the declared maxima resolves, and the device holds what was asked.
    assert on["device"].get("error") is None and on["device"]["asked"] == on["device"]["got"], on["device"]
    # An adapter asked for with forceFallbackAdapter is the fallback one, with the same declared features and limits.
    forced = on["forced"]
    assert forced is not None, "requestAdapter({forceFallbackAdapter: true}) gave no adapter"
    assert forced["fallback"] is True
    assert forced["features"] == features and forced["limits"] == limits

    # Control: with the engine off the page does not read the declaration (the host's adapter, or none).
    off = read(firefox_binary, url, READ_ADAPTER, extra_prefs={HW_SEED: 0})
    assert off["gpu"] is True, off
    # Compared without the order of the features, so that the order alone does not make the two differ.
    unordered = lambda a: a and dict(a, features=sorted(a["features"]))  # noqa: E731
    assert unordered(off["adapter"]) != unordered(adapter), "the engine off answered the declared adapter: %r" % (off["adapter"],)


def test_a_declared_limit_above_the_real_one_still_gives_a_device_e2e(firefox_binary, fixture_server):
    """The page may ask for a declared maximum the machine does not have: the engine asks the real adapter for no more than it has, so the
    device is given. 65536 is above the 2D texture of every adapter a runner has, so without that clamp `requestDevice` rejects. The device
    then answers in `device.limits` the value the page asked for, as on a machine that has it, never the smaller one of the real adapter."""
    from invisible_core.prefs.media import _WIN_WEBGPU_LIMITS

    name, over = "maxTextureDimension2D", 65536
    lines = [("%s=%d" % (name, over)) if line.split("=")[0] == name else line for line in _WIN_WEBGPU_LIMITS.split(chr(10))]
    got = read(firefox_binary, fixture_server + PAGE, """async () => {
      const adapter = await navigator.gpu.requestAdapter();
      const out = {declared: adapter.limits.%s};
      try {
        const device = await adapter.requestDevice({requiredLimits: {%s: adapter.limits.%s}});
        out.device = true;
        out.limit = device.limits.%s;
      } catch (e) {
        out.device = String(e);
      }
      return out;
    }""" % (name, name, name, name), extra_prefs={"zoom.stealth.webgpu.limits": chr(10).join(lines)})
    assert got == {"declared": over, "device": True, "limit": over}, got


def test_a_gpu_without_d3d12_has_no_adapter_e2e(firefox_binary, fixture_server):
    url = fixture_server + PAGE
    none = read(firefox_binary, url, READ_NO_ADAPTER, extra_prefs={ADAPTER: "none"})
    assert none["gpu"] is True, none
    # A declared GPU without Direct3D 12: requestAdapter resolves null, with or without options.
    assert none["plain"] is None and none["xr"] is None and none["unknown_level"] is None, none

    # Control: the same call with the declared adapter `d3d12` answers an adapter (also with xrCompatible, which warns and goes on), and an
    # unknown featureLevel answers null as it does for stock.
    d3d12 = read(firefox_binary, url, READ_NO_ADAPTER, extra_prefs={ADAPTER: "d3d12"})
    assert d3d12["plain"] == "adapter", d3d12
    assert d3d12["xr"] == "adapter", d3d12
    assert d3d12["unknown_level"] is None, d3d12
    assert d3d12["plain"] != none["plain"]


def test_the_highest_binding_of_the_declared_limit_works_e2e(firefox_binary, fixture_server):
    """Red before the engine's Vulkan driver stopped bounding it: Linux refused a binding above about 2^20."""
    got = read(firefox_binary, fixture_server + PAGE, HIGHEST_BINDING)
    assert got == {"limit": 4294967295, "value": 7}, got
