"""A page visited twice in the first seconds of a new browser is loaded twice, and no third time.

Firefox keeps a picture of the pages its new tab shows as most visited, and takes it by loading them again in a window of its own:
no cookie, ``Pragma: no-cache``. It reads that list when it starts, so a page that is on it by then is loaded a third time a few
seconds later. A person cannot visit a page twice that early; a program can, and with engine 79 one did: with the storage layer
logging its statements, which stretches the start, in 32 of 96 browsers on a four-core Windows machine (1 of 48 in another run),
and with no log in none of 144. A retail Firefox 159 driven over Marionette right after its start: in none of 318.

The picture itself stays:
``test_the_picture_of_a_much_visited_page_is_taken_by_the_context_that_visited_it_last_e2e`` asks for it, five minutes in.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _servers import LocalServer
from _socks_servers import EXIT, Gateway

pytestmark = pytest.mark.e2e

BROWSERS = 24
#: Seconds on the page after the second visit: the third load came 4 to 7 s after the start.
WAIT = 12
ROAD = "127.7.0.2"
HOST = "127.0.1.1"
PREFS = {
    "network.proxy.allow_hijacking_localhost": True,
    "network.proxy.no_proxies_on": "",
    "browser.newtabpage.activity-stream.default.sites": "",
}


class _Site:
    """``loads``: ``(pragma, cookie)`` of every request for the page."""

    def __init__(self) -> None:
        self.loads = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                page = self.path == "/kept"
                if page:
                    site.loads.append((self.headers.get("Pragma"), self.headers.get("Cookie")))
                body = b"<!doctype html><title>kept</title><p>kept" if page else b""
                self.send_response(200 if page else 404)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Set-Cookie", "visited=1; Path=/")
                self.end_headers()
                self.wfile.write(body)

        self.server = LocalServer((HOST, 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://%s:%d/kept" % (HOST, self.server.server_address[1])

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


# Twenty-four browsers one after the other, 12 s on each page: longer than the deadline a test of the suite has by itself.
@pytest.mark.timeout(900, method="thread")
def test_two_visits_right_after_the_start_load_the_page_twice(firefox_binary, monkeypatch, tmp_path):
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setenv("MOZ_LOG", "timestamp,sync,mozStorage:4")
    monkeypatch.setenv("MOZ_LOG_FILE", str(tmp_path / "storage"))
    site = _Site()
    again = {}
    try:
        with Gateway(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT, exit_host=ROAD, tcp_from_exit=True) as road:
            for number in range(BROWSERS):
                site.loads.clear()
                with InvisiblePlaywright(seed=5151 + number, binary_path=firefox_binary, headless=True, humanize=False,
                                         timezone="UTC", extra_prefs=PREFS) as browser:
                    page = browser.new_context(proxy=road.proxy).new_page()
                    page.goto(site.url, wait_until="networkidle")
                    page.goto(site.url, wait_until="networkidle")
                    page.wait_for_timeout(WAIT * 1000)
                    loads = list(site.loads)
                print("browser", number, "loads", loads)
                assert len(loads) >= 2, "the two visits did not reach the server: %r" % loads
                if len(loads) > 2:
                    again[number] = loads
        assert not again, "the page was loaded again in %d of %d browsers: %r" % (len(again), BROWSERS, again)
    finally:
        site.close()
