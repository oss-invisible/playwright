"""The stack watchdog of the tests that are not e2e: a test still running after ``INVPW_UNIT_WATCHDOG_S`` seconds (300) writes the stack
of every thread to the stderr of the process, and again every period. It fails nothing.

A job that hangs is cancelled at its ``timeout-minutes``; these lines, in the live log, say in which test and on which line. The mechanism
is ``tests/_stack_watchdog.py`` (a Python thread that holds the GIL), never a dump made without the GIL
(``tests/test_no_file_arms_a_gil_free_thread_dump.py``). The e2e tests have their own arming, to a file, in ``tests/conftest.py``.
"""
from __future__ import annotations

import os
import sys

import pytest

import _stack_watchdog

DEFAULT_S = 300


class UnitWatchdog:
    def __init__(self, seconds: float, handle) -> None:
        self.seconds = seconds
        self.handle = handle
        self.dog = _stack_watchdog.StackWatchdog()

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        if item.get_closest_marker("e2e") is not None:
            return (yield)
        self.dog.arm(item.nodeid, self.seconds, file=self.handle, announce=False)
        try:
            return (yield)
        finally:
            self.dog.cancel()

    def pytest_unconfigure(self, config) -> None:
        self.dog.cancel()
        self.handle.close()


def _stderr_of_the_run() -> int:
    """``sys.stderr``, not descriptor 2: in an xdist worker on Windows execnet points descriptor 2 at NUL and puts ``sys.stderr`` on a copy of the
    real one, so a dump written to descriptor 2 is lost. The same choice as pytest's own faulthandler plugin."""
    try:
        number = sys.stderr.fileno()
    except (AttributeError, ValueError):
        number = -1
    return number if number >= 0 else sys.__stderr__.fileno()


def register(config) -> None:
    """Call it from ``pytest_configure``: the capture of pytest is suspended there, so ``sys.stderr`` is the real one."""
    seconds = float(os.environ.get("INVPW_UNIT_WATCHDOG_S", DEFAULT_S))
    if seconds <= 0:
        return
    handle = os.fdopen(os.dup(_stderr_of_the_run()), "w", encoding="utf-8", errors="replace", buffering=1)
    config.pluginmanager.register(UnitWatchdog(seconds, handle), "unit-stack-watchdog")
