"""On the display the core started, the X pointer can cross, move over and leave the window and the page hears nothing of it.

The engine's widget returns before it reads an enter, a leave or a motion event of GTK there (``StealthHostPointerGtk.h``):
our input never goes through X, so whatever X says about a pointer is the state of the host. A window that maps gets an
enter by itself (``test_a_page_sees_no_pointer_event_before_the_first_input_on_the_hidden_display_e2e.py``); a motion and a
leave need a pointer that moves, and nothing in a test moves the X pointer but this one: ``XWarpPointer`` through a
connection of the test's own to the display of the session.

How the proof is made. The test warps the pointer from outside the window to two points inside it and back out, and reads
from the X server that the window really got the crossings (the control: a warp the window never saw would prove
nothing). Then, after frames of the page, it makes its ONE input, a ``page.mouse.move``, and the first event the page has
ever recorded must be that move: an event of the X pointer would be first in the list.

Linux only: the guard is the GTK widget's.
"""
from __future__ import annotations

import sys
import time

import pytest
from _fission_frames import Sites
from _x_visibility import XVisibility, corner_of, outer, point_in
from test_a_page_sees_no_pointer_event_before_the_first_input_on_the_hidden_display_e2e import (
    PAGE, POINTS, TURNS, _frames, _heard, _launch, _the_move_is_the_first_event)

pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the guard is the GTK widget's: Windows has no X pointer")]

#: The deadline of a wait for the X server to show the window or a crossing, in seconds.
DEADLINE_S = 30


def _wait(read, what):
    end = time.monotonic() + DEADLINE_S
    while True:
        got = read()
        if got:
            return got
        assert time.monotonic() < end, "arrangement: %s did not happen in %d s" % (what, DEADLINE_S)
        time.sleep(0.05)


def _warp(x11, point):
    x11.x11.XWarpPointer(x11.connection, 0, x11.root, 0, 0, 0, 0, point[0], point[1])
    x11.x11.XSync(x11.connection, False)
    assert x11.query_pointer() == point, "arrangement: the pointer is not at %r" % (point,)


def _more_frames(page):
    seen = page.evaluate("() => window.__turns")
    page.wait_for_function("(turns) => window.__turns >= turns", arg=seen + TURNS, timeout=30_000)


def test_a_page_hears_nothing_of_an_x_pointer_that_crosses_moves_and_leaves(firefox_binary, monkeypatch):
    with Sites() as sites:
        sites.route("A", "/listening", PAGE)
        session = _launch(firefox_binary, 7203)
        with session as browser:
            env = session._virtual_display.launch_env()
            monkeypatch.setenv("XAUTHORITY", env["XAUTHORITY"])
            page = browser.new_page()
            page.goto(sites.url("A", "/listening"), wait_until="load", timeout=30_000)
            _frames(page)
            assert _heard(page) == [], "the page heard an event before the pointer was touched: %r" % _heard(page)

            x11 = XVisibility(env["DISPLAY"])
            try:
                window = _wait(lambda: x11.window_titled("listening"), "the toplevel of the page")
                screen, inner = x11.geometry(x11.root), x11.geometry(window)
                outside = corner_of(screen)
                assert not point_in(outside, outer(inner)), "arrangement: the corner of the screen is inside the window: %r, %r" % (inner, screen)
                _warp(x11, outside)
                x11.watch(window)
                middle = (inner["x"] + inner["width"] // 2, inner["y"] + inner["height"] // 2)
                _warp(x11, middle)                              # enter
                _warp(x11, (middle[0] + 37, middle[1] + 23))    # motion
                _warp(x11, outside)                             # leave
                _wait(lambda: {"EnterNotify", "LeaveNotify"} <= {c["event"] for c in x11.drain().crossings},
                      "an enter and a leave of the window, read from the X server")
            finally:
                x11.close()

            _more_frames(page)
            _the_move_is_the_first_event(page, POINTS[0], "after the X pointer crossed the window")
