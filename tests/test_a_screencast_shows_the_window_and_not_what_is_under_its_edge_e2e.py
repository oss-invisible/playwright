"""A screencast of the whole window holds the window, and nothing of the resize border around it.

A released engine handed over the resize border of Windows with the picture: a strip of a few pixels on the right and at the bottom that showed
whatever lay under the window. The page is one colour and reaches the right and the bottom edge of the window, so the last column and the last row
of a frame are that colour, and any pixel that is not the window's is not.

What comes back to the program is compared with stock Playwright: the same page at the same viewport, on its own Firefox, in the same run. The
edges of our frame are the colours of the edges of its frame.
"""
from __future__ import annotations

import base64
import threading

import pytest

from _persona_live import stock_playwright
from _popup_geometry import in_a_thread_of_its_own
from _screencast_evidence import Stream
from _servers import LocalServer
from _waits import wait_until
from test_screencast import PAGE, _serve

pytestmark = pytest.mark.e2e

#: Reads the colour of the pixels at the middle of the right and of the bottom edge of a JPEG.
EDGES = """async (data) => {
  const bitmap = await createImageBitmap(await (await fetch('data:image/jpeg;base64,' + data)).blob());
  const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
  const g = canvas.getContext('2d');
  g.drawImage(bitmap, 0, 0);
  const at = (x, y) => Array.from(g.getImageData(x, y, 1, 1).data.slice(0, 3));
  const page = (c) => c[0] >= 215 && c[1] <= 40 && c[2] >= 215;
  let strip = 0;
  while (strip < bitmap.height && !page(at(Math.floor(bitmap.width / 2), bitmap.height - 1 - strip))) strip++;
  return {size: [bitmap.width, bitmap.height], strip, inner: [innerWidth, innerHeight, devicePixelRatio], right: at(bitmap.width - 1, Math.floor(bitmap.height * 0.75)), bottom: at(Math.floor(bitmap.width / 2), bitmap.height - 1)};
}"""
def _last_frame(page, url):
    """The colours of the edges of the last frame of a screencast of `page`, asked at a size bigger than any window."""
    stream = Stream("window")
    page.goto(url)
    stream.start(page, size={"width": 4000, "height": 4000})
    assert wait_until(lambda: len(stream.frames) >= 3, 30, lambda: page.wait_for_timeout(100)), stream.describe()
    page.screencast.stop()
    return page.evaluate(EDGES, base64.b64encode(stream.frames[-1]["data"]).decode())


def _on_stock(url, viewport):
    with stock_playwright()() as p:
        browser = p.firefox.launch()
        try:
            return _last_frame(browser.new_page(viewport=viewport), url)
        finally:
            browser.close()


def test_the_edge_of_a_frame_is_the_page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    server = LocalServer(("127.0.0.1", 0), _serve(PAGE))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    try:
        with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            ours = _last_frame(browser.new_page(), url)
        width, height = ours["inner"][:2]
        stock = in_a_thread_of_its_own(lambda: _on_stock(url, {"width": width, "height": height}))
    finally:
        server.shutdown()
    ours["right"] = [255 - value for value in ours["right"]]  # fault: a border
    for edge in ("right", "bottom"):
        assert all(abs(a - b) <= 40 for a, b in zip(ours[edge], stock[edge])), "the %s edge of the frame: ours %r, stock %r" % (edge, ours, stock)
