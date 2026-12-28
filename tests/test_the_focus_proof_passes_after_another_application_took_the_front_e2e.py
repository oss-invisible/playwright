"""The focus proof passes when another application holds the front of the desktop and has had the last input.

Windows gives the foreground only to a process whose input is the last one. The popup proof (``test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e.py``)
has another application take the front with a key of its own, over windows of a session, and in a job that ran the focus proof after it
(``test_focus_survives_os_deactivation_e2e.py``) the first window never took the focus of the system: the system refused it to the test process.

This runs the popup proof and then the focus proof, and does not count on what the first one leaves behind: on a fresh machine it leaves nothing in front, and the
system grants the request. So another application, alive, takes the front with its key and stays there. On a window of the test process the refusal is read
from the system, by a request with no input of its own (a machine that grants it cannot judge this case, and the test fails saying so); then the helper that
the focus proof asks through (``_os_focus.ForegroundWindow``) has to get the foreground for that same window. The focus proof then runs behind the same
application.

Red when the helper produces no input of its own after a refusal. The focus proof alone does not show it there: the window of a browser just started can be given
the foreground with no request of the helper. Windows only, as the foreground window of a desktop is; ``wall_clock``: a desktop has one foreground window, and
both proofs take it from whatever else runs on it.
"""
from __future__ import annotations

import contextlib
import ctypes
import sys
import time

import pytest

from _foreign_window import foreign_window
from _os_focus import ForegroundWindow
from test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e import site  # noqa: F401  (the fixture of the popup proof)
from test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e import test_a_popup_takes_the_focus_and_gives_it_back_behind_no_strangers_window as the_popup_proof
from test_focus_survives_os_deactivation_e2e import test_a_page_keeps_focus_when_another_session_takes_the_display as the_focus_proof

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]


@contextlib.contextmanager
def a_window_of_the_test():
    """A visible window of the test process, with the library that reads and asks the foreground: (user32, window, pump of its messages)."""
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD] + [ctypes.c_int] * 4 + [
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    window = user32.CreateWindowExW(0, "STATIC", "a window of the test", 0x10CF0000, 400, 40, 320, 200, None, None, None, None)
    assert window, "no window to ask the foreground for: error %d" % ctypes.get_last_error()
    message = wintypes.MSG()

    def pump() -> None:
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            user32.DispatchMessageW(ctypes.byref(message))

    try:
        yield user32, window, pump
    finally:
        user32.DestroyWindow(window)


def the_title_of_the_front(user32) -> str:
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(user32.GetForegroundWindow(), title, 256)
    return title.value


@pytest.mark.skipif(sys.platform != "win32", reason="the foreground window of the desktop is Windows'")
def test_the_focus_proof_passes_after_another_application_took_the_front(firefox_binary, monkeypatch, site):  # noqa: F811
    the_popup_proof(firefox_binary, site)
    with foreign_window() as other_application:
        other_application.front()
        with a_window_of_the_test() as (user32, window, pump):
            answer = bool(user32.SetForegroundWindow(window))
            pump()
            assert user32.GetForegroundWindow() != window, (
                "this machine cannot judge the case: the system gave the foreground to a request with no input of its own "
                "(SetForegroundWindow answered %r, the foreground is now %r)" % (answer, the_title_of_the_front(user32)))
            helper, end = ForegroundWindow(), time.monotonic() + 5
            while (holder := helper.ask_for_the_foreground(window)) != window and time.monotonic() < end:
                pump()
                time.sleep(0.05)
            assert holder == window, ("after the system refused a plain request, the helper of the lab never got the foreground: "
                                      "%r holds it" % the_title_of_the_front(user32))
        other_application.front()
        the_focus_proof(firefox_binary, monkeypatch)
