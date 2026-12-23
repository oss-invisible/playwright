---
title: "Using invisible_playwright with scrapy-playwright"
description: "Two ways to run this inside a Scrapy spider, and they carry a different amount: a browser provider versus launch settings alone. Verified against scrapy-playwright 0.0.48."
parent: "Integrations"
nav_order: 4
---

# Using invisible_playwright with scrapy-playwright

There are two ways to run a patched Firefox inside a Scrapy spider, and they are not
equivalent: a browser provider, which carries the engine and the seeded profile, or
launch settings alone, which carry less than people assume. Take the first one.

Written against `scrapy-playwright` 0.0.48, `invisible-playwright` 0.4.6. Both routes
below are in that released version; the first needs 0.0.48 or newer.

`scrapy-playwright`'s own documentation already names this project in
[pluggable-browser-providers.md](https://github.com/scrapy-plugins/scrapy-playwright/blob/main/docs/pluggable-browser-providers.md),
alongside patchright and other browser builds, and carries a worked provider example. That page
is the reference; this one explains which route to pick and what each one costs.

## Install

```bash
uv add "scrapy-playwright>=0.0.48" invisible-playwright
```

The patched Firefox is downloaded on first launch and cached. You do not need
`playwright install firefox`: this package brings its own engine.

## Route one: a browser provider, which gets you everything

`scrapy-playwright` has a `PLAYWRIGHT_BROWSER_PROVIDER` setting and a
`BrowserProvider` interface. A provider hands back a browser you launched yourself,
so you can use this package's own class instead of reassembling its parts.

```python
# myproject/providers.py
from contextlib import AsyncExitStack

from scrapy_playwright.handler import Config, PERSISTENT_CONTEXT_PATH_KEY


class InvisibleBrowserProvider:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.stack = AsyncExitStack()

    async def start(self) -> None:
        pass

    async def launch_browser(self):
        from invisible_playwright.async_api import InvisiblePlaywright

        return await self.stack.enter_async_context(
            InvisiblePlaywright(**self.config.launch_options)
        )

    async def launch_persistent_context(self, context_kwargs: dict):
        from invisible_playwright.async_api import InvisiblePlaywright

        return await self.stack.enter_async_context(
            InvisiblePlaywright(
                profile_dir=context_kwargs[PERSISTENT_CONTEXT_PATH_KEY],
                **self.config.launch_options,
            )
        )

    async def close(self) -> None:
        await self.stack.aclose()
```

```python
# settings.py
DOWNLOAD_HANDLERS = {
    'http': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
    'https': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
}
TWISTED_REACTOR = 'twisted.internet.asyncioreactor.AsyncioSelectorReactor'

PLAYWRIGHT_BROWSER_PROVIDER = 'myproject.providers.InvisibleBrowserProvider'
PLAYWRIGHT_BROWSER_TYPE = 'firefox'

# These go to InvisiblePlaywright, not to playwright.launch(). Its own arguments:
# seed, proxy, headless, humanize, locale, timezone, pin, profile_dir.
PLAYWRIGHT_LAUNCH_OPTIONS = {
    'seed': 1,
    'headless': True,
}
```

Note what `PLAYWRIGHT_LAUNCH_OPTIONS` means here: with a custom provider it is
whatever your provider passes on, so in this shape it carries **this package's**
arguments rather than Playwright's. It is the convention in the upstream example
and it is worth knowing before it surprises you.

`launch_persistent_context` is wired too, so `PLAYWRIGHT_CONTEXTS` with a persistent
path keeps cookies and storage between runs, on the profile the seed pins.

## Route two: settings only, which gets you less

If you cannot add a provider class, `PLAYWRIGHT_LAUNCH_OPTIONS` is forwarded verbatim
into `browser_type.launch()`, so you can pass the binary and the preferences directly:

```python
from invisible_playwright import ensure_binary, get_default_stealth_prefs

PLAYWRIGHT_BROWSER_TYPE = 'firefox'
PLAYWRIGHT_LAUNCH_OPTIONS = {
    'executable_path': str(ensure_binary()),
    'firefox_user_prefs': get_default_stealth_prefs(seed=1, humanize=True),
    'headless': False,
}
```

**The browser's own headless mode is not supported for normal use.** In it Firefox draws without a window and builds a
screen of its own, so a page reads a screen of 1366x768 instead of the one the preferences declare. Launch it with a
window. To keep the window out of sight, give it a display of its own (on Linux, `env -u WAYLAND_DISPLAY xvfb-run` in front of
the command), or use the Python wrapper, whose `headless=True` means exactly that: a normal window on a hidden surface.

**What this route does not give you**, and the difference is not cosmetic:

- **Humanised pointer motion.** The preference turns the feature on, but the paths
  are drawn by the driver from the seed. Without the wrapper the cursor still
  teleports.
- **Timezone and locale from the exit IP.** `timezone="auto"` and `locale="auto"`
  are resolved at launch by the wrapper, against the proxy you are actually leaving
  from. Here you get whatever the prefs were generated with, so a proxy in another
  country will disagree with the browser.
- **The pin check.** The wrapper refuses to run a binary that does not match the
  config that produced the prefs. Upgrade one and not the other and nothing warns
  you.

Use route two when route one is impossible. Otherwise it is strictly less.

## The spider is unchanged either way

```python
import scrapy


class QuotesSpider(scrapy.Spider):
    name = 'quotes'

    def start_requests(self):
        yield scrapy.Request('https://quotes.toscrape.com/', meta={'playwright': True})

    def parse(self, response):
        for quote in response.css('div.quote'):
            yield {'text': quote.css('span.text::text').get()}
```

## Three things to get right

**Do not set a user agent.** Not in `USER_AGENT`, not in `DEFAULT_REQUEST_HEADERS`,
not per request. It comes from the engine's real version and the seeded profile, and
overriding only that string is the classic way to make a browser contradict itself.

**Do not run another stealth layer.** If something else patches `navigator` from
inside the page, it is now arguing with an engine that has already answered. The
argument is visible from the page, which is why
[a patch applied from JavaScript and a value produced by the engine](playwright-stealth-levels.md)
are not two ways of doing the same thing.

**One seed per identity, not per run.** A fixed seed makes a failure reproducible,
which is the difference between bisecting a problem and guessing at it. For many
identities, run several processes with different seeds instead of rerolling inside
one crawl.

## Proxies

Scrapy's proxy middleware does not reach the browser, since the browser makes the
requests. On route one, pass `proxy` in `PLAYWRIGHT_LAUNCH_OPTIONS` as this package's
own argument: `socks5://`, `socks4://`, `http://` and `https://` all go to the engine in
one command, credentials included. The package writes no `network.proxy.*` preference
to route the traffic or to authenticate.

**Route two cannot carry a proxy.** The proxy reaches the engine only with the command
`Browser.setBrowserProxy`, which carries the road of the exit the launch measured, and
the engine refuses a proxy command without it. This package sends it; Playwright's own
`proxy=` does not. `get_default_stealth_prefs(proxy=...)` writes no routing or
authentication preference either: it validates the endpoint and sets
`network.proxy.allow_bypass` to false. For a proxy, take route one.
[The full account of how the credentials reach the engine](playwright-socks5-proxy-authentication.md)
is worth reading before assuming a working proxy is a broken one.

On route one, leave locale and timezone on `auto` so they follow the exit. On route
two they cannot follow anything, which is the main reason to prefer route one when a
proxy is involved at all.

## When to use something else

If the target needs Chromium, use a Chromium backend. If a page does not need
JavaScript, plain Scrapy is an order of magnitude faster and no fingerprint is
involved at all. Reach for this backend when a fingerprint is genuinely in play, and
when it is, the order to work through
[the layers a block can come from](how-to-scrape-without-getting-blocked.md) decides
what to change first, which is rarely the setting people reach for.

## Short answers to the questions that lead here

**Can Scrapy use a custom Firefox binary?** Not by itself. Scrapy does not launch a
browser. `scrapy-playwright` does, and it passes `PLAYWRIGHT_LAUNCH_OPTIONS` into
Playwright's `launch()`, where `executable_path` lives.

**How do I set `firefox_user_prefs` in Scrapy?** Through `PLAYWRIGHT_LAUNCH_OPTIONS`
on route two, or inside your provider on route one. There is no Scrapy setting for it,
because it is a Playwright launch option and not a Scrapy concept.

**Does `HttpProxyMiddleware` work with scrapy-playwright?** No. The browser makes the
request, so Scrapy's proxy middleware never sees it. Pass the proxy in the launch
options instead.

**Why is my `USER_AGENT` setting ignored, or worse, not ignored?** It applies to
Scrapy's own requests, and it can reach the browser too. That is the problem: it
overwrites a user agent that was consistent with the rest of the profile. Leave it
unset.

**Do I need `playwright install firefox`?** No. This package downloads and caches its
own engine on first launch.

**Can I run several identities in one crawl?** Not in one process with one launch. Run
several processes with different seeds, or use `PLAYWRIGHT_CONTEXTS` with separate
persistent paths and accept that they share one engine configuration.
