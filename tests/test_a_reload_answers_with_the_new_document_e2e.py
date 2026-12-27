"""``page.reload()`` answers with the NEW document, whatever the page being left does to its history.

A page that calls ``pushState`` or changes its hash in ``beforeunload``, in ``pagehide`` or while the next response is on
its way makes a same-document navigation during the reload. The wait took it for the answer: the command
returned None before the load, and the next call read the old document. Playwright's ``reload`` requires a new document;
``go_back`` and ``go_forward`` do not, and going to a hash entry still answers None at once.

Known-bad input: a history wait with no request for a new document -> ``reload()`` returns None and the document read
after it is the first one.
"""
from __future__ import annotations

import asyncio
import http.server
import itertools
import threading

import pytest

pytestmark = pytest.mark.e2e

PAGES = {
    "leaving": """
        addEventListener("beforeunload", () => history.pushState(null, "", "#beforeunload"));
        addEventListener("pagehide", () => history.pushState(null, "", "#pagehide"));
    """,
    "loading": "",
}


def _serve():
    loads = {name: itertools.count(1) for name in PAGES}
    # The second load of "loading": the server says it was asked, and answers when the test says so.
    asked, answer = threading.Event(), threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            name = self.path.strip("/").split("?")[0]
            if name not in PAGES:
                self.send_response(404)
                self.send_header("content-length", "0")
                self.end_headers()
                return
            load = next(loads[name])
            if name == "loading" and load > 1:
                asked.set()
                answer.wait(60)
            body = ('<!doctype html><title>%s</title><body data-load="%d"><script>%s</script>'
                    % (name, load, PAGES[name])).encode()
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.send_header("cache-control", "no-store")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d/" % srv.server_address[1], asked, answer


@pytest.fixture
def served():
    srv, url, asked, answer = _serve()
    try:
        yield url, asked, answer
    finally:
        answer.set()
        srv.shutdown()


def test_a_reload_answers_with_the_new_document_of_a_page_that_moves_as_it_leaves(firefox_binary, served):
    from invisible_playwright import InvisiblePlaywright

    base = served[0]
    with InvisiblePlaywright(seed=4243, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(base + "leaving", wait_until="load", timeout=30_000)
        response = page.reload(wait_until="load", timeout=30_000)
        assert response is not None, "the reload answered before its document: %s" % page.url
        assert response.status == 200
        assert page.evaluate("document.body.dataset.load") == "2"


def test_a_reload_answers_with_the_new_document_of_a_page_that_moves_while_it_loads(firefox_binary, served):
    from invisible_playwright.async_api import InvisiblePlaywright

    base, asked, answer = served

    async def go():
        async with InvisiblePlaywright(seed=4243, binary_path=firefox_binary, headless=True) as browser:
            page = await browser.new_page()
            await page.goto(base + "loading", wait_until="load", timeout=30_000)
            reload = asyncio.create_task(page.reload(wait_until="load", timeout=30_000))
            assert await asyncio.to_thread(asked.wait, 30), "the reload asked for nothing"
            # The page being left is still the frame's: it moves, and the reload is heard of it before the answer leaves.
            await page.evaluate("history.replaceState(null, '', '#moved')")
            answer.set()
            response = await reload
            assert response is not None, "the reload answered before its document: %s" % page.url
            assert response.status == 200
            assert await page.evaluate("document.body.dataset.load") == "2"

    asyncio.run(go())


def test_go_back_to_a_hash_entry_answers_with_no_response(firefox_binary, served):
    from invisible_playwright import InvisiblePlaywright

    base = served[0]
    with InvisiblePlaywright(seed=4243, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(base + "loading", wait_until="load", timeout=30_000)
        page.goto(base + "loading#a", timeout=30_000)
        assert page.go_back(timeout=30_000) is None
        assert page.url == base + "loading"
