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

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import stock_client
from _waits import wait_until

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><link rel=icon href=data:,><script>
onload = async () => {
  const other = "http://localhost:%d";
  const go = (url, options) => {
    window.step = url;  // the fetch the page waits for: a page that stops says where
    return fetch(url, {cache: "no-store", ...options}).then(r => r.arrayBuffer()).catch(() => {});
  };
  await go("/redirect");
  await go("/empty");
  await go("/aborted");
  await go("/fulfilled");
  await go(other + "/script", {mode: "no-cors"});
  await go(other + "/words", {mode: "no-cors"});
  const cancel = new AbortController();
  const held = go("/held", {signal: cancel.signal});
  await go("/release");
  window.step = "/held";
  cancel.abort();
  await held;
  window.over = true;
};
</script>"""

BODIES = {"/final": b"the body after a redirect", "/release": b"released", "/script": b"ok", "/words": b"not a script"}
#: The requests of the first page: each one has to be told, so that an arm that never
#: reaches a case is not read as agreeing with the other.
ASKED = {"http://127.0.0.1:PORT%s" % path
         for path in ("/", "/redirect", "/final", "/empty", "/aborted", "/fulfilled", "/release", "/held")}
ASKED |= {"http://localhost:PORT%s" % path for path in ("/script", "/words")}


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path.startswith("/held"):
            # No answer: the page cancels the one, and closes while it waits for the other.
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
    context.on("requestfinished", lambda request: ends.append((request, "finished")))
    context.on("requestfailed", lambda request: ends.append((request, "failed")))
    page.route("**/aborted", lambda route: route.abort())
    page.route("**/fulfilled", lambda route: route.fulfill(body="from the client"))
    page.goto("http://127.0.0.1:%d/" % port, wait_until="networkidle")
    try:
        page.wait_for_function("window.over")
    except Exception as error:
        raise AssertionError("the page stopped at %s" % page.evaluate("window.step")) from error
    # A page that closes while a request is held: the close answers, and what the client
    # is told of that request is compared like the rest.
    second = context.new_page()
    second.goto("http://127.0.0.1:%d/empty-page" % port)
    with second.expect_request("**/held-closed"):
        second.evaluate("() => { fetch('/held-closed'); }")
    second.close()
    # The same with the request held by a route that never answers it.
    third = context.new_page()
    held_routes = []
    third.route("**/held-routed", lambda route: held_routes.append(route))
    third.goto("http://127.0.0.1:%d/empty-page-routed" % port)
    third.evaluate("() => { fetch('/held-routed'); }")
    wait_until(lambda: held_routes, 30, lambda: third.wait_for_timeout(50))
    assert held_routes, "broken control: the route handler never had the request"
    third.close()
    page.evaluate("1")
    told = {}
    for request, how in ends:
        body = None
        if how == "finished":
            try:  # the request of the closed page has no response to read any more, on either browser
                body = request.response().body()
            except Exception as error:  # the text names a request id, which differs between the two browsers
                body = type(error).__name__
        told.setdefault(request.url.replace(str(port), "PORT"), []).append((how, body))
    context.close()
    return told


def test_a_request_ends_once_and_gives_its_body_as_on_stock(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with _server() as port:
        def on_stock():
            with stock_client()() as p:
                browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
                try:
                    return _told(browser, port)
                finally:
                    browser.close()

        stock = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            ours = _told(browser, port)
    control = "broken control: stock told %r" % stock
    assert ASKED <= set(stock), control
    # Stock says no end for what a closed page was loading, held by the server or by a route.
    assert not [url for url in stock if url.endswith(("/held-closed", "/held-routed"))], control
    assert all(len(ends) == 1 for ends in stock.values()), control
    for path in ("/aborted", "/held"):
        assert stock["http://127.0.0.1:PORT" + path] == [("failed", None)], control
    assert stock["http://127.0.0.1:PORT/fulfilled"] == [("finished", b"from the client")], control
    for url, path in (("http://127.0.0.1:PORT/final", "/final"), ("http://127.0.0.1:PORT/release", "/release"),
                      ("http://localhost:PORT/script", "/script")):
        assert stock[url] == [("finished", BODIES[path])], control
    # An opaque response of another site that is not a script gives no body on stock Firefox.
    assert stock["http://localhost:PORT/words"] == [("finished", b"")], control
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
