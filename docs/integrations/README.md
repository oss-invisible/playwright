---
title: "Integrations"
description: "How to run invisible_playwright inside frameworks that already drive a browser - Scrapy, Crawlee, Robot Framework, CodeceptJS, test runners, Playwright MCP - and the frameworks it does not fit, by name."
has_children: true
nav_order: 5
---

# Integrations

How to run this engine inside frameworks that already drive a browser, without
forking anything. Each page is written against the framework's current source and
says which version it was checked at, because these break quietly when an upstream
signature changes.

| Framework | Page | What it takes |
|---|---|---|
| Scrapy, via `scrapy-playwright` | [scrapy-playwright.md](scrapy-playwright.md) | a browser provider, which reaches the whole wrapper |
| Crawlee for Python | [crawlee-python.md](crawlee-python.md) | a plugin subclass that opens a profile written by the core |
| Playwright MCP | [playwright-mcp.md](playwright-mcp.md) | our own MCP server; Microsoft's is not supported for the identity |
| Go, Java, C#, Ruby, Rust | [other-languages.md](other-languages.md) | Python writes the profile, your binding opens it; tested from Python only |
| CodeceptJS | [codeceptjs.md](codeceptjs.md) | not supported for the identity |
| Robot Framework Browser | [robot-framework.md](robot-framework.md) | `New Persistent Context` on a written profile |
| Crawlee for JavaScript | [crawlee-js.md](crawlee-js.md) | Python writes the profile, the crawler opens it; tested from Python only |
| Cypress, WebdriverIO, TestCafe, Nightwatch | [test-runners.md](test-runners.md) | three carry both halves, one carries only the engine |

## The distinction every one of these turns on

There are two halves to this package. The **engine** is a Firefox patched in its C++
source, and you point at it with `executable_path`. The **profile** is the identity,
generated from a seed. The engine refuses preferences sent by a client
(`firefox_user_prefs`), so with the official Playwright client the profile is written to a
folder first and opened with `launch_persistent_context`
([how](../stock-playwright-patched-binary.md)). That route carries no proxy.

A framework that can open a persistent profile folder, with its own binary path and
environment, can carry both halves. A framework that only exposes a "browser path" setting
can carry the first and not the second, and that matters more than it sounds: without the
profile there is no per-session identity, so every user of that build looks the same as
every other, which is its own signal.

Each page says which case it is, in those words, rather than leaving you to find out.

## Frameworks that can host this and have no page yet

Verified from source as accepting a custom Firefox binary, but not written up:
Nightwatch (`firefox_binary` plus `moz:firefoxOptions.prefs`) and
BackstopJS (`engineOptions` forwarded verbatim).

If you use one of these and want a page for it, open an issue. If you have already
wired it, a pull request adding your page is more useful than an issue asking for
one.

## Frameworks this does not fit, and why

Some projects cannot run this engine at all today, and it is fairer to say so than to
let someone discover it after an hour:

- **Anything Chromium-only.** If a project's launch path names Chromium, or connects
  over CDP, a patched Firefox is the wrong engine and no configuration changes that.
- **Anything that only connects to a remote browser.** The profile is a folder on the
  machine that starts the browser, so a remote endpoint cannot carry it even when it can
  carry the engine.
- **Frameworks with no way to pass a browser path at all.** Several large ones build
  their launch arguments as a fixed dictionary. There is no integration to write
  until that changes upstream, and it is not worth pretending otherwise.
- **Frameworks that apply their own stealth layer unconditionally.** ScrapeGraphAI
  forwards `**kwargs` into `firefox.launch()`, so the binary does
  reach it (preferences sent that way are refused by the engine), and then it calls `Malenia.apply_stealth(context)` on every context
  (`scrapegraphai/docloaders/chromium.py`, lines 252 and 365, with no flag to
  disable it). That layers `undetected_playwright`'s JavaScript patches on top of an
  engine that has already answered the same questions natively. Two components
  independently deciding who this browser is do not average out, they disagree, and
  the disagreement is the thing detectors look for. The combination is worse than
  either alone, so there is no guide for it until that call becomes optional.
