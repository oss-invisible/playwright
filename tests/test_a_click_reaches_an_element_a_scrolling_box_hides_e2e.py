"""A click, a hover or a check reaches an element that a scrolling box hides.

**Why this file exists.** An element scrolled out of a box with `overflow: auto`,
`scroll` or `hidden` can have coordinates inside the window while the box does not
show it. The engine and the core looked only at the window: they saw the element
"in view", did not scroll, and the click landed on whatever was painted there
until it timed out. Gecko's own scroll, the one a focus or a find uses, walks
every scrolling box up to the top document.

The negative control is the other half: an element that its box does show is left
where it is, with no `scroll` event anywhere, as for a person who sees it.

Known-bad input: the engine before firefox-78, where every hidden case times out.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

TARGET = "<input type=checkbox id=x style='width:40px;height:40px;margin:0'>"

# Records what the page sees: trusted clicks and pointer entries on the target,
# and every scroll of the document or of any box.
LISTEN = """
window.seen = [];
window.scrolls = 0;
addEventListener('scroll', () => scrolls++, true);
for (const type of ['click', 'mouseover'])
  x.addEventListener(type, e => e.isTrusted && seen.push(type));
"""


def _column(inner, overflow, extra=""):
    return ("<div style='height:100px;width:300px;overflow:%s;%s'>"
            "<div style='height:500px'></div>%s<div style='height:500px'></div></div>"
            % (overflow, extra, inner))


def _row(inner):
    return ("<div style='width:100px;height:60px;overflow:auto;white-space:nowrap'>"
            "<div style='display:inline-block;width:500px;height:1px'></div>%s"
            "<div style='display:inline-block;width:500px;height:1px'></div></div>" % inner)


def _document(body):
    return "<!doctype html><meta charset=utf-8><body style='margin:0'>" + body


def _plain(box):
    return _document(box + "<script>" + LISTEN + "</script>")


def _shadow(box):
    return _document(
        "<div id=host></div><script>"
        "const root = host.attachShadow({mode: 'open'});"
        "root.innerHTML = " + json.dumps(box) + ";"
        "const x = root.getElementById('x');" + LISTEN + "</script>")


HIDDEN = {
    "overflow-auto": _plain(_column(TARGET, "auto")),
    "overflow-scroll": _plain(_column(TARGET, "scroll")),
    "overflow-hidden": _plain(_column(TARGET, "hidden")),
    "horizontal": _plain(_row(TARGET)),
    "two-boxes": _plain(_column(_column(TARGET, "auto"), "auto")),
    "shadow-root": _shadow(_column(TARGET, "auto")),
    "smooth": _plain(_column(TARGET, "auto", "scroll-behavior:smooth")),
}

# The box cuts the target below its first 15 px, so its centre is hidden. Inside an iframe scaled to a half, a point given in
# the top document's pixels falls in the shown strip and reads as "in view".
PARTLY = _plain("<div style='height:100px;width:300px;overflow:hidden'><div style='height:85px'></div>"
                + TARGET.replace("margin:0", "margin:0;display:block") + "<div style='height:500px'></div></div>")

SHOWN = _plain("<div style='height:100px;width:300px;overflow:auto'>%s"
               "<div style='height:500px'></div></div><div style='height:3000px'></div>" % TARGET)


@pytest.fixture(scope="module")
def site():
    """Two origins, so a frame can be of the same site or of another one."""
    routes = {}
    servers = []

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, *args):
            pass

        def do_GET(self):
            body = routes.get(self.path, "").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    for _ in range(2):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    first = "http://127.0.0.1:%d" % servers[0].server_address[1]
    other = "http://localhost:%d" % servers[1].server_address[1]
    for name, html in HIDDEN.items():
        routes["/" + name] = html
    routes["/shown"] = SHOWN
    routes["/partly"] = PARTLY
    routes["/scaled-frame"] = _document(
        "<iframe id=f src='%s/partly' style='width:400px;height:200px;border:0;transform:scale(.5);"
        "transform-origin:0 0'></iframe>" % first)
    for name, origin in (("same-site-frame", first), ("other-site-frame", other)):
        routes["/" + name] = _document(
            "<iframe id=f src='%s/overflow-auto' style='width:400px;height:200px;border:0'>"
            "</iframe>" % origin)
    yield first
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def page(firefox_binary, engine_at_least):
    engine_at_least("firefox-78")
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary,
                             humanize=False, headless=True) as browser:
        page = browser.new_context().new_page()
        page.set_default_timeout(15000)
        page.set_default_navigation_timeout(30000)
        yield page


def _locator(page, layout):
    if layout.endswith("-frame"):
        return page.frame_locator("#f").locator("#x"), page.frame_locator("#f").locator("body")
    return page.locator("#x"), page.locator("body")


ACTIONS = {
    "click": (lambda x: x.click(), "click"),
    "hover": (lambda x: x.hover(), "mouseover"),
    "check": (lambda x: x.check(), "click"),
    "element-handle-click": (lambda x: x.element_handle().click(), "click"),
    "force-click": (lambda x: x.click(force=True), "click"),
}


@pytest.mark.e2e
@pytest.mark.parametrize("layout", list(HIDDEN) + ["same-site-frame", "other-site-frame", "scaled-frame"])
def test_every_action_reaches_the_hidden_element(page, site, layout):
    missed = {}
    for name, (act, wanted) in ACTIONS.items():
        page.goto("%s/%s" % (site, layout))
        x, body = _locator(page, layout)
        try:
            act(x)
        except Exception as error:  # every action is tried, the report names each one that failed
            missed[name] = str(error).splitlines()[0]
            continue
        seen = body.evaluate("() => window.seen")
        if wanted not in seen:
            missed[name] = "the element saw %r" % (seen,)
    assert not missed, missed


@pytest.mark.e2e
def test_an_element_its_box_shows_is_not_scrolled(page, site):
    page.goto(site + "/shown")
    x = page.locator("#x")
    x.scroll_into_view_if_needed()
    x.hover()
    x.click()
    state = page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() =>"
        " done({seen: window.seen, scrolls: window.scrolls, top: document.querySelector('div').scrollTop,"
        " page: window.scrollY}))))")
    assert "click" in state["seen"], state
    assert (state["scrolls"], state["top"], state["page"]) == (0, 0, 0), state


# The case as it was reported: a list of 40 rows in a box 160 px high, the default humanize, the default context.
MENU = ("<!doctype html><ul id=menu style='height:160px; overflow:auto; margin:0'>%s</ul>"
        % "".join("<li style='height:28px'>Item %d</li>" % i for i in range(1, 41)))


@pytest.mark.e2e
def test_an_item_of_a_scrolling_list_is_scrolled_to_and_clicked(firefox_binary, engine_at_least):
    engine_at_least("firefox-78")
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.set_content(MENU)
        page.evaluate(
            "() => { window.clicked = [];"
            " menu.addEventListener('click', e => e.isTrusted && clicked.push(e.target.textContent)); }")
        item = page.get_by_text("Item 15", exact=True)
        item.scroll_into_view_if_needed()
        assert page.locator("#menu").evaluate("m => m.scrollTop") > 0
        item.click()
        assert page.evaluate("() => window.clicked") == ["Item 15"]
