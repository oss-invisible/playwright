"""Probe, no browser: two windows of one thread, a window of another process in front. Does ::SetFocus(A) raise A above B? Does SetWindowPos(HWND_TOP, NOACTIVATE)?"""
import ctypes
import os
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
from _foreign_window import foreign_window  # noqa: E402

u = ctypes.WinDLL("user32", use_last_error=True)
k = ctypes.WinDLL("kernel32")
u.CreateWindowExW.restype = wintypes.HWND
u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD] + [ctypes.c_int] * 4 + [
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
for f in (u.GetForegroundWindow, u.GetActiveWindow, u.SetFocus):
    f.restype = wintypes.HWND
u.SetFocus.argtypes = [wintypes.HWND]
u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
u.EnumThreadWindows.argtypes = [wintypes.DWORD, CALLBACK, wintypes.LPARAM]


def pump():
    message = wintypes.MSG()
    end = time.time() + 0.5
    while time.time() < end:
        while u.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            u.DispatchMessageW(ctypes.byref(message))
        time.sleep(0.01)


def main():
    names = {}

    def say(when):
        order = []

        def note(window, _):
            if window in names:
                order.append(names[window])
            return True

        u.EnumThreadWindows(k.GetCurrentThreadId(), CALLBACK(note), 0)
        print("ZORDER %-28s top->bottom=%s active=%s foreground_is_ours=%s" % (
            when, "".join(order), names.get(u.GetActiveWindow()), u.GetForegroundWindow() in names), flush=True)

    for turn in range(5):
        with foreign_window() as other:
            names.clear()
            windows = {}
            for name in "AB":
                windows[name] = u.CreateWindowExW(0, "STATIC", name, 0x00CF0000, 100, 100, 300, 200, None, None, None, None)
                names[windows[name]] = name
            other.front()
            for name in "AB":
                u.ShowWindow(windows[name], 4)      # SW_SHOWNOACTIVATE
                pump()
            say("%d shown A then B" % turn)
            u.SetFocus(windows["B"])
            pump()
            say("%d SetFocus(B)" % turn)
            u.SetFocus(windows["A"])
            pump()
            say("%d SetFocus(A)" % turn)
            u.SetWindowPos(windows["A"], None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)    # HWND_TOP, NOSIZE|NOMOVE|NOACTIVATE
            pump()
            say("%d SetWindowPos(A, top)" % turn)
            for window in windows.values():
                u.DestroyWindow(wintypes.HWND(window))


main()
