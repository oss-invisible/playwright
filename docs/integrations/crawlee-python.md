---
title: "Using invisible_playwright with Crawlee for Python"
description: "Crawlee for Python drives browsers through a plugin, so a different engine is a subclass rather than a fork. Verified against crawlee on master."
parent: "Integrations"
nav_order: 2
---

# Using invisible_playwright with Crawlee for Python

Crawlee drives browsers through a plugin, so a different browser backend is a
subclass instead of a fork. This page is the integration guide for
`invisible_playwright`, hosted here rather than in Crawlee's own documentation,
which is where Crawlee asks third-party integrations to live.

Written against `crawlee` on `master` as of 2026-07-27, `invisible-playwright`
0.6.0 and `invisible-core` 18.12.0. If Crawlee changes
`PlaywrightBrowserPlugin.new_browser`, this page is the thing that goes stale, so
check the signature before blaming the engine.

## What you need

```bash
uv add crawlee[playwright] invisible-playwright
uv run invisible-playwright key    # once: your free personal key
```

You need `key` once per machine. It turns [tracking](../tracking.md) on.

The patched Firefox binary is downloaded on first launch and cached, so the first
run is slow and every later one is not. Nothing else to install: the package brings
its own engine. The plugin below launches it with the official Playwright client that
Crawlee installs; keep that on the 1.61 line.

## Two routes, and they are not equivalent

Crawlee exposes `default_browser_path` in its `Configuration` (env
`CRAWLEE_DEFAULT_BROWSER_PATH`), passed straight to `browser_type.launch` as
`executable_path`. So the one-liner works:

```python
from crawlee.configuration import Configuration

Configuration.get_global_configuration().default_browser_path = str(ensure_binary())
```

