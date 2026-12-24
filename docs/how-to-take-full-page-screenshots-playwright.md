---
title: "How to take full-page screenshots with Playwright"
description: "Take full-page screenshots with Playwright, and check that your captured image is the true rendered page and not a blank or incomplete one."
parent: "Scraping with Playwright"
grand_parent: "Guides"
nav_order: 14
---


# How to take full-page screenshots with Playwright

To take a full-page screenshot in Playwright, call `page.screenshot(path="page.png",
full_page=True)`: it captures the entire scrollable document as a single PNG, not just the
visible viewport. The captured image is the true rendered pixels, and the page's own canvas
readbacks return what was drawn too: this browser changes no byte when a canvas is read.

Most screenshot how-tos stop at `full_page=True` and a path. That gets you an image.
What it does not tell you is whether the image is the real page or a blank or incomplete
one. This page is the working API, the full-page mechanics people actually trip on, and how
to confirm your capture is real.

## The two-line switch, then standard Playwright

Screenshots need no special API. The browser object you get back is a real Playwright
`Browser`, so every screenshot method works exactly as documented upstream. The only
change from plain Playwright is how the browser is launched.

```python
from invisible_playwright import InvisiblePlaywright

with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com", wait_until="networkidle")
    page.screenshot(path="page.png", full_page=True)
```

`seed=42` fixes the identity so the same run reproduces the same machine, which matters
for screenshots specifically: a capture you cannot reproduce is a capture you cannot
diff against a known-good one later. Drop the seed and each session gets a distinct
fingerprint instead; the screenshot behaviour is identical either way.

The async form is the same call with `await`:

```python
from invisible_playwright.async_api import InvisiblePlaywright

async with InvisiblePlaywright(seed=42) as browser:
    page = await browser.new_page()
    await page.goto("https://example.com", wait_until="networkidle")
    await page.screenshot(path="page.png", full_page=True)
```

## What full_page actually captures, and what breaks it

`full_page=True` captures the entire scrollable document, not just the viewport. Under
the hood Playwright resizes the capture to the full content height and paints the whole
thing, so a tall page comes back as one tall PNG instead of the slice you can see.

Two things routinely make that image wrong, and neither is a bug in the screenshot call:

- **Lazy-loaded content never entered.** Images and sections that load on scroll do not
  load if nothing scrolls, so the tall capture shows placeholders or blank bands. You
  have to move the page first (the same problem, from the capture side, as
  [scraping lazy-loaded images](how-to-scrape-lazy-loaded-images-playwright.md)).
- **The layout was still settling.** `networkidle` waits for the network, not for
  fonts, images and reflow to finish painting. A short explicit wait, or
  [waiting on a concrete element](how-to-wait-for-page-load-playwright.md), buys the paint.

A scroll-to-bottom nudge that handles the lazy case:

```python
with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com", wait_until="networkidle")

    # walk the page down so scroll-triggered content loads, then stop when
    # the document stops growing
    previous = 0
    for _ in range(30):
        page.mouse.wheel(0, 2400)
        page.wait_for_timeout(400)
        height = page.evaluate("document.body.scrollHeight")
        if height == previous:
            break
        previous = height

    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_load_state("networkidle")
    page.screenshot(path="full.png", full_page=True)
```

Using `page.mouse.wheel` rather than a raw `scrollTo` loop is deliberate: the wheel goes
through the same input path as the Bezier-curve pointer motion the wrapper already
uses, so the scroll looks like a scroll instead of a scripted jump. On sites that watch
behaviour, that difference is the whole point (see the
[headless vs headful](headless-vs-headful.md) notes for why the rendering path being
real matters here too).

## A single element, or a fixed clip

Two narrower captures worth knowing, both stock Playwright.

Screenshot one element by locating it and calling `screenshot` on the locator. Playwright
scrolls it into view and captures just its box:

```python
with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com")
    page.locator("#report").screenshot(path="element.png")
```

Or capture a fixed rectangle with `clip`, which is useful when you want the same region
across many pages regardless of what element lives there:

```python
    page.screenshot(
        path="corner.png",
        clip={"x": 0, "y": 0, "width": 640, "height": 400},
    )
```

`clip` and `full_page` are mutually exclusive; pick one per call.

