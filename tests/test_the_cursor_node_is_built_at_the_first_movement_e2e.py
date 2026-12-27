"""With ``show_cursor`` on, the node of the drawn pointer is built by the pointer's first movement in a window, and not inside its event.

A TEST OF A CHANGE, RED ON THE ENGINE AS IT IS: ``juggler/StealthCursor.js`` builds the node when the window is made, before the
pointer has moved, so the first two tests below are red (the node is there before any movement, and it is there while the first
``mousemove`` is being dispatched). The last two hold on the engine as it is and keep holding: the node is there after a movement,
and a screenshot of the page never shows it.

The node lives in the chrome document of the window, which no page reaches, so it is read through Marionette in chrome scope.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler
from typing import Any

import pytest

from _servers import LocalServer
from _stock_twin import MARIONETTE_ARGS, PRODUCT_FOCUS_PREFS, Chrome
from _waits import wait_until

pytestmark = pytest.mark.e2e

_WHITE = b"<!doctype html><html><head><title>white</title></head><body style='margin:0;background:#fff'></body></html>"

_WINDOW_OF = """
const win = Array.from(Services.wm.getEnumerator("navigator:browser"))
  .find(w => w.gBrowser.selectedBrowser.currentURI.spec === arguments[0]);
"""
_READ = _WINDOW_OF + """
return JSON.stringify({
  node: win.document.getElementById("__stealth_cursor__") !== null,
  atMove: win.document.documentElement.getAttribute("data-node-at-move"),
});
"""
# A chrome listener added after the cursor's own, on the same target and phase: it runs when the cursor's has, inside the same event.
_LISTEN = _WINDOW_OF + """
win.addEventListener("mousemove", () => {
  const root = win.document.documentElement;
  const there = win.document.getElementById("__stealth_cursor__") === null ? "0" : "1";
  root.setAttribute("data-node-at-move", (root.getAttribute("data-node-at-move") || "") + there);
});
return JSON.stringify(true);
"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(_WHITE)))
        self.end_headers()
        self.wfile.write(_WHITE)


@pytest.fixture
def url():
    server = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def window(firefox_binary, url, monkeypatch):
    """A new window with the drawn pointer on and the pointer not yet moved in it: its page, and what chrome reads of it."""
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False, show_cursor=True,
                             extra_args=MARIONETTE_ARGS, extra_prefs={**PRODUCT_FOCUS_PREFS, "marionette.port": 0}) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=30000)
        chrome = Chrome(page)

        def read() -> Any:
            return chrome.script(_READ, (url,))

        def listen() -> None:
            chrome.script(_LISTEN, (url,))

        try:
            yield page, read, listen
        finally:
            chrome.close()


def test_a_window_holds_no_cursor_node_before_the_pointer_moves(window):
    _, read, _ = window
    assert read()["node"] is False


def test_the_first_movement_does_not_build_the_node_inside_its_event(window):
    page, read, listen = window
    listen()
    page.mouse.move(120, 140)
    heard = read()["atMove"]
    assert heard, "the control: the chrome listener heard no mousemove"
    assert heard[0] == "0", "the node was there while the first mousemove was being dispatched: %r" % heard


def test_a_movement_leaves_the_cursor_node_in_the_window(window):
    page, read, _ = window
    page.mouse.move(120, 140)
    assert wait_until(lambda: read()["node"], 30, lambda: page.wait_for_timeout(100)), "no node after a movement"


def test_a_screenshot_never_shows_the_cursor(window):
    page, read, _ = window
    before = page.screenshot(timeout=30000)
    page.mouse.move(120, 140)
    assert wait_until(lambda: read()["node"], 30, lambda: page.wait_for_timeout(100)), "no node after a movement"
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert page.screenshot(timeout=30000) == before, "the screenshot after the movement is not the one before it"
