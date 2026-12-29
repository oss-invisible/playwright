"""The client hears the request, the response and the end of the first document of a page another page opened, as on stock.

A popup asks for its document in the very task that builds it. If the session of the new page is made later than that,
the client never hears of the document: no ``request``, no ``response``, no ``requestfinished``. Six ways of opening a
page are read, on a context that listens before the gesture, with a route and without, and on one that does not listen.
The expected value is what Playwright's own Firefox gives to the same steps with the stock client, never a number of ours.
"""
from __future__ import annotations

import importlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from invisible_playwright import InvisiblePlaywright

import _reference_profile
from _popup_geometry import in_a_thread_of_its_own
from _waits import GESTURE_NEVER_EXPIRES

pytestmark = pytest.mark.e2e

FORMS = ("popup", "popup_noopener", "link", "link_opener", "tab", "tab_noopener")
MODES = ("events", "route", "late")
EVENTS = ("request", "response", "requestfinished")

OPENER = """<!doctype html><title>o</title>
<button id=popup>popup</button> <button id=popup_noopener>popup, noopener</button>
<a id=link target=_blank>link</a> <a id=link_opener target=_blank rel=opener>link, opener</a>
<button id=tab>tab</button> <button id=tab_noopener>tab, noopener</button>
<script>
const mode = new URLSearchParams(location.search).get('m');
const to = form => '/d?c=' + form + '-' + mode;
const features = {popup: 'width=420,height=320', popup_noopener: 'noopener,width=420,height=320', tab: '', tab_noopener: 'noopener'};
for (const [form, spec] of Object.entries(features))
  document.getElementById(form).onclick = () => window.open(to(form), '_blank', spec);
for (const form of ['link', 'link_opener'])
  document.getElementById(form).href = to(form);
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = (OPENER if urlsplit(self.path).path == "/o" else "<!doctype html><title>d</title>ok").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def first_document(url):
    parts = urlsplit(url)
    return parse_qs(parts.query)["c"][0] if parts.path == "/d" else None


def read(browser, base):
    """What the client has of the first document of each new page: the events by name, in order, and the page's address."""
    seen = {}
    for mode in MODES:
        context = browser.new_context()
        heard = {}
        if mode != "late":
            for name in EVENTS:
                def listener(item, name=name, heard=heard):
                    request = item.request if name == "response" else item
                    case = first_document(request.url)
                    if case:
                        heard.setdefault(case, []).append(name)
                context.on(name, listener)
        if mode == "route":
            context.route("**/*", lambda route: route.continue_())
        opener = context.new_page()
        opener.goto(base + "/o?m=" + mode)
        for form in FORMS:
            case = "%s-%s" % (form, mode)
            with context.expect_page() as opened:
                opener.click("#" + form)
            page = opened.value
            page.wait_for_url(base + "/d?c=" + case, wait_until="load", timeout=30000)
            if mode != "late":
                for _ in range(50):
                    if "requestfinished" in heard.get(case, ()):
                        break
                    page.wait_for_timeout(100)
            seen[(form, mode)] = {"events": heard.get(case, []), "address": urlsplit(page.url).query}
            page.close()
        context.close()
    return seen


@pytest.fixture(scope="module")
def base():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module", params=(True, False), ids=("headless", "headed"))
def records(request, base, firefox_binary):
    headless = request.param

    def stock():
        sync_playwright = importlib.import_module("playwright.sync_api").sync_playwright
        with sync_playwright() as p:
            browser = p.firefox.launch(headless=headless, firefox_user_prefs=_reference_profile.prefs(GESTURE_NEVER_EXPIRES))
            try:
                return read(browser, base)
            finally:
                browser.close()

    theirs = in_a_thread_of_its_own(stock)
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=headless, humanize=False, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        ours = read(browser, base)
    return theirs, ours


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("form", FORMS)
def test_the_client_hears_the_first_document_of_a_new_page_as_on_stock(records, form, mode):
    theirs, ours = records
    if mode != "late":
        assert theirs[(form, mode)]["events"] == list(EVENTS), "the control did not hear the document: no finding about ours"
    assert ours[(form, mode)] == theirs[(form, mode)]
