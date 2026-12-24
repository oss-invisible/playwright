"""A goto issued while the navigation before it is moving the page to another process is not aborted.

A page of 127.0.0.1 does `location.replace` to localhost, another site: once the response of localhost has arrived the
parent moves the page to the process of that site. A goto issued within those milliseconds reached the browsing context
being replaced and ended with NS_BINDING_ABORTED "Process Switch Abort: replaced browsing context": 33 gotos of 33.
The engine waits for the move to end before it starts the load (`SwitchGate`, juggler/TargetRegistry.js).

What the server reads is checked too: one request for each address, as for a user who types an address a moment after
the page moved, and the same requests as Playwright's own Firefox.

What the page in between reports while it is replaced (``pagehide``, ``visibilitychange``, ``unload``) is not asserted:
Firefox does not guarantee it when the page changes process, the old process may end first. With the three events told
by ``sendBeacon``, pages that lost at least one, ours against the retail Firefox of the same version:

* Windows, 200 pages each: 21 against 7;
* Windows, 1000 pages each: 56 against 6;
* Linux, 200 pages each: 1 against 1.

So on Windows ours loses them several times as often as retail. That is an open defect of ours which this test does not
cover and no other test measures yet. Writes to storage from the same events, what this test used to read, were not
counted on retail.

The engine's own trace says that every round did change process: without that the test would pass on a browser that
never moves a page, where there is no abort to begin with.
"""
from __future__ import annotations

import collections
import threading
from http.server import BaseHTTPRequestHandler

import pytest

from _evidence_on_failure import FailureEvidence
from _navigation_moved_trace import moved_lines, navigation_ids_of, read_trace
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import OwnDisplay, stock_client

pytestmark = pytest.mark.e2e

#: Milliseconds between the response of the other site and the goto. The abort was seen from 0 to 10. ``SETTLED`` waits
#: for the load of the page in between: the change of process is over.
SETTLED = None
DELAYS_MS = (0, 1, 2, 5, 10)
ROUNDS = 5


class Sites:
    def __init__(self):
        self.requests = collections.Counter()
        requests = self.requests

        class Handler(BaseHTTPRequestHandler):
            timeout = 10

            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path != "/favicon.ico":
                    requests["%s %s" % (self.headers.get("Host", "").split(":")[0], self.path)] += 1
                body = ("<!doctype html><title>%s</title><p>%s" % (self.path, self.path)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def at(self, host, path):
        return "http://%s:%d%s" % (host, self.server.server_address[1], path)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def rounds(context, sites):
    """``(failures, requests, expected requests, address of each page in between)`` of
    every round on one context. Each round has a page of its own, so no navigation of a round that went wrong can
    interrupt or swallow one of the next."""
    failures, expected, between = [], collections.Counter(), {}
    sites.requests.clear()
    for round_ in range(ROUNDS):
        for delay in (SETTLED,) + DELAYS_MS:
            key = "?n=%d-%s" % (round_, delay)
            page = context.new_page()
            page.goto(sites.at("127.0.0.1", "/start" + key))
            moved, target = sites.at("localhost", "/moved" + key), sites.at("127.0.0.1", "/next" + key)
            with page.expect_response(moved):
                page.evaluate("url => { setTimeout(() => location.replace(url), 0); }", moved)
            if delay is SETTLED:
                page.wait_for_url(moved, wait_until="load")
            else:
                page.wait_for_timeout(delay)
            try:
                response = page.goto(target)
                assert response.url == page.url == target
            except Exception as error:  # every round is told, not the first one only
                failures.append("%s ms: %s" % (delay, str(error).splitlines()[0]))
            between[(round_, delay)] = moved
            expected.update(("127.0.0.1 /start" + key, "localhost /moved" + key, "127.0.0.1 /next" + key))
            page.close()
    return failures, collections.Counter(sites.requests), expected, between


def on_stock(sites):
    def run():
        with stock_client()() as p, OwnDisplay() as display:
            browser = p.firefox.launch(headless=False, env=display.environ())
            try:
                return rounds(browser.new_context(), sites)
            finally:
                browser.close()

    return in_a_thread_of_its_own(run)


def test_a_goto_right_after_a_cross_site_replace_is_not_aborted(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    sites = Sites()
    try:
        # stock first and closed before ours starts: one browser at a time
        stock_failures, stock_requests, expected, _ = on_stock(sites)
        with FailureEvidence("a-goto-during-a-change-of-process") as evidence:
            evidence.arm()
            with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=True) as browser:
                failures, requests, _, between = rounds(browser.new_context(), sites)
                lines = read_trace(evidence.trace_dir)
            stayed = [which for which, url in between.items() if not moved_lines(lines, navigation_ids_of(lines, url))]
            assert stayed == [], "broken test: no change of process in these rounds"
            assert failures == []
            assert requests == stock_requests == expected, "stock failures: %r" % stock_failures
    finally:
        sites.close()
