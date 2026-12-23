"""A request ends once, with its body, as on stock Firefox.

The driver ends a request where the listener of its channel is told the end, so the bytes of the response are all there by
then, also for a response the engine holds back until its check of the body answers (a ``no-cors`` response of another site).
The verdict is "what stock Firefox with stock Playwright answers": for each request one ``requestfinished`` or
``requestfailed``, the body, and a page that reaches ``networkidle``. Local server only: the page on 127.0.0.1, the resources
of another site on localhost.
"""
from __future__ import annotations

import contextlib
import http.server
import threading

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><link rel=icon href=data:,><script>
onload = async () => {
  const other = "http://localhost:%d";
  const go = (url, options) => fetch(url, {cache: "no-store", ...options}).then(r => r.arrayBuffer()).catch(() => {});
  await go("/redirect");
  await go("/empty");
  await go("/aborted");
  await go("/fulfilled");
  await go(other + "/script", {mode: "no-cors"});
  await go(other + "/words", {mode: "no-cors"});
  const cancel = new AbortController();
  const held = go("/held", {signal: cancel.signal});
  await go("/release");
  cancel.abort();
  await held;
};
</script>"""

BODIES = {"/final": b"the body after a redirect", "/release": b"released", "/script": b"ok", "/words": b"not a script"}


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/held":
            # No answer: the page cancels this one.
            self.server.over.wait(60)
            return
        status, kind, body = 200, "text/plain", BODIES.get(path, b"")
        if path == "/":
            kind, body = "text/html", (PAGE % self.server.server_port).encode()
        elif path == "/redirect":
            status = 302
        elif path == "/empty":
            status = 204
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/final")
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def _server():
    with LocalServer(("127.0.0.1", 0), _Handler) as server:
        server.over = threading.Event()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.over.set()
            server.shutdown()


def _told(browser, port):
    """What the client is told of each request: its ends, in order, and the body of a request that finished."""
    context = browser.new_context()
    page = context.new_page()
    ends = []
    page.on("requestfinished", lambda request: ends.append((request, "finished")))
    page.on("requestfailed", lambda request: ends.append((request, "failed")))
    page.route("**/aborted", lambda route: route.abort())
    page.route("**/fulfilled", lambda route: route.fulfill(body="from the client"))
    page.goto("http://127.0.0.1:%d/" % port, wait_until="networkidle")
    told = {}
    for request, how in ends:
        body = None
        if how == "finished":
            response = request.response()
            try:
                body = response.body()
            except Exception as error:  # the text names a request id, which differs between the two browsers
                body = type(error).__name__
        told.setdefault(request.url.replace(str(port), "PORT"), []).append((how, body))
    # A page that closes while a request is held: the close answers, and the context holds nothing that keeps it.
    second = context.new_page()
    second.goto("http://127.0.0.1:%d/empty-page" % port)
    with second.expect_request("**/held"):
        second.evaluate("() => { fetch('/held'); }")
    second.close()
    context.close()
    return told


def test_a_request_ends_once_and_gives_its_body_as_on_stock(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with _server() as port:
        def on_stock():
            with stock_client()() as p:
                browser = p.firefox.launch()
                try:
                    return _told(browser, port)
                finally:
                    browser.close()

        stock = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            ours = _told(browser, port)
    assert len(stock) >= 9 and all(len(ends) == 1 for ends in stock.values()), "broken control: stock told %r" % stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
