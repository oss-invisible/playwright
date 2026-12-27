"""A style sheet served from the memory cache is told to the client as on stock Firefox.

A second document of the same origin takes a fresh sheet from the engine's memory cache of style sheets
(``layout/style/Loader.cpp``): no channel is opened, and the engine only sends ``http-on-resource-cache-response``.
Neither our Juggler nor the one of Playwright's own Firefox observes that notification, so the client hears no request and
no response for the sheet. The verdict is "what stock Firefox with stock Playwright tells": the events of each request, by
page and URL, on the same two pages. Local server only, and it counts what reaches it.
"""
from __future__ import annotations

import collections
import contextlib
import http.server
import threading

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import OwnDisplay, stock_client

pytestmark = pytest.mark.e2e

PAGE = b"""<!doctype html><link rel=icon href=data:,><link rel=stylesheet href=/sheet.css><p id=t>text</p>"""
SHEET = b"#t { color: rgb(0, 128, 0) }"
APPLIED = "rgb(0, 128, 0)"
EVENTS = ("request", "response", "requestfinished", "requestfailed")
#: A browser of a new profile updates Mozilla's Safe Browsing lists seconds after it starts, and when that update ends between the two
#: documents, the second one asks the sheet again, in retail Firefox for Windows as here. No browser of the case updates them.
NO_LIST_UPDATE = {"browser.safebrowsing.provider.mozilla.updateURL": ""}


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.arrived[self.path] += 1
        sheet = self.path == "/sheet.css"
        body = SHEET if sheet else PAGE
        self.send_response(200)
        self.send_header("Content-Type", "text/css" if sheet else "text/html")
        self.send_header("Cache-Control", "max-age=3600" if sheet else "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def _server():
    with LocalServer(("127.0.0.1", 0), _Handler) as server:
        server.arrived = collections.Counter()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()


def _told(browser):
    """Two documents with the same sheet: per page, what the client is told of each URL, how often the sheet reached the
    server after it, and the colour it gives the text."""
    with _server() as server:
        origin = "http://127.0.0.1:%d" % server.server_port
        context = browser.new_context()
        events = []
        for name in EVENTS:
            context.on(name, lambda what, name=name: events.append(
                (name, (what.request if name == "response" else what).url.replace(origin, ""))))
        page = context.new_page()
        record = {}
        for path in ("/one", "/two"):
            del events[:]
            page.goto(origin + path, wait_until="networkidle")
            colour = page.evaluate("getComputedStyle(document.getElementById('t')).color")
            told = {}
            for name, url in events:
                told.setdefault(url, []).append(name)
            record[path] = {"told": told, "colour": colour, "sheet_arrivals": server.arrived["/sheet.css"]}
        context.close()
        return record


def test_a_sheet_from_the_memory_cache_is_told_as_on_stock(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    def on_stock():
        with stock_client()() as p, OwnDisplay() as display:
            browser = p.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=_reference_profile.prefs(NO_LIST_UPDATE))
            try:
                return _told(browser)
            finally:
                browser.close()

    stock = in_a_thread_of_its_own(on_stock)
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, extra_prefs=NO_LIST_UPDATE) as browser:
        ours = _told(browser)
    # The controls: without them two browsers that never used the memory cache, or that tell nothing at all, would agree.
    for who, record in (("stock", stock), ("ours", ours)):
        for path, page in record.items():
            assert page["colour"] == APPLIED, "broken control: the sheet is not applied on %s of %s: %r" % (path, who, record)
            assert page["sheet_arrivals"] == 1, "broken control: the sheet reached the server again on %s: %r" % (who, record)
    control = "broken control: stock told %r" % stock
    assert "request" in stock["/one"]["told"].get("/sheet.css", []), control
    assert "request" in stock["/two"]["told"].get("/two", []), control
    # A sheet taken from the HTTP cache instead has a channel, and stock tells it: then the case was not exercised.
    assert "/sheet.css" not in stock["/two"]["told"], control
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
