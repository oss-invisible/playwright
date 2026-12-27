"""`goto(referer=...)`, and an address typed with no scheme, on our browser and on Playwright's own Firefox, in the same run over the same
local server: the `Referer` the server receives, `document.referrer`, the address the page ends on, and what a referer that is not an
address raises.
"""
from __future__ import annotations

import asyncio
import importlib
import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _servers import LocalServer
import _reference_profile

pytestmark = pytest.mark.e2e


class _Records(BaseHTTPRequestHandler):
    """Every path keeps the `Referer` it was asked with; `/with-frame` holds a frame of another site (the same server under its other name)."""

    received: dict = {}

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.received[self.path] = self.headers.get("Referer")
        body = b""
        if self.path == "/with-frame":
            body = b'<iframe src="http://localhost:%d/frame"></iframe>' % self.server.server_address[1]
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def site():
    server = LocalServer(("127.0.0.1", 0), _Records)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


async def _what_goto_does(browser, site):
    _Records.received.clear()
    port = site.rsplit(":", 1)[1]
    said = {}
    context = await browser.new_context()
    page = await context.new_page()

    async def visit(name, path, where=page, **goto):
        await where.goto(site + path, **goto)
        said[name] = [_Records.received.get(path), await where.evaluate("document.referrer"), where.url]

    await visit("same_site", "/same", referer=site + "/from?a=1")
    await visit("another_site", "/other", referer="http://elsewhere.test/a?b=1")
    await visit("empty", "/empty", referer="")
    await page.goto(site + "/with-frame")
    await visit("frame", "/framed", where=page.frames[1], referer="http://elsewhere.test/f")
    try:
        await page.goto(site + "/bad", referer="not a url")
    except Exception as failure:  # noqa: BLE001 - what is compared is what the message names
        said["invalid"] = ['Invalid referer: "not a url"' in str(failure), "/bad" in _Records.received]
    for name, typed in (("typed_address", "127.0.0.1:%s/typed" % port), ("typed_name", "localhost:%s/typed-name" % port)):
        await page.goto(typed)
        said[name] = page.url
    await context.close()

    headed = await browser.new_context(extra_http_headers={"referer": "http://header.test/h"})
    page = await headed.new_page()
    await visit("header_and_goto", "/both", where=page, referer="http://goto.test/g")
    await headed.close()

    based = await browser.new_context(base_url=site + "/base/")
    page = await based.new_page()
    for name, typed in (("based_address", "127.0.0.1:%s/x" % port), ("based_name", "localhost:%s/y" % port)):
        await page.goto(typed)
        said[name] = page.url
    await based.close()
    return said


def test_a_goto_referer_and_a_typed_address_end_as_on_stock(firefox_binary, site):
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return await _what_goto_does(browser, site)
            finally:
                await browser.close()

    async def on_ours():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            return await _what_goto_does(browser, site)

    stock = asyncio.run(on_stock())
    ours = asyncio.run(on_ours())
    port = site.rsplit(":", 1)[1]
    # the control: stock did what the steps ask, so an equality of two nothings cannot pass
    assert stock["same_site"][0] == site + "/from?a=1" and stock["empty"][0] is None, stock
    assert stock["invalid"] == [True, False], stock
    assert stock["typed_address"] == site + "/typed" and stock["typed_name"] == "http://localhost:%s/typed-name" % port, stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
