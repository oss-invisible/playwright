"""A frame detached before the wait for its load state is armed rejects at once.

`expect_navigation` ends the navigation and then waits for the load state. When
the end of the navigation and the detach of the frame are delivered in the same
turn of the loop, the detach is over before that wait listens for it, and the
call hung until its timeout.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from invisible_playwright._pw._impl._errors import Error
from invisible_playwright._pw._impl._frame import Frame

pytestmark = pytest.mark.unit


def _wait(detached, states, state="load"):
    async def run():
        result = asyncio.get_running_loop().create_future()
        waiter = SimpleNamespace(
            log=lambda message: None,
            _fulfill=result.set_result,
            _reject=result.set_exception,
            wait_for_event=lambda *args: None,
            result=lambda: result)
        frame = SimpleNamespace(
            _detached=detached, _load_states=set(states), _event_emitter=None,
            _setup_navigation_waiter=lambda name, timeout: waiter)
        await asyncio.wait_for(Frame._wait_for_load_state_impl(frame, state), 1)

    asyncio.run(run())


def test_a_detached_frame_that_never_reached_the_state_rejects_at_once():
    with pytest.raises(Error, match="Navigating frame was detached!"):
        _wait(True, ["domcontentloaded"])


def test_a_detached_frame_that_reached_the_state_answers():
    _wait(True, ["load"])


def test_an_attached_frame_keeps_waiting():
    with pytest.raises(asyncio.TimeoutError):
        _wait(False, [])
