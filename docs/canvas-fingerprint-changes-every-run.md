---
title: "Canvas fingerprint changes every run: use a seed"
description: "The WebGL hash and parts of the device change every Playwright run because each session draws a fresh identity. Pass a fixed seed to make readbacks byte-identical."
parent: "Testing and Troubleshooting"
grand_parent: "Guides"
nav_order: 6
---


# Canvas fingerprint changes every run: use a seed

A fingerprint that changes on every Playwright run is usually not a leak or a bug. Without
a seed, each session is handed a fresh, self-consistent device, so the GPU, the screen and
the WebGL drawing can differ from one launch to the next. Pass a fixed seed and the device
stays the same. The 2D canvas and the offline audio render do not depend on the seed.

You open a fingerprinting page twice from the same automation, and the fingerprint is
different each time. Nothing in your code changed between the two runs, and yet the machine
looks like a different machine. It is a fresh identity being drawn for each session,
exactly as designed, and the fix is one argument.

## What "changes every run" actually means

Canvas, WebGL and audio are the three surfaces that read back a rendered value: you
draw something, then read the pixels or the samples out and hash them. On a real
machine that hash is stable, because the same GPU, the same font stack and the same
audio pipeline draw the same thing every time.

In this browser nothing is rewritten when you read it back. Only the WebGL drawing carries
the seed: the values the shaders interpolate move by less than a pixel, according to a
number derived from the session seed. The 2D canvas and the offline audio render carry
none: two seeds read the same pixel bytes on the same machine at the same display scale,
and the same audio samples.

So when you launch without passing a seed, each session gets a new device, and what
depends on the device moves with it. That is not the spoof failing. That is the spoof
drawing a new device for you. The trouble is that a device which looks brand new on every
visit is its own signal, and it is usually not the signal you want.

## Why a per-run identity reads as a rotating device

A stable fingerprint is not automatically a suspicious one. What draws attention is a
fingerprint that behaves in a way real hardware cannot.

Real hardware does not change its WebGL hash between two visits. If a site, or a
linkability service like [FingerprintJS, which hands you a visitor ID](fingerprintjs-visitor-id.md),
sees the same cookie or the same login return with a different WebGL hash, a
different WebGL renderer and a different screen every time, that is a machine
that is repainting itself. Very few legitimate users look like that, and a scorer that
watches for churn will notice.

So the per-session default is the right behaviour for one job and the wrong one for
another:

- **You want a fresh identity per session.** Many short, unrelated visits, nothing
  that should be linked, no returning account. Launch with no seed and take a new
  device each time. This is the default for a reason.
- **You want the same identity every session.** A returning account, a persisted
  profile, or simply a bug you are trying to reproduce. Here a rotating device is a
  liability, and you pin it with a seed.

The mistake is not the rotation. The mistake is leaving it on when the situation calls
for a stable machine.

## Pin the seed and the device stops moving

