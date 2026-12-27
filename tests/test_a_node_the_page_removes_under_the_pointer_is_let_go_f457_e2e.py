"""A node the page removes from the document while the pointer is on it is let go, as on stock Firefox (F457).

The browser remembers which element a press was made on and which element the pointer was last over. Those records held the nodes of the page, so a button
the page removed on ``mousedown``, or an element it removed under the pointer, stayed alive for as long as the next press or move did not replace the record.
A page reads that with a ``WeakRef`` after a collection; in stock Firefox both nodes are gone.

The reading is the page's own: two ``page.request_gc()`` and then ``deref()`` on a ``WeakRef`` taken before the events. A third element, removed and kept by
the page, reads as alive on both browsers, so the reading does see a node that something holds. No input of the system is needed: what is read is what the
browser holds, not how the input was made.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import OwnDisplay, stock_client

pytestmark = pytest.mark.e2e

# The script keeps no strong reference to the nodes but the one of ``window.kept``: each node has its listener on itself and is made inside a function.
PAGE = b"""<!doctype html><meta charset="utf-8"><title>nodes</title>
<style>button, div.spot { position: fixed; left: 100px; width: 200px; height: 60px; }</style>
<body><script>
window.refs = {};
window.seen = {};
(function () {
  function add(tag, top, name) {
    const node = document.createElement(tag);
    node.className = "spot";
    node.style.top = top + "px";
    node.textContent = name;
    document.body.appendChild(node);
    window.refs[name] = new WeakRef(node);
    return node;
  }
  add("button", 100, "press").addEventListener("mousedown", function () { window.seen.press = true; this.remove(); });
  add("div", 200, "hover").addEventListener("mousemove", function () { window.seen.hover = true; this.remove(); });
  const held = add("div", 300, "held");
  held.remove();
  window.kept = held;
})();
</script></body>
"""

READ = """() => ({seen: window.seen,
    alive: Object.fromEntries(Object.entries(window.refs).map(([name, ref]) => [name, ref.deref() !== undefined]))})"""


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def _reading(browser, base):
    context = browser.new_context()
    try:
        page = context.new_page()
        page.goto(base)
        page.mouse.click(200, 130)
        page.mouse.move(200, 230)
        page.request_gc()
        page.request_gc()
        return page.evaluate(READ)
    finally:
        context.close()


def test_a_node_the_page_removes_under_the_pointer_is_let_go_as_on_stock(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    server = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/" % server.server_address[1]
    try:
        def on_stock():
            with stock_client()() as p, OwnDisplay() as display:
                browser = p.firefox.launch(headless=False, env=display.environ())
                try:
                    return _reading(browser, base)
                finally:
                    browser.close()

        stock = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            ours = _reading(browser, base)
    finally:
        server.shutdown()
        server.server_close()
    let_go = {"seen": {"press": True, "hover": True}, "alive": {"press": False, "hover": False, "held": True}}
    assert stock == let_go, "broken control: stock read %r" % (stock,)
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
