"""Every action finishes with many browsers, many pages and many threads at once (tests/_load.py): a process with one browser per thread, one client with many browsers on one
loop.

What is stuck says so by itself: the test ends when every thread has ended, and the watchdog of the suite dumps the stacks of the ones that have not.
"""
from __future__ import annotations

import asyncio
import threading

import pytest

import _load

pytestmark = pytest.mark.e2e

BROWSERS = 6
CYCLES = 5


def test_browsers_of_many_threads_finish_every_action(firefox_binary):
    errors = []

    def one(base):
        def use(launch):
            with launch() as browser:
                for _ in range(CYCLES):
                    _load.context_cycle(browser, base)

        try:
            _load.on_side("ours", firefox_binary, use)
        except BaseException as error:
            errors.append(error)

    with _load.Site() as base:
        threads = [threading.Thread(target=one, args=(base,)) for _ in range(BROWSERS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert errors == []


def test_browsers_of_one_loop_finish_every_action(firefox_binary):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def cycle(browser, base):
        context = await browser.new_context()
        await context.route("**/again*", lambda route: route.continue_())
        page = await context.new_page()
        await page.goto(base + "/")
        await page.goto(base + "/again")
        await page.wait_for_selector("body[data-data]")
        async with page.expect_popup() as popup:
            await page.focus("#open")
            await page.keyboard.press("Enter")
        await (await popup.value).close()
        async with page.expect_download() as download:
            await page.click("#dl")
        await (await download.value).path()
        await context.close()

    async def one(base):
        async with InvisiblePlaywright(seed=20260723, binary_path=firefox_binary, headless=True) as browser:
            await asyncio.gather(*(cycle(browser, base) for _ in range(CYCLES)))

    async def many(base):
        await asyncio.gather(*(one(base) for _ in range(BROWSERS)))

    with _load.Site() as base:
        asyncio.run(many(base))
