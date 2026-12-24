"""A response with ``Content-Encoding: gzip`` and a body whose stream is damaged ends as on stock Firefox (F145).

Status 200, a gzip stream with the bytes 20 to 60 set to 0xff, four uses of it: the document of a navigation, a classic script, an image, the icon of a page.
Read, for each, what a site can read: from the page the event (load or error, the error of the navigation), what was executed or decoded and the sizes of the
resource timing entry, and from the server the requests that arrived. The time to the event is compared with the reference's in the same run, never with a
number written here: the median of our readings is at most twice the slowest reading of the reference. The reference is Playwright's own Firefox driven by the
stock Playwright client. The icon has no event in a page: only the request is read.
Local server only.
"""
from __future__ import annotations

import contextlib
import gzip
import random
import re
import statistics
import struct
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

READINGS = 3
# Only bounds a wait for an event that never comes, which is then told by name.
NEVER_S = 90


def _damaged(body: bytes) -> bytes:
    packed = gzip.compress(body, mtime=0)
    assert len(packed) > 120, "the damage must fall inside the stream, %d bytes" % len(packed)
    return packed[:20] + b"\xff" * 40 + packed[60:]


def _png(side: int = 64) -> bytes:
    noise = random.Random(1)
    rows = b"".join(b"\x00" + bytes(noise.getrandbits(8) for _ in range(3 * side)) for _ in range(side))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def _bodies():
    """path -> (content type, body before the damage)."""
    words = random.Random(2)
    return {
        "/document": ("text/html", b"<!doctype html><link rel=icon href=data:,>" + b"".join(b"<p>%d</p>" % words.randrange(10 ** 9) for _ in range(200))),
        "/script.js": ("text/javascript", b"".join(b"window.__n=%d;window.__r=%d;\n" % (i, words.randrange(10 ** 9)) for i in range(200))),
        "/image.png": ("image/png", _png()),
        "/icon.png": ("image/png", _png()),
    }


PAGES = {"/script-page": b"<!doctype html><link rel=icon href=data:,>",
         "/image-page": b"<!doctype html><link rel=icon href=data:,>",
         "/icon-page": b"<!doctype html><link rel=icon href=/icon.png>"}

# The element is added by the page and timed by the page, with the clock of the page.
ELEMENT = """([tag, url, bound]) => new Promise(done => {
  const element = document.createElement(tag);
  const signal = AbortSignal.timeout(bound);
  const start = performance.now();
  const end = event => {
    const ms = performance.now() - start;
    const entries = performance.getEntriesByType("resource").filter(e => e.name === element.src);
    done({ms, told: {event, executed: window.__n === undefined ? null : window.__n,
                     width: element.naturalWidth === undefined ? null : element.naturalWidth,
                     height: element.naturalHeight === undefined ? null : element.naturalHeight,
                     entries: entries.map(e => [e.transferSize, e.encodedBodySize, e.decodedBodySize])}});
  };
  element.onload = () => end("load");
  element.onerror = () => end("error");
  signal.onabort = () => end("never");
  element.src = url;
  document.body.appendChild(element);
})"""


class _Site(LocalServer):
    def __init__(self):
        self.arrived: list = []
        self.icon_asked = threading.Event()
        self.bodies = {path: (kind, _damaged(body)) for path, (kind, body) in _bodies().items()}
        super().__init__(("127.0.0.1", 0), _Handler)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        path = self.path.split("?")[0]
        self.server.arrived.append(path)
        kind, body = self.server.bodies.get(path, ("text/html", PAGES.get(path)))
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        if path in self.server.bodies:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        if path == "/icon.png":
            self.server.icon_asked.set()

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def _site():
    with _Site() as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server
        finally:
            server.shutdown()


def _document(page, base, site):
    start = time.monotonic()
    try:
        status = page.goto(base + "/document", timeout=NEVER_S * 1000).status
    except Exception as error:  # the error of the navigation is what is read
        ms = (time.monotonic() - start) * 1000
        code = re.search(r"NS_ERROR_\w+", str(error))
        return ms, {"event": "error", "error": code.group(0) if code else type(error).__name__}
    ms = (time.monotonic() - start) * 1000
    return ms, {"event": "load", "status": status, "read": page.evaluate(
        "() => [document.body.textContent.length, performance.getEntriesByType('navigation').map(e => [e.transferSize, e.encodedBodySize, e.decodedBodySize])]")}


def _element(tag, path):
    def read(page, base, site):
        page.goto(base + ("/script-page" if tag == "script" else "/image-page"))
        got = page.evaluate(ELEMENT, [tag, base + path, NEVER_S * 1000])
        return got["ms"], got["told"]
    return read


def _icon(page, base, site):
    page.goto(base + "/icon-page")
    return None, {"asked": site.icon_asked.wait(NEVER_S)}


CASES = {"document": _document, "script": _element("script", "/script.js"), "image": _element("img", "/image.png"), "favicon": _icon}


def _readings(browser, read, site):
    """(the time to the event, what the site read) of each reading, each in a context of its own."""
    got = []
    for _ in range(READINGS):
        site.arrived.clear()
        site.icon_asked.clear()
        context = browser.new_context()
        try:
            ms, told = read(context.new_page(), "http://127.0.0.1:%d" % site.server_address[1], site)
            # The requests of the damaged resources: a second one is a retry the site sees.
            told["requests"] = sorted(path for path in site.arrived if path in site.bodies)
            got.append((ms, told))
        finally:
            context.close()
    return got


@pytest.mark.parametrize("case", list(CASES))
def test_a_broken_gzip_body_ends_as_on_stock(firefox_binary, case):
    from invisible_playwright import InvisiblePlaywright

    read = CASES[case]
    with _site() as site:
        def on_stock():
            with stock_client()() as p:
                browser = p.firefox.launch()
                try:
                    return _readings(browser, read, site)
                finally:
                    browser.close()

        stock = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            ours = _readings(browser, read, site)
    told_stock = [told for _, told in stock]
    told_ours = [told for _, told in ours]
    assert all(told.get("event") != "never" and told.get("asked", True) for told in told_stock), "broken control: stock read %r" % stock
    assert told_ours == told_stock, "ours %r, stock %r" % (ours, stock)
    if case != "favicon":
        ours_ms = statistics.median(ms for ms, _ in ours)
        stock_ms = max(ms for ms, _ in stock)
        assert ours_ms <= 2 * stock_ms, "ours %r ms, stock %r ms" % ([ms for ms, _ in ours], [ms for ms, _ in stock])
