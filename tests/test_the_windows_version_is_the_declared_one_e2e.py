"""The Windows version the engine runs under is the one the session declares, and an engine that is not told it refuses to start (Windows only).

The core draws one ``10.0.<build>.<ubr>`` per seed (``invisible_core.windows_version_to_declare``) and hands it to the engine in ``STEALTHFOX_WINDOWS_VERSION``. The engine reads it at the start
of ``wmain`` and writes it where Windows keeps the version of a process (the process environment block, the registry answers of the engine), so Mozilla's own code, which asks the system
(``Services.sysinfo``, ``TelemetryEnvironment``, ``IsWin11OrLater``), reads the declaration and never the host. On Windows, with a seed (``zoom.stealth.fpp.hw_seed`` above 0), an engine that is
given no version, or one that is not ``10.0.<build>.<ubr>``, refuses to start: a browser that does not know which Windows it is must not take the host's. Linux has no such declaration (the engine
does not read the variable there), so these tests are for Windows and are not collected in a row of Linux.

* the refusal, through the core's own launch (``build_launch_plan`` and ``connection.launch``, the road of ``tests/test_juggler_connection.py``): with no version the launch or the first page fails
  and the text says ``STEALTHFOX_WINDOWS_VERSION is not declared``; with a version that has no build and no revision (the core refuses it before the launch, so the test hands it to the binary
  after the core has composed the environment, as a hand launch does) the text says what it was given; with the version of the seed a page opens
  (the positive control: the refusals are not a launch that fails for another reason). No crash reporter of the launch is left on the desktop after a refusal: the machine is shared with other
  browsers, so what counts is a reporter that is IN THE JOB the core made for this launch (or the child of a `WerFault.exe` that names a pid of it), and every reporter born on the machine in the
  window is printed with the reason it was or was not counted. The count is proved to see a reporter of the launch by one the test itself starts: the engine's own `crashreporter.exe`, with the command line Mozilla gives it, put in the job of the launch.
  Then the engine is crashed: every reporter its main process starts must be counted. That a crash of Firefox starts a reporter at all is no promise of anyone (`LaunchProgram` of
  `nsExceptionHandler.cpp` ignores what `CreateProcess` says), no page can read it and the product runs with the crash reporter off: a crash that starts none is printed, not red. Run
  51227324456 saw that in 55 of 2680 crashes, in two families (A: dump, extra and event written, exit 1, no reporter born; B: a dump of 0 bytes and the main process still alive, which the test
  ends with its whole tree); the cause, inside Mozilla's code, is not proved. The job's own accounting (`TotalProcesses`, `_JobOfTheLaunch.born`) is read once as a diagnosis, with the route
  (`crash_reporter_route`, also in the junit), how the main process ended and what the crash left in the crash-report folders.
* what Mozilla reads, through the wrapper (the road of a user): ``Services.sysinfo`` says ``10.0`` and the declared build, the registry reading that ``TelemetryEnvironment`` makes of ``CurrentBuild``
  and ``UBR`` (``TelemetryEnvironment.sys.mjs`` ``_getOSData``) gives the declared build and revision, and the environment's own ``windowsBuildNumber`` is the declared one when Telemetry has built it.
  The seed is one whose declared build is NOT the build of the machine the test runs on, so a version taken from the host cannot pass.

Known-bad: an engine that starts without the declaration (the refusals open a page); an engine that ignores it (``sysinfo`` and the registry say the host's build).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

import pytest

from _waits import wait_until

pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(sys.platform != "win32", reason="the engine declares the version of Windows only on Windows: the process environment block is a Windows structure")]

#: The seed of the refusals: any seed does, the engine's gate is "a seed and no declaration".
REFUSAL_SEED = 6023
NAME = "STEALTHFOX_WINDOWS_VERSION"
#: How long a crash reporter that the refusal started would take to show: the window in which NOTHING must happen (a negative wait, named so).
NEGATIVE_REPORTER_WINDOW_S = 6.0
#: How long a crash reporter that a forced crash must start is waited for: the deadline of a wait for an event that is expected (the wait ends when it comes).
POSITIVE_REPORTER_DEADLINE_S = 60.0
#: Seconds between two looks at the machine (one pass over its processes) and between two looks at the job.
LOOK_EVERY_S = 0.25

#: Every process of the crash-reporting family that the test lists, whoever's it is; the first two are the ones that can be the launch's own and are counted, the last one is the
#: Windows Error Reporting host that `mozwer.dll` hands a crash to, and it is only listed and used to tell whose a reporter is.
THE_LAUNCHS_CANDIDATES = ("crashreporter.exe", "crashhelper.exe")
THE_FAMILY = THE_LAUNCHS_CANDIDATES + ("werfault.exe",)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_SYNCHRONIZE = 0x100000
STILL_ACTIVE = 259
JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
CREATE_SUSPENDED = 0x4
DETACHED_PROCESS = 0x8                                    # no console, so no conhost.exe is born in the job beside the process
PROCESS_CREATE_THREAD_AND_FRIENDS = 0x2 | 0x400 | 0x8 | 0x20 | 0x10      # CREATE_THREAD, QUERY_INFORMATION, VM_OPERATION, VM_WRITE, VM_READ
JOB_OBJECT_BASIC_PROCESS_ID_LIST = 3


class _KernelOfTheTest:
    """The few kernel32 calls the count needs, with their argument types (a 64-bit handle is never an `int` for ctypes)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.OpenProcess.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        k.IsProcessInJob.argtypes = (wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL))
        k.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
        k.TerminateJobObject.argtypes = (wintypes.HANDLE, ctypes.c_uint)
        k.CreateRemoteThread.argtypes = (wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
        k.CreateRemoteThread.restype = wintypes.HANDLE
        k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k.WaitForSingleObject.restype = wintypes.DWORD
        self.k = k


class _JobOfTheLaunch:
    """A handle of the test's own to the job object the core made for ONE launch (`invisible_core.process.EngineJob`), duplicated at the spawn.

    The core closes its handle when the launch is over, and a job nobody holds is gone with its membership; this duplicate keeps the job open for the whole observation, so that
    `IsProcessInJob` can be asked of a crash reporter seen at any time, also after the engine died, and the answer never depends on a parent that is still alive. Closing the core's
    handle no longer ends the tree (the job ends a tree when its LAST handle closes), so `end` terminates the job explicitly."""

    def __init__(self, core_handle):
        import _winapi

        me = _winapi.GetCurrentProcess()
        self.handle = _winapi.DuplicateHandle(me, int(core_handle), me, 0, False, _winapi.DUPLICATE_SAME_ACCESS)
        self._kernel = _KernelOfTheTest().k

    def pids(self):
        import ctypes
        import struct

        slots = 64
        while self.handle:
            size = 8 + slots * ctypes.sizeof(ctypes.c_size_t)
            buffer = ctypes.create_string_buffer(size)
            ok = self._kernel.QueryInformationJobObject(self.handle, JOB_OBJECT_BASIC_PROCESS_ID_LIST, buffer, size, None)
            assigned, listed = struct.unpack_from("II", buffer, 0)
            if ok:
                return list(struct.unpack_from("@%dN" % listed, buffer, 8))
            if assigned <= slots:
                return []
            slots = assigned + 16
        return []

    def born(self):
        """-> (TotalProcesses, ActiveProcesses) of the job: how many processes were EVER put in it and how many are in it now, or None when the duplicate is closed.

        The numbers come from `JobObjectBasicAccountingInformation`, which the kernel keeps itself: a process that lived a few milliseconds is in `TotalProcesses`, while the list of pids
        (`pids`) is what a look at one moment finds, and a process that was born and gone between two looks is not in any list."""
        import ctypes
        import struct

        if not self.handle:
            return None
        # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION: four LARGE_INTEGER (32 bytes), then TotalPageFaultCount, TotalProcesses, ActiveProcesses, TotalTerminatedProcesses (4 bytes each).
        buffer = ctypes.create_string_buffer(48)
        if not self._kernel.QueryInformationJobObject(self.handle, JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION, buffer, 48, None):
            raise ctypes.WinError(ctypes.get_last_error())
        _, total, active, _ = struct.unpack_from("IIII", buffer, 32)
        return total, active

    def contains(self, pid):
        """Whether the process `pid` is in the job right now (False when it cannot be opened: it is gone)."""
        import ctypes
        from ctypes import wintypes

        process = self._kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not process:
            return False
        try:
            inside = wintypes.BOOL(0)
            return bool(self._kernel.IsProcessInJob(process, self.handle, ctypes.byref(inside))) and bool(inside.value)
        finally:
            self._kernel.CloseHandle(process)

    def end(self):
        """Ends every process still in the job and closes the duplicate."""
        handle, self.handle = self.handle, None
        if handle:
            self._kernel.TerminateJobObject(handle, 1)
            self._kernel.CloseHandle(handle)


class _Observation:
    """What the crash-reporting processes of the machine were during one launch, and which of them are the launch's own.

    The machine is shared: the suite runs four workers, each with browsers of its own, and a crash reporter that shows up is not necessarily this launch's (candidate run 49951965644,
    `suite.windows.3`: a `crashreporter.exe` half a second after the refusal; whose it was is not proven). So the test counts only what is the launch's by a fact that does not depend on
    a parent still being alive:

    * the process is IN THE JOB of the launch (`IsProcessInJob`, asked with the duplicate of the job taken at the spawn): the core creates the engine in a job of its own, with no breakaway,
      so every process of the engine's tree is in it; or
    * its parent, recorded when the process was first seen, is a `WerFault.exe` whose command line names with `-p` the pid of a process that was in the job (the tree's pids are recorded
      from the job while it runs): with `mozwer.dll` a crash can reach a reporter through Windows Error Reporting, which starts it from outside the job.

    Everything of that family born on the machine while the observation runs is listed with its reason (`render`), counted or not, so a red run says whose a reporter was."""

    def __init__(self):
        self._lock = threading.RLock()
        self._job = None
        #: The launch has no job (the core could not make one): nothing can be said to be the launch's.
        self.no_job = False
        #: pid -> (name, command line, ppid) of every process the job listed.
        self.tree = {}
        #: (pid, creation time) -> what was seen of a process of the family when it was first seen.
        self.seen = {}
        self._before = set()
        self._began = time.time()
        self.spawned_at = None
        self.desktop = None
        self.crash_reporting = False
        self.errors = []
        self._stop = threading.Event()
        self._thread = None

    # -- the launch --------------------------------------------------------
    def adopt(self, process):
        """Called by the spawn with the process the core made: takes the duplicate of its job. Never raises (it runs inside the core's launch)."""
        try:
            job = getattr(process, "job", None)
            if job is None or not getattr(job, "handle", None):
                self.no_job = True
                return
            with self._lock:
                self._job = _JobOfTheLaunch(job.handle)
                self.spawned_at = time.time()
                self.tree[int(process.pid)] = ("(the process the spawn returned)", "", None)
        except Exception as failure:      # noqa: BLE001 - recorded, and the verdict says so
            self.errors.append("taking the job of the launch: %r" % (failure,))
            self.no_job = True

    # -- looking -----------------------------------------------------------
    def _family(self):
        import psutil

        # The names come from one snapshot of the machine; the creation time (which opens the process, and costs seconds on a cold machine) is asked of the family only.
        found = []
        for process in psutil.process_iter(["pid", "ppid", "name"]):
            try:
                name = (process.info["name"] or "").lower()
                if name in THE_FAMILY:
                    process.info["create_time"] = process.create_time()
                    found.append((process, name))
            except psutil.Error:
                continue
        return found

    def _sample_the_tree(self):
        import psutil

        job = self._job
        if job is None:
            return
        for pid in job.pids():
            if pid in self.tree and self.tree[pid][1]:
                continue
            try:
                process = psutil.Process(pid)
                self.tree[pid] = (process.name(), " ".join(process.cmdline()), process.ppid())
            except psutil.Error:
                self.tree.setdefault(pid, ("(gone before it was read)", "", None))

    def _first_sight(self, process, name):
        import psutil

        record = {"process": process, "pid": process.pid, "name": name, "ppid": process.info["ppid"], "created": process.info["create_time"],
                  "at": time.time(), "cmdline": "(unreadable)", "parent": "(gone)", "parent_cmdline": "", "parent_pid_in_wer": None, "reason": None, "not_counted": ""}
        try:
            record["cmdline"] = " ".join(process.cmdline())
        except psutil.Error as failure:
            record["cmdline"] = "(unreadable: %s)" % type(failure).__name__
        parent_pid = record["ppid"]
        earlier = [r for r in self.seen.values() if r["pid"] == parent_pid and r["name"] == "werfault.exe"]
        if earlier:                                                    # the WerFault was seen before it ended: its command line is known
            record["parent"], record["parent_cmdline"] = "WerFault.exe", earlier[0]["cmdline"]
        else:
            try:
                parent = psutil.Process(parent_pid)
                if parent.create_time() <= (record["created"] or 0.0) + 1.0:     # a pid reused after the real parent ended is not a parent
                    record["parent"], record["parent_cmdline"] = parent.name(), " ".join(parent.cmdline())
            except psutil.Error:
                pass
        return record

    def _why_ours(self, record):
        """The reason a process is the launch's own, or None. Asked again on every look until it holds: the tree of pids grows while the engine starts."""
        if record["name"] not in THE_LAUNCHS_CANDIDATES or self._job is None:
            return None
        try:
            alive = record["process"].is_running()
        except Exception:      # noqa: BLE001
            alive = False
        if alive and self._job.contains(record["pid"]):
            return "in the job of the launch (IsProcessInJob)"
        if alive and record["process"].is_running():                   # still alive after the job said no: it is outside the job, not gone before it could be asked
            record["outside_the_job"] = True
        if record["parent"].lower() == "werfault.exe":
            named = re.search(r"(?:^|\s)-p\s+(\d+)", record["parent_cmdline"])
            if named and int(named.group(1)) in self.tree:
                return "child of a WerFault.exe whose -p names pid %s, which was in the job of the launch" % named.group(1)
        return None

    def look(self):
        """One pass over the machine: records every process of the family born since the observation began, and returns the ones that are the launch's own."""
        with self._lock:
            self._sample_the_tree()
            for process, name in self._family():
                key = (process.pid, process.info["create_time"])
                if key in self._before:
                    continue
                if key not in self.seen:
                    self.seen[key] = self._first_sight(process, name)
                record = self.seen[key]
                if record["reason"] is None:
                    record["reason"] = self._why_ours(record)
            return self.ours()

    def ours(self):
        with self._lock:
            return [r for r in self.seen.values() if r["reason"] is not None]

    def born(self):
        """(TotalProcesses, ActiveProcesses) of the job of the launch (`_JobOfTheLaunch.born`), or None when the launch has no job or it is ended."""
        job = self._job
        return job.born() if job is not None else None

    def _looking(self):
        while not self._stop.wait(LOOK_EVERY_S):
            try:
                self.look()
            except Exception as failure:      # noqa: BLE001 - recorded; the verdict prints it
                self.errors.append("a look at the machine: %r" % (failure,))

    # -- the end -----------------------------------------------------------
    def __enter__(self):
        self._before = {(p.pid, p.info["create_time"]) for p, _ in self._family()}
        self._thread = threading.Thread(target=self._looking, name="crash-reporters-observer", daemon=True)
        self._thread.start()
        return self

    def kill_ours(self):
        """Ends the reporters that are the launch's own (never Quit or Restart: that sends a report). A reporter of another launch is left to its owner."""
        for record in self.ours():
            try:
                record["process"].kill()
            except Exception:      # noqa: BLE001 - gone
                pass

    def __exit__(self, *_):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5.0)
        with self._lock:
            try:
                self.look()
            except Exception as failure:      # noqa: BLE001
                self.errors.append("the last look: %r" % (failure,))
            self.kill_ours()
            if self._job is not None:
                self._job.end()
                self._job = None

    # -- the record --------------------------------------------------------
    def render(self):
        """Every crash-reporting process born on the machine during the observation, one block each: whose it was taken to be, and why."""
        stamp = lambda moment: time.strftime("%H:%M:%S", time.localtime(moment)) + (".%03d" % (int(moment * 1000) % 1000))      # noqa: E731
        lines = ["crash-reporting processes born on the machine during the observation (%d); the launch: spawned %s, hidden desktop %s, crash reporting %s, tree pids seen %s"
                 % (len(self.seen), stamp(self.spawned_at) if self.spawned_at else "never", self.desktop or "none",
                    "enabled" if self.crash_reporting else "disabled by the core",
                    ", ".join("%d=%s" % (pid, info[0]) for pid, info in sorted(self.tree.items())) or "none")]
        if self.no_job:
            lines.append("  the launch has NO JOB: nothing can be said to be its own")
        for error in self.errors:
            lines.append("  observer error: " + error)
        for record in sorted(self.seen.values(), key=lambda r: r["at"]):
            verdict = "COUNTED as the launch's own: " + record["reason"] if record["reason"] else "NOT counted: " + (
                "a %s is not one a launch can own" % record["name"] if record["name"] not in THE_LAUNCHS_CANDIDATES
                else "not in the job of the launch and not a child of a WerFault for its tree")
            created = stamp(record["created"]) if record["created"] else "unknown"
            lines.append("  pid %d %s, started %s, first seen %+.2fs after the spawn, ppid %s (%s%s), command line: %s -> %s" % (
                record["pid"], record["name"], created, record["at"] - (self.spawned_at or self._began), record["ppid"], record["parent"],
                (": " + record["parent_cmdline"]) if record["parent_cmdline"] else "", record["cmdline"], verdict))
        return "\n".join(lines)


