"""The mouse and the keyboard of the system (``SendInput``): the input of a user, for the reference a test measures retail Firefox with. Windows only.

The points are physical pixels of the primary screen. A key is a virtual key, so the browser hears what a keyboard gives it.
"""
from __future__ import annotations

import ctypes
from typing import Tuple

#: The virtual keys the tests press.
KEYS = {"tab": 0x09, "enter": 0x0D, "shift": 0x10, "control": 0x11, "alt": 0x12}


class SystemInput:
    MOVE, ABSOLUTE = 0x0001, 0x8000
    BUTTONS = {("down", "left"): 0x0002, ("up", "left"): 0x0004, ("down", "right"): 0x0008, ("up", "right"): 0x0010}
    KEYUP = 0x0002
    WHEEL = 0x0800
    WM_SETTEXT, WM_GETTEXT = 0x000C, 0x000D
    WM_COMMAND, IDOK = 0x0111, 1

    def __init__(self) -> None:
        from ctypes import wintypes

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t)]

        class EVENT(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

        class INPUT(ctypes.Structure):
            _anonymous_ = ("event",)
            _fields_ = [("type", wintypes.DWORD), ("event", EVENT)]

        class GUITHREADINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                        ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND), ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                        ("rcCaret", wintypes.RECT)]

        self._input, self._mouse, self._key, self._thread_info = INPUT, MOUSEINPUT, KEYBDINPUT, GUITHREADINFO
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.GetForegroundWindow.restype = wintypes.HWND
        self._user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self._user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
        self._user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p]
        self._user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p]
        self._user32.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
        self._user32.GetDlgItem.restype = wintypes.HWND
        self._user32.IsWindowEnabled.argtypes = [wintypes.HWND]
        self._user32.SetProcessDPIAware()

    def _send(self, event) -> None:
        assert self._user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) == 1, "SendInput refused the event: error %d" % ctypes.get_last_error()

    def _send_mouse(self, flags: int, dx: int = 0, dy: int = 0) -> None:
        self._send(self._input(type=0, mi=self._mouse(dx, dy, 0, flags, 0, 0)))

    def _send_key(self, vk: int, flags: int) -> None:
        self._send(self._input(type=1, ki=self._key(vk, 0, flags, 0, 0)))

    def move(self, x: float, y: float) -> None:
        width, height = self._user32.GetSystemMetrics(0), self._user32.GetSystemMetrics(1)
        self._send_mouse(self.MOVE | self.ABSOLUTE, round(x * 65535 / (width - 1)), round(y * 65535 / (height - 1)))

    def shift(self, dx: int, dy: int) -> None:
        """One movement in the counts of the mouse, as a device gives it: the raw input of a window reads them as they are."""
        self._send_mouse(self.MOVE, dx, dy)

    def button(self, step: Tuple[str, str], count: int = 1) -> None:
        self._send_mouse(self.BUTTONS[step])  # the system counts the clicks itself

    def wheel(self, delta: int) -> None:
        """One turn of the wheel as Windows counts it: -120 is a notch towards the user, which scrolls the page down."""
        self._send(self._input(type=0, mi=self._mouse(0, 0, delta & 0xFFFFFFFF, self.WHEEL, 0, 0)))

    def key(self, name: str, *held: str) -> None:
        """One press of ``name`` (a key of :data:`KEYS`, or a letter or a digit) with the keys of ``held`` down."""
        codes = [KEYS.get(part, ord(part.upper()[0])) for part in (*held, name)]
        for code in codes:
            self._send_key(code, 0)
        for code in reversed(codes):
            self._send_key(code, self.KEYUP)

    def _class_of(self, hwnd) -> str:
        name = ctypes.create_unicode_buffer(256)
        return name.value if hwnd and self._user32.GetClassNameW(hwnd, name, 256) else ""

    def _front(self):
        """``(window in front, its control with the focus)``, None for what there is none of."""
        window = self._user32.GetForegroundWindow()
        info = self._thread_info()
        info.cbSize = ctypes.sizeof(info)
        focused = None
        if window and self._user32.GetGUIThreadInfo(self._user32.GetWindowThreadProcessId(window, None), ctypes.byref(info)):
            focused = info.hwndFocus
        return window, focused

    def foreground(self) -> Tuple[str, str]:
        """``(class of the window in front, class of its control with the focus)``, "" for what there is none of."""
        window, focused = self._front()
        return self._class_of(window), self._class_of(focused)

    def focused_text(self) -> str:
        """What the control with the focus of the window in front holds (``WM_GETTEXT``), "" without one."""
        focused = self._front()[1]
        held = ctypes.create_unicode_buffer(1024)
        if focused:
            self._user32.SendMessageW(focused, self.WM_GETTEXT, len(held), held)
        return held.value

    def set_focused_text(self, characters: str) -> None:
        """Puts ``characters`` in the control with the focus of the window in front at once (``WM_SETTEXT``), with no key of the user."""
        focused = self._front()[1]
        assert focused, "no control of the system has the focus"
        self._user32.SendMessageW(focused, self.WM_SETTEXT, 0, ctypes.create_unicode_buffer(characters))

    def dialog_in_front(self, *items: int):
        """The dialog of the system in front, once it has its OK button, enabled, and the controls ``items``; None until then."""
        window = self._front()[0]
        if self._class_of(window) != "#32770":
            return None
        button = self._user32.GetDlgItem(window, self.IDOK)
        if not button or not self._user32.IsWindowEnabled(button) or not all(self._user32.GetDlgItem(window, item) for item in items):
            return None
        return window

    def set_item_text(self, window, item: int, characters: str) -> None:
        """Puts ``characters`` in the control ``item`` of the dialog ``window`` at once (``WM_SETTEXT``), whichever control has the focus."""
        self._user32.SendMessageW(self._user32.GetDlgItem(window, item), self.WM_SETTEXT, 0, ctypes.create_unicode_buffer(characters))

    def press_ok(self, window) -> None:
        """The command of the OK button of the dialog ``window``, posted to it: whichever control has the focus, and with no key and no click of the system."""
        posted = self._user32.PostMessageW(window, self.WM_COMMAND, self.IDOK, self._user32.GetDlgItem(window, self.IDOK))
        assert posted, "PostMessage refused the command: error %d" % ctypes.get_last_error()
