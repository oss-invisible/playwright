"""A pointer lock confines the cursor of the desktop only while its window is the one in front.

A driven browser takes the input of its client also when it is behind another application or on a desktop of its own, so a page there can
take the pointer lock. What the lock asks of Windows (``ClipCursor``, ``SetCursorPos``) acts on the one cursor of the session: that of
whoever is working in the other window. On retail only the window in front holds the lock, so the engine asks only while its window is that
one. The page keeps the lock and the moves of the client either way, and in front the cursor is confined as on retail.

Red, in the two cases that are not in front, on the engine that asks wherever the window is: the clip of the desktop became the client area of
the browser and the cursor moved into it. Windows only: the clip and the foreground window of a desktop are Windows'. ``wall_clock``: a
desktop has one cursor and one window in front.
"""
from __future__ import annotations

import sys

import pytest

from _foreign_window import foreign_window, take_the_front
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


def _browser_window():
    """The window of the browser: this test has the desktop to itself, so it is the only visible one of its class."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowExW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    window = user32.FindWindowExW(None, None, "MozillaWindowClass", None)
    while window and not user32.IsWindowVisible(window):
        window = user32.FindWindowExW(None, window, "MozillaWindowClass", None)
    return window


@pytest.mark.parametrize("where", ["on-a-hidden-desktop", "behind-another-window", "in-front"])
def test_a_pointer_lock_confines_the_cursor_only_in_front(firefox_binary, where):
    from invisible_playwright import InvisiblePlaywright

    with foreign_window() as other_application, InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False,
                                                                   headless=where == "on-a-hidden-desktop") as browser:
        page = browser.new_page()
        page.set_content(PAGE)
        if where == "in-front":
            window = _browser_window()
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
        if where == "in-front":
            assert locked_clip != clip, "the lock of the window in front did not confine the cursor: %r" % (locked_clip,)
        else:
            assert (locked_clip, locked_cursor) == (clip, cursor), "the lock reached the cursor of the desktop"

        page.evaluate("document.exitPointerLock()")
        assert wait_until(lambda: _desktop()[0] == clip, WAIT_S, lambda: page.wait_for_timeout(50)), \
            "the clip stayed after the lock: %r" % (_desktop(),)