def _through_the_core(binary, seed, windows_version, hand_launched_version=None, observation=None, crash_reporting=False, hidden_desktop=None, while_running=None):
    """Launches the engine as the core does for a plan of `seed`, with `windows_version` handed to `launch` (None hands none), and asks for a page.

    `hand_launched_version` (None: not used) is a value the core would refuse before the launch (`invisible_core/windows_version.py` `gfx_spoof_value` raises ValueError, called by
    `_engine_env.compose`). The core then composes the environment with the version of the seed, and this value overwrites `STEALTHFOX_WINDOWS_VERSION` in the environment of the process at
    the last step before it starts (`connection._spawn_windows`), as someone who starts firefox.exe by hand with that environment does. `MOZ_GFX_SPOOF_WINDOWS_VERSION` stays the valid one.

    `observation` (None: none) is given the process the spawn returns, so that it takes the duplicate of its job (the wrapper of the spawn is installed whatever the other arguments are).
    `crash_reporting` takes `MOZ_CRASHREPORTER_DISABLE` out of the environment of this one launch (the core writes it into every launch) and points the reporter's address at a closed port, so
    that a crash opens a reporter that can send nothing. `hidden_desktop` (a `make_virtual_display()` object) puts the engine, and so whatever window its reporter shows, on that desktop.
    `while_running(connection)` runs once the page is open, before the connection is closed.

    -> (the text of the failure, or None when a page opened). The engine's refusal is an abort, so it shows as a failed launch or as the pipe closing on the first command: either is the failure."""
    from invisible_core._udp_exit import launch_proxy_command
    from invisible_core.juggler import connection as conn
    from invisible_core.launch import build_launch_plan

    profile = tempfile.mkdtemp(prefix="windows_version_")
    if observation is not None:
        observation.profile = profile      # read by a test while the launch is open: the profile is removed when it ends
    connection = None
    spawn = conn._spawn_windows

    def spawn_and_note(executable, argv, env):
        env = dict(env)
        if hand_launched_version is not None:
            env[NAME] = hand_launched_version
        if crash_reporting:
            env.pop("MOZ_CRASHREPORTER_DISABLE", None)
            env["MOZ_CRASHREPORTER_URL"] = "http://127.0.0.1:9/"
        if hidden_desktop is not None:
            env.update(hidden_desktop.launch_env())
        if observation is not None:
            observation.crash_reporting = crash_reporting
            observation.desktop = env.get("INVPW_DESKTOP")
        started = spawn(executable, argv, env)
        if observation is not None:
            observation.adopt(started[2])
        return started

    try:
        plan = build_launch_plan(seed, profile_dir=profile, binary_path=binary, timezone="UTC", locale="en-US")
        try:
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(conn, "_spawn_windows", spawn_and_note)
                connection = conn.launch(binary, profile, headless=True, env=plan.env, ready_timeout=60.0, proxy_command=launch_proxy_command(None, exit=None), windows_version=windows_version)
            connection.send("Browser.enable", {"attachToDefaultContext": True})
            connection.send("Browser.newPage", {})
            if while_running is not None:
                while_running(connection)
            return None
        except Exception as failure:      # noqa: BLE001 - the refusal is the answer; what it says is asserted by the caller
            return str(failure)
    finally:
        if connection is not None:
            connection.close()
        shutil.rmtree(profile, ignore_errors=True)


