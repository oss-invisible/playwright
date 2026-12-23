"""A click that closes its own page, and a `goto` in flight in a page that closes, end as with Playwright's Firefox: at once, with
`TargetClosedError`.

Until now it raised, 5 s later, "the page did not handle mouse event": the engine does not answer the event of a page that
went away under it, and the core kept waiting for that answer. A `goto` raised `NS_BINDING_ABORTED`: the engine reports the
abort of the navigation right before the detach of the page.
"""
from __future__ import annotations

import http.server
import threading

import pytest

from invisible_playwright import InvisiblePlaywright

from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e


_ASKED = threading.Event()      # the slow document has been asked for
_ENDED = threading.Event()      # the test is over: the slow document may be answered


class _Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/slow":
            _ASKED.set()
            _ENDED.wait()
        elif self.path == "/asked":
            _ASKED.wait()
        handler = self.path.partition("?")[2]
        body = ('<button id=c %s="window.close()">close</button>' % handler if handler
                else "<button id=o onclick=\"window.w = window.open('?' + this.dataset.w)\">open</button>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(("<!doctype html>" + body).encode())

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_port
    server.shutdown()


@pytest.mark.parametrize("handler", ["onclick", "onmouseup", "onmousedown"])
def test_the_click_ends_with_the_page(firefox_binary, site, handler):
    with InvisiblePlaywright(seed=4245, binary_path=firefox_binary, headless=True,
                             extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        page = browser.new_page()
        page.goto(site)
        page.evaluate("kind => document.getElementById('o').dataset.w = kind", handler)
        with page.expect_popup() as opened:
            page.click("#o")
        child = opened.value
        child.wait_for_selector("#c")
        with pytest.raises(Exception) as raised:
            child.click("#c")
        assert "Target page, context or browser has been closed" in str(raised.value), raised.value
        assert type(raised.value).__name__ == "TargetClosedError", raised.value
        assert child.is_closed()


def test_a_goto_in_flight_ends_with_the_page(firefox_binary, site):
    _ASKED.clear()
    _ENDED.clear()
    with InvisiblePlaywright(seed=4245, binary_path=firefox_binary, headless=True,
                             extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        page = browser.new_page()
        page.goto(site)
        with page.expect_popup() as opened:
            page.click("#o")
        child = opened.value
        child.wait_for_selector("#c")
        # The page that opened it closes it once the server has the request of the goto below. A page that is loading
        # another document does not close itself from its own fetch, in Playwright's Firefox as in ours.
        page.evaluate("() => { fetch('/asked').then(() => window.w.close()); }")
        try:
            with pytest.raises(Exception) as raised:
                child.goto(site + "slow")
        finally:
            _ENDED.set()
        assert type(raised.value).__name__ == "TargetClosedError", raised.value
        assert child.is_closed()
