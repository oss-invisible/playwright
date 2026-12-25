"""Temporary (branch probe/79-key-hunt, never merged): who calls the activation functions of user32 in the parent while a copy walks.

Arm b only. ``cdb`` (Windows SDK of the runner) is attached to the parent of the copy's browser and prints, at each call, the time, the
arguments and the stack; the engine writes Juggler's own trace. Both are kept for a red copy, and for the first copy as a green sample."""
from __future__ import annotations

import contextlib
import ctypes
import os
import pathlib
import shutil
import subprocess
import tempfile
import time

#: SetWindowPos and ShowWindow are the frequent ones; the others are rare. A job can ask for fewer (KF_CALLS), to perturb the timing less.
CALLS = ("SetFocus", "SetActiveWindow", "SetForegroundWindow", "BringWindowToTop", "SetWindowPos", "ShowWindow", "SwitchToThisWindow")
#: Where each of them has code. user32 forwards the other ones to win32u, and a breakpoint on a forwarder does not resolve (run 51785971168).
SYMBOLS = {"SetFocus": "win32u!NtUserSetFocus", "SetActiveWindow": "win32u!NtUserSetActiveWindow",
           "SetWindowPos": "win32u!NtUserSetWindowPos", "ShowWindow": "win32u!NtUserShowWindow"}


def note(arm: str, copy: int, wrong: list) -> None:
    """One line a finished copy, so that the count survives a step cut by its timeout."""
    folder = pathlib.Path(os.environ["RUNNER_TEMP"]) / "invpw-evidence" / "focus"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "count.txt", "a", encoding="utf-8") as file:
        file.write("arm=%s copy=%02d red=%d %s\n" % (arm, copy, bool(wrong), " | ".join(wrong)[:1500].replace("\n", " ")))


def _browser_pids() -> set:
    """The processes of this worker that own a browser window of the page of the walk."""
    import psutil
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    mine = {p.pid for p in psutil.Process().children(recursive=True)}
    found = set()
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(hwnd), name, 64)
        if name.value == "MozillaWindowClass":
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            if pid.value in mine:
                found.add(pid.value)
        return True

    user32.EnumWindows(callback(each), 0)
    return found


class _Watch:
    def __init__(self, copy: int, work: pathlib.Path):
        self.copy, self.work, self.debuggers = copy, work, []

    def attach(self, pids=None) -> None:
        cdb = os.environ["KF_CDB"]
        pids = pids or _browser_pids()
        assert pids, "no browser window of this worker to attach the debugger to"
        for pid in pids:
            log, script = self.work / ("cdb-%d.log" % pid), self.work / ("cdb-%d.txt" % pid)
            lines = ["lm m xul"]
            calls = os.environ.get("KF_CALLS", "").split() or CALLS
            # cdb cuts a -cf script at every semicolon, quoted or not (run 51783493218): each hit runs a file of its own.
            for name in calls:
                hit = self.work / ("hit-%s.dbg" % name)
                hit.write_text(".echo HIT %s\n~.\n.time\nr rcx,rdx,r8,r9\nk 25\ng\n" % name, encoding="ascii")
                lines.append('bu %s "$$><%s"' % (SYMBOLS.get(name, "user32!" + name), hit.as_posix()))
            lines += [".echo KF-READY", "g"]
            script.write_text("\n".join(lines) + "\n", encoding="ascii")
            process = subprocess.Popen([cdb, "-p", str(pid), "-pd", "-G", "-logo", str(log), "-cf", str(script)],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.debuggers.append(process)
            end = time.monotonic() + 90
            while time.monotonic() < end:
                if log.exists() and any(line.strip() == "KF-READY" for line in log.read_text(errors="replace").splitlines()):
                    break
                assert process.poll() is None, "cdb ended with %s before its breakpoints were set" % process.returncode
                time.sleep(0.2)
            else:
                raise AssertionError("cdb did not set its breakpoints in 90 s")

    def keep(self, wrong: list, failed: bool) -> None:
        """After the browser has gone: the debugger ends with it."""
        for process in self.debuggers:
            try:
                process.wait(30)
            except subprocess.TimeoutExpired:
                process.kill()
        red = bool(wrong) or failed
        if red or self.copy == 0:
            target = pathlib.Path(os.environ["RUNNER_TEMP"]) / "invpw-evidence" / "focus" / (
                "%s-%02d" % ("red" if red else "green", self.copy))
            shutil.copytree(self.work, target, dirs_exist_ok=True)
            (target / "wrong.txt").write_text("\n".join(wrong), encoding="utf-8")


@contextlib.contextmanager
def watch(copy: int, wrong: list):
    """Around the launch: the engine's trace is asked for before the parent starts."""
    import pytest

    work = pathlib.Path(tempfile.mkdtemp(prefix="invpw-kf-"))
    watching = _Watch(copy, work)
    failed = False
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("INVISIBLE_JUGGLER_TRACE_DIR", str(work / "juggler-engine-trace"))
            yield watching
    except BaseException:
        failed = True
        raise
    finally:
        watching.keep(wrong, failed)
        shutil.rmtree(work, ignore_errors=True)