def _the_launchs_reporters(observation, window_s):
    """Looks at the machine until a crash reporter that is the launch's own shows or `window_s` passes, and returns the ones that are. The record is printed whatever the answer."""
    def pause():
        time.sleep(0.25)

    wait_until(observation.look, window_s, pause)
    found = observation.look()
    print(observation.render())
    return found


def _a_refusal_leaves_no_reporter(binary, windows_version, hand_launched_version=None):
    """The refusal through the core's own launch -> (the text of the failure, the crash reporters of this launch, the record of what the machine had)."""
    with _Observation() as seen:
        refusal = _through_the_core(binary, REFUSAL_SEED, windows_version, hand_launched_version=hand_launched_version, observation=seen)
        reporters = _the_launchs_reporters(seen, NEGATIVE_REPORTER_WINDOW_S)
        record = seen.render()
        assert not seen.no_job, "the launch has no job object, so the crash reporters cannot be told apart by it. " + record
    return refusal, reporters, record


def test_the_engine_refuses_to_start_with_no_windows_version_and_leaves_no_crash_reporter(firefox_binary):
    refusal, reporters, record = _a_refusal_leaves_no_reporter(firefox_binary, None)
    assert refusal is not None, "the engine started and opened a page with %s not declared: it takes the Windows version of the host" % NAME
    assert "STEALTHFOX_WINDOWS_VERSION is not declared" in refusal, "the refusal does not name the missing declaration: %s" % refusal
    assert not reporters, "the refusal opened %d crash reporter process(es) of its own (the machine is shared: the others are listed, not counted)\n%s" % (len(reporters), record)


