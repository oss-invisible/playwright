"""Probe, never merged: what a click on a button that asks for fullscreen does, with no window manager.

Prints what the page heard and what the window says, per engine state, and fails on purpose so that the lines are in the log.
"""
import http.server
import json
import threading

import pytest

from _servers import LocalServer
from _window_sessions import launch
from test_probe_chrome_ui_e2e import probed_engine  # noqa: F401

PAGE = """data:text/html,<body style='margin:0'><button id=go style='position:fixed;left:20px;top:20px;width:160px;height:40px;margin:0'>fs</button><script>
window.seen = [];
const note = (what) => seen.push(Math.round(performance.now()) + ' ' + what);
for (const t of ['pointerdown','mousedown','mouseup','click'])
  addEventListener(t, e => note(t + ' ' + (e.target.id || e.target.localName) + ' ' + e.clientX + ',' + e.clientY + ' s' + e.screenX + ',' + e.screenY + ' activation=' + navigator.userActivation.isActive), true);
for (const t of ['fullscreenchange','fullscreenerror']) document.addEventListener(t, () => note(t));
addEventListener('resize', () => note('resize ' + innerWidth + 'x' + innerHeight));
document.getElementById('go').addEventListener('click', () => {
  document.documentElement.requestFullscreen().then(() => note('promise resolved'), e => note('promise rejected ' + e));
});
</script>"""

STATE = """() => ({inner: [innerWidth, innerHeight], outer: [outerWidth, outerHeight], at: [screenX, screenY],
  moz: [mozInnerScreenX, mozInnerScreenY], screen: [screen.width, screen.height], focus: document.hasFocus(),
  visible: document.visibilityState, mode: matchMedia('(display-mode: fullscreen)').matches,
  element: document.fullscreenElement !== null, seen: window.seen})"""


def _chrome(page):
    try:
        page.go_forward()
    except Exception as error:
        text = str(error)
    else:
        return "the engine did not answer the probe"
    if "PROBE " not in text:
        return text[:200]
    return text.split("PROBE ", 1)[1].split(" PROBEEND", 1)[0]


@pytest.mark.e2e
@pytest.mark.skip(reason="read once")
@pytest.mark.parametrize("probe", [False, True], ids=["engine-as-built", "engine-with-probe"])
@pytest.mark.parametrize("engine_on", [True, False], ids=["on", "off"])
def test_probe_fullscreen(firefox_binary, probed_engine, engine_on, probe):
    extra = None if engine_on else {"zoom.stealth.fpp.hw_seed": 0}
    pin = {"screen.width": 1600, "screen.height": 900, "screen.dpr": 1.0}
    binary = probed_engine if probe else firefox_binary
    lines = []
    with launch(binary, extra_prefs=extra, pin=pin, headless=True) as browser:
        page = browser.new_page()
        page.goto(PAGE)
        page.wait_for_timeout(1000)
        lines.append("before page=%s" % json.dumps(page.evaluate(STATE)))
        if probe:
            lines.append("before chrome=%s" % _chrome(page))
        page.mouse.move(90, 40)
        page.mouse.click(100, 40)
        for wait in (200, 2000, 8000):
            page.wait_for_timeout(wait)
            lines.append("+%dms page=%s" % (wait, json.dumps(page.evaluate(STATE))))
            if probe:
                lines.append("+%dms chrome=%s" % (wait, _chrome(page)))
    pytest.fail("\n".join("PROBEFS on=%s probe=%s %s" % (engine_on, probe, line) for line in lines))


class _Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.split("data:text/html,", 1)[1].encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.mark.e2e
@pytest.mark.parametrize("wait", [0, 150, 1000], ids=["at-once", "after-150ms", "after-1s"])
def test_probe_fullscreen_served(firefox_binary, wait):
    pin = {"screen.width": 1600, "screen.height": 900, "screen.dpr": 1.0}
    lines = []
    with LocalServer(("127.0.0.1", 0), _Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with launch(firefox_binary, extra_prefs=None, pin=pin, headless=True) as browser:
                page = browser.new_page()
                page.goto("http://127.0.0.1:%d/" % server.server_address[1])
                if wait:
                    page.wait_for_timeout(wait)
                page.mouse.move(90, 40)
                page.mouse.click(100, 40)
                page.wait_for_timeout(3000)
                lines.append("first %s" % json.dumps(page.evaluate(STATE)))
                page.mouse.click(100, 40)
                page.wait_for_timeout(3000)
                lines.append("second %s" % json.dumps(page.evaluate(STATE)))
        finally:
            server.shutdown()
    pytest.fail("\n".join("PROBEFS served wait=%s %s" % (wait, line) for line in lines))
