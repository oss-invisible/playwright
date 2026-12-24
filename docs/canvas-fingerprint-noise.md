---
title: "Canvas fingerprint noise: why per-call randomising fails"
description: "Per-call canvas fingerprint noise fails a detector that reads twice and flags as masking on a second check. What a consistent canvas actually looks like."
parent: "Canvas, WebGL, Fonts and Audio"
grand_parent: "Guides"
nav_order: 1
---


# Canvas fingerprint noise: why per-call randomising fails

Per-call canvas fingerprint noise fails because a detector can read the same canvas
twice. Real hardware returns an identical result both times; per-call noise returns two
different ones, which flags the browser as tampering rather than merely unusual. The fix
is not more noise. This package changes no byte when a canvas is read; its only noise on
drawing is inside the WebGL shaders, fixed by the identity's seed.

The standard advice for canvas fingerprinting is to add a little noise to the pixels so
your hash is not stable. It is the most widely deployed anti-fingerprinting technique
there is, and against a detector that asks once it works.

Against a detector that asks twice it is the thing that gets you caught. This page is
the check that catches it, the second check almost nobody knows about, and what a
consistent alternative has to look like.

## The check that catches per-call noise

Render the same canvas twice in the same page with
[`toDataURL()`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLCanvasElement/toDataURL)
and compare.

```js
function hash() {
  const c = document.createElement('canvas');
  const ctx = c.getContext('2d');
  ctx.textBaseline = 'top';
  ctx.font = '14px Arial';
  ctx.fillText('abcdefghijklmnop', 2, 2);
  return c.toDataURL();
}
hash() === hash();   // real hardware: true.  Per-call noise: false.
```

On real hardware the answer is always identical, because drawing the same shapes with
the same rasteriser produces the same pixels. There is no source of variation.

A tool that adds `Math.random()` to the pixel values on every read produces two
different answers, and now the page knows something far more specific than your canvas
hash: it knows your canvas is being tampered with. An unusual hash makes you rare. A
hash that changes between two reads one millisecond apart makes you impossible.

This is four lines of JavaScript. Assume it is running.

## The second check, which is subtler