def test_the_engine_refuses_to_start_with_a_windows_version_that_has_no_build_and_no_revision(firefox_binary):
    # Not through the core's `windows_version` argument: the core refuses a malformed value before the launch (`invisible_core/windows_version.py` `gfx_spoof_value`, called by
    # `_engine_env.compose`), so the engine would never be reached. The core composes with the version of the seed and the binary is handed the malformed one after that, as a hand launch is.
    from invisible_core import windows_version_to_declare

    refusal, reporters, record = _a_refusal_leaves_no_reporter(firefox_binary, windows_version_to_declare(REFUSAL_SEED), hand_launched_version="10.0.26200")
    assert refusal is not None, "the engine started and opened a page with %s=10.0.26200: it accepts a version it cannot declare whole" % NAME
    assert 'STEALTHFOX_WINDOWS_VERSION is "10.0.26200", not 10.0.<build>.<ubr>' in refusal, "the refusal does not say what it was given: %s" % refusal
    assert not reporters, "the refusal opened %d crash reporter process(es) of its own (the machine is shared: the others are listed, not counted)\n%s" % (len(reporters), record)


def _the_main_process_of(observation):
    """The pid of the engine's main process: a `firefox.exe` of the launch's tree that is not a `-contentproc` and has one, else the newest one that is none (the launcher stub exits)."""
    import psutil

    mains = []
    for pid in list(observation.tree):
        try:
            process = psutil.Process(pid)
            if process.name().lower() == "firefox.exe" and "-contentproc" not in process.cmdline() and process.is_running():
                mains.append(process)
        except psutil.Error:
            continue
    parents = {int(info[2]) for info in observation.tree.values() if info[2] is not None and "-contentproc" in info[1]}
    mains.sort(key=lambda p: (p.pid in parents, p.create_time()))
    assert mains, "no main process of the engine in its tree: %r" % observation.tree
    return mains[-1].pid


