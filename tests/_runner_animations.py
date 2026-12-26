"""The system animations of a GitHub-hosted Windows runner are on before a browser reads them.

The Windows Server image of the runner has them off (``SPI_GETCLIENTAREAANIMATION`` false), the Windows 11 of a home has them on. Stock and retail Firefox read
that switch from the system: on theirs ``prefers-reduced-motion`` is ``reduce`` and their chrome runs no tab animation. Ours declares animations on for every
seed (``invisible_core``, ``ui.prefersReducedMotion``), so a comparison was of two different machines: a page read two values, and the first load of a new window
looked slower on ours by the tab animation alone (26/12, three runners, first load of a new window: with the animations off retail 249 ms and ours +15%; with them
on retail 356 ms, ours +6% and the engine without the client's driver +4%).

Only on a GitHub-hosted Windows runner, never on a PC. ``pytest_configure`` of ``tests/conftest.py`` turns them on in the controller, before any worker or test,
and puts them back when the session ends. A job that compares without pytest uses ``./.github/actions/retail-firefox``, which runs this file: on for the job.
"""
from __future__ import annotations

import os
import sys
from typing import Callable, Mapping, Optional

from _runner_toasts import on_a_github_windows_runner

SPI_GETCLIENTAREAANIMATION = 0x1042
SPI_SETCLIENTAREAANIMATION = 0x1043
# SPIF_UPDATEINIFILE | SPIF_SENDCHANGE: the windows that are open hear it.
TELL_EVERYONE = 3


class SystemAnimations:
    """The switch as Windows keeps it."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self._ctypes = ctypes
        self._call = ctypes.WinDLL("user32", use_last_error=True).SystemParametersInfoW
        self._call.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
        self._call.restype = wintypes.BOOL

    def on(self) -> bool:
        value = self._ctypes.c_int(0)
        if not self._call(SPI_GETCLIENTAREAANIMATION, 0, self._ctypes.byref(value), 0):
            raise self._ctypes.WinError(self._ctypes.get_last_error())
        return bool(value.value)

    def set(self, on: bool) -> None:
        # The new value travels in the pointer argument itself, as a BOOL.
        if not self._call(SPI_SETCLIENTAREAANIMATION, 0, self._ctypes.c_void_p(int(on)), TELL_EVERYONE):
            raise self._ctypes.WinError(self._ctypes.get_last_error())


def before_the_tests(platform: str, environ: Mapping[str, str], is_worker: bool,
                     switch: Callable[[], SystemAnimations] = SystemAnimations) -> Optional[Callable[[], None]]:
    """Turns the animations on. The function that puts them back, or ``None`` when nothing was changed. A switch that stays off is raised."""
    if is_worker or not on_a_github_windows_runner(platform, environ):
        return None
    animations = switch()
    if animations.on():
        return None
    animations.set(True)
    if not animations.on():
        raise RuntimeError("the system animations of the runner are still off: a comparison with stock or retail would be of two different machines")
    return lambda: animations.set(False)


if __name__ == "__main__":
    before_the_tests(sys.platform, os.environ, False)
