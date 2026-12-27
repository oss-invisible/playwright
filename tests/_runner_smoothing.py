"""The font smoothing of a GitHub-hosted Windows runner, turned off for one reading of retail and put back.

Retail takes the smoothing from the system, ours takes it from the persona (``font.system_text_quality``). A comparison with smoothing off therefore sets the runner
too: ``SPI_SETFONTSMOOTHING`` false is what Windows calls no smoothing, the value 0 of the persona. Only on a GitHub-hosted Windows runner, never on a PC.
"""
from __future__ import annotations

import contextlib
import os
import sys
from typing import Iterator

from _runner_toasts import on_a_github_windows_runner
from _stock_twin import BrokenControl

SPI_GETFONTSMOOTHING = 0x004A
SPI_SETFONTSMOOTHING = 0x004B
# SPIF_UPDATEINIFILE | SPIF_SENDCHANGE: the windows that are open hear it, and a process started after it reads it.
TELL_EVERYONE = 3


class FontSmoothing:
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
        if not self._call(SPI_GETFONTSMOOTHING, 0, self._ctypes.byref(value), 0):
            raise self._ctypes.WinError(self._ctypes.get_last_error())
        return bool(value.value)

    def set(self, on: bool) -> None:
        # The new value of this one travels in uiParam.
        if not self._call(SPI_SETFONTSMOOTHING, int(on), None, TELL_EVERYONE):
            raise self._ctypes.WinError(self._ctypes.get_last_error())


@contextlib.contextmanager
def without_font_smoothing() -> Iterator[None]:
    if not on_a_github_windows_runner(sys.platform, os.environ):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the font smoothing is changed on a GitHub-hosted Windows runner alone")
    smoothing = FontSmoothing()
    before = smoothing.on()
    smoothing.set(False)
    try:
        if smoothing.on():
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the runner did not turn its font smoothing off")
        yield
    finally:
        smoothing.set(before)
