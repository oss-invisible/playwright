"""`request.response()` asked while the server holds the answer waits, as on Playwright's own Firefox, whose outcomes ours are compared
with (the response, a redirect, a request that fails, a page that closes, a page that crashes). The page that closes and the page that crashes are compared from firefox-78 on: an older engine
says the end of the request before the page goes, and `response()` ends as None.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import threading
from http.server import BaseHTTPRequestHandler

import psutil
import pytest

from _content_processes import engine_snapshot
from _servers import LocalServer
import _reference_profile

pytestmark = pytest.mark.e2e


HELD = ("/answered", "/moved", "/dropped", "/closed", "/crashed")


class _Holds(BaseHTTPRequestHandler):
    """Every path of `HELD`, and "/after" of a redirect, is answered when the test releases it. HTTP/1.0: a connection closed with no
    answer is not retried."""

    gates: dict = {}

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path in self.gates:
            self.gates[self.path].wait(60)
        if self.path == "/dropped":
            return
        self.send_response(302 if self.path == "/moved" else 200)
        if self.path == "/moved":
            self.send_header("Location", "/after")
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.fixture
def holds():
    _Holds.gates = {path: threading.Event() for path in HELD + ("/after",)}
    server = LocalServer(("127.0.0.1", 0), _Holds)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        for gate in _Holds.gates.values():
            gate.set()
        server.shutdown()
        server.server_close()


async def _ended(asking):
    try:
        response = await asyncio.wait_for(asking, 30)
    except Exception as failure:  # noqa: BLE001 - the outcome compared is the error's name
        return type(failure).__name__
    return response and response.status


async def _what_response_says(browser, site):
    """For each held request: whether `response()` was still waiting after a later command had been answered, and how it ended."""
    context = await browser.new_context()
    page = await context.new_page()
    await page.goto(site + "/")
    said = {}

    async def requested(path):
        async with page.expect_request("**" + path) as info:
            await page.evaluate("path => { fetch(path).catch(() => {}); }", path)
        return await info.value

    async def ask(request):
        asking = asyncio.ensure_future(request.response())
        await page.evaluate("1")
        return asking

    for path in HELD:
        if path == "/crashed":
            page = await context.new_page()
            await page.goto(site + "/")
        request = await requested(path)
        asking = await ask(request)
        waiting = not asking.done()
        if path == "/closed":
            await page.close()
        elif path == "/crashed":
            # the engine's content processes of kind "tab", below this process: one browser runs at a time
            for pid, (kind, _, _) in engine_snapshot(os.getpid()).items():
                if kind == "tab":
                    psutil.Process(pid).kill()
        elif path == "/moved":
            async with page.expect_request("**/after") as info:
                _Holds.gates[path].set()
            after = await ask(await info.value)
            said["/after"] = [not after.done()]
            _Holds.gates["/after"].set()
            said["/after"].append(await _ended(after))
        else:
            _Holds.gates[path].set()
        said[path] = [waiting, await _ended(asking)]
        if path == "/crashed":  # the words too: a crash and a close are both errors
            said[path].append(str(asking.exception()).splitlines()[0])
    await context.close()
    return said


def test_the_response_asked_before_it_arrives_ends_as_on_stock(firefox_binary, holds, engine_reaches):
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return await _what_response_says(browser, holds)
            finally:
                await browser.close()

    async def on_ours():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            return await _what_response_says(browser, holds)

    stock = asyncio.run(on_stock())
    for gate in _Holds.gates.values():
        gate.clear()
    ours = asyncio.run(on_ours())
    assert [outcome[0] for outcome in stock.values()] == [True] * 6, stock
    assert [stock[path][1] for path in ("/answered", "/moved", "/after", "/dropped")] == [200, 302, 200, None], stock
    assert stock["/crashed"][1] == "Error" and stock["/crashed"][2].endswith("Page crashed"), stock
    if not engine_reaches("firefox-78"):      # the engine before it says requestFailed for what a page that goes was loading
        for path in ("/closed", "/crashed"):
            del ours[path], stock[path]
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
