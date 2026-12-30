"""A maximized window that leaves fullscreen is the window it was: the same rectangle, still maximized, the same visual viewport.

On Windows a window that left fullscreen could come back with the size of the host's screen instead of the declared one (at the scales where the declared rectangle
reaches the work area of the host), or give up being maximized while the page was measured again.

THE SOURCE OF THE EXPECTATION is retail Firefox on Windows: a maximized window that leaves fullscreen is again the maximized window it was. So the expectation of every
exit is what the same window read before the first entry, from the page (``visualViewport``) and from the system (rectangle and maximized state). Two exits in a row, on a
window the user sees and on the one of a hidden session, with the declared viewport and with ``no_viewport=True``.
"""
from __future__ import annotations

import sys
from functools import partial

import pytest

from _window_origin import settled, wait_for

pytestmark = pytest.mark.e2e

TITLE = "window out of fullscreen"
PAGE = """<!doctype html><meta charset=utf-8><title>%s</title>
<button onclick="document.documentElement.requestFullscreen()">enter</button>
<script>window.resizes = 0; addEventListener('resize', () => window.resizes++);</script>""" % TITLE

VIEWPORT = "() => [visualViewport.width, visualViewport.height]"
ENTERED = "n => !!document.fullscreenElement && window.resizes > n"
LEFT = "n => !document.fullscreenElement && window.resizes > n"
ROUND_TRIP = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"


def window_of_the_page(display):
    """``(left, top, width, height, maximized)`` in device pixels of the window that shows the page, as the system has it, or None while no window has its title.
    ``display`` is the hidden desktop of the session, None for a window on the desktop of the test."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    each_window = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.EnumWindows.argtypes = [each_window, wintypes.LPARAM]
    user32.EnumDesktopWindows.argtypes = [wintypes.HANDLE, each_window, wintypes.LPARAM]
    for call in (user32.IsWindowVisible, user32.IsZoomed):
        call.argtypes = [wintypes.HWND]
    for call in (user32.GetClassNameW, user32.GetWindowTextW):
        call.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    found = []

    def look(hwnd, _):
        kind, title = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, kind, 64)
        user32.GetWindowTextW(hwnd, title, 128)
        if kind.value == "MozillaWindowClass" and title.value.startswith(TITLE) and user32.IsWindowVisible(hwnd):
            r = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            found.append((r.left, r.top, r.right - r.left, r.bottom - r.top, bool(user32.IsZoomed(hwnd))))
        return True

    previous = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor aware: device pixels
    try:
        if display is None:
            user32.EnumWindows(each_window(look), 0)
        else:
            user32.EnumDesktopWindows(display._handle, each_window(look), 0)
    finally:
        user32.SetThreadDpiAwarenessContext(previous)
    assert len(found) <= 1, "more than one window shows the page: %r" % found
    return found[0] if found else None


@pytest.mark.parametrize("context_options", [{}, {"no_viewport": True}], ids=["declared-viewport", "no-viewport"])
@pytest.mark.parametrize("hidden", [False, True], ids=["visible", "hidden"])
# The declared screen of each scale: Windows offers 225% only on a screen that keeps 800x600 effective pixels at it, so not on 1920x1080.
@pytest.mark.parametrize("width,height,scale", [(1920, 1080, 1.25), (1920, 1080, 1.5), (3840, 2160, 2.25)], ids=["1.25", "1.5", "2.25"])
def test_a_window_out_of_fullscreen_is_the_declared_one(firefox_binary, width, height, scale, hidden, context_options):
    assert sys.platform == "win32", "this file is run by the Windows rows of ci/required-suites.json only"
    from invisible_playwright import InvisiblePlaywright

    pin = {"screen.width": width, "screen.height": height, "screen.dpr": scale}
    session = InvisiblePlaywright(seed=21, pin=pin, binary_path=firefox_binary, headless=hidden, humanize=False, locale="en-US")
    with session as browser:
        page = browser.new_context(**context_options).new_page()
        page.set_content(PAGE)

        def read():
            return {"viewport": page.evaluate(VIEWPORT), "window": window_of_the_page(session._virtual_display)}

        assert wait_for(page, lambda: read()["window"] is not None), "no window of the system shows the page"
        page.evaluate(ROUND_TRIP)
        before = settled(page, read)
        assert before["window"][4], "the window is not maximized before the first entry: %r" % before

        after = []
        for _ in range(2):
            seen = page.evaluate("() => window.resizes")
            page.click("button")
            assert wait_for(page, partial(page.evaluate, ENTERED, seen)), "the page did not enter fullscreen: %r" % read()
            page.evaluate(ROUND_TRIP)
            settled(page, read)
            seen = page.evaluate("() => window.resizes")
            page.evaluate("() => { document.exitFullscreen(); }")
            assert wait_for(page, partial(page.evaluate, LEFT, seen)), "the page did not leave fullscreen: %r" % read()
            page.evaluate(ROUND_TRIP)
            after.append(settled(page, read))

    assert after == [before, before], "after each of two exits the window read %r; before the first entry it read %r" % (after, before)
