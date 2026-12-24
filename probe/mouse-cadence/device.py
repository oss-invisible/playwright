"""A pointing device of a fixed report rate, made with SendInput (Windows only).

Relative moves with the pointer acceleration off and speed 10: one count is one physical pixel.
Every report's send time (QueryPerformanceCounter, ms) and the cursor position read after it are kept.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes as w

MOVE, LEFTDOWN, LEFTUP = 0x0001, 0x0002, 0x0004
user32 = ctypes.WinDLL("user32", use_last_error=True)
winmm = ctypes.WinDLL("winmm")


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _UNION)]


def setup() -> None:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    winmm.timeBeginPeriod(1)
    accel = (ctypes.c_int * 3)(0, 0, 0)
    user32.SystemParametersInfoW(0x0004, 0, accel, 0)  # SPI_SETMOUSE
    user32.SystemParametersInfoW(0x0071, 0, ctypes.c_void_p(10), 0)  # SPI_SETMOUSESPEED


def now_ms() -> float:
    return time.perf_counter() * 1000


def send(dx: int = 0, dy: int = 0, flags: int = MOVE) -> None:
    item = INPUT(type=0)
    item.mi = MOUSEINPUT(dx, dy, 0, flags, 0, 0)
    _send(item)


def wheel(delta: int = -120) -> None:
    item = INPUT(type=0)
    item.mi = MOUSEINPUT(0, 0, delta & 0xFFFFFFFF, 0x0800, 0, 0)
    _send(item)


def key(up: bool, vk: int = 0x41) -> None:
    item = INPUT(type=1)
    item.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), 2 if up else 0, 0, 0)
    _send(item)


def _send(item: INPUT) -> None:
    if user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(INPUT)) != 1:
        raise OSError(f"SendInput failed: {ctypes.get_last_error()}")


def cursor() -> tuple:
    p = w.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def warp(x: int, y: int) -> None:
    user32.SetCursorPos(x, y)


def replay(deltas: list, rate: int) -> list:
    """One report every 1/rate s (busy wait). A (0, 0) delta is sent too: the caller decides."""
    period = 1000.0 / rate
    start = now_ms() + 5
    out = []
    for i, (dx, dy) in enumerate(deltas):
        due = start + i * period
        while now_ms() < due:
            pass
        t = now_ms()
        send(dx, dy)
        out.append((t, dx, dy, *cursor()))
    return out


def deltas_of(start: tuple, points: list) -> list:
    """Integer deltas through the rounded points, without the empty reports a mouse never sends."""
    out, at = [], start
    for x, y in points:
        p = (round(x), round(y))
        if p != at:
            out.append((p[0] - at[0], p[1] - at[1]))
            at = p
    return out
