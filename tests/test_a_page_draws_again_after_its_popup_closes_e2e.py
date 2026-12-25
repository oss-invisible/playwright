"""A page whose popup closes is drawn again.

The tab of a page that opened a popup stops being drawn a moment after the popup covers it, and is drawn again when the popup closes. A page that the
browser shows as selected and that is still not drawn gets a frame after one, two, four... up to thirty-two seconds, and every click on it waits for one.
The order to stop can arrive after the order to draw when the page is running script, which is what the pages here do while the popups open and close.

The reading has no clock: after each popup the page counts its own animation frames between messages of a worker of its own, which arrive whether the page
is drawn or not. A page that is drawn has its frames long before the last message.
"""
from __future__ import annotations

import asyncio
import http.server
import os
import threading

import pytest

pytestmark = pytest.mark.e2e

PAGES = int(os.environ.get("RL_PAGES", "4"))
ROUNDS = int(os.environ.get("RL_ROUNDS", "30"))
BUSY_MS = int(os.environ.get("RL_BUSY_MS", "12"))
# When the popup closes itself, in milliseconds after it starts: around the 300 ms after which a covered tab is unloaded.
CLOSE_FROM_MS = int(os.environ.get("RL_CLOSE_FROM_MS", "240"))
CLOSE_SPAN_MS = int(os.environ.get("RL_CLOSE_SPAN_MS", "120"))

# The frames a drawn page must show, and the messages of the worker (one each 20 ms) it has to show them in. A page that is not drawn has at most two.
FRAMES = 5
TICKS = 150

# Script that keeps the main thread of the process running, in short slices with room for events between them.
BUSY = """
  const busyFor = +new URLSearchParams(location.search).get('busy');
  let busy = busyFor > 0;
  const spin = () => {
    if (busy) { const end = performance.now() + busyFor; while (performance.now() < end) {} }
    setTimeout(spin, 0);
  };
  spin();
"""

OPENER = """<!DOCTYPE html><meta charset="utf-8"><title>opener</title><button id="open">open</button><script>
%s
  const clock = new Worker(URL.createObjectURL(new Blob(['setInterval(() => postMessage(0), 20)'])));
  let closeAfter = 0;
  const frames = () => new Promise(done => {
    let drawn = 0, ticks = 0, over = false;
    const end = () => { over = true; clock.onmessage = null; done(drawn); };
    const frame = () => { if (over) return; if (++drawn >= %d) end(); else requestAnimationFrame(frame); };
    clock.onmessage = () => { if (++ticks >= %d && !over) end(); };
    requestAnimationFrame(frame);
  });
  document.getElementById('open').onclick = () => {
    const popup = window.open('/popup?busy=' + busyFor + '&close=' + closeAfter);
    window.__after = new Promise(done => {
      clock.onmessage = () => { if (popup.closed) { clock.onmessage = null; done(); } };
    }).then(() => { busy = false; return frames(); }).then(drawn => { busy = busyFor > 0; return drawn; });
  };
  window.__closeAfter = value => { closeAfter = value; };
</script>""" % (BUSY, FRAMES, TICKS)

POPUP = """<!DOCTYPE html><meta charset="utf-8"><title>popup</title><p>popup</p><script>
%s
  setTimeout(() => window.close(), +new URLSearchParams(location.search).get('close'));
</script>""" % BUSY


class _Pages(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = (POPUP if self.path.startswith("/popup") else OPENER).encode()
        self.send_response(200)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def site():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


def test_a_page_is_drawn_again_each_time_its_popup_closes(firefox_binary, site):
    from invisible_playwright.async_api import InvisiblePlaywright

    hidden = []

    async def window(browser, number):
        context = await browser.new_context()

        async def opened():
            page = await context.new_page()
            await page.goto("%s/?busy=%d" % (site, BUSY_MS))
            return page

        page = await opened()
        for round_ in range(ROUNDS):
            close_after = CLOSE_FROM_MS + (round_ * 37 + number * 13) % CLOSE_SPAN_MS
            await page.evaluate("value => window.__closeAfter(value)", close_after)
            if os.environ.get("RL_CLIENT_CLOSE"):
                async with page.expect_popup() as popup:
                    await page.click("#open")
                await (await popup.value).close()
            else:
                await page.click("#open")
            drawn = await page.evaluate("window.__after")
            if drawn < FRAMES:
                hidden.append((number, round_, close_after, drawn))
                # A page left undrawn stays so for half a minute: the next popups are another page's.
                await page.close()
                page = await opened()
        await context.close()

    async def run():
        if os.environ.get("RL_STOCK"):
            import importlib
            async with importlib.import_module("playwright.async_api").async_playwright() as stock:
                browser = await stock.firefox.launch(headless=False)
                await asyncio.gather(*(window(browser, number) for number in range(PAGES)))
                await browser.close()
            return
        async def one(index):
            async with InvisiblePlaywright(seed=20260723, binary_path=firefox_binary, headless=not os.environ.get("RL_HEADED")) as browser:
                await asyncio.gather(*(window(browser, index * PAGES + number) for number in range(PAGES)))

        await asyncio.gather(*(one(index) for index in range(int(os.environ.get("RL_BROWSERS", "1")))))

    asyncio.run(run())
    print("popups closed: %d, pages left undrawn: %d %s" % (PAGES * ROUNDS * int(os.environ.get("RL_BROWSERS", "1")), len(hidden), hidden))
    assert hidden == [], "a selected page was not drawn after its popup closed: (window, round, close after ms, frames) %s" % hidden
