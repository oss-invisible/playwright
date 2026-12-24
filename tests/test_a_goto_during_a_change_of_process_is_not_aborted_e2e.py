"""A goto issued while the navigation before it is moving the page to another process is not aborted.

A page of 127.0.0.1 does `location.replace` to localhost, another site: once the response of localhost has arrived the
parent moves the page to the process of that site. A goto issued within those milliseconds reached the browsing context
being replaced and ended with NS_BINDING_ABORTED "Process Switch Abort: replaced browsing context": 33 gotos of 33.
The engine waits for the move to end before it starts the load (`SwitchGate`, juggler/TargetRegistry.js).

What the server reads is checked too: one request for each address, as for a user who types an address a moment after
the page moved.
"""
from __future__ import annotations

import asyncio
import collections
import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _servers import LocalServer

pytestmark = pytest.mark.e2e

#: Milliseconds between the response of the other site and the goto. The abort was seen from 0 to 10.
DELAYS_MS = (0, 1, 2, 5, 10)
ROUNDS = 5


@pytest.fixture
def sites():
    requests = collections.Counter()

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != "/favicon.ico":
                requests["%s %s" % (self.headers.get("Host", "").split(":")[0], self.path)] += 1
            body = ("<!doctype html><title>%s</title><p>%s" % (self.path, self.path)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    server = LocalServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    yield {"at": lambda host, path: "http://%s:%d%s" % (host, port, path), "requests": requests}
    server.shutdown()
    server.server_close()
    thread.join()


def test_a_goto_right_after_a_cross_site_replace_is_not_aborted(firefox_binary, sites):
    from invisible_playwright.async_api import InvisiblePlaywright

    at, failures, expected = sites["at"], [], collections.Counter()

    async def go():
        async with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=True) as browser:
            page = await browser.new_page()
            for round_ in range(ROUNDS):
                for delay in DELAYS_MS:
                    key = "?n=%d-%d" % (round_, delay)
                    await page.goto(at("127.0.0.1", "/start" + key))
                    moved = at("localhost", "/moved" + key)
                    async with page.expect_response(moved):
                        await page.evaluate("url => { setTimeout(() => location.replace(url), 0); }", moved)
                    await asyncio.sleep(delay / 1000)
                    try:
                        response = await page.goto(at("127.0.0.1", "/next" + key))
                    except Exception as error:  # every round is told, not the first one only
                        failures.append("%d ms: %s" % (delay, str(error).splitlines()[0]))
                        response = None
                    if response is not None:
                        assert response.url == page.url == at("127.0.0.1", "/next" + key)
                    expected.update(("127.0.0.1 /start" + key, "localhost /moved" + key, "127.0.0.1 /next" + key))

    asyncio.run(go())
    assert failures == []
    assert sites["requests"] == expected
