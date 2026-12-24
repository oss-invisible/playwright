"""A popup window takes the focus, and gives it back when it closes, while a window of another application is in front of the desktop.

On retail Firefox the user presses in the window that is in front, so the popup it opens is activated: the popup hears ``focus``, the
opener ``blur``, a key let go then reaches the popup, and closing it gives the focus back to the opener. Our browser declares the same
(``zoom.stealth.focus.ignore_os_deactivation``), so what a page hears does not depend on which application of the host is in front.

Red on the engine where ``nsWindow::CanTakeFocus`` (widget/windows) reads the foreground window of the host: the popup is shown without
being activated. Windows only: that function and the foreground window of a desktop are Windows'. ``wall_clock``: a desktop has one
foreground window, and this test takes it from whatever else runs on it.
"""
from __future__ import annotations

import sys
import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _foreign_window import foreign_window
from _servers import LocalServer
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

ROUNDS = 3
WAIT_S = 15.0

PAGE = b"""<!doctype html><meta charset=utf-8><title>opener</title><button id=b>open</button>
<script>
window.__keys = [];
window.__popup = 'popup';
function listen(w, name) {
  const note = e => window.__keys.push([name, e.type]);
  // Enter alone: the other application sends a key of its own to take the front.
  w.addEventListener('keyup', e => { if (e.key === 'Enter') note(e); }, true);
  // The focus and blur of the window itself, not of an element in it.
  for (const type of ['focus', 'blur'])
    w.addEventListener(type, e => { if (e.target === w) note(e); }, true);
}
listen(window, 'opener');
document.getElementById('b').addEventListener('keydown', e => {
  if (e.key !== 'Enter' || e.repeat) return;
  e.preventDefault();
  listen(window.open('', '_blank', 'width=300,height=200'), window.__popup);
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


@pytest.mark.skipif(sys.platform != "win32", reason="the foreground window of the desktop is Windows'")
def test_a_popup_takes_the_focus_and_gives_it_back_behind_no_strangers_window(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    wrong = []
    with foreign_window() as other_application, InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=False,
                                                                   humanize=False) as browser:
        context = browser.new_context()
        page = context.new_page()
        page.goto(site)

        def heard(who, type_, case):
            if wait_until(lambda: [who, type_] in page.evaluate("window.__keys"), WAIT_S, lambda: page.wait_for_timeout(50)):
                return True
            wrong.append("%s: the %s heard no %s: %r" % (case, who, type_, page.evaluate("window.__keys")))
            return False

        for round_ in range(ROUNDS):
            case = "round %d" % round_
            page.bring_to_front()
            page.evaluate("document.getElementById('b').focus(); window.__keys = [];")
            other_application.front()
            page.keyboard.down("Enter")
            focused = heard("popup", "focus", case)
            heard("opener", "blur", case)
            page.keyboard.up("Enter")
            if focused and heard("popup", "keyup", case):
                ups = [k[0] for k in page.evaluate("window.__keys") if k[1] == "keyup"]
                if ups != ["popup"]:
                    wrong.append("%s: the keyup reached %r" % (case, ups))
            page.evaluate("window.__keys = []")
            other_application.front()
            for other in context.pages:
                if other != page:
                    other.close()
            if focused:
                heard("opener", "focus", case)

        # Two popups, the opener brought to the front between them: the close of the second one gives the focus back to the opener, not to the first popup.
        def open_popup(name):
            page.evaluate("name => { window.__popup = name; document.getElementById('b').focus(); window.__keys = []; }", name)
            other_application.front()
            page.keyboard.press("Enter")
            return heard(name, "focus", "two popups")

        page.bring_to_front()
        if open_popup("first"):
            page.evaluate("window.__keys = []")
            page.bring_to_front()
            heard("opener", "focus", "two popups, the opener brought to the front")
            before = list(context.pages)
            if open_popup("second"):
                page.evaluate("window.__keys = []")
                other_application.front()
                for other in context.pages:
                    if other not in before:
                        other.close()
                heard("opener", "focus", "two popups, the second one closed")
                if ["first", "focus"] in page.evaluate("window.__keys"):
                    wrong.append("two popups, the second one closed: the first popup took the focus: %r" % page.evaluate("window.__keys"))
        for other in context.pages:
            if other != page:
                other.close()
    assert not wrong, "\n".join(wrong)
