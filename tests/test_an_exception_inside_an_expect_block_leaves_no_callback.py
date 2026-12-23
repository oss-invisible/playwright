"""An exception inside a sync `with page.expect_...()` block cancels the wait, and the cancelled wait must not resume the test later.

The vendored client added the callback that switches back to the caller when the block began: the cancel ran it at the next turn of the
loop, in the middle of some other call, and the loop stayed marked as running, so every later `sync_playwright()` in the thread refused.
"""
import asyncio

import greenlet
import pytest

from invisible_playwright._pw._impl._sync_base import EventContextManager

pytestmark = pytest.mark.unit


class _Sync:
    """The loop and the dispatcher fiber of a sync session: the fiber runs the loop, as the connection does."""

    def __init__(self):
        self._loop = asyncio.new_event_loop()
        self._dispatcher_fiber = greenlet.greenlet(self._loop.run_forever)

    def close(self):
        self._loop.call_soon(self._loop.stop)
        self._dispatcher_fiber.switch()
        self._loop.close()


@pytest.fixture
def sync_session():
    session = _Sync()
    yield session
    session.close()
    asyncio._set_running_loop(None)


def test_the_wait_of_a_block_that_raised_resumes_nothing(sync_session):
    future = sync_session._loop.create_future()
    with pytest.raises(ValueError):
        with EventContextManager(sync_session, future):
            raise ValueError("the body of the block")
    caller = greenlet.getcurrent()
    turns = []

    def next_turn():
        turns.append("reached")
        caller.switch()

    sync_session._loop.call_soon(next_turn)
    sync_session._dispatcher_fiber.switch()
    assert turns == ["reached"], "the cancelled wait switched back to the caller before the loop reached the next call"


def test_the_value_of_a_block_is_the_result_of_its_event(sync_session):
    future = sync_session._loop.create_future()
    with EventContextManager(sync_session, future) as event:
        sync_session._loop.call_soon(future.set_result, 7)
    assert event.value == 7
    assert not future._callbacks
