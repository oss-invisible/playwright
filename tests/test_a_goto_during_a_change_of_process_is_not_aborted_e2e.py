"""A goto issued while the navigation before it is moving the page to another process is not aborted.

A page of 127.0.0.1 does `location.replace` to localhost, another site: once the response of localhost has arrived the
parent moves the page to the process of that site. A goto issued within those milliseconds reached the browsing context
being replaced and ended with NS_BINDING_ABORTED "Process Switch Abort: replaced browsing context": 33 gotos of 33.
The engine waits for the move to end before it starts the load (`SwitchGate`, juggler/TargetRegistry.js).

What the server reads is checked too: one request for each address, as for a user who types an address a moment after
the page moved. And the wait must not be seen by the page in between: it sees the events of a page that was replaced, the
same that Playwright's own Firefox (no site isolation, so no change of process) gives a page that a goto replaces once it
has loaded. A page of the fast rounds may be replaced before its script runs, then it saw nothing at all.

The page in between tells the server what it sees with `navigator.sendBeacon`, numbered, and the server puts the events
back in order. Not with `localStorage`: the page in between and the document after it live in two processes, and what a
page writes while it leaves may reach the other one after it has read. Firefox promises no order there.

The engine's own trace says that every round did change process: without that the test would pass on a browser that
never moves a page, where there is no abort to begin with.
"""
from __future__ import annotations

import collections
import threading
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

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

#: The page in between sends each event it sees to the server of its site, with the number that puts them in order.
MOVED_PAGE = b"""<!doctype html><title>moved</title><script>
let sent = 0;
const seen = name => navigator.sendBeacon('/seen' + location.search + '&at=' + sent++ + '&event=' + name);
seen('ran');
addEventListener('pagehide', event => seen('pagehide:' + event.persisted));
addEventListener('unload', () => seen('unload'));
document.addEventListener('visibilitychange', () => seen('visibilitychange:' + document.visibilityState));
</script>"""

#: What a page in between sends when a goto replaces it: the line it ran on, then one for each of its three listeners.
EVENTS_OF_A_REPLACED_PAGE = 4


class Sites:
    def __init__(self):
        self.requests = collections.Counter()
        requests = self.requests
        self.beacons = []
        beacons = self.beacons

        class Handler(BaseHTTPRequestHandler):
            timeout = 10

            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path != "/favicon.ico":
                    requests["%s %s" % (self.headers.get("Host", "").split(":")[0], self.path)] += 1
                body = MOVED_PAGE if self.path.startswith("/moved") else (
                    "<!doctype html><title>%s</title><p>%s" % (self.path, self.path)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                query = parse_qs(urlsplit(self.path).query)
                beacons.append((query["n"][0], int(query["at"][0]), query["event"][0]))
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def seen(self, n):
        """The events the page in between of round ``n`` sent, in the order it saw them."""
        return [event for _, event in sorted((at, event) for of, at, event in list(self.beacons) if of == n)]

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
    sites.beacons.clear()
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
            seen[(round_, delay)], between[(round_, delay)] = "%d-%s" % (round_, delay), moved
            expected.update(("127.0.0.1 /start" + key, "localhost /moved" + key, "127.0.0.1 /next" + key))
            page.close()
    # A beacon is on its way when the page is gone: wait until each page that was heard from has sent all it had. The
    # limit of time only ends the wait for a beacon that never comes, and the assertion then tells which one.
    deadline = time.monotonic() + 10
    while True:
        heard = {which: sites.seen(n) for which, n in seen.items()}
        if all(len(events) >= EVENTS_OF_A_REPLACED_PAGE for which, events in heard.items()
               if events or which[1] is SETTLED) or time.monotonic() > deadline:
            break
        time.sleep(0.05)
    seen = heard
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
