"""An engine that is killed ends the browser for the client: the page and the context close, `disconnected` arrives once, a
`download.path()` under way fails with stock Playwright's text, and `Browser.close` afterwards does not raise.

Every wait is on an event; the timeouts are safety nets.
"""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.e2e

NET_S = 30
TEXT = "Target page, context or browser has been closed"


async def _serve(reader, writer):
    """`/` is a page with a link to a download; `/file` sends the headers and a first piece of a download and never ends."""
    try:
        while True:
            head = await reader.readuntil(b"\r\n\r\n")
            path = head.split(b" ", 2)[1].partition(b"?")[0]
            if path == b"/":
                body = b'<!doctype html><title>site</title><a id=get href="/file">get</a>'
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body))
            elif path == b"/file":
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n"
                             b'Content-Disposition: attachment; filename="part.bin"\r\n'
                             b"Content-Length: 1048576\r\n\r\n" + b"x" * 65536)
            else:
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()


def _engine_of(session):
    """The process of the engine of a session, found by the token of its launch: the oldest one that is nobody's child there."""
    from invisible_core.process import find_processes

    members = find_processes(session._session_token)
    pids = {p.pid for p in members}
    engines = [p for p in members if "-contentproc" not in p.cmdline() and p.ppid() not in pids]
    assert engines, "no engine among the processes of the launch: %r" % sorted(pids)
    return min(engines, key=lambda p: p.create_time())


def test_an_engine_that_is_killed_ends_the_browser_for_the_client(firefox_binary):
    from invisible_playwright.async_api import Error, InvisiblePlaywright

    async def body():
        serving = set()

        async def serve(reader, writer):
            serving.add(asyncio.current_task())
            await _serve(reader, writer)

        server = await asyncio.start_server(serve, "127.0.0.1", 0)
        try:
            session = InvisiblePlaywright(binary_path=firefox_binary, headless=True, seed=7802)
            async with session as browser:
                context = await browser.new_context()
                page = await context.new_page()
                order = []
                gone = asyncio.get_running_loop().create_future()

                def disconnected(*_):
                    order.append("disconnected")
                    if not gone.done():
                        gone.set_result(None)

                page.on("close", lambda *_: order.append("page"))
                context.on("close", lambda *_: order.append("context"))
                browser.on("disconnected", disconnected)
                await page.goto("http://127.0.0.1:%d/" % server.sockets[0].getsockname()[1])
                async with page.expect_download() as info:
                    await page.click("#get")
                download = await info.value
                waiting = asyncio.create_task(download.path())
                await asyncio.sleep(0)
                await page.evaluate("() => 1")  # the client's commands arrive in order: `path` is in the server now

                _engine_of(session).kill()

                await asyncio.wait_for(gone, NET_S)
                with pytest.raises(Error) as caught:
                    await asyncio.wait_for(waiting, NET_S)
                assert TEXT in str(caught.value)
                await asyncio.wait_for(browser.close(), NET_S)
                assert order == ["page", "context", "disconnected"]
        finally:
            server.close()
            for task in serving:
                task.cancel()
            await asyncio.gather(*serving, return_exceptions=True)
            await server.wait_closed()

    asyncio.run(body())