Pass a seed explicitly and every field it implies comes back identical: the GPU
string, the WebGL drawing, the audio device, the fonts, the screen.
The browser object you get back is a real Playwright
[`Browser`](https://playwright.dev/python/docs/api/class-browser), so the rest of your
code does not change.

```python
from invisible_playwright import InvisiblePlaywright

# Same seed -> same device and same WebGL pixels, every run on this machine.
with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com")
    # read your fingerprint page here
```

Change the number and you get a different, equally self-consistent machine:

```python
# A different but still internally coherent device.
with InvisiblePlaywright(seed=1001) as browser:
    ...
```

The async surface is the same, one keyword apart:

```python
from invisible_playwright.async_api import InvisiblePlaywright

async with InvisiblePlaywright(seed=42) as browser:
    page = await browser.new_page()
    await page.goto("https://example.com")
```

If you launched without a seed and now want to keep the identity you happened to get,
you do not have to guess it. Every session records the seed it was generated from, so
log it once and you can replay that exact machine later:

```python
sf = InvisiblePlaywright()          # no seed -> a fresh one is drawn
with sf as browser:
    print("seed =", sf.seed)        # write this down to reproduce this device
    page = browser.new_page()
    page.goto("https://example.com")
```

## Prove it: read the pixels twice

Do not take the determinism on faith. The earlier troubleshooting pages say to
[assert the presence of the right value rather than the absence of a wrong
one](how-to-test-bot-detection.md), and this is a case where you can measure the right
value directly.

**Hash the pixels from `getImageData()`, not the string from `toDataURL()`.** As in the
Firefox you install, the PNG that `toDataURL()` writes carries an extra chunk whose key is
random for each session, so the encoded string changes between two launches while the
pixels stay the same.

**And check a value that varies freely to see whether a new identity was drawn**, like the
screen or the core count. Two unseeded runs agreeing on a 2D canvas hash is expected, not
evidence that your seed took effect.

The script below draws a 2D text canvas, which no seed changes, and a WebGL triangle with a
colour at each corner, which carries the seed. It pins the display scale, because the scale
is part of the device and changes how text is drawn.

```python
import hashlib
from invisible_playwright import InvisiblePlaywright

DRAW = """() => {
  const c = document.createElement('canvas');
  c.width = 300; c.height = 150;
  const ctx = c.getContext('2d');
  ctx.textBaseline = 'top';
  ctx.font = '16px sans-serif';
  ctx.fillStyle = '#069';
  ctx.fillText('fingerprint probe 12345', 10, 10);
  const text = Array.from(ctx.getImageData(0, 0, c.width, c.height).data);

  const g = document.createElement('canvas');
  g.width = g.height = 64;
  const gl = g.getContext('webgl');
  const shader = (type, source) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, source);
    gl.compileShader(s);
    return s;
  };
  const program = gl.createProgram();
  gl.attachShader(program, shader(gl.VERTEX_SHADER,
    'attribute vec2 p; attribute vec3 k; varying vec3 v;' +
    'void main() { v = k; gl_Position = vec4(p, 0.0, 1.0); }'));
  gl.attachShader(program, shader(gl.FRAGMENT_SHADER,
    'precision highp float; varying vec3 v;' +
    'void main() { gl_FragColor = vec4(v, 1.0); }'));
  gl.linkProgram(program);
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(
    [-1, -1, 1, 0, 0,   1, -1, 0, 1, 0,   0, 1, 0, 0, 1]), gl.STATIC_DRAW);
  const p = gl.getAttribLocation(program, 'p');
  const k = gl.getAttribLocation(program, 'k');
  gl.enableVertexAttribArray(p);
  gl.vertexAttribPointer(p, 2, gl.FLOAT, false, 20, 0);
  gl.enableVertexAttribArray(k);
  gl.vertexAttribPointer(k, 3, gl.FLOAT, false, 20, 8);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  const pixels = new Uint8Array(64 * 64 * 4);
  gl.readPixels(0, 0, 64, 64, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
  return { text: text, webgl: Array.from(pixels) };
}"""

def canvas_hashes(seed):
    with InvisiblePlaywright(seed=seed, pin={"screen.dpr": 1.0}) as browser:
        page = browser.new_page()
        page.goto("https://example.com")
        data = page.evaluate(DRAW)
    return {name: hashlib.sha256(bytes(px)).hexdigest() for name, px in data.items()}

a = canvas_hashes(42)
b = canvas_hashes(42)
c = canvas_hashes(1001)

print("same seed match:", a == b)                        # True
print("2D canvas, other seed:", a["text"] == c["text"])  # True: no noise in 2D
print("WebGL, other seed:", a["webgl"] == c["webgl"])    # False: the seed is in the shaders
```

The first comparison is the one that matters. `a == b` being `True` shows that the drawing
is a stable function of the seed and the machine, not per-call randomness. If two reads of
one seed disagree on a single machine, that is the tampering signal to chase, and reading
the same value twice in one session is
[the cheapest such check there is](canvas-fingerprint-noise.md).

This page does not claim that the bytes match between two different machines: WebGL is
drawn by the machine's GPU on Windows and by the engine's software GL on Linux.

## Match the seed to the profile

Pinning the seed and pinning the profile are two halves of one decision. If you keep a
[persistent profile so cookies and storage survive between runs](persistent-profiles.md),
give it a stable seed as well. A profile that returns with the same cookies but a
different WebGL hash is telling two stories at once: the account remembers you, the
hardware does not, and that contradiction is easier to spot than either half alone.

The clean pairings are the obvious ones. A fresh throwaway profile takes a fresh seed.
A durable identity that comes back tomorrow takes the same profile and the same seed
it had yesterday. Keep the two in step and the machine you present stays coherent over
its whole life instead of only within a single launch.

## Conclusion

A fingerprint that changes on every run is usually a new device being drawn per session,
and it is the correct default for unrelated one-off visits. When you need a machine that
stays the same, whether for a returning account, a persisted profile or a reproducible
bug, pass a seed. The device and its WebGL drawing then stay the same from run to run, and
the account and the hardware tell the same story.

## Short answers to the questions that lead here

**Why does my fingerprint change every run?** Because each session without a seed gets a
fresh, self-consistent identity by design. A new session means a new seed.

**How do I make it stable?** Pass a fixed seed at launch, for example
`InvisiblePlaywright(seed=42)`.

**Is a changing fingerprint a bug?** No. It is deliberate rotation. It becomes a
problem only when you needed a stable machine, for instance behind a returning account
or a persisted profile, and left rotation on.

**Do two seeds give different canvas and audio hashes?** Not on the 2D canvas or the
offline audio render: they carry no noise. The WebGL drawing carries the seed.

**Does the same seed give the same hash on a different machine?** This page does not claim
it. The WebGL drawing comes from the machine that renders it.

**How do I reproduce the exact identity from an earlier run?** Read the session's seed
after launch and log it. Passing that number back reproduces the same device.

**Should the seed match my persistent profile?** Yes. A profile that returns with the
same cookies but a different fingerprint is a contradiction. Keep one stable seed per
durable identity.

**Should I hash `toDataURL()` or `getImageData()`?** `getImageData`, if you want to know
whether the drawing changed. The `toDataURL` string carries a per-session PNG chunk, so it
changes when the pixels do not.

## Sources

- This package's tests, which check that a 2D canvas reads as drawn, that every way of
  reading a WebGL canvas gives the same bytes, that the WebGL shaders carry the seed, and
  that the audio render carries none.
- The [quickstart](quickstart.md) and [configuration](configuration.md) pages in this
  documentation set for the seed argument and the API it belongs to.
- Playwright's own [`Browser` API reference](https://playwright.dev/python/docs/api/class-browser)
  for what `new_page` returns: the objects every example above drives follow that API.
  They come from this package's fork of the Playwright client.
- MDN's [`CanvasRenderingContext2D.getImageData()`](https://developer.mozilla.org/en-US/docs/Web/API/CanvasRenderingContext2D/getImageData)
  reference for the readback the proof above hashes.

**See also:** [how to test whether your browser is detected](how-to-test-bot-detection.md)
for the assert-the-right-value method, and
[the checklist for being detected on one site](playwright-detected-as-bot.md), whose
last step is to pin the identity so a failure is reproducible.

---

*Written while maintaining [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level driven by stock Playwright. The seed is the same
lever whether you are hiding rotation or reproducing a bug: pin it and the machine
stops moving.*
