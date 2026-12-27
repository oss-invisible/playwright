"""A pointer lock moves and fences the pointer of the X desktop only while the window of the browser has the focus.

Firefox holds the pointer under a lock by putting it on the centre of the window, again after each motion, and by fencing the client area with XFixes barriers, on the display the user works on. A lock
taken in a window that does not have the focus (the click of a client, never of a user: a user's click brings the window to the front first) must leave that pointer alone: where the user left it,
free to go anywhere, and not put anywhere when the lock ends. In front it holds the pointer as Firefox does.

THE SOURCE OF THE EXPECTATION is the rule of a desktop, not a retail browser: retail Firefox cannot take a lock from behind (a user cannot click a window without bringing it to the front), so a
program that does not have the focus does not move the pointer of the user. The Windows leg of the same rule is
tests/test_a_pointer_lock_confines_the_cursor_only_in_front_e2e.py.

The desktop is a private Xvfb with openbox; the window of another application takes the focus through ``XSetInputFocus``; the pointer is put with ``XWarpPointer`` (which a barrier does not hold) and moved
with XTEST relative motion (which a barrier holds, as a hand on a mouse).
"""
from __future__ import annotations

import ctypes
import sys
import time
from typing import Iterator, Tuple

import pytest

from _os_focus import _XWindowAttributes, a_display_of_its_own
from _waits import wait_until
from _x_window_frame import XFrame, a_window_manager

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not sys.platform.startswith("linux"), reason="X11: the Windows leg of the rule is test_a_pointer_lock_confines_the_cursor_only_in_front_e2e.py"),
]

_DEADLINE_S = 30.0
_REVERT_TO_PARENT = 2

#: Away from the browser window (its client area is 800x500 near the top left) and from the other application's window.
PARKED = (1860, 1040)

#: From the centre of the window, inside its middle half (where Firefox does not ask to recentre).
_OFF_CENTRE = (37, 23)

PAGE = ("data:text/html,<!doctype html><title>lockpage</title><body style='margin:0'><div id=l style='position:absolute;left:0;top:0;width:200px;height:150px;background:%23888'>l</div>"
        "<pre id=seen>0</pre><script>"
        "document.getElementById('l').addEventListener('click', e => e.currentTarget.requestPointerLock());"
        "document.addEventListener('mousemove', () => { const s = document.getElementById('seen'); s.textContent = +s.textContent + 1; }, true);"
        "</script>")

LOCKED = "() => !!document.pointerLockElement"
SEEN = "() => +document.getElementById('seen').textContent"


class Desktop(XFrame):
    """The pointer of the display and the window of another application."""

    def __init__(self, display: str) -> None:
        super().__init__(display)
        x11 = self.x11
        ulong_p, int_p, uint_p = ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint)
        x11.XMapWindow.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        x11.XWarpPointer.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_int)
        x11.XQueryPointer.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ulong_p, ulong_p, int_p, int_p, int_p, int_p, uint_p)
        x11.XTranslateCoordinates.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, int_p, int_p, ulong_p)
        self.xtst = ctypes.CDLL("libXtst.so.6")
        self.xtst.XTestFakeRelativeMotionEvent.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_ulong)

    def another_application(self) -> int:
        window = int(self.x11.XCreateSimpleWindow(self.connection, self.root, 1300, 600, 400, 300, 0, 0, 0))
        name = b"otherwindow"
        self.x11.XChangeProperty(self.connection, window, self.net_wm_name, self.utf8_string, 8, 0, ctypes.c_char_p(name), len(name))
        self.x11.XMapWindow(self.connection, window)
        self.x11.XSync(self.connection, False)
        return window

    def focus(self, title: str) -> None:
        """What a window manager does when the user clicks the window: the focus of the display on it, and no other window holds it."""
        assert wait_until(lambda: self.client_titled(title) is not None, _DEADLINE_S, lambda: time.sleep(0.1)), "no window titled %r on the display" % title
        window = self.client_titled(title)

        def taken() -> bool:
            self.x11.XSetInputFocus(self.connection, window, _REVERT_TO_PARENT, 0)
            self.x11.XSync(self.connection, False)
            return self.holder() == window

        assert wait_until(taken, _DEADLINE_S, lambda: time.sleep(0.1)), "the focus never went to %r, it is on %#x" % (title, self.holder())

    def pointer(self) -> Tuple[int, int]:
        root, child = ctypes.c_ulong(), ctypes.c_ulong()
        x, y, in_x, in_y, mask = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_uint()
        self.x11.XQueryPointer(self.connection, self.root, ctypes.byref(root), ctypes.byref(child), ctypes.byref(x), ctypes.byref(y), ctypes.byref(in_x), ctypes.byref(in_y), ctypes.byref(mask))
        return x.value, y.value

    def put(self, x: int, y: int) -> None:
        self.x11.XWarpPointer(self.connection, 0, self.root, 0, 0, 0, 0, x, y)
        self.x11.XSync(self.connection, False)

    def move(self, dx: int, dy: int) -> None:
        self.xtst.XTestFakeRelativeMotionEvent(self.connection, dx, dy, 0)
        self.x11.XSync(self.connection, False)

    def client_area(self, title: str) -> Tuple[int, int, int, int]:
        """``left, top, right, bottom`` of the real window of ``title`` on the root."""
        window = self.client_titled(title)
        assert window is not None, "no window titled %r on the display" % title
        x, y, child = ctypes.c_int(), ctypes.c_int(), ctypes.c_ulong()
        self.x11.XTranslateCoordinates(self.connection, window, self.root, 0, 0, ctypes.byref(x), ctypes.byref(y), ctypes.byref(child))
        attributes = _XWindowAttributes()
        self.x11.XGetWindowAttributes(self.connection, window, ctypes.byref(attributes))
        return x.value, y.value, x.value + attributes.width, y.value + attributes.height


