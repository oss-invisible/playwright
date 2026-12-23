"""Probe, not for merge: what Playwright's own Firefox does with the two red cells of F229."""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.e2e

PAGE = "<!doctype html><p>first</p>"
ON_ERROR = ("onerror=\"window.__reopened_at = document.readyState; Document.prototype.open.call(document); "
            "document.write('<p id=p>written</p><img src=/held>'); document.close();\"")
CASES = {
    "with_first": "<img src='/first'><img src='/gone' " + ON_ERROR + ">",
    "without_first": "<img src='/gone' " + ON_ERROR + ">",
}


def _run(body):
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            browser = await p.firefox.launch()
            try:
                page = await browser.new_page()
                held = asyncio.get_running_loop().create_future()
                open_requests = []

                async def serve(route):
                    url = route.request.url
                    if url.endswith("/held"):
                        held.set_result(route)
                    elif url.endswith("/gone"):
                        await route.fulfill(status=404, body="")
                    elif not url.endswith("/first"):
                        await route.fulfill(content_type="text/html", body=PAGE)

                await page.route("http://site.test/**", serve)
                page.on("request", lambda r: open_requests.append(r.url))
                page.on("requestfinished", lambda r: open_requests.remove(r.url))
                page.on("requestfailed", lambda r: open_requests.remove(r.url))
                await page.goto("http://site.test/", wait_until="networkidle")
                return await body(page, held, open_requests)
            finally:
                await browser.close()

    return asyncio.run(go())


@pytest.mark.parametrize("case", list(CASES))
def test_probe_stock_reopened(case):
    async def body(page, held, open_requests):
        out = {"version": page.context.browser.version}
        call = asyncio.create_task(page.set_content(CASES[case], timeout=15000))
        route = await asyncio.wait_for(held, 15)
        for _ in range(5):
            await page.evaluate("1")
        out["done_while_held"] = call.done()
        await route.fulfill(content_type="text/css", body="p {}")
        try:
            await call
            out["set_content"] = "ok"
        except Exception as error:
            out["set_content"] = str(error)[:300]
        out["reopened_at"] = await page.evaluate("window.__reopened_at")
        out["open_requests"] = list(open_requests)
        return out

    pytest.fail("PROBE %s %r" % (case, _run(body)))


@pytest.mark.parametrize("content", ["<p>x</p>", "<!doctype html><p>x</p>"], ids=["no_doctype", "doctype"])
def test_probe_stock_console(content):
    async def body(page, held, open_requests):
        heard = []
        page.on("console", lambda m: heard.append((m.type, m.text)))
        await page.set_content(content)
        async with page.expect_console_message(lambda m: m.text == "after"):
            await page.evaluate("console.log('after')")
        return heard

    pytest.fail("PROBE console %r %r" % (content, _run(body)))