The browser needs the tracking key on this route too: set `INVISIBLE_TRACKING_DIR` to
the folder `key` printed ([Tracking](../tracking.md#playwright-started-by-another-tool)).

**That gets you the patched engine and not the profile.** The binary is only half of
it: the fingerprint lives in the profile generated from a seed, and
`default_browser_path` has no way to carry it (the engine refuses preferences sent by a
client, so a `firefox_user_prefs` launch option does not work either). You get a browser
that is harder to fingerprint than stock Firefox and that still reports whatever the
build defaults to, with no seeding and no reproducibility.

Use the one-liner if you only want the engine. Use the plugin below if you want the
thing this package is actually for.

## The plugin

Crawlee's extension point is `PlaywrightBrowserPlugin`. Override `new_browser`,
write the profile with the core, and hand back a persistent browser on that folder. The
subclass below keeps the other behaviour of the base plugin. It opens one persistent
context per browser, so `use_incognito_pages=True` is not supported: a new context has no
folder to take the identity from. The calls inside are the ones this project tests with
the official client; the Crawlee wiring around them is not tested here.

```python
import asyncio
import secrets
import tempfile

from crawlee.browsers import (
    BrowserPool,
    PlaywrightBrowserController,
    PlaywrightBrowserPlugin,
    PlaywrightPersistentBrowser,
)
from crawlee.crawlers import PlaywrightCrawler, PlaywrightCrawlingContext
from invisible_core import build_launch_plan
from invisible_playwright import ensure_binary
from typing_extensions import override


class InvisiblePlaywrightPlugin(PlaywrightBrowserPlugin):
    """Launches the patched Firefox on a profile the core wrote."""

    def __init__(self, *args, seed: int | None = None, **kwargs) -> None:
        # browser_type is forced: this plugin only knows how to launch Firefox.
        kwargs['browser_type'] = 'firefox'
        super().__init__(*args, **kwargs)
        if self._use_incognito_pages:
            raise ValueError('This plugin needs a persistent context.')
        self._seed = secrets.randbits(31) if seed is None else seed

    @override
    async def new_browser(self) -> PlaywrightBrowserController:
        if not self._playwright:
            raise RuntimeError('Playwright browser plugin is not initialized.')

        options = dict(self._browser_launch_options)
        if options.pop('proxy', None):
            # A proxy reaches the engine only through InvisiblePlaywright(proxy=...).
            raise ValueError('This plugin does not carry a proxy.')

        plan = build_launch_plan(
            self._seed,
            profile_dir=self._user_data_dir or tempfile.mkdtemp(prefix='invisible-'),
            binary_path=str(ensure_binary()),
        )
        options.pop('firefox_user_prefs', None)  # the engine refuses it
        options.update(
            executable_path=plan.binary,
            headless=False,
            no_viewport=True,
            env=plan.env,
        )

        return PlaywrightBrowserController(
            PlaywrightPersistentBrowser(self._playwright.firefox, plan.profile_dir, options),
            use_incognito_pages=False,
            max_open_pages_per_browser=self._max_open_pages_per_browser,
            # The fingerprint is compiled into the engine, so Crawlee's own
            # generator would be a second, disagreeing opinion. Leave it off.
            fingerprint_generator=None,
        )


async def main() -> None:
    crawler = PlaywrightCrawler(
        max_requests_per_crawl=10,
        # seed=None gives a fresh identity per run. Pass an int to reproduce one.
        browser_pool=BrowserPool(plugins=[InvisiblePlaywrightPlugin(seed=1)]),
    )

    @crawler.router.default_handler
    async def request_handler(context: PlaywrightCrawlingContext) -> None:
        context.log.info(f'Processing {context.request.url} ...')
        await context.push_data({'url': context.request.url})
        await context.enqueue_links()

    await crawler.run(['https://quotes.toscrape.com/'])


if __name__ == '__main__':
    asyncio.run(main())
```

The launch is headed, so a Linux server needs a display, for example `xvfb-run`. A
temporary profile folder stays on disk after the run; pass `user_data_dir` to keep one
identity folder instead, and then run one browser on it at a time.

## Three things that will bite you otherwise

**`fingerprint_generator=None` is not optional.** Crawlee can generate a fingerprint
and matching headers, on the assumption that it controls the browser's identity.
Here it does not: the identity is compiled into the engine and derived from the
seed. Leaving the generator on produces two independent opinions about who this
browser is, and the disagreement between them is exactly what detectors read. It is
the same failure a stealth plugin runs into when it patches values on top of an
engine that already reports them,
[which is the whole subject of the comparison with playwright-extra](vs-playwright-extra-stealth.md).

**The seed decides whether a failure is debuggable.** With `seed=None` every run is
a different machine, so a failing run tells you nothing: you cannot separate the
site changing from the identity changing. Pass an integer and the navigator, screen,
GPU, fonts, canvas and audio surfaces are identical every time. Change it when you
want a different machine, not when you want a different outcome.

**Do not set a user agent on the Crawlee side.** Same reason. The user agent comes
from the engine's real version and from the same seeded profile as everything else;
overriding only that string is the classic way to build a browser whose stated
identity and observable behaviour disagree.

## Proxies

This plugin does not carry a proxy. The package gives a proxy to the engine only with
the command `Browser.setBrowserProxy`, which carries the road of the exit the launch
measured, and the engine refuses a proxy command without it. The plugin above launches
through Playwright, which does not send that road, and
`get_default_stealth_prefs(proxy=...)` writes no routing or authentication preference:
it validates the endpoint and sets `network.proxy.allow_bypass` to false. So the plugin
above refuses a `proxy` in the launch options with an error, and never launches with a
proxy half applied. For a crawl behind a proxy, launch with `InvisiblePlaywright(proxy=...)`.
[How the proxy and its credentials reach the engine](playwright-socks5-proxy-authentication.md)
is explained on its own page.

If you use one, leave locale and timezone on their defaults. They resolve from the
exit IP and not from the host machine, which is what keeps the JS timezone, the
language list and the IP in agreement. Setting them by hand to your own machine's
values is how a session ends up claiming one country while leaving from another.
The resolution happens against
[a GeoIP database carried locally](offline-geoip-timezone-proxy.md), so it costs no
extra request and nothing external learns which exit you are using.

## When this is the wrong tool

If the target needs Chromium, this is the wrong engine and no amount of patching
changes it. Some sites serve different code to Firefox and some need Chrome-specific
behaviour. A clean Firefox is still a Firefox.

The binary is also a few hundred megabytes, cached per machine. Fine on a
workstation, worth thinking about in a container image you rebuild often.

## Short answers to the questions that lead here

**Does Crawlee for Python support a custom browser binary?** Yes, through the browser
plugin interface. The plugin owns the launch, so it can open a profile written by the
core with `launch_persistent_context`.

**Do I have to turn off Crawlee's fingerprint generation?** Yes. Crawlee generates a
fingerprint and matching headers on the assumption that it owns the browser identity.
Here the engine owns it, and two independent opinions about who this browser is do not
average out, they contradict each other.

**Can I keep using `PlaywrightCrawler` unchanged?** Yes. Only the launch changes. The
request handler, the storage and the enqueueing all behave as they normally do.

**How do I rotate identities across a crawl?** One seed is one machine. Rotate at the
session level with separate seeds, never per request, or the same visitor appears to
change hardware between two page loads.

**Does the proxy configuration still work?** Not through this plugin: it refuses a
proxy in the launch options. The proxy reaches the engine only through
`InvisiblePlaywright(proxy=...)`. A proxy set only at the HTTP client layer does not
reach a browser that makes its own connections.
