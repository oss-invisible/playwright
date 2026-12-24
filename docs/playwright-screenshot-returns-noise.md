---
title: "Playwright screenshot returns noise: readback fix"
description: "Why Playwright page.screenshot() once returned a noise PNG instead of the page: a closed canvas readback bug, and why it cannot happen in current builds."
parent: "Testing and Troubleshooting"
grand_parent: "Guides"
nav_order: 5
---


# Playwright screenshot returns noise: readback fix

[`page.screenshot()`](https://playwright.dev/python/docs/api/class-page#page-screenshot)
returned a full-frame PNG of colored static, tens of
megabytes of it, because a canvas anti-fingerprint defense also rewrote the
browser's own screenshot readback. The noise was the same every time for a given
seed and different for a different seed. The automation ran, the navigation
succeeded, the file was written, and the file was garbage. The fix keyed the
transform on a security boundary the engine already draws, exempting the
privileged screenshot read.

This is a closed bug in this product, written up because the shape of it is
instructive. It describes builds older than firefox-78: since then no byte is
changed at any canvas readback, by a page or by a screenshot.

The cause was a fingerprint defense that was doing its job a little too well,
and could not tell the browser's own screenshot machinery apart from a web page
reading its own canvas. The fix was to teach it the difference. Here is the
whole chain: the symptom, why a canvas defense reached a screenshot at all, and
the principal split that fixed it at the time.

## The symptom: a screenshot that came back as static

The report was concrete. A script navigated, waited for the page to settle, and
called `page.screenshot(path="out.png")`. The call did not error. The PNG was
roughly 60 MB, which is already wrong for a normal page capture, and opening it
showed uniform per-pixel noise across the entire frame with no page visible
underneath.

Two details narrowed it immediately. First, the noise was stable for a fixed
seed and changed with the seed, so it was not random corruption; it was
deterministic and it was ours. Second, the page itself worked: text extraction,
clicks and DOM queries all returned correct data. Only the pixels coming back
through the screenshot path were wrong.

That combination points away from the network, the proxy and the page, and
straight at a pixel transform that should only touch web content but was
touching the capture as well.

## Why a canvas defense reached the screenshot at all

The builds of that time rewrote the pixels read back from a canvas: the bytes a
page got were substituted with a per-seed value. Current builds do not do this;
see [canvas fingerprint noise](canvas-fingerprint-noise.md) and
[canvas and WebGL across operating systems](canvas-webgl-cross-platform-consistency.md).

The trap is in the word "readback". A screenshot is also a readback. When
Playwright captures a page, the browser renders the current window into an
offscreen surface and reads the pixels out, and internally that read went
through the same code path as a page reading its own canvas. The pixel
substitution did not distinguish the two, so it rewrote the screenshot pixels
exactly as if the page had asked for them. The bigger the viewport, the bigger
the noise PNG, which is where the tens of megabytes came from.

So the defense was not broken. It was correct and it was blind: it protected
every readback, including the one readback that is the automation looking at its
own page, which no detector ever sees and which therefore never needed
protecting.

## The fix at the time: split the privileged reader from the web page

The distinction that solves this already exists inside the browser. A read that
originates from web content runs under that page's origin. A read that
originates from the browser's own machinery, such as the screenshot capture,
runs under the browser's trusted system context, the same privileged context
that Firefox itself exempts from its built-in canvas fingerprinting protection.
The two are not guesses about intent; they are a property the engine already
carries on every readback.

The fix reused exactly that boundary. Before substituting pixels, the canvas
code checked whether the read came from a privileged, trusted context (the
browser's own system context, or its internal chrome and resource origins) or
from ordinary web content. Privileged reads passed through untouched, so the
screenshot was the real page again, and web-content reads were substituted as
before.

| Read origin (builds before firefox-78: WebGL, WebGPU and GPU offscreen canvases) | Pixels returned | Who can trigger it |
|---|---|---|
| Privileged, trusted context (the screenshot capture, internal chrome and resource origins) | The real page, unchanged | Only the browser's own machinery |
| Ordinary web content | Substituted per seed | Any page, including a detector |

In firefox-77 the 2D canvas had no noise. Since firefox-78 the second row is gone: a page reads what was drawn, and the
only noise on drawing is inside the WebGL shaders.

## Check it: capture the page and look at the bytes

Capture and assert two things at once: the screenshot is a sane size and it is a
real image, not a wall of noise.

```bash
uv add invisible-playwright
```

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

Open `clean.png`. Reading the log is not enough here; the original bug was
caught by opening the PNG, because the byte count alone was merely surprising
while the pixels were unambiguous. That habit is worth keeping for any capture,
as the [testing guide](how-to-test-bot-detection.md) argues at more length.

## What a screenshot does not reveal

Nothing about the screenshot is visible to a page: it is a picture of the page,
not a probe of the host. The surfaces a page could interrogate, such as the
[renderer string versus the actual render](renderer-string-vs-render.md), are
handled separately.

## Conclusion

A screenshot that came back as per-seed static was a single, closed defect: a
canvas defense of that time rewrote every pixel readback, including the browser's
own screenshot capture. The fix at the time was to exempt the privileged read.
Current builds rewrite no readback at all.

The general lesson outlives the bug: a defense that transforms output has to
know who is asking, and the safest boundary to key on is one the platform
already enforces in place of one you invent.

## Short answers to the questions that lead here

**Why did page.screenshot() return noise or a huge PNG?** In older builds a
canvas anti-fingerprint transform also rewrote the browser's own screenshot
readback, producing a full-frame per-seed noise image tens of megabytes in size.
Update to a current build.

**Was the screenshot noise random or corruption?** Neither. It was deterministic
per seed, which is exactly what identified it as the fingerprint transform
rather than a decode or transport error.

**How do I confirm the capture is clean?** Capture, check that the byte size is
in the hundreds of KB rather than tens of MB, and open the PNG. A text log will
not show you a wall of noise; the pixels will.

**Can I still read a canvas for my own use in the page?** Yes, and it returns the
pixels that were drawn.

## Sources

- This project's patch notes for the canvas readback path of that time, including
  the firefox-17 change that exempted privileged, trusted reads.
- The engine's own canvas fingerprinting protection, whose privileged-context
  exemption that fix reused. Mozilla documents the underlying system-principal
  check in the [resistFingerprinting implementation notes](https://firefox-source-docs.mozilla.org/toolkit/components/resistfingerprinting/resistfingerprinting/implementation.html), retrieved 2026-08-28.

**See also:** [canvas fingerprint noise](canvas-fingerprint-noise.md) for what
this package does with canvas now, [canvas and WebGL cross-platform
consistency](canvas-webgl-cross-platform-consistency.md) for where the noise
lives, and [the checklist for being detected on one site](playwright-detected-as-bot.md)
when the problem is the page rather than the capture.

---

*Written while maintaining [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level driven by stock Playwright. This bug shipped,
was caught by opening a PNG, and was closed by keying on a boundary the engine
already draws.*