def _settled(page, desktop: Desktop) -> Tuple[int, int]:
    """Where the pointer rests: the page answers, and two readings of the display agree (a warp of the lock is a round trip of the content process and the widget)."""
    read = [None]

    def same() -> bool:
        before, read[0] = read[0], desktop.pointer()
        return before == read[0]

    assert wait_until(same, _DEADLINE_S, lambda: [page.evaluate(SEEN) for _ in range(5)]), "the pointer never stopped moving (%r)" % (desktop.pointer(),)
    return read[0]


@pytest.fixture
def desktop(monkeypatch) -> Iterator[Desktop]:
    with a_display_of_its_own(monkeypatch) as display, a_window_manager(display):
        x = Desktop(display)
        try:
            x.another_application()
            yield x
        finally:
            x.close()


@pytest.mark.parametrize("case", ["behind", "front", "front-then-behind"])
def test_a_pointer_lock_moves_the_x_pointer_only_while_its_window_has_the_focus(firefox_binary, desktop, case):
    from invisible_playwright import InvisiblePlaywright

    pin = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=False, humanize=False) as browser:
        page = browser.new_context(viewport={"width": 800, "height": 500}).new_page()
        page.goto(PAGE, wait_until="load")
        page.bring_to_front()
        desktop.focus("otherwindow" if case == "behind" else "lockpage")
        desktop.put(*PARKED)
        assert _settled(page, desktop) == PARKED, "BROKEN CONTROL: the pointer does not rest where it was put"

        page.mouse.click(100, 75)
        assert wait_until(lambda: page.evaluate(LOCKED), _DEADLINE_S, lambda: page.wait_for_timeout(50)), "the page never got the pointer lock (%s)" % case

        if case == "behind":
            assert _settled(page, desktop) == PARKED, "a lock in a window without the focus moved the pointer of the user to %r" % (desktop.pointer(),)
            left, top, right, bottom = desktop.client_area("lockpage")
            # Off the centre of the window: under a lock Firefox puts the pointer back on the centre and takes the first move that ends there for the echo of
            # that warp (EventStateManager::ResetPointerToWindowCenterWhilePointerLocked), which no page hears. A lock from behind warps nothing, so the echo is
            # still awaited when the hand arrives.
            target = ((left + right) // 2 + _OFF_CENTRE[0], (top + bottom) // 2 + _OFF_CENTRE[1])
            seen = page.evaluate(SEEN)
            desktop.move(target[0] - PARKED[0], target[1] - PARKED[1])      # the hand moves the mouse over the window of the page
            assert wait_until(lambda: page.evaluate(SEEN) > seen, _DEADLINE_S, lambda: page.wait_for_timeout(50)), "BROKEN CONTROL: the page never heard the pointer over its window"
            assert _settled(page, desktop) == target, "a lock in a window without the focus took the pointer over its window to %r, the hand put it at %r" % (desktop.pointer(), target)
            desktop.move(PARKED[0] - 60 - target[0], PARKED[1] - 40 - target[1])
            assert _settled(page, desktop) == (PARKED[0] - 60, PARKED[1] - 40), "a lock in a window without the focus fenced the pointer: it is at %r" % (desktop.pointer(),)
            page.evaluate("() => document.exitPointerLock()")
            assert wait_until(lambda: not page.evaluate(LOCKED), _DEADLINE_S, lambda: page.wait_for_timeout(50)), "the pointer lock never ended"
            assert _settled(page, desktop) == (PARKED[0] - 60, PARKED[1] - 40), "the end of a lock taken without the focus moved the pointer of the user to %r" % (desktop.pointer(),)
            return

        left, top, right, bottom = desktop.client_area("lockpage")

        def inside() -> bool:
            x, y = desktop.pointer()
            return left <= x <= right and top <= y <= bottom

        assert wait_until(inside, _DEADLINE_S, lambda: page.wait_for_timeout(50)), "BROKEN CONTROL: in front the lock did not take the pointer to its window, it is at %r" % (desktop.pointer(),)
        held = _settled(page, desktop)
        desktop.move(3000, 0)
        wait_until(inside, _DEADLINE_S, lambda: page.wait_for_timeout(50))
        _settled(page, desktop)
        assert inside(), "BROKEN CONTROL: in front the lock let the pointer out, to %r" % (desktop.pointer(),)

        if case == "front-then-behind":
            desktop.focus("otherwindow")
            start = _settled(page, desktop)
            desktop.move(PARKED[0] - 60 - start[0], PARKED[1] - 40 - start[1])
            assert _settled(page, desktop) == (PARKED[0] - 60, PARKED[1] - 40), "with the focus on another application the lock of the page still holds the pointer: %r (held at %r in front)" % (desktop.pointer(), held)
        page.evaluate("() => document.exitPointerLock()")
