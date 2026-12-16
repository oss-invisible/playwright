"""The Windows version the engine runs under is the one the session declares, and an engine that is not told it refuses to start (Windows only).

The core draws one ``10.0.<build>.<ubr>`` per seed (``invisible_core.windows_version_to_declare``) and hands it to the engine in ``STEALTHFOX_WINDOWS_VERSION``. The engine reads it at the start
of ``wmain`` and writes it where Windows keeps the version of a process (the process environment block, the registry answers of the engine), so Mozilla's own code, which asks the system
(``Services.sysinfo``, ``TelemetryEnvironment``, ``IsWin11OrLater``), reads the declaration and never the host. On Windows, with a seed (``zoom.stealth.fpp.hw_seed`` above 0), an engine that is
given no version, or one that is not ``10.0.<build>.<ubr>``, refuses to start: a browser that does not know which Windows it is must not take the host's. Linux has no such declaration (the engine
does not read the variable there), so these tests are for Windows and are not collected in a row of Linux.

* the refusal, through the core's own launch (``build_launch_plan`` and ``connection.launch``, the road of ``tests/test_juggler_connection.py``): with no version the launch or the first page fails
  and the text says ``STEALTHFOX_WINDOWS_VERSION is not declared``; with a version that has no build and no revision (the core refuses it before the launch, so the test hands it to the binary
  after the core has composed the environment, as a hand launch does) the text says what it was given; with the version of the seed a page opens
  (the positive control: the refusals are not a launch that fails for another reason). No crash reporter is left on the desktop after a refusal.
* what Mozilla reads, through the wrapper (the road of a user): ``Services.sysinfo`` says ``10.0`` and the declared build, the registry reading that ``TelemetryEnvironment`` makes of ``CurrentBuild``
  and ``UBR`` (``TelemetryEnvironment.sys.mjs`` ``_getOSData``) gives the declared build and revision, and the environment's own ``windowsBuildNumber`` is the declared one when Telemetry has built it.
  The seed is one whose declared build is NOT the build of the machine the test runs on, so a version taken from the host cannot pass.

Known-bad: an engine that starts without the declaration (the refusals open a page); an engine that ignores it (``sysinfo`` and the registry say the host's build).
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time

import pytest

from _waits import wait_until

pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(sys.platform != "win32", reason="the engine declares the version of Windows only on Windows: the process environment block is a Windows structure")]

#: The seed of the refusals: any seed does, the engine's gate is "a seed and no declaration".
REFUSAL_SEED = 6023
NAME = "STEALTHFOX_WINDOWS_VERSION"
#: How long a crash reporter that the refusal started would take to show: the window in which NOTHING must happen (a negative wait, named so).
NEGATIVE_REPORTER_WINDOW_S = 6.0


def _reporters():
    import psutil

    found = []
    for process in psutil.process_iter(["name"]):
        try:
            if "crashreporter" in (process.info["name"] or "").lower():
                found.append(process)
        except psutil.Error:
            continue
    return found


def _through_the_core(binary, seed, windows_version, hand_launched_version=None):
    """Launches the engine as the core does for a plan of `seed`, with `windows_version` handed to `launch` (None hands none), and asks for a page.

    `hand_launched_version` (None: not used) is a value the core would refuse before the launch (`invisible_core/windows_version.py` `gfx_spoof_value` raises ValueError, called by
    `_engine_env.compose`). The core then composes the environment with the version of the seed, and this value overwrites `STEALTHFOX_WINDOWS_VERSION` in the environment of the process at
    the last step before it starts (`connection._spawn_windows`), as someone who starts firefox.exe by hand with that environment does. `MOZ_GFX_SPOOF_WINDOWS_VERSION` stays the valid one.

    -> (the text of the failure, or None when a page opened). The engine's refusal is an abort, so it shows as a failed launch or as the pipe closing on the first command: either is the failure."""
    from invisible_core.juggler import connection as conn
    from invisible_core.launch import build_launch_plan

    profile = tempfile.mkdtemp(prefix="windows_version_")
    connection = None
    spawn = conn._spawn_windows

    def spawn_with_the_hand_launched_version(executable, argv, env):
        return spawn(executable, argv, {**env, NAME: hand_launched_version})

    try:
        plan = build_launch_plan(seed, profile_dir=profile, binary_path=binary, timezone="UTC", locale="en-US")
        try:
            with pytest.MonkeyPatch.context() as patch:
                if hand_launched_version is not None:
                    patch.setattr(conn, "_spawn_windows", spawn_with_the_hand_launched_version)
                connection = conn.launch(binary, profile, headless=True, env=plan.env, ready_timeout=60.0, windows_version=windows_version)
            connection.send("Browser.enable", {"attachToDefaultContext": True})
            connection.send("Browser.newPage", {})
            return None
        except Exception as failure:      # noqa: BLE001 - the refusal is the answer; what it says is asserted by the caller
            return str(failure)
    finally:
        if connection is not None:
            connection.close()
        shutil.rmtree(profile, ignore_errors=True)