A detector draws a **small canvas filled with a handful of solid reference colours**,
then reads it back with
[`getImageData()`](https://developer.mozilla.org/en-US/docs/Web/API/CanvasRenderingContext2D/getImageData)
and checks those exact colour values came back unchanged. Not a hash, not a comparison
between two reads: an assertion that a flat red rectangle is still exactly that red.

The first check above is well known enough that better tools already seed their noise,
so two reads agree. This second shape is subtler, and it is worth understanding because
it caught us.

Real rendering does not change a solid fill. Any per-pixel noise does, even seeded
noise, even tiny noise. And a tool that fails this is not scored as "unusual", it is
scored as **masking detected**, which is a different and worse category.

The fix is a guard: before altering anything, count the distinct colours in the buffer.
If there are only a few, the render is a reference probe rather than a fingerprint, and
you leave it alone. Small buffers get the same treatment, for the same reason.

We shipped without that guard and learned it from a detector telling us so. The general
form is the same one that appears in audio and everywhere else:

> A detector does not have to recognise your noise. It only has to ask a question whose
> correct answer is already known, and check whether it still gets that answer.

## Additive noise versus substitution, and the cost nobody states

There are two ways to make a canvas read return something other than the truth.

| Approach | What it does | Same hash across machines? | Main cost |
|---|---|---|---|
| Additive noise | Perturbs each pixel slightly; the image still looks the same, the hash changes | No. The operating system's text stack still shows through the perturbation | The underlying platform signature leaks |
| Substitution | Replaces pixel values wholesale with seed-derived values | Yes. The hash is a pure function of the seed | Real canvas work (cropping, QR decoding, a video frame) gets the substituted values too |

**Additive.** Perturb each pixel slightly. The image still looks like the image, the
hash changes. This is what extensions do.

**Substitution.** Replace the pixel values wholesale with values derived from a seed.
The hash is then a pure function of the seed and nothing else, which means it is
identical on every machine running that identity, including a Linux server pretending
to be Windows.

Substitution is stronger for consistency in one respect: with additive noise the
underlying rendering still carries the signature of
[the operating system's text stack](bundled-fonts-cross-platform.md) under the perturbation, while a substituted value
carries none of it.

Now the cost, which is real and which most write-ups omit. A change applied at
readback does not know why the page is reading the canvas. It cannot distinguish a
fingerprinting probe from an application that is cropping a photo, decoding a QR code,
capturing a video frame or applying a filter. Those all read pixels through the same
API, and they all get the changed values.

## What this package does

It takes neither of the two routes. No byte changes at readback: `getImageData`,
`toDataURL`, `readPixels` and the rest return what the renderer drew. The 2D canvas has no
noise at all, and neither has WebGPU.

The only noise on drawing is inside the WebGL shaders: the values a shader interpolates
move by less than a pixel, as a function of the position and the identity's seed. So a
clear, a flat colour, a uniform or a texture copied one to one reads exactly, two reads of
the same scene agree, every way of reading the canvas gives the same bytes, and the same
seed draws the same scene again on the same machine.

## What a defensible canvas looks like

Working backwards from the checks above:

- **Stable within a session.** Two reads agree. Non-negotiable and trivially checked.
- **Stable across sessions of the same identity.** A hash that changes every launch
  describes a machine that changed its GPU overnight.
- **As different between identities as real PCs are.** Two PCs with the same hardware and
  display scale draw the same 2D text, and a value no real PC would have makes you stand
  out.
- **Solid fills come back solid.** Reference probes are untouched.
- **Consistent with the rest of the claim.** A canvas that says one platform under a
  user agent that says another is caught by comparison, not by rarity.

That list is short and every item is a thing a page can verify in a few lines. That is
the level the checks are actually at.

The same canvas element carries a second surface that doesn't involve reading a single
pixel: [`measureText()` and its ten-plus numeric fields](measuretext-textmetrics-fingerprinting.md),
which fail the same way for the same reason if the noise added to them accumulates
instead of staying bounded.

## Checking your own

```js
const a = hash(), b = hash();
console.log('stable within session:', a === b);

// solid-fill probe
const c = document.createElement('canvas'); c.width = 70; c.height = 5;
const ctx = c.getContext('2d');
ctx.fillStyle = '#ff0000'; ctx.fillRect(0, 0, 10, 5);
const px = ctx.getImageData(0, 0, 1, 1).data;
console.log('solid red survived:', px[0] === 255 && px[1] === 0 && px[2] === 0);
```

Then relaunch with the same identity and compare the pixel bytes from `getImageData`. The
`toDataURL` string differs from one launch to the next even in a stock Firefox, because
the PNG carries a chunk with a random key per session.

## Conclusion

Per-call noise fails the moment a page reads the same canvas twice, and seeded noise
that survives that check can still fail the second time a page draws a flat reference
colour and checks it came back unchanged. Both checks run in a handful of lines of
JavaScript, and both are already in use.

This package passes both by not touching the readback: the pixels a page reads are the
pixels that were drawn. A QR scanner or a photo crop reads real values, and the only
difference between identities on drawing is a sub-pixel one inside WebGL shaders.

## Short answers to the questions that lead here

**Does adding noise to canvas prevent fingerprinting?** It prevents a stable identifier
and it announces that something is modifying the canvas. Which of those matters depends
on whether anything is checking.

**Is Canvas Blocker style protection detectable?** The per-call randomisation kind is,
in four lines. That is a statement about the technique, not about any particular tool.

**Why does my canvas hash change on every page load?** Because something is randomising
per call or per session. No real machine does that; there is
[a dedicated page on why a canvas fingerprint changes every run](canvas-fingerprint-changes-every-run.md).

**Should the hash be unique to me?** It should be consistent for one identity. It does not
have to be unique: real PCs with the same hardware draw the same 2D canvas.
Unique-per-request is not privacy, it is a signature.

**Does `privacy.resistFingerprinting` solve this?** It alters canvas readings, and it
also makes you identifiable as someone running that mode. There is
[a longer page on that trade](resist-fingerprinting.md).

**Will noise break my application?** Noise applied at readback can, because it cannot tell
your QR decoder from a fingerprinting probe. This package applies none at readback.

## Sources

- [MDN: `HTMLCanvasElement.toDataURL()`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLCanvasElement/toDataURL)
  and [MDN: `CanvasRenderingContext2D.getImageData()`](https://developer.mozilla.org/en-US/docs/Web/API/CanvasRenderingContext2D/getImageData),
  retrieved 2026-08-28, the two readback APIs the checks on this page run directly against.
- The two protections named above: [Canvas Blocker - Fingerprint Protect](https://addons.mozilla.org/en-US/firefox/addon/canvas-blocker-no-fingerprint/),
  a Firefox extension whose modes include per-call random noise, and Mozilla's own
  [Resist Fingerprinting support page](https://support.mozilla.org/en-US/kb/resist-fingerprinting)
  for what `privacy.resistFingerprinting` changes on a canvas read, both retrieved 2026-08-29.
- This project's own testing notes: an earlier version shipped readback noise without the
  solid-fill guard and learned it from a detector.

**See also:** [AudioContext fingerprinting](audiocontext-fingerprinting.md), where the
same per-call mistake has the same consequence and where our own noise turned out to be
the thing being detected, [what sannysoft checks](sannysoft-explained.md), whose
canvas-in-iframe rows are a consistency test rather than a fingerprint test, and
[how a raw-value inspector reports the canvas and WebGL hash](canvas-webgl-readback-hash-explained.md).

---

*From the notes of [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level. We once shipped readback noise; the package no longer
changes any byte at readback.*
