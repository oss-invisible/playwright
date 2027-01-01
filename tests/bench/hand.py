"""The mouse and the keyboard of the system: ``SendInput`` on Windows (``tests/_system_input.py``), XTEST on the display
of the job on Linux. Positions are physical pixels of the screen, keys are physical keys named as ``KeyboardEvent.code``
names them, so the system applies the layout. An event of them enters the browser through the queue of the system, as one
of a mouse or a keyboard does.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys

#: code: (scan code of Windows, extended, key code of the X server)
KEYS = {
    "KeyA": (0x1E, False, 38), "Digit2": (0x03, False, 11), "ShiftLeft": (0x2A, False, 50),
    "ControlLeft": (0x1D, False, 37), "Escape": (0x01, False, 9),
}
#: layout: (identifier of Windows, name of XKB)
LAYOUTS = {"us": ("00000409", "us"), "fr": ("0000040C", "fr")}


class XHand:
    def __init__(self, display: str) -> None:
        self.x11 = ctypes.CDLL("libX11.so.6")
        self.xtst = ctypes.CDLL("libXtst.so.6")
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XFlush.argtypes = [ctypes.c_void_p]
        self.xtst.XTestFakeMotionEvent.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.display = self.x11.XOpenDisplay(display.encode())
        assert self.display, "XOpenDisplay failed"

    def move(self, x: float, y: float) -> None:
        self.xtst.XTestFakeMotionEvent(self.display, -1, round(x), round(y), 0)
        self.x11.XFlush(self.display)

    def button(self, down: bool) -> None:
        self.xtst.XTestFakeButtonEvent(self.display, 1, int(down), 0)
        self.x11.XFlush(self.display)

    def key(self, code: str, down: bool) -> None:
        self.xtst.XTestFakeKeyEvent(self.display, KEYS[code][2], int(down), 0)
        self.x11.XFlush(self.display)

    def layout(self, name: str) -> None:
        subprocess.run(["setxkbmap", LAYOUTS[name][1]], check=True)


class WindowsHand:
    SCANCODE, KEYUP, EXTENDED = 0x0008, 0x0002, 0x0001

    def __init__(self) -> None:
        from _system_input import SystemInput

        self.system = SystemInput()

    def move(self, x: float, y: float) -> None:
        self.system.move(x, y)

    def button(self, down: bool) -> None:
        self.system.button(("down" if down else "up", "left"))

    def key(self, code: str, down: bool) -> None:
        scan, extended, _ = KEYS[code]
        flags = self.SCANCODE | (0 if down else self.KEYUP) | (self.EXTENDED if extended else 0)
        self.system._send(self.system._input(type=1, ki=self.system._key(0, scan, flags, 0, 0)))

    def layout(self, name: str) -> None:
        """The layout of the window in front, as the language bar sets it."""
        from ctypes import wintypes

        user32 = self.system._user32
        user32.LoadKeyboardLayoutW.restype = wintypes.HANDLE
        handle = user32.LoadKeyboardLayoutW(LAYOUTS[name][0], 1)
        assert handle, "the layout %s did not load" % name
        assert user32.PostMessageW(user32.GetForegroundWindow(), 0x0050, 0, ctypes.c_void_p(handle)), "layout not asked"


def hand():
    return WindowsHand() if sys.platform == "win32" else XHand(os.environ["DISPLAY"])
