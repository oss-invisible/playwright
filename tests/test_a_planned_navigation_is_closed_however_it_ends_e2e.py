"""A click that plans a navigation returns however that navigation ends.

The engine announces every planned navigation twice (Page.linkClicked "before"
and "after", from one member of nsDocShell's OnLinkClickEvent) and the client
waits for the pair (`Lifecycle.wait_for_action_signals`). A "before" without its
"after" leaves the click, or the next one, waiting until its timeout; a missing
"before" lets the click return before the page it navigates to.

Four ways a plan ends: a plain link, a click the page cancels, a link that opens
a new tab, a document destroyed between the plan and its start. The expected
result is the one of the engine that announced the "before" from
nsDocShell::OnLinkClickWithLoadState: these are the same before and after it.
"""
from __future__ import annotations

import contextlib
import http.server
import threading

import pytest

TOP = (b"<title>top</title>"
       b"<a id='next' href='/next'>next</a>"
       b"<a id='cancelled' href='/cancelled' onclick='event.preventDefault()'>cancelled</a>"
       b"<a id='tab' href='/tab' target='_blank'>tab</a>"
       b"<iframe src='/frame'></iframe>")

# The submission plans the navigation of the frame at once; the frame is removed
# before the plan can start.
FRAME = (b"<form method='POST' action='/post'></form>"
         b"<button type='button' id='destroy' onclick=\""
         b"document.forms[0].requestSubmit();"
         b"parent.document.querySelector('iframe').remove()\">destroy</button>")


@contextlib.contextmanager
def _site():
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = {"/": TOP, "/frame": FRAME}.get(
                self.path, b"<title>%s</title>" % self.path.encode())
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            self.do_GET()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


@contextlib.contextmanager
def _page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with _site() as url, InvisiblePlaywright(
            seed=4242, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_context().new_page()
        page.goto(url, wait_until="load", timeout=30_000)
        yield page, url


def _the_next_click_still_navigates(page, url):
    """No count of planned navigations was left open: the next click returns, on its page."""
    page.click("#next", timeout=30_000)
    assert page.url == url + "next", page.url


@pytest.mark.e2e
def test_a_plain_link_click_returns_on_its_page(firefox_binary):
    with _page(firefox_binary) as (page, url):
        _the_next_click_still_navigates(page, url)


@pytest.mark.e2e
def test_a_cancelled_link_click_returns_on_the_same_page(firefox_binary):
    with _page(firefox_binary) as (page, url):
        page.click("#cancelled", timeout=30_000)
        assert page.url == url, page.url
        _the_next_click_still_navigates(page, url)


@pytest.mark.e2e
def test_a_link_that_opens_a_tab_leaves_the_page_and_its_clicks_working(firefox_binary):
    with _page(firefox_binary) as (page, url):
        with page.context.expect_page(timeout=30_000) as opened:
            page.click("#tab", timeout=30_000)
        opened.value.wait_for_url(url + "tab", timeout=30_000)
        assert page.url == url, page.url
        page.bring_to_front()
        _the_next_click_still_navigates(page, url)


@pytest.mark.e2e
def test_a_plan_whose_document_is_destroyed_does_not_hold_the_click(firefox_binary):
    with _page(firefox_binary) as (page, url):
        page.frame_locator("iframe").locator("#destroy").click(timeout=30_000)
        assert page.query_selector("iframe") is None
        _the_next_click_still_navigates(page, url)
