"""A response with ``Content-Encoding: gzip`` and a body whose stream is damaged ends as on stock Firefox (F145).

Status 200, a gzip stream with the bytes 20 to 60 set to 0xff, four uses of it: the document of a navigation, a classic script, an image, the icon of a page.
The server declares the whole Content-Length, sends only the damaged head and holds the rest. A browser that cancels at the first piece tells the page while
the rest is still held; one that lets the decoding error pass tells it only when the rest has arrived. No time is compared and no number decides: what is read
is whether the event came before the rest was sent. Read with it, from the page the event (load or error, the error of the navigation), what was executed or
decoded and the sizes of the resource timing entry, and from the server the requests that arrived. The reference is Playwright's own Firefox, headed, driven
by the stock Playwright client.

The icon has no event in a page: the server reads whether the client closed the connection while the rest was held. Whether that reading tells the old code
apart is not shown: the case may not prove the defect.
Local server only.
"""
from __future__ import annotations

import contextlib
import gzip
import random
import re
import select
import socket
import struct
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import OwnDisplay, stock_client

pytestmark = pytest.mark.e2e

# Only bounds a wait for an event that never comes, which is then told by name.
NEVER_S = 90
# How long the server holds the rest of a body before it gives up and sends it: only the bound of a browser that waits for it.
HOLD_S = 30
# The bytes of the damaged stream that are sent at once.
HEAD = 1024


def _damaged(body: bytes) -> bytes:
    packed = gzip.compress(body, mtime=0)
    assert len(packed) > HEAD, "the body must leave a rest to hold, %d bytes" % len(packed)
    packed = packed[:20] + b"\xff" * 40 + packed[60:]
    # The head that is sent at once must be enough for a decoder to fail.
    with pytest.raises(zlib.error):
        zlib.decompressobj(31).decompress(packed[:HEAD])
    return packed


def _svg(seed: int) -> bytes:
    numbers = random.Random(seed)
    rects = b"".join(b'<rect x="%d" y="%d" width="%d" height="%d"/>' % tuple(numbers.randrange(1, 64) for _ in range(4)) for _ in range(600))
    return b'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">' + rects + b"</svg>"


def _bodies():
    """path -> (content type, body before the damage)."""
    words = random.Random(2)
    return {
        "/document": ("text/html", b"<!doctype html><link rel=icon href=data:,>" + b"".join(b"<p>%d</p>" % words.randrange(10 ** 9) for _ in range(600))),
        "/script.js": ("text/javascript", b"".join(b"window.__n=%d;window.__r=%d;\n" % (i, words.randrange(10 ** 9)) for i in range(300))),
        "/image.svg": ("image/svg+xml", _svg(3)),
        "/icon.svg": ("image/svg+xml", _svg(4)),
    }


PAGES = {"/script-page": b"<!doctype html><link rel=icon href=data:,>",
         "/image-page": b"<!doctype html><link rel=icon href=data:,>",
         "/icon-page": b"<!doctype html><link rel=icon type=image/svg+xml href=/icon.svg>"}

# The element is added by the page, which hears its event.
ELEMENT = """([tag, url, bound]) => new Promise(done => {
  const element = document.createElement(tag);
  const signal = AbortSignal.timeout(bound);
  const end = event => {
    const entries = performance.getEntriesByType("resource").filter(e => e.name === element.src);
    done({event, executed: window.__n === undefined ? null : window.__n,
          width: element.naturalWidth === undefined ? null : element.naturalWidth,
          height: element.naturalHeight === undefined ? null : element.naturalHeight,
          entries: entries.map(e => [e.transferSize, e.encodedBodySize, e.decodedBodySize])});
  };
  element.onload = () => end("load");
  element.onerror = () => end("error");
  signal.onabort = () => end("never");
  element.src = url;
  document.body.appendChild(element);
})"""


