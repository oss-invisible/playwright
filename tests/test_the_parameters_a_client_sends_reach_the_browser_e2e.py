"""The parameters and calls of Playwright's client whose effect is made by the browser, asked of a real one.

The driver's side of each is proved in `test_what_the_client_sends_is_served_or_refused.py` against a double of the engine. What a double cannot say is
what the engine and the injected script do with what they are handed: the tree of a page in frames (`aria_snapshot(mode="ai")`) and the refs that lead back into
it, the cookie store losing the cookies a filter chose and no other (a page reads the others vanishing and coming back), the console kept since the last document,
how long a click holds the button, the media query after `contrast`, the pseudo-element an expectation reads and the engine's answer about a node with no layout.
"""
from __future__ import annotations

import re
import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _servers import LocalServer
from invisible_playwright.sync_api import Error, TimeoutError, expect

pytestmark = pytest.mark.e2e

#: The cross-origin frame of the snapshot is this server under its other name, so it is another site and another process.
_SNAPSHOT = (
    "<!doctype html><body>"
    "<div id='box'><ul><li>outer<ul><li>middle<ul><li><button>Deep</button></li></ul></li></ul></li></ul></div>"
    "<iframe id='same' srcdoc=\"<button onclick='parent.postMessage(&quot;same&quot;, &quot;*&quot;)'>Same</button>\"></iframe>"
    "<iframe id='cross' src='http://localhost:%d/cross'></iframe>"
    "<script>window.got = []; addEventListener('message', e => got.push(e.data));</script>")
_CROSS = "<!doctype html><button onclick=\"parent.postMessage('cross', '*')\">Cross</button>"
_COOKIES = ["sess=1; Path=/", "keep=2; Path=/", "deep=3; Path=/sub", "hidden=4; Path=/; HttpOnly", "kept_long=5; Path=/; Max-Age=3600"]
_PAGES = {
    "/first": "<!doctype html><script>console.log('one');</script><script>throw new Error('boom-one');</script>",
    "/second": "<!doctype html><script>console.log('two');</script><script>throw new Error('boom-two');</script>",
    "/press": ("<!doctype html><script>window.at = {}; addEventListener('mousedown', e => at.down = e.timeStamp);"
               " addEventListener('mouseup', e => at.up = e.timeStamp);</script>"),
    "/hidden": "<!doctype html><button id='never' style='display:none'>Never</button>",
    "/pseudo": "<!doctype html><style>#a::before { content: 'hi'; }</style><p id='a'>x</p>",
    "/form": ("<!doctype html><button id='b' style='width:80px;height:40px'>B</button><input id='i' value='old'><input id='c' type='checkbox'>"
              "<div id='d' draggable='true'>from</div><div id='t' style='height:40px'>to</div>"
              "<script>window.seen = []; for (const type of ['mouseover', 'dblclick', 'input', 'change', 'drop'])"
              " addEventListener(type, e => seen.push(type + ':' + e.target.id), true);"
              " t.addEventListener('dragover', e => e.preventDefault());</script>"),
    "/cross": _CROSS,
}


class _Site(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        body = _SNAPSHOT % self.server.server_port if path == "/snapshot" else _PAGES.get(path, "<!doctype html><p>page</p>")
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        if path == "/cookies":
            for line in _COOKIES:
                self.send_header("Set-Cookie", line)
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="module")
def site():
    server = LocalServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_port
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def browser(firefox_binary):
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=4271, binary_path=firefox_binary, headless=True) as browser:
        yield browser


@pytest.fixture
def context(browser):
    context = browser.new_context()
    try:
        yield context
    finally:
        context.close()


def test_the_snapshot_for_ai_holds_every_frame_and_its_refs_lead_back_to_it(context, site):
    page = context.new_page()
    page.goto(site + "/snapshot", wait_until="load")
    for frame in ("#same", "#cross"):
        page.frame_locator(frame).get_by_role("button").wait_for()
    snapshot = page.aria_snapshot(mode="ai")
    refs = {}
    for name in ("Same", "Cross"):
        found = re.search(r'button "%s"[^\n]*\[ref=(f\d+e\d+)\]' % name, snapshot)
        assert found, "no ref of a frame for the button %r in the snapshot:\n%s" % (name, snapshot)
        refs[name] = found.group(1)
    assert refs["Same"].split("e")[0] != refs["Cross"].split("e")[0], "two frames share a number: %r" % refs
    for name in ("Same", "Cross"):
        page.locator("aria-ref=" + refs[name]).click()
    page.wait_for_function("window.got.length === 2")
    assert page.evaluate("window.got") == ["same", "cross"]


def test_a_locators_snapshot_is_strict_and_takes_depth_and_boxes(context, site):
    page = context.new_page()
    page.goto(site + "/snapshot", wait_until="load")
    box = page.locator("#box")
    assert "Deep" in box.aria_snapshot()
    assert "Deep" not in box.aria_snapshot(depth=1)
    assert re.search(r"\[box=\d", box.aria_snapshot(boxes=True))
    assert "[ref=e" in box.aria_snapshot(mode="ai")
    with pytest.raises(Error, match="strict mode violation"):
        page.locator("li").aria_snapshot()


