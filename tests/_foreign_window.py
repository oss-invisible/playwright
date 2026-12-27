"""A window of another process that takes the front of the desktop when asked, as another application of the user does.

Windows only, and for a runner: it injects one input event, the condition Windows sets to a process that wants the foreground.
"""
from __future__ import annotations

import contextlib
import queue
import subprocess
import sys
import threading
import time


class _ForeignWindow:
    def __init__(self, process: subprocess.Popen) -> None:
        self.process = process

    def front(self) -> None:
        """Returns once the window of the other process is the foreground window of the desktop."""
        self.process.stdin.write("front\n")
        self.process.stdin.flush()
        said = self.process.stdout.readline().strip()
        assert said == "front", "the other process did not get the front of the desktop: %r" % said


@contextlib.contextmanager
def foreign_window():
    process = subprocess.Popen([sys.executable, __file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        said = process.stdout.readline().strip()
        assert said == "ready", "the other process made no window: %r" % said
        yield _ForeignWindow(process)
    finally:
        process.kill()
        process.wait()


def _serve() -> None:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD] + [ctypes.c_int] * 4 + [
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    # A visible overlapped window of a class of the system.
    window = user32.CreateWindowExW(0, "STATIC", "another application", 0x10CF0000, 40, 40, 320, 200, None, None, None, None)
    asked: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [asked.put(line) for line in sys.stdin], daemon=True).start()
    message = wintypes.MSG()

    def pump() -> None:
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            user32.DispatchMessageW(ctypes.byref(message))
        time.sleep(0.005)

    print("ready" if window else "no window", flush=True)
    while True:
        pump()
        if asked.empty():
            continue
        asked.get()
        print("front" if take_the_front(window, pump) else "behind", flush=True)


def _pump() -> None:
    time.sleep(0.005)


def take_the_front(window: int, pump=_pump, seconds: float = 30.0) -> bool:
    """Make ``window``, of this process or of another, the foreground window of the desktop. True once it is."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    end = time.time() + seconds
    while user32.GetForegroundWindow() != window and time.time() < end:
        user32.keybd_event(0xE8, 0, 0, 0)     # a key with no meaning: the last input is now this process's
        user32.keybd_event(0xE8, 0, 2, 0)
        user32.SetForegroundWindow(window)
        pump()
    return user32.GetForegroundWindow() == window


def browser_window() -> int:
    """The first visible window of a Firefox on this desktop, or None: a test that has the desktop to itself holds one browser at a time, so it is that one's."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowExW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    window = user32.FindWindowExW(None, None, "MozillaWindowClass", None)
    while window and not user32.IsWindowVisible(window):
        window = user32.FindWindowExW(None, window, "MozillaWindowClass", None)
    return window


if __name__ == "__main__":
    _serve()