def _crash(pid):
    """Starts a thread of process `pid` at `kernel32!DebugBreak`: an int3 with no debugger attached, which Firefox's crash handler takes as a crash of its own (a thread started at an
    address nobody mapped did NOT crash the engine, measured: it stayed up). kernel32 is mapped at one address in every process of a boot, so the address here is the one there."""
    import ctypes

    kernel = _KernelOfTheTest().k
    process = kernel.OpenProcess(PROCESS_CREATE_THREAD_AND_FRIENDS, False, pid)
    assert process, "OpenProcess(%d) failed: %s" % (pid, ctypes.WinError(ctypes.get_last_error()))
    try:
        thread = kernel.CreateRemoteThread(process, None, 0, ctypes.cast(kernel.DebugBreak, ctypes.c_void_p), None, 0, None)
        assert thread, "CreateRemoteThread in %d failed: %s" % (pid, ctypes.WinError(ctypes.get_last_error()))
        kernel.CloseHandle(thread)
    finally:
        kernel.CloseHandle(process)


def _a_crash_report(record):
    """Whether a counted process is the reporter of a CRASH: `crashreporter.exe <minidump>.dmp`. The engine also runs `crashreporter.exe --ping-cleanup` at a shutdown when reporting is on."""
    return record["name"] == "crashreporter.exe" and ".dmp" in record["cmdline"].lower()


def _the_reporters_not_counted(records, main_pid):
    """The reporters of a crash that the main process `main_pid` started, that were alive and outside the job of the launch when it was asked, and that the count did not take as the
    launch's own. None started at all is none missed; a reporter gone before the job could be asked about it is listed by the record and is not one."""
    return [r for r in records if _a_crash_report(r) and r["ppid"] == main_pid and r["reason"] is None and r.get("outside_the_job")]


