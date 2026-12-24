"""A goto issued while the navigation before it is moving the page to another process is not aborted.

A page of 127.0.0.1 does `location.replace` to localhost, another site: once the response of localhost has arrived the
parent moves the page to the process of that site. A goto issued within those milliseconds reached the browsing context
being replaced and ended with NS_BINDING_ABORTED "Process Switch Abort: replaced browsing context": 33 gotos of 33.
The engine waits for the move to end before it starts the load (`SwitchGate`, juggler/TargetRegistry.js).

What the server reads is checked too: one request for each address, as for a user who types an address a moment after
the page moved. And the wait must not be seen by the page in between: it sees the events of a page that was replaced, the
same that Playwright's own Firefox (no site isolation, so no change of process) gives a page that a goto replaces once it
has loaded. A page of the fast rounds may be replaced before its script runs, then it saw nothing at all.

The engine's own trace says that every round did change process: without that the test would pass on a browser that
never moves a page, where there is no abort to begin with.
"""
from __future__ import annotations

import collections
import threading
import time
from http.server import BaseHTTPRequestHandler

import pytest

from _evidence_on_failure import FailureEvidence
from _navigation_moved_trace import moved_lines, navigation_ids_of, read_trace
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import OwnDisplay, stock_client

pytestmark = pytest.mark.e2e

#: Milliseconds between the response of the other site and the goto. The abort was seen from 0 to 10. ``SETTLED`` waits
#: for the load of the page in between: the change of process is over, and there is one result to compare with stock.
SETTLED = None
DELAYS_MS = (0, 1, 2, 5, 10)
ROUNDS = 5

#: How late the server answers ``/late``, and how long after that the client gives up the goto of it: the next goto starts
#: around the response, while the page moves to the process of the other site.
LATE_S = 0.3
GIVE_UP_AFTER_MS = (0, 5, 10, 20, 40)

#: The page in between writes what it sees in the storage of its site, which is read once all the rounds are over.
MOVED_PAGE = b"""<!doctype html><title>moved</title><script>
const key = 'seen' + location.search;
const seen = name => localStorage.setItem(key, (localStorage.getItem(key) || '') + name + ' ');
seen('ran');
addEventListener('pagehide', event => seen('pagehide:' + event.persisted));
addEventListener('unload', () => seen('unload'));
document.addEventListener('visibilitychange', () => seen('visibilitychange:' + document.visibilityState));
</script>"""


class Sites:
    def __init__(self):
        self.requests = collections.Counter()
        requests = self.requests

        class Handler(BaseHTTPRequestHandler):
            timeout = 10

            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path not in ("/favicon.ico", "/read"):
                    requests["%s %s" % (self.headers.get("Host", "").split(":")[0], self.path)] += 1
                if self.path.startswith("/late"):
                    time.sleep(LATE_S)
                body = MOVED_PAGE if self.path.startswith("/moved") else (
                    "<!doctype html><title>%s</title><p>%s" % (self.path, self.path)).encode()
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
    """``(failures, what each page in between saw, requests, expected requests, address of each page in between)`` of
    every round on one context. Each round has a page of its own, so no navigation of a round that went wrong can
    interrupt or swallow one of the next."""
    failures, seen, expected, between = [], {}, collections.Counter(), {}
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
            seen[(round_, delay)], between[(round_, delay)] = key, moved
            expected.update(("127.0.0.1 /start" + key, "localhost /moved" + key, "127.0.0.1 /next" + key))
            page.close()
    page = context.new_page()
    page.goto(sites.at("localhost", "/read"))
    stored = page.evaluate("() => Object.assign({}, localStorage)")
    seen = {which: stored.get("seen" + key, "").split() for which, key in seen.items()}
    return failures, seen, collections.Counter(sites.requests), expected, between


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
        stock_failures, stock_seen, stock_requests, expected, _ = on_stock(sites)
        with FailureEvidence("a-goto-during-a-change-of-process") as evidence:
            evidence.arm()
            with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=True) as browser:
                failures, seen, requests, _, between = rounds(browser.new_context(), sites)
                lines = read_trace(evidence.trace_dir)
            settled = {tuple(events) for (_, delay), events in stock_seen.items() if delay is SETTLED}
            assert len(settled) == 1 and "pagehide:false" in next(iter(settled)), \
                "broken control: %r %r" % (stock_failures, settled)
            replaced = list(next(iter(settled)))
            stayed = [which for which, url in between.items() if not moved_lines(lines, navigation_ids_of(lines, url))]
            assert stayed == [], "broken test: no change of process in these rounds"
            assert failures == []
            assert requests == stock_requests == expected, "stock failures: %r" % stock_failures
            assert {which: events for which, events in seen.items()
                    if events != replaced and (events or which[1] is SETTLED)} == {}, "stock: %r" % replaced
            fast = [events for (_, delay), events in seen.items() if delay is not SETTLED]
            print("pages of the fast rounds that ran their script: %d of %d" % (sum(map(bool, fast)), len(fast)))
    finally:
        sites.close()


def test_a_goto_after_a_goto_that_timed_out_is_not_aborted(firefox_binary):
    """The client gives a goto up while the page is moving for it, and goes elsewhere."""
    from invisible_playwright import InvisiblePlaywright
    from invisible_playwright.sync_api import TimeoutError as PlaywrightTimeout

    sites = Sites()
    try:
        with FailureEvidence("a-goto-after-a-goto-that-timed-out") as evidence:
            evidence.arm()
            with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, headless=True) as browser:
                context = browser.new_context()
                failures, gave_up = [], []
                for round_ in range(ROUNDS):
                    for after in GIVE_UP_AFTER_MS:
                        key = "?n=%d-%d" % (round_, after)
                        page = context.new_page()
                        page.goto(sites.at("127.0.0.1", "/start" + key))
                        late = sites.at("localhost", "/late" + key)
                        try:
                            page.goto(late, timeout=LATE_S * 1000 + after)
                        except PlaywrightTimeout:
                            gave_up.append(late)
                        target = sites.at("localhost", "/read" + key)
                        try:
                            response = page.goto(target)
                            assert response.url == page.url == target
                        except Exception as error:  # every round is told, not the first one only
                            failures.append("%d-%d: %s" % (round_, after, str(error).splitlines()[0]))
                        page.close()
                lines = read_trace(evidence.trace_dir)
            assert any(moved_lines(lines, navigation_ids_of(lines, url)) for url in gave_up), \
                "broken test: no goto that was given up moved the page"
            assert failures == []
    finally:
        sites.close()
