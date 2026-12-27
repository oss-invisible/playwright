---
title: "Playwright screenshot returns noise: readback fix"
description: "page.screenshot() returns the page as drawn: no canvas readback changes a byte. Why a readback transform turns a screenshot into noise, and how to check a capture."
parent: "Testing and Troubleshooting"
grand_parent: "Guides"
nav_order: 5
---


# Playwright screenshot returns noise: readback fix

[`page.screenshot()`](https://playwright.dev/python/docs/api/class-page#page-screenshot)
in this package returns the page as drawn. No byte is changed at any canvas readback,
by a page or by a screenshot. The only noise on drawing is inside the WebGL shaders, so
it is part of what is drawn; see [canvas fingerprint noise](canvas-fingerprint-noise.md)
and [canvas and WebGL across operating systems](canvas-webgl-cross-platform-consistency.md).

## Why a canvas defense can turn a screenshot into static

A screenshot is also a readback. To capture a page the browser renders the window into
an offscreen surface and reads the pixels out. A fingerprint defense that rewrites every
pixel readback, without asking who is reading, rewrites the capture too: the file is
written, the call does not error, and the PNG is a full frame of colored static, far
larger than a page capture should be.

A defense that transforms output has to know who is asking. A read by web content and a
read by the browser's own machinery are different principals, and the engine already
carries that difference. This package needs no such split, because it rewrites no
readback at all.

## Check it: capture the page and look at the bytes

Capture and assert two things at once: the screenshot is a sane size and it is a
real image, not a wall of noise.

```bash
uv add invisible-playwright
uv run invisible-playwright key    # once: your free personal key
```

You need `key` once per machine. It turns [tracking](tracking.md) on.

```python
from invisible_playwright import InvisiblePlaywright

with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com", wait_until="networkidle")

    png = page.screenshot()          # bytes of the real page
    with open("capture.png", "wb") as f:
        f.write(png)

    # A full-frame noise PNG barely compresses and runs to tens of MB.
    # A real page capture at this viewport is a few hundred KB.
    print("screenshot bytes:", len(png))
    assert len(png) < 5_000_000, "screenshot is suspiciously large - open it"
```

A canvas read from inside the page returns the drawn pixels too, the same from
one launch to the next on the same machine:

```python
from invisible_playwright import InvisiblePlaywright

def canvas_pixels(page):
    return page.evaluate("""() => {
        const c = document.createElement('canvas');
        c.width = 300; c.height = 150;
        const ctx = c.getContext('2d');
        ctx.textBaseline = 'top';
        ctx.font = '16px sans-serif';
        ctx.fillStyle = '#069';
        ctx.fillText('readback demo', 10, 10);
        return Array.from(ctx.getImageData(0, 0, c.width, c.height).data).join();
    }""")

with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com")
    page.screenshot(path="clean.png")   # the real page
    first = canvas_pixels(page)

with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com")
    second = canvas_pixels(page)

assert first == second, "same seed must give the same canvas pixels"
```

The comparison uses `getImageData`: the `toDataURL` string carries a PNG chunk
with a random key per session, as in a stock Firefox, so it differs between two
launches.

Open `clean.png`. Reading the log is not enough here: a byte count is only a hint,
while the pixels are unambiguous. That habit is worth keeping for any capture, as the
[testing guide](how-to-test-bot-detection.md) argues at more length.

## What a screenshot does not reveal

Nothing about the screenshot is visible to a page: it is a picture of the page,
not a probe of the host. The surfaces a page could interrogate, such as the
[renderer string versus the actual render](renderer-string-vs-render.md), are
handled separately.

## Short answers to the questions that lead here

**Why would page.screenshot() return noise or a huge PNG?** A canvas anti-fingerprint
transform that also rewrites the browser's own screenshot readback does that. This
package rewrites no readback.

**How do I confirm the capture is clean?** Capture, check that the byte size is
in the hundreds of KB rather than tens of MB, and open the PNG. A text log will
not show you a wall of noise; the pixels will.

**Can I still read a canvas for my own use in the page?** Yes, and it returns the
pixels that were drawn.

## Sources

- Mozilla documents the system-principal check that tells the browser's own reads from a
  page's in the [resistFingerprinting implementation notes](https://firefox-source-docs.mozilla.org/toolkit/components/resistfingerprinting/resistfingerprinting/implementation.html), retrieved 2026-08-28.

**See also:** [canvas fingerprint noise](canvas-fingerprint-noise.md) for what
this package does with canvas, [canvas and WebGL cross-platform
consistency](canvas-webgl-cross-platform-consistency.md) for where the noise
lives, and [the checklist for being detected on one site](playwright-detected-as-bot.md)
when the problem is the page rather than the capture.

---

*Written while maintaining [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level driven by stock Playwright.*

If your screenshots carry noise, upgrade: `uv pip install -U invisible-playwright`.
A new version may ask for a free tracking key: run `invisible-playwright key` once
([Tracking](tracking.md)).