def _a_reporter_the_test_starts(binary, job, directory):
    """The engine's own `crashreporter.exe` with the command line Mozilla's `LaunchProgram` gives it (the minidump, here a made-up file), created suspended and put in the job `job`:
    it is a process of the job with that name and that command line, and it runs no instruction, so it shows no window and writes and sends nothing. -> its `Popen`."""
    reporter = os.path.join(os.path.dirname(binary), "crashreporter.exe")
    dump = os.path.join(str(directory), "%s.dmp" % uuid.uuid4())
    with open(dump, "wb") as made_up:
        made_up.write(b"MDMP")
    process = subprocess.Popen('"%s" "%s"' % (reporter, dump), creationflags=CREATE_SUSPENDED, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _put_in_the_job(job, process)
    except Exception:
        process.kill()
        raise
    return process


def _the_crash_folders():
    """The two folders of the user's profile of the crash reporter where a crash leaves files: the pending reports (the `.dmp` and its `.extra`) and the events (one file per crash, written
    before the reporter is started)."""
    base = os.path.join(os.environ.get("APPDATA", ""), "Mozilla", "Firefox", "Crash Reports")
    return os.path.join(base, "pending"), os.path.join(base, "events")


def _the_crash_files():
    """path -> size of every file in the two folders of `_the_crash_folders` now."""
    found = {}
    for folder in _the_crash_folders():
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            path = os.path.join(folder, name)
            try:
                if os.path.isfile(path):
                    found[path] = os.path.getsize(path)
            except OSError:
                continue
    return found


def _the_dumps_and_events(profile):
    """path -> size of what a crash can write: the crash events and minidumps of the launch's profile, the two folders of the user's Crash Reports, and the `.dmp` and `.extra` of the temp
    directory. Read while the launch is open (its profile is removed when it ends). Diagnosis only: the other workers of the machine write in the shared folders too."""
    found = {}
    roots = [os.path.join(profile, "crashes"), os.path.join(profile, "minidumps"), *_the_crash_folders()]
    paths = [os.path.join(folder, name) for root in roots for folder, _, names in os.walk(root) for name in names]
    temp = tempfile.gettempdir()
    paths += [os.path.join(temp, name) for name in os.listdir(temp) if name.lower().endswith((".dmp", ".extra"))]
    for path in paths:
        try:
            found[path] = os.path.getsize(path)
        except OSError:
            continue
    return found


def _the_processes_of_the_job(seen):
    """The processes alive in the job of the launch now, as `pid=name<parent` (`content` for a `-contentproc`)."""
    import psutil

    listed = []
    for pid in (seen._job.pids() if seen._job is not None else []):
        try:
            process = psutil.Process(pid)
            listed.append("%d=%s<%d%s" % (pid, process.name(), process.ppid(), " content" if "-contentproc" in process.cmdline() else ""))
        except psutil.Error:
            listed.append("%d=(gone)" % pid)
    return ", ".join(sorted(listed)) or "none"


def _forget_the_reports_of(records):
    """Removes what the forced crash left in the pending reports of the user's profile of the crash reporter (the engine writes it there; the profile of the launch is removed by the test, these are
    not): the `.dmp` and `.extra` named by the id on the command line of the reporters that were seen as the launch's own, and NOTHING else. When no reporter was seen no dump id of this launch is
    known, so nothing is removed (the suite runs 4 workers under one user profile, and a file of another test is its own proof); `_what_the_crash_left` says so."""
    pending = _the_crash_folders()[0]
    for record in records:
        found = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.dmp", record["cmdline"], re.IGNORECASE)
        for extension in ("dmp", "extra"):
            if found:
                try:
                    os.remove(os.path.join(pending, "%s.%s" % (found.group(1), extension)))
                except OSError:
                    pass


def _the_main_is_gone(handle):
    """Whether the process behind `handle` has ended (a handle opened with SYNCHRONIZE; None, not opened, is not known to be gone)."""
    return bool(handle) and _KernelOfTheTest().k.WaitForSingleObject(handle, 0) == 0


def _exit_code_of(handle):
    """What the main process exited with, as text: the code, or `still alive`, or `unknown` when its handle could not be opened."""
    import ctypes
    from ctypes import wintypes

    if not handle:
        return "unknown (the handle of the main process could not be opened)"
    code = wintypes.DWORD(0)
    if not _KernelOfTheTest().k.GetExitCodeProcess(handle, ctypes.byref(code)):
        return "unknown (GetExitCodeProcess failed: %s)" % ctypes.WinError(ctypes.get_last_error())
    return "still alive" if code.value == STILL_ACTIVE else "0x%08X" % code.value


def _a_reporter_was_seen(seen, state):
    """Whether a look at the machine saw a crash reporter of the launch since `state` was taken just before the crash: a `crashreporter.exe` with a minidump on its command line that is the
    launch's own (in the job: route `sampled-in-job`; the child of a WerFault of a pid of the job: `sampled-child-of-werfault`). This is the verdict, as it always was; it is the only reading the
    wait ends on."""
    seen.look()
    if "main_gone_after_s" not in state and "crashed_at" in state and _the_main_is_gone(state.get("main")):
        state["main_gone_after_s"] = round(time.monotonic() - state["crashed_at"], 2)
    reports = [r for r in seen.ours() if _a_crash_report(r) and r["pid"] != state.get("stand_in")]
    if reports:
        state["route"] = "sampled-in-job" if any(r["reason"].startswith("in the job") for r in reports) else "sampled-child-of-werfault"
    return bool(reports)


def _read_the_accounting(seen, state):
    """Reads, ONCE and while the launch is still open, what the kernel's own count of the job says (`TotalProcesses`), and writes it into `state` as a diagnosis: it is never a verdict.

    When no reporter was seen and the count rose by more than the processes the looks saw after the crash (a pid that was listed and gone before its name could be read is NOT a process the looks
    saw), nothing is alive in the job any more (`ActiveProcesses` 0) and the main process is gone, the route is `accounted-unseen`: the count of the job saw a birth that the looks did not see; it is
    not proved that it was the reporter (a content process started at the instant of the crash would count too). The test prints that sentence and is not red for this route. Not read after the launch
    ended: the engine's shutdown and the close start processes in the job (the reporter's --ping-cleanup, the pingsender)."""
    counted = seen.born()
    state["born_after"], state["active_after"] = counted if counted else (None, None)
    state["new_pids_seen"] = sorted(pid for pid in set(seen.tree) - state.get("tree_before", set()) if seen.tree[pid][0] != "(gone before it was read)")
    if (state["route"] == "none" and counted is not None and state.get("born_before") is not None and counted[0] - state["born_before"] > len(state["new_pids_seen"])
            and counted[1] == 0 and _the_main_is_gone(state.get("main"))):
        state["route"] = "accounted-unseen"


THE_ACCOUNTED_UNSEEN = "the count of the job saw a birth that the looks did not see; it is not proved that it was the reporter"


def _what_the_crash_left(state):
    """What the crash left, as numbers: how the main process ended, what the job counted, the pids the looks saw after the crash, and the files that the crash added to the pending and events
    folders (named, not removed). -> (the text, {property: value} for the junit)."""
    left = {path: size for path, size in _the_crash_files().items() if path not in state.get("files_before", {})}
    names = ", ".join("%s (%d bytes)" % (os.path.relpath(path, os.path.dirname(os.path.dirname(path))), size) for path, size in sorted(left.items())) or "none"
    seen_pids = ", ".join(str(p) for p in state.get("new_pids_seen", [])) or "none"
    exit_code = _exit_code_of(state.get("main"))
    text = ("the main process exited with %s; job accounting: born before the crash %s, born after %s, active now %s; processes the looks saw in the job after the crash: %s; "
            "files new in the pending and events folders of the crash reports since before the crash (%d): %s"
            % (exit_code, state.get("born_before"), state.get("born_after"), state.get("active_after"), seen_pids, len(left), names))
    written = {path: size for path, size in state.get("written", {}).items() if path not in state.get("written_before", {})}
    diagnosis = ("job before the crash: %s; job after the wait: %s; main gone %s s after the crash; new in the profile, the Crash Reports and the temp directory (%d): %s"
                 % (state.get("job_before"), state.get("job_after"), state.get("main_gone_after_s"), len(written),
                    ", ".join("%s (%d bytes)" % item for item in sorted(written.items())) or "none"))
    text = "%s; %s" % (text, diagnosis)
    return text, {"crash_diagnosis": diagnosis, "crash_main_exit_code": exit_code, "crash_job_born_before": state.get("born_before"), "crash_job_born_after": state.get("born_after"),
                  "crash_job_active_after": state.get("active_after"), "crash_new_pids_seen": seen_pids, "crash_new_files": names}


def test_a_crash_inside_the_launched_tree_is_counted_as_the_launchs_own_crash_reporter(firefox_binary, record_property, tmp_path):
    """The positive control of the two refusals above: the count is not blind. The engine is launched through the core with the version of the seed and crash reporting on for this launch
    only, on a hidden desktop. First the test starts the engine's own `crashreporter.exe` in the job of the launch (`_a_reporter_the_test_starts`): a look at the machine must count it, and it is
    then ended. Then the main process is crashed from here: every reporter of a crash that it starts must be counted (`_the_reporters_not_counted`). A crash that starts none is not red (see the
    module's docstring): what it left is printed and recorded (`_read_the_accounting`, `_what_the_crash_left`), and a main process still alive is ended with its whole tree."""
    from invisible_core import make_virtual_display, windows_version_to_declare

    desktop = make_virtual_display()
    desktop.start()
    state = {"route": "none"}
    main = None
    try:
        with _Observation() as seen:
            def crash_the_engine(connection):
                nonlocal main
                kernel = _KernelOfTheTest().k
                main_pid = state["main_pid"] = _the_main_process_of(seen)
                ours = _a_reporter_the_test_starts(firefox_binary, seen._job, tmp_path)
                try:
                    state["stand_in"] = ours.pid
                    state["stand_in_counted"] = any(r["pid"] == ours.pid and _a_crash_report(r) and r["reason"].startswith("in the job") for r in seen.look())
                finally:
                    ours.kill()
                    ours.wait(60)
                main = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SYNCHRONIZE, False, main_pid)
                state["main"] = main
                state["files_before"] = _the_crash_files()
                seen.look()
                state["tree_before"] = set(seen.tree)          # the look first and the count after: a process born in between is in the count and not in the tree, so it is only missed
                state["born_before"] = (seen.born() or (None, None))[0]
                state["written_before"] = _the_dumps_and_events(seen.profile)
                state["job_before"] = _the_processes_of_the_job(seen)
                state["crashed_at"] = time.monotonic()
                _crash(main_pid)
                state["crash_tried"] = True
                wait_until(lambda: _a_reporter_was_seen(seen, state), POSITIVE_REPORTER_DEADLINE_S, lambda: time.sleep(0.25))
                _read_the_accounting(seen, state)              # while the launch is open: the count must not include what its shutdown starts
                state["written"] = _the_dumps_and_events(seen.profile)
                state["job_after"] = _the_processes_of_the_job(seen)
                print(seen.render())
                seen.kill_ours()           # never Quit or Restart: that sends a report
                state["main_gone_by_itself"] = _the_main_is_gone(main)
                if not state["main_gone_by_itself"]:
                    print("the main process was still alive after the crash and the wait: its whole tree is ended (%s)" % state["job_after"])
                    with seen._lock:
                        seen._job.end()
                        seen._job = None

            refusal = _through_the_core(firefox_binary, REFUSAL_SEED, windows_version_to_declare(REFUSAL_SEED), observation=seen, crash_reporting=True,
                                        hidden_desktop=desktop, while_running=crash_the_engine)
            _a_reporter_was_seen(seen, state)           # a last look: the end of the launch may show a reporter the wait did not (sampled reading only)
            print(seen.render())
            evidence, numbers = _what_the_crash_left(state)
            record_property("crash_reporter_route", state["route"])
            for name, value in numbers.items():
                record_property(name, str(value))
            print("crash reporter route: %s; %s" % (state["route"], evidence))
            assert not seen.no_job, "the launch has no job object. " + seen.render()
            assert state.get("crash_tried") and refusal is None, "the engine was not crashed, or a step around the crash failed (the launch said: %s)\n%s" % (refusal, seen.render())
            dumps = [p for p in state["written"] if p not in state["written_before"] and p.lower().endswith(".dmp")]
            assert state["main_gone_by_itself"] or dumps, "the forced crash did nothing: the main process did not end and no dump was written\n%s" % evidence
            assert state.get("stand_in_counted"), ("the count did not see the engine's crashreporter.exe that the test started in the job of the launch (pid %s; the launch said: %s)\n%s"
                                                   % (state.get("stand_in"), refusal, seen.render()))
            born = [r for r in seen.seen.values() if r["pid"] != state["stand_in"]]
            reporters = [r for r in seen.ours() if _a_crash_report(r) and r["pid"] != state["stand_in"]]
            _forget_the_reports_of(reporters)
            if not reporters:
                print("the crash started no reporter that was seen%s; removed nothing, no dump id of this launch is known. %s" % (
                    (" (%s)" % THE_ACCOUNTED_UNSEEN) if state["route"] == "accounted-unseen" else "", evidence))
            missed = _the_reporters_not_counted(born, state["main_pid"])
            assert not missed, ("a reporter of a crash that the engine's main process started is not counted as the launch's own: pids %s\nroute: %s\n%s\n%s"
                                % ([r["pid"] for r in missed], state["route"], evidence, seen.render()))
    finally:
        if main:
            _KernelOfTheTest().k.CloseHandle(main)
        desktop.stop()


