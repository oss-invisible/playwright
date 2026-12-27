"""A ``multipart/x-mixed-replace`` document loads, as on Firefox.

A server that answers with this type sends one document after another on one response; Firefox shows each, runs its scripts
and fires ``load`` when the response ends. The expected values are those of retail Firefox 159 on a local server: the last part
is the one shown, ``load`` waits for the end of the response, and the client sees one request and one response for all the
parts. The body of that response is not kept (the response may never end), so ``response.body()`` says so.

The ``<img>`` of this type and a plain document are the controls: they read as before.
"""
from __future__ import annotations

import contextlib
import http.server
import struct
import threading
import zlib

import pytest
from _servers import LocalServer
from _waits import wait_until

pytestmark = pytest.mark.e2e

PARTS = 3
MULTIPART = "multipart/x-mixed-replace; boundary=b"


def _png(width):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + b"\x00" * width for _ in range(8))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, 8, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _answer(self, kind, body):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _parts(self, kind, bodies, stays_open):
        self.send_response(200)
        self.send_header("Content-Type", MULTIPART)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        for body in bodies:
            self.wfile.write(b"--b\r\nContent-Type: %s\r\n\r\n%s\r\n" % (kind, body))
            self.wfile.flush()
            self.server.over.wait(0.3)
        # The boundary that opens the next part ends the last one; the response is over when the server says so.
        self.wfile.write(b"--b\r\n" if stays_open else b"--b--\r\n")
        self.wfile.flush()
        if stays_open:
            self.server.release.wait(60)
            self.wfile.write(b"Content-Type: %s\r\n\r\n%s\r\n--b--\r\n" % (kind, bodies[-1]))

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/document":
            pages = [b"<!doctype html><title>part %d</title><p>part %d</p>" % (n, n) for n in range(1, PARTS + 1)]
            self._parts(b"text/html", pages, query == "open")
        elif path == "/frame":
            self._answer("text/html", b"<!doctype html><link rel=icon href=data:,><iframe src=/document></iframe>")
        elif path == "/image":
            self._answer("text/html", b"<!doctype html><link rel=icon href=data:,><img src=/pictures>")
        elif path == "/pictures":
            self._parts(b"image/png", [_png(11 * n) for n in range(1, PARTS + 1)], False)
        elif path == "/plain":
            self._answer("text/html", b"<!doctype html><link rel=icon href=data:,><title>plain</title>")
        else:
            self.send_error(404)


@contextlib.contextmanager
def _server():
    with LocalServer(("127.0.0.1", 0), _Handler) as server:
        server.over = threading.Event()
        server.release = threading.Event()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server, "http://127.0.0.1:%d" % server.server_port
        finally:
            server.over.set()
            server.release.set()
            server.shutdown()


@pytest.fixture(scope="module")
def browser(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=False) as launched:
        yield launched


@contextlib.contextmanager
def _page(browser):
    context = browser.new_context()
    try:
        page = context.new_page()
        seen = []
        page.on("request", lambda request: seen.append(("request", request.url)))
        page.on("response", lambda response: seen.append(("response", response.url)))
        page.on("requestfinished", lambda request: seen.append(("finished", request.url)))
        page.on("requestfailed", lambda request: seen.append(("failed", request.url)))
        yield page, seen
    finally:
        context.close()


def _of(seen, url):
    return [kind for kind, told in seen if told == url]


def test_a_multipart_document_loads_its_last_part(browser):
    with _server() as (_, origin), _page(browser) as (page, seen):
        response = page.goto(origin + "/document", timeout=20000)
        assert response.status == 200
        assert page.title() == "part %d" % PARTS
        assert page.evaluate("document.body.textContent").strip() == "part %d" % PARTS
        wait_until(lambda: "finished" in _of(seen, origin + "/document"), 20, lambda: page.wait_for_timeout(20))
        assert _of(seen, origin + "/document") == ["request", "response", "finished"], seen
        with pytest.raises(Exception, match="multipart/x-mixed-replace"):
            response.body()


def test_a_multipart_document_that_stays_open_shows_its_parts_and_loads_at_its_end(browser):
    with _server() as (server, origin), _page(browser) as (page, seen):
        response = page.goto(origin + "/document?open", wait_until="commit", timeout=20000)
        wait_until(lambda: page.title() == "part %d" % PARTS, 20, lambda: page.wait_for_timeout(20))
        # No end yet: no load, no requestfinished, and the body is refused at once, not waited for.
        assert page.evaluate("document.readyState") != "complete"
        assert _of(seen, origin + "/document?open") == ["request", "response"], seen
        with pytest.raises(Exception, match="multipart/x-mixed-replace"):
            response.body()
        server.release.set()
        page.wait_for_load_state("load", timeout=20000)
        wait_until(lambda: "finished" in _of(seen, origin + "/document?open"), 20, lambda: page.wait_for_timeout(20))
        assert _of(seen, origin + "/document?open") == ["request", "response", "finished"], seen


def test_a_multipart_iframe_loads_its_last_part(browser):
    with _server() as (_, origin), _page(browser) as (page, seen):
        page.goto(origin + "/frame", timeout=20000)
        frame = page.frames[1]
        assert frame.title() == "part %d" % PARTS
        assert _of(seen, origin + "/document") == ["request", "response", "finished"], seen


def test_a_multipart_image_and_a_plain_document_read_as_before(browser):
    with _server() as (_, origin), _page(browser) as (page, seen):
        page.goto(origin + "/image", timeout=20000)
        wait_until(lambda: page.evaluate("document.images[0].naturalWidth") == 11 * PARTS, 20,
                   lambda: page.wait_for_timeout(20))
        assert _of(seen, origin + "/pictures") == ["request", "response", "finished"], seen
        response = page.goto(origin + "/plain", timeout=20000)
        assert page.title() == "plain"
        assert response.body().startswith(b"<!doctype html>")
