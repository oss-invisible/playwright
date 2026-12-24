"""A window without the focus gets its device list when the focus comes back.

Firefox retail answers enumerateDevices() only in a window the user is looking
at: MediaDevices::MaybeResumeDeviceExposure keeps the promise while the document
is not focused, since media.devices.unfocused.enabled is false by default and
the core does not change it. A second window takes the focus from the first one
here, as a second window does on a desktop.

The order is the proof, with no time in it: the window without the focus asks
first, the focused window asks after it and is answered, and only then the first
one is brought to the front.
"""
from __future__ import annotations

import http.server
import threading

import pytest

pytestmark = [pytest.mark.e2e]

_SEED = 42


class _Page(http.server.BaseHTTPRequestHandler):
    """A page on 127.0.0.1: a potentially trustworthy origin, so mediaDevices exists."""

    def do_GET(self):
        body = b"<!doctype html><title>e</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


_ASK = """() => {
  window.__list = 'pending';
  window.__asked = navigator.mediaDevices.enumerateDevices().then(
    d => window.__list = d.map(x => x.kind).join(','),
    e => window.__list = 'rejected ' + e.name);
}"""


def test_the_list_waits_for_the_focus(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with InvisiblePlaywright(seed=_SEED, binary_path=firefox_binary,
                                 headless=True) as browser:
            url = "http://127.0.0.1:%d/" % srv.server_address[1]
            behind = browser.new_page()
            behind.goto(url)
            front = browser.new_page()
            front.goto(url)

            assert behind.evaluate("document.hasFocus()") is False
            assert front.evaluate("document.hasFocus()") is True
            behind.evaluate(_ASK)
            front.evaluate(_ASK)
            front.evaluate("() => window.__asked")
            assert front.evaluate("window.__list") != "pending"
            assert behind.evaluate("window.__list") == "pending"

            behind.bring_to_front()
            behind.evaluate("() => window.__asked")
            assert behind.evaluate("window.__list") == front.evaluate("window.__list")
    finally:
        srv.shutdown()
