"""The body of a response is the same whenever the client asks for it, on a real engine.

The engine writes the file of a body at a moment with no request in flight (juggler/nettap/JugglerNetHold.h), or when the
body is asked for. A client must not be able to tell: the bytes are asked while the page still loads, while a response is
arriving, after the writes went, after a navigation, after its page and its context closed, for an empty body, for one
over 1 MiB and for more than the 8 MiB the engine keeps in memory. The reference is stock Firefox with stock Playwright,
in the same job, except for the body of a document the tab left, which ours evicts and stock keeps
(``test_a_left_documents_body_is_evicted_e2e``).

The last test is the browser that dies with writes still to do: what was in the profile stays, and no folder of bodies is
left by the run after it.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.server
import threading
import time

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _processes import engine_of
from _servers import LocalServer
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

SEED = 4252
MIB = 1024 * 1024
#: Under the 5 s the engine keeps a body at most while a page is never quiet (kBodiesMaxMs): a body asked for while a
#: request is in flight is answered because it is asked for, not because that time ran out. A healthy answer takes
#: milliseconds.
ASKED_FOR_S = 3.0


def _bytes(tag, size):
    block = hashlib.sha256(tag.encode()).digest()
    return (block * (size // len(block) + 1))[:size]


BODIES = {
    "/": b"<!doctype html><link rel=icon href=data:,><title>first</title>",
    "/second": b"<!doctype html><link rel=icon href=data:,><title>second</title>",
    "/loading": b"<!doctype html><link rel=icon href=data:,><title>loading</title><script src=/held></script>",
    "/small": b"window.small = 'forty bytes of a script body';",
    "/empty": b"",
    "/big": _bytes("big", 3 * MIB),
    "/slow": _bytes("slow", 256 * 1024),
}
#: Together over the 8 MiB the engine keeps in memory for the whole browser.
PARTS = ["/part%d" % i for i in range(5)]
BODIES.update({path: _bytes(path, 2 * MIB) for path in PARTS})


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/held":
            # No answer until the test is over: a request in flight.
            self.server.over.wait(60)
            return
        body = BODIES.get(path, b"")
        self.send_response(200 if path in BODIES else 404)
        self.send_header("Content-Type", "text/html" if body.startswith(b"<!doctype") else "text/javascript")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if path == "/slow":
            self.wfile.write(body[:len(body) // 2])
            self.wfile.flush()
            self.server.gate.wait(30)
            body = body[len(body) // 2:]
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def _server():
    with LocalServer(("127.0.0.1", 0), _Handler) as server:
        server.over = threading.Event()
        server.gate = threading.Event()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server, "http://127.0.0.1:%d" % server.server_port
        finally:
            server.over.set()
            server.gate.set()
            server.shutdown()


def _read(response):
    """The body as its length and hash, or the kind of the error."""
    try:
        body = response.body()
    except Exception as error:  # the text names a request id, which differs between the two browsers
        return type(error).__name__
    return (len(body), hashlib.sha256(body).hexdigest())


def _expected(path):
    return (len(BODIES[path]), hashlib.sha256(BODIES[path]).hexdigest())


def _hold_one(page):
    """A request of the page that stays in flight."""
    with page.expect_request("**/held"):
        page.evaluate("() => { fetch('/held').catch(() => {}); }")


def _fetch(page, path):
    """The response of a fetch of the page, once its bytes are all there."""
    with page.expect_event("requestfinished", lambda request: request.url.endswith(path)) as info:
        page.evaluate("path => { fetch(path, {cache: 'no-store'}).then(r => r.arrayBuffer()); }", path)
    return info.value.response()


def _told(browser, server, base):
    told = {}
    context = browser.new_context()
    page = context.new_page()

    # While the page loads: the document is complete, its script is still held.
    loading = page.goto(base + "/loading", wait_until="commit")
    told["document, while its page loads"] = _read(loading)

    page.goto(base + "/")
    _hold_one(page)
    small = _fetch(page, "/small")
    started = time.monotonic()
    told["small, a request in flight"] = _read(small)
    waited = time.monotonic() - started
    told["small, asked again"] = _read(small)
    told["empty, a request in flight"] = _read(_fetch(page, "/empty"))
    told["over 1 MiB, a request in flight"] = _read(_fetch(page, "/big"))
    parts = [_fetch(page, path) for path in PARTS]
    for path, response in reversed(list(zip(PARTS, parts))):
        told[path + ", over 8 MiB kept"] = _read(response)

    # Asked while it arrives: the server sends the second half after the question.
    server.gate.clear()
    with page.expect_response("**/slow") as info:
        page.evaluate("() => { fetch('/slow', {cache: 'no-store'}).then(r => r.arrayBuffer()); }")
    opening = threading.Timer(0.5, server.gate.set)
    opening.start()
    told["asked while it arrives"] = _read(info.value)
    opening.join()
    context.close()

    # After the writes went on their own: nothing was in flight.
    context = browser.new_context()
    page = context.new_page()
    page.goto(base + "/", wait_until="networkidle")
    quiet = _fetch(page, "/big")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(200)
    told["over 1 MiB, after a quiet moment"] = _read(quiet)
    told["over 1 MiB, after a quiet moment, again"] = _read(quiet)

    # After a navigation: the body of the document that is current.
    second = page.goto(base + "/second")
    told["document, after the navigation to it"] = _read(second)

    # After the page closed, and after the context closed, with writes still to do.
    for closing in ("page", "context"):
        other = browser.new_context()
        page = other.new_page()
        page.goto(base + "/")
        _hold_one(page)
        kept = [_fetch(page, "/small"), _fetch(page, "/big")]
        (page if closing == "page" else other).close()
        told["small, after its %s closed" % closing] = _read(kept[0])
        told["over 1 MiB, after its %s closed" % closing] = _read(kept[1])
        other.close()
    context.close()
    return told, waited


@pytest.mark.wall_clock       # one read is judged by its duration: the machine is the job's alone
def test_a_response_body_is_the_same_whenever_it_is_asked(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with _server() as (server, base):
        def on_stock():
            with stock_client()() as p:
                browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
                try:
                    return _told(browser, server, base)
                finally:
                    browser.close()

        stock, _ = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            ours, waited = _told(browser, server, base)

    # The control: what both browsers read while open is what the server sent.
    for told in (stock, ours):
        assert told["small, a request in flight"] == _expected("/small"), told
        assert told["over 1 MiB, a request in flight"] == _expected("/big"), told
        assert told["asked while it arrives"] == _expected("/slow"), told
        for path in PARTS:
            assert told[path + ", over 8 MiB kept"] == _expected(path), (path, told)
    assert ours == stock
    assert waited < ASKED_FOR_S, "a body asked for while a request was in flight was answered after %.1f s" % waited


def test_a_left_documents_body_is_evicted_when_it_was_not_written_yet(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with _server() as (_, base):
        with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            page = browser.new_page()
            page.goto(base + "/")
            _hold_one(page)
            left = _fetch(page, "/big")
            page.goto(base + "/second")
            with pytest.raises(Exception) as err:
                left.body()
            assert "evicted" in str(err.value).lower(), str(err.value)


def test_a_browser_killed_with_writes_to_do_leaves_the_profile_as_it_was_and_no_bodies(firefox_binary, tmp_path):
    from invisible_playwright import InvisiblePlaywright

    profile = tmp_path / "profile"
    profile.mkdir()
    mine = profile / "kept-by-the-test.txt"
    mine.write_bytes(b"here before the browser")
    root = profile / "juggler-bodies"

    with _server() as (_, base):
        session = InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False,
                                      profile_dir=profile)
        with session as context:
            page = context.new_page()
            page.goto(base + "/")
            _hold_one(page)
            _fetch(page, "/small")
            _fetch(page, "/big")
            engine = engine_of(session)
            engine.kill()
            engine.wait(30)
        assert mine.read_bytes() == b"here before the browser"

        with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False,
                                 profile_dir=profile) as context:
            page = context.new_page()
            page.goto(base + "/")
            assert _read(_fetch(page, "/small")) == _expected("/small")

    assert mine.read_bytes() == b"here before the browser"
    left = [str(path.relative_to(profile)) for path in root.rglob("*")] if root.exists() else []
    assert left == [], left
