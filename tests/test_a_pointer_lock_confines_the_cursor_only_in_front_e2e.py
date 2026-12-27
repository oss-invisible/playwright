"""A pointer lock confines the cursor of the desktop only while its window is the one in front.

A driven browser takes the input of its client also when it is behind another application or on a desktop of its own, so a page there can
take the pointer lock. What the lock asks of Windows (``ClipCursor``, ``SetCursorPos``) acts on the one cursor of the session: that of
whoever is working in the other window. On retail only the window in front holds the lock, so the engine asks only while its window is that
one. The page keeps the lock and the moves of the client either way, and in front the cursor is confined as on retail. The mouse of the user over a part of the window that shows is taken back to the centre only in front.

The warp of the cursor comes with an input of the mouse injected into the session (``SendInput``), which Windows takes as an input of its user (``GetLastInputInfo``): the engine injects it only in front too.

Red, in the two cases that are not in front, on the engine that asks wherever the window is: the clip of the desktop became the client area of
the browser and the cursor moved into it. Windows only: the clip and the foreground window of a desktop are Windows'. ``wall_clock``: a
desktop has one cursor and one window in front.
"""
from __future__ import annotations

import sys

import pytest

from _foreign_window import browser_window, foreign_window, take_the_front
from _system_input import SystemInput
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock,
              pytest.mark.skipif(sys.platform != "win32", reason="the cursor clip and the foreground window of a desktop are Windows'")]

WAIT_S = 15.0

PAGE = """<!doctype html><meta charset=utf-8><body style="margin:0"><div id=t style="height:100vh"></div>
<script>
window.moved = 0;
const t = document.getElementById('t');
t.addEventListener('click', () => { if (!document.pointerLockElement) t.requestPointerLock(); });
addEventListener('pointermove', e => { if (document.pointerLockElement) window.moved += Math.abs(e.movementX) + Math.abs(e.movementY); });
</script>
"""


def _desktop():
    """``(clip, cursor)`` of the session, read from the desktop of the test."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    clip, cursor = wintypes.RECT(), wintypes.POINT()
    assert user32.GetClipCursor(ctypes.byref(clip)) and user32.GetCursorPos(ctypes.byref(cursor)), ctypes.WinError(ctypes.get_last_error())
    return (clip.left, clip.top, clip.right, clip.bottom), (cursor.x, cursor.y)


@pytest.mark.parametrize("where", ["on-a-hidden-desktop", "behind-another-window", "in-front"])
def test_a_pointer_lock_confines_the_cursor_only_in_front(firefox_binary, where):
    from invisible_playwright import InvisiblePlaywright

    with foreign_window() as other_application, InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False,
                                                                   headless=where == "on-a-hidden-desktop") as browser:
        page = browser.new_page()
        page.set_content(PAGE)
        if where == "in-front":
            window = browser_window()
            assert window and take_the_front(window), "the window of the browser did not get the front of the desktop"
        else:
            other_application.front()
        clip, cursor = _desktop()

        page.mouse.click(200, 200)
        assert wait_until(lambda: page.evaluate("document.pointerLockElement !== null"), WAIT_S,
                          lambda: page.wait_for_timeout(50)), "the page did not get the pointer lock"
        for step in range(1, 6):
            page.mouse.move(200 + 20 * step, 200 + 10 * step)
        assert wait_until(lambda: page.evaluate("window.moved > 0"), WAIT_S,
                          lambda: page.wait_for_timeout(50)), "the locked page heard no movement"

        locked_clip, locked_cursor = _desktop()
        reached = []  # what a lock that is not in front did to the desktop: every claim is made, so a failure names all of them
        if where == "in-front":
            assert locked_clip != clip, "the lock of the window in front did not confine the cursor: %r" % (locked_clip,)
        elif (locked_clip, locked_cursor) != (clip, cursor):
            reached.append("the lock reached the cursor of the desktop: clip and cursor %r, before the lock %r" % (
                (locked_clip, locked_cursor), (clip, cursor)))

        if where != "on-a-hidden-desktop":  # the desktop of its own has no mouse of a user
            # The mouse of the system over a part of the window that shows: the lock of the window in front takes the cursor back to the centre, as
            # on retail; behind another application the cursor stays where its user put it.
            window = browser_window()
            assert window, "BROKEN CONTROL: the browser has no window on the desktop"
            put = _a_point_of_the_browser(window)
            SystemInput().move(*put)
            if where == "in-front":
                assert wait_until(lambda: _desktop()[1] != put, WAIT_S, lambda: page.wait_for_timeout(50)), \
                    "BROKEN CONTROL: the lock in front did not take back the cursor moved to %r" % (put,)
            else:
                page.wait_for_timeout(500)  # nothing tells when a warp that must not come would have come
                kept = _desktop()[1]
                if abs(kept[0] - put[0]) > 1 or abs(kept[1] - put[1]) > 1:
                    reached.append("the lock behind another application moved the cursor of its user from %r to %r" % (put, kept))
        assert not reached, "; ".join(reached)

        page.evaluate("document.exitPointerLock()")
        assert wait_until(lambda: _desktop()[0] == clip, WAIT_S, lambda: page.wait_for_timeout(50)), \
            "the clip stayed after the lock: %r" % (_desktop(),)


def _a_point_of_the_browser(window: int) -> tuple:
    """A point near the bottom right corner of ``window``, on the screen, away from its centre and from the window of the other application."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    rect = wintypes.RECT()
    assert user32.GetWindowRect(wintypes.HWND(window), ctypes.byref(rect)), ctypes.WinError(ctypes.get_last_error())
    x = min(rect.right, user32.GetSystemMetrics(0)) - 60
    y = min(rect.bottom, user32.GetSystemMetrics(1)) - 60
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    under = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), 2)  # GA_ROOT
    assert under == window, "BROKEN CONTROL: the window of the browser does not show at (%d, %d)" % (x, y)
    return x, y


