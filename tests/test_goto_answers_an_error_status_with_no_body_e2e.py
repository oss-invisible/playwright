"""A 4xx or 5xx with no body is an answer: the navigation returns its response, as Playwright documents.

With no body to show Firefox puts its own error page in the frame and ends the navigation with a network error. `goto`
raised, so the status was never readable; a frame below and a click that navigates waited out their whole timeout; the
page never said `load`; the request said `requestfailed` and `response.body()` raised.

Without a Content-Length (chunked, ended by the close, or fulfilled by a route) the request ended well, the empty
document took the frame and the error page came over it: `goto` never returned.

Known-bad input: the core and the package before the fix -> every case fails but the fulfilled body and the
navigation nothing answered.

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
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.lstrip("/")
        if path.startswith("empty/"):
            self.send_response(int(path.split("/")[1]))
            self.send_header("content-length", "0")
            self.end_headers()
            return
        if path.startswith("unsized/"):
            # An error status with no body and no Content-Length: `chunked`, or ended by the `close`.
            _, kind, status = path.split("/")
            self.send_response(int(status))
            self.send_header("content-type", "text/html")
            self.send_header("connection", "close")
            if kind == "chunked":
                self.send_header("transfer-encoding", "chunked")
            self.end_headers()
            if kind == "chunked":
                self.wfile.write(b"0\r\n\r\n")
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


@pytest.mark.parametrize("fill", [{"status": 404, "body": ""},
                                  {"status": 500, "body": ""},
                                  {"status": 404, "body": "", "headers": {"content-length": "0"}}])
def test_an_empty_error_a_route_fulfills_is_an_answer_too(page, base, fill):
    url = base + "routed"
    page.route(url, lambda route: route.fulfill(**fill))
    seen = _events(page)
    _answered(page.goto(url, wait_until="load", timeout=WAIT), fill["status"], url)
    page.wait_for_load_state("load", timeout=WAIT)
    assert seen == ANSWERED


def test_an_error_a_route_fulfills_with_a_body_shows_its_body(page, base):
    url = base + "routed"
    page.route(url, lambda route: route.fulfill(status=404, body="here"))
    seen = _events(page)
    response = page.goto(url, wait_until="load", timeout=WAIT)
    assert (response.status, response.body()) == (404, b"here")
    page.context.cookies()
    assert seen == ANSWERED
    assert page.inner_text("body") == "here"


@pytest.mark.parametrize("kind", ["chunked", "close"])
@pytest.mark.parametrize("status", [404, 500])
def test_goto_returns_the_response_of_an_answer_with_no_length(page, base, kind, status):
    seen = _events(page)
    url = base + "unsized/%s/%d" % (kind, status)
    _answered(page.goto(url, wait_until="load", timeout=WAIT), status, url)
    page.wait_for_load_state("load", timeout=WAIT)
    # One more round trip: every event of the engine's error page has reached the client.
    page.context.cookies()
    assert seen == ANSWERED
    assert page.url == url


@pytest.mark.parametrize("kind", ["chunked", "close"])
def test_goto_of_a_frame_below_returns_the_response_of_an_answer_with_no_length(page, base, kind):
    frame = page.frames[1]
    url = base + "unsized/%s/500" % kind
    _answered(frame.goto(url, timeout=WAIT), 500, url)
    assert frame.url == url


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