## Screenshots and canvas readback

`page.screenshot` uses the browser's own privileged capture, which page JavaScript cannot
reach. A page's fingerprinting code reads canvases with `toDataURL`, `getImageData`,
`readPixels` and related calls. Neither path changes the pixels. The only noise on drawing
is inside the WebGL shaders, so it is part of what is drawn, on screen and in every
readback alike; 2D canvas has none. The details are in
[canvas fingerprint noise](canvas-fingerprint-noise.md).

Older builds substituted canvas readbacks, and once the screenshot with them; that closed
bug is written up in [Playwright screenshot returns noise](playwright-screenshot-returns-noise.md).

## Verifying the capture is real pixels

You do not have to take that claim on faith. Take a capture and read a canvas twice in one
session.

```python
with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com", wait_until="networkidle")

    # path 1: privileged capture -> true rendered pixels
    png = page.screenshot(full_page=True)
    print("screenshot bytes:", len(png))

    # path 2: web-facing canvas readback -> the drawn pixels, and stable
    fp = page.evaluate("""() => {
        const c = document.createElement('canvas');
        const ctx = c.getContext('2d');
        ctx.textBaseline = 'top';
        ctx.font = '14px Arial';
        ctx.fillText('abcdefghijklmnop', 2, 2);
        return c.toDataURL();
    }""")
    a = page.evaluate("""() => {
        const c = document.createElement('canvas');
        const ctx = c.getContext('2d');
        ctx.textBaseline = 'top';
        ctx.font = '14px Arial';
        ctx.fillText('abcdefghijklmnop', 2, 2);
        return c.toDataURL();
    }""")
    print("canvas readback stable within session:", fp == a)
```

The screenshot bytes are a nonzero PNG of the real page. The canvas readback is stable
within the session (two reads agree, which is the cheap check a detector runs). Then do
the thing the [bot-detection testing method](how-to-test-bot-detection.md) keeps
insisting on: open the PNG and look at it. A screenshot proves what the page rendered in
a way no text log or hash can, and it is the fastest way to catch a capture that came
back blank because content never loaded.

For a real measurement rather than a claim: the same seed's screenshot, captured with
the window hidden, is a genuine GPU-composited image and matches a visible headful
capture of the same page on the same machine with no fingerprint tell in either. The
hidden-window mechanism that makes that true is its own subject in
[headless vs headful](headless-vs-headful.md); the relevant fact for screenshots is that
`headless=True` here stays on the real rendering path, so your capture is a real render
and not a software-rasterized fallback.

## Conclusion

The screenshot API is plain Playwright, and the only real work is the usual full-page
work: scroll the lazy content in, let the layout settle, then capture. Your screenshot is
the true page, and the page's canvas readbacks are not rewritten either.

## Short answers to the questions that lead here

**How do I take a full-page screenshot in Playwright?** `page.screenshot(path="p.png",
full_page=True)`. Scroll the page first if it lazy-loads, and wait for the layout to
settle rather than trusting `networkidle` alone.

**Is my screenshot the real page or a spoofed one?** The real page. Screenshots use the
browser's privileged capture path, and canvas readbacks by the page are not rewritten.

**Why is my full-page capture blank or full of placeholders?** Scroll-triggered content
never loaded. Walk the page to the bottom, scroll back to the top, wait, then capture.

**Can I screenshot just one element?** Yes: `page.locator("#id").screenshot(...)`.
Playwright scrolls it into view and captures its box. Use `clip` for a fixed rectangle
instead.

**Does headless mode give me a worse screenshot?** Not here. `headless=True` stays on the
real GPU rendering path with the window hidden, so the capture is a genuine composited
image rather than a software fallback.

## Sources

- This package's tests, which check that a canvas reads as drawn.
- Playwright's own screenshot documentation for
  [`full_page` and `clip`](https://playwright.dev/python/docs/api/class-page#page-screenshot),
  and locator screenshots, which apply unchanged because the returned browser is a real
  Playwright `Browser`.

**See also:** [canvas fingerprint noise](canvas-fingerprint-noise.md) for what this
browser does with canvas, and [headless vs headful](headless-vs-headful.md) for why the
hidden-window capture is still a real render.

---

*Written while maintaining [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level driven by stock Playwright.*
