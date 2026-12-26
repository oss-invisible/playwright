"""The Windows notifications of a GitHub-hosted runner are off before the tests.

A toast of the runner's own Windows is drawn by ShellExperienceHost.exe in a window of its own, "New notification". While it holds the front of the desktop no window a test opens can take it, and the tests that
read the focus or send input are red, with our browser and with the retail Firefox of reference: it is the lab, not the product (the record of the desktop named it, tests/_desktop_front.py).

Only on a GitHub-hosted Windows runner, never on a PC. The two switches go off in the registry of the user of the job and the notification service of that user (WpnUserService_*) is restarted: the switches
alone, or with the session told that its settings changed, left the next toast shown. Nothing is written or restarted when both are already off. Then the process of a notification that already holds the front
is ended, which Windows starts again by itself. ``pytest_configure`` of ``tests/conftest.py`` calls :func:`before_the_tests` in the controller, before any worker or test: every e2e of every job passes there,
``scripts/run_e2e.py`` or pytest by name.
"""
from __future__ import annotations

import importlib
import ntpath
import subprocess
from typing import Any, Callable, List, Mapping, Tuple

#: ``(key of HKEY_CURRENT_USER, value, data)``: the switch of the settings, and the policy that turns the toasts of the applications off.
OFF = (
    (r"Software\Microsoft\Windows\CurrentVersion\PushNotifications", "ToastEnabled", 0),
    (r"Software\Policies\Microsoft\Windows\CurrentVersion\PushNotifications", "NoToastApplicationNotification", 1),
)
#: The program that draws a toast.
HOST = "shellexperiencehost.exe"


def on_a_github_windows_runner(platform: str, environ: Mapping[str, str]) -> bool:
    return platform == "win32" and environ.get("GITHUB_ACTIONS") == "true" and environ.get("RUNNER_ENVIRONMENT") == "github-hosted"


def front() -> Tuple[int, str]:
    """``(pid, program)`` of the foreground window; ``(0, "")`` when there is none, ``(pid, "")`` when its process cannot be asked its name."""
    import ctypes
    from ctypes import wintypes

    from _desktop_front import _user32, _window

    user32 = _user32()
    hwnd = user32.GetForegroundWindow() or 0
    pid = _window(user32, hwnd)[0] if hwnd else 0
    if not pid:
        return 0, ""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    process = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return pid, ""
    path, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    try:
        kernel32.QueryFullProcessImageNameW(wintypes.HANDLE(process), 0, path, ctypes.byref(size))
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(process))
    return pid, ntpath.basename(path.value)


def end(pid: int) -> None:
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False)


def restart_the_notification_service() -> List[str]:
    """Restarts the notification service of the user, which then reads its switches again; the names restarted. A restart that fails is raised."""
    command = "Get-Service WpnUserService* | Restart-Service -Force -PassThru -ErrorAction Stop | ForEach-Object Name"
    done = subprocess.run(["powershell", "-NoProfile", "-Command", command], stdout=subprocess.PIPE, text=True, check=True, timeout=60)
    return done.stdout.split()


def _already_off(registry: Any) -> bool:
    for key, name, data in OFF:
        try:
            with registry.OpenKey(registry.HKEY_CURRENT_USER, key) as handle:
                if registry.QueryValueEx(handle, name) != (data, registry.REG_DWORD):
                    return False
        except FileNotFoundError:
            return False
    return True


def silence(registry: Any, restart: Callable[[], List[str]], front: Callable[[], Tuple[int, str]], end: Callable[[int], None]) -> List[str]:
    """Turns the toasts off (``registry``: the ``winreg`` module) and restarts the service, when they are not off already, and ends the notification in front, if any; what it did, one line each. A write that the
    registry refuses and a restart that fails are raised: tests must not run with a toast that may come back."""
    done = []
    if _already_off(registry):
        done.append("the notifications were already off")
    else:
        for key, name, data in OFF:
            with registry.CreateKeyEx(registry.HKEY_CURRENT_USER, key, 0, registry.KEY_SET_VALUE) as handle:
                registry.SetValueEx(handle, name, 0, registry.REG_DWORD, data)
            done.append("HKCU\\%s: %s = %d" % (key, name, data))
        done.append("restarted %s" % (", ".join(restart()) or "no service: there is no WpnUserService here"))
    pid, program = front()
    if program.lower() == HOST:
        end(pid)
        done.append("ended the notification that held the front (%s, pid %d)" % (program, pid))
    return done


def before_the_tests(platform: str, environ: Mapping[str, str], worker: bool, registry: Any = None, restart: Callable[[], List[str]] = restart_the_notification_service,
                     front: Callable[[], Tuple[int, str]] = front, end: Callable[[int], None] = end) -> List[str]:
    """:func:`silence` in the controller of a session on a GitHub-hosted Windows runner; in a ``worker`` and anywhere else nothing is read or written."""
    if worker or not on_a_github_windows_runner(platform, environ):
        return []
    return silence(registry or importlib.import_module("winreg"), restart, front, end)
