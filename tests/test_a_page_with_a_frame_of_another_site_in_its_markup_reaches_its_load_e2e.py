"""A page with a frame of another site written in its markup reaches its `load`, every time, on our browser as on stock Firefox.

The `load` of the top waits for the frame of the other site, which another process holds: `goto` ends only when that load has been told.
Ten navigations, each on a new page of one context, on the same local server: what `goto` answered, the addresses and the `readyState` of the
frames the client has once it returned, and which frames said `framenavigated`.

Known-bad input: a driver that does not say the load of the root of a frame of another site -> `goto` times out.
"""
from __future__ import annotations

import asyncio
import importlib
import threading
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

import _reference_profile
import pytest
from _servers import LocalServer

pytestmark = pytest.mark.e2e

VISITS = 10
WAIT = 30_000


class _Pages(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/top"):
            port = self.server.server_address[1]
            body = f'<!doctype html><title>top</title><iframe src="http://localhost:{port}/below"></iframe><p>end'.encode()
        else:
            body = b"<!doctype html><title>below</title><p>below"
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


def _path(url):
    return urlsplit(url).path


async def _ten_visits(browser, site):
    said = []
    context = await browser.new_context()
    for n in range(VISITS):
        page = await context.new_page()
        navigated = set()
        page.on("framenavigated", lambda frame, seen=navigated: seen.add(_path(frame.url)))
        response = await page.goto(f"{site}/top?n={n}", wait_until="load", timeout=WAIT)
        said.append([response.status, [_path(frame.url) for frame in page.frames],
                     [await frame.evaluate("document.readyState") for frame in page.frames], sorted(navigated)])
        await page.close()
    await context.close()
    return said


def test_a_page_with_a_frame_of_another_site_in_its_markup_reaches_its_load_as_on_stock(firefox_binary, site):
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return await _ten_visits(browser, site)
            finally:
                await browser.close()

    async def on_ours():
        async with InvisiblePlaywright(seed=4265, binary_path=firefox_binary, headless=True) as browser:
            return await _ten_visits(browser, site)

    stock = asyncio.run(on_stock())
    ours = asyncio.run(on_ours())
    # the control: stock loaded both documents every time, so an equality of two failures cannot pass
    assert stock == [[200, ["/top", "/below"], ["complete", "complete"], ["/below", "/top"]]] * VISITS, stock
    assert ours == stock, f"ours {ours}, stock {stock}"
