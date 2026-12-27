"""Probe, never merged: the page of the fullscreen test, with and without a record of what it hears, read at once and later.

Every case prints what it read and fails on purpose, so that the lines are in the log.
"""
import http.server
import json
import threading

import pytest

from _servers import LocalServer
from _waits import watch
from _window_sessions import launch
from test_fullscreen_without_wm_e2e import HOW, PAGE

RECORD = (b"<script>window.seen = [];"
          b"const note = what => seen.push(Math.round(performance.now()) + ' ' + what);"
          b"for (const t of ['pointerdown','mousedown','mouseup','click'])"
          b" addEventListener(t, e => note(t + ' ' + e.target.id + ' ' + e.clientX + ',' + e.clientY + ' ' + navigator.userActivation.isActive), true);"
          b"for (const t of ['fullscreenchange','fullscreenerror']) document.addEventListener(t, () => note(t));"
          b"addEventListener('resize', () => note('resize ' + innerWidth + 'x' + innerHeight));"
          b"</script>")

STATE = "() => [innerWidth, innerHeight, mozInnerScreenY, document.fullscreenElement !== null, window.seen || null]"


@pytest.mark.e2e
@pytest.mark.parametrize("later", [0, 3000], ids=["at-once", "later"])
@pytest.mark.parametrize("record", [False, True], ids=["test-page", "recorded"])
def test_probe_fullscreen_as_the_test(firefox_binary, record, later):
    body = PAGE.replace(b"</body>", RECORD + b"</body>") if record else PAGE

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    pin = {"screen.width": 1600, "screen.height": 900, "screen.dpr": 1.0}
    lines = []
    with LocalServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with launch(firefox_binary, extra_prefs=None, pin=pin, headless=True) as browser:
                page = browser.new_page()
                page.goto("http://127.0.0.1:%d/" % server.server_address[1])
                page.mouse.move(90, 40)
                page.mouse.click(100, 40)
                if later:
                    page.wait_for_timeout(later)
                answered = watch(lambda: page.evaluate(HOW), lambda how: how[0] is not None, 8, lambda: page.wait_for_timeout(100))
                lines.append("answered=%s history=%s" % (answered.ok, answered.render()))
                lines.append("state=%s" % json.dumps(page.evaluate(STATE)))
        finally:
            server.shutdown()
    pytest.fail("\n".join("PROBEFS record=%s later=%s %s" % (record, later, line) for line in lines))
