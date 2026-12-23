"""A browser ended while an action, a popup, a dialog or a screencast is under way gives whoever waits Playwright's own
error and leaves nothing behind (`_lifebench.py` says what "nothing" is); input held across a navigation ends too."""
from __future__ import annotations

import asyncio

import pytest

from _lifebench import NET_S, Bench, engine_of, serving

pytestmark = pytest.mark.e2e


@pytest.fixture
def bench(firefox_binary, monkeypatch, tmp_path):
    return Bench(firefox_binary, monkeypatch, tmp_path)


async def _end(how, session, browser):
    if how == "close":
        await browser.close()
    else:
        engine_of(session).kill()


async def _all_end_as_playwright(tasks, may_succeed=False):
    from invisible_playwright.async_api import Error

    _, pending = await asyncio.wait(tasks, timeout=NET_S)
    assert not pending, "waiters that never heard that the browser was gone: %r" % (pending,)
    for task in tasks:
        error = task.exception()
        if error is None:
            assert may_succeed, "%r succeeded on a browser that was gone" % (task,)
        else:
            assert isinstance(error, Error), repr(error)


@pytest.mark.parametrize("action,ended", [("click", "close"), ("click", "kill"), ("drag", "close"), ("drag", "kill")])
def test_an_action_under_way_when_the_browser_ends_raises(bench, action, ended):
    async def body():
        session = bench.launch()
        async with serving() as site, session as browser:
            page = await browser.new_page()
            await page.goto(site.url)
            # The target is never visible: the action waits for it until the browser ends.
            if action == "click":
                acting = asyncio.create_task(page.click("#hidden", timeout=0))
            else:
                acting = asyncio.create_task(page.drag_and_drop("#text", "#hidden", timeout=0))
            await page.evaluate("() => 0")  # the action has been sent before this answer
            await _end(ended, session, browser)
            await _all_end_as_playwright([acting])

    bench.cell(body)


def test_input_held_across_a_navigation_is_released_on_the_new_page(bench):
    async def body():
        async with serving() as site, bench.launch() as browser:
            page = await browser.new_page()
            await page.goto(site.url)
            await page.focus("#text")
            await page.keyboard.down("a")
            await page.mouse.move(50, 50)
            await page.mouse.down()
            await page.goto(site.url + "/?second")
            await page.keyboard.up("a")
            await page.mouse.up()
            await page.mouse.wheel(0, 100)

    bench.cell(body)


@pytest.mark.parametrize("ended", ["close", "kill"])
def test_input_sent_while_a_navigation_is_under_way_ends_with_the_browser(bench, ended):
    async def body():
        session = bench.launch()
        async with serving() as site, session as browser:
            page = await browser.new_page()
            await page.goto(site.url)
            going = asyncio.create_task(page.goto(site.url + "/hang", timeout=0))
            await site.asked("/hang")
            acting = [asyncio.create_task(page.keyboard.press("a")),
                      asyncio.create_task(page.mouse.click(10, 10)),
                      asyncio.create_task(page.mouse.wheel(0, 100))]
            await asyncio.sleep(0)
            await _end(ended, session, browser)
            # Input that did not wait for the navigation had already succeeded.
            await _all_end_as_playwright(acting, may_succeed=True)
            await _all_end_as_playwright([going])

    bench.cell(body)


@pytest.mark.parametrize("ended", ["close", "kill"])
def test_a_popup_still_loading_when_the_browser_ends_leaves_nothing(bench, ended):
    async def body():
        session = bench.launch()
        async with serving() as site, session as browser:
            page = await browser.new_page()
            await page.goto(site.url)
            popup = asyncio.create_task(page.wait_for_event("popup", timeout=0))
            await page.click("#popup")
            await site.asked("/hang")
            await _end(ended, session, browser)
            # The popup may have been reported before its answer: then the waiter has its page.
            await _all_end_as_playwright([popup], may_succeed=True)

    bench.cell(body)


@pytest.mark.parametrize("ended", ["close", "kill"])
def test_an_open_dialog_when_the_browser_ends_leaves_nothing(bench, ended):
    async def body():
        session = bench.launch()
        async with session as browser:
            page = await browser.new_page()
            opened = asyncio.get_running_loop().create_future()
            page.on("dialog", lambda dialog: opened.done() or opened.set_result(dialog))
            waiting = asyncio.create_task(page.evaluate("() => alert('open')"))
            await asyncio.wait_for(opened, NET_S)
            await _end(ended, session, browser)
            await _all_end_as_playwright([waiting])

    bench.cell(body)


@pytest.mark.parametrize("ended", ["close", "kill"])
def test_a_screencast_stopped_as_it_starts_starts_again_and_ends_with_the_browser(bench, ended):
    from invisible_playwright.async_api import Error

    async def body():
        session = bench.launch()
        async with session as browser:
            page = await browser.new_page()
            both = await asyncio.wait_for(asyncio.gather(
                page.screencast.start(on_frame=lambda frame: None),
                page.screencast.stop(), return_exceptions=True), NET_S)
            assert all(r is None or isinstance(r, Error) or hasattr(r, "dispose") for r in both), both
            await asyncio.wait_for(page.screencast.stop(), NET_S)
            frame = asyncio.get_running_loop().create_future()
            await page.screencast.start(on_frame=lambda data: frame.done() or frame.set_result(data))
            await page.set_content("<body style='background:red'>a frame</body>")
            await asyncio.wait_for(frame, NET_S)
            await _end(ended, session, browser)

    bench.cell(body)
