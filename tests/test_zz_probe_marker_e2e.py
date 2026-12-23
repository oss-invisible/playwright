"""Probe, not for merge: does console.debug of the caller's world reach the client."""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.e2e

PAGES = {
    "clean": "<!doctype html><p>x</p>",
    "hostile": "<!doctype html><script>window.__calls = [];"
               "console.debug = () => window.__calls.push('console.debug');"
               "document.open = () => window.__calls.push('document.open');</script>",
}
SEEN = ("() => { console.debug('probe-marker'); return [window.__calls || null, "
        "String(console.debug), String(document.open)] }")


@pytest.mark.parametrize("page_kind", ["clean", "hostile"])
def test_probe_marker(firefox_binary, page_kind):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def go():
        out = {}
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            page = await (await browser.new_context()).new_page()

            async def serve(route):
                await route.fulfill(content_type="text/html", body=PAGES[page_kind])

            await page.route("http://site.test/**", serve)
            await page.goto("http://site.test/")
            heard = []
            page.on("console", lambda message: heard.append(message.text))
            out["caller"] = await page.evaluate(SEEN)
            for _ in range(5):
                await page.evaluate("1")
            out["heard"] = list(heard)
            try:
                await page.set_content("<p id=p>written</p>", timeout=15000)
                out["set_content"] = "ok " + str(await page.text_content("#p", timeout=5000))
            except Exception as error:
                out["set_content"] = str(error)[:300]
            out["calls_after"] = await page.evaluate("window.__calls || null")
        return out

    out = asyncio.run(go())
    pytest.fail("PROBE %s %r" % (page_kind, out))
