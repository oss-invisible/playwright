"""F544: the address of a frame of another site reaches the driver while the page that holds it is busy.

A page appends a frame of another site, which the cache already holds, and keeps its thread busy for half a second; the
frame appends one of a third site and does the same. The address the driver gives for each frame is the address the
frame is at, as on a retail Firefox: not ``about:blank`` for ever.

Known-bad input: a driver that loses the navigation of a frame that commits while the page that holds it is busy. The
engine of the 7th candidate of the 80 lost it only on a loaded machine, in 24 to 39 rounds of 800 on Linux and in 4 to 8
of 760 on Windows, more often in the first round of a browser; one browser alone passed 150 rounds. So this test drives
several browsers at once and launches each of them more than once.
"""
from __future__ import annotations

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from invisible_playwright.async_api import InvisiblePlaywright

pytestmark = pytest.mark.e2e

BROWSERS = 4
LAUNCHES = 3
ROUNDS = 20
WAIT_MS = 10_000
ISOLATE_EVERY_SITE = {"fission.webContentIsolationStrategy": 1}
BUSY = "const end = performance.now() + 500; while (performance.now() < end) {}"


def _appending(attribute, value, src):
    return (f"<!doctype html><body><script>const frame = document.createElement('iframe'); frame.{attribute} = '{value}'; "
            f"frame.src = '{src}'; document.body.appendChild(frame); {BUSY}</script>")


@pytest.fixture
def sites():
    servers, routes = [], {}

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, *args):
            pass

        def do_GET(self):
            body = routes.get(self.path, "").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=3600")
            self.end_headers()
            self.wfile.write(body)

    try:
        for address in ("127.0.0.1", "127.0.0.1", "127.0.0.2"):
            server = ThreadingHTTPServer((address, 0), Handler)
            servers.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()
        a, b, c = [f"http://{host}:{server.server_port}"
                   for host, server in zip(("127.0.0.1", "localhost", "127.0.0.2"), servers, strict=True)]
        routes["/warm"] = f"<!doctype html><iframe src='{b}/payment'></iframe>"
        routes["/busy"] = _appending("name", "pay", b + "/payment")
        routes["/payment"] = _appending("id", "widget", c + "/widget")
        routes["/widget"] = "<!doctype html><div>Verify</div>"
        yield {"warm": a + "/warm", "busy": a + "/busy", "frames": [a + "/busy", b + "/payment", c + "/widget"]}
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


async def _address(frame):
    try:
        return await frame.evaluate("location.href")
    except Exception as error:  # noqa: BLE001  the name of the error is what the message needs
        return type(error).__name__


async def _rounds(firefox_binary, sites, expected, browser_number):
    for launch in range(LAUNCHES):
        async with InvisiblePlaywright(seed=42 + browser_number, binary_path=firefox_binary, humanize=False,
                                       headless=True, extra_prefs=ISOLATE_EVERY_SITE) as browser:
            for number in range(ROUNDS):
                context = await browser.new_context()
                warm = await context.new_page()
                await warm.goto(sites["warm"], timeout=30_000)
                await warm.close()
                page = await context.new_page()
                await page.goto(sites["busy"], timeout=30_000)
                # the load of the top waits for its frames; the driver may still be reading what it was told
                for _ in range(WAIT_MS // 100):
                    if sorted(frame.url for frame in page.frames) == expected:
                        break
                    await page.wait_for_timeout(100)
                told = [frame.url for frame in page.frames]
                assert sorted(told) == expected, (
                    f"browser {browser_number} launch {launch} round {number}: the driver says {told}, the frames are at "
                    f"{[await _address(frame) for frame in page.frames]}")
                await context.close()


def test_the_address_of_a_frame_of_another_site_is_told_while_the_page_is_busy(firefox_binary, sites):
    expected = sorted(sites["frames"])

    async def run():
        await asyncio.gather(*(_rounds(firefox_binary, sites, expected, number) for number in range(BROWSERS)))

    asyncio.run(run())
