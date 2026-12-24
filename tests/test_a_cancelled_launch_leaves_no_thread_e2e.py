"""A launch cancelled as the browser starts leaves no thread of ours behind.

The launch is cancelled when the engine's process has been created, and goes on only once the server's shutdown has run its hooks
and steps, so what it registers afterwards is registered late: before the fix the persona watcher it started was never stopped. The threads are counted
before and after; every wait is on an event, the timeouts are safety nets.
"""
from __future__ import annotations

import asyncio
import sys
import threading

import pytest

pytestmark = pytest.mark.e2e

NET_S = 30


def test_a_launch_cancelled_as_the_browser_starts_leaves_no_thread(firefox_binary, monkeypatch):
    from invisible_core.juggler import connection
    from invisible_playwright._juggler.server import BrowserTypeDispatcher, JugglerServer
    from invisible_playwright.async_api import InvisiblePlaywright

    def session():
        return InvisiblePlaywright(binary_path=firefox_binary, headless=True, seed=7803)

    async def warm_up():
        async with session() as browser:
            await browser.new_page()

    asyncio.run(warm_up())  # what the product keeps for the life of the process is there before the count
    before = set(threading.enumerate())

    shut_down, launch_over, waited = threading.Event(), threading.Event(), []
    wait_deferred, op_launch = JugglerServer._wait_for_deferred, BrowserTypeDispatcher.op_launch
    name = "_spawn_windows" if sys.platform == "win32" else "_spawn_posix"
    spawn = getattr(connection, name)

    def hooks_and_steps_taken(server, *args, **kwargs):
        shut_down.set()  # the shutdown calls this once its hooks and steps have run
        return wait_deferred(server, *args, **kwargs)

    def seen_launch(dispatcher, params):
        try:
            return op_launch(dispatcher, params)
        finally:
            launch_over.set()

    async def body():
        loop = asyncio.get_running_loop()

        async def use():
            async with session():
                pytest.fail("the launch went on after it was cancelled")

        task = asyncio.create_task(use())

        def cancelled_at_spawn(*args, **kwargs):
            made = spawn(*args, **kwargs)
            loop.call_soon_threadsafe(task.cancel)
            waited.append(shut_down.wait(NET_S))
            return made

        with monkeypatch.context() as patch:
            patch.setattr(JugglerServer, "_wait_for_deferred", hooks_and_steps_taken)
            patch.setattr(BrowserTypeDispatcher, "op_launch", seen_launch)
            patch.setattr(connection, name, cancelled_at_spawn)
            with pytest.raises(asyncio.CancelledError):
                await task
            assert await loop.run_in_executor(None, launch_over.wait, NET_S), "the launch never ended"

    asyncio.run(body())
    assert waited == [True], "the server did not shut down while the launch was going on: %r" % waited
    left = []
    for thread in set(threading.enumerate()) - before:
        thread.join(NET_S)
        if thread.is_alive():
            left.append(thread.name)
    assert not left, "threads left by the cancelled launch: %r" % left
