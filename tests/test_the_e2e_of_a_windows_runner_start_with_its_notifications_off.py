"""On a GitHub-hosted Windows runner the notifications go off before the tests (tests/_runner_toasts.py).

A toast of the runner that holds the front of the desktop leaves no window of a test able to take it (26/12: a whole part of the Windows e2e red, with our browser and with the retail of reference). The registry,
the service and the processes here are doubles: nothing of the machine that runs this file is read, written or restarted.
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import subprocess
from pathlib import Path

import pytest

RUNNER = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted"}
BOTH = {
    (r"Software\Microsoft\Windows\CurrentVersion\PushNotifications", "ToastEnabled"): (0, "REG_DWORD"),
    (r"Software\Policies\Microsoft\Windows\CurrentVersion\PushNotifications", "NoToastApplicationNotification"): (1, "REG_DWORD"),
}
SWITCH, POLICY = list(BOTH)


def _toasts():
    assert importlib.util.find_spec("_runner_toasts") is not None, "the tests of a Windows runner start with its notifications on"
    return importlib.import_module("_runner_toasts")


class _Key:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class Registry:
    """The calls of ``winreg`` the module makes."""

    HKEY_CURRENT_USER, KEY_SET_VALUE, REG_DWORD = "HKEY_CURRENT_USER", "KEY_SET_VALUE", "REG_DWORD"

    def __init__(self, values=(), refuses=False):
        self.values, self.written, self.refuses = dict(values), {}, refuses

    def OpenKey(self, root, path):
        assert root == self.HKEY_CURRENT_USER
        if not any(key == path for key, _name in self.values):
            raise FileNotFoundError(path)
        return _Key(path)

    def QueryValueEx(self, key, name):
        if (key.path, name) not in self.values:
            raise FileNotFoundError(name)
        return self.values[(key.path, name)]

    def CreateKeyEx(self, root, path, reserved, access):
        assert (root, access) == (self.HKEY_CURRENT_USER, self.KEY_SET_VALUE)
        if self.refuses:
            raise PermissionError(path)
        return _Key(path)

    def SetValueEx(self, key, name, reserved, kind, data):
        self.written[(key.path, name)] = self.values[(key.path, name)] = (data, kind)


def _before(platform="win32", environ=RUNNER, worker=False, values=(), in_front=(4, "explorer.exe")):
    registry, steps = Registry(values), []

    def restart():
        steps.append(("restarted", len(registry.written)))
        return ["WpnUserService_1a2b"]

    def front():
        steps.append(("front asked", None))
        return in_front

    def end(pid):
        steps.append(("ended", pid))

    done = _toasts().before_the_tests(platform, environ, worker, registry=registry, restart=restart, front=front, end=end)
    return done, registry.written, steps


@pytest.mark.parametrize("values", [{}, {SWITCH: (1, "REG_DWORD"), POLICY: (1, "REG_DWORD")}, {SWITCH: (0, "REG_DWORD")}], ids=["none", "switch-on", "policy-missing"])
def test_on_a_windows_runner_of_github_both_switches_go_off_and_the_service_is_restarted_after_them(values):
    done, written, steps = _before(values=values)
    assert written == BOTH and steps == [("restarted", 2), ("front asked", None)] and "WpnUserService_1a2b" in done[-1]


def test_switches_that_are_off_already_are_not_written_and_nothing_is_restarted():
    done, written, steps = _before(values=BOTH)
    assert written == {} and steps == [("front asked", None)] and done == ["the notifications were already off"]


@pytest.mark.parametrize("values", [{}, BOTH], ids=["on", "off-already"])
def test_a_notification_that_holds_the_front_is_ended(values):
    done, _written, steps = _before(values=values, in_front=(77, "ShellExperienceHost.exe"))
    assert steps[-1] == ("ended", 77) and "77" in done[-1]


@pytest.mark.parametrize("platform, environ, worker", [
    ("win32", {}, False),  # a PC
    ("win32", {"GITHUB_ACTIONS": "true"}, False),
    ("win32", {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "self-hosted"}, False),
    ("linux", RUNNER, False),
    ("win32", RUNNER, True),  # a worker of the session: its controller did it
])
def test_nothing_is_read_or_written_anywhere_else(platform, environ, worker):
    assert _before(platform, environ, worker, in_front=(77, "ShellExperienceHost.exe")) == ([], {}, [])


def test_a_registry_that_refuses_is_not_passed_over():
    toasts = _toasts()
    with pytest.raises(PermissionError):
        toasts.silence(Registry(refuses=True), lambda: [], lambda: (0, ""), lambda pid: None)


def test_a_restart_that_fails_is_raised(monkeypatch):
    toasts, asked = _toasts(), []

    def run(command, **how):
        asked.append((command, how))
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(toasts.subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        toasts.restart_the_notification_service()
    (command, how), = asked
    assert command[:3] == ["powershell", "-NoProfile", "-Command"] and "Get-Service WpnUserService* | Restart-Service -Force" in command[3] and "-ErrorAction Stop" in command[3]
    assert how["check"] is True and how["timeout"] == 60


def test_the_controller_of_every_session_asks_for_it():
    """The one place every e2e passes through: ``pytest_configure`` of ``tests/conftest.py``, whatever starts pytest, told whether it is a worker."""
    tree = ast.parse((Path(__file__).parent / "conftest.py").read_text(encoding="utf-8"))
    configure, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "pytest_configure"]
    asked = [ast.unparse(call) for call in ast.walk(configure) if isinstance(call, ast.Call) and ast.unparse(call.func) == "_runner_toasts.before_the_tests"]
    assert asked == ["_runner_toasts.before_the_tests(sys.platform, os.environ, hasattr(config, 'workerinput'))"]
