"""What a red walk leaves about the focus, and a green one does not: the windows of the browser's hidden desktop (which is active, which has the keyboard
focus) and the ``Focus`` and ``WindowsEvent`` (native window messages) logs of the parent process. Diagnosis only: nothing here judges, and a part that cannot be read is said in the file and hides no red.

A frame asks for the media devices and is answered only while the window of the browser is active, so a popup that closes and leaves no window active
stops the walk; the assertion alone does not say who has the activation."""
from __future__ import annotations

import contextlib
import glob
import os
import shutil
import sys
import tempfile

MOZ_LOG = "timestamp,sync,Focus:5,WindowsEvent:4"    # one file a process (%PID in the name): without it every process of the browser rewrites the same file
KEPT_LINES = 3000
#: Of the native messages, only those that move the activation, the focus, the life of a window or a key.
KEPT_MESSAGES = ("WM_ACTIVATE", "WM_NCACTIVATE", "WM_SETFOCUS", "WM_KILLFOCUS", "WM_MOUSEACTIVATE", "WM_CREATE",
                 "WM_DESTROY", "WM_CLOSE", "WM_SHOWWINDOW", "WM_KEY")


def _desktop_windows(desktop: int) -> list:
    """One line per top-level Mozilla window of the desktop, then the foreground window."""
    import ctypes
    from ctypes import wintypes

    class GuiThreadInfo(ctypes.Structure):
        _fields_ = ([("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD)]
                    + [(name, wintypes.HWND) for name in ("hwndActive", "hwndFocus", "hwndCapture", "hwndMenuOwner", "hwndMoveSize", "hwndCaret")]
                    + [("rcCaret", wintypes.RECT)])

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    lines = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        window = wintypes.HWND(hwnd)
        kind, title, pid = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(128), wintypes.DWORD()
        user32.GetClassNameW(window, kind, 128)
        if kind.value.startswith("Mozilla"):
            user32.GetWindowTextW(window, title, 128)
            thread = user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
            info = GuiThreadInfo(cbSize=ctypes.sizeof(GuiThreadInfo))
            user32.GetGUIThreadInfo(thread, ctypes.byref(info))
            lines.append("hwnd=%08X pid=%d class=%s title=%r visible=%s active=%s focus=%s thread_active=%s" % (
                hwnd, pid.value, kind.value, title.value, bool(user32.IsWindowVisible(window)),
                info.hwndActive == hwnd, info.hwndFocus == hwnd, info.hwndActive))
        return True

    user32.EnumDesktopWindows(wintypes.HANDLE(desktop), callback(each), 0)
    return lines + ["foreground=%s" % user32.GetForegroundWindow()]


class _Focus:
    def __init__(self, name: str, folder: str) -> None:
        self.name, self.folder, self.desktops, self.written = name, folder, [], False

    def parent_log(self) -> list:
        lines = []
        for path in sorted(glob.glob(os.path.join(self.folder, "focus*"))):
            with open(path, encoding="utf-8", errors="replace") as log:
                lines += [line.rstrip() for line in log if "[Parent " in line and line.strip()
                          and ("WindowsEvent" not in line or any(message in line for message in KEPT_MESSAGES))]
        return lines[-KEPT_LINES:]

    def write(self) -> None:
        """Once: the first red is the closest to what made it."""
        if self.written:
            return
        self.written = True
        base = os.environ.get("RUNNER_TEMP")
        out = []
        try:
            for desktop in self.desktops:
                out += ["windows of the browser's desktop:"] + _desktop_windows(desktop._handle)
        except Exception as error:      # noqa: BLE001  the red of the test is the news, not this one
            out.append("the windows could not be read: %r" % error)
        log = self.parent_log()
        out += ["Focus and window messages of the parent, last %d lines:" % len(log)] + log
        text = "\n".join(out)
        if base:
            folder = os.path.join(base, "invpw-evidence", "focus")
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "%s-%d.txt" % (self.name, os.getpid())), "w", encoding="utf-8") as file:
                file.write(text)
        print(text)

    @contextlib.contextmanager
    def on_red(self):
        """Around the walk, inside the browser: its windows still exist when the walk fails."""
        try:
            yield
        except BaseException:
            self.write()
            raise


@contextlib.contextmanager
def focus_evidence(name: str):
    """Around one launch: the parent writes its ``Focus`` log in a temporary folder that is removed at the end."""
    folder = tempfile.mkdtemp(prefix="invpw-focus-")
    focus = _Focus(name, folder)
    before = {key: os.environ.get(key) for key in ("MOZ_LOG", "MOZ_LOG_FILE")}
    os.environ.update(MOZ_LOG=MOZ_LOG, MOZ_LOG_FILE=os.path.join(folder, "focus%PID"))
    start = None
    if sys.platform == "win32":
        from invisible_core import _headless

        start = _headless._WindowsVirtualDesktop.start

        def start_and_keep(desktop):
            start(desktop)
            focus.desktops.append(desktop)

        _headless._WindowsVirtualDesktop.start = start_and_keep
    try:
        yield focus
    finally:
        if start is not None:
            _headless._WindowsVirtualDesktop.start = start
        for key, value in before.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(folder, ignore_errors=True)
