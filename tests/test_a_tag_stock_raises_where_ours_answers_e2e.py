"""The two places where a tag given as `content` raises on stock Playwright's Firefox and is answered by ours [F448].

Stock reads the console line of the refusal (`_raceWithCSPError`, packages/playwright-core/src/server/frames.ts, tag v1.61.0), so it raises
for a policy that only reports and whatever the page does with the event. Ours reads `securitypolicyviolation` on the element, from the
client's world: an enforced refusal only, and a page whose own capture listener on `window` stops that event at once hides it.

Both browsers load the same two pages and get the same call. The script tag only: the console line reaches stock before its answer for a
script, after one more round trip, and nothing holds that order for a style.
"""
from __future__ import annotations

import http.server
import threading

import _reference_profile
import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

POLICY = "script-src 'nonce-x'"
# The page of /hidden takes the event before any listener added later on the same target.
HIDER = "<script nonce=\"x\">window.addEventListener('securitypolicyviolation', e => e.stopImmediatePropagation(), true);</script>"
PAGES = {
    "/report-only": ("Content-Security-Policy-Report-Only", ""),
    "/hidden": ("Content-Security-Policy", HIDER),
}


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in PAGES:
            self.send_error(404)
            return
        header, script = PAGES[self.path]
        body = ("<!doctype html><head>%s</head><body><p>p</p>" % script).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header(header, POLICY)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def site():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()


def _answers(browser, site):
    """For each page: what `add_script_tag` raised (None when it answered an element) and what the tag set in the page."""
    seen = {}
    page = browser.new_page()
    for path in PAGES:
        page.goto(site + path)
        try:
            page.add_script_tag(content="window.added = 7")
            raised = None
        except Exception as exc:        # the Error of either client; its text is asserted by the caller
            raised = str(exc)
        seen[path] = {"raised": raised, "added": page.evaluate("window.added || null")}
    page.close()
    return seen


def test_report_only_and_a_hidden_event_raise_on_stock_only(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    def on_stock():
        with stock_client()() as p:
            browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return _answers(browser, site)
            finally:
                browser.close()

    stock = in_a_thread_of_its_own(on_stock)
    for path in PAGES:
        assert "Content-Security-Policy" in (stock[path]["raised"] or ""), "the control did not raise on %s: %r" % (path, stock)
    assert [stock[path]["added"] for path in PAGES] == [7, None], stock
    with InvisiblePlaywright(seed=4469, binary_path=firefox_binary, headless=True) as browser:
        ours = _answers(browser, site)
    assert ours == {"/report-only": {"raised": None, "added": 7}, "/hidden": {"raised": None, "added": None}}
