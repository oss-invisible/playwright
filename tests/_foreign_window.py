"""A window of another process that takes the front of the desktop when asked, as another application of the user does, and a new process that asks
for the foreground after it.

The window is of medium integrity, as the window of an application a user runs is, and as the browser is. A runner runs the tests
elevated, and behind an elevated window Windows does not let such a browser move the cursor of the desktop, so a test of what it does
there passes whatever it does.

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


MEDIUM = 0x2000  # SECURITY_MANDATORY_MEDIUM_RID, the integrity level of the applications a user runs


class _ForeignWindow:
    def __init__(self, window: int, process: subprocess.Popen) -> None:
        self.window = window
        self.process = process

    def _ask_it(self) -> str:
        self.process.stdin.write("front\n")
        self.process.stdin.flush()
        return self.process.stdout.readline().strip()

    def front(self) -> None:
        """Returns once the window of the other process is the foreground window of the desktop and a key that process sent has reached it.

        The last input of the desktop is then that process's, however often this is asked and whoever had it before, so the system refuses the
        foreground to a request with no input of its own.
        """
        said = self._ask_it()
        if said != "front":
            # Behind an elevated window the input of a process of medium integrity is refused: the test process brings the window in front first.
            take_the_front(self.window)
            said = self._ask_it()
        assert said == "front", "the other process did not get the front of the desktop: %r" % said


@contextlib.contextmanager
def foreign_window():
    process = subprocess.Popen([sys.executable, __file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        said = process.stdout.readline().split()
        assert said[:1] == ["ready"] and int(said[1]) and int(said[2]) == MEDIUM, "the other process made no window of medium integrity: %r" % said
        yield _ForeignWindow(int(said[1]), process)
    finally:
        process.stdin.close()  # the process that owns the window ends on it: it may be a child of the one started here
        try:
            process.wait(30)
        finally:
            process.kill()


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


def _integrity(lower_to_medium: bool = False) -> int:
    """The integrity level of this process, set to medium first when asked."""
    import ctypes
    from ctypes import wintypes

    class SID_AND_ATTRIBUTES(ctypes.Structure):  # a TOKEN_MANDATORY_LABEL is one of these
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi32.SetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    advapi32.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.GetSidSubAuthorityCount.argtypes, advapi32.GetSidSubAuthorityCount.restype = [ctypes.c_void_p], ctypes.POINTER(ctypes.c_ubyte)
    advapi32.GetSidSubAuthority.argtypes, advapi32.GetSidSubAuthority.restype = [ctypes.c_void_p, wintypes.DWORD], ctypes.POINTER(wintypes.DWORD)

    token, size = wintypes.HANDLE(), wintypes.DWORD()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0088, ctypes.byref(token)):  # TOKEN_QUERY | TOKEN_ADJUST_DEFAULT
        raise ctypes.WinError(ctypes.get_last_error())
    if lower_to_medium:
        sid = ctypes.c_void_p()
        assert advapi32.ConvertStringSidToSidW("S-1-16-8192", ctypes.byref(sid)), ctypes.WinError(ctypes.get_last_error())
        label = SID_AND_ATTRIBUTES(sid, 0x20)  # SE_GROUP_INTEGRITY
        if not advapi32.SetTokenInformation(token, 25, ctypes.byref(label), ctypes.sizeof(label) + 12):  # TokenIntegrityLevel
            raise ctypes.WinError(ctypes.get_last_error())
    buffer = ctypes.create_string_buffer(128)
    if not advapi32.GetTokenInformation(token, 25, buffer, 128, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    sid = SID_AND_ATTRIBUTES.from_buffer(buffer).Sid
    return advapi32.GetSidSubAuthority(sid, advapi32.GetSidSubAuthorityCount(sid)[0] - 1)[0]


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
    closed = threading.Event()
    threading.Thread(target=lambda: ([asked.put(line) for line in sys.stdin], closed.set()), daemon=True).start()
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

    print("ready %d %d" % (window or 0, _integrity()), flush=True)
    while not closed.is_set():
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
    if sys.argv[1:] == ["ask"]:
        _ask()
    elif _integrity() > MEDIUM:
        # The window is made by a process born at medium integrity, so that Windows knows it as such from its first call.
        _integrity(lower_to_medium=True)
        sys.exit(subprocess.run([sys.executable, __file__], stdin=sys.stdin, stdout=sys.stdout).returncode)
    else:
        _serve()
