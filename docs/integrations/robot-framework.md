---
title: "Using invisible_playwright with Robot Framework Browser"
description: "Robot Framework Browser opens a profile written by the core with New Persistent Context. Preferences passed to New Browser are refused by the engine."
parent: "Integrations"
nav_order: 5
---

# Using invisible_playwright with Robot Framework Browser

`Browser` has a `New Persistent Context` keyword that takes a profile folder, the binary
path and an environment, which is what this engine needs. The engine refuses preferences
sent by a client, so `New Browser` with `firefoxUserPrefs` fails: the identity has to be
written into the folder first. This project tests that launch with the official Python
client only; the keyword itself is not tested here.

Verified against `MarketSquare/robotframework-browser` on `main`
(`Browser/keywords/playwright_state.py`):

```python
def new_persistent_context(
    userDataDir: str = "",
    browser: SupportedBrowsers = SupportedBrowsers.chromium,
    headless: bool = True,
    ...
    env: dict | None = None,
    executablePath: str | None = None,
    viewport: ViewportDimensions | None = ...,
)
```

Written against `invisible-playwright` 0.4.6.

## Write the profile and the suite

The engine and the identity come from the Python package, which suits Robot Framework
since it is Python underneath anyway.

```bash
uv add robotframework-browser invisible-playwright
uv run rfbrowser init
uv run invisible-playwright key    # once: your free personal key
```

You need `key` once per machine. It turns [tracking](../tracking.md) on.

A small library, `invisible_profile.py`, writes the profile:

```python
from invisible_core import build_launch_plan
from invisible_playwright import ensure_binary


def invisible_profile(seed, folder="invisible-profile"):
    plan = build_launch_plan(
        int(seed),
        profile_dir=folder,
        binary_path=str(ensure_binary()),
        timezone="Asia/Tokyo",
        locale="ja-JP",
    )
    return str(plan.profile_dir), plan.binary, plan.env
```

```robotframework
*** Settings ***
Library     Browser
Library     invisible_profile.py

*** Keywords ***
Open Stealth Browser
    ${profile}    ${binary}    ${env}=    Invisible Profile    1
    New Persistent Context
    ...    userDataDir=${profile}
    ...    browser=firefox
    ...    headless=False
    ...    executablePath=${binary}
    ...    env=${env}
    ...    viewport=${None}

*** Test Cases ***
The page loads as a real browser
    Open Stealth Browser
    New Page    https://example.com
    Get Title    ==    Example Domain
```

`browser=firefox` is not optional: the keyword defaults to Chromium. The launch is
headed, so a Linux server needs a display, for example `xvfb-run`. Writing the profile
in the suite means it cannot drift from the installed package.

**The browser's own headless mode is not supported for normal use.** In it Firefox draws without a window and builds a
screen of its own, so a page reads a screen of 1366x768 instead of the one the preferences declare. Launch it with a
window. To keep the window out of sight, give it a display of its own (on Linux, `xvfb-run` in front of the command),
or use the Python wrapper, whose `headless=True` means exactly that: a normal window on a hidden surface.

## Three things to get right

**Do not pass `userAgent`.** It comes from the engine's real version and from the same
seeded profile as everything else.

**Be careful with context overrides.** `timezoneId`, `locale`, `viewport` and
`colorScheme` are all available, and each one you set by hand is a value that now has to
agree with the profile instead of being derived from it. Setting `timezoneId` to your own
machine's zone is the classic way to break a session that was otherwise fine, and it
breaks it in a way [a page can check against the IP in one line](timezone-proxy-mismatch.md).

**One seed per identity, not per suite run.** A fixed seed makes a failing test
reproducible: you can separate the site changing from the browser changing. If you need
several identities in one suite, use one folder and one seed each. Which surfaces the
number actually decides is [written out on the seed's own page](reproducible-agent-browser-identity-seed.md).

## What this route gives up

Same as every route that is not the Python wrapper:

- **A proxy.** `build_launch_plan` refuses one; a proxy needs `InvisiblePlaywright(proxy=...)`.
- **Humanised pointer motion.** The paths are drawn by this package's client, so through
  Robot Framework the pointer teleports between coordinates.

For a test suite this is usually the right trade, because a test suite is normally not
going through a residential proxy and does not need the pointer to be convincing. It is
the wrong trade if the suite is pointed at something that scores behaviour.

## The other Robot library: SeleniumLibrary

If your suite is on `SeleniumLibrary` and not `Browser`, both halves are still
reachable, through two different string-format arguments instead of one keyword:

```robotframework
*** Test Cases ***
Open the patched Firefox
    Open Browser    about:blank    Firefox
    ...    options=binary_location=r"/absolute/path/from/invisible-playwright fetch"
    ...    ff_profile_dir=set_preference("privacy.resistFingerprinting", False)
```

`options=` maps onto Selenium's `FirefoxOptions`, so `binary_location` points at the
engine. `ff_profile_dir=` accepts a chain of `set_preference("key", "value")` calls,
which is where the profile goes.

The awkward part is real: there are several hundred preferences in a generated
profile and this argument takes them as a semicolon-separated string of calls, so
generate it rather than typing it. The engine also reads the environment of the launch
plan (`plan.env`) when it starts, so start `robot` with it:

```python
# with_engine.py
import subprocess

from invisible_core import build_launch_plan
from invisible_playwright import ensure_binary, get_default_stealth_prefs

plan = build_launch_plan(
    1,
    profile_dir="invisible-profile",
    binary_path=str(ensure_binary()),
    timezone="Asia/Tokyo",
    locale="ja-JP",
)
prefs = get_default_stealth_prefs(seed=1, timezone="Asia/Tokyo", locale="ja-JP", humanize=True)
print(';'.join(f'set_preference("{k}", {v!r})' for k, v in prefs.items()))

subprocess.run(["robot", "tests/"], env=plan.env, check=True)
```

`Browser` is the better library for this and for most things. This section exists
because a suite that already uses SeleniumLibrary is not going to be rewritten for a
browser engine, and it should still be able to use one.

## Checking it worked

```robotframework
*** Test Cases ***
The engine is the patched one
    Open Stealth Browser
    New Page    https://example.com
    ${ua}=    Evaluate JavaScript    ${None}    () => navigator.userAgent
    Should Contain    ${ua}    Firefox
    ${gpu}=    Evaluate JavaScript    ${None}
    ...    () => { const g = document.createElement('canvas').getContext('webgl'); const d = g.getExtension('WEBGL_debug_renderer_info'); return g.getParameter(d.UNMASKED_RENDERER_WEBGL); }
    Should Not Contain    ${gpu}    Basic Render
```

The second assertion is the one people skip and should not: a basic or software
renderer means the machine has no GPU, and that is a stronger signal than anything
the automation itself leaks.

## Short answers to the questions that lead here

**Does Robot Framework Browser support a custom browser binary?** Yes, through
`executablePath`. The identity comes from the profile folder that `New Persistent Context`
opens.

**Can I pass `firefoxUserPrefs` to `New Browser`?** No. The engine refuses it.

**Do I need to say `firefox`?** Yes, as `browser=firefox`. The keyword defaults to
Chromium.

**Can I do this with SeleniumLibrary instead?** Yes, through `options=binary_location`
and `ff_profile_dir=set_preference(...)`. Generate that string rather than typing it: a
profile carries several hundred preferences.

**Why should I not set `timezoneId`?** Because it then has to agree with the address you
are leaving from. Setting it to your own machine's zone is the classic way to break a
session that was otherwise fine.
