"""A click on an element the page changes while it is pressed is reported as what it did (F399).

A page replaces its button on the ``mousedown`` of that button, opens a menu on the press that turns the pointer events of the whole page off, or draws its
button again while the button is held. A person's press does its job in the first two, and clicks the new button after the third; the client said
``ActionMissed``. A veil the page brings down on its own while the button is held is still a miss: the button was not clicked.

Each page keeps its own record of the events it had, so what is read is what a site reads. Where a single press does the job, the record is compared with
stock Firefox driven by the stock client. The changes made while the button is held are made two frames after the press, never after a time, and the hold
(``delay``) is long beside them.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import OwnDisplay, stock_client

pytestmark = pytest.mark.e2e

HEAD = """<!doctype html><meta charset="utf-8"><title>press</title>
<style>button { position: fixed; left: 100px; top: 100px; width: 200px; height: 60px; }</style>
<body><script>
window.log = [];
["pointerdown", "mousedown", "pointerup", "mouseup", "click"].forEach(function (type) {
  window.addEventListener(type, function (event) { window.log.push(type + " " + (event.target.id || event.target.localName)); }, true);
});
function button() {
  const node = document.createElement("button");
  node.id = node.textContent = "go";
  document.body.appendChild(node);
  return node;
}
// After the rendering that follows the press: the second frame, and a task behind what that rendering queued.
function afterThePressIsShown(change) {
  requestAnimationFrame(function () { requestAnimationFrame(function () { setTimeout(change, 0); }); });
}
"""

REPLACED = """
const first = button();
first.addEventListener("mousedown", function () { first.remove(); button(); });
"""

MENU = """
const trigger = button();
trigger.addEventListener("pointerdown", function (event) {
  if (document.getElementById("menu")) return;
  const menu = document.createElement("div");
  menu.id = "menu";
  menu.style.cssText = "position:fixed;left:100px;top:200px;width:200px;height:100px;pointer-events:auto";
  document.body.appendChild(menu);
  document.body.style.pointerEvents = "none";
  if (location.pathname === "/menu-that-prevents") event.preventDefault();
});
"""

REDRAWN = """
const first = button();
first.addEventListener("mousedown", function () { afterThePressIsShown(function () { first.remove(); button(); }); });
"""

VEILED = """
button().addEventListener("mousedown", function () {
  afterThePressIsShown(function () {
    const veil = document.createElement("div");
    veil.id = "veil";
    veil.style.cssText = "position:fixed;inset:0";
    document.body.appendChild(veil);
  });
});
"""

PAGES = {"/replaced": REPLACED, "/menu": MENU, "/menu-that-prevents": MENU, "/redrawn": REDRAWN, "/veiled": VEILED}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        script = PAGES.get(self.path)
        body = (HEAD + script + "</script></body>").encode() if script else b""
        self.send_response(200 if script else 404)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def base():
    server = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _click(browser, url, **options):
    """What the click raised (None when it was done) and what the page saw of it."""
    context = browser.new_context()
    try:
        page = context.new_page()
        page.goto(url)
        raised = None
        try:
            page.click("#go", **options)
        except Exception as exc:  # the class is the client's own; the message is read by the caller
            raised = str(exc)
        return raised, page.evaluate("() => window.log")
    finally:
        context.close()


def _ours(firefox_binary, url, **options):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False) as browser:
        return _click(browser, url, **options)


def _stock(url):
    def run():
        with stock_client()() as p, OwnDisplay() as display:
            browser = p.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=_reference_profile.prefs())
            try:
                return _click(browser, url)
            finally:
                browser.close()

    return in_a_thread_of_its_own(run)


@pytest.mark.parametrize("path", ["/replaced", "/menu", "/menu-that-prevents"])
def test_a_press_that_does_its_job_is_done_as_on_stock(firefox_binary, base, path):
    stock_raised, stock_log = _stock(base + path)
    assert stock_raised is None and "pointerdown go" in stock_log and "click go" not in stock_log, \
        "broken control: stock raised %r and the page saw %r" % (stock_raised, stock_log)
    raised, log = _ours(firefox_binary, base + path)
    assert raised is None, "ours raised %r; the page saw %r, and on stock %r" % (raised, log, stock_log)
    assert log == stock_log, "ours %r, stock %r" % (log, stock_log)


def test_a_button_drawn_again_while_it_is_held_is_pressed_again_and_clicked_once(firefox_binary, base):
    raised, log = _ours(firefox_binary, base + "/redrawn", delay=500)
    assert raised is None, "raised %r; the page saw %r" % (raised, log)
    seen = {entry: log.count(entry) for entry in ("mousedown go", "click go")}
    assert seen == {"mousedown go": 2, "click go": 1}, "the page saw %r" % (log,)


def test_a_veil_brought_down_while_the_button_is_held_is_still_a_miss(firefox_binary, base):
    raised, log = _ours(firefox_binary, base + "/veiled", delay=1000)
    seen = {entry: log.count(entry) for entry in ("mousedown go", "mouseup veil", "click go")}
    assert seen == {"mousedown go": 1, "mouseup veil": 1, "click go": 0}, "broken control: the page saw %r" % (log,)
    assert raised is not None and "did not reach the element" in raised, "raised %r; the page saw %r" % (raised, log)
