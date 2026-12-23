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
time between them, and a loaded machine can take longer than the double click
time between two commands: the expected counts of each group of presses are made
from the `timeStamp` of its mousedowns, by the rule of Windows and nsWindow. A
case that counts up is proven only by a group whose times make it count up: the
group is made again, from a new point, until one does. A machine that never
delivers such a group is red with its own message.

Known-bad input: the engine before firefox-78, where every case reads 1.
"""
from __future__ import annotations

import threading
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic

import pytest
from _waits import wait_until

pytestmark = pytest.mark.e2e

# How long a group of presses is made again before the machine is judged unable to deliver it.
_GROUPS_SECONDS = 60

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


def _counts_up(page, act, asked, counting, counts):
    """Make the group `act(x, y)` until its times are those that count up to `counting`. Every group, a slow one too,
    reads the counts the rule gives for its times. An engine before firefox-78 (`counts` false) sends what is asked."""
    deadline = monotonic() + _GROUPS_SECONDS
    seen = []
    while True:
        # A new point each time: more than 4 pixels from the one of the group before.
        x, y = 100 + 40 * (len(seen) % 2), 100
        page.mouse.move(x, y)
        rows = _counts(page, partial(act, x, y), len(asked))
        want = _windows_counts(rows, asked) if counts else asked
        assert _details(rows, "mousedown") == want, rows
        assert _details(rows, "mouseup") == want, rows
        assert _details(rows, "click") == want, rows
        assert _details(rows, "dblclick") == _doubles(want), rows
        if not counts or want == counting:
            return
        seen.append([round(row[3]) for row in rows if row[0] == "mousedown"])
        if monotonic() > deadline:
            pytest.fail(f"the machine never delivered {len(asked)} presses within the double click time; "
                        f"mousedown times of each group: {seen}", pytrace=False)


def test_presses_on_one_point_count_one_two_three_two(page, engine_reaches):
    def act(x, y):
        for _ in range(4):
            _press(page)

    _counts_up(page, act, [1, 1, 1, 1], [1, 2, 3, 2], engine_reaches("firefox-78"))


def test_two_click_calls_at_one_point_are_a_double_click(page, engine_reaches):
    def act(x, y):
        page.mouse.click(x, y)
        page.mouse.click(x, y)

    _counts_up(page, act, [1, 1], [1, 2], engine_reaches("firefox-78"))


def test_a_click_and_a_dblclick_count_one_two_three(page, engine_reaches):
    def act(x, y):
        page.mouse.click(x, y)
        page.mouse.dblclick(x, y)

    # The dblclick sends 1 then 2: 1, 2, 3 within the double click time.
    _counts_up(page, act, [1, 1, 2], [1, 2, 3], engine_reaches("firefox-78"))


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
