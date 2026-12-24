"""The web filter of the Windows parental controls of the host does not reach a page.

With ``Filter On`` set for the user in ``HKLM\\...\\Parental Controls\\Users\\<SID>\\Web``, Firefox reads it in the parent process and sends ``Prefer: safe`` with
every request. Our engine declares the parental controls off before that read (``StealthParentalControlsDeclared``), so no request carries the header. Without that
declaration the requests of this test carry it and it is red. The control shows that the server of the test sees the header when the browser sends it.

Windows only, and it writes a key of HKLM: it needs an administrator, as the runners of GitHub are.
"""
from __future__ import annotations

import contextlib
import csv
import io
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _servers import LocalServer

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(sys.platform != "win32", reason="the parental controls that are declared off are the ones of Windows")]

USERS_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Parental Controls\Users"
#: The requests read by one launch, and the time between them: Firefox reads the parental controls in an idle task after its HTTP handler is born.
REQUESTS = 3
BETWEEN_MS = 2000


def _user_sid() -> str:
    out = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True, timeout=30).stdout
    return next(csv.reader(io.StringIO(out.strip())))[1]


@contextlib.contextmanager
def _web_filter_on():
    """``Filter On`` = 1 for this user, and the registry as it was when the block ends."""
    import winreg

    view = winreg.KEY_WOW64_64KEY
    user_key = USERS_KEY + "\\" + _user_sid()
    web_key = user_key + "\\Web"
    made = []
    for key in (USERS_KEY.rsplit("\\", 1)[0], USERS_KEY, user_key, web_key):
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | view))
        except FileNotFoundError:
            made.append(key)
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, web_key, 0, winreg.KEY_READ | winreg.KEY_WRITE | view) as web:
        try:
            before = winreg.QueryValueEx(web, "Filter On")
        except FileNotFoundError:
            before = None
        try:
            winreg.SetValueEx(web, "Filter On", 0, winreg.REG_DWORD, 1)
            yield
        finally:
            if before is None:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(web, "Filter On")
            else:
                winreg.SetValueEx(web, "Filter On", 0, before[1], before[0])
    for key in reversed(made):
        winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, key, view, 0)


@pytest.fixture
def prefer_headers():
    """A page on the loopback and the ``Prefer`` header of each request for it (None when the request had none)."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def do_GET(self):
            if self.path.startswith("/page"):
                seen.append(self.headers.get("Prefer"))
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/page" % server.server_address[1], seen
    server.shutdown()
    server.server_close()


def _visit(firefox_binary: str, url: str, **launch) -> None:
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, **launch) as browser:
        page = browser.new_page()
        for i in range(REQUESTS):
            page.goto("%s%d" % (url, i))
            page.wait_for_timeout(BETWEEN_MS)


def test_the_web_filter_of_the_host_adds_no_prefer_header(firefox_binary, prefer_headers):
    url, seen = prefer_headers
    _visit(firefox_binary, url, extra_prefs={"safeHint.enabled": True})
    assert seen == ["safe"] * REQUESTS, "BROKEN CONTROL: with safeHint.enabled the server read %r as the Prefer header of the requests" % seen
    del seen[:]
    with _web_filter_on():
        _visit(firefox_binary, url)
    assert seen == [None] * REQUESTS, "the web filter of the host reached the server: the Prefer header of the requests was %r" % seen
