"""Clicks close in time and place count up, as they do on Windows.

**Why this file exists.** On Windows the count of a click is born in the system:
a second press of the same button within the double click time (500 ms) and
rectangle (4 pixels) arrives as a double click, so a person who presses twice on
one point makes `detail` 1 then 2 and a `dblclick`. The engine sent every
separate command with a count of 1: two `mouse.down()`/`up()` pairs on one point
made two single clicks, which no person can make.

The negative controls are the other half: a later press, a press somewhere else
and a press of another button each start at 1 again.

**The times are the page's.** The count of presses at one point depends on the
time between them, and a loaded machine takes longer than the double click time
between two commands: the expected counts are made from the `timeStamp` of the
mousedowns, by the rule of Windows and nsWindow, never assumed.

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
        b"addEventListener(t,e=>log.push([t,e.button,e.detail,e.timeStamp]),true);"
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
    """The (type, button, detail, timeStamp) the action made. Every case starts past the double click time of the one before."""
    _later(page)
    page.evaluate("log.length = 0")
    action()
    ups = "log.filter(row => row[0] === 'mouseup').length"
    wait_until(lambda: page.evaluate(ups) >= presses, 30, lambda: page.wait_for_timeout(20))
    return [tuple(row) for row in page.evaluate("log")]


def _details(rows, kind):
    return [detail for name, _button, detail, _time in rows if name == kind]


def _windows_counts(rows, asked):
    """The counts Windows and nsWindow give presses of one button at one point, born when the page says.

    `asked` is the clickCount each command sends: it only raises the count. A press
    within 500 ms of the first one is the double click Windows makes (WM_*BUTTONDBLCLK,
    the second, after which it starts over); otherwise it counts up on a press less
    than 500 ms before it, or is the first.
    """
    times = [time for name, _button, _detail, time in rows if name == "mousedown"]
    assert len(times) == len(asked), rows
    counts, count, first, last = [], 0, None, None
    for time, wanted in zip(times, asked):
        double = first is not None and time - first <= 500
        if double:
            count = 2
        elif last is not None and time - last < 500:
            count += 1
        else:
            count = 1
        first = None if double else time
        last = time
        count = max(count, wanted)
        counts.append(count)
    return counts


def _doubles(counts):
    """A dblclick is made by each click whose count is 2."""
    return [count for count in counts if count == 2]


def test_presses_on_one_point_count_one_two_three_two(page, engine_reaches):
    page.mouse.move(100, 100)
    rows = _counts(page, lambda: [_press(page) for _ in range(4)], 4)
    new = engine_reaches("firefox-78")
    # 1, 2, 3, 2 when the four presses come within the double click time.
    want = _windows_counts(rows, [1, 1, 1, 1]) if new else [1, 1, 1, 1]
    assert _details(rows, "mousedown") == want, rows
    assert _details(rows, "mouseup") == want, rows
    assert _details(rows, "click") == want, rows
    assert _details(rows, "dblclick") == _doubles(want), rows


def test_two_click_calls_at_one_point_are_a_double_click(page, engine_reaches):
    rows = _counts(page, lambda: (page.mouse.click(100, 100), page.mouse.click(100, 100)), 2)
    want = _windows_counts(rows, [1, 1]) if engine_reaches("firefox-78") else [1, 1]
    assert _details(rows, "mousedown") == want, rows
    assert _details(rows, "dblclick") == _doubles(want), rows


def test_a_click_and_a_dblclick_count_one_two_three(page, engine_reaches):
    rows = _counts(page, lambda: (page.mouse.click(100, 100), page.mouse.dblclick(100, 100)), 3)
    # The dblclick sends 1 then 2: 1, 2, 3 within the double click time.
    want = _windows_counts(rows, [1, 1, 2]) if engine_reaches("firefox-78") else [1, 1, 2]
    assert _details(rows, "mousedown") == want, rows
    assert _details(rows, "dblclick") == _doubles(want), rows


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
