"""`set_content` returns when the document it wrote has reached `wait_until`.

The route holds what that document loads, so a call that answers before the
release has not waited for it. The page under the content replaces
`addEventListener`, `console.debug` and `document.open`: the wait uses none of
the page's, and none of them is called.
"""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.e2e

HOSTILE = """<!doctype html><script>
window.__calls = [];
EventTarget.prototype.addEventListener = () => window.__calls.push('addEventListener');
window.addEventListener = () => window.__calls.push('window.addEventListener');
console.debug = () => window.__calls.push('console.debug');
document.open = () => window.__calls.push('document.open');
</script>"""

SHEET = '<link rel="stylesheet" href="/held"><p id="p">written</p>'
DEFERRED = '<script defer src="/held"></script><p id="p">written</p>'


@pytest.mark.parametrize("wait_until, content, kind, body", [
    ("load", SHEET, "text/css", "p { color: rgb(1, 2, 3) }"),
    ("domcontentloaded", DEFERRED, "text/javascript", "window.__ran = true"),
    ("networkidle", SHEET, "text/css", "p { color: rgb(1, 2, 3) }"),
])
def test_it_waits_for_what_the_written_document_loads(firefox_binary, wait_until, content, kind, body):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def go():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            page = await (await browser.new_context()).new_page()
            held = asyncio.get_running_loop().create_future()

            async def serve(route):
                if route.request.url.endswith("/held"):
                    held.set_result(route)
                else:
                    await route.fulfill(content_type="text/html", body=HOSTILE)

            await page.route("http://site.test/**", serve)
            await page.goto("http://site.test/", wait_until="networkidle")
            call = asyncio.create_task(page.set_content(content, wait_until=wait_until))
            route = await held
            # Round trips on the same connection: an answer that did not wait for
            # the held response is already here when they return.
            for _ in range(5):
                await page.evaluate("1")
            assert not call.done(), "set_content answered while the document was still loading"
            await route.fulfill(content_type=kind, body=body)
            await call
            assert await page.evaluate("window.__calls") == []
            assert await page.text_content("#p") == "written"

    asyncio.run(go())
