"""A frame born blank says `framenavigated` once, with `about:blank` for address, on our browser as on stock Firefox.

A frame with no `src` or with `src="about:blank"` never loads anything: its first document is the one it keeps. Stock tells its address to
the client once. Five navigations, each on a new page of one context: two such frames in the markup of the page, then one the page appends.
What `goto` answered, the addresses of the frames the client has, and the address of every `framenavigated` of a frame below the top.

Known-bad inputs: a driver that says the address of the blank document when the frame is known and again when it commits -> two events for
one frame; a driver that says it at neither moment -> no event, and the address of the frame stays empty.
"""
from __future__ import annotations

import asyncio
import importlib
import threading
from http.server import BaseHTTPRequestHandler

import _reference_profile
import pytest
from _servers import LocalServer

pytestmark = pytest.mark.e2e

VISITS = 5
WAIT = 30_000
APPEND = """() => new Promise(done => {
    const frame = document.createElement("iframe");
    frame.onload = () => done(true);
    document.body.appendChild(frame);
})"""


class _Pages(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b'<!doctype html><title>top</title><iframe></iframe><iframe src="about:blank"></iframe><p>end'
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def site():
    server = LocalServer(("127.0.0.1", 0), _Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


async def _five_visits(browser, site):
    said = []
    context = await browser.new_context()
    for n in range(VISITS):
        page = await context.new_page()
        navigated = []
        page.on("framenavigated", lambda frame, seen=navigated: seen.append(frame.url) if frame.parent_frame else None)
        response = await page.goto(f"{site}/top?n={n}", wait_until="load", timeout=WAIT)
        await page.evaluate("1")
        in_markup = [response.status, [frame.url for frame in page.frames[1:]], list(navigated)]
        navigated.clear()
        await page.evaluate(APPEND)
        # a round through the page of the frame: what its process had to say about it is told by then
        await page.frames[-1].evaluate("1")
        await page.evaluate("1")
        said.append([*in_markup, [frame.url for frame in page.frames[1:]], list(navigated)])
        await page.close()
    await context.close()
    return said


def test_a_blank_frame_says_its_address_once_as_on_stock(firefox_binary, site):
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return await _five_visits(browser, site)
            finally:
                await browser.close()

    async def on_ours():
        async with InvisiblePlaywright(seed=4265, binary_path=firefox_binary, headless=True) as browser:
            return await _five_visits(browser, site)

    stock = asyncio.run(on_stock())
    ours = asyncio.run(on_ours())
    # the control: stock told each blank frame once, so an equality of two silences cannot pass
    blank = "about:blank"
    assert stock == [[200, [blank] * 2, [blank] * 2, [blank] * 3, [blank]]] * VISITS, stock
    assert ours == stock, f"ours {ours}, stock {stock}"
