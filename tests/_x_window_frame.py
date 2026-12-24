"""What the X server says about the real window of a popup, and a root window that answers as a window manager does: the two things the declared-frame e2e of Linux needs.

The engine tells a page a declared frame around a popup (``outerWidth`` is the size declared at birth, whatever the real window is), so a page cannot read whether the
GTK window of the popup really has the declared frame in its client area or has Mozilla's own: the real window is a thing of the X server. ``XFrame`` reads its width
through a connection of its own to the display (libX11, as ``_os_focus.XFocus``, whose connection and window lookup by title this reuses), and puts on the root window
what a window manager puts there and a widget could read: ``_NET_SUPPORTING_WM_CHECK`` on the root and on a checking window, and ``_NET_WM_STATE_FULLSCREEN`` in
``_NET_SUPPORTED`` (what ``gdk_x11_screen_supports_net_wm_hint`` asks), with no window manager started and no window reparented. ``a_window_manager`` starts a real one
(openbox) on a display, which reparents each window into a frame of its own: ``XFrame.client_titled`` then finds the window the engine made wherever it is in the tree.
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import subprocess
import time
from typing import Iterator, Optional

from _os_focus import XFocus, _XWindowAttributes
from _waits import wait_until

#: ``XA_ATOM`` and ``XA_WINDOW`` (``Xatom.h``), ``PropModeReplace`` (``X.h``).
_XA_ATOM, _XA_WINDOW, _PROP_MODE_REPLACE = 4, 33, 0


class XFrame(XFocus):
    """An X connection that reads the real size of a toplevel and makes the root answer as a window manager."""

    def __init__(self, display: str) -> None:
        super().__init__(display)
        x11 = self.x11
        x11.XCreateSimpleWindow.restype = ctypes.c_ulong
        x11.XCreateSimpleWindow.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
                                            ctypes.c_ulong, ctypes.c_ulong)
        x11.XChangeProperty.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
        x11.XDeleteProperty.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong)
        x11.XDestroyWindow.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        self._check_window: Optional[int] = None
        self._atom = lambda name: x11.XInternAtom(self.connection, name, False)

    def width_of(self, window: int) -> int:
        """The width of a toplevel in device pixels, as the X server has it (the window the engine made, not a number the engine says)."""
        attributes = _XWindowAttributes()
        self.x11.XGetWindowAttributes(self.connection, window, ctypes.byref(attributes))
        return int(attributes.width)

    def client_titled(self, title: str) -> Optional[int]:
        """The one viewable window with a ``_NET_WM_NAME`` starting with ``title``, at any depth below the root (a window manager puts a window into a frame), or None."""
        found = self._all_titled(title)
        return found[0] if len(found) == 1 else None

    def count_titled(self, title: str) -> int:
        """How many viewable windows have a ``_NET_WM_NAME`` starting with ``title``."""
        return len(self._all_titled(title))

    def _all_titled(self, title: str) -> list:
        found, seen = [], [self.root]
        while seen:
            root, parent, children, count = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_uint()
            if not self.x11.XQueryTree(self.connection, seen.pop(), ctypes.byref(root), ctypes.byref(parent), ctypes.byref(children), ctypes.byref(count)):
                continue
            try:
                windows = [int(children[i]) for i in range(count.value)]
            finally:
                if children:
                    self.x11.XFree(children)
            seen.extend(windows)
            found.extend(window for window in windows if self._title(window).startswith(title) and self._viewable(window))
        return found

    def answer_as_a_window_manager(self) -> None:
        """The properties of a window manager: the root and a checking window name the checking window, and the root lists ``_NET_WM_STATE_FULLSCREEN``."""
        x11 = self.x11
        self._check_window = int(x11.XCreateSimpleWindow(self.connection, self.root, -10, -10, 1, 1, 0, 0, 0))
        check = (ctypes.c_long * 1)(self._check_window)
        fullscreen = (ctypes.c_long * 1)(self._atom(b"_NET_WM_STATE_FULLSCREEN"))
        for window in (self.root, self._check_window):
            x11.XChangeProperty(self.connection, window, self._atom(b"_NET_SUPPORTING_WM_CHECK"), _XA_WINDOW, 32, _PROP_MODE_REPLACE, ctypes.addressof(check), 1)
        x11.XChangeProperty(self.connection, self.root, self._atom(b"_NET_SUPPORTED"), _XA_ATOM, 32, _PROP_MODE_REPLACE, ctypes.addressof(fullscreen), 1)
        x11.XSync(self.connection, False)

    def window_manager_check(self) -> Optional[int]:
        """The checking window the root names (``_NET_SUPPORTING_WM_CHECK``), read back from the server, or None when the root names none."""
        kind, size, count, left, data = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p()
        status = self.x11.XGetWindowProperty(self.connection, self.root, self._atom(b"_NET_SUPPORTING_WM_CHECK"), 0, 1, False, _XA_WINDOW, ctypes.byref(kind),
                                             ctypes.byref(size), ctypes.byref(count), ctypes.byref(left), ctypes.byref(data))
        if status != 0 or not data.value or count.value != 1:
            return None
        try:
            return int(ctypes.c_long.from_address(data.value).value)
        finally:
            self.x11.XFree(data)

    def stop_answering(self) -> None:
        """The root as it was: no property, no checking window."""
        if self._check_window is None or self.connection is None:
            return
        for name in (b"_NET_SUPPORTED", b"_NET_SUPPORTING_WM_CHECK"):
            self.x11.XDeleteProperty(self.connection, self.root, self._atom(name))
        self.x11.XDestroyWindow(self.connection, self._check_window)
        self.x11.XSync(self.connection, False)
        self._check_window = None


#: The deadline of a window manager's start, in seconds.
_WINDOW_MANAGER_START_S = 60


@contextlib.contextmanager
def a_window_manager(display: str) -> Iterator[None]:
    """openbox, a real window manager, on ``display`` from the moment the root window names it (``_NET_SUPPORTING_WM_CHECK``) until the end of the block."""
    process = subprocess.Popen(["openbox", "--sm-disable"], env={**os.environ, "DISPLAY": display}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        x = XFrame(display)
        try:
            wait_until(lambda: x.window_manager_check() is not None or process.poll() is not None, _WINDOW_MANAGER_START_S, lambda: time.sleep(0.1))
            assert x.window_manager_check() is not None and process.poll() is None, "openbox did not take the display %r (exit %r)" % (display, process.poll())
        finally:
            x.close()
        yield
    finally:
        process.terminate()
        try:
            process.wait(30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(30)
