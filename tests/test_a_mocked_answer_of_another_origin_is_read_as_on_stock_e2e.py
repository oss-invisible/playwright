"""A `route.fulfill()` of a request made from another origin, on our browser and on Playwright's own Firefox, in the same run over the
same local server: what the page reads of the mock, the CORS headers the answer carries, in their order, and the status text of a
mocked status (the client sends none: Playwright's server gives each status its own).

A header written on two lines is told apart by the two engines, not by the clients: ours tells each line where it was written
(`test_a_repeated_response_header_keeps_its_lines_e2e.py`), Playwright's own Firefox folds the lines into one header, which it lists
after the others, and Playwright's server splits it again at its commas. The `vary` case is pinned on each side for that.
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

_CORS = ("access-control-allow-origin", "access-control-allow-credentials", "vary")


class _EmptyPage(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.fixture
def site():
    server = LocalServer(("127.0.0.1", 0), _EmptyPage)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _answering(status):
    async def answer(route):
        await route.fulfill(status=status, body="mocked")

    return answer


async def _what_the_page_reads(browser, site):
    other = site.replace("127.0.0.1", "localhost")
    said = {}
    context = await browser.new_context()
    page = await context.new_page()
    await page.goto(site + "/")

    async def ask(name, address, credentials="include", headers=None):
        async def answer(route):
            await route.fulfill(status=200, body="mocked", content_type="text/plain", headers=headers)

        await page.route(address, answer)
        async with page.expect_response(address) as info:
            read = await page.evaluate(
                "([u, c]) => fetch(u, {credentials: c}).then(r => r.text()).catch(e => e.name)", [address, credentials])
        response = await info.value
        said[name] = [read, [[h["name"].lower(), h["value"]] for h in await response.headers_array() if h["name"].lower() in _CORS]]
        await page.unroute(address)

    await ask("another_origin", other + "/mock")
    await ask("another_origin_with_a_vary", other + "/varied", headers={"vary": "Accept-Encoding"})
    await ask("its_own_allow_origin", other + "/own", credentials="omit", headers={"Access-Control-Allow-Origin": "*"})
    await ask("allow_origin_that_is_not_the_page", other + "/refused",
              headers={"access-control-allow-origin": "http://elsewhere.test"})
    await ask("same_origin", site + "/same")
    said["status_texts"] = []
    for status in (201, 404, 418, 599):
        address = "%s/status/%d" % (site, status)
        await page.route(address, _answering(status))
        said["status_texts"].append(await page.evaluate("u => fetch(u).then(r => [r.status, r.statusText])", address))
        await page.unroute(address)
    await context.close()
    return said


def test_a_mock_of_another_origin_is_read_as_on_stock(firefox_binary, site):
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return await _what_the_page_reads(browser, site)
            finally:
                await browser.close()

    async def on_ours():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            return await _what_the_page_reads(browser, site)

    stock = asyncio.run(on_stock())
    ours = asyncio.run(on_ours())
    # the control: stock read the mock and refused the one that names another page, so two empty answers cannot be equal
    assert stock["another_origin"] == ["mocked", [["access-control-allow-origin", site],
                                                  ["access-control-allow-credentials", "true"], ["vary", "Origin"]]], stock
    assert stock["allow_origin_that_is_not_the_page"][0] == "TypeError" and stock["same_origin"] == ["mocked", []], stock
    assert stock["status_texts"] == [[201, "Created"], [404, "Not Found"], [418, "I'm a teapot"], [599, "Unknown"]], stock
    origin, credentials = ["access-control-allow-origin", site], ["access-control-allow-credentials", "true"]
    accepted, added = ["vary", "Accept-Encoding"], ["vary", "Origin"]
    # ours: the caller's header, then the three Playwright's server adds after it; stock: the two `vary` lines folded and listed last
    assert ours.pop("another_origin_with_a_vary") == ["mocked", [accepted, origin, credentials, added]], ours
    assert stock.pop("another_origin_with_a_vary") == ["mocked", [origin, credentials, accepted, added]], stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
