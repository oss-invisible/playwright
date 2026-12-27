"""Probe, never merged: what the retail Firefox 162.0.2 (and 159.0) answer to requestFullscreen on an X display with no window manager. It always fails: the record is the message."""
from __future__ import annotations

import http.server
import json
import os
import shutil
import subprocess
import threading
import time

import pytest

from _retail_reference import RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _waits import wait_until, watch
from _window_sessions import DEADLINE_S
from test_fullscreen_without_wm_e2e import HOW, PAGE

pytestmark = pytest.mark.e2e

CLICKED_PAGE = PAGE.replace(b"addEventListener('click', () => {", b"addEventListener('click', () => { window.__clicked = {active: navigator.userActivation.isActive};")

READ = """() => ({
  how: [window.__how, window.__error], order: window.__order, clicked: window.__clicked || null,
  inner: [innerWidth, innerHeight], screen: [screen.width, screen.height], enabled: document.fullscreenEnabled,
  displayModeFullscreen: matchMedia('(display-mode: fullscreen)').matches,
  fullscreenElement: document.fullscreenElement !== null,
})"""

TWO_FRAMES = "return new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(true))));"


@pytest.fixture
def clicked_url():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(CLICKED_PAGE)))
            self.end_headers()
            self.wfile.write(CLICKED_PAGE)

        def log_message(self, *args):
            pass

    with LocalServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield "http://127.0.0.1:%d/" % server.server_address[1]
        finally:
            server.shutdown()


def _window_manager(session):
    """What the root window of the session's display says of a window manager; None when the job has no xprop."""
    if not shutil.which("xprop"):
        return None
    env = session._display.environ(dict(os.environ))
    return subprocess.run(["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"], env=env, capture_output=True, text=True, timeout=30).stdout.strip()


def _record(executable, url):
    with RetailSession(executable, 1.0) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        before = driver.eval("(%s)()" % READ)
        driver.click(100, 40)
        delivered = wait_until(lambda: driver.eval("window.__clicked || null") is not None, DEADLINE_S, lambda: driver.wait_for_timeout(50))
        session.call("content", "WebDriver:ExecuteScript", {"script": TWO_FRAMES, "args": []})
        at_two_frames = driver.eval("(%s)()" % READ)
        started = time.monotonic()
        answered = watch(lambda: driver.eval("(%s)()" % HOW), lambda how: how[0] is not None, DEADLINE_S, lambda: driver.wait_for_timeout(100))
        later = driver.eval("(%s)()" % READ)
        build = driver.chrome.script("return JSON.stringify([Services.appinfo.version, Services.appinfo.appBuildID, Services.wm.getMostRecentWindow('navigator:browser').fullScreen]);")
        return {"build": build, "wm": _window_manager(session), "delivered": delivered, "before_inner": before["inner"], "at_two_frames": at_two_frames,
                "answered": answered.ok, "watched_s": round(time.monotonic() - started, 1), "later": later}


def test_what_stock_answers_with_no_window_manager(clicked_url):
    records = {"162": _record(retail_executable(), clicked_url)}
    old = os.environ.get("INVPW_RETAIL_159")
    if old:
        records["159"] = _record(old, clicked_url)
    raise AssertionError("PROBE RECORD " + json.dumps(records, separators=(",", ":")))
