"""Probe: two tests of the upstream suite (tests/async/test_page.py at
official_suite/SHA), with the same steps and assertions, served over localhost.
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import re
import threading

import pytest

pytestmark = pytest.mark.e2e

PAGES = {
    "/empty.html": b"",
    "/input/textarea.html": b"<textarea></textarea>",
}


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path)
        self.send_response(404 if body is None else 200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *args):
        pass


@pytest.fixture
def prefix():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://localhost:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _run(firefox_binary, body):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def go():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            for _ in range(10):
                context = await browser.new_context()
                await body(await context.new_page())
                await context.close()

    asyncio.run(go())


def test_frame_press_should_work(firefox_binary, prefix):
    async def body(page):
        await page.set_content(f'<iframe name=inner src="{prefix}/input/textarea.html"></iframe>')
        frame = page.frame("inner")
        assert frame
        await frame.press("textarea", "a")
        assert await frame.evaluate("document.querySelector('textarea').value") == "a"

    _run(firefox_binary, body)


def test_frame_should_respect_url(firefox_binary, prefix):
    async def body(page):
        url = f"{prefix}/empty.html"
        await page.set_content(f'<iframe src="{url}"></iframe>')
        assert page.frame(url=re.compile(r"bogus")) is None
        frame = page.frame(url=re.compile(r"empty"))
        assert frame
        assert frame.url == url

    _run(firefox_binary, body)
