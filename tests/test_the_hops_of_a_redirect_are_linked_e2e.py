"""`redirected_from` and `redirected_to` link the hops of a redirect as on stock Playwright, navigation and fetch, and the body of a redirect is refused."""
from __future__ import annotations

import asyncio
import http.server
import importlib
import threading

import _reference_profile
import pytest

CHAINS = {"/a": "/b", "/b": "/c", "/fa": "/fb", "/fb": "/fc"}


class _Redirects(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(302 if self.path in CHAINS else 200)
        if self.path in CHAINS:
            self.send_header("Location", CHAINS[self.path])
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


async def _chains(browser, base):
    """What each request of the two chains says of its hops, and which were told finished."""
    context = await browser.new_context()
    page = await context.new_page()
    requests, finished = [], []
    page.on("request", lambda r: requests.append(r))
    page.on("requestfinished", lambda r: finished.append(r.url[len(base):]))
    document = await page.goto(base + "/a")
    async with page.expect_event("requestfinished", lambda r: r.url.endswith("/fc")):
        await page.evaluate("fetch('/fa').then(() => {})")

    def path(request):
        return request and request.url[len(base):]

    said = {path(r): (path(r.redirected_from), path(r.redirected_to))
            for r in requests if path(r) in CHAINS or path(r) in ("/c", "/fc")}
    first = document.request.redirected_from.redirected_from
    said["walk"] = [path(first), path(first.redirected_to.redirected_to), (await first.response()).status]
    with pytest.raises(Exception) as refused:
        await (await first.response()).text()
    said["body"] = "Response body is unavailable for redirect responses" in str(refused.value)
    said["finished"] = [p for p in finished if p in CHAINS or p in ("/c", "/fc")]
    await context.close()
    return said


@pytest.mark.e2e
def test_the_hops_of_a_redirect_are_linked_as_on_stock(firefox_binary):
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Redirects)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return await _chains(browser, base)
            finally:
                await browser.close()

    async def on_ours():
        async with InvisiblePlaywright(seed=4244, binary_path=firefox_binary, headless=True) as browser:
            return await _chains(browser, base)

    try:
        stock = asyncio.run(on_stock())
        ours = asyncio.run(on_ours())
    finally:
        srv.shutdown()
        srv.server_close()
    assert stock["/b"] == ("/a", "/c") and stock["/fb"] == ("/fa", "/fc"), stock
    assert stock["walk"] == ["/a", "/c", 302] and stock["body"], stock
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
