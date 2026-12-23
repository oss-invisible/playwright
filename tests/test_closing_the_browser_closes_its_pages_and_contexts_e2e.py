"""`browser.close()` tells the client that every page and every context closed, and then that the browser is gone, as Playwright does,
also while a popup is still waiting for its first response.

⛔ THE SOURCE. The driver's `Browser.close()` ends the process, and every context of the browser is closed with it: each page emits
`close`, each context emits `close`, the browser emits `disconnected`. A client that waits for `page.on("close")` or
`context.on("close")` to release its own records waits forever if they are not sent.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _servers import LocalServer
from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/popup":
            # the first response of the popup is held until the test has closed the browser
            self.server.asked.set()
            self.server.release.wait()
        body = b"<!doctype html><html><body><a id=link href=/popup target=_blank>link</a></body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def site():
    srv = LocalServer(("127.0.0.1", 0), _Handler)
    srv.asked, srv.release = threading.Event(), threading.Event()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv
    finally:
        srv.release.set()
        srv.shutdown()
        srv.server_close()


@pytest.mark.parametrize("popup_pending", [False, True], ids=["one page", "a popup waits for its first response"])
def test_closing_the_browser_closes_its_pages_and_contexts(firefox_binary, site, popup_pending):
    from invisible_playwright import InvisiblePlaywright

    seen = []
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False,
                             extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        browser.on("disconnected", lambda _: seen.append("disconnected"))
        context = browser.new_context()
        context.on("close", lambda _: seen.append("context close"))
        page = context.new_page()
        page.on("close", lambda _: seen.append("page close"))
        page.goto("http://127.0.0.1:%d/" % site.server_address[1])
        if popup_pending:
            page.click("#link", no_wait_after=True)
            # the event of the server, set when the popup's request is in its hands
            site.asked.wait()
        browser.close()
        assert page.is_closed()
        assert seen == ["page close", "context close", "disconnected"]