def _a_stand_in(directory, name, command):
    """A long-lived process that the machine sees under `name`: a copy of `cmd.exe`, in a directory of its own, that runs `command`. Started from here: nothing of the engine."""
    folder = tempfile.mkdtemp(dir=directory)
    target = os.path.join(folder, name)
    shutil.copy(os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "cmd.exe"), target)
    return target, subprocess.Popen('"%s" /s /c "%s"' % (target, command), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class _TheSpawnsProcess:
    """What `_Observation.adopt` reads of the process the core's spawn returns: a pid and the job."""

    def __init__(self, job):
        self.pid = 0
        self.job = job


def _put_in_the_job(job, process):
    """Puts a process that is already running into `job` (a stand-in, which creates nothing the job would have to catch)."""
    import ctypes
    from ctypes import wintypes

    k = _KernelOfTheTest().k
    k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    if not k.AssignProcessToJobObject(job.handle, int(process._handle)):          # Popen's handle has every right
        raise ctypes.WinError(ctypes.get_last_error())


def test_a_process_born_and_gone_between_two_looks_is_counted_by_the_jobs_accounting(tmp_path):
    """The count of the reporters of a launch looks at the pids of the job every `LOOK_EVERY_S`, and a process that lived less than that is in no list (a crash reporter that died before
    the next look left a red run with no proof it had ever been born). The job's own accounting counts it. In a job of this test (with the flag the core uses, kill on close), a
    `cmd.exe /c exit 0` is created suspended, put in the job, resumed and waited for until it has exited: the accounting is up by one, and the pids the job lists are none, so a look after
    the exit finds nothing. Known-bad: the count before this one, which had no accounting and so could not tell a reporter that never started from one that ended in a few milliseconds."""
    import ctypes
    from ctypes import wintypes
    from invisible_core.process import EngineJob

    job = EngineJob.create()
    assert job is not None, "the core could not make a job object"
    process = None
    mine = None
    try:
        mine = _JobOfTheLaunch(job.handle)
        before, active_before = mine.born()
        assert (before, active_before) == (0, 0), "a job made a moment ago has processes: born %d, active %d" % (before, active_before)
        process = subprocess.Popen([os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "cmd.exe"), "/c", "exit 0"],
                                   creationflags=CREATE_SUSPENDED | DETACHED_PROCESS, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _put_in_the_job(job, process)
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)
        assert ntdll.NtResumeProcess(int(process._handle)) == 0, "the suspended process could not be resumed"
        assert wait_until(lambda: process.poll() is not None, 60.0, lambda: time.sleep(0.25)), "a `cmd.exe /c exit 0` did not exit"
        assert wait_until(lambda: mine.born()[1] == 0 and mine.pids() == [], 60.0, lambda: time.sleep(0.25)), "the job still has processes after the one it was given exited: %r, pids %r" % (mine.born(), mine.pids())
        after, active_after = mine.born()
        listed = mine.pids()
        assert after - before >= 1, "the accounting of the job did not count the process that was born and has gone (born %d before, %d after)" % (before, after)
        assert active_after == 0, "the job still has %d active process(es) after the one it was given exited" % active_after
        assert listed == [], "a look at the job after the exit still finds pids %s: the process was not gone between two looks" % listed
        with _Observation() as seen:
            seen.adopt(_TheSpawnsProcess(job))
            seen.look()
            assert not [pid for pid in seen.tree if pid != 0], "a look after the exit saw a process of the job: %r" % seen.tree
    finally:
        if process is not None and process.poll() is None:
            process.kill()
        if mine is not None:
            mine.end()
        job.close()


