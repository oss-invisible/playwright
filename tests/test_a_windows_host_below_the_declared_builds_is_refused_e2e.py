"""A Windows host below the lowest build the core declares is refused at the launch, with a line that names both builds (Windows only).

The core draws one ``10.0.<build>.<ubr>`` per seed (``invisible_core.windows_version_to_declare``), with a build of 26100, 26200 or 26300 (Windows 11 24H2, 25H2, 26H2), and the engine writes it
into the process environment block at the start of ``wmain``. Firefox, and the Windows libraries it loads, choose what to call in Windows from that build: at the first window, a build of 22621 or more makes Firefox load the Windows App SDK, which a
Windows Server 2022 host cannot run, and the process ends with 0xE0464645. So on a host whose real build is below 26100 (Windows 10, Windows Server 2022, Windows 11 up to 23H2) the process would run with a version it was not made for. The engine refuses that host at the launch: the client raises while it launches, with
``stealth: STEALTHFOX_WINDOWS_VERSION declares 10.0.<declared>, but this host runs Windows 10.0.<host>, below 10.0.26100, the lowest build the core declares``, and no browser is left running.

What the test does. With the precondition asserted (the real build of the machine, ``sys.getwindowsversion().build``, which Python reads from the system and the engine does not touch, is below 26100:
this file runs on the ``windows-2022`` leg of the row ``wrapper.e2e.host_floor`` and nowhere else), it reads the version the core declares for a fixed seed, launches
``InvisiblePlaywright(seed=..., binary_path=..., headless=True)`` and asks for a page, all inside ``pytest.raises`` of the client's ``Error``. It asserts on the text of that error: it carries
``stealth:``, the declared build and the build of the host, and it does not carry the exit code 3762701893.

What it proves: the launch is refused with a line that names both builds, never a browser that ends at its first page.

Known-bad: the engine that does not refuse the host. On candidate run 49904706997 of the series (job 153843701958, windows-2022) the launch succeeded and the browser died at the first
``new_page`` with exit code 3762701893 (0xE0464645): ``Browser.new_page: Browser.newPage: the pipe closed: the browser exited with code 3762701893``. The text then has no ``stealth:`` and no build,
so every assertion about the text is red, and so is the exit code that must not be there.
"""
from __future__ import annotations

import sys

import pytest

pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(sys.platform != "win32", reason="the build of Windows the engine refuses is a Windows fact: Linux has no process environment block and no Windows build")]

#: Any seed does: every seed declares a build of 26100 or more, and the host of this row is below it.
SEED = 6023
#: The lowest build the core declares (Windows 11 24H2).
LOWEST_DECLARED_BUILD = 26100
#: The exit code (0xE0464645) of the browser that died at its first page on the engine that does not refuse the host.
OLD_ENGINE_EXIT_CODE = "3762701893"


def test_a_windows_host_below_the_declared_builds_is_refused_at_the_launch_naming_both_builds(firefox_binary):
    from invisible_core import windows_version_to_declare
    from invisible_playwright import InvisiblePlaywright
    from invisible_playwright._pw._impl._errors import Error

    host_build = sys.getwindowsversion().build
    assert host_build < LOWEST_DECLARED_BUILD, (
        "this test is for a Windows host below build %d (the windows-2022 leg of wrapper.e2e.host_floor); this machine is 10.0.%d" % (LOWEST_DECLARED_BUILD, host_build))

    declared = windows_version_to_declare(SEED)
    declared_build = int(declared.split(".")[2])
    assert declared_build >= LOWEST_DECLARED_BUILD, "the core declared %s, below the lowest build it declares" % declared

    with pytest.raises(Error) as refused:
        with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True) as browser:
            browser.new_context().new_page()

    text = str(refused.value)
    assert "stealth:" in text, "the error is not the engine's own refusal (no `stealth:` line): %s" % text
    assert "10.0.%d" % declared_build in text, "the error does not name the declared build 10.0.%d: %s" % (declared_build, text)
    assert "10.0.%d" % host_build in text, "the error does not name the build of the host 10.0.%d: %s" % (host_build, text)
    assert OLD_ENGINE_EXIT_CODE not in text, "the browser started and died at its first page with exit code %s instead of being refused at the launch: %s" % (OLD_ENGINE_EXIT_CODE, text)