class _Site(LocalServer):
    def __init__(self):
        self.bodies = {path: (kind, _damaged(body)) for path, (kind, body) in _bodies().items()}
        self.fresh()
        super().__init__(("127.0.0.1", 0), _Handler)

    def fresh(self):
        """The state of one reading."""
        self.arrived: list = []
        self.release = threading.Event()     # the test lets the rest go
        self.rest_sent = threading.Event()   # the rest is on its way
        self.held_over = threading.Event()   # the hold of the icon is over
        self.cut = False                     # the client closed the connection while the rest was held


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

    def do_GET(self):
        path = self.path.split("?")[0]
        site = self.server
        site.arrived.append(path)
        kind, body = site.bodies.get(path, ("text/html", PAGES.get(path)))
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        if path in site.bodies:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if path in site.bodies:
            self._in_two_pieces(body)
        else:
            self.wfile.write(body)

    def _in_two_pieces(self, body):
        site = self.server
        release, rest_sent, held_over = site.release, site.rest_sent, site.held_over
        self.wfile.write(body[:HEAD])
        self.wfile.flush()
        end = time.monotonic() + HOLD_S
        cut = False
        while not cut and not release.is_set() and time.monotonic() < end:
            if select.select([self.connection], [], [], 0.05)[0]:
                try:
                    cut = not self.connection.recv(1, socket.MSG_PEEK)
                except OSError:
                    cut = True
        site.cut = cut
        held_over.set()
        if cut:
            self.close_connection = True
            return
        rest_sent.set()
        try:
            self.wfile.write(body[HEAD:])
        except OSError:
            self.close_connection = True

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def _site():
    with _Site() as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server
        finally:
            server.release.set()
            server.shutdown()


def _document(page, base, site):
    try:
        status = page.goto(base + "/document", timeout=NEVER_S * 1000).status
    except Exception as error:  # the error of the navigation is what is read
        before_rest = not site.rest_sent.is_set()
        code = re.search(r"NS_ERROR_\w+", str(error))
        return {"event": "error", "error": code.group(0) if code else type(error).__name__, "before_rest": before_rest}
    before_rest = not site.rest_sent.is_set()
    return {"event": "load", "status": status, "before_rest": before_rest, "read": page.evaluate(
        "() => [document.body.textContent.length, performance.getEntriesByType('navigation').map(e => [e.transferSize, e.encodedBodySize, e.decodedBodySize])]")}


def _element(tag, path):
    def read(page, base, site):
        page.goto(base + ("/script-page" if tag == "script" else "/image-page"))
        told = page.evaluate(ELEMENT, [tag, base + path, NEVER_S * 1000])
        told["before_rest"] = not site.rest_sent.is_set()
        return told
    return read


def _icon(page, base, site):
    page.goto(base + "/icon-page")
    asked = site.held_over.wait(NEVER_S)
    return {"asked": asked, "cut": site.cut}


CASES = {"document": _document, "script": _element("script", "/script.js"), "image": _element("img", "/image.svg"), "favicon": _icon}


def _reading(browser, read, site):
    """What the site read, in a context of its own."""
    site.fresh()
    context = browser.new_context()
    try:
        told = read(context.new_page(), "http://127.0.0.1:%d" % site.server_address[1], site)
        # The requests of the damaged resources: a second one is a retry the site sees.
        told["requests"] = sorted(path for path in site.arrived if path in site.bodies)
        return told
    finally:
        site.release.set()
        context.close()


@pytest.mark.parametrize("case", list(CASES))
def test_a_broken_gzip_body_ends_as_on_stock(firefox_binary, case):
    from invisible_playwright import InvisiblePlaywright

    read = CASES[case]
    with _site() as site:
        def on_stock():
            with stock_client()() as p, OwnDisplay() as display:
                browser = p.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=_reference_profile.prefs())
                try:
                    return _reading(browser, read, site)
                finally:
                    browser.close()

        stock = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            ours = _reading(browser, read, site)
    broken = "broken control: stock read %r" % stock
    if case == "favicon":
        assert stock["asked"], broken
    else:
        assert stock["before_rest"], broken
        if case == "document":
            assert stock.get("error") != "TimeoutError", broken
        else:
            assert stock["event"] == "error", broken
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
