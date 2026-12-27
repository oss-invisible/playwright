---
title: "Cypress, WebdriverIO, TestCafe and Nightwatch: what works from version 80"
description: "From version 80, Cypress, WebdriverIO and Nightwatch cannot drive this browser. TestCafe still starts it by path. What to use instead."
parent: "Integrations"
nav_order: 6
---

# Cypress, WebdriverIO, TestCafe and Nightwatch: what works from version 80

From version 80, Cypress, WebdriverIO and Nightwatch cannot drive this browser. They
drive Firefox through geckodriver, and the browser answers only to clients that keep a
diary of commands ([tracking](../tracking.md)). The same holds for any other tool that
drives Firefox through geckodriver, Marionette, WebDriver BiDi or the developer tools
port. TestCafe still starts this browser. Versions up to 79 are not affected.

| Runner | From version 80 | How it reaches the browser |
|---|---|---|
| Cypress | cannot drive it | geckodriver |
| WebdriverIO | cannot drive it | geckodriver |
| Nightwatch | cannot drive it | geckodriver |
| TestCafe | runs it, with the engine and not the identity | starts it by path, with no command channel |

A run of one of the first three stops at the browser launch. The browser prints a line
that starts with `invisible: the command channel stays closed` and exits, and geckodriver
reports that the process `unexpectedly closed with status 69`.

## What to use instead

| Your tests | Use |
|---|---|
| Python, with Playwright's API | [`InvisiblePlaywright` in pytest fixtures](../stealth-playwright-tests-with-pytest-fixtures.md) |
| Python, with the official Playwright client | [the profile written by the core](../stock-playwright-patched-binary.md) |
| Python, with Selenium's API | [invisible-selenium](https://github.com/oss-invisible/selenium) |
| Python, with Puppeteer's API | [invisible-puppeteer](https://github.com/oss-invisible/puppeteer) |
| Robot Framework | [the Browser library](robot-framework.md) |
| Go, Java, C#, Ruby or Rust, with Playwright's client | [other languages](other-languages.md) |
| An AI agent | [the MCP server](playwright-mcp.md) |

No JavaScript test runner is covered by these pages. The closest route from Node is
[Crawlee](crawlee-js.md), which is a crawler and not a test runner.

## TestCafe

TestCafe can run any browser given a path, through its `path:` provider. No test of this
project drives it. Start it with the environment of the launch plan (`plan.env`), which
the engine reads when it starts; the browser TestCafe starts inherits it.

```bash
uv add invisible-playwright
uv run invisible-playwright fetch
```

```python
# with_engine.py
import shutil
import subprocess
import sys

from invisible_core import build_launch_plan
from invisible_playwright import ensure_binary

plan = build_launch_plan(
    1,
    profile_dir="invisible-profile",
    binary_path=str(ensure_binary()),
    timezone="Asia/Tokyo",
    locale="ja-JP",
)

subprocess.run([shutil.which(sys.argv[1]), *sys.argv[2:]], env=plan.env, check=True)
```

```bash
uv run python with_engine.py npx testcafe "path:/absolute/path/from/invisible-playwright fetch" tests/
```

Run it in a uv project; [the README's install steps](https://github.com/oss-invisible/playwright#install) create one.

**This carries the engine and not the identity.** A search of the TestCafe source
for a Firefox preference mechanism returns nothing: there is no supported way to hand
it a seeded profile, so the browser reports the build's own defaults.

That means every run of the same build looks the same on the same machine that runs
it. For a test suite pointed at your own staging environment, that is fine and you
should not care. For anything where the identity matters, this is the wrong layer: use
one of the options above.

Two things that the client of this project carries are missing too: humanised pointer
motion (the pointer teleports) and the timezone and locale resolved from the proxy exit.
A test suite that runs against a known environment usually needs neither. The reason to
use this engine in a test runner is a realistic rendering and font stack, not evasion;
[what a page can measure about the fonts a machine has](../detect-installed-fonts-javascript.md)
is where the difference between a real one and a container's default shows up.

## Short answers to the questions that lead here

**Can Cypress use this browser?** No, not from version 80. Cypress accepts a custom
Firefox binary and drives it through geckodriver, which this browser does not answer.

**Does WebdriverIO work?** No, not from version 80, for the same reason: a binary given
in `moz:firefoxOptions` is still driven through geckodriver.

**Does Nightwatch work?** No, not from version 80, for the same reason.

**Can TestCafe carry the profile?** No. It starts this browser by path, but a search of
its source finds no supported way to inject Firefox preferences, so you get the build's
own defaults. Fine for a staging suite, wrong wherever identity matters.
