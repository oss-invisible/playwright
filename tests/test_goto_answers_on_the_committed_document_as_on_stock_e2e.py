"""`goto` to a page that leaves from its own load handler, on Playwright's own Firefox and on ours.

The file is in the row ``wrapper.e2e.stock_twin.dnd``: Playwright's own Firefox is installed only for the legs of the
rows that declare it (``stock_firefox``), and no part of the whole suite has it.
"""
from __future__ import annotations

import http.server
import threading

import _reference_profile
import pytest
from _persona_live import stock_playwright
from _popup_geometry import in_a_thread_of_its_own

PAGE = (b"<!doctype html><html><head><title>%s</title></head><body>"
        b"<a id=next href='/second'>next</a></body></html>")


def _goto_on_a_page_that_moves_on(browser, base, arrived, release):
    """`goto` to a page that leaves from its load handler: the address when `goto` returns, and once the other commits."""
    page = browser.new_context().new_page()
    page.goto(base + "/moves", wait_until="load")
    assert arrived.wait(30), "the page's own navigation never reached the server"
    on_return = page.url
    release.set()
    page.wait_for_url(base + "/held")
    return [on_return.replace(base, ""), page.url.replace(base, "")]


@pytest.mark.e2e
def test_goto_answers_on_the_committed_document_when_the_page_moves_on_as_on_stock(firefox_binary):
    """The page's own navigation is on its way when `goto` returns: the answer is the document that committed, ours, and
    the other is the frame's once it commits. The same steps on Playwright's own Firefox and on ours (Playwright
    654e165b, `server/frames.ts`: the lifecycle events are cleared at the commit, `_onClearLifecycle`).
    """
    from invisible_playwright import InvisiblePlaywright

    arrived, release = threading.Event(), threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = PAGE % self.path.encode()
            if self.path == "/moves":
                body = body.replace(b"</body>", b"<script>addEventListener('load', "
                                    b"() => location.replace('/held'))</script></body>")
            elif self.path == "/held":
                arrived.set()
                release.wait(60)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]

    def on_stock():
        with stock_playwright()() as p:
            browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return _goto_on_a_page_that_moves_on(browser, base, arrived, release)
            finally:
                browser.close()

    try:
        stock = in_a_thread_of_its_own(on_stock)
        arrived.clear()
        release.clear()
        with InvisiblePlaywright(seed=4245, binary_path=firefox_binary, headless=True) as browser:
            ours = _goto_on_a_page_that_moves_on(browser, base, arrived, release)
        assert stock == ["/moves", "/held"], stock
        assert ours == stock, "ours %r, stock %r" % (ours, stock)
    finally:
        release.set()
        srv.shutdown()
