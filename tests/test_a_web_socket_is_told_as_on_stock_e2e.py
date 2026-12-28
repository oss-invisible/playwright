"""`page.on("websocket")` on our browser and on Playwright's own Firefox, in the same run, over the same local servers: the same sockets, the
same events of each, in the same order, with the same payloads and errors.

Both are driven by the same steps: a socket that talks text and binary and is closed by the server; a handshake the server answers 403; a
socket of an iframe of another site; a socket still open when its page navigates away; a socket still open when its page closes.
`page.on("request")` is listened to as well: the handshake is not a request of the page.

THE CLOSE OF A SOCKET LEFT BEHIND RACES THE DOCUMENT THAT FOLLOWS, in stock as in ours: a client drops the sockets of a document when the next
one commits, and a close that arrives after that is never told (4 of 72 rounds on Linux, either of the two). So the server holds the answer to
`/next` until the client has the close: nothing races it, and each of the two has to say it, once, in the same form. Past HELD seconds the
server answers and the step is red.
"""
from __future__ import annotations

import asyncio
import importlib
import threading
from http.server import BaseHTTPRequestHandler

import pytest
import websockets  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip
from websockets.sync.server import serve

from _servers import LocalServer
import _reference_profile

pytestmark = pytest.mark.e2e

#: seconds a step that waits for an event may take before the run is broken (a wait, not a measure)
PATIENCE = 30
#: seconds the server holds `/next` for the close of the socket left behind: under the time a `goto` is given, so that the step says why
HELD = 10
#: set by the client once it has the close of the socket left behind
close_told = threading.Event()
#: set by the server when it answered `/next` without that close
gave_up = threading.Event()

#: what the page does with its socket: it sends a text and a binary frame once it has heard a binary one
OPEN = """url => {
  const socket = window.socket = new WebSocket(url);
  socket.binaryType = 'arraybuffer';
  socket.onmessage = event => {
    if (typeof event.data !== 'string') { socket.send('from the page'); socket.send(new Uint8Array([5, 4, 3])); }
  };
}"""


