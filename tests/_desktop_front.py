"""Who holds the front of the desktop of the job (Windows), for the references that read the focus.

A retail Firefox is launched on the desktop of the job (``_stock_twin.OwnDisplay``), and a desktop has one foreground window: a window that another process opens or closes there moves the activation
of the reference, and what its page reads of the focus is then that of the neighbour. :func:`neighbours` names the Firefox windows of others on the desktop, which a reference that reads the focus
must find none of before it starts (its files run alone, ``wall_clock``). :class:`FrontRecord` notes every change of the foreground window while a session is open and says it only when the test is red.

Diagnosis and a condition: nothing here retries or waits.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any, List, Set, Tuple

_POLL_S = 0.01


def _user32() -> Any:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    return user32


def _window(user32: Any, hwnd: int) -> Tuple[int, str, str]:
    """``(pid, class, title)`` of a window; a window that is gone reads ``(0, "", "")``."""
    import ctypes
    from ctypes import wintypes

    window, pid = wintypes.HWND(hwnd), wintypes.DWORD()
    kind, title = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(128)
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    user32.GetClassNameW(window, kind, 128)
    user32.GetWindowTextW(window, title, 128)
    return pid.value, kind.value, title.value


def _visible_windows(user32: Any) -> List[int]:
    """The visible top-level windows of this desktop, in Z order (the topmost first)."""
    import ctypes
    from ctypes import wintypes

    found: List[int] = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        if user32.IsWindowVisible(wintypes.HWND(hwnd)):
            found.append(hwnd)
        return True

    user32.EnumWindows(callback(each), 0)
    return found


def _program(pid: int) -> str:
    import psutil

    try:
        return psutil.Process(pid).name()
    except psutil.Error:
        return "?"


def _run_of(pid: int) -> str:
    """Which worker and which test started a process: the two variables pytest puts in the environment of its workers and that a browser inherits. Nothing else of the environment is read out."""
    import psutil

    try:
        environ = psutil.Process(pid).environ()
    except (psutil.Error, OSError):
        return "?"
    return "%s %s" % (environ.get("PYTEST_XDIST_WORKER", "-"), environ.get("PYTEST_CURRENT_TEST", "-"))


def _is_ours(pid: int, profiles: Set[str]) -> bool:
    """A process of this test: a descendant of pytest, one started by the running test (the browser of a launcher that has ended), or one whose command line holds the profile of an open session."""
    import psutil

    try:
        process = psutil.Process(pid)
        if os.getpid() in [pid] + [parent.pid for parent in process.parents()]:
            return True
        command = [os.path.normcase(argument) for argument in process.cmdline()]
        if os.environ.get("PYTEST_CURRENT_TEST") and process.environ().get("PYTEST_CURRENT_TEST", "").split(" ")[0] == os.environ["PYTEST_CURRENT_TEST"].split(" ")[0]:
            return True
    except (psutil.Error, OSError):
        return False
    return any(os.path.normcase(profile) in argument for profile in profiles for argument in command)


def neighbours(profiles: Set[str]) -> List[str]:
    """One line for each visible Firefox window on this desktop that is not of this test."""
    user32 = _user32()
    lines = []
    for hwnd in _visible_windows(user32):
        pid, kind, title = _window(user32, hwnd)
        if kind.startswith("MozillaWindowClass") and not _is_ours(pid, profiles):
            lines.append("pid=%d program=%s started_by=[%s] title=%r" % (pid, _program(pid), _run_of(pid), title))
    return lines


class FrontRecord:
    """The changes of the foreground window from :meth:`start` to :meth:`stop`."""

    def __init__(self, profiles: Set[str]) -> None:
        self.profiles, self.lines = profiles, []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._since = 0.0

    def _say(self, user32: Any, hwnd: int) -> str:
        if not hwnd:
            return "no foreground window"
        pid, kind, title = _window(user32, hwnd)
        return "hwnd=%08X pid=%d program=%s of_this_test=%s started_by=[%s] class=%s title=%r" % (
            hwnd, pid, _program(pid), _is_ours(pid, self.profiles), _run_of(pid), kind, title)

    def _watch(self) -> None:
        user32, last = _user32(), None
        while True:
            now = user32.GetForegroundWindow() or 0
            if now != last:
                last = now
                self.lines.append("%8.3f s foreground: %s" % (time.monotonic() - self._since, self._say(user32, now)))
            if self._stop.wait(_POLL_S):
                return

    def start(self) -> "FrontRecord":
        self._since = time.monotonic()
        self._thread.start()
        return self

    def stop(self, red: bool) -> None:
        self._stop.set()
        self._thread.join(10)
        if not red:
            return
        user32 = _user32()
        order = ["    %s" % self._say(user32, hwnd) for hwnd in _visible_windows(user32)[:12]]
        print("\n".join(["--- the front of the desktop while the reference was open ---"] + self.lines[-80:]
                        + ["--- the visible windows at the red, topmost first ---"] + order), flush=True)
