"""A finished task, and the frames of the call that made it, are released.

⛔ FOUND 2026-10-16, after the guid registry was bounded and memory still grew.
Two causes in the vendored client. A task carried `inspect.stack(0)`, so it held
the frames of its caller and all their locals (`_capture_stack_trace`). And on
Python 3.14.0 to 3.14.6 `asyncio.wait` adds the calling task to every future's
awaited-by set and removes it only from the futures that complete (CPython
gh-152569). Every protocol message races the transport's `on_error_future`,
which never completes while the connection is healthy, so every task that ever
sent a message - with its frame, its locals and whatever result it was holding -
stayed reachable until the browser closed: 178,299 finished tasks after ten
minutes of a page fetching in a loop.
"""
from __future__ import annotations

import asyncio
import gc
import json

import pytest

from invisible_playwright._pw._impl._helper import wait_released


def _finished_tasks(name):
    gc.collect()
    return sum(1 for o in gc.get_objects()
               if isinstance(o, asyncio.Task) and o.done()
               and o.get_coro().__qualname__.endswith(name))


@pytest.mark.unit
def test_racing_a_future_that_never_completes_keeps_no_task():
    async def main():
        forever = asyncio.get_running_loop().create_future()

        async def racer():
            quick = asyncio.get_running_loop().create_future()
            quick.set_result(None)
            await wait_released([forever, quick], return_when=asyncio.FIRST_COMPLETED)

        for _ in range(200):
            await asyncio.create_task(racer())
        held = _finished_tasks("racer")
        forever.cancel()
        return held

    # The last one is still referenced from main's own frame.
    assert asyncio.run(main()) <= 1


@pytest.mark.unit
def test_the_results_are_those_of_asyncio_wait():
    async def main():
        loop = asyncio.get_running_loop()
        done_one, pending_one = loop.create_future(), loop.create_future()
        done_one.set_result(1)
        done, pending = await wait_released({done_one, pending_one},
                                            return_when=asyncio.FIRST_COMPLETED)
        pending_one.cancel()
        return done == {done_one} and pending == {pending_one}

    assert asyncio.run(main())


@pytest.mark.unit
def test_a_captured_stack_holds_no_frames():
    """⛔ The stack a task carries is data, not frames. A `FrameInfo` holds its
    frame and a finished frame keeps its locals, so the 1.61.1 capture pinned
    whatever the caller had in scope - the raw protocol message, bodies and
    all - for as long as the task was reachable (playwright-python#3147)."""
    from invisible_playwright._pw._impl._connection import _capture_stack_trace

    def caller():
        payload = "x" * 100000  # noqa: F841 - what a pinned frame would keep
        return _capture_stack_trace()

    captured = caller()
    json.dumps(captured)  # plain data all the way down: a frame is not JSON
    assert set(captured) == {"frames", "apiName", "title"}
