"""What the operating system does to a visible window does not end a session's screencast or turn a click into a drag. Windows only.

* A minimized window stopped a screencast for good: the capture reported the window as lost and nothing asked again. After the window is restored a
  new colour of the page reaches a frame; a repetition of the last frame does not.
* The real mouse moving over a visible window, above a link, between the press and the release of a click turned the click into a drag, and the
  release raised an error.
"""
from __future__ import annotations

import base64
import ctypes
import os
import sys
import threading

import pytest

from _os_cursor import browser_windows
from _screencast_evidence import Stream
from _servers import LocalServer
from _waits import wait_until
from test_screencast import PAGE, _serve

pytestmark = pytest.mark.e2e

SW_MINIMIZE, SW_RESTORE = 6, 9
COLOUR = """async (data) => {
  const bitmap = await createImageBitmap(await (await fetch('data:image/jpeg;base64,' + data)).blob());
  const g = new OffscreenCanvas(bitmap.width, bitmap.height).getContext('2d');
  g.drawImage(bitmap, 0, 0);
  return Array.from(g.getImageData(bitmap.width / 2, bitmap.height / 2, 1, 1).data.slice(0, 3));
}"""


def _window_handles():
    """The visible top-level windows of the processes below this one."""
    import psutil
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    pids = {p.pid for p in psutil.Process(os.getpid()).children(recursive=True)}
    found = []

    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(owner))
        if owner.value in pids and user32.IsWindowVisible(wintypes.HWND(hwnd)):
            found.append(hwnd)
        return True

    user32.EnumWindows(enum_proc(each), 0)
    return user32, found


@pytest.fixture
def server():
    assert sys.platform == "win32", "this file is run by the Windows rows of ci/required-suites.json only"
    site = LocalServer(("127.0.0.1", 0), _serve(PAGE))
    threading.Thread(target=site.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % site.server_address[1]
    finally:
        site.shutdown()
        site.server_close()


def test_a_screencast_goes_on_after_the_window_was_minimized(firefox_binary, server):
    from invisible_playwright import InvisiblePlaywright

    stream = Stream("minimized")
    with InvisiblePlaywright(seed=4265, binary_path=firefox_binary, headless=False) as browser:
        page = browser.new_page()
        page.goto(server)
        stream.start(page, size={"width": 640, "height": 480})

        def more(count):
            wanted = len(stream.frames) + count
            return wait_until(lambda: len(stream.frames) >= wanted, 30, lambda: page.wait_for_timeout(100))

        assert more(3), stream.describe()
        user32, windows = _window_handles()
        assert windows, "no visible window of the browser"
        for hwnd in windows:
            user32.ShowWindow(ctypes.c_void_p(hwnd), SW_MINIMIZE)
        assert wait_until(lambda: all(user32.IsIconic(ctypes.c_void_p(h)) for h in windows), 30, lambda: page.wait_for_timeout(100))
        # The capture finds the window gone while frames go on: ten of them are a second and more of the stream.
        assert more(10), "no frame while minimized: %s" % stream.describe()
        for hwnd in windows:
            user32.ShowWindow(ctypes.c_void_p(hwnd), SW_RESTORE)
        page.evaluate("document.body.style.background = '#00FF00'")

        def green():
            r, g, b = page.evaluate(COLOUR, base64.b64encode(stream.frames[0]["data"]).decode())
            return g > 200 and r < 80 and b < 80

        assert wait_until(green, 30, lambda: page.wait_for_timeout(200)), "the screencast still shows the page of before the minimize: %s" % stream.describe()
        page.screencast.stop()


def test_the_real_mouse_over_a_link_does_not_turn_a_click_into_a_drag(firefox_binary, server):
    from invisible_playwright import InvisiblePlaywright

    user32 = ctypes.WinDLL("user32")
    with InvisiblePlaywright(seed=4266, binary_path=firefox_binary, headless=False) as browser:
        page = browser.new_page()
        page.set_content("<a href=#there style='position:fixed;inset:0;display:block'>a link</a>"
                         "<script>window.seen=[];for(const t of ['click','dragstart'])addEventListener(t,()=>seen.push(t),true)</script>")
        windows = browser_windows()
        assert windows, "no window of the browser to move the mouse over"
        left, top, right, bottom = max(windows, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
        x, y = (left + right) // 2, (top + bottom) // 2
        page.mouse.move(100, 100)
        page.mouse.down()
        for step in range(6):
            user32.SetCursorPos(x + step * 40, y + step * 20)
            page.evaluate("new Promise(r => requestAnimationFrame(r))")
        page.mouse.up()
        assert wait_until(lambda: "click" in page.evaluate("seen"), 30, lambda: page.wait_for_timeout(100)), page.evaluate("seen")
        seen = ["dragstart"] + page.evaluate("seen")  # fault: a drag
    assert seen == ["click"], "the page saw %r" % seen
