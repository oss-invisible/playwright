"""A call still waiting for its answer when its page or its browser is closed raises Playwright's own closed-target error.

The engine answers such a call with its own words ("cannot find session"), and a client that catches `TargetClosedError`, or
reads its message, must not see them.
"""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.e2e

CLOSED = "Target page, context or browser has been closed"


@pytest.mark.parametrize("closed", ["page", "browser"])
def test_the_call_in_flight_raises_the_closed_target_error(firefox_binary, closed):
    from invisible_playwright.async_api import InvisiblePlaywright

    from invisible_playwright.async_api import Error

    async def go():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            page = await (await browser.new_context()).new_page()
            waiting = asyncio.create_task(
                page.evaluate("() => { window.started = true; return new Promise(() => {}); }"))
            # The page says the call has reached it: closing then closes on a call that is in flight.
            await page.wait_for_function("() => window.started")
            await (page if closed == "page" else browser).close()
            with pytest.raises(Error) as raised:
                await waiting
            assert type(raised.value).__name__ == "TargetClosedError", raised.value.message
            assert CLOSED in raised.value.message

    asyncio.run(go())
