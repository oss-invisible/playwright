"""Issue #635: a Linux machine whose home cannot be written (a container, a service account) still starts the browser (e2e, Linux, a browser).

The condition of the report: `HOME` is a folder the process cannot create anything in. Firefox creates its own data folder under the home when it starts, and when
it cannot it gives up: `toolkit/profile/nsToolkitProfileService.cpp:1005-1013`, with the message `Could not find profile folder.` of
`toolkit/xre/nsAppRunner.cpp:2799-2804` (with a window it opens a dialog nobody closes, and the launch ends at its timeout). It starts today because the core
points `XDG_CONFIG_HOME` at a folder of its own, so that the data folder of Firefox is not under the home.

Firefox also creates its local application data folder at startup, under `$XDG_CACHE_HOME`, or under `~/.cache` when the variable is not set
(`nsXREDirProvider::GetUserDataDirectory`). The core names an empty folder of its own for it (`MOZ_LOCAL_APP_DATA`), so both conditions start: with
`XDG_CACHE_HOME` set to a folder that can be written, and without it, where only the folder of the package's own cache (`INVISIBLE_PLAYWRIGHT_CACHE_DIR`)
is named somewhere else, as the documentation says to.

Linux only: the condition is a home of Linux, and the folders are the XDG ones.
"""
from __future__ import annotations

import sys
import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _servers import LocalServer

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the home and the XDG folders of Linux"),
]

PAGE = b"<!doctype html><html><head><meta charset=utf-8><title>read-only home</title></head><body></body></html>"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def _read_only_home(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    home.chmod(0o555)
    try:
        (home / "probe").mkdir()
    except PermissionError:
        pass
    else:
        pytest.fail("a folder was created inside the read-only home %s (does the test run as root?): it would measure nothing" % home)
    return home


def _the_browser_starts_and_writes_nothing_in(home, firefox_binary):
    from invisible_playwright.sync_api import InvisiblePlaywright

    server = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with InvisiblePlaywright(seed=635, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_page()
            page.goto("http://127.0.0.1:%d/" % server.server_address[1])
            title = page.title()
    finally:
        server.shutdown()
        server.server_close()
    assert title == "read-only home", "the page reads the title %r" % title
    assert not list(home.iterdir()), "something was written in the read-only home: %r" % list(home.iterdir())


def test_the_browser_starts_when_the_home_cannot_be_written(firefox_binary, tmp_path, monkeypatch):
    home = _read_only_home(tmp_path)
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    _the_browser_starts_and_writes_nothing_in(home, firefox_binary)


def test_the_browser_starts_when_the_home_cannot_be_written_and_no_cache_home_is_named(firefox_binary, tmp_path, monkeypatch):
    from invisible_core.download import cache_root

    # The package's own cache is named where it already is, before HOME changes, so nothing is downloaded again.
    package_cache = str(cache_root())
    home = _read_only_home(tmp_path)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("INVISIBLE_PLAYWRIGHT_CACHE_DIR", package_cache)
    _the_browser_starts_and_writes_nothing_in(home, firefox_binary)
