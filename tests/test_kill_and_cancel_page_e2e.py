"""A browser ended while a context or a page is being made, a navigation is under way or a download is running gives
whoever waits Playwright's own error and leaves nothing behind (`_lifebench.py` says what "nothing" is)."""
from __future__ import annotations

import asyncio

import pytest

from _lifebench import NET_S, Bench, content_of, engine_of, serving

pytestmark = pytest.mark.e2e


@pytest.fixture
def bench(firefox_binary, monkeypatch, tmp_path):
    return Bench(firefox_binary, monkeypatch, tmp_path)


async def _end(how, session, browser):
    if how == "close":
        await browser.close()
    else:
        engine_of(session).kill()


async def _ends_as_playwright(task, may_succeed=False):
    from invisible_playwright.async_api import Error

    done, _ = await asyncio.wait({task}, timeout=NET_S)
    assert done, "the waiter never heard that the browser was gone"
    error = task.exception()
    if error is None:
        assert may_succeed, "the call returned %r from a browser that was gone" % (task.result(),)
    else:
        assert isinstance(error, Error), repr(error)


@pytest.mark.parametrize("ended", ["close", "kill"])
@pytest.mark.parametrize("made", ["new_context", "new_page"])
def test_a_context_or_page_being_made_when_the_browser_ends_leaves_nothing(bench, made, ended):
    async def body():
        session = bench.launch()
        async with session as browser:
            making = asyncio.create_task(getattr(browser, made)())
            await asyncio.sleep(0)  # the request has left
            await _end(ended, session, browser)
            # The answer may have come before the end: then the call succeeded, as it does with Playwright.
            await _ends_as_playwright(making, may_succeed=True)

    bench.cell(body)


@pytest.mark.parametrize("ended", ["kill", "cancel"])
def test_a_navigation_under_way_when_it_is_ended_leaves_nothing(bench, ended):
    async def body():
        session = bench.launch()
        async with serving() as site, session as browser:
            page = await browser.new_page()
            going = asyncio.create_task(page.goto(site.url + "/hang", timeout=0))
            await site.asked("/hang")
            if ended == "kill":
                engine_of(session).kill()
                await _ends_as_playwright(going)
            else:
                going.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await going
                other = await browser.new_page()
                assert await other.evaluate("() => 2") == 2

    bench.cell(body)


def test_a_call_waiting_on_a_page_whose_process_is_killed_raises_and_the_browser_goes_on(bench):
    async def body():
        session = bench.launch()
        async with serving() as site, session as browser:
            page = await browser.new_page()
            await page.goto(site.url)
            waiting = asyncio.create_task(page.evaluate("() => { window.started = true; return new Promise(() => {}); }"))
            await page.wait_for_function("() => window.started")
            for process in content_of(session):
                process.kill()
            await _ends_as_playwright(waiting)
            other = await browser.new_page()
            await other.goto(site.url)

    bench.cell(body)


@pytest.mark.parametrize("ended", ["close", "kill"])
def test_a_download_under_way_when_the_browser_ends_leaves_nothing(bench, ended):
    async def body():
        session = bench.launch()
        async with serving() as site, session as browser:
            page = await browser.new_page()
            await page.goto(site.url)
            async with page.expect_download() as started:
                await page.click("#get")
            download = await started.value
            waiting = asyncio.create_task(download.path())
            await asyncio.sleep(0)
            await _end(ended, session, browser)
            await _ends_as_playwright(waiting)

    bench.cell(body)


def test_a_browser_whose_engine_dies_says_it_is_disconnected(bench):
    async def body():
        session = bench.launch()
        async with session as browser:
            gone = asyncio.get_running_loop().create_future()
            browser.on("disconnected", lambda *_: gone.done() or gone.set_result(None))
            await browser.new_page()
            engine_of(session).kill()
            done, _ = await asyncio.wait({gone}, timeout=NET_S)
            assert done, "the engine died and the browser never said it was disconnected"
            assert not browser.is_connected()

    bench.cell(body)