def test_a_crash_reporter_of_another_launch_on_the_machine_is_listed_and_not_counted(tmp_path):
    """The count is the launch's, not the machine's. Born while the observation runs: a stand-in `crashreporter.exe` OUTSIDE the job of the launch (another worker's browser), one put
    INSIDE it (this launch's), and two that a stand-in `WerFault.exe` starts, one whose `-p` names a pid of the job and one whose `-p` names a pid outside it. The two that belong to the
    launch are counted, the two that do not are listed and not counted. The count this file had before took every `crashreporter` of the machine, so it counted the outside ones."""
    import psutil
    from invisible_core.process import EngineJob

    job = EngineJob.create()
    assert job is not None, "the core could not make a job object"
    started = []
    try:
        with _Observation() as seen:
            seen.adopt(_TheSpawnsProcess(job))
            sleep = "ping -n 40 127.0.0.1"
            _, outside = _a_stand_in(str(tmp_path), "crashreporter.exe", sleep)
            _, inside = _a_stand_in(str(tmp_path), "crashreporter.exe", sleep)
            started += [outside, inside]
            _put_in_the_job(job, inside)
            wers = []
            for named in (inside, outside):
                folder = tempfile.mkdtemp(dir=str(tmp_path))
                child = os.path.join(folder, "crashreporter.exe")
                shutil.copy(os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "cmd.exe"), child)
                _, wer = _a_stand_in(str(tmp_path), "WerFault.exe", '"%s" /c %s & rem -p %d' % (child, sleep, named.pid))
                wers.append(wer)
                started.append(wer)
            wer_for_the_launch, wer_for_another = wers
            children = {}

            def both_have_a_child():
                for wer in wers:
                    kids = [k for k in psutil.Process(wer.pid).children() if k.name().lower() == "crashreporter.exe"]
                    if kids:
                        children[wer.pid] = kids[0].pid
                return len(children) == 2

            assert wait_until(both_have_a_child, 20.0, lambda: time.sleep(0.25)), "the stand-in WerFault.exe started no child"
            expected = [outside.pid, inside.pid, children[wer_for_the_launch.pid], children[wer_for_another.pid], wer_for_the_launch.pid, wer_for_another.pid]
            wait_until(lambda: seen.look() is not None and set(expected) <= {r["pid"] for r in seen.seen.values()}, 20.0, lambda: time.sleep(0.25))
            record = seen.render()
            counted = {r["pid"] for r in seen.ours()}
            listed = {r["pid"] for r in seen.seen.values()}
            print(record)
            assert set(expected) <= listed, "a stand-in is not listed\n" + record
            assert {inside.pid, children[wer_for_the_launch.pid]} <= counted, "a crash reporter of the launch is not counted\n" + record
            assert not counted & {outside.pid, children[wer_for_another.pid], wer_for_the_launch.pid, wer_for_another.pid}, "a process that is not the launch's is counted\n" + record
    finally:
        for process in started:
            process.kill()
        job.close()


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
