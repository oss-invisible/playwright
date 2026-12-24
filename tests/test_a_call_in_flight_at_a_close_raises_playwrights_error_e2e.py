"""A call still waiting for its answer when its page or its browser is closed raises Playwright's own closed-target error.

The engine answers such a call with its own words ("cannot find session"), and a client that catches `TargetClosedError`, or
reads its message, must not see them.

`request.response()` is such a call while the server holds the answer: it waits, as on Playwright's own Firefox, whose outcomes ours are
compared with (the response, a redirect, a request that fails, a page that closes, a page that crashes).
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

pytestmark = pytest.mark.e2e

CLOSED = "Target page, context or browser has been closed"


@pytest.mark.parametrize("closed", ["page", "browser"])
def test_the_call_in_flight_raises_the_closed_target_error(firefox_binary, closed):
    from invisible_playwright.async_api import InvisiblePlaywright

    from invisible_playwright.async_api import Error

    async def go():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            page = await (await browser.new_context()).new_page()
            waiting = asyncio.create_task(
                page.evaluate("() => { window.started = true; return new Promise(() => {}); }"))
            # The page says the call has reached it: closing then closes on a call that is in flight.
            await page.wait_for_function("() => window.started")
            await (page if closed == "page" else browser).close()
            with pytest.raises(Error) as raised:
                await waiting
            assert type(raised.value).__name__ == "TargetClosedError", raised.value.message
            assert CLOSED in raised.value.message

    asyncio.run(go())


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


def test_the_response_asked_before_it_arrives_ends_as_on_stock(firefox_binary, holds):
    from invisible_playwright.async_api import InvisiblePlaywright

    stock_playwright = importlib.import_module("playwright.async_api").async_playwright

    async def on_stock():
        async with stock_playwright() as p:
            browser = await p.firefox.launch()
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
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
