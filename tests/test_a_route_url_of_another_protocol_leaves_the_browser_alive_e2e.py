"""E2E: ``route.continue_`` and ``route.fallback`` with a URL of another protocol raise, and the browser goes on answering. ``file:`` for an
``http:`` request took it down (official suite, ``test_request_continue.py::test_should_raise_except``).
"""
from __future__ import annotations

import http.server
import pathlib
import threading

import pytest

from _servers import LocalServer
from _session_end import EndingPlaywright

pytestmark = pytest.mark.e2e


class _Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = b"<!doctype html><link rel=icon href=data:,><title>served</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def site():
    server = LocalServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("how", ["continue_", "fallback"])
def test_a_route_url_of_another_protocol_leaves_the_browser_alive(firefox_binary, site, how):
    refused = []

    other = pathlib.Path(__file__).as_uri()

    def handle(route):
        # `continue_` sends the URL itself; after `fallback(url=...)` in a later handler, it is this one that sends it
        try:
            route.continue_(**({"url": other} if how == "continue_" else {}))
        except Exception as error:  # noqa: BLE001 - the message is what is checked
            refused.append(str(error))
            route.continue_(url=site)

    with EndingPlaywright(seed=42, binary_path=firefox_binary, headless=True, timezone="America/New_York", locale="en-US") as browser:
        page = browser.new_page()
        page.route("**/*", handle)
        if how == "fallback":  # registered second, so it runs first
            page.route("**/*", lambda route: route.fallback(url=other))
        page.goto(site)
        assert page.title() == "served"
        assert page.evaluate("1 + 1") == 2
    assert refused and "New URL must have same protocol as overridden URL" in refused[0]
