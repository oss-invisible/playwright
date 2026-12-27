"""A browser a test starts by itself (retail through Marionette), created on a desktop of its own on Windows, as the client creates ours (``STARTUPINFO.lpDesktop``).

``subprocess.Popen`` cannot name a desktop, so ``CreateProcessW`` is called here, with the three std handles ``Popen`` would give and the audit event it would raise: the guard
that refuses a launch outside an e2e test sees this one too.

Why: two browsers whose times are compared stand on the same ground only when each has a desktop of its own, as ours with ``headless=True`` does. On the desktop of the job
one window lies over the other.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
from ctypes import wintypes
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
    """What a session asks of the process it started, as a ``Popen`` answers it: ``pid``, ``poll``, ``wait``, ``returncode``, ``kill``."""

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
    """``subprocess.Popen(argv, env=env, stdout=log, stderr=log)`` with the process created on the desktop named ``desktop``."""
    import _winapi
    import msvcrt

    sys.audit("subprocess.Popen", argv[0], argv, None, env)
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
        raise OSError(err, "CreateProcessW on the desktop %r failed: %s" % (desktop, ctypes.FormatError(err).strip()))
    _winapi.CloseHandle(pi.hThread)
    return _Process(int(pi.hProcess), int(pi.dwProcessId))
