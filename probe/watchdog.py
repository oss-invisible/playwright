"""TEMPORARY probe, never merged: who stops the browser's main thread.

Three detectors: the heartbeat Juggler writes from the parent's main thread (Gecko's event loop), WM_NULL to every MozillaWindowClass window on every desktop
(the Win32 message loop), and this process's own loop gaps (the whole machine). On a stall it writes what it sees and two minidumps of the parent, 1.5 s apart.
"""
import ctypes
import json
import os
import pathlib
import sys
import threading
import time
from ctypes import wintypes as w

import psutil

BASE = pathlib.Path(sys.argv[1])
OUT = BASE / "watchdog"
OUT.mkdir(parents=True, exist_ok=True)
STALL_MS = 5000  # the losses seen take 6 s and more; a browser closing its windows is not one
MAX_EPISODES = 20

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dbghelp = ctypes.WinDLL("dbghelp", use_last_error=True)
ENUMWIN = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
ENUMDESK = ctypes.WINFUNCTYPE(w.BOOL, w.LPWSTR, w.LPARAM)
user32.GetProcessWindowStation.restype = w.HANDLE
user32.EnumDesktopsW.argtypes = (w.HANDLE, ENUMDESK, w.LPARAM)
user32.OpenDesktopW.restype = w.HANDLE
user32.OpenDesktopW.argtypes = (w.LPCWSTR, w.DWORD, w.BOOL, w.DWORD)
user32.SetThreadDesktop.argtypes = (w.HANDLE,)
user32.CloseDesktop.argtypes = (w.HANDLE,)
user32.EnumDesktopWindows.argtypes = (w.HANDLE, ENUMWIN, w.LPARAM)
user32.GetClassNameW.argtypes = (w.HWND, w.LPWSTR, ctypes.c_int)
user32.GetWindowThreadProcessId.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))
user32.GetWindowThreadProcessId.restype = w.DWORD
user32.SendMessageTimeoutW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.POINTER(ctypes.c_size_t))
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
user32.FindWindowW.restype = w.HWND
user32.GetForegroundWindow.restype = w.HWND
kernel32.OpenProcess.restype = w.HANDLE
kernel32.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
kernel32.CreateFileW.restype = w.HANDLE
kernel32.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
kernel32.CloseHandle.argtypes = (w.HANDLE,)
dbghelp.MiniDumpWriteDump.argtypes = (w.HANDLE, w.DWORD, w.HANDLE, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
dbghelp.MiniDumpWriteDump.restype = w.BOOL


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("flags", w.DWORD)] + [(n, w.HWND) for n in ("active", "focus", "capture", "menuOwner", "moveSize", "caret")] + [("rc", w.RECT)]


lock = threading.Lock()
dumping = threading.Lock()
WINDOWS = {}  # desktop -> {"t": ms, "rows": [...], "foreground": ...}


def now_ms():
    return int(time.time() * 1000)


def log(record):
    record["w"] = now_ms()
    with lock:
        with open(OUT / "watchdog.jsonl", "a", encoding="utf-8") as out:
            out.write(json.dumps(record) + "\n")


def ping(hwnd, timeout=1500):
    result = ctypes.c_size_t()
    start = time.monotonic()
    ok = user32.SendMessageTimeoutW(hwnd, 0, 0, 0, 0, timeout, ctypes.byref(result))
    return bool(ok), int((time.monotonic() - start) * 1000)


def desktop_loop(name):
    handle = user32.OpenDesktopW(name, 0, False, 0x10000000)
    if not handle:
        log({"k": "nodesktop", "name": name, "error": ctypes.get_last_error()})
        return
    if not user32.SetThreadDesktop(handle):
        log({"k": "nosetdesktop", "name": name, "error": ctypes.get_last_error()})
        return
    empty = 0
    while empty < 20:
        found = []

        @ENUMWIN
        def each(hwnd, _):
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value == "MozillaWindowClass":
                found.append(hwnd)
            return True

        user32.EnumDesktopWindows(handle, each, 0)
        empty = 0 if found else empty + 1
        rows = []
        for hwnd in found:
            pid = w.DWORD()
            tid = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            ok, ms = ping(hwnd)
            info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
            user32.GetGUIThreadInfo(tid, ctypes.byref(info))
            row = {"hwnd": hwnd, "pid": pid.value, "tid": tid, "answered": ok, "ms": ms, "visible": bool(user32.IsWindowVisible(hwnd)),
                   "iconic": bool(user32.IsIconic(hwnd)), "active": info.active, "focus": info.focus}
            rows.append(row)
            if not ok:
                log({"k": "wmnull", "desktop": name, **row})
        with lock:
            WINDOWS[name] = {"t": now_ms(), "foreground": user32.GetForegroundWindow(), "rows": rows}
        time.sleep(0.25)
    with lock:
        WINDOWS.pop(name, None)


