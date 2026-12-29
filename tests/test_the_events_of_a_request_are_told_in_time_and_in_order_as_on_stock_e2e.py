"""When the client hears of a request, and in which order with what the page says: our browser and Playwright's own Firefox, in the same run, over
the same local server, told the same.

The browser may keep what it has to say of the requests of a page while the page is loading, to say it together. Nothing of that may be read:

* a request the page makes while nothing else happens is told while the server still holds its answer, both when it is the only one in flight
  and when another one is still open;
* a request and its response are told before the console message the page writes after the answer;
* a document is told before the frame says it navigated, and its sub-resources before it says it loaded;
* the body of a response is there as soon as the response is told;
* with `page.on("websocket")` as the only listener, a handshake the server refuses is told as stock tells it, with the status of the answer.

No step measures a time: the server holds an answer until the test releases it, and every wait ends with an event.
"""
from __future__ import annotations

import asyncio
import importlib
import threading
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

import pytest

from _servers import LocalServer
import _reference_profile

pytestmark = pytest.mark.e2e

#: seconds a step that waits for an event may take before the run is broken (a wait, not a measure)
PATIENCE = 30

#: seconds a held answer waits for the test before the server gives it: far longer than a step, because an answer that came by itself would make
#: the browser tell what the step waits for
HOLD = 10 * PATIENCE

#: the bytes of `/body`
BODY = bytes(range(256)) * 64

#: what the server answers, by path; every other path is an empty page
FILES = {
    "/document": ("text/html", b'<script src="/a.js"></script><img src="/b.gif">'),
    "/a.js": ("text/javascript", b"window.ran = 1"),
    "/b.gif": ("image/gif", b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x00\x00\x00\x00\x00,\x00\x00\x00\x00"
                            b"\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"),
    "/body": ("application/octet-stream", BODY),
}

#: the paths whose answer waits for the test
HELD = ("/go1", "/held1", "/open", "/go2", "/held2")


class _Pages(BaseHTTPRequestHandler):
    """`FILES`, the answers of `HELD` when the test releases them, and 404 to the handshake of a socket."""

    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("Upgrade", "").lower() == "websocket":
            self._answer(404, "text/plain", b"no")
            return
        gate = self.server.gates.get(self.path)
        if gate is not None:
            gate.wait(HOLD)
        self._answer(200, *FILES.get(self.path, ("text/html", b"")))

    def _answer(self, status, kind, body):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


class _Site(LocalServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Pages)
        self.gates = {}

    def hold(self):
        """Every path of `HELD` waits again."""
        self.gates = {path: threading.Event() for path in HELD}

    def release(self, path):
        self.gates[path].set()


@pytest.fixture
def site():
    server = _Site()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server
    finally:
        for gate in server.gates.values():
            gate.set()
        server.shutdown()
        server.server_close()


def _address(site):
    return "http://127.0.0.1:%d" % site.server_address[1]


def _path(url):
    return urlsplit(url).path


def _before(said, first, then):
    return first in said and then in said and said.index(first) < said.index(then)


async def _heard(page, path, release):
    """Whether the client is told of the request `path`, which the page makes once `release` lets the server answer what the page waits for."""
    try:
        async with page.expect_request(lambda request: _path(request.url) == path, timeout=PATIENCE * 1000):
            release()
    except Exception as failure:  # noqa: BLE001 - the outcome compared is the error
        return "%s: %s" % (type(failure).__name__, str(failure).splitlines()[0])
    return "told"


async def _the_requests(browser, site):
    """What the client is told of the requests of a page: the facts compared, and every event in the order it came."""
    address = _address(site)
    site.hold()
    context = await browser.new_context()
    page = await context.new_page()
    said = []
    await page.goto(address + "/")
    page.on("request", lambda request: said.append(["request", _path(request.url)]))
    page.on("response", lambda response: said.append(["response", _path(response.url)]))
    page.on("console", lambda message: said.append(["console", message.text]))
    page.on("framenavigated", lambda frame: said.append(["framenavigated", _path(frame.url)]))
    page.on("load", lambda _: said.append(["load"]))

    # The answer of this call is at the client before `/go1` is released: from then on the browser has only the requests to tell.
    await page.evaluate("() => { fetch('/go1').then(() => fetch('/held1')); }")
    alone = await _heard(page, "/held1", lambda: site.release("/go1"))
    site.release("/held1")

    await page.evaluate("() => { fetch('/open'); fetch('/go2').then(() => fetch('/held2')); }")
    second = await _heard(page, "/held2", lambda: site.release("/go2"))
    site.release("/held2")

    # `/open` is still held.
    await page.evaluate("fetch('/x').then(answer => answer.text()).then(() => console.log('after'))")
    async with page.expect_response(lambda response: _path(response.url) == "/body", timeout=PATIENCE * 1000) as info:
        await page.evaluate("() => { fetch('/body').then(answer => answer.arrayBuffer()); }")
    body = await (await info.value).body()

    site.release("/open")
    mark = len(said)
    await page.goto(address + "/document")
    navigated = said[mark:]
    await context.close()

    facts = {
        "alone": alone,
        "with_another_open": second,
        "request_before_the_console_after_it": _before(said, ["request", "/x"], ["console", "after"]),
        "response_before_the_console_after_it": _before(said, ["response", "/x"], ["console", "after"]),
        "body_is_what_the_server_sent": body == BODY,
        "document_before_framenavigated": _before(navigated, ["request", "/document"], ["response", "/document"])
        and _before(navigated, ["response", "/document"], ["framenavigated", "/document"]),
        "sub_resources_before_load": all(_before(navigated, [what, path], ["load"])
                                         for what in ("request", "response") for path in ("/a.js", "/b.gif")),
    }
    return facts, said


async def _the_refused_socket(browser, site):
    """What the client is told of a socket whose handshake is answered 404, with no listener but the one of the sockets."""
    site.hold()
    context = await browser.new_context()
    page = await context.new_page()
    told = []

    def heard(socket):
        record = {"url": _path(socket.url), "events": []}
        told.append(record)
        socket.on("socketerror", lambda error: record["events"].append(["socketerror", error]))
        socket.on("close", lambda closed: record["events"].append(["close", closed.is_closed()]))

    page.on("websocket", heard)
    await page.goto(_address(site) + "/")
    await page.evaluate("url => new Promise(done => { new WebSocket(url).onclose = () => done(); })",
                        "ws://127.0.0.1:%d/refused" % site.server_address[1])
    # What the browser said before this answer is at the client with it.
    await page.evaluate("1")
    await context.close()
    return told


def _on_both(steps, firefox_binary, site):
    """What `steps` gives on stock and on ours."""
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return await steps(browser, site)
            finally:
                await browser.close()

    async def on_ours():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            return await steps(browser, site)

    return asyncio.run(on_stock()), asyncio.run(on_ours())


def test_the_requests_of_a_page_are_told_in_time_and_in_order_as_on_stock(firefox_binary, site):
    (stock, stock_said), (ours, ours_said) = _on_both(_the_requests, firefox_binary, site)
    # the control: stock was told all of it, so an equality with nothing in it cannot pass
    assert all(value in (True, "told") for value in stock.values()), (stock, stock_said)
    assert ours == stock, "ours %r, stock %r\nours said %r" % (ours, stock, ours_said)


def test_a_refused_socket_is_told_as_on_stock_to_a_page_that_only_listens_to_sockets(firefox_binary, site):
    stock, ours = _on_both(_the_refused_socket, firefox_binary, site)
    # the control: stock was told the status of the answer
    assert any(event[0] == "socketerror" and "404" in event[1] for one in stock for event in one["events"]), stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
