"""A hover on the point the pointer rests on reaches the element, after a navigation too.

The engine drops a mouse move that stays on its pixel of the screen, as Windows does for a mouse that stands still (nsWindow.cpp,
`LastMouseMoveData`). After a `goto` of the same page the next `hover()` aims at the very point of the last one, and the new document saw no
pointer at all. `hover()` promises the pointer is on the element, so the client moves beside the point first. A press needs no help: it
carries its own events. A hover is asked for a `mousemove`: a `mouseover` alone can come from the document painting under the
resting pointer, with no movement of the client at all.
"""
from __future__ import annotations

import http.server
import threading

import pytest

from _window_origin import CASES

pytestmark = pytest.mark.e2e

PAGE = (b"<!doctype html><title>h</title><body style='margin:0'><button id=b style='position:absolute;left:40px;top:40px;width:120px;"
        b"height:50px'>b</button><script>window.seen=[];for (const t of ['mouseover','mousemove','click'])"
        b"b.addEventListener(t, e => e.isTrusted && seen.push(t));</script>")


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


@pytest.mark.parametrize("humanize", [False, True])
@pytest.mark.parametrize("case", [name for name, (dpr, _panel) in sorted(CASES.items()) if dpr in (1, 1.25)])
def test_a_hover_and_a_click_on_the_same_point_of_a_new_document_reach_the_element(firefox_binary, case, humanize):
    from invisible_playwright import InvisiblePlaywright

    dpr, panel = CASES[case]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=humanize) as browser:
            page = browser.new_page()
            url = "http://127.0.0.1:%d/" % server.server_address[1]
            point = {"x": 30, "y": 20}
            for turn, (action, wanted) in enumerate((("hover", "mousemove"), ("hover", "mousemove"), ("click", "click"))):
                page.goto(url, wait_until="load")
                getattr(page.locator("#b"), action)(position=point)
                seen = page.evaluate("() => window.seen")
                assert wanted in seen, "%s, turn %d, %s: the element saw %r" % (case, turn, action, seen)
    finally:
        server.shutdown()
