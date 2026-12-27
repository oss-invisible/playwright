---
title: "Using invisible_playwright with Crawlee for JavaScript"
description: "Crawlee for JavaScript takes a browser type and a bag of Playwright launch options, so swapping the engine is configuration, not a subclass."
parent: "Integrations"
nav_order: 3
---

# Using invisible_playwright with Crawlee for JavaScript

Crawlee's JavaScript side takes a browser type, Playwright launch options and a
`userDataDir`. The engine refuses preferences sent by a client (`firefoxUserPrefs`), so
the identity has to be in that folder before the browser starts: Python writes it, the
crawler opens it. This project tests that launch with the official Python client only; the
Node side is not tested here.

Verified against `apify/crawlee` on `master`
(`packages/playwright-crawler/src/internals/playwright-launcher.ts`):

```ts
launcher?: BrowserType;                 // "pass it by this property as e.g. require('playwright').firefox"
launchOptions?: LaunchOptions & ...;    // Playwright's own LaunchOptions
```

Written against `invisible-playwright` 0.4.6.

## Write the profile, from a JavaScript project

The engine and the identity are produced by the Python package even though the crawler is
Node. Run this in a uv project; [the README's install steps](https://github.com/oss-invisible/playwright#install) create one.

```bash
uv add invisible-playwright
uv run invisible-playwright key    # once: your free personal key
```

You need `key` once per machine. It turns [tracking](../tracking.md) on.

```python
import subprocess
from invisible_core import build_launch_plan
from invisible_playwright import ensure_binary

plan = build_launch_plan(
    1,
    profile_dir="invisible-profile",
    binary_path=str(ensure_binary()),
    timezone="Asia/Tokyo",
    locale="ja-JP",
)

# node inherits plan.env, and so does the browser it starts
subprocess.run(["node", "crawl.mjs", str(plan.profile_dir), plan.binary], env=plan.env, check=True)
```

Yes, a Python dependency in a Node project. That is the real cost of this route, and if it
is unacceptable, the answer is a Chromium-based tool rather than a workaround.

## The crawler

Install the Playwright 1.61 line (`npm install playwright@1.61.0 crawlee`).

```js
import { PlaywrightCrawler } from 'crawlee';
import { firefox } from 'playwright';

const [userDataDir, executablePath] = process.argv.slice(2);

const crawler = new PlaywrightCrawler({
    launchContext: {
        launcher: firefox,
        userDataDir,
        launchOptions: {
            executablePath,
            headless: false,
            viewport: null,
        },
    },
    browserPoolOptions: {
        // Crawlee generates a fingerprint and matching headers on the assumption
        // that it owns the browser's identity. Here it does not.
        useFingerprints: false,
    },
    async requestHandler({ page, request, enqueueLinks, pushData }) {
        await pushData({ url: request.url, title: await page.title() });
        await enqueueLinks();
    },
});

await crawler.run(['https://crawlee.dev']);
```

**The browser's own headless mode is not supported for normal use.** In it Firefox draws without a window and builds a
screen of its own, so a page reads a screen of 1366x768 instead of the one the preferences declare. Launch it with a
window. To keep the window out of sight, give it a display of its own (on Linux, `xvfb-run` in front of the command),
or use the Python wrapper, whose `headless=True` means exactly that: a normal window on a hidden surface.

The launch is headed, so a Linux server needs a display, for example `xvfb-run`. Do not
use `useIncognitoPages`: a new context has no profile folder to take the identity from.

## `useFingerprints: false` is not optional

Crawlee ships fingerprint generation and header generation, and they are good. They
are also a second opinion about who this browser is, produced independently of the
one compiled into the engine and derived from the seed.

Two independent opinions do not average out. They disagree, and the disagreement
between a generated header set and an engine-level fingerprint is a stronger signal
than either being slightly unusual on its own. Turn it off and let one component own
the identity. The reason a disagreement outweighs an oddity is
[in what a fingerprint is actually made of](what-is-a-browser-fingerprint.md): it is
read as a set of values that have to corroborate each other, not as a list of fields
scored one at a time.

The same argument applies to `userAgent` anywhere in your config: do not set it.

## One profile, one seed

The folder keeps cookies and storage between runs, and the seed keeps the machine those
cookies belong to. Pair a stable folder with a stable seed. Only one browser at a time can
use a folder. Which number to write down and where to keep it is
[the seed's own page](reproducible-agent-browser-identity-seed.md).

## What this route gives up

- **A proxy.** `build_launch_plan` refuses one; a proxy needs the Python wrapper
  (`InvisiblePlaywright(proxy=...)`).
- **Humanised pointer motion.** The paths are drawn by this package's client, so from Node
  the pointer teleports.

## Checking it worked

```js
const ua = await page.evaluate(() => navigator.userAgent);
const gpu = await page.evaluate(() => {
    const gl = document.createElement('canvas').getContext('webgl');
    const dbg = gl.getExtension('WEBGL_debug_renderer_info');
    return gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL);
});
```

The user agent should say Firefox at the version `invisible-playwright version`
reports. The renderer should be consumer hardware; if it says basic or software, the
profile was not used or the machine has no GPU, and both are worth knowing before you
trust a run.

## Short answers to the questions that lead here

**Can I use a patched Firefox with Crawlee in Node without Python?** Not for the setup
step. The profile is written by the Python package.

**Can I pass `firefoxUserPrefs` in `launchOptions`?** No. The engine refuses it.

**Why `useFingerprints: false`?** Because Crawlee's fingerprint generator and the
engine both want to decide who this browser is, and their answers will not match. The
disagreement is a stronger signal than either value being unusual on its own.

**Does `launcher: firefox` mean the stock Firefox?** It means Playwright's Firefox
*class*, which is the thing that knows how to speak to a Firefox. `executablePath`
decides which binary it actually starts.

**Can I use a proxy?** Not on this route.
