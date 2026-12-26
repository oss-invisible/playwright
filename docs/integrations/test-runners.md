---
title: "Cypress, WebdriverIO, TestCafe and Nightwatch integration"
description: "Cypress, WebdriverIO, TestCafe and Nightwatch: four mechanisms that do not all carry the same amount of the fingerprint, verified from source."
parent: "Integrations"
nav_order: 6
---

# Cypress, WebdriverIO, TestCafe and Nightwatch integration

Four test runners, four mechanisms, and they do not all carry the same amount.
Verified from source on 2026-07-27. None of the four mentions this project, so
nothing here is a correction of somebody else's page.

| Runner | Engine | Seeded prefs | Mechanism |
|---|---|---|---|
| Cypress | yes | **yes** | `--browser <path>` plus `before:browser:launch` |
| WebdriverIO | yes | **yes** | `moz:firefoxOptions` with `binary` and `prefs` |
| TestCafe | yes | **no** | the `path:` browser provider |
| Nightwatch | yes | **yes** | `firefox_binary` plus `moz:firefoxOptions.prefs` |

TestCafe is the one exception in that column, and it is worth reading the row before
wiring anything: a route that carries the engine and not the prefs gives you the
build's own defaults on every launch, which is a different product from
[one identity per session derived from a seed](reproducible-agent-browser-identity-seed.md).

The prefs are only half of the recipe: the engine also reads the environment of the launch
plan (`plan.env`) when it starts. Write the prefs and start the runner with that environment,
the same way for all four; the browser the runner starts inherits it. No test of this project
drives these four runners.

```bash
uv add invisible-playwright
uv run invisible-playwright fetch
```

```python
# with_engine.py
import json
import shutil
import subprocess
import sys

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
with open("prefs.json", "w") as out:
    json.dump(prefs, out)

subprocess.run([shutil.which(sys.argv[1]), *sys.argv[2:]], env=plan.env, check=True)
```

Start each runner through it, for example `uv run python with_engine.py npx cypress run ...`.
Run it in a uv project; [the README's install steps](https://github.com/oss-invisible/playwright#install) create one.

## Cypress

Cypress launches Firefox through geckodriver and builds a `moz:firefoxOptions` with
`binary: browser.path` and `prefs: launchOptions.preferences`
(`packages/server/lib/browsers/firefox.ts`). Both halves are reachable: the binary
from the command line, the preferences from the launch hook.

```js
// cypress.config.js
const { defineConfig } = require('cypress')
const prefs = require('./prefs.json')

module.exports = defineConfig({
  e2e: {
    setupNodeEvents(on) {
      on('before:browser:launch', (browser, launchOptions) => {
        if (browser.family === 'firefox') {
          Object.assign(launchOptions.preferences, prefs)
        }
        return launchOptions
      })
    },
  },
})
```

```bash
npx cypress run --browser /absolute/path/from/invisible-playwright fetch
```

**The Cypress-specific trap:** do not set `userAgent` in the config. Cypress reads it
and writes `general.useragent.override` into the same preference set
(`firefox.ts`, the `if (ua)` branch), so it silently wins over the profile's own user
agent and produces a browser whose stated identity disagrees with everything else it
reports. Leave it unset and the engine's own value stands.

Cypress also version-sniffs a browser given by path to place it in a known family. A
patched Firefox reports a normal Firefox version, so this works, but if a future
build changed the version string, this is the step that would break first.

## WebdriverIO

The cleanest of the four. `moz:firefoxOptions` is a W3C capability and it takes both
values directly, so this is standard WebDriver, not anything runner-specific.

```js
// wdio.conf.js
const prefs = require('./prefs.json')

exports.config = {
  capabilities: [{
    browserName: 'firefox',
    'moz:firefoxOptions': {
      binary: '/absolute/path/from/invisible-playwright fetch',
      prefs,
    },
  }],
}
```

WebdriverIO merges its own defaults into `prefs` before launching
(`packages/wdio-utils/src/node/startWebDriver.ts`), so if you find a value not
behaving as expected, that merge is the first place to look rather than the profile.

**The browser's own headless mode is not supported for normal use.** In it Firefox draws without a window and builds a
screen of its own, so a page reads a screen of 1366x768 instead of the one the preferences declare. Launch it with a
window. To keep the window out of sight, give it a display of its own (on Linux, `xvfb-run` in front of the command),
or use the Python wrapper, whose `headless=True` means exactly that: a normal window on a hidden surface.

## TestCafe

TestCafe can run any browser given a path, through its `path:` provider:

```bash
npx testcafe "path:/absolute/path/from/invisible-playwright fetch" tests/
```

**This carries the engine and not the identity.** A search of the TestCafe source
for a Firefox preference mechanism returns nothing: there is no supported way to hand
it a seeded profile, so the browser reports the build's own defaults.

That means every run of the same build looks the same on the same machine that runs
it. For a test suite pointed at your own staging environment, that is fine and you
should not care. For anything where the identity matters, this is the wrong layer,
and one of the other three runners will do the job properly.

## Nightwatch

Nightwatch reads a `firefox_binary` setting and calls `options.setBinary()` with it,
and builds its `FirefoxOptions` from the declared capabilities
(`lib/transport/selenium-webdriver/options.js`), so `moz:firefoxOptions.prefs`
carries the profile. Both halves, through standard WebDriver.

```js
// nightwatch.conf.js
const prefs = require('./prefs.json')

module.exports = {
  test_settings: {
    default: {
      desiredCapabilities: {
        browserName: 'firefox',
        'moz:firefoxOptions': { prefs },
      },
      webdriver: {
        firefox_binary: '/absolute/path/from/invisible-playwright fetch',
      },
    },
  },
}
```

The binary can be given either as `webdriver.firefox_binary` or as a top-level
`firefox_binary` setting: the code checks both, in that order.

## What all four give up

The two things no route outside the Python wrapper carries:

- **Humanised pointer motion.** The preference enables it; the paths are drawn from
  the seed by the driver. In all four runners the pointer teleports.
- **Timezone and locale resolved from the proxy exit.** Computed at launch by the
  wrapper. The prefs file is frozen at whatever it was generated with.

For test suites both are usually irrelevant, because a suite normally runs against a
known environment and does not need to convince anything. Say so out loud when
choosing: the reason to use this engine in a test runner is a realistic rendering and
font stack, not evasion. The font stack is the concrete half of that claim, and
[what a page can measure about the fonts a machine has](detect-installed-fonts-javascript.md)
is where the difference between a real one and a container's default shows up.

## Short answers to the questions that lead here

**Can Cypress use a custom Firefox binary?** Yes, with `--browser <path>`, and the
preferences go through the `before:browser:launch` hook into
`launchOptions.preferences`.

**Why must I not set `userAgent` in Cypress?** Cypress writes it into
`general.useragent.override`, which silently wins over the profile's own user agent and
produces a browser whose stated identity disagrees with everything else it reports.

**Does WebdriverIO support Firefox preferences?** Yes. `moz:firefoxOptions` is a W3C
capability taking both `binary` and `prefs`, so this is standard WebDriver and not
anything runner-specific.

**Can TestCafe carry the profile?** No. It runs any browser by path, but a search of
its source finds no supported way to inject Firefox preferences, so you get the build's
own defaults. Fine for a staging suite, wrong wherever identity matters.

**Does Nightwatch work?** Yes, through `firefox_binary` plus `moz:firefoxOptions.prefs`.
The binary can be given at `webdriver.firefox_binary` or as a top-level setting; the
code checks both, in that order.
