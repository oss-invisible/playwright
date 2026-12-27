"""What the first lines of a document do reaches a client that listens for it before the first `goto`, as on Playwright's own Firefox.

A document of which nothing was asked is born without the agents that say what happens in it, so the client declares what it listens for
before the document exists: an event it does not declare is one the first lines of a new page never tell. `pageerror`, `weberror` and
`websocket` are said by those agents. A new page listens for the three and goes to a document that opens two sockets and throws before its
load, with a frame of another site that throws too; our browser and Playwright's Firefox, in the same run over the same local servers, tell
the same errors and the same sockets.
"""
from __future__ import annotations

import asyncio
import importlib
import threading
from http.server import BaseHTTPRequestHandler

import pytest
import websockets  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip
from websockets.sync.server import serve

import _reference_profile
from _servers import LocalServer

pytestmark = pytest.mark.e2e

#: seconds the events of a document may take after its load before the run is told what is missing (a wait, not a measure)
PATIENCE = 30

DOCUMENT = """<!doctype html>
<script>
window.sockets = [new WebSocket("%(sockets)s/first"), new WebSocket("%(sockets)s/second")];
</script>
<script>throw new Error("a first line of the page");</script>
<iframe src="http://localhost:%(port)d/frame"></iframe>
"""
FRAME = '<!doctype html><script>throw new TypeError("a first line of the frame");</script>'


class _Pages(BaseHTTPRequestHandler):
    """`/` is DOCUMENT and `/frame` is FRAME, asked under the server's other name: a frame of another site, in its own process."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/frame":
            body = FRAME.encode()
        elif self.path == "/":
            body = (DOCUMENT % {"sockets": self.server.sockets, "port": self.server.server_address[1]}).encode()
        else:
            body = b""
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _stay(connection):
    for _ in connection:
        pass


@pytest.fixture
def document():
    pages = LocalServer(("127.0.0.1", 0), _Pages)
    sockets = serve(_stay, "127.0.0.1", 0)
    pages.sockets = "ws://127.0.0.1:%d" % sockets.socket.getsockname()[1]
    for server in (pages, sockets):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % pages.server_address[1]
    finally:
        sockets.shutdown()
        pages.shutdown()
        pages.server_close()


async def _what_the_client_is_told(browser, url):
    context = await browser.new_context()
    page = await context.new_page()
    errors, web_errors, sockets = [], [], []
    page.on("pageerror", lambda error: errors.append((error.name, error.message)))
    context.on("weberror", lambda told: web_errors.append((told.error.name, told.error.message)))
    page.on("websocket", lambda socket: sockets.append(socket.url))
    await page.goto(url, wait_until="load")
    loop = asyncio.get_running_loop()
    end = loop.time() + PATIENCE
    while min(len(errors), len(web_errors), len(sockets)) < 2 and loop.time() < end:
        await asyncio.sleep(0.05)
    # what one process says is in order, what two processes say is not: the errors of the page and of its frame are compared as a set
    said = {"pageerror": sorted(errors), "weberror": sorted(web_errors), "websocket": sorted(sockets)}
    await context.close()
    return said


def test_the_errors_and_sockets_of_the_first_lines_of_a_new_page_are_told_as_on_stock(firefox_binary, document):
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return await _what_the_client_is_told(browser, document)
            finally:
                await browser.close()

    async def on_ours():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            return await _what_the_client_is_told(browser, document)

    stock = asyncio.run(on_stock())
    ours = asyncio.run(on_ours())
    # the control: stock was told what the document does, so an equality with nothing in it cannot pass
    assert sorted(message for _, message in stock["pageerror"]) == ["a first line of the frame", "a first line of the page"], stock
    assert stock["weberror"] == stock["pageerror"] and len(stock["websocket"]) == 2, stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
