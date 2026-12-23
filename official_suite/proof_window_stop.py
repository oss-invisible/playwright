"""Probe branch only. F234: the test waits for frameattached and only then listens for framenavigated. Hand the client the two messages
together, as one read of its pipe does, and the second event is over before anybody listens: the test times out, whichever client reads."""
import pytest

from playwright.async_api import Page, TimeoutError
from tests.server import Server


async def test_the_two_frame_messages_read_together_lose_the_second(page: Page, server: Server) -> None:
    connection = page._impl_obj._connection
    dispatch = connection.dispatch
    held, seen = [], {}

    def together(message):
        if message.get("method") == "frameAttached" and message.get("guid") == page._impl_obj._guid:
            seen["child"] = message["params"]["frame"]["guid"]
        elif not held:
            return dispatch(message)
        held.append(message)
        if message.get("method") == "navigated" and message.get("guid") == seen["child"]:
            seen["released"] = True
            batch, held[:] = held[:], []
            for each in batch:
                dispatch(each)

    connection.dispatch = together
    try:
        server.set_route("/frames/style.css", lambda _: None)
        task = page.context._impl_obj._loop.create_task(page.goto(server.PREFIX + "/frames/one-frame.html"))
        async with page.expect_event("frameattached") as frame_info:
            pass
        frame = await frame_info.value
        with pytest.raises(TimeoutError, match='waiting for event "framenavigated"'):
            async with page.expect_event("framenavigated", lambda f: f == frame, timeout=5000):
                pass
        assert seen["released"]
        await frame.evaluate("() => window.stop()")
        await task
    finally:
        connection.dispatch = dispatch
