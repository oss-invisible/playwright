---
title: "Canvas and WebGL fingerprints across OSes"
description: "Canvas and WebGL fingerprints across Windows and Linux: 2D canvas is drawn on the CPU with no noise, and the only noise is computed in the WebGL shaders from the seed."
parent: "Canvas, WebGL, Fonts and Audio"
grand_parent: "Guides"
nav_order: 9
---


# Canvas and WebGL fingerprints across OSes

2D canvas is drawn on the CPU, so it does not depend on the GPU, and it has no noise. WebGL
is drawn by the GPU on Windows and by the engine's own software GL on Linux. The only noise
is computed inside the WebGL shaders from the seed, and no byte changes when a page reads a
canvas back. Text and GPU raster can differ between two machines, and the PNG container is
left as a stock Firefox writes it.

[Why headless browsers render different fonts](headless-fonts-differ.md) and
[how to make Linux and macOS report real Windows fonts](bundled-fonts-cross-platform.md)
cover the same kind of problem for text.

## Where the noise is

The WebGL shaders' interpolated values move by less than a pixel, as a function of the
position and a number derived from the seed. Everything that does not come from
interpolation reads exactly: a clear, a uniform, a flat varying, a framebuffer copy, a
texture sampled one to one. A pixel moves by at most one level.

Because the change is made when the scene is drawn, every way of reading the canvas gives
the same bytes: `toDataURL`, `toBlob`, `getImageData` after `drawImage`, `readPixels`,
`createImageBitmap`, an `OffscreenCanvas`, in the page or in a worker. There is no list of
readback calls to keep complete.

The 2D canvas and WebGPU have no noise.

## Why not noise or substitution at readback

[Adding noise per call fails a very cheap check](canvas-fingerprint-noise.md): read the
canvas twice in the same page and compare. Replacing the pixels at readback keeps two reads
equal, but it also changes what a QR decoder or an image editor reads, and a page that
knows what it drew can see that the bytes are not what it drew. Drawing the variation
inside the renderer avoids both.

## What is claimed, and what is not

On one machine, the same seed draws the same bytes, run after run, and two reads agree.
Two seeds differ in the WebGL drawing and not in the 2D canvas.

What is not claimed: that the bytes match between a Windows and a Linux host, or between
two different machines. GPU raster can differ between drivers, and whether two profiles
with the same font can be linked by the way they rasterise has not been measured.

## Conclusion

The 2D canvas is drawn on the CPU and carries no noise. The WebGL drawing carries a
sub-pixel variation from the seed, made in the shaders, so every readback agrees with every
other. That gives one identity a stable drawing on one machine; it does not make two
different machines draw the same bytes.

## Short answers to the questions that lead here

**Can canvas and WebGL fingerprints be made the same across operating systems?** This
package does not claim that the bytes match between two different machines. The WebGL
noise comes from the seed, the pixels underneath come from the machine.

**Why not substitute the pixels at readback?** A page that knows what it drew would see
different bytes, and real uses of canvas would read wrong values.

**Won't this break real uses of canvas, like image editing or QR decoding?** No byte
changes when a canvas is read.

## Sources

- [MDN: `HTMLCanvasElement.toDataURL()`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLCanvasElement/toDataURL),
  [MDN: `HTMLCanvasElement.toBlob()`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLCanvasElement/toBlob),
  [MDN: `CanvasRenderingContext2D.getImageData()`](https://developer.mozilla.org/en-US/docs/Web/API/CanvasRenderingContext2D/getImageData),
  [MDN: `WebGLRenderingContext.readPixels()`](https://developer.mozilla.org/en-US/docs/Web/API/WebGLRenderingContext/readPixels),
  [MDN: `OffscreenCanvas`](https://developer.mozilla.org/en-US/docs/Web/API/OffscreenCanvas), and
  [MDN: `createImageBitmap()`](https://developer.mozilla.org/en-US/docs/Web/API/Window/createImageBitmap),
  retrieved 2026-08-28, the readback calls named above.
- This package's tests, which check that the 2D canvas reads as drawn, that every way of
  reading a WebGL canvas gives the same bytes, and that the shaders carry the seed.

**See also:** [canvas fingerprint noise](canvas-fingerprint-noise.md), for why
per-call randomisation specifically fails; [how to make Linux and macOS report real
Windows fonts](bundled-fonts-cross-platform.md), for the same problem on
fonts; [WebGL renderer strings](webgl-renderer-strings.md), for the adjacent
surface of what the GPU claims to be rather than what it draws; and
[how the raw-value inspector canvas and WebGL hash is computed](canvas-webgl-readback-hash-explained.md),
for what that hash actually measures.

---

*From the notes of [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level. The same-seed check here once passed while the
render was actually broken: a Linux canvas with text came back holding 11994 distinct
colours where Windows gave 16, and identical bytes for two different strings.*