class _Pages(BaseHTTPRequestHandler):
    """`/with-frame` holds `/frame` of another site (the same server under its other name); `/next` is answered once the client has the close of
    the socket left behind; every other path is an empty page."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/next" and not close_told.wait(HELD):
            gave_up.set()
        body = b""
        if self.path == "/with-frame":
            body = b'<iframe src="http://localhost:%d/frame"></iframe>' % self.server.server_address[1]
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _serve_socket(connection):
    if connection.request.path == "/talk":
        connection.send("hello")
        connection.send(b"\x00\x01\x02\xff")
        heard = [connection.recv(), connection.recv()]
        connection.send("heard %d" % len(heard))
        connection.close(1000, "done")
    else:                                   # "/stays": says one thing and keeps the socket until the page lets it go
        connection.send("first")
        for _ in connection:
            pass


def _refuse(connection, request):
    return connection.respond(403, "no") if request.path == "/refused" else None


@pytest.fixture
def servers():
    pages = LocalServer(("127.0.0.1", 0), _Pages)
    sockets = serve(_serve_socket, "127.0.0.1", 0, process_request=_refuse)
    for server in (pages, sockets):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % pages.server_address[1], "ws://127.0.0.1:%d" % sockets.socket.getsockname()[1]
    finally:
        sockets.shutdown()
        pages.shutdown()
        pages.server_close()


def _plain(payload):
    return payload if isinstance(payload, str) else ["binary"] + list(payload)


class _Told:
    """What the client was told of one socket."""

    def __init__(self, socket):
        self.socket = socket
        self.events = []
        self.first = asyncio.get_running_loop().create_future()
        self.closed = asyncio.get_running_loop().create_future()
        socket.on("framereceived", self._received)
        socket.on("framesent", lambda payload: self.events.append(["framesent", _plain(payload)]))
        socket.on("socketerror", lambda error: self.events.append(["socketerror", error]))
        socket.on("close", self._ended)

    def _received(self, payload):
        self.events.append(["framereceived", _plain(payload)])
        if not self.first.done():
            self.first.set_result(None)

    def _ended(self, socket):
        self.events.append(["close", socket.is_closed()])
        if not self.closed.done():
            self.closed.set_result(None)

    def record(self):
        return {"url": self.socket.url, "events": list(self.events), "is_closed": self.socket.is_closed()}


async def _ended(asking):
    try:
        await asyncio.wait_for(asking, PATIENCE)
    except Exception as failure:  # noqa: BLE001 - the outcome compared is the error
        return "%s: %s" % (type(failure).__name__, str(failure).splitlines()[0])
    return "answered"


def _judge_left_behind(record):
    """The socket left behind is said closed while the next document is held: its one frame, then one close, and closed."""
    assert not gave_up.is_set(), "no close was told while the next document was held: %r" % record
    assert record["events"] == [["framereceived", "first"], ["close", True]] and record["is_closed"] is True, record


async def _what_the_client_is_told(browser, pages, sockets):
    context = await browser.new_context()
    page = await context.new_page()
    told, requests = [], []
    page.on("websocket", lambda socket: told.append(_Told(socket)))
    page.on("request", lambda request: requests.append(request.url))

    async def opened(where, path):
        """The socket `where` (a page or a frame) opens to `path`, as the client was told of it."""
        async with page.expect_websocket() as info:
            await where.evaluate(OPEN, sockets + path)
        socket = await info.value
        return next(one for one in told if one.socket is socket)

    async def round_trip():
        """What the browser said before a later request ended is at the client once the client is told that end."""
        async with page.expect_event("requestfinished", lambda request: request.url.endswith("/round")):
            await page.evaluate("fetch('/round').then(answer => answer.text())")

    said = {}
    await page.goto(pages + "/")
    talk = await opened(page, "/talk")
    await asyncio.wait_for(talk.closed, PATIENCE)
    said["talk"] = talk.record()

    refused = await opened(page, "/refused")
    await asyncio.wait_for(refused.closed, PATIENCE)
    await round_trip()
    said["refused"] = [one.record() for one in told if one.socket.url.endswith("/refused")]

    await page.goto(pages + "/with-frame")
    frame = next(one for one in page.frames if one.url.endswith("/frame"))
    in_frame = await opened(frame, "/talk")
    await asyncio.wait_for(in_frame.closed, PATIENCE)
    said["frame_of_another_site"] = in_frame.record()

    left = await opened(page, "/stays")
    await asyncio.wait_for(left.first, PATIENCE)
    close_told.clear()
    gave_up.clear()
    left.socket.on("close", lambda _: close_told.set())
    await page.goto(pages + "/next")
    await round_trip()
    said["navigated_away"] = left.record()
    _judge_left_behind(said["navigated_away"])

    stays = await opened(page, "/stays")
    await asyncio.wait_for(stays.first, PATIENCE)
    waiting = asyncio.ensure_future(stays.socket.wait_for_event("framereceived"))
    await page.evaluate("1")
    await page.close()
    other = await context.new_page()
    await other.goto(pages + "/")
    said["open_at_page_close"] = [await _ended(waiting), stays.record()]
    said["requests"] = requests
    await context.close()
    assert left.record() == said["navigated_away"], "told again later: %r" % left.record()
    return said


def test_the_web_sockets_of_a_page_are_told_as_on_stock(firefox_binary, servers):
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return await _what_the_client_is_told(browser, *servers)
            finally:
                await browser.close()

    async def on_ours():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            return await _what_the_client_is_told(browser, *servers)

    stock = asyncio.run(on_stock())
    ours = asyncio.run(on_ours())
    # the control: stock was told what the steps make, so an equality with nothing in it cannot pass
    assert stock["talk"]["events"][0] == ["framereceived", "hello"] and stock["talk"]["events"][-1] == ["close", True], stock
    assert any(event[0] == "socketerror" for one in stock["refused"] for event in one["events"]), stock
    assert stock["frame_of_another_site"]["events"][-1] == ["close", True], stock
    assert stock["navigated_away"]["events"][0] == ["framereceived", "first"], stock
    assert not [url for url in stock["requests"] if url.startswith("ws")], stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
