"""`networkidle` through the public API: the waits that run in the CLIENT.

`page.goto(..., wait_until="networkidle")` is answered by the server, but
`page.wait_for_load_state("networkidle")`, `wait_for_url(...,
wait_until="networkidle")` and `expect_navigation(wait_until="networkidle")`
are not: the vendored client waits for a `loadstate {"add": "networkidle"}`
event on the frame, and the server never sent one. All three timed out on a
loaded, silent page. Measured on main 2026-10-04: `wait_for_load_state("load")`
in 0.0 s, `wait_for_load_state("networkidle")` TimeoutError at 5 s.

The unit halves are in `test_juggler_lifecycle.py` (the state is born once,
without a waiter) and `test_frame_dispatch.py` (it goes up as a load state).
"""
from __future__ import annotations

import http.server
import threading

import pytest

from _persona_live import stock_playwright
from _popup_geometry import in_a_thread_of_its_own

PAGE = (b"<!doctype html><html><head><title>%s</title></head><body>"
        b"<a id=next href='/second'>next</a></body></html>")


def _serve():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = PAGE % self.path.encode()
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
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


@pytest.mark.e2e
def test_the_client_side_networkidle_waits_resolve(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    srv, base = _serve()
    try:
        with InvisiblePlaywright(seed=4245, binary_path=firefox_binary,
                                 headless=True) as browser:
            page = browser.new_context().new_page()
            page.goto(base + "/first", wait_until="load", timeout=30_000)
            page.wait_for_load_state("networkidle", timeout=30_000)

            page.goto(base + "/plain", wait_until="load", timeout=30_000)
            page.wait_for_url(base + "/plain", wait_until="networkidle",
                              timeout=30_000)

            page.goto(base + "/first", wait_until="networkidle", timeout=30_000)
            with page.expect_navigation(wait_until="networkidle",
                                        timeout=30_000):
                page.click("#next")
            assert page.url == base + "/second", page.url
    finally:
        srv.shutdown()


@pytest.mark.e2e
def test_the_load_states_stay_those_of_the_committed_document_while_a_navigation_is_pending(firefox_binary):
    """A navigation that has started and not committed leaves the old document, and its load states, in the frame.

    Playwright clears them at the commit and not at the request (server/frames.ts at 654e165b: `_onClearLifecycle` is
    called on commit, line 276; `frameRequestedNavigation`, lines 228-242, clears nothing). Cleared at the start,
    `wait_for_load_state` hung until the new document arrived, and a goto to a page that calls `location.replace` from
    its load handler lost `domcontentloaded` before reading it (F295).
    """
    from invisible_playwright import InvisiblePlaywright

    arrived, release = threading.Event(), threading.Event()
    answered = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/held":
                arrived.set()
                release.wait(60)
                answered.append(True)
            body = PAGE % self.path.encode()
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
    try:
        with InvisiblePlaywright(seed=4245, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_context().new_page()
            page.goto(base + "/first", wait_until="load", timeout=30_000)
            page.evaluate("() => { location.href = '/held' }")
            assert arrived.wait(30), "the navigation never reached the server"
            page.evaluate("1")  # one round trip: what the server said about the frame has reached the client
            page.wait_for_load_state("domcontentloaded")
            page.wait_for_load_state("load")
            assert page.url == base + "/first", page.url
            assert not answered, "the waits came back after the new document, not before it"

            release.set()
            page.wait_for_url(base + "/held", wait_until="load", timeout=30_000)
            assert page.title() == "/held"
    finally:
        release.set()
        srv.shutdown()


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
            browser = p.firefox.launch()
            try:
                return _goto_on_a_page_that_moves_on(browser, base, arrived, release)
            finally:
                browser.close()

    try:
        stock, _ = in_a_thread_of_its_own(on_stock)
        arrived.clear()
        release.clear()
        with InvisiblePlaywright(seed=4245, binary_path=firefox_binary, headless=True) as browser:
            ours = _goto_on_a_page_that_moves_on(browser, base, arrived, release)
        assert stock == ["/moves", "/held"], stock
        assert ours == stock, "ours %r, stock %r" % (ours, stock)
    finally:
        release.set()
        srv.shutdown()