def _last_input() -> int:
    """The tick of the last input of the session, from a device or injected (``GetLastInputInfo``)."""
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    assert user32.GetLastInputInfo(ctypes.byref(info)), ctypes.WinError(ctypes.get_last_error())
    return info.dwTime


@pytest.mark.parametrize("where", ["behind-another-window", "in-front"])
def test_a_pointer_lock_injects_input_into_the_session_only_in_front(firefox_binary, where):
    """The whole life of a lock, taken, moved under and left: behind another application no input is added to the session of whoever works in it. In front it is, which shows the reading sees it."""
    import ctypes
    from ctypes import wintypes

    from invisible_playwright import InvisiblePlaywright

    tick = ctypes.WinDLL("kernel32").GetTickCount
    tick.restype = wintypes.DWORD

    with foreign_window() as other_application, InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=False) as browser:
        page = browser.new_page()
        page.set_content(PAGE)
        if where == "in-front":
            window = browser_window()
            assert window and take_the_front(window), "the window of the browser did not get the front of the desktop"
        else:
            other_application.front()
        before = _last_input()
        # An input from here on has a later tick than `before`: the clock of the ticks moves in steps of about 16 ms.
        assert wait_until(lambda: (tick() - before) & 0xFFFFFFFF > 200, WAIT_S, lambda: page.wait_for_timeout(50))

        page.mouse.click(200, 200)
        assert wait_until(lambda: page.evaluate("document.pointerLockElement !== null"), WAIT_S,
                          lambda: page.wait_for_timeout(50)), "the page did not get the pointer lock"
        for step in range(1, 6):
            page.mouse.move(200 + 20 * step, 200 + 10 * step)
        assert wait_until(lambda: page.evaluate("window.moved > 0"), WAIT_S,
                          lambda: page.wait_for_timeout(50)), "the locked page heard no movement"
        page.evaluate("document.exitPointerLock()")
        assert wait_until(lambda: page.evaluate("document.pointerLockElement === null"), WAIT_S,
                          lambda: page.wait_for_timeout(50)), "the pointer lock never ended"
        page.wait_for_timeout(500)  # nothing tells when an input that must not come would have come
        after = _last_input()
        print("RECORD|%s|last input %d, after the lock %d" % (where, before, after), flush=True)

        if where == "in-front":
            assert after != before, "BROKEN CONTROL: the lock of the window in front added no input that GetLastInputInfo sees"
        else:
            assert after == before, "a lock behind another application added an input to the session, %d ms after the last one" % ((after - before) & 0xFFFFFFFF)
