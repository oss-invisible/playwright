"""A Windows host older than the declared build starts the browser and opens a page (Windows only).

The core draws one ``10.0.<build>.<ubr>`` per seed (``invisible_core.windows_version_to_declare``), of build 26100 or more, and the engine declares it to the page on any host of
Windows 10.0.10240 or later: what the browser calls in Windows follows the build of the host, what a page reads follows the declaration.

What the test does. With the precondition asserted (the real build of the machine, ``sys.getwindowsversion().build``, is below 26100: this file runs on the ``windows-2022`` leg of the row
``wrapper.e2e.host_floor`` and nowhere else), it launches ``InvisiblePlaywright(seed=..., binary_path=..., headless=True)``, opens a page and reads the version a page can see. That the page
reads the same values as on a host of 26100 or later is compared by the job ``same-page`` of ``firefox-launch-matrix.yml``.

Known-bad: the engine that refuses a host below the lowest declared build. There the launch raises with a ``stealth:`` line and no page opens.
"""
from __future__ import annotations

import sys

import pytest

pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(sys.platform != "win32", reason="a host older than the declared build is a Windows fact: Linux has no process environment block and no Windows build")]

#: Any seed does: every seed declares a build of 26100 or more, and the host of this row is below it.
SEED = 6023
#: The lowest build the core declares (Windows 11 24H2).
LOWEST_DECLARED_BUILD = 26100


def test_a_windows_host_below_the_declared_builds_starts_and_opens_a_page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    host_build = sys.getwindowsversion().build
    assert host_build < LOWEST_DECLARED_BUILD, (
        "this test is for a Windows host below build %d (the windows-2022 leg of wrapper.e2e.host_floor); this machine is 10.0.%d" % (LOWEST_DECLARED_BUILD, host_build))

    with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_context().new_page()
        page.goto("about:blank")
        oscpu, user_agent = page.evaluate("[navigator.oscpu, navigator.userAgent]")

    assert oscpu == "Windows NT 10.0; Win64; x64", oscpu
    assert "Windows NT 10.0; Win64; x64" in user_agent, user_agent
