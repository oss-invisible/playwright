"""A locator of ours reaches into a closed shadow root, which stock Playwright does not: its counts differ by what the closed roots hold, and by nothing else (F244).

The difference is a feature of the client (README, ``docs/closed-shadow-root-playwright.md``): the page still reads ``shadowRoot`` as ``null``, on both browsers. The same queries on
the same page run on Playwright's own Firefox, driven by the stock client, and on ours. A count that differs from stock by anything else than the content of the closed roots, or a
closed root a page reads, is red.
stock-test: tests/test_a_locator_reaches_a_closed_root_and_counts_what_stock_counts_outside_it_e2e.py::test_locator_counts_differ_from_stock_only_by_what_the_closed_roots_hold
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><meta charset=utf-8><title>closed roots</title>
<body>
<span data-k=light>needle light</span><button>light button</button>
<div id=open></div><div id=shut></div>
<script>
document.getElementById('open').attachShadow({mode: 'open'}).innerHTML = '<span data-k=open>needle open</span><button>open button</button>';
const shut = document.getElementById('shut').attachShadow({mode: 'closed'});
shut.innerHTML = '<span data-k=shut>needle shut</span><button>shut button</button><div id=deeper></div>';
shut.getElementById('deeper').attachShadow({mode: 'closed'}).innerHTML = '<span data-k=deeper>needle deeper</span><button>deeper button</button>';
</script>"""

#: query -> (what stock counts on PAGE: the light tree and the open root; what the two closed roots hold on top of it). An XPath goes through no shadow root on either browser.
COUNTS = {
    "span": (2, 2),
    "button": (2, 2),
    "[data-k]": (2, 2),
    "xpath=//span": (1, 0),
    "role=button": (2, 2),
    "text=needle": (2, 2),
}

WHAT_THE_PAGE_READS = "() => ['open', 'shut'].map((id) => document.getElementById(id).shadowRoot === null)"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _read(browser, url):
    page = browser.new_page()
    page.goto(url)
    counts = {
        "span": page.locator("span").count(),
        "button": page.locator("button").count(),
        "[data-k]": page.locator("[data-k]").count(),
        "xpath=//span": page.locator("xpath=//span").count(),
        "role=button": page.get_by_role("button").count(),
        "text=needle": page.get_by_text("needle").count(),
    }
    return counts, page.evaluate(WHAT_THE_PAGE_READS)


def test_locator_counts_differ_from_stock_only_by_what_the_closed_roots_hold(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    server = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    try:
        def on_stock():
            with stock_client()() as p:
                browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
                try:
                    return _read(browser, url)
                finally:
                    browser.close()

        stock, stock_reads = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            ours, our_reads = _read(browser, url)
    finally:
        server.shutdown()
    assert stock == {query: outside for query, (outside, _) in COUNTS.items()}, "broken control: stock counted %r" % stock
    assert stock_reads == our_reads == [False, True], "what a page reads of an open and of a closed root: stock %r, ours %r" % (stock_reads, our_reads)
    assert {query: ours[query] - stock[query] for query in COUNTS} == {query: inside for query, (_, inside) in COUNTS.items()}, "ours %r, stock %r" % (ours, stock)
