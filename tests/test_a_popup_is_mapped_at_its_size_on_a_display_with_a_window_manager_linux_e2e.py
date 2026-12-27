"""On a user's own desktop (a headed launch, a window manager on the display) a popup's window goes on the screen at the size it keeps, and the window of a session is
maximized and stays so.

Retail opens both maximized. A maximize asked of GTK before a window was shown left a request in flight, and ``AppWindow::MoveResize``
(``xpfe/appshell/AppWindow.cpp``), which sizes a popup from the features of ``window.open``, answered it by unmaximizing and presenting the window: the popup was mapped
early, at a size it did not keep, and resized on the screen. The extra map, resize and paint are on the path of the popup's first request, which a server times. The
engine now asks GTK for the maximize when the window is shown, on any display.

WHY THE X SERVER. No page reads it: the sizes of a window declared to a page are not the real window's, and the resize is over before the popup's document exists. The
server tells every window made, mapped and sized below the root to a connection that asks (``_x_window_frame.XFrame.watch_the_root``), so the sizes the window manager's
frame of the popup was on the screen with are read from the server's events, with no clock.

The launches: headed on a private Xvfb of the test with openbox on it, the screen pinned to 1920x1080 at scale 1.0, no viewport.

  1. ``test_a_popup_is_mapped_at_the_size_it_keeps``: ``window.open`` from a click. The frame was on the screen with one size, the one it has.
  2. ``test_the_window_of_a_session_stays_maximized``: the window the session opened is maximized (``_NET_WM_STATE``) and its frame is the screen. The maximize now waits
     for the show: this case holds that it is still asked.

RED ON THE ENGINE eee46a79b5c6, by construction: 1 reads the popup's frame mapped at one size and then given another. 2 is green on it. Linux only: the deferred
maximize is the GTK widget's.
"""
from __future__ import annotations

import contextlib
import sys

import pytest
from _fission_frames import Sites
from _os_focus import a_display_of_its_own
from _popup_geometry import PIN
from _waits import GESTURE_NEVER_EXPIRES, wait_until
from _x_window_frame import XFrame, a_window_manager

pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the deferred maximize is the GTK widget's")]

#: The screen of the display and of the pin, in pixels.
SCREEN = (1920, 1080)
#: The deadline of a wait for a window to be on the display as its page says, in seconds.
DEADLINE_S = 30
#: The titles of the two pages: a window is found on the display by ``_NET_WM_NAME``.
MAIN_TITLE, POPUP_TITLE = "mapped-once-main", "mapped-once-popup"
MAIN = ("<!doctype html><title>%s</title><button id='open' onclick=\"window.open('%%s', 'p', 'width=500,height=400')\">open</button>" % MAIN_TITLE)
POPUP = "<!doctype html><title>%s</title>" % POPUP_TITLE
TWO_FRAMES = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"


@contextlib.contextmanager
def _a_session_beside_a_window_manager(binary, monkeypatch):
    """``(x, page)``: a headed session on a display of the test with openbox on it, the server telling ``x`` every window below the root from before the launch."""
    from invisible_playwright import InvisiblePlaywright

    with a_display_of_its_own(monkeypatch, "%dx%dx24" % SCREEN) as display, a_window_manager(display), Sites() as sites:
        sites.route("A", "/popup", POPUP)
        sites.route("A", "/main", MAIN % sites.url("A", "/popup"))
        x = XFrame(display)
        try:
            x.watch_the_root()
            with InvisiblePlaywright(seed=42, pin=PIN, binary_path=binary, headless=False, humanize=False, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
                page = browser.new_page(no_viewport=True)
                page.goto(sites.url("A", "/main"), wait_until="load", timeout=30000)
                yield x, page
        finally:
            x.close()


def test_a_popup_is_mapped_at_the_size_it_keeps(firefox_binary, monkeypatch):
    with _a_session_beside_a_window_manager(firefox_binary, monkeypatch) as (x, page):
        with page.expect_popup(timeout=30000) as info:
            page.click("#open", timeout=30000)
        popup = info.value
        popup.wait_for_load_state("load", timeout=30000)
        seen = {}

        def settled():
            window = x.client_titled(POPUP_TITLE)
            seen["now"] = {"window": window, "x_width": x.width_of(window) if window else None, "inner_width": popup.evaluate("() => innerWidth")}
            return window is not None and seen["now"]["x_width"] == seen["now"]["inner_width"]

        wait_until(settled, DEADLINE_S, lambda: popup.wait_for_timeout(100))
        assert seen["now"]["window"] is not None and seen["now"]["x_width"] == seen["now"]["inner_width"], (
            "the popup's window never was as wide as its page: %r" % (seen["now"],))
        popup.evaluate(TWO_FRAMES)
        frame = x.frame_of(seen["now"]["window"])
        shown, size = x.sizes_on_screen(frame), x.size_of(frame)
    assert shown == [size], "the popup's window was on the screen with the sizes %r and has %r now: it must be mapped at the size it keeps" % (shown, size)


def test_the_window_of_a_session_stays_maximized(firefox_binary, monkeypatch):
    with _a_session_beside_a_window_manager(firefox_binary, monkeypatch) as (x, page):
        wait_until(lambda: x.client_titled(MAIN_TITLE) is not None, DEADLINE_S, lambda: page.wait_for_timeout(100))
        page.evaluate(TWO_FRAMES)
        window = x.client_titled(MAIN_TITLE)
        assert window is not None, "no window titled %r on the display" % MAIN_TITLE
        maximized, size = x.is_maximized(window), x.size_of(x.frame_of(window))
    assert (maximized, size) == (True, SCREEN), "the window of the session is maximized: %r, with a frame of %r on a screen of %r" % (maximized, size, SCREEN)
