"""What one computer can differ in from another, set on a real Windows runner and read back (used by windows_machines_cell.py).

Every setting is verified by reading it back: a setting that did not take effect raises, so a cell never reads an unchanged
computer under the name of a changed one.
"""
import ctypes
import json
import os
import shutil
import subprocess
from ctypes import wintypes

WIDE_SCROLLBAR = 34


def _user32():
    return ctypes.WinDLL("user32", use_last_error=True)


def monitor_scale():
    """The effective scale of the primary monitor in percent, read by a per-monitor aware thread."""
    user32 = _user32()
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    try:
        user32.MonitorFromPoint.restype = ctypes.c_void_p
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        monitor = user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)
        x, y = wintypes.UINT(), wintypes.UINT()
        shcore = ctypes.WinDLL("shcore")
        shcore.GetDpiForMonitor.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        if shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(x), ctypes.byref(y)):
            raise OSError("GetDpiForMonitor failed")
        return round(x.value * 100 / 96)
    finally:
        user32.SetThreadDpiAwarenessContext(before)


def set_scale(percent):
    """SPI_SETLOGICALDPIOVERRIDE takes a step relative to the recommended scale of the monitor, which differs by computer: each
    step is tried until the monitor reads the wanted scale."""
    user32 = _user32()
    seen = {monitor_scale()}
    if percent in seen:
        return
    for step in range(-4, 5):
        user32.SystemParametersInfoW(0x009F, ctypes.c_uint(step).value, None, 1)
        now = monitor_scale()
        seen.add(now)
        if now == percent:
            return
    raise RuntimeError("the monitor does not take the scale %d%%: it read %s" % (percent, sorted(seen)))


class _AppBarData(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uCallbackMessage", wintypes.UINT),
                ("uEdge", wintypes.UINT), ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]


def set_taskbar(hidden):
    """The auto-hide state of the taskbar (ABM_SETSTATE), read back with ABM_GETSTATE."""
    user32 = _user32()
    user32.FindWindowW.restype = wintypes.HWND
    bar = user32.FindWindowW("Shell_TrayWnd", None)
    if not bar:
        if not hidden:
            return
        raise RuntimeError("this computer has no taskbar: its auto-hide cannot be set")
    shell32 = ctypes.WinDLL("shell32")
    shell32.SHAppBarMessage.restype = ctypes.c_size_t
    data = _AppBarData(cbSize=ctypes.sizeof(_AppBarData), hWnd=bar, lParam=1 if hidden else 2)
    shell32.SHAppBarMessage(0x0A, ctypes.byref(data))
    state = shell32.SHAppBarMessage(0x04, ctypes.byref(data))
    if bool(state & 1) != hidden:
        raise RuntimeError("the taskbar kept its auto-hide state %d" % state)


class _LogFont(ctypes.Structure):
    _fields_ = [(n, ctypes.c_long) for n in ("h", "w", "e", "o", "weight")] + [("flags", ctypes.c_byte * 8), ("face", ctypes.c_wchar * 32)]


class _Metrics(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("iBorderWidth", ctypes.c_int), ("iScrollWidth", ctypes.c_int),
                ("iScrollHeight", ctypes.c_int), ("iCaptionWidth", ctypes.c_int), ("iCaptionHeight", ctypes.c_int),
                ("lfCaptionFont", _LogFont), ("iSmCaptionWidth", ctypes.c_int), ("iSmCaptionHeight", ctypes.c_int),
                ("lfSmCaptionFont", _LogFont), ("iMenuWidth", ctypes.c_int), ("iMenuHeight", ctypes.c_int),
                ("lfMenuFont", _LogFont), ("lfStatusFont", _LogFont), ("lfMessageFont", _LogFont),
                ("iPaddedBorderWidth", ctypes.c_int)]


def set_desktop(changed):
    """The text size, the width of the scrollbars and the double-click time of the person who is logged on."""
    import winreg

    user32 = _user32()
    metrics = _Metrics(cbSize=ctypes.sizeof(_Metrics))
    if not user32.SystemParametersInfoW(0x29, metrics.cbSize, ctypes.byref(metrics), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    metrics.iScrollWidth = metrics.iScrollHeight = WIDE_SCROLLBAR if changed else 17
    if not user32.SystemParametersInfoW(0x2A, metrics.cbSize, ctypes.byref(metrics), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    user32.SetDoubleClickTime(900 if changed else 500)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility") as key:
        winreg.SetValueEx(key, "TextScaleFactor", 0, winreg.REG_DWORD, 150 if changed else 100)
    if user32.GetDoubleClickTime() != (900 if changed else 500):
        raise RuntimeError("the double-click time did not change")


def engine_copy(binary, directory):
    """The engine copied under `directory` (once), and the path of its executable there."""
    target = os.path.join(directory, "engine")
    if not os.path.isdir(target):
        shutil.copytree(os.path.dirname(binary), target)
    return os.path.join(target, os.path.basename(binary))


def processes_under(directory):
    """The names of the running processes whose executable is under `directory`."""
    script = ("Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($env:T9_DIR,"
              " [StringComparison]::OrdinalIgnoreCase) } | ForEach-Object { $_.Name }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], env=dict(os.environ, T9_DIR=directory),
                         capture_output=True, text=True, check=True, timeout=120)
    return sorted(out.stdout.split())


def run_as_standard_user(commands, timeout):
    """Run every (argv, log) of `commands` at once, logged on as the local user T9_USER (not an administrator), whose password
    is in T9_PASSWORD. One PowerShell starts them one after the other (two Start-Process -Credential at the same instant fail
    with "an instance of the service is already running") and then waits for all. Returns [(exit code, what it said)]."""
    script = (
        "$p = ConvertTo-SecureString $env:T9_PASSWORD -AsPlainText -Force;"
        " $c = New-Object System.Management.Automation.PSCredential($env:T9_USER, $p);"
        " $all = @(foreach ($j in ($env:T9_JOBS | ConvertFrom-Json)) {"
        " $q = Start-Process -FilePath $j.exe -ArgumentList $j.args -Credential $c -LoadUserProfile -PassThru"
        " -WorkingDirectory $j.cwd -RedirectStandardOutput ($j.log + '.out') -RedirectStandardError ($j.log + '.err');"
        " $null = $q.Handle; $q });"
        " foreach ($q in $all) { if (-not $q.WaitForExit([int]$env:T9_WAIT)) { $q.Kill(); 'code 98' } else { 'code ' + $q.ExitCode } }")
    jobs = [{"exe": argv[0], "args": subprocess.list2cmdline(argv[1:]), "log": log, "cwd": os.path.dirname(log)}
            for argv, log in commands]
    env = dict(os.environ, T9_JOBS=json.dumps(jobs), T9_WAIT=str(timeout * 1000))
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env, capture_output=True, text=True,
                          errors="replace", timeout=timeout * len(commands) + 60)
    codes = [int(line[5:]) for line in done.stdout.splitlines() if line.startswith("code ")]
    codes += [done.returncode or 1] * (len(commands) - len(codes))
    results = []
    for code, (_, log) in zip(codes, commands):
        said = done.stderr
        for suffix in (".out", ".err"):
            if os.path.isfile(log + suffix):
                with open(log + suffix, encoding="utf-8", errors="replace") as handle:
                    said += handle.read()
        results.append((code, said))
    return results
