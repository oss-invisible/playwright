"""An element out of view is brought into view with the wheel, as a person does it.

**Why this file exists.** A click, a hover or a check on an element out of view scrolled the page, or the box that hides
it, with no `wheel` event: a page that listens for both reads a scroll that no mouse made. With a hand (`humanize`) the
pointer now goes over what has to scroll and the wheel turns until the element shows.

**What is held to the engine's own scroll, as before:** what a wheel does not move (`overflow: hidden`, a page that cancels
the wheel), what is already in view, and everything with `humanize=False`. The action has to succeed in every one of them.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

TARGET = "<input type=checkbox id=x style='width:40px;height:40px;margin:0;display:block'>"

# What the page reads: the trusted turns of the wheel and what reached the target.
LISTEN = """<script>
window.turns = 0;
window.seen = [];
addEventListener('wheel', e => { if (e.isTrusted) turns++; }, {capture: true, passive: true});
for (const type of ['click', 'mouseover'])
  x.addEventListener(type, e => e.isTrusted && seen.push(type));
</script>"""


def _document(body, extra=""):
    return "<!doctype html><meta charset=utf-8><body style='margin:0'>" + body + LISTEN + extra


def _spacer(height):
    return "<div style='height:%dpx'></div>" % height


def _box(overflow, inner):
    return "<div style='height:200px;width:300px;overflow:%s'>%s%s%s</div>" % (overflow, _spacer(900), inner, _spacer(600))


PAGE = _document(_spacer(2500) + TARGET + _spacer(800))
CANCELLED = _document(_spacer(2500) + TARGET + _spacer(800),
                      "<script>addEventListener('wheel', e => e.preventDefault(), {passive: false});</script>")
#: What the wheel brings into view: each page, and whether the element is in a frame.
TURNED = {
    "page": False,
    "box": False,
    "box-below-the-fold": False,
    "cancelled": False,
    "same-site-frame": True,
    "other-site-frame": True,
}
#: What it leaves to the engine, or to nothing: the page reads no turn.
NOT_TURNED = {"overflow-hidden": False, "in-view": False}

ACTIONS = {
    "click": (lambda x: x.click(), "click"),
    "hover": (lambda x: x.hover(), "mouseover"),
    "check": (lambda x: x.check(), "click"),
}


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
    routes["/page"] = PAGE
    routes["/cancelled"] = CANCELLED
    routes["/box"] = _document(_box("auto", TARGET) + _spacer(3000))
    routes["/box-below-the-fold"] = _document(_spacer(1500) + _box("auto", TARGET) + _spacer(800))
    routes["/overflow-hidden"] = _document(_box("hidden", TARGET))
    routes["/in-view"] = _document(TARGET + _spacer(3000))
    for name, origin in (("same-site-frame", first), ("other-site-frame", other)):
        routes["/" + name] = ("<!doctype html><body style='margin:0'><iframe id=f src='%s/page' "
                              "style='width:500px;height:300px;border:0'></iframe>" % origin)
    yield first
    for server in servers:
        server.shutdown()
        server.server_close()


def _read(page, site, layout, in_frame, act):
    """What the document of the target read, after one action on a fresh load of `layout`."""
    page.goto("%s/%s" % (site, layout))
    owner = page.frame_locator("#f") if in_frame else page
    act(owner.locator("#x"))
    return owner.locator("body").evaluate(
        "() => ({turns: window.turns, seen: window.seen, page: window.scrollY})")


def _page(browser):
    return browser.new_context().new_page()


@pytest.mark.e2e
def test_the_wheel_turns_for_what_is_out_of_view_and_only_then(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    wrong = {}
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=True) as browser:
        page = _page(browser)
        for layout, in_frame in {**TURNED, **NOT_TURNED}.items():
            for name, (act, wanted) in ACTIONS.items():
                read = _read(page, site, layout, in_frame, act)
                if wanted not in read["seen"] or bool(read["turns"]) != (layout in TURNED):
                    wrong[layout, name] = read
                # A box in view takes the wheel: the page around it stays where it is.
                elif layout == "box" and read["page"] != 0:
                    wrong[layout, name] = read
    assert not wrong, wrong


#: The roads that run a loop of their own, not the walk's: `steps` is the caller's path, and `modifiers` runs the
#: action's loop once before the keys go down.
OWN_LOOP = {
    "steps": lambda x: x.click(steps=5),
    "modifiers": lambda x: x.click(modifiers=["Shift"]),
}


@pytest.mark.e2e
def test_a_road_with_a_loop_of_its_own_turns_the_wheel_before_the_press(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    wrong = {}
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=True) as browser:
        page = _page(browser)
        for layout in ("page", "box", "other-site-frame"):
            for name, act in OWN_LOOP.items():
                page.goto("%s/%s" % (site, layout))
                owner = page.frame_locator("#f") if TURNED[layout] else page
                body = owner.locator("body")
                body.evaluate("() => x.addEventListener('mousedown', () => window.before = window.turns)")
                act(owner.locator("#x"))
                read = body.evaluate("() => ({before: window.before, seen: window.seen})")
                if "click" not in read["seen"] or not read["before"]:
                    wrong[layout, name] = read
    assert not wrong, wrong


@pytest.mark.e2e
def test_without_a_hand_no_wheel_turns(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    wrong = {}
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False) as browser:
        page = _page(browser)
        for layout, in_frame in TURNED.items():
            read = _read(page, site, layout, in_frame, ACTIONS["click"][0])
            if "click" not in read["seen"] or read["turns"]:
                wrong[layout] = read
    assert not wrong, wrong