def test_a_filtered_clear_cookies_takes_out_the_chosen_cookies_and_the_page_sees_no_other_change(context, site):
    """Playwright's `clear_cookies(name=, domain=, path=)`: the chosen cookies expire and the others are never touched. A page of this site hears every change of
    its own cookies through `cookieStore`, so a cookie taken out and put back would be heard."""
    page = context.new_page()
    page.goto(site + "/cookies", wait_until="load")
    page.evaluate("""() => { window.heard = []; cookieStore.addEventListener('change', e =>
        heard.push({changed: e.changed.map(c => c.name), deleted: e.deleted.map(c => c.name)})); }""")
    context.clear_cookies(name="sess")
    context.clear_cookies(path="/sub")
    context.clear_cookies(name=re.compile("^hidd"))
    page.evaluate("cookieStore.set('after', '1')")
    page.wait_for_function("window.heard.some(e => e.changed.includes('after'))")
    assert page.evaluate("window.heard") == [{"changed": [], "deleted": ["sess"]}, {"changed": ["after"], "deleted": []}]
    assert sorted(c["name"] for c in context.cookies()) == ["after", "keep", "kept_long"]
    assert sorted(part.split("=")[0] for part in page.evaluate("document.cookie").split("; ")) == ["after", "keep", "kept_long"]


def test_the_console_and_the_errors_are_kept_since_the_last_document(context, site):
    page = context.new_page()
    for path in ("/first", "/second"):
        with page.expect_event("pageerror"), page.expect_console_message(lambda m: m.text in ("one", "two")):
            page.goto(site + path)

    def said(**kw):
        return [m.text for m in page.console_messages(**kw) if m.text in ("one", "two")]

    def thrown(**kw):
        return [e.message for e in page.page_errors(**kw)]

    assert said() == ["two"]
    assert said(filter="since-navigation") == ["two"]
    assert said(filter="all") == ["one", "two"]
    assert thrown() == ["boom-two"]
    assert thrown(filter="all") == ["boom-one", "boom-two"]


def test_the_delay_of_a_mouse_click_is_how_long_the_button_is_held(context, site):
    page = context.new_page()
    page.goto(site + "/press")
    page.mouse.click(60, 60, delay=600)
    page.wait_for_function("window.at.up !== undefined")
    held = page.evaluate("window.at.up - window.at.down")
    assert held >= 550, "the button was held %.0f ms, not the 600 ms asked" % held


def test_scroll_into_view_of_a_node_with_no_layout_waits_until_the_timeout(context, site):
    """The engine refuses a node with no layout in its own words, and the call is asked again until the caller's timeout, as Playwright's: the error is the timeout."""
    page = context.new_page()
    page.goto(site + "/hidden")
    with pytest.raises(TimeoutError):
        page.locator("#never").scroll_into_view_if_needed(timeout=700)


def test_the_neutral_contrast_is_what_the_page_reads_and_another_is_refused_by_the_engine(browser, site):
    context = browser.new_context(contrast="no-preference")
    try:
        page = context.new_page()
        page.goto(site + "/")
        assert page.evaluate("matchMedia('(prefers-contrast: no-preference)').matches")
    finally:
        context.close()
    with pytest.raises(Error, match="cannot be set from the protocol"):
        browser.new_context(contrast="more")


def test_a_css_expectation_reads_the_pseudo_element(context, site):
    page = context.new_page()
    page.goto(site + "/pseudo")
    expect(page.locator("#a")).to_have_css("content", '"hi"', pseudo="before")
    expect(page.locator("#a")).not_to_have_css("content", '"hi"')


def test_a_double_click_of_the_mouse_and_a_cleared_field_are_done(context, site):
    """The client writes the name of these calls in the message (`title`), and the call is served all the same."""
    page = context.new_page()
    page.goto(site + "/form")
    box = page.locator("#b").bounding_box()
    page.mouse.dblclick(box["x"] + 10, box["y"] + 10)
    page.wait_for_function("window.seen.includes('dblclick:b')")
    page.locator("#i").clear()
    assert page.input_value("#i") == ""


def test_the_no_wait_after_the_client_still_takes_changes_nothing(context, site):
    """`no_wait_after` is a deprecated argument of these actions: the client writes it in the message and the action is done."""
    page = context.new_page()
    page.goto(site + "/form")
    page.hover("#b", no_wait_after=True)
    page.dblclick("#b", no_wait_after=True)
    page.fill("#i", "a", no_wait_after=True)
    page.type("#i", "b", no_wait_after=True)
    page.check("#c", no_wait_after=True)
    page.uncheck("#c", no_wait_after=True)
    page.drag_and_drop("#d", "#t", no_wait_after=True)
    handle = page.query_selector("#b")
    handle.hover(no_wait_after=True)
    handle.dblclick(no_wait_after=True)
    assert page.input_value("#i") == "ab"
    assert not page.is_checked("#c")
    seen = page.evaluate("window.seen")
    assert seen.count("dblclick:b") == 2, seen
    assert {"mouseover:b", "change:c", "drop:t"} <= set(seen), seen


@pytest.mark.parametrize("polling", [50, "raf"])
def test_wait_for_function_takes_the_polling_it_is_given(context, site, polling):
    page = context.new_page()
    page.goto(site + "/")
    # Truthy the third time it is asked: the wait has to poll, and no timer of the page takes part.
    third = "() => (window.asked = (window.asked || 0) + 1) > 2 && window.asked"
    assert page.wait_for_function(third, polling=polling).json_value() == 3


def test_a_fulfilled_route_gives_the_page_the_json_and_the_content_type_asked(context, site):
    context.route("**/made.json", lambda route: route.fulfill(json={"a": 1}))
    context.route("**/made.css", lambda route: route.fulfill(body="p {}", content_type="text/css"))
    page = context.new_page()
    page.goto(site + "/")
    read = "url => fetch(url).then(async r => [r.headers.get('content-type'), await r.text()])"
    assert page.evaluate(read, "/made.json") == ["application/json", '{"a": 1}']
    assert page.evaluate(read, "/made.css") == ["text/css", "p {}"]
