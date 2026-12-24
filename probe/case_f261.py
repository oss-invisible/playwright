import asyncio

import pytest

from playwright.async_api import Error


@pytest.mark.parametrize("i", range(200))
async def test_f261(page, server, i):
    done = None

    async def handle(route):
        nonlocal done
        done = asyncio.gather(route.continue_(), page.close())

    await page.route("**/*", handle)
    with pytest.raises(Error):
        await page.goto(server.EMPTY_PAGE)
    await done
