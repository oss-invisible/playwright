---
title: "Using the engine from Go, Java, C#, Ruby and Rust"
description: "The package is Python; the engine is not. The route from another language: Python writes the profile, your binding opens it with its persistent context call."
parent: "Integrations"
nav_order: 8
---

# Using the engine from Go, Java, C#, Ruby and Rust

The engine refuses preferences sent by a client, so `firefoxUserPrefs` (in any binding)
makes the launch fail. The identity has to be in a profile folder before the browser
starts. Python writes that folder; your program opens it with its binding's
`launchPersistentContext` call.

**What is tested.** This project tests that route with the official Python client only
([stock Playwright and the patched binary](../stock-playwright-patched-binary.md)). The
other bindings are not tested here. A binding without a persistent context call is not
supported.

## Step one: write the profile and start your program

Run this in a uv project; [the README's install steps](https://github.com/oss-invisible/playwright#install) create one.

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
    42,
    profile_dir="invisible-profile",
    binary_path=str(ensure_binary()),
    timezone="Asia/Tokyo",
    locale="ja-JP",
)

# your program inherits plan.env, and so does the browser it starts
subprocess.run(["./my-program", str(plan.profile_dir), plan.binary], env=plan.env, check=True)
```

The environment is part of the recipe: the engine needs what is in `plan.env`, not only the
profile. Rebuild the profile whenever you upgrade the package.

## Step two: open the folder

In your program, call `launchPersistentContext` with the two paths it received:

- the user data directory is the profile folder;
- the executable path is the binary;
- headless is off, so a Linux server needs a display, for example `xvfb-run`;
- the default viewport is off.

**The browser's own headless mode is not supported for normal use.** In it Firefox draws without a window and builds a
screen of its own, so a page reads a screen of 1366x768 instead of the one the preferences declare. Launch it with a
window. To keep the window out of sight, give it a display of its own (on Linux, `xvfb-run` in front of the command),
or use the Python wrapper, whose `headless=True` means exactly that: a normal window on a hidden surface.

Use the Playwright 1.61 line of your binding; see
[protocol drift](../playwright-protocol-drift.md).

## What you give up outside the wrapper

- **A proxy.** `build_launch_plan` refuses one. A proxy needs `InvisiblePlaywright(proxy=...)`.
- **Humanised pointer motion.** The paths are drawn by this package's client.
- **The pin check.** Nothing verifies that the binary matches the profile you built.

When the choice is open, Python with `InvisiblePlaywright` gets all three.

## Short answers to the questions that lead here

**Can I use this from Go, Java, C# or Ruby?** Through a profile written by Python and your
binding's persistent context. This project has tested that call only from Python.

**Can I pass `firefoxUserPrefs`?** No. The engine refuses it.

**Do I still need Python?** Yes, to get the binary and to write the profile.

**Can I set a proxy?** Not on this route.