def _no_reporter_is_started_by(action):
    """Runs `action()` and returns the crash reporters that appeared during it or within the window after it (an empty list is the answer a refusal must give)."""
    before = {p.pid for p in _reporters()}
    result = action()

    def started():
        return [p for p in _reporters() if p.pid not in before]

    def pause():
        time.sleep(0.25)

    wait_until(started, NEGATIVE_REPORTER_WINDOW_S, pause)
    found = started()
    for process in found:                       # never Quit or Restart: that sends a report
        try:
            process.kill()
        except Exception:                       # noqa: BLE001
            pass
    return result, found


def test_the_engine_refuses_to_start_with_no_windows_version_and_leaves_no_crash_reporter(firefox_binary):
    refusal, reporters = _no_reporter_is_started_by(lambda: _through_the_core(firefox_binary, REFUSAL_SEED, None))
    assert refusal is not None, "the engine started and opened a page with %s not declared: it takes the Windows version of the host" % NAME
    assert "STEALTHFOX_WINDOWS_VERSION is not declared" in refusal, "the refusal does not name the missing declaration: %s" % refusal
    assert not reporters, "the refusal opened %d crash reporter process(es)" % len(reporters)


def test_the_engine_refuses_to_start_with_a_windows_version_that_has_no_build_and_no_revision(firefox_binary):
    # Not through the core's `windows_version` argument: the core refuses a malformed value before the launch (`invisible_core/windows_version.py` `gfx_spoof_value`, called by
    # `_engine_env.compose`), so the engine would never be reached. The core composes with the version of the seed and the binary is handed the malformed one after that, as a hand launch is.
    from invisible_core import windows_version_to_declare

    refusal, reporters = _no_reporter_is_started_by(
        lambda: _through_the_core(firefox_binary, REFUSAL_SEED, windows_version_to_declare(REFUSAL_SEED), hand_launched_version="10.0.26200"))
    assert refusal is not None, "the engine started and opened a page with %s=10.0.26200: it accepts a version it cannot declare whole" % NAME
    assert 'STEALTHFOX_WINDOWS_VERSION is "10.0.26200", not 10.0.<build>.<ubr>' in refusal, "the refusal does not say what it was given: %s" % refusal
    assert not reporters, "the refusal opened %d crash reporter process(es)" % len(reporters)


def test_the_engine_starts_and_opens_a_page_with_the_windows_version_of_the_seed(firefox_binary):
    from invisible_core import windows_version_to_declare

    refusal = _through_the_core(firefox_binary, REFUSAL_SEED, windows_version_to_declare(REFUSAL_SEED))
    assert refusal is None, "the engine refused the version the core declares for seed %d (%s): %s" % (REFUSAL_SEED, windows_version_to_declare(REFUSAL_SEED), refusal)