def desktops_loop():
    running = {}
    station = user32.GetProcessWindowStation()
    while True:
        names = []

        @ENUMDESK
        def each(name, _):
            names.append(name)
            return True

        user32.EnumDesktopsW(station, each, 0)
        for name in names:
            if name not in running or not running[name].is_alive():
                running[name] = threading.Thread(target=desktop_loop, args=(name,), daemon=True)
                running[name].start()
        time.sleep(0.5)


def dump(pid, path):
    process = kernel32.OpenProcess(0x1F0FFF, False, pid)
    if not process:
        return "OpenProcess %d" % ctypes.get_last_error()
    handle = kernel32.CreateFileW(str(path), 0x40000000, 0, None, 2, 0x80, None)
    with dumping:  # dbghelp is not thread safe
        ok = dbghelp.MiniDumpWriteDump(process, pid, handle, 0x1000 | 0x20, None, None, None)
        error = ctypes.get_last_error()
    kernel32.CloseHandle(handle)
    kernel32.CloseHandle(process)
    return "ok" if ok else "MiniDumpWriteDump %d" % error


def threads(process):
    try:
        return {t.id: t.user_time + t.system_time for t in process.threads()}
    except psutil.Error:
        return {}


def machine():
    """CPU and memory of the machine, and the processes that took most of a second of CPU."""
    before = {}
    for p in psutil.process_iter(["name"]):
        try:
            before[p.pid] = (p, sum(p.cpu_times()[:2]))
        except psutil.Error:
            pass
    total = psutil.cpu_percent(interval=0.5)
    busy = []
    for pid, (p, spent) in before.items():
        try:
            used = sum(p.cpu_times()[:2]) - spent
        except psutil.Error:
            continue
        if used > 0.05 and pid:
            busy.append((round(used, 2), p.info["name"], pid))
    memory = psutil.virtual_memory()
    return {"cpu": total, "availMB": memory.available >> 20, "busy": sorted(busy, reverse=True)[:12]}


def episode(number, pid, why):
    tray = user32.FindWindowW("Shell_TrayWnd", None)
    with lock:
        desktops = json.loads(json.dumps(WINDOWS))
    record = {"k": "stall", "n": number, "pid": pid, "why": why, "tray": ping(tray) if tray else None, "desktops": desktops}
    try:
        parent = psutil.Process(pid)
        children = parent.children()
        record["cmd"] = " ".join(parent.cmdline())[:200]
    except psutil.Error as error:
        log({**record, "gone": str(error)})
        return
    first = threads(parent)
    record["dumps"] = [dump(pid, OUT / ("stall%02d-parent-%d-a.dmp" % (number, pid)))]
    for child in children:
        try:
            if child.cmdline()[-1] == "gpu":
                record["dumps"].append(dump(child.pid, OUT / ("stall%02d-gpu-%d.dmp" % (number, child.pid))))
                record["gpu"] = child.pid
        except (psutil.Error, IndexError):
            pass
    record["machine"] = machine()
    time.sleep(1.0)
    second = threads(parent)
    record["threadsCpu"] = sorted(((round(second[t] - first.get(t, 0), 2), t) for t in second), reverse=True)[:6]
    record["mainTid"] = min((r["tid"] for d in desktops.values() for r in d["rows"] if r["pid"] == pid), default=None)
    record["dumps"].append(dump(pid, OUT / ("stall%02d-parent-%d-b.dmp" % (number, pid))))
    log(record)


def main():
    threading.Thread(target=desktops_loop, daemon=True).start()
    log({"k": "start", "cpus": psutil.cpu_count()})
    stalled, episodes, last = set(), 0, time.monotonic()
    while True:
        time.sleep(0.25)
        gap = time.monotonic() - last
        last = time.monotonic()
        if gap > 1.5:
            log({"k": "machinegap", "s": round(gap, 2), "machine": machine()})
        try:
            beats = list(BASE.glob("rep-*/*.beat"))
        except OSError:
            continue
        for beat in beats:
            try:
                written, pid = int(beat.read_text() or 0), int(beat.stem)
            except (OSError, ValueError):
                continue
            age = now_ms() - written
            key = str(beat)
            if not written:
                continue
            if age < STALL_MS:
                if key in stalled:
                    stalled.discard(key)
                    log({"k": "resumed", "pid": pid})
                continue
            if key in stalled or not psutil.pid_exists(pid):
                continue
            with lock:
                if not any(r["pid"] == pid for d in WINDOWS.values() for r in d["rows"]):
                    continue
            stalled.add(key)
            if episodes < MAX_EPISODES:
                episodes += 1
                threading.Thread(target=episode, args=(episodes, pid, {"beatAgeMs": age, "watchdogGapS": round(gap, 2)})).start()
            else:
                log({"k": "stall-nodump", "pid": pid, "beatAgeMs": age})
        last = time.monotonic()


if __name__ == "__main__":
    main()
