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

import ast
import asyncio
import gc
import json
import pathlib
import types

import greenlet
import pytest

# `wait_released` is imported inside the tests that call it: a module-level import would turn every test of this file into an ImportError on a
# client that has no helper, and the two tests that need none of it would prove nothing there.

def _finished_tasks(name):
    gc.collect()
    return sum(1 for o in gc.get_objects()
               if isinstance(o, asyncio.Task) and o.done()
               and o.get_coro().__qualname__.endswith(name))


@pytest.mark.unit
def test_racing_a_future_that_never_completes_keeps_no_task():
    from invisible_playwright._pw._impl._helper import wait_released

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
    from invisible_playwright._pw._impl._helper import wait_released

    async def main():
        loop = asyncio.get_running_loop()
        done_one, pending_one = loop.create_future(), loop.create_future()
        done_one.set_result(1)
        done, pending = await wait_released({done_one, pending_one},
                                            return_when=asyncio.FIRST_COMPLETED)
        pending_one.cancel()
        return done == {done_one} and pending == {pending_one}

    assert asyncio.run(main())


def _holds_a_frame(value):
    """Whether a frame is reachable through the containers of `value` (a `FrameInfo` is a tuple whose first item is the frame)."""
    if isinstance(value, types.FrameType):
        return True
    if isinstance(value, dict):
        return any(_holds_a_frame(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_holds_a_frame(v) for v in value)
    return False


@pytest.mark.unit
def test_a_task_of_the_sync_client_carries_no_frames():
    """⛔ The stack a task carries is data, not frames. A `FrameInfo` holds its
    frame and a finished frame keeps its locals, so the 1.61.1 capture pinned
    whatever the caller had in scope - the raw protocol message, bodies and
    all - for as long as the task was reachable (playwright-python#3147).

    It takes the road of every sync call, `SyncBase._sync`, and reads the
    attribute that road sets on the task."""
    from invisible_playwright._pw._impl._sync_base import SyncBase

    loop = asyncio.new_event_loop()
    dispatcher = greenlet.greenlet(loop.run_forever)
    try:
        sync = SyncBase(types.SimpleNamespace(_loop=loop, _dispatcher_fiber=dispatcher))

        async def the_task():
            return asyncio.current_task()

        task = sync._sync(the_task())
        captured = task.__pw_stack__
        assert not _holds_a_frame(captured), "the task keeps the frames of its caller, and with them the caller's locals"
        json.dumps(captured)  # plain data all the way down
        assert set(captured) == {"frames", "apiName", "title"}
    finally:
        if dispatcher:  # started and not finished: run_forever has to return
            loop.stop()
            dispatcher.switch()
        loop.close()


def _direct_uses_of_asyncio_wait(path):
    """The lines of `path` that reach `asyncio.wait` itself. The body of `wait_released` in `_helper.py` is the one place that may."""
    tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
    allowed = set()
    if path.name == "_helper.py":
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "wait_released":
                allowed = {id(inner) for inner in ast.walk(node)}
    for node in ast.walk(tree):
        if id(node) in allowed:
            continue
        if (isinstance(node, ast.Attribute) and node.attr == "wait"
                and isinstance(node.value, ast.Name) and node.value.id == "asyncio"):
            yield node.lineno
        elif isinstance(node, ast.ImportFrom) and node.module == "asyncio" and any(a.name == "wait" for a in node.names):
            yield node.lineno


@pytest.mark.unit
def test_the_client_reaches_asyncio_wait_only_through_wait_released():
    """Every call site of the vendored client goes through the helper: one direct `asyncio.wait` on a long-lived future brings the leak back."""
    client = pathlib.Path(__file__).resolve().parents[1] / "src" / "invisible_playwright" / "_pw"
    sources = sorted(client.rglob("*.py"))
    assert client / "_impl" / "_connection.py" in sources, "the client is not where this test reads it"
    direct = [f"{path.relative_to(client).as_posix()}:{line}"
              for path in sources for line in _direct_uses_of_asyncio_wait(path)]
    assert direct == []
