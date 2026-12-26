"""Every action finishes with many browsers, many pages and many threads at once (tests/_load.py): a process with one browser per thread, one client with many browsers on one
loop.

What is stuck says so by itself: the test ends when every thread has ended, and the watchdog of the suite dumps the stacks of the ones that have not. On the one loop,
where 30 pages act at once, each action has a guard of its own (``_load.ACTION_GUARD_S``) and nine in ten of each kind finish within the time a person waits
(``_load.judge_times``).
"""
from __future__ import annotations

import asyncio
import threading
import time
from collections import Counter

import pytest

import _load
from _popup_geometry import in_a_thread_of_its_own
from _slow_machine import slow_machine
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

BROWSERS = 6
CYCLES = 5
CLIENTS = 8


def _contexts(held):
    return sum(count for name, count in held.items() if name == "BrowserContextDispatcher")


def _until(done):
    """Waits for ``done``; the bench's guard ends a wait nothing will ever satisfy, and the assertion after it says what is left."""
    deadline = time.monotonic() + _load.REAPER_S
    while not done() and time.monotonic() < deadline:
        time.sleep(0.05)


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

    durations = {kind: [] for kind in _load.ACTIONS}
    errors = []

    async def cycle(browser, base):
        context = await browser.new_context()
        context.set_default_timeout(_load.ACTION_GUARD_S * 1000)
        await context.route("**/again*", lambda route: route.continue_())
        page = await context.new_page()
        with _load.timed(durations, "first goto"):
            await page.goto(base + "/")
        with _load.timed(durations, "second goto"):
            await page.goto(base + "/again")
        with _load.timed(durations, "selector"):
            await page.wait_for_selector("body[data-data]")
        with _load.timed(durations, "download"):
            async with page.expect_download() as download:
                await page.click("#dl")
            await (await download.value).path()
        with _load.timed(durations, "popup"):
            async with page.expect_popup() as popup:      # last, as in _load.visit
                await page.focus("#open")
                await page.keyboard.press("Enter")
            opened = await popup.value
        await opened.close()
        await context.close()

    async def one(base):
        async with InvisiblePlaywright(seed=20260723, binary_path=firefox_binary, headless=True) as browser:
            ended = await asyncio.gather(*(cycle(browser, base) for _ in range(CYCLES)), return_exceptions=True)
            errors.extend(error for error in ended if error is not None)

    async def many(base):
        await asyncio.gather(*(one(base) for _ in range(BROWSERS)))

    with _load.Site() as base:
        asyncio.run(many(base))
    over = _load.judge_times(durations, BROWSERS * CYCLES)
    assert errors == []      # every action finishes: a stuck one ends on its guard
    assert over == []


def test_a_served_browser_finishes_every_action_of_many_clients_and_forgets_what_they_closed(firefox_binary, tmp_path):
    from invisible_playwright._juggler.remote import launch_server

    errors = []

    def held(server):
        return Counter(type(obj).__name__ for obj in list(server._endpoint.server._objects.values()))

    def one(base, endpoint):
        try:
            with stock_client()() as playwright:
                browser = playwright.firefox.connect(endpoint)
                try:
                    for _ in range(CYCLES):
                        context = browser.new_context()
                        try:
                            _load.visit(context.new_page(), base, downloads_to=str(tmp_path))
                        finally:
                            context.close()
                finally:
                    browser.close()
        except BaseException as error:
            errors.append(error)

    with _load.Site() as base, launch_server(seed=20260723, binary_path=firefox_binary, headless=True) as server:
        # One client first: what the server makes once and keeps for its life is there before the count.
        in_a_thread_of_its_own(lambda: one(base, server.ws_endpoint), timeout=_load.GUARD_S)
        _until(lambda: not _contexts(held(server)))
        before = held(server)
        threads = [threading.Thread(target=one, args=(base, server.ws_endpoint)) for _ in range(CLIENTS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert errors == []
        # What a leaving client held is closed on the server after the client has gone: waited on, with the bench's guard.
        _until(lambda: not (held(server) - before))
        assert dict(held(server) - before) == {}


def test_every_action_finishes_and_arrives_whole_on_a_slow_machine(firefox_binary):
    errors = []
    typed = "the whole line arrives, key by key"

    def one(base):
        def use(launch):
            with launch() as browser:
                for _ in range(CYCLES):
                    context = browser.new_context()
                    try:
                        # A goto right after new_page, typing and a long movement of the mouse, then a person's visit, whose popup is last.
                        page = context.new_page()
                        page.goto(base + "/")
                        page.evaluate("() => { document.body.insertAdjacentHTML('afterbegin', '<input id=line>');"
                                      " window.moves = 0; addEventListener('mousemove', () => window.moves++); }")
                        page.click("#line")
                        page.keyboard.type(typed)
                        assert page.input_value("#line") == typed
                        page.mouse.move(5, 5)
                        page.evaluate("() => { window.moves = 0; }")
                        page.mouse.move(600, 400)
                        page.wait_for_function("() => window.moves > 1")
                        _load.visit(page, base)
                    finally:
                        context.close()

        try:
            _load.on_side("ours", firefox_binary, use)
        except BaseException as error:
            errors.append(error)

    with slow_machine(), _load.Site() as base:
        threads = [threading.Thread(target=one, args=(base,)) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert errors == []
