"""A browser ended while it closes, while a call waits on it, or by an exception that leaves its `with` block leaves
nothing behind (`_lifebench.py` says what "nothing" is) and gives whoever was waiting Playwright's own error."""
from __future__ import annotations

import asyncio

import pytest

from _lifebench import Bench, engine_of

pytestmark = pytest.mark.e2e

_WAITS_FOREVER = "() => { window.started = true; return new Promise(() => {}); }"


@pytest.fixture
def bench(firefox_binary, monkeypatch, tmp_path):
    return Bench(firefox_binary, monkeypatch, tmp_path)


def test_two_closes_at_once_both_return(bench):
    async def body():
        async with bench.launch() as browser:
            await browser.new_page()
            await asyncio.gather(browser.close(), browser.close())

    bench.cell(body)


@pytest.mark.parametrize("ended", ["close", "kill"])
def test_a_call_in_flight_when_the_browser_ends_raises_the_closed_target_error(bench, ended):
    from invisible_playwright.async_api import Error

    async def body():
        session = bench.launch()
        async with session as browser:
            page = await browser.new_page()
            waiting = asyncio.create_task(page.evaluate(_WAITS_FOREVER))
            await page.wait_for_function("() => window.started")
            if ended == "close":
                await browser.close()
            else:
                engine_of(session).kill()
            with pytest.raises(Error) as raised:
                await waiting
            assert type(raised.value).__name__ == "TargetClosedError", raised.value.message

    bench.cell(body)


def test_a_task_cancelled_while_it_closes_is_cancelled_and_leaves_nothing(bench):
    async def body():
        closing = asyncio.get_running_loop().create_future()

        async def use():
            async with bench.launch() as browser:
                await browser.new_page()
                browser.on("disconnected", lambda *_: closing.done() or closing.set_result(None))

        task = asyncio.create_task(use())
        await asyncio.wait({closing, task}, return_when=asyncio.FIRST_COMPLETED)
        assert closing.done(), "the session ended without the browser saying it was disconnected: %r" % (task,)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    bench.cell(body)


def test_an_exception_inside_expect_popup_leaves_the_with_block_as_itself(bench):
    class Left(Exception):
        pass

    async def body():
        with pytest.raises(Left):
            async with bench.launch() as browser:
                page = await browser.new_page()
                async with page.expect_popup():
                    raise Left()

    bench.cell(body)
