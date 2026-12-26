"""In a real browser, a tag given as `content` that the page's Content Security Policy refuses raises [F448].

Stock Playwright raises there: `_raceWithCSPError` in packages/playwright-core/src/server/frames.ts, tag v1.61.0, throws the console line
of the refusal. Ours answered the element as if it had worked.

The signal is `securitypolicyviolation` on the element, read from the client's world, so the language of Firefox does not matter: the
session in Italian is here for that. Only a refusal of the inserted element counts, and only an enforced one. No call here waits for the
page's own count of violations: each event is dispatched before the call that inserted the element answers, and the page's list is read
at once.
"""
from __future__ import annotations

import http.server
import threading

import pytest

pytestmark = pytest.mark.e2e

POLICY = "script-src 'nonce-x'; style-src 'none'"
LOOSE = "script-src 'unsafe-inline'; style-src 'none'"
HEADERS = {
    "/header": ("Content-Security-Policy", POLICY),
    "/report-only": ("Content-Security-Policy-Report-Only", POLICY),
    "/loose": ("Content-Security-Policy", LOOSE),
}
META = '<meta http-equiv="Content-Security-Policy" content="%s">' % POLICY
PAGE = """<!doctype html><head>%s</head><body><p id="p">p</p>
<script nonce="x">
window.violations = [];
document.addEventListener('securitypolicyviolation',
    e => violations.push([e.effectiveDirective, e.disposition, e.target.nodeName]));
</script>"""
SEEN = "[window.added, window.asModule, getComputedStyle(document.getElementById('p')).color]"


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in HEADERS and self.path != "/meta":
            self.send_error(404)
            return
        body = (PAGE % (META if self.path == "/meta" else "")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        if self.path in HEADERS:
            self.send_header(*HEADERS[self.path])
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


def _session(binary, **options):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(seed=4469, binary_path=binary, headless=True, **options)


def test_a_refused_tag_raises_and_the_page_hears_what_it_would_hear(firefox_binary, site):
    from invisible_playwright.sync_api import Error

    with _session(firefox_binary) as browser:
        page = browser.new_page()
        for path in ("/header", "/meta"):
            page.goto(site + path)
            black = page.evaluate(SEEN)[2]
            with pytest.raises(Error, match="Content-Security-Policy.*script-src-elem"):
                page.add_script_tag(content="window.added = 7")
            with pytest.raises(Error, match="Content-Security-Policy.*script-src-elem"):
                page.add_script_tag(content="window.asModule = 1", type="module")
            with pytest.raises(Error, match="Content-Security-Policy.*style-src-elem"):
                page.add_style_tag(content="#p { color: rgb(4, 5, 6) }")
            assert page.evaluate("violations") == [["script-src-elem", "enforce", "SCRIPT"],
                                                   ["script-src-elem", "enforce", "SCRIPT"],
                                                   ["style-src-elem", "enforce", "STYLE"]], path
            assert page.evaluate(SEEN) == [None, None, black], path
            # the refused elements stay in the page, as with stock
            assert page.evaluate("[document.scripts.length, document.querySelectorAll('style').length]") == [3, 1], path


def test_a_policy_that_only_reports_runs_the_tag(firefox_binary, site):
    with _session(firefox_binary) as browser:
        page = browser.new_page()
        page.goto(site + "/report-only")
        page.add_script_tag(content="window.added = 7")
        page.add_style_tag(content="#p { color: rgb(4, 5, 6) }")
        assert page.evaluate(SEEN) == [7, None, "rgb(4, 5, 6)"]
        assert page.evaluate("violations") == [["script-src-elem", "report", "SCRIPT"], ["style-src-elem", "report", "STYLE"]]


def test_a_violation_of_something_else_during_the_call_does_not_raise(firefox_binary, site):
    with _session(firefox_binary) as browser:
        page = browser.new_page()
        page.goto(site + "/loose")
        # The <style> is filled before it is appended: Firefox checks the policy at every update of an inline style, the empty one too (LinkStyle::DoUpdateStyleSheet), so appending it first is two violations.
        page.add_script_tag(content="window.added = 7;"
                                    " const s = document.createElement('style'); s.textContent = 'p {}'; document.head.appendChild(s)")
        assert page.evaluate("window.added") == 7
        assert page.evaluate("violations") == [["style-src-elem", "enforce", "STYLE"]]


def test_the_refusal_raises_in_a_session_in_italian(firefox_binary, site):
    from invisible_playwright.sync_api import Error

    with _session(firefox_binary, locale="it-IT") as browser:
        page = browser.new_page()
        page.goto(site + "/header")
        assert page.evaluate("navigator.language") == "it-IT"
        with pytest.raises(Error, match="Content-Security-Policy.*script-src-elem"):
            page.add_script_tag(content="window.added = 7")
