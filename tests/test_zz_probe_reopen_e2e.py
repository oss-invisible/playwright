"""Probe (study only): a document that opens itself again before its load, on stock Playwright and on ours."""
import asyncio

import pytest

pytestmark = pytest.mark.e2e

PAGE = "<!doctype html><link rel=icon href=data:,>"
#: As the test, with the load and the state of the written document kept by the document itself.
REOPENS = (
    "<img src='/first'><img src='/gone' onerror=\"Document.prototype.open.call(document); "
    "document.write('<p id=p>written</p><script>window.onload=function(){window.__loaded=1}</scr'+'ipt>"
    "<img src=/held>'); document.close();\">")
STATE = """() => [document.readyState, window.__loaded || 0, document.body && document.body.innerText,
  [...document.images].map(i => [i.getAttribute('src'), i.complete])]"""


async def _go(browser, first_answered):
    page = await (await browser.new_context()).new_page()
    asked = []

    async def serve(route):
        url = route.request.url
        asked.append(url.rsplit("/", 1)[1])
        if url.endswith("/first") and not first_answered:
            return
        if url.endswith("/gone") or url.endswith("/first") or url.endswith("/held"):
            await route.fulfill(status=404, body="")
        else:
            await route.fulfill(content_type="text/html", body=PAGE)

    await page.route("http://site.test/**", serve)
    await page.goto("http://site.test/", wait_until="networkidle")
    try:
        await page.set_content(REOPENS, timeout=15000)
        told = "ok"
    except Exception as error:
        told = str(error).splitlines()[0]
    return [told, await page.evaluate(STATE), asked]


@pytest.mark.parametrize("first_answered", [False, True], ids=["first_held", "first_answered"])
def test_probe_reopen(firefox_binary, first_answered):
    from playwright.async_api import async_playwright

    from invisible_playwright.async_api import InvisiblePlaywright

    async def go():
        async with async_playwright() as p:
            browser = await p.firefox.launch()
            stock = await _go(browser, first_answered)
            await browser.close()
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            ours = await _go(browser, first_answered)
        pytest.fail("PROBE ours %r stock %r" % (ours, stock))

    asyncio.run(go())
