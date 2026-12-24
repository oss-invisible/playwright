"""A pointer action whose point is covered at the first scroll still lands, as with Playwright's own Firefox.

The scroll before an action moves only the axis that is out of view. A point that is in view but under something (a fixed header, an overlay scrollbar) is
then the same point on every attempt. Playwright's server answers by taking the whole element to the end, the centre and the start on the attempts that
follow (`_retryPointerAction`). Its own suite has the case of a very large button clicked at an offset (tests/async/test_click.py,
`test_click_a_very_large_button_with_offset`), where the offset falls under the scrollbar.

The same steps run on stock Firefox with stock Playwright and on ours, one after the other, and what the page saw is compared. A page that replaced
`Element.prototype.scrollIntoView` is not called, on either.
"""
from __future__ import annotations

import asyncio
import contextlib
import http.server
import threading

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

VIEWPORT = {"width": 1920, "height": 947}
#: A PC with a touch screen, for `tap`: the default persona declares none.
TOUCH_PC = {"hardware.max_touch_points": 5}
REPLACED = "<script>Element.prototype.scrollIntoView = function () { window.called = true; };</script>"
BIG = (
    "<!DOCTYPE html><body>" + REPLACED + "<button style='border-width:8px;width:2000px;height:2000px'"
    " onclick=\"window.seen = ['click', event.offsetX, event.offsetY]\">Click target</button></body>"
)
HEADER = (
    "<!DOCTYPE html><body style='margin:0;height:5000px'>" + REPLACED + "<div style='position:fixed;z-index:1;top:0;left:0;right:0;height:150px;background:#ccc'></div>"
    "<button style='position:absolute;top:2000px;left:100px;width:200px;height:50px' onclick=\"window.seen = ['click']\" ondblclick=\"window.seen = ['dblclick']\""
    " onmouseover=\"window.seen = window.seen || ['mouseover']\">here</button>"
    "<input type='checkbox' style='position:absolute;top:2000px;left:400px;width:20px;height:20px' onchange=\"window.seen = ['check', this.checked]\">"
    "</body>"
)
FRAME = "<!DOCTYPE html><body style='margin:0'><iframe id='f' style='width:700px;height:500px;border:0' src='/header'></iframe></body>"
PAGES = {"/big": BIG, "/header": HEADER, "/framed": FRAME}

#: Where each case leaves the page before the action: the button is in view and under the header.
UNDER_THE_HEADER = "() => window.scrollTo(0, 1950)"
ACTIONS = {
    "click": lambda target: target.click("button", timeout=30000),
    "click at a position": lambda target: target.click("button", position={"x": 30, "y": 20}, timeout=30000),
    "dblclick": lambda target: target.dblclick("button", timeout=30000),
    "hover": lambda target: target.hover("button", timeout=30000),
    "tap": lambda target: target.tap("button", timeout=30000),
    "check": lambda target: target.check("input", timeout=30000),
}


@contextlib.contextmanager
def _server():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = PAGES[self.path].encode()
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()


def _seen(frame):
    return {"seen": frame.evaluate("window.seen || null"), "called": frame.evaluate("window.called || null")}


def _done(act, seen):
    """What the page saw, or that the action never landed: a failed action is a difference to assert, not a crash of the test."""
    try:
        act()
    except Exception as error:
        return {"failed": type(error).__name__}
    return seen()


def _told(browser, port):
    """What each page saw after the action, by case."""
    context = browser.new_context(viewport=VIEWPORT, has_touch=True)
    page = context.new_page()
    told = {}
    page.goto("http://127.0.0.1:%d/big" % port)
    told["the large button at an offset"] = _done(
        lambda: page.click("button", position={"x": 1900, "y": 1910}, timeout=30000), lambda: _seen(page.main_frame))
    for name, act in ACTIONS.items():
        page.goto("http://127.0.0.1:%d/header" % port)
        page.evaluate(UNDER_THE_HEADER)
        told["header, " + name] = _done(lambda act=act: act(page), lambda: dict(_seen(page.main_frame), scrolled=page.evaluate("scrollY")))
    page.goto("http://127.0.0.1:%d/framed" % port)
    child = page.frames[1]
    child.evaluate(UNDER_THE_HEADER)
    told["header in a frame"] = _done(
        lambda: page.frame_locator("#f").locator("button").click(position={"x": 30, "y": 20}, timeout=30000),
        lambda: dict(_seen(child), scrolled=child.evaluate("scrollY")))
    context.close()
    return told


def test_a_point_that_is_covered_is_reached_by_another_scroll_as_on_stock(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with _server() as port:
        def on_stock():
            with stock_client()() as p:
                browser = p.firefox.launch()
                try:
                    return _told(browser, port)
                finally:
                    browser.close()

        stock = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=4242, pin=TOUCH_PC, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            ours = _told(browser, port)
    control = "broken control: stock told %r" % stock
    assert all(told.get("seen") and told["called"] is None for told in stock.values()), control
    assert ours == stock, "ours %r, stock %r" % (ours, stock)


def test_the_async_client_reaches_a_covered_point_too(firefox_binary):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def run(port):
        async with InvisiblePlaywright(seed=4242, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            context = await browser.new_context(viewport=VIEWPORT)
            page = await context.new_page()
            await page.goto("http://127.0.0.1:%d/header" % port)
            await page.evaluate(UNDER_THE_HEADER)
            try:
                await page.click("button", timeout=30000)
            except Exception as error:
                return type(error).__name__
            return await page.evaluate("[window.seen || null, window.called || null, scrollY]")

    with _server() as port:
        ours = in_a_thread_of_its_own(lambda: asyncio.run(run(port)))
    # The end of the element at the end of the viewport: the button, 50 high at 2000, in a viewport 947 high.
    assert ours == [["click"], None, 1103], ours
