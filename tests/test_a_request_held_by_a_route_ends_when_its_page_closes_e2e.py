"""A page that closes while a route holds one of its requests: the client is told nothing of that request, as on stock.

A route holds a `fetch` (the handler takes the route and never answers) and the page closes. The browser cancels the held
channel, the request ends and nothing of it is kept (`juggler/tests/every_announced_request_ends_once.test.mjs` in the
engine), and no `requestfailed` or `requestfinished` is said, on the page or on the context: stock Firefox with stock
Playwright says neither (the stock cell
`test_a_request_ends_once_and_gives_its_body_as_on_stock_e2e.py` compares the two, with and without a route).
The test reads the events right after `page.close()` returns, which is the last moment one could arrive: the engine says
what it has to say of a page before it detaches it.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _servers import LocalServer
from _waits import wait_until

HELD_PATH = "/held"
PAGE = b"<!doctype html><title>owner</title><p>the page that starts a request and is closed before it ends"

@pytest.fixture
def served():
    """A local server that counts the requests it receives by path."""
    asked = []
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            with lock:
                asked.append(self.path.split("?")[0])
            body = PAGE if self.path.split("?")[0] == "/" else b"held"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1], lambda: list(asked)
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.e2e
def test_a_held_request_is_let_go_in_silence_when_its_page_closes(firefox_binary, served, engine_at_least):
    engine_at_least("firefox-73")
    from invisible_playwright import InvisiblePlaywright

    base, asked = served
    held_url = base + HELD_PATH
    held_routes = []
    page_failed, page_finished, context_failed = [], [], []

    def holds(route):
        # takes the route and never answers it: the request stays in the browser's network layer
        held_routes.append(route)

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=True) as browser:
        context = browser.new_context()
        page = context.new_page()
        page.on("requestfailed", lambda r: page_failed.append((r.url, r.failure)))
        page.on("requestfinished", lambda r: page_finished.append(r.url))
        context.on("requestfailed", lambda r: context_failed.append((r.url, r.failure)))
        page.route("**/held", holds)

        page.goto(base + "/", wait_until="load")
        page.evaluate("url => { fetch(url).catch(() => {}); }", held_url)

        # Positive control, on the event and not on a time: the handler has the request, and the server has not been asked for it.
        # (`wait_for_timeout` is what lets the client's dispatcher run the handler.)
        wait_until(lambda: held_routes, 30, lambda: page.wait_for_timeout(50))
        assert held_routes, "the route handler never received the request of the page's fetch: nothing was held. server saw %r" % asked()
        assert held_routes[0].request.url == held_url, "the handler received %r, not the fetch's URL" % held_routes[0].request.url
        assert HELD_PATH not in asked(), "the server was asked for the held request before the page closed: %r" % asked()
        assert [f for f in page_failed if f[0] == held_url] == [], "the held request failed before the page closed: %r" % page_failed

        page.close()

        # Right after the return, no wait: what the engine says of a page comes before its detach.
        assert [f for f in page_failed if f[0] == held_url] == [], "stock says no requestfailed for it, ours did: %r" % page_failed
        assert [f for f in context_failed if f[0] == held_url] == [], "nor on the context: %r" % context_failed
        assert held_url not in page_finished, "the held request was reported finished: requestfinished heard %r" % page_finished
        assert HELD_PATH not in asked(), "the server was asked for the held request: %r" % asked()
