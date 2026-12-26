"""PROBE, never merged: CPU seconds of every thread of a set of processes, by the thread's name (Windows only).

One system snapshot per reading; a handle is kept open on every thread seen, so the final times of a thread that has
exited are still readable and its id is not reused.
"""
import ctypes
from ctypes import wintypes as W

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
TH32CS_SNAPTHREAD, QUERY_LIMITED = 0x4, 0x0800
INVALID = ctypes.c_void_p(-1).value


class THREADENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ThreadID", W.DWORD), ("th32OwnerProcessID", W.DWORD),
                ("tpBasePri", W.LONG), ("tpDeltaPri", W.LONG), ("dwFlags", W.DWORD)]


k32.CreateToolhelp32Snapshot.restype, k32.CreateToolhelp32Snapshot.argtypes = W.HANDLE, [W.DWORD, W.DWORD]
k32.Thread32First.restype, k32.Thread32First.argtypes = W.BOOL, [W.HANDLE, ctypes.POINTER(THREADENTRY32)]
k32.Thread32Next.restype, k32.Thread32Next.argtypes = W.BOOL, [W.HANDLE, ctypes.POINTER(THREADENTRY32)]
k32.OpenThread.restype, k32.OpenThread.argtypes = W.HANDLE, [W.DWORD, W.BOOL, W.DWORD]
k32.GetThreadTimes.restype, k32.GetThreadTimes.argtypes = W.BOOL, [W.HANDLE] + [ctypes.POINTER(W.FILETIME)] * 4
k32.CloseHandle.restype, k32.CloseHandle.argtypes = W.BOOL, [W.HANDLE]
k32.LocalFree.restype, k32.LocalFree.argtypes = W.HLOCAL, [W.HLOCAL]
k32.GetThreadDescription.restype = ctypes.c_long
k32.GetThreadDescription.argtypes = [W.HANDLE, ctypes.POINTER(ctypes.c_void_p)]


def _seconds(ft):
    return ((ft.dwHighDateTime << 32) + ft.dwLowDateTime) / 1e7


def _name(handle):
    pointer = ctypes.c_void_p()
    if k32.GetThreadDescription(handle, ctypes.byref(pointer)) < 0 or not pointer.value:
        return ""
    try:
        return ctypes.wstring_at(pointer.value)
    finally:
        k32.LocalFree(pointer.value)


class Threads:
    def __init__(self):
        self.known = {}  # tid -> [handle, pid, name, created, base, last]

    def _times(self, handle):
        created, exited, kernel, user = W.FILETIME(), W.FILETIME(), W.FILETIME(), W.FILETIME()
        if not k32.GetThreadTimes(handle, created, exited, kernel, user):
            return None
        return _seconds(created), _seconds(kernel) + _seconds(user)

    def read(self, pids):
        """Every thread of the processes in `pids`; new ones are opened."""
        snapshot = k32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
        if snapshot == INVALID:
            return
        try:
            entry = THREADENTRY32()
            entry.dwSize = ctypes.sizeof(entry)
            more = k32.Thread32First(snapshot, ctypes.byref(entry))
            while more:
                tid, pid = entry.th32ThreadID, entry.th32OwnerProcessID
                if pid in pids and tid not in self.known:
                    handle = k32.OpenThread(QUERY_LIMITED, False, tid)
                    if handle:
                        times = self._times(handle)
                        if times:
                            self.known[tid] = [handle, pid, "", times[0], 0.0, times[1]]
                        else:
                            k32.CloseHandle(handle)
                more = k32.Thread32Next(snapshot, ctypes.byref(entry))
        finally:
            k32.CloseHandle(snapshot)
        for one in self.known.values():
            times = self._times(one[0])
            if times:
                one[5] = times[1]
            if not one[2]:
                one[2] = _name(one[0])

    def start(self, pids):
        """A window begins: what has been spent until now does not count."""
        self.read(pids)
        for one in self.known.values():
            one[4] = one[5]

    def totals(self, kind_of_pid):
        """{"kind|name": [seconds, threads]} of the window. The first thread of a process without a name is "(main)"."""
        first = {}
        for one in self.known.values():
            if one[1] not in first or one[3] < first[one[1]]:
                first[one[1]] = one[3]
        out = {}
        for one in self.known.values():
            seconds = one[5] - one[4]
            name = "".join(c for c in one[2] if not c.isdigit()).strip(" #-_")
            if not name:
                name = "(main)" if one[3] == first[one[1]] else "(unnamed)"
            key = "%s|%s" % (kind_of_pid.get(one[1], "?"), name)
            got = out.setdefault(key, [0.0, 0])
            got[0] += seconds
            got[1] += 1
        return {k: [round(v[0], 3), v[1]] for k, v in out.items() if v[0] >= 0.05}

    def close(self):
        for one in self.known.values():
            k32.CloseHandle(one[0])
        self.known = {}
