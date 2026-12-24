---
title: "The canvas and WebGL readback hash, explained"
description: "The canvas and WebGL signature a raw-value inspector shows is a hash of a pixel readback, not your GPU. What it measures, and what the seed changes in it."
parent: "Detectors, Explained"
grand_parent: "Guides"
nav_order: 6
---


# The canvas and WebGL readback hash, explained

The canvas and WebGL signature a raw-value inspector shows is a hash of the pixels a readback call
returns, not a fingerprint of your GPU. It sits at the very end of the render pipeline,
which is why editing a reported renderer string never moves it. In this package the
readback returns exactly what was drawn: the 2D canvas carries no noise, and the WebGL
drawing carries a sub-pixel variation from the seed, made in the shaders.

A raw-value inspector shows you a canvas "signature" and a WebGL "signature" and treats each as a
stable identifier for your machine (see [what each raw-value inspector panel tests](raw-value-inspector-explained.md)
for the wider tour). People read those short hex strings as a fingerprint
of the GPU, and then try to change the GPU to change them. That is the wrong layer. The
signature is a hash of one specific thing, and once you know which thing, the whole
surface reads differently.

This page is what the signature measures, where in the pipeline it is actually taken, what
the seed changes in it, and how to read it yourself.

## What a raw-value inspector calls a signature

The canvas test draws text and shapes into an off-screen canvas, then asks the page to
read the resulting pixels back out and hashes them. The WebGL test does the same with a
rendered 3D scene. In both cases the "signature" you see is the hash of the pixel bytes,
not of any property you can enumerate.

That distinction matters because the pixel bytes are the product of a long chain: the
font rasterizer, the anti-aliasing, the GPU, the driver, the compositor. Two machines that
report the same WebGL renderer string can still hash differently, because the string and
the pixels are decided by different code. The signature is downstream of everything, which
is exactly why detectors like it and exactly why it is hard to fake by editing properties.
[The renderer string and the pixels it implies are two separate surfaces](renderer-string-vs-render.md),
and a mismatch between them is its own tell.

## The readback is the only thing JavaScript can see

JavaScript never sees the render surface directly; the only bytes a page can obtain are the
ones a readback call hands back. The GPU draws into memory the page has no handle on. The
only way script gets any pixels at all is by calling a readback method -
[`getImageData`](https://developer.mozilla.org/en-US/docs/Web/API/CanvasRenderingContext2D/getImageData),
`toDataURL`, `toBlob` on the 2D side,
[`readPixels`](https://developer.mozilla.org/en-US/docs/Web/API/WebGLRenderingContext/readPixels)
on the WebGL side - and those methods are
the single point where the rendered pixels cross from the engine into script.

So the signature is a measurement of whatever those readback calls return, and that is what
the whole chain above drew.

## What this package does

No byte is changed at that point: every readback returns what the renderer drew. The
difference between identities is made earlier, and only in WebGL: the values a shader
interpolates move by less than a pixel, as a function of the position and a number derived
from the seed. The 2D canvas has no noise, and WebGPU has none either.

Two consequences follow directly:

- Read a canvas twice in one session and the hash is identical. A hash that changes between
  two reads is the cheapest tampering signal there is, and
  [per-call noise is exactly what a consistency probe is built to catch](canvas-fingerprint-noise.md).
- Every way of reading the same canvas gives the same bytes: drawing it into another canvas
  and reading that, capturing it as an image bitmap, reading it in a worker.

A flat reference block, a clear or a solid colour, reads exactly as drawn, because nothing
in it is interpolated.

## Across machines

This page does not claim that two different machines produce the same signature. The pixels
come from the machine that draws them: the GPU on Windows, the engine's own software GL on
Linux. On one machine, one seed draws the same bytes run after run. More on this in
[canvas and WebGL across operating systems](canvas-webgl-cross-platform-consistency.md).

## Reading a hash yourself

You do not need the detector's page to see this. Draw a canvas, read it back the way the
signature is computed, and print the hash. Do it twice in one session to confirm stability,
then relaunch with the same seed to confirm reproducibility.

```python
from invisible_playwright import InvisiblePlaywright

READBACK = """
() => {
  const c = document.createElement('canvas');
  c.width = 300; c.height = 60;
  const ctx = c.getContext('2d');
  ctx.textBaseline = 'alphabetic';
  ctx.font = '16px sans-serif';
  ctx.fillStyle = '#069';
  ctx.fillText('signature check', 4, 40);
  ctx.strokeStyle = 'rgba(120,0,90,0.7)';
  ctx.beginPath(); ctx.arc(240, 30, 20, 0, Math.PI * 2); ctx.stroke();
  // the readback: the one point JavaScript sees the render
  const bytes = ctx.getImageData(0, 0, c.width, c.height).data;
  let h = 0x811c9dc5;
  for (let i = 0; i < bytes.length; i++) {
    h ^= bytes[i];
    h = (h + ((h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24))) >>> 0;
  }
  return h.toString(16).padStart(8, '0');
}
"""

with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com")
    first = page.evaluate(READBACK)
    second = page.evaluate(READBACK)
    print("read 1:", first)
    print("read 2:", second)
    assert first == second, "canvas hash changed within a session - per-call noise"
```

Run the same script a second time with the same `seed=42` on the same machine and the
printed hash is the same again. This is a 2D canvas, so another seed with the same display
scale prints the same string; to see the seed at work, read a WebGL scene that interpolates
values, as in
[why a canvas fingerprint changes every run](canvas-fingerprint-changes-every-run.md).

Hash the bytes from `getImageData`, not the `toDataURL` string: as in a stock Firefox, the
PNG carries a chunk with a random key per session.

## Conclusion

The canvas and WebGL signatures a raw-value inspector shows are hashes of a readback. This
package does not touch the readback. The 2D canvas is what the CPU drew, with no noise; the
WebGL drawing carries the seed in its shaders, stable across reads and across runs of one
seed on one machine.

## Short answers to the questions that lead here

**What does the raw-value inspector canvas signature actually measure?** The hash of the
pixels a readback call returns, not any property of your GPU. It is downstream of the whole
render pipeline, which is why editing a renderer string does not move it.

**Why is my canvas hash different on my server than on my laptop?** Because a render
depends on the machine that draws it, and those differ.

**Should the canvas hash change on every page load?** No. A hash that changes between two
reads in one session is per-call noise, which is itself detectable.

**Is blocking canvas a good defence?** No. An empty or scrambled canvas is a loud signal.

**Do two seeds give two signatures?** For a WebGL scene with interpolated values, yes in
general. For a 2D canvas, no: it carries no noise.

**Does this touch the WebGL renderer string too?** That is a separate surface with its own
handling; see the note on [WebGL renderer strings](webgl-renderer-strings.md). The
signature is the pixels, the renderer string is a reported value, and both have to agree.

## Sources

- The canvas and WebGL pages of public raw-value inspectors, read for how the signature is
  computed: a hash over the bytes returned by a readback call.
- This package's tests, which check that a canvas reads as drawn and that the WebGL shaders
  carry the seed.

**See also:** [canvas and WebGL across operating systems](canvas-webgl-cross-platform-consistency.md),
[the cheapest tampering check there is](canvas-fingerprint-noise.md), and
[how to test whether your browser is detected](how-to-test-bot-detection.md).

---

*Written while maintaining [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level driven by stock Playwright.*
