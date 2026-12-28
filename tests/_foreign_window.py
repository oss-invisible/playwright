"""A window of another process that takes the front of the desktop when asked, as another application of the user does, and a new process that asks
for the foreground after it.

Windows only, and for a runner: it injects input events, the condition Windows sets to a process that wants the foreground.
"""
from __future__ import annotations

import contextlib
import json
import queue
import subprocess
import sys
import threading
import time


class _ForeignWindow:
    def __init__(self, process: subprocess.Popen) -> None:
        self.process = process

    def front(self) -> None:
        """Returns once the window of the other process is the foreground window of the desktop and a key that process sent has reached it.

        The last input of the desktop is then that process's, however often this is asked and whoever had it before, so the system refuses the
        foreground to a request with no input of its own.
        """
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


class _NewProcess:
    def __init__(self, process: subprocess.Popen) -> None:
        self.process = process

    def ask(self) -> dict:
        """What the new process read when it asked for the foreground for a window of its own.

        ``refused``: a request with no input of its own did not get it (``answer`` and ``front`` say what the system did). ``got``: the helper the lab
        asks through (``_os_focus.ForegroundWindow``) then got it for the same window within five seconds; ``holder`` is the title in front otherwise.
        """
        self.process.stdin.write("ask\n")
        self.process.stdin.flush()
        said = self.process.stdout.readline().strip()
        assert said, "the new process answered nothing"
        return json.loads(said)


@contextlib.contextmanager
def new_process():
    """A process that has done nothing on the desktop yet. Enter it before another application takes the front with its key: the system then has no
    reason to give it the foreground, whatever the test process was given before. A process started after that key can be given it."""
    process = subprocess.Popen([sys.executable, __file__, "ask"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        said = process.stdout.readline().strip()
        assert said == "ready", "the new process did not start: %r" % said
        yield _NewProcess(process)
    finally:
        process.kill()
        process.wait()


def _ask() -> None:
    import ctypes
    from ctypes import wintypes

    from _os_focus import ForegroundWindow

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD] + [ctypes.c_int] * 4 + [
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    message = wintypes.MSG()

    def pump() -> None:
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            user32.DispatchMessageW(ctypes.byref(message))

    def front() -> str:
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(user32.GetForegroundWindow(), title, 256)
        return title.value

    print("ready", flush=True)
    sys.stdin.readline()
    window = user32.CreateWindowExW(0, "STATIC", "a window of the test", 0x10CF0000, 400, 40, 320, 200, None, None, None, None)
    pump()
    answer = bool(user32.SetForegroundWindow(window))
    pump()
    said = {"answer": answer, "refused": bool(window) and user32.GetForegroundWindow() != window, "front": front()}
    helper, end = ForegroundWindow(), time.monotonic() + 5
    while (holder := helper.ask_for_the_foreground(window)) != window and time.monotonic() < end:
        pump()
        time.sleep(0.05)
    said.update(got=bool(window) and holder == window, holder=front())
    print(json.dumps(said), flush=True)
    sys.stdin.readline()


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

    def pump() -> bool:
        """Dispatches what waits. True when a release of the key this process sends was among it."""
        reached = False
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            # WM_KEYUP, or WM_SYSKEYUP when the window is active with no focus.
            reached = reached or (message.message in (0x0101, 0x0105) and message.wParam == 0xE8)
            user32.DispatchMessageW(ctypes.byref(message))
        time.sleep(0.005)
        return reached

    print("ready" if window else "no window", flush=True)
    while True:
        pump()
        if asked.empty():
            continue
        asked.get()
        pump()     # a release left over from somebody else's key does not count
        end, taken = time.time() + 5, False
        while not taken and time.time() < end:
            # Sent also when the window is in front already: a window can be there with another process's input as the last one.
            user32.keybd_event(0xE8, 0, 0, 0)     # a key with no meaning: the last input is now this process's
            user32.keybd_event(0xE8, 0, 2, 0)
            user32.SetForegroundWindow(window)
            taken = pump() and user32.GetForegroundWindow() == window
        print("front" if taken else "behind", flush=True)


if __name__ == "__main__":
    _ask() if sys.argv[1:] == ["ask"] else _serve()
