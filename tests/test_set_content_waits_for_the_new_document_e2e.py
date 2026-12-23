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


#: A document that opens itself again before its load, from the `error` of an
#: image: the error event holds the load of the first document until its handler
#: has run. It asks for no other resource: `document.open()` cancels none, so a
#: request of the first document that is never answered holds the load of the
#: second one too, in Firefox as here. `Document.prototype.open`, because the
#: hostile page replaced `document.open`.
REOPENS = (
    "<img src='/gone' onerror=\"window.__reopened_at = document.readyState; Document.prototype.open.call(document); "
    "document.write('<p id=p>written</p><img src=/held>'); document.close();\">")


def _on_a_written_page(firefox_binary, content, check):
    """Open the hostile page, then hand `check` the page, the `set_content`
    arguments it wants and the route that holds `/held`."""
    from invisible_playwright.async_api import InvisiblePlaywright

    async def go():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            page = await (await browser.new_context()).new_page()
            held = asyncio.get_running_loop().create_future()

            async def serve(route):
                if route.request.url.endswith("/held"):
                    held.set_result(route)
                elif route.request.url.endswith("/gone"):
                    await route.fulfill(status=404, body="")
                else:
                    await route.fulfill(content_type="text/html", body=HOSTILE)

            await page.route("http://site.test/**", serve)
            await page.goto("http://site.test/", wait_until="networkidle")
            await check(page, content, held)

    asyncio.run(go())


async def _still_waiting(page, call):
    for _ in range(5):
        await page.evaluate("1")
    assert not call.done(), "the wait answered while the document was still loading"


@pytest.mark.parametrize("state", ["load", "networkidle"])
def test_a_wait_after_commit_is_for_the_written_document(firefox_binary, state):
    async def check(page, content, held):
        await page.set_content(content, wait_until="commit")
        route = await held
        call = asyncio.create_task(page.wait_for_load_state(state))
        await _still_waiting(page, call)
        await route.fulfill(content_type="text/css", body="p {}")
        await call

    _on_a_written_page(firefox_binary, SHEET, check)


@pytest.mark.parametrize("content", [SHEET, REOPENS], ids=["timeout_0", "reopened_before_load"])
def test_it_answers_once_the_document_that_stays_has_loaded(firefox_binary, content):
    async def check(page, content, held):
        call = asyncio.create_task(page.set_content(content, timeout=0 if content == SHEET else None))
        route = await held
        await _still_waiting(page, call)
        await route.fulfill(content_type="text/css", body="p {}")
        await call
        assert await page.text_content("#p") == "written"
        if content == REOPENS:
            assert await page.evaluate("window.__reopened_at") == "interactive"

    _on_a_written_page(firefox_binary, content, check)


def test_the_marker_reaches_no_reader_of_the_console(firefox_binary):
    async def check(page, content, held):
        heard = []
        page.on("console", lambda message: heard.append(message.text))
        await page.set_content(content)
        async with page.expect_console_message() as after:
            await page.evaluate("console.log('after')")
        await after.value
        assert heard == ["after"]
        assert [m.text for m in await page.console_messages()][-1:] == ["after"]
        assert not [m.text for m in await page.console_messages() if m.text.startswith("--set-content--")]

    # With a doctype: without one Firefox itself warns on the console that the
    # written document is in Quirks Mode, under Playwright too.
    _on_a_written_page(firefox_binary, "<!doctype html><p>x</p>", check)
