"""The ways a session or a served browser is shut down, one after the other: nothing is left (`_lifebench.py`)."""
from __future__ import annotations

import asyncio
import importlib
import threading

import pytest

from _lifebench import NET_S, Bench, engine_of, serving

pytestmark = pytest.mark.e2e


@pytest.fixture
def bench(firefox_binary, monkeypatch, tmp_path):
    return Bench(firefox_binary, monkeypatch, tmp_path)


def test_a_close_after_the_engine_was_killed_returns(bench):
    async def body():
        session = bench.launch()
        async with session as browser:
            await browser.new_page()
            engine_of(session).kill()
            await asyncio.wait_for(browser.close(), NET_S)

    bench.cell(body)


def test_an_exception_of_the_caller_leaves_the_session_as_itself(bench):
    class Left(Exception):
        pass

    async def body():
        with pytest.raises(Left):
            async with bench.launch() as browser:
                await browser.new_page()
                raise Left()

    bench.cell(body)


def test_browsers_with_downloads_closed_together_all_leave_nothing(bench):
    async def body():
        async with serving() as site:
            async def use(seed, ready, go):
                async with bench.launch(seed=seed) as browser:
                    page = await browser.new_page()
                    await page.goto(site.url)
                    async with page.expect_download() as started:
                        await page.click("#get")
                    await started.value
                    ready.set()
                    await go.wait()

            go = asyncio.Event()
            ready = [asyncio.Event() for _ in range(3)]
            users = [asyncio.create_task(use(7801 + i, ready[i], go)) for i in range(3)]
            for index, event in enumerate(ready):
                waiting = asyncio.create_task(event.wait())
                await asyncio.wait({waiting, users[index]}, return_when=asyncio.FIRST_COMPLETED)
                if users[index].done():
                    waiting.cancel()
                    users[index].result()
            go.set()
            await asyncio.wait_for(asyncio.gather(*users), NET_S * 3)

    bench.cell(body)


def test_a_client_of_a_served_browser_that_leaves_while_a_context_is_made_leaves_no_context(bench, firefox_binary,
                                                                                        monkeypatch):
    from invisible_playwright._juggler import remote

    async_playwright = importlib.import_module("playwright.async_api").async_playwright  # the stock client, on purpose
    entered, gone, finished = threading.Event(), threading.Event(), threading.Event()
    make = remote.SharedBrowserDispatcher.op_new_context

    def held(dispatcher, params):
        """The server has the request: it makes the context only after the client that sent it has left."""
        if entered.is_set():
            return make(dispatcher, params)
        entered.set()
        try:
            assert gone.wait(NET_S), "the client never left"
            return make(dispatcher, params)
        finally:
            finished.set()

    def open_contexts(server):
        return [obj for obj in list(server._endpoint.server._objects.values())
                if obj.TYPE == "BrowserContext" and not obj.disposed]

    async def body():
        server = await asyncio.to_thread(remote.launch_server, headless=True, binary_path=firefox_binary, seed=7801,
                                         locale="en-US", timezone="Europe/Rome")
        try:
            before = len(open_contexts(server))
            monkeypatch.setattr(remote.SharedBrowserDispatcher, "op_new_context", held)
            async with async_playwright() as playwright:
                browser = await playwright.firefox.connect(server.ws_endpoint)
                making = asyncio.create_task(browser.new_context())
                assert await asyncio.to_thread(entered.wait, NET_S), "the server never got new_context"
                await browser.close()
                gone.set()
                await asyncio.wait({making}, timeout=NET_S)
                assert making.done(), "new_context never answered the client that left"
                making.exception()
                assert await asyncio.to_thread(finished.wait, NET_S), "the server never finished the context"
            assert len(open_contexts(server)) == before, open_contexts(server)
        finally:
            gone.set()
            await asyncio.to_thread(server.close)

    bench.cell(body)
