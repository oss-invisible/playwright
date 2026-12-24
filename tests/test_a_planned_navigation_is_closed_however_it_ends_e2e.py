"""A click that plans a navigation returns however that navigation ends.

The engine announces every planned navigation twice (Page.linkClicked "before"
and "after", from one member of nsDocShell's OnLinkClickEvent) and the client
waits for the pair (`Lifecycle.wait_for_action_signals`). A "before" without its
"after" leaves the click, or the next one, waiting until its timeout; a missing
"before" lets the click return before the page it navigates to.

Four ways a plan ends and one click that plans none: a plain link; a link to a
fragment of the page, which starts no load; a link that opens a new tab; a form submission that a second one of the same window
cancels before it starts (nsDocShell::CancelPlannedFormNavigation), so only the
second form is sent; a link whose click the page cancels, where nothing is
planned. The expected result is the one of the engine that announced the
"before" from nsDocShell::OnLinkClickWithLoadState: these are the same before
and after it.

A plan whose document is destroyed is not here: Juggler reports the pair of the
root document of a process only (PageAgent._linkClicked), and the engine's
gtest ADroppedPlanSendsTheAfterAsItDies covers it.
"""
from __future__ import annotations

import contextlib
import http.server
import threading

import pytest

from _waits import GESTURE_NEVER_EXPIRES

TOP = (b"<title>top</title>"
       b"<a id='next' href='/next'>next</a>"
       b"<a id='fragment' href='#part'>fragment</a>"
       b"<a id='cancelled' href='/cancelled' onclick='event.preventDefault()'>cancelled</a>"
       b"<a id='tab' href='/tab' target='_blank'>tab</a>"
       b"<form id='first' method='POST' action='/first'></form>"
       b"<form id='second' method='POST' action='/second'></form>"
       b"<button type='button' id='twice' onclick=\""
       b"document.getElementById('first').requestSubmit();"
       b"document.getElementById('second').requestSubmit()\">twice</button>")


@contextlib.contextmanager
def _site():
    posts = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = TOP if self.path == "/" else b"<title>%s</title>" % self.path.encode()
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            posts.append(self.path)
            self.rfile.read(int(self.headers.get("content-length", 0)))
            self.do_GET()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % server.server_address[1], posts
    finally:
        server.shutdown()
        server.server_close()


@contextlib.contextmanager
def _page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with _site() as (url, posts), InvisiblePlaywright(
            seed=4242, binary_path=firefox_binary, headless=True,
            extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        page = browser.new_context().new_page()
        page.goto(url, wait_until="load", timeout=30_000)
        yield page, url, posts


def _the_next_click_still_navigates(page, url):
    """No count of planned navigations was left open: the next click returns, on its page."""
    page.click("#next", timeout=30_000)
    assert page.url == url + "next", page.url


@pytest.mark.e2e
def test_a_plain_link_click_returns_on_its_page(firefox_binary):
    with _page(firefox_binary) as (page, url, _):
        _the_next_click_still_navigates(page, url)


@pytest.mark.e2e
def test_a_link_to_a_fragment_returns_on_the_same_document(firefox_binary):
    with _page(firefox_binary) as (page, url, _):
        page.click("#fragment", timeout=30_000)
        assert page.url == url + "#part", page.url
        _the_next_click_still_navigates(page, url)


@pytest.mark.e2e
def test_a_cancelled_link_click_returns_on_the_same_page(firefox_binary):
    with _page(firefox_binary) as (page, url, _):
        page.click("#cancelled", timeout=30_000)
        assert page.url == url, page.url
        _the_next_click_still_navigates(page, url)


@pytest.mark.e2e
def test_a_link_that_opens_a_tab_leaves_the_page_and_its_clicks_working(firefox_binary):
    with _page(firefox_binary) as (page, url, _):
        with page.context.expect_page(timeout=30_000) as opened:
            page.click("#tab", timeout=30_000)
        opened.value.wait_for_url(url + "tab", timeout=30_000)
        assert page.url == url, page.url
        page.bring_to_front()
        _the_next_click_still_navigates(page, url)


@pytest.mark.e2e
def test_a_form_submission_cancelled_by_a_second_one_does_not_hold_the_click(firefox_binary):
    with _page(firefox_binary) as (page, url, posts):
        page.click("#twice", timeout=30_000)
        assert page.url == url + "second", page.url
        assert posts == ["/second"], posts
        page.goto(url, wait_until="load", timeout=30_000)
        _the_next_click_still_navigates(page, url)
