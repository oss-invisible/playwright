"""A probe's helper, never merged, Windows only: a browser driven by Marionette created on a hidden desktop of its own, the way the client creates ours (``STARTUPINFO.lpDesktop``).

``subprocess.Popen`` cannot name the desktop, so ``CreateProcessW`` is called here with the three std handles ``Popen`` would give. The desktop is the one the core makes for ours
(``make_virtual_display``), so both sides of a comparison stand on the same ground.
"""
from __future__ import annotations

import ctypes
import subprocess
from ctypes import wintypes
from pathlib import Path
from typing import Any, Dict, List, Optional


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
                ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD), ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
                ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE), ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


class _Process:
    """What the session asks of its process: ``pid``, ``poll``, ``wait``, ``kill``."""

    def __init__(self, handle: int, pid: int) -> None:
        self._handle, self.pid = handle, pid
        self.returncode: Optional[int] = None

    def poll(self) -> Optional[int]:
        import _winapi

        if self.returncode is None and _winapi.WaitForSingleObject(self._handle, 0) == _winapi.WAIT_OBJECT_0:
            self.returncode = _winapi.GetExitCodeProcess(self._handle)
        return self.returncode

    def wait(self, timeout: Optional[float] = None) -> int:
        import _winapi

        if _winapi.WaitForSingleObject(self._handle, _winapi.INFINITE if timeout is None else int(timeout * 1000)) != _winapi.WAIT_OBJECT_0:
            raise subprocess.TimeoutExpired("browser", timeout)
        self.returncode = _winapi.GetExitCodeProcess(self._handle)
        return self.returncode

    def kill(self) -> None:
        import _winapi

        if self.poll() is None:
            _winapi.TerminateProcess(self._handle, 1)

    terminate = kill


def popen_on(desktop: str, argv: List[str], env: Dict[str, str], log: Any) -> _Process:
    import _winapi
    import msvcrt

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateProcessW.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p,
                                   wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p)
    me = _winapi.GetCurrentProcess()

    def inheritable(handle: int) -> int:
        return _winapi.DuplicateHandle(me, handle, me, 0, True, _winapi.DUPLICATE_SAME_ACCESS)

    read, write = _winapi.CreatePipe(None, 0)
    out = msvcrt.get_osfhandle(log.fileno())
    handles = [inheritable(read), inheritable(out), inheritable(out)]      # three of them: the launcher of Firefox refuses one handle twice
    si = _StartupInfo()
    si.cb = ctypes.sizeof(si)
    si.dwFlags = 0x100      # STARTF_USESTDHANDLES
    si.hStdInput, si.hStdOutput, si.hStdError = handles
    si.lpDesktop = desktop
    pi = _ProcessInformation()
    nul = chr(0)
    block = nul.join("%s=%s" % kv for kv in sorted(env.items(), key=lambda kv: kv[0].upper())) + nul + nul
    env_block = ctypes.create_unicode_buffer(block, len(block) + 1)
    cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
    ok = k32.CreateProcessW(None, cmdline, None, None, True, 0x400, env_block, None, ctypes.byref(si), ctypes.byref(pi))
    err = ctypes.get_last_error()
    for handle in handles + [read, write]:
        _winapi.CloseHandle(handle)
    if not ok:
        raise OSError(err, "CreateProcessW on a hidden desktop failed: %s" % ctypes.FormatError(err))
    _winapi.CloseHandle(pi.hThread)
    return _Process(int(pi.hProcess), int(pi.dwProcessId))


def browser_windows(desktop: Optional[int] = None) -> int:
    """The visible browser windows on the desktop of this handle, or on the one of this thread."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found = [0]

    def seen(window: int, _: int) -> bool:
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(window), name, 64)
        found[0] += bool(name.value == "MozillaWindowClass" and user32.IsWindowVisible(wintypes.HWND(window)))
        return True

    callback = kind(seen)
    if desktop is None:
        user32.EnumWindows(callback, 0)
    else:
        user32.EnumDesktopWindows(wintypes.HANDLE(desktop), callback, 0)
    return found[0]


def own_desktop() -> Any:
    from invisible_core import make_virtual_display

    display = make_virtual_display()
    display.start()
    return display


def hidden_session(executable: str, dpr: float, prefs: Dict[str, Any], desktop: str) -> Any:
    """A ``RetailSession`` whose browser is created on ``desktop``."""
    import _marionette
    import webfont_probe
    from _retail_reference import PROFILE_PREFS, RetailSession

    class Hidden(RetailSession):
        def _launch(self, env: Dict[str, str], extra: Any = ()) -> None:
            merged = dict(PROFILE_PREFS)
            merged.update(self.prefs)
            merged["layout.css.devPixelsPerPx"] = str(self.dpr)
            log = webfont_probe.open_launch_log(self._profile, self.executable, env)
            try:
                self._process = popen_on(desktop, _marionette.command(self.executable, self._profile, merged, *extra), env, log)
            finally:
                log.close()
            port = webfont_probe.marionette_active_port(Path(self._profile), timeout=120)
            self._marionette = webfont_probe._Marionette(port)
            self._marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})

    return Hidden(executable, dpr, prefs=dict(prefs))
