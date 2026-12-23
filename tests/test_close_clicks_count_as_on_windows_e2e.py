"""Clicks close in time and place count up, as they do on Windows.

**Why this file exists.** On Windows the count of a click is born in the system:
a second press of the same button within the double click time (500 ms) and
rectangle (4 pixels) arrives as a double click, so a person who presses twice on
one point makes `detail` 1 then 2 and a `dblclick`. The engine sent every
separate command with a count of 1: two `mouse.down()`/`up()` pairs on one point
made two single clicks, which no person can make.

The negative controls are the other half: a later press, a press somewhere else
and a press of another button each start at 1 again.

Known-bad input: the engine before firefox-78, where every case reads 1.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from _waits import wait_until

pytestmark = pytest.mark.e2e

PAGE = (b"<!doctype html><body style='margin:0;height:300px'><script>window.log=[];"
        b"for(const t of ['mousedown','mouseup','click','dblclick','auxclick'])"
        b"addEventListener(t,e=>log.push([t,e.button,e.detail,performance.now()]),true);"
        b"addEventListener('contextmenu',e=>e.preventDefault(),true)</script>")


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


@pytest.fixture(scope="module")
def page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=False) as browser:
            tab = browser.new_context().new_page()
            tab.goto("http://127.0.0.1:%d/" % server.server_address[1])
            yield tab
    finally:
        server.shutdown()


def _press(page, button="left"):
    page.mouse.down(button=button)
    page.mouse.up(button=button)


def _later(page):
    """Past the double click time, by the page's own clock."""
    start = page.evaluate("performance.now()")
    page.wait_for_function("start => performance.now() - start > 700", arg=start)


def _counts(page, action, presses):
    """The (type, button, detail) the action made. Every case starts past the double click time of the one before."""
    _later(page)
    page.evaluate("log.length = 0")
    action()
    ups = "log.filter(row => row[0] === 'mouseup').length"
    wait_until(lambda: page.evaluate(ups) >= presses, 30, lambda: page.wait_for_timeout(20))
    return [tuple(row[:3]) for row in page.evaluate("log")]


def _details(rows, kind):
    return [detail for name, _button, detail in rows if name == kind]


def test_presses_on_one_point_count_one_two_three_two(page, engine_reaches):
    page.mouse.move(100, 100)
    rows = _counts(page, lambda: [_press(page) for _ in range(4)], 4)
    want = [1, 2, 3, 2] if engine_reaches("firefox-78") else [1, 1, 1, 1]
    assert _details(rows, "mousedown") == want, rows
    assert _details(rows, "mouseup") == want, rows
    assert _details(rows, "click") == want, rows
    assert _details(rows, "dblclick") == ([2, 2] if engine_reaches("firefox-78") else []), rows


def test_two_click_calls_at_one_point_are_a_double_click(page, engine_reaches):
    rows = _counts(page, lambda: (page.mouse.click(100, 100), page.mouse.click(100, 100)), 2)
    new = engine_reaches("firefox-78")
    assert _details(rows, "mousedown") == ([1, 2] if new else [1, 1]), rows
    assert _details(rows, "dblclick") == ([2] if new else []), rows


def test_a_click_and_a_dblclick_count_one_two_three(page, engine_reaches):
    rows = _counts(page, lambda: (page.mouse.click(100, 100), page.mouse.dblclick(100, 100)), 3)
    assert _details(rows, "mousedown") == ([1, 2, 3] if engine_reaches("firefox-78") else [1, 1, 2]), rows
    assert _details(rows, "dblclick") == [2], rows


def test_a_press_after_the_double_click_time_is_the_first(page):
    page.mouse.move(100, 100)
    rows = _counts(page, lambda: (_press(page), _later(page), _press(page)), 2)
    assert _details(rows, "mousedown") == [1, 1], rows
    assert _details(rows, "dblclick") == [], rows


def test_a_press_somewhere_else_is_the_first(page):
    def act():
        page.mouse.move(100, 100)
        _press(page)
        page.mouse.move(130, 100)
        _press(page)

    rows = _counts(page, act, 2)
    assert _details(rows, "mousedown") == [1, 1], rows
    assert _details(rows, "dblclick") == [], rows


def test_a_press_of_another_button_is_the_first(page):
    page.mouse.move(100, 100)
    rows = _counts(page, lambda: (_press(page), _press(page, "right"), _press(page)), 3)
    assert _details(rows, "mousedown") == [1, 1, 1], rows
    assert _details(rows, "dblclick") == [], rows
