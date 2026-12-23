"""A launch that fails, is cancelled or loses its engine before it is over leaves nothing behind: no display or desktop,
no process, nothing in the temporary folder (`_lifebench.py` says what "nothing" is)."""
from __future__ import annotations

import asyncio

import pytest

from _lifebench import Bench

pytestmark = pytest.mark.e2e


@pytest.fixture
def bench(firefox_binary, monkeypatch, tmp_path):
    return Bench(firefox_binary, monkeypatch, tmp_path)


class Refused(Exception):
    pass


@pytest.mark.parametrize("failing", ["prefs", "profile"])
def test_a_launch_that_fails_after_its_display_is_up_leaves_no_display(bench, monkeypatch, tmp_path, failing):
    from invisible_playwright.async_api import InvisiblePlaywright

    def refuse(*_):
        raise Refused()

    async def body():
        with monkeypatch.context() as patch:
            arguments = {}
            expected = Refused
            if failing == "prefs":
                patch.setattr(InvisiblePlaywright, "_build_prefs", refuse)
            else:
                # A profile folder that is a file: the launch fails after the driver is up, with the display already there.
                taken = tmp_path / "taken"
                taken.write_text("not a folder")
                arguments["profile_dir"] = taken
                expected = FileExistsError
            with pytest.raises(expected):
                async with bench.launch(**arguments):
                    pass

    bench.cell(body)


def test_a_launch_cancelled_when_its_display_is_up_leaves_no_display(bench):
    async def body():
        loop = asyncio.get_running_loop()

        async def use():
            async with bench.launch():
                pytest.fail("the launch went on after it was cancelled")

        task = asyncio.create_task(use())
        bench.on_display = lambda: loop.call_soon_threadsafe(task.cancel)
        try:
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            bench.on_display = None

    bench.cell(body)


@pytest.mark.parametrize("ended", ["kill", "cancel"])
def test_a_launch_ended_before_the_first_message_of_the_engine_leaves_nothing(bench, ended):
    from invisible_playwright.async_api import Error

    async def body():
        loop = asyncio.get_running_loop()

        async def use():
            async with bench.launch():
                pytest.fail("the launch went on")

        task = asyncio.create_task(use())
        if ended == "kill":
            bench.on_spawn = lambda process: process.kill()
        else:
            bench.on_spawn = lambda process: loop.call_soon_threadsafe(task.cancel)
        try:
            with pytest.raises(Error if ended == "kill" else asyncio.CancelledError):
                await task
        finally:
            bench.on_spawn = None

    bench.cell(body)
