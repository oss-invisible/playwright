"""A key held on a button that opens a popup is let go to what is in front at the instant of the release, as on retail Firefox.

Retail Firefox 159 on Windows, Enter pressed and let go with SendInput on a button whose keydown calls ``window.open`` (30 rounds
each): the page reads a keyup-keydown equal to the hold asked; the keyup goes to the page that opened the popup when the key is let
go before the popup has the front (a popup window: held 0, 30 and 100 ms; a tab: held 0 ms), and to the popup when let go after it
(a window: 400 ms; a tab: 30, 100 and 400 ms). Measures: repository oss-invisible/TextInput, note ``notes/popup-keyup.md``.

``keyboard.press(delay=)`` sends the press and the release as one stroke, each with its instant. The holds whose side depends on how
fast the machine opens the popup (a window at 100 ms, a tab at 30 ms) are held to the duration of the press only.

Red on the engine that chooses who receives a release when the command's turn comes: that turn is after the keydown's handler, so the
popup is already in front and receives the keyup of a press of 0 ms.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _servers import LocalServer
from _waits import wait_until

pytestmark = pytest.mark.e2e

ROUNDS = 3
WAIT_S = 15.0
#: (popup, hold in ms, who receives the keyup on retail; None where it depends on the speed of the machine)
CASES = [("window", 0, "opener"), ("window", 30, "opener"), ("window", 100, None), ("window", 400, "popup"),
         ("tab", 0, "opener"), ("tab", 30, None), ("tab", 100, "popup"), ("tab", 400, "popup")]
FEATURES = {"window": "width=300,height=200", "tab": ""}
#: How far from the hold asked the page may read keyup-keydown.
SLACK_MS = 20

PAGE = b"""<!doctype html><meta charset=utf-8><title>opener</title><button id=b>open</button>
<script>
window.__features = '';
window.__keys = [];
function listen(w, name) {
  for (const type of ['keydown', 'keyup'])
    w.addEventListener(type, e => window.__keys.push([name, type, e.timeStamp + w.performance.timeOrigin]), true);
}
listen(window, 'opener');
document.getElementById('b').addEventListener('keydown', e => {
  if (e.key !== 'Enter' || e.repeat) return;
  e.preventDefault();
  listen(window.open('', '_blank', window.__features), 'popup');
});
</script>
"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


@pytest.fixture
def site():
    srv = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_key_let_go_reaches_what_was_in_front_at_that_instant(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    wrong = []
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False) as browser:
        context = browser.new_context()
        page = context.new_page()
        page.goto(site)
        for popup, hold, expected in CASES:
            for round_ in range(ROUNDS):
                page.bring_to_front()
                page.evaluate("f => { window.__features = f; window.__keys = []; document.getElementById('b').focus(); }",
                              FEATURES[popup])
                page.keyboard.press("Enter", delay=hold)
                wait_until(lambda: any(k[1] == "keyup" for k in page.evaluate("window.__keys")), WAIT_S, lambda: page.wait_for_timeout(50))
                keys = page.evaluate("window.__keys")
                down = [k for k in keys if k[1] == "keydown"]
                up = [k for k in keys if k[1] == "keyup"]
                case = "%s held %d ms, round %d" % (popup, hold, round_)
                if len(down) != 1 or len(up) != 1:
                    wrong.append("%s: %r" % (case, keys))
                else:
                    if expected is not None and up[0][0] != expected:
                        wrong.append("%s: the keyup reached the %s, retail gives it to the %s" % (case, up[0][0], expected))
                    if abs(up[0][2] - down[0][2] - hold) > SLACK_MS:
                        wrong.append("%s: keyup-keydown %.1f ms" % (case, up[0][2] - down[0][2]))
                if not wait_until(lambda: len(context.pages) == 2, WAIT_S, lambda: page.wait_for_timeout(50)):
                    wrong.append("%s: %d pages, not the page and its popup" % (case, len(context.pages)))
                for other in context.pages:
                    if other != page:
                        other.close()
    assert not wrong, "\n".join(wrong)
