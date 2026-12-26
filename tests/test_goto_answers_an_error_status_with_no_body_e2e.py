"""A 4xx or 5xx with no body is an answer: the navigation returns its response, as Playwright documents.

With no body to show Firefox puts its own error page in the frame and ends the navigation with a network error. `goto`
raised, so the status was never readable; a frame below and a click that navigates waited out their whole timeout; the
page never said `load`; the request said `requestfailed` and `response.body()` raised.

Known-bad input: the core and the package before the fix -> every case but the last one fails.

The error page stays on screen: it is what retail Firefox shows. A navigation nothing answered still raises.
Every wait here ends on an event; its timeout is only the detector of a hang.
"""
from __future__ import annotations

import http.server
import socket
import threading

import pytest

pytestmark = pytest.mark.e2e

WAIT = 30_000
#: What stock Playwright tells of a navigation to such a response, in its order.
ANSWERED = ["request", "response", "requestfinished", "framenavigated", "domcontentloaded", "load"]


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.lstrip("/")
        if path.startswith("empty/"):
            self.send_response(int(path.split("/")[1]))
            self.send_header("content-length", "0")
            self.end_headers()
            return
        body = b'<!doctype html><title>start</title><a id=go href="/empty/500">go</a><iframe src="/inner"></iframe>'
        if path == "inner":
            body = b"<!doctype html><p>inner"
        self.send_response(200)
        self.send_header("content-type", "text/html")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def base():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % server.server_address[1]
    finally:
        server.shutdown()


@pytest.fixture(scope="module")
def browser(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4243, binary_path=firefox_binary, headless=True) as browser:
        yield browser


@pytest.fixture
def page(browser, base):
    page = browser.new_page()
    page.goto(base + "start", wait_until="load", timeout=WAIT)
    yield page
    page.close()


def _events(page):
    seen = []
    for name in ("request", "response", "requestfinished", "requestfailed", "domcontentloaded", "load"):
        page.on(name, lambda _, name=name: seen.append(name))
    page.on("framenavigated", lambda frame: seen.append("framenavigated"))
    return seen


def _answered(response, status, url):
    assert (response.status, response.url) == (status, url)
    # Before `finished()`: on a request reported as failed it never returns.
    assert response.request.failure is None
    assert response.body() == b""
    assert response.finished() is None


@pytest.mark.parametrize("status", [403, 404, 500])
def test_goto_returns_the_response_and_says_what_stock_says(page, base, status):
    seen = _events(page)
    url = base + "empty/%d" % status
    _answered(page.goto(url, wait_until="load", timeout=WAIT), status, url)
    page.wait_for_load_state("load", timeout=WAIT)
    assert seen == ANSWERED
    assert page.url == url


def test_reload_returns_the_response(page, base):
    url = base + "empty/404"
    page.goto(url, timeout=WAIT)
    _answered(page.reload(timeout=WAIT), 404, url)


def test_a_click_that_navigates_ends_expect_navigation(page, base):
    with page.expect_navigation(timeout=WAIT) as navigation:
        page.click("#go")
    _answered(navigation.value, 500, base + "empty/500")


def test_a_click_that_navigates_ends_wait_for_url(page, base):
    page.click("#go")
    page.wait_for_url(base + "empty/500", timeout=WAIT)


def test_goto_of_a_frame_below_returns_the_response(page, base):
    frame = page.frames[1]
    url = base + "empty/500"
    _answered(frame.goto(url, timeout=WAIT), 500, url)
    assert frame.url == url


def test_an_empty_error_a_route_fulfills_is_an_answer_too(page, base):
    url = base + "routed"
    page.route(url, lambda route: route.fulfill(status=404, body=""))
    _answered(page.goto(url, timeout=WAIT), 404, url)


def test_a_navigation_nothing_answered_still_raises_and_says_no_load(page):
    from invisible_playwright.sync_api import Error

    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        url = "http://127.0.0.1:%d/" % closed.getsockname()[1]
    seen = _events(page)
    with pytest.raises(Error, match="NS_ERROR_CONNECTION_REFUSED"):
        page.goto(url, timeout=WAIT)
    if "domcontentloaded" not in seen:
        page.wait_for_event("domcontentloaded", timeout=WAIT)
    # One more round trip: every event the engine's error page caused has reached the client.
    page.context.cookies()
    assert "requestfailed" in seen
    assert "requestfinished" not in seen and "load" not in seen
