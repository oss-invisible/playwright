"""A ``no-cors`` fetch of a small ``text/plain`` of another site settles as on stock Firefox.

The engine holds the start, the bytes and the end of such a response until its JavaScript check of the body answers, while the
channel already says it has stopped. A driver that lets the listener of the channel go at that moment leaves the page's fetch
waiting for ever. The verdict is "what stock Firefox with stock Playwright answers", with and without a route on the page.
Local server only: the page on 127.0.0.1, the resource on localhost, which is another site.
"""
from __future__ import annotations

import contextlib
import http.server
import threading

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

# A body that reads as a script and one that does not.
BODIES = {"/script": b"ok", "/words": b"not a script"}

# The signal only bounds the wait: a fetch that never settles is told apart by its name.
FETCH = """async url => {
  try {
    const r = await fetch(url, {mode: "no-cors", cache: "no-store", signal: AbortSignal.timeout(30000)});
    return [r.type, r.status, r.ok, r.body === null];
  } catch (e) {
    return [e.name];
  }
}"""


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = BODIES.get(self.path.split("?")[0])
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if body is None else "text/plain")
        self.send_header("Cache-Control", "no-store")
        body = b"<!doctype html><link rel=icon href=data:,>" if body is None else body
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def _server():
    with LocalServer(("127.0.0.1", 0), _Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()


def _fetches(browser, port, routed):
    page = browser.new_context().new_page()
    if routed:
        page.route("**/*", lambda route: route.continue_())
    page.goto("http://127.0.0.1:%d/" % port)
    told = {path: page.evaluate(FETCH, "http://localhost:%d%s" % (port, path)) for path in sorted(BODIES)}
    page.context.close()
    return told


@pytest.mark.parametrize("routed", [False, True], ids=["plain", "routed"])
def test_a_fetch_of_another_site_that_the_engine_sniffs_settles_as_on_stock(firefox_binary, routed):
    from invisible_playwright import InvisiblePlaywright

    with _server() as port:
        def on_stock():
            with stock_client()() as p:
                browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
                try:
                    return _fetches(browser, port, routed)
                finally:
                    browser.close()

        stock = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            ours = _fetches(browser, port, routed)
    assert all(told[0] == "opaque" for told in stock.values()), "broken control: stock answered %r" % stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