#: Chrome scope, run as an asynchronous script: what Mozilla's own code reads of the system's version. The registry values are read as `TelemetryEnvironment._getOSData` reads them
#: (`WindowsRegistry.readRegKey`, ROOT_KEY_LOCAL_MACHINE, the 64-bit view); the environment's `windowsBuildNumber` is what Telemetry built from them, null when it has not built one.
READ_THE_VERSION_JS = """
const done = arguments[arguments.length - 1];
(async () => {
  const { WindowsRegistry } = ChromeUtils.importESModule("resource://gre/modules/WindowsRegistry.sys.mjs");
  const { TelemetryEnvironment } = ChromeUtils.importESModule("resource://gre/modules/TelemetryEnvironment.sys.mjs");
  const key = Ci.nsIWindowsRegKey;
  const path = "SOFTWARE\\\\Microsoft\\\\Windows NT\\\\CurrentVersion";
  const registry = (name) => WindowsRegistry.readRegKey(key.ROOT_KEY_LOCAL_MACHINE, path, name, key.WOW64_64);
  await TelemetryEnvironment.onInitialized();
  const os = (TelemetryEnvironment.currentEnvironment.system || {}).os || null;
  return JSON.stringify({
    version: String(Services.sysinfo.getProperty("version")),
    build: String(Services.sysinfo.getProperty("build")),
    currentBuild: String(registry("CurrentBuild")),
    ubr: registry("UBR"),
    telemetryBuild: os ? os.windowsBuildNumber : null,
  });
})().then(done, (error) => done(JSON.stringify({error: String(error)})));
"""


def _a_seed_declaring_another_build_than_the_host():
    """The first seed whose declared build is not the build of this machine, so that a version taken from the host cannot pass. A seed is chosen, never a test skipped."""
    from invisible_core import windows_version_to_declare

    host_build = sys.getwindowsversion().build
    for seed in range(1, 1000):
        declared = windows_version_to_declare(seed)
        if int(declared.split(".")[2]) != host_build:
            return seed, declared
    raise AssertionError("no seed of 1..999 declares a build other than the host's %d: the data of the core has one build?" % host_build)


def test_mozilla_reads_the_windows_version_the_session_declares(firefox_binary, monkeypatch):
    import _locale_probe as probe
    import webfont_probe
    from invisible_playwright import InvisiblePlaywright

    seed, declared = _a_seed_declaring_another_build_than_the_host()
    _major, _minor, build, ubr = declared.split(".")
    assert build != str(sys.getwindowsversion().build), "the precondition: the declared build is not the host's"
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome scope below
    marionette = None
    try:
        with InvisiblePlaywright(seed=seed, binary_path=firefox_binary, headless=True, extra_args=probe.MARIONETTE_ARGS, extra_prefs={"marionette.port": 0}) as browser:
            browser.new_page()                                     # Marionette is asked once the first window exists
            marionette = probe.open_chrome(webfont_probe.marionette_active_port())
            answer = json.loads(marionette.call("WebDriver:ExecuteAsyncScript", {"script": READ_THE_VERSION_JS, "args": []})["value"])
    finally:
        if marionette is not None:
            marionette.close()
    assert "error" not in answer, "the chrome script failed: %s" % answer
    where = "seed %d declares %s, the host is build %d: %r" % (seed, declared, sys.getwindowsversion().build, answer)
    assert answer["version"] == "10.0", "Services.sysinfo version. " + where
    assert answer["build"] == build, "Services.sysinfo build. " + where
    assert answer["currentBuild"] == build, "the registry CurrentBuild Telemetry reads. " + where
    assert int(answer["ubr"]) == int(ubr), "the registry UBR Telemetry reads. " + where
    if answer["telemetryBuild"] is not None:
        assert int(answer["telemetryBuild"]) == int(build), "TelemetryEnvironment windowsBuildNumber. " + where
