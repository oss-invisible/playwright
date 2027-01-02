"""A download is Firefox's own: what Firefox refuses is refused, and a download the network cuts says why.

Known-bad input: an engine that takes the download before Firefox decides and writes it itself. It saves over plain http a file a
page of an https site links to (the server sends all of it), and `failure()` of a cut download never answers.
"""
from __future__ import annotations

import asyncio
import contextlib
import http.server
import socket
import threading
import time

import pytest

from _lab_pki import LabCa, TlsPage
from _servers import LocalServer

pytestmark = pytest.mark.e2e

SIZE = 64 * 1024 * 1024
CHUNK = 256 * 1024
#: The server waits this long between two chunks, so the whole file takes about 4 s: a request refused at its headers is closed long before.
PAUSE_S = 0.016
#: Only against a hang: what is awaited is an event of the browser or of the server.
BOUND_S = 60


def _own_address() -> str:
    """The address of this machine that is not the loopback one: Firefox trusts a loopback origin over plain http too."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 9))  # no packet is sent: only the road is chosen
        found = probe.getsockname()[0]
    finally:
        probe.close()
    assert not found.startswith("127."), "this machine has only the loopback address"
    return found


class _Files:
    """A plain http server of `/file`, an attachment: what it could send of it, and, with `cut`, half of it and no more."""

    def __init__(self, address: str, cut: bool = False) -> None:
        self.sent = 0
        self.over = threading.Event()
        self.go_on = threading.Event()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"  # of HTTP/1.0 Firefox takes a body cut short as whole
            disable_nagle_algorithm = True  # a server of the tests never waits for an ack

            def log_message(self, *args):
                pass

            def do_GET(self):  # noqa: N802
                self.close_connection = True
                if self.path != "/file":
                    body = b"<!doctype html><title>lab</title><a id=get href=/file>file</a>"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="report.bin"')
                self.send_header("Content-Length", str(SIZE))
                self.end_headers()
                sent = 0  # of this request: a second one of the same file is a whole one
                try:
                    while sent < (SIZE // 64 if cut else SIZE):
                        self.wfile.write(b"\0" * CHUNK)
                        sent += CHUNK
                        outer.sent += CHUNK
                        time.sleep(PAUSE_S)
                    if cut:
                        outer.go_on.wait(BOUND_S)  # the network goes once the client holds the download
                except OSError:
                    pass
                finally:
                    outer.over.set()

        class Server(LocalServer):
            def handle_error(self, request, client_address):
                pass

        self._server = Server((address, 0), Handler)
        self.url = "http://%s:%d/" % (address, self._server.server_address[1])
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.go_on.set()
        self._server.shutdown()
        self._server.server_close()


@contextlib.contextmanager
def _files(address: str, cut: bool = False):
    files = _Files(address, cut)
    try:
        yield files
    finally:
        files.close()


async def _downloaded(page, url: str):
    await page.goto(url)
    async with page.expect_download(timeout=BOUND_S * 1000) as info:
        await page.click("#get")
    return await info.value


def test_a_file_over_http_of_a_page_over_https_is_stopped_as_firefox_stops_it(firefox_binary, tmp_path):
    from invisible_playwright.async_api import InvisiblePlaywright

    address = _own_address()
    leaf, key = LabCa(tmp_path).leaf("page", [], [address], None)

    async def go(files, secure):
        async with InvisiblePlaywright(seed=4271, binary_path=firefox_binary, headless=True) as browser:
            context = await browser.new_context(accept_downloads=True, ignore_https_errors=True)
            page = await context.new_page()
            download = await _downloaded(page, secure)
            assert await asyncio.wait_for(download.failure(), BOUND_S) == "Download blocked."
            assert await asyncio.to_thread(files.over.wait, BOUND_S), "the server still writes a file that was refused"
            assert files.sent < SIZE // 8, "the server sent %d bytes of a refused file" % files.sent

            # the same link on a page over http is no insecure download: the lab serves a file that can arrive
            download = await _downloaded(page, files.url)
            assert await asyncio.wait_for(download.failure(), BOUND_S) is None

    with _files(address) as files:
        secure = TlsPage(leaf, key, "<a id=get href='%sfile'>file</a>" % files.url, address=address)
        try:
            asyncio.run(go(files, "https://%s:%d/" % (address, secure.port)))
        finally:
            secure.close()


def test_a_download_the_network_cuts_says_why_and_the_page_goes_on(firefox_binary):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def go(files):
        async with InvisiblePlaywright(seed=4272, binary_path=firefox_binary, headless=True) as browser:
            page = await (await browser.new_context(accept_downloads=True)).new_page()
            download = await _downloaded(page, files.url)
            files.go_on.set()
            failure = await asyncio.wait_for(download.failure(), BOUND_S)
            assert failure in ("NS_ERROR_NET_PARTIAL_TRANSFER", "NS_ERROR_NET_RESET"), failure
            assert await page.evaluate("() => 1") == 1

    with _files("127.0.0.1", cut=True) as files:
        asyncio.run(go(files))
