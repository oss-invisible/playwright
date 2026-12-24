"""The whole test on one processor's worth of time, the browsers it launches included: a cgroup on Linux, a job object on Windows.

The limit is the system's, so the browser and the client are slow together, as on a loaded PC. A runner that cannot set it is a failure of the test, never a skip.
"""
from __future__ import annotations

import contextlib
import os
import subprocess
import sys

_PERIOD = 100000
_GROUP = "/sys/fs/cgroup/invpw-slow-%d" % os.getpid()


def _sudo(command: str) -> str:
    return subprocess.run(["sudo", "-n", "sh", "-c", command], check=True, capture_output=True, text=True).stdout


@contextlib.contextmanager
def _linux():
    with open("/proc/self/cgroup") as own:
        before = "/sys/fs/cgroup" + own.read().strip().split("::", 1)[1]
    _sudo("echo +cpu > /sys/fs/cgroup/cgroup.subtree_control; mkdir %s; echo '%d %d' > %s/cpu.max; echo %d > %s/cgroup.procs"
          % (_GROUP, _PERIOD, _PERIOD, _GROUP, os.getpid(), _GROUP))
    try:
        yield
        with open(_GROUP + "/cpu.stat") as stat:
            throttled = dict(line.split() for line in stat)["nr_throttled"]
        assert int(throttled) > 0, "the limit never held the test back: this run proved nothing"
    finally:
        _sudo("echo %d > %s/cgroup.procs" % (os.getpid(), before))


@contextlib.contextmanager
def _windows():
    import ctypes
    from ctypes import wintypes

    class Rate(ctypes.Structure):
        _fields_ = [("flags", wintypes.DWORD), ("rate", wintypes.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)

    def rate(flags: int, value: int) -> None:
        told = Rate(flags, value)
        # 15 is JobObjectCpuRateControlInformation; 1 | 4 is enabled with a hard cap.
        if not kernel.SetInformationJobObject(job, 15, ctypes.byref(told), ctypes.sizeof(told)):
            raise ctypes.WinError(ctypes.get_last_error())

    rate(1 | 4, 10000 // os.cpu_count())
    if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        rate(0, 0)


def slow_machine():
    return _windows() if sys.platform == "win32" else _linux()
