---
title: "Stock Playwright, patched Firefox: how they connect"
description: "How the official Playwright client drives the patched Firefox: a profile written by the core and launch_persistent_context, never preferences sent by the client."
parent: "The Automation Layer"
grand_parent: "Guides"
nav_order: 30
---


# Stock Playwright, patched Firefox: how they connect

Two clients can drive the patched binary. `InvisiblePlaywright` uses the client that ships
inside this package, a fork of Playwright 1.61 with the same API. The official Playwright
client can drive the binary too, in one way only: the identity is written into a profile
folder first, and the client opens that folder with `launch_persistent_context`.

**The official client cannot send preferences.** The engine refuses `firefox_user_prefs`
(`firefoxUserPrefs` in other languages), because a preference has to be there before the
browser starts:

```
Browser.enable no longer applies preferences. They are written into the profile before startup, so a browser started this way already has them. Remove userPrefs from the request.
```

## The one route that works with the official client

```bash
uv add invisible-playwright "playwright==1.61.0"
uv run invisible-playwright key    # once: your free personal key
```

You need `key` once per machine. It turns [tracking](tracking.md) on.

```python
from invisible_core import build_launch_plan
from invisible_playwright import ensure_binary
from playwright.sync_api import sync_playwright

plan = build_launch_plan(
    42,
    profile_dir="invisible-profile",
    binary_path=str(ensure_binary()),
    timezone="Asia/Tokyo",
    locale="ja-JP",
)

with sync_playwright() as p:
    context = p.firefox.launch_persistent_context(
        str(plan.profile_dir),
        executable_path=plan.binary,
        headless=False,
        no_viewport=True,
        env=plan.env,
    )
    page = context.new_page()
    page.goto("https://example.com/")
    print(page.title())
    context.close()
```

`build_launch_plan` turns the seed into an identity, writes it as `user.js` in the profile
folder, and returns the binary path and the environment the engine needs. A test of this
project runs exactly these calls on Linux and on Windows and compares what a page reads
(screen, time zone, language, processor count, WebGL vendor and renderer) with what the
page of `InvisiblePlaywright` reads for the same seed, zone and language.

Keep all of it: the profile alone is not enough, the environment in `plan.env` goes with it.
The launch is headed (`headless=False`), so a Linux server needs a display, for example
`xvfb-run`. `timezone` and `locale` accept `"auto"`, resolved when the plan is built.

## What this route does not give you

- **A proxy.** `build_launch_plan` refuses one. The proxy reaches the engine through a
  command only this package sends, so behind a proxy use `InvisiblePlaywright(proxy=...)`.
- **Humanised pointer motion.** The paths are drawn by this package's client.
- **Key renewal.** The browser reads your tracking key from the folder `plan.env` names
  and does not renew it: see [Tracking](tracking.md#playwright-started-by-another-tool).
- **The pin check.** The wrapper refuses a binary that does not match the version of the
  config that produced the profile. Nothing checks that here, so rebuild the profile when
  you upgrade either one.
- **Live changes of the profile's persona file.** Nothing watches it on this route; a
  change holds from the next start.
- **A launch without a persistent profile.** `launch()` followed by `new_context()` has no
  folder to take the identity from, so it is not supported.

## The same thing with the class

```python
from invisible_playwright import InvisiblePlaywright

with InvisiblePlaywright(seed=42) as browser:
    page = browser.new_page()
    page.goto("https://example.com")
    print(page.title())
    page.click("#submit")   # the pointer moves along a curve
```

The async form is the same shape against the async API:

```python
from invisible_playwright.async_api import InvisiblePlaywright

async with InvisiblePlaywright(seed=42) as browser:
    page = await browser.new_page()
    await page.goto("https://example.com")
    print(await page.title())
```

`browser`, `page`, `new_page`, `goto`, `title`, `click` are the Playwright 1.61 API, served
by the client inside this package. It is a fork: the package no longer depends on the
`playwright` distribution, and its objects are not instances of the classes in
`playwright.sync_api`.

## Why the identity does not depend on the client

The identity lives in Firefox preferences the engine reads at startup, not in client code.
The page sees the same values whichever client opened the profile. The remaining coupling
is the protocol between a client and the engine, so use the client version this page names:
[protocol drift between Playwright and the binary](playwright-protocol-drift.md) describes
that seam. When a preference you expect does not take effect, read
[firefox prefs not applying](firefox-prefs-not-applying.md).

## The honest caveat: identity is not the whole session

This integration owns the browser's fingerprint and nothing about your IP reputation,
quotas, or behaviour.

- **IP reputation.** A consistent browser on a datacenter address or a widely shared exit is
  still on a bad address. You supply a clean proxy.
- **Per-account quotas and rate limits.** These are counted server-side against your
  account or your address, and no browser property changes the count.
- **Behaviour and timing.** Pacing, order of actions and the rhythm of a whole session are
  yours to get right.

The [troubleshooting checklist for being detected on one site](playwright-detected-as-bot.md)
exists because the fix is often in one of those other places, not in the fingerprint.

## Short answers to the questions that lead here

**Can I use the official Playwright client with this browser?** Yes, with a profile written
by the core and `launch_persistent_context`, as above. Not with `firefox_user_prefs`: the
engine refuses it.

**Is the client inside `invisible_playwright` the official Playwright?** No. It is a fork of
Playwright 1.61 with the same API, shipped inside the package.

**Can I use a proxy with the official client?** No. Use `InvisiblePlaywright(proxy=...)`.

**Does this make me undetectable?** No. It handles fingerprint, TLS and driver checks. It
does not fix IP reputation, account quotas, or behaviour.

## Sources

- This project's own [Quickstart](quickstart.md) and [Configuration](configuration.md)
  pages.
- Playwright's own [BrowserType](https://playwright.dev/python/docs/api/class-browsertype)
  API documentation, for `launch_persistent_context` and its `executable_path` and `env`
  options.

---

*Written while maintaining [invisible_playwright](https://github.com/oss-invisible/playwright),
a Firefox patched at the C++ level with a Playwright-compatible client.*
