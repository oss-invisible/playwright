"""A screencast of the whole window holds the window, and nothing of the resize border around it.

A released engine handed over the resize border of Windows with the picture: a strip of a few pixels on the right and at the bottom that showed
whatever lay under the window. The page is one colour and reaches the right and the bottom edge of the window, so the last column and the last row
of a frame are that colour, and any pixel that is not the window's is not.
"""
from __future__ import annotations

import base64
import threading

import pytest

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
MAGENTA = (255, 0, 255)


def test_the_edge_of_a_frame_is_the_page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    server = LocalServer(("127.0.0.1", 0), _serve(PAGE))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stream = Stream("window")
    try:
        with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_page()
            page.goto("http://127.0.0.1:%d/" % server.server_address[1])
            stream.start(page, size={"width": 4000, "height": 4000})
            assert wait_until(lambda: len(stream.frames) >= 3, 30, lambda: page.wait_for_timeout(100)), stream.describe()
            page.screencast.stop()
            edges = page.evaluate(EDGES, base64.b64encode(stream.frames[-1]["data"]).decode())
    finally:
        server.shutdown()
    seen = {name: edges.pop(name) for name in ("size", "strip", "inner")}
    for edge, colour in edges.items():
        assert all(abs(a - b) <= 40 for a, b in zip(colour, MAGENTA)), "the %s edge of the frame is %r, not the page: %r, %r" % (edge, colour, edges, seen)
