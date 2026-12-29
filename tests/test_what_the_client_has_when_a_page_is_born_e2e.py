"""What the client has when a page is born: a popup and a page it asked for, and what it can do with each at the ``page`` event.

A record of the engine as it is, written ahead of a change in where Juggler's agents of a new window are born: not in the window's
initial ``about:blank`` but with the first document that commits, with a command of the client, or at the end of a load that commits
none. The values below were read on the engine before the change, and the change keeps each one but one: a dropped popup has no
address yet at its context "page" event, which is what stock Playwright reads. The console and the errors a listener of the page
hears are stock Playwright's, not what was read then: the server says them after the `page` event.

Every test builds one dictionary of what it saw and compares it whole, so a red names every value that moved at once. Order comes
from events (the server's record of a request, a sentinel message, a second popup opened after the first), never from a pause.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable, Dict, List

import pytest

from _servers import LocalServer
from _waits import GESTURE_NEVER_EXPIRES, round_trip, wait_until

pytestmark = pytest.mark.e2e

# The new document writes what its own window holds, so a global is read as the page reads it (``evaluate`` reads through the caller's world).
_DOC = (b"<!doctype html><html><head><title>doc</title></head><body>doc<script>"
        b"window.ran = 'yes'; document.documentElement.setAttribute('data-marker', String(window.marker))</script></body></html>")
_NOISY = (b"<!doctype html><html><head><title>noisy</title></head><body>"
          b"<script>console.log('popup-log'); throw new Error('popup-boom')</script></body></html>")
_PROBE = (b"<!doctype html><html><head><title>probe</title><script>"
          b"window.atLoad = [window.fromInit === undefined ? null : window.fromInit, typeof window.triple, typeof window.whoami]"
          b"</script></head><body>probe</body></html>")

# Every popup is opened by a click on its own button, so the popup blocker has a gesture for each.
_MAIN = b"""<!doctype html><html><head><title>main</title></head><body>
<div id=buttons></div>
<a id=link target=_blank href="/doc?k=link">link</a>
<a id=opener-link target=_blank rel=opener href="/doc?k=opener-link">link with rel=opener</a>
<script>
function written(w) {
  w.marker = 'from-the-opener';
  w.document.body.innerHTML = '<p id="written">written</p>';
  w.console.log('in-popup');
  window.kept = w;
}
const actions = {
  url: () => window.open('/doc?k=url'),
  held: () => window.open('/held?k=held'),
  nourl: () => window.open(),
  blank: () => window.open('about:blank'),
  write: () => written(window.open('', '_blank')),
  writego: () => { const w = window.open('', '_blank'); written(w); w.location = '/doc?k=writego'; },
  early: () => { const w = window.open('/doc?k=early'); w.marker = 'from-the-opener'; },
  noisy: () => window.open('/noisy'),
  file: () => window.open('/file'),
  nocontent: () => window.open('/nocontent'),
  drop: () => window.open('/drop'),
  closed: () => { const w = window.open('/held?k=closed'); w.close(); window.kept = w; },
  closelater: () => { window.kept = window.open('/held?k=closelater'); },
  twoa: () => window.open('/held?k=a'),
  twob: () => window.open('/held?k=b'),
  ctxclose: () => window.open('/held?k=ctxclose'),
  probe: () => window.open('/probe'),
};
for (const [name, run] of Object.entries(actions)) {
  const button = document.createElement('button');
  button.id = name;
  button.textContent = name;
  button.onclick = run;
  document.getElementById('buttons').appendChild(button);
}
</script></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path, _, query = self.path.partition("?")
        key = query.partition("k=")[2]
        if path == "/held":
            self.server.site.arrived(key).set()
            self.server.site.released(key).wait()
        elif path in ("/nocontent", "/drop", "/file"):
            self.server.site.arrived(path[1:]).set()
        if path == "/drop":
            self.close_connection = True      # no answer at all: the connection is closed with the request read
            return
        if path == "/nocontent":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body, ctype, extra = _DOC, "text/html; charset=utf-8", []
        if path == "/main":
            body = _MAIN
        elif path == "/noisy":
            body = _NOISY
        elif path == "/probe":
            body = _PROBE
        elif path == "/file":
            body, ctype, extra = b"bytes", "application/octet-stream", [("Content-Disposition", "attachment; filename=f.bin")]
        try:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in extra:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass                              # the browser left before a held answer


class _Site:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._arrived: Dict[str, threading.Event] = {}
        self._released: Dict[str, threading.Event] = {}
        self.server = LocalServer(("127.0.0.1", 0), _Handler)
        self.server.site = self
        self.origin = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _event(self, table: Dict[str, threading.Event], key: str) -> threading.Event:
        with self._lock:
            return table.setdefault(key, threading.Event())

    def arrived(self, key: str) -> threading.Event:
        return self._event(self._arrived, key)

    def released(self, key: str) -> threading.Event:
        return self._event(self._released, key)

    def url(self, path: str) -> str:
        return self.origin + path

    def rel(self, url: str) -> str:
        return url[len(self.origin):] if url.startswith(self.origin) else url

    def close(self) -> None:
        with self._lock:
            for event in self._released.values():
                event.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def site():
    built = _Site()
    try:
        yield built
    finally:
        built.close()


@pytest.fixture(scope="module")
def browser(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False,
                             extra_prefs=GESTURE_NEVER_EXPIRES) as running:
        yield running


@pytest.fixture
def context(browser):
    built = browser.new_context()
    try:
        yield built
    finally:
        built.close()


@pytest.fixture
def page(context, site):
    built = context.new_page()
    built.goto(site.url("/main"), wait_until="load", timeout=30000)
    return built


def _popup(page: Any, button: str) -> Any:
    with page.expect_popup(timeout=30000) as info:
        page.click("#" + button)
    return info.value


def _until(context: Any, condition: Callable[[], Any], what: str) -> None:
    assert wait_until(condition, 30, round_trip(context)), "never happened: " + what


def _watch_console(context: Any) -> List[Any]:
    said: List[Any] = []
    context.on("console", lambda message: said.append((message.text, message.page)))
    return said


def _sentinel(context: Any, popup: Any, said: List[Any]) -> None:
    """A message of the popup, said now: every message said before it has reached the client when it has."""
    popup.evaluate("console.log('sentinel')")
    _until(context, lambda: any(text == "sentinel" for text, _ in said), "the sentinel message of the popup")


# 1. A popup with a URL.

def test_a_popup_with_a_url_is_its_document_at_the_page_event(context, page, site):
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append((popup, popup.url)))
    popup = _popup(page, "url")
    seen = {
        "url at the context page event": [site.rel(url) for _, url in reported],
        "url": site.rel(popup.url),
        "location at once": site.rel(popup.evaluate("location.href")),
        "opener() is the page": popup.opener() is page,
        "window.opener is set": popup.evaluate("window.opener !== null"),
        "pages": len(context.pages),
    }
    popup.wait_for_load_state("load", timeout=30000)
    seen["its script ran"] = popup.evaluate("window.ran")
    assert seen == {
        "url at the context page event": ["/doc?k=url"],
        "url": "/doc?k=url",
        "location at once": "/doc?k=url",
        "opener() is the page": True,
        "window.opener is set": True,
        "pages": 2,
        "its script ran": "yes",
    }, seen


def test_a_popup_of_a_server_that_answers_late_is_reported_with_the_answer(context, page, site):
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append(popup))
    page.click("#held")
    assert site.arrived("held").wait(30), "the popup never asked for its document"
    page.evaluate("1")                      # the events the engine sent before this round trip are handled
    seen: Dict[str, Any] = {"reported before the answer": len(reported)}
    site.released("held").set()
    _until(context, lambda: reported, "the popup's page event")
    popup = reported[0]
    seen["url"] = site.rel(popup.url)
    seen["location at once"] = site.rel(popup.evaluate("location.href"))
    seen["reported"] = len(reported)
    assert seen == {
        "reported before the answer": 0,
        "url": "/held?k=held",
        "location at once": "/held?k=held",
        "reported": 1,
    }, seen


# 2. A popup with no URL.

@pytest.mark.parametrize("opened", ["nourl", "blank"], ids=["window.open()", "window.open('about:blank')"])
def test_a_popup_with_no_url_is_an_about_blank_that_runs_at_once(context, page, site, opened):
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append(popup))
    popup = _popup(page, opened)
    seen = {
        "url": popup.url,
        "location": popup.evaluate("location.href"),
        "readyState": popup.evaluate("document.readyState"),
        "window.opener is set": popup.evaluate("window.opener !== null"),
        "opener() is the page": popup.opener() is page,
        "reported": len(reported),
        "pages": len(context.pages),
    }
    assert seen == {
        "url": "about:blank",
        "location": "about:blank",
        "readyState": "complete",
        "window.opener is set": True,
        "opener() is the page": True,
        "reported": 1,
        "pages": 2,
    }, seen


# 3. The opener writes into the popup before any navigation of it.

def test_what_the_opener_writes_into_a_popup_is_what_the_client_reads_there(context, page, site):
    said = _watch_console(context)
    popup = _popup(page, "write")
    _sentinel(context, popup, said)
    seen = {
        "url": popup.url,
        "global": popup.evaluate("window.marker === undefined ? null : window.marker"),
        "body": popup.evaluate("document.body.innerHTML"),
        "console, and whether it is the popup's": [(text, where is popup) for text, where in said],
    }
    assert seen == {
        "url": "about:blank",
        "global": "from-the-opener",
        "body": '<p id="written">written</p>',
        "console, and whether it is the popup's": [("in-popup", True), ("sentinel", True)],
    }, seen


def test_what_the_opener_writes_before_navigating_a_popup(context, page, site):
    said = _watch_console(context)
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append((popup, popup.url)))
    popup = _popup(page, "writego")
    popup.wait_for_url(site.url("/doc?k=writego"), timeout=30000)
    popup.wait_for_load_state("load", timeout=30000)
    _sentinel(context, popup, said)
    seen = {
        "url at the context page event": [site.rel(url) for _, url in reported],
        "url": site.rel(popup.url),
        "global through evaluate": popup.evaluate("window.marker === undefined ? null : window.marker"),
        "global the new document read": popup.evaluate("document.documentElement.getAttribute('data-marker')"),
        "written node": popup.evaluate("document.getElementById('written') !== null"),
        "console, and whether it is the popup's": [(text, where is popup) for text, where in said],
    }
    assert seen == {
        "url at the context page event": ["about:blank"],
        "url": "/doc?k=writego",
        "global through evaluate": None,
        # Firefox gives the new document the same window only when the initial about:blank has not committed
        # (nsGlobalWindowOuter::WouldReuseInnerWindow), and window.open('') commits it at once.
        "global the new document read": "undefined",
        "written node": False,
        "console, and whether it is the popup's": [("in-popup", True), ("sentinel", True)],
    }, seen


def test_what_the_opener_writes_before_the_first_document_of_a_popup_commits(context, page, site):
    # The initial about:blank has not committed yet, so Firefox gives the document of the URL the same window.
    popup = _popup(page, "early")
    popup.wait_for_url(site.url("/doc?k=early"), timeout=30000)
    popup.wait_for_load_state("load", timeout=30000)
    assert popup.evaluate("document.documentElement.getAttribute('data-marker')") == "from-the-opener"


# 4. The console and the errors of a popup with a URL.

def test_the_console_and_the_error_of_a_popup_reach_the_client(context, page, site):
    said = _watch_console(context)
    errors: List[str] = []
    of_page: Dict[str, List[str]] = {"console": [], "pageerror": []}
    context.on("weberror", lambda error: errors.append(error.error.message))

    def listen(popup: Any) -> None:
        popup.on("console", lambda message: of_page["console"].append(message.text))
        popup.on("pageerror", lambda error: of_page["pageerror"].append(error.message))

    context.on("page", listen)
    popup = _popup(page, "noisy")
    popup.wait_for_load_state("load", timeout=30000)
    _sentinel(context, popup, said)
    seen = {
        "console of the context": [text for text, _ in said],
        "weberror of the context": errors,
        "console of the page": of_page["console"],
        "pageerror of the page": of_page["pageerror"],
    }
    assert seen == {
        "console of the context": ["popup-log", "sentinel"],
        # The name is apart from the message, as stock Playwright splits an error (`_page_error`, held by
        # test_a_page_error_carries_the_name_message_and_stack_stock_gives.py).
        "weberror of the context": ["popup-boom"],
        # A listener added on the page at its context "page" event hears what the document said while loading: stock Playwright
        # keeps it and says it after `page`, the errors first (`Page._markInitialized`, driver 1.61.1 coreBundle.js:21441-21446).
        "console of the page": ["popup-log", "sentinel"],
        "pageerror of the page": ["popup-boom"],
    }, seen


# 5. A popup whose URL ends in a download, a 204 or a dropped connection.

def test_a_popup_of_a_download_is_reported_closed_and_the_download_is_the_openers(context, page, site):
    reported: List[Any] = []
    downloads: List[Any] = []
    context.on("page", lambda popup: reported.append((popup, popup.url)))
    context.on("page", lambda popup: popup.on("download", lambda d: downloads.append(("popup", site.rel(d.url), d.suggested_filename))))
    page.on("download", lambda d: downloads.append(("opener", site.rel(d.url), d.suggested_filename)))
    page.click("#file")
    _until(context, lambda: downloads, "the download event")
    other = _popup(page, "url")          # opened after: what the first one does has happened when this one is reported
    popup = reported[0][0]
    seen = {
        "url at the context page event": [url for _, url in reported[:1]],
        "the popup is closed": popup.is_closed(),
        "downloads": downloads,
        "pages": len(context.pages),
        "the later popup": site.rel(other.url),
    }
    assert seen == {
        "url at the context page event": [""],
        "the popup is closed": True,
        "downloads": [("opener", "/file", "f.bin")],
        "pages": 2,
        "the later popup": "/doc?k=url",
    }, seen


def test_a_popup_of_a_204_is_never_reported(context, page, site):
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append(popup))
    page.click("#nocontent")
    assert site.arrived("nocontent").wait(30), "the popup never asked for its document"
    other = _popup(page, "url")          # opened after: a page event of the first would have come before this one's
    seen = {
        "reported": [site.rel(popup.url) for popup in reported],
        "pages": [site.rel(p.url) for p in context.pages],
        "the later popup": site.rel(other.url),
    }
    assert seen == {
        "reported": ["/doc?k=url"],
        "pages": ["/main", "/doc?k=url"],
        "the later popup": "/doc?k=url",
    }, seen


def test_a_popup_of_a_dropped_connection(context, page, site):
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append((popup, popup.url)))
    page.click("#drop")
    assert site.arrived("drop").wait(30), "the popup never asked for its document"
    wait_until(lambda: reported, 30, round_trip(context))
    # The address of the error page reaches the client when that page commits, which neither the request nor the page event waits for.
    wait_until(lambda: [site.rel(popup.url) for popup, _ in reported] == ["/drop"], 30, round_trip(context))
    seen = {
        "url at the context page event": [site.rel(url) for _, url in reported],
        "url and closed": [(site.rel(popup.url), popup.is_closed()) for popup, _ in reported],
        "pages": len(context.pages),
    }
    assert seen == {
        # As stock Playwright reads it: a popup has no address yet at its "page" event.
        "url at the context page event": [""],
        "url and closed": [("/drop", False)],
        "pages": 2,
    }, seen


# 6. Init scripts and bindings of the context, as a popup's documents see them.

_SEEN_BY_A_DOCUMENT = """async () => ({
    init: window.fromInit === undefined ? null : window.fromInit,
    triple: typeof window.triple === 'function' ? await window.triple(2) : null,
    whoami: typeof window.whoami === 'function' ? await window.whoami('popup') : null,
})"""


@pytest.fixture
def prepared(context, site):
    """A context with an init script and two bindings before its first page: the page, and what the bindings were called with."""
    calls: List[Any] = []
    context.add_init_script("window.fromInit = (window.fromInit || 0) + 1")
    context.expose_function("triple", lambda n: n * 3)

    def whoami(source: Dict[str, Any], tag: str) -> str:
        calls.append((source["page"], tag))
        return tag

    context.expose_binding("whoami", whoami)
    opener = context.new_page()
    opener.goto(site.url("/main"), wait_until="load", timeout=30000)
    return opener, calls


def test_the_init_script_and_the_bindings_are_in_a_popup_from_its_first_script(prepared, site):
    opener, calls = prepared
    popup = _popup(opener, "probe")
    popup.wait_for_load_state("load", timeout=30000)
    seen = {"at its first script": popup.evaluate("window.atLoad"), "after": popup.evaluate(_SEEN_BY_A_DOCUMENT),
            "the binding's page is the popup": [(where is popup, tag) for where, tag in calls]}
    assert seen == {
        "at its first script": [1, "function", "function"],
        "after": {"init": 1, "triple": 6, "whoami": "popup"},
        "the binding's page is the popup": [(True, "popup")],
    }, seen


@pytest.mark.parametrize("opened", ["nourl", "blank"], ids=["window.open()", "window.open('about:blank')"])
def test_the_init_script_and_the_bindings_in_the_about_blank_of_a_popup(prepared, opened):
    opener, calls = prepared
    popup = _popup(opener, opened)
    seen = {"in the about:blank": popup.evaluate(_SEEN_BY_A_DOCUMENT),
            "the binding's page is the popup": [(where is popup, tag) for where, tag in calls]}
    assert seen == {
        "in the about:blank": {"init": 1, "triple": 6, "whoami": "popup"},
        "the binding's page is the popup": [(True, "popup")],
    }, seen


# 7. A link with target=_blank: noopener by default, and rel=opener.

@pytest.mark.parametrize("link,opener_set", [("link", False), ("opener-link", True)], ids=["default", "rel=opener"])
def test_a_link_that_opens_a_tab_reaches_the_client_with_its_opener(context, page, site, link, opener_set):
    popup = _popup(page, link)
    popup.wait_for_load_state("load", timeout=30000)
    seen = {
        "url": site.rel(popup.url),
        "window.opener is set": popup.evaluate("window.opener !== null"),
        "opener() is the page": popup.opener() is page,
    }
    assert seen == {"url": "/doc?k=" + link, "window.opener is set": opener_set, "opener() is the page": True}, seen


# 8. A popup closed before it navigates, two popups at once, a context closed while a popup is not born.

def test_a_popup_the_opener_closes_at_once(context, page, site):
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append((popup, popup.url)))
    page.click("#closed")
    _until(context, lambda: reported, "the page event of the closed popup")
    other = _popup(page, "url")          # opened after the first was reported, so this wait takes its own event
    seen = {
        "the opener reads it closed": page.evaluate("window.kept.closed"),
        "reported": [(site.rel(url), popup.is_closed()) for popup, url in reported],
        "pages": len(context.pages),
        "the later popup": site.rel(other.url),
    }
    assert seen == {
        "the opener reads it closed": True,
        "reported": [("", True), ("/doc?k=url", False)],
        "pages": 2,
        "the later popup": "/doc?k=url",
    }, seen


def test_a_popup_the_opener_closes_before_its_answer(context, page, site):
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append((popup, popup.url)))
    page.click("#closelater")
    assert site.arrived("closelater").wait(30), "the popup never asked for its document"
    page.evaluate("window.kept.close()")
    # as for the popup closed at once: its page event before ``_popup``, which would else take it for its own
    _until(context, lambda: reported and page.evaluate("window.kept.closed"), "the closed popup reported")
    other = _popup(page, "url")          # opened after: what the first one does has happened when this one is reported
    seen = {
        "reported": [(site.rel(url), popup.is_closed()) for popup, url in reported],
        "pages": len(context.pages),
        "the later popup": site.rel(other.url),
    }
    assert seen == {
        "reported": [("", True), ("/doc?k=url", False)],
        "pages": 2,
        "the later popup": "/doc?k=url",
    }, seen


def test_two_popups_opened_together_are_each_their_own(context, page, site):
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append(popup))
    page.click("#twoa")
    page.click("#twob")
    assert site.arrived("a").wait(30) and site.arrived("b").wait(30), "a popup never asked for its document"
    site.released("b").set()
    site.released("a").set()
    _until(context, lambda: len(reported) == 2, "both page events")
    seen = {
        "url and location": sorted((site.rel(p.url), site.rel(p.evaluate("location.href"))) for p in reported),
        "openers": [p.opener() is page for p in reported],
        "pages": len(context.pages),
    }
    assert seen == {
        "url and location": [("/held?k=a", "/held?k=a"), ("/held?k=b", "/held?k=b")],
        "openers": [True, True],
        "pages": 3,
    }, seen


def test_a_context_closes_while_a_popup_is_not_born(browser, site):
    context = browser.new_context()
    reported: List[Any] = []
    context.on("page", lambda popup: reported.append(popup))
    opener = context.new_page()
    opener.goto(site.url("/main"), wait_until="load", timeout=30000)
    reported.clear()
    opener.click("#ctxclose")
    assert site.arrived("ctxclose").wait(30), "the popup never asked for its document"
    context.close()
    site.released("ctxclose").set()
    after = browser.new_context()
    try:
        later = after.new_page()
        later.goto(site.url("/main"), wait_until="load", timeout=30000)
        seen = {"reported": len(reported), "the browser still works": later.title()}
    finally:
        after.close()
    assert seen == {"reported": 0, "the browser still works": "main"}, seen


# 9. A page the client asks for.

def test_a_new_page_is_an_about_blank_that_runs_at_once(context):
    events: List[Any] = []
    context.on("page", lambda built: events.append((built, built.url)))
    built = context.new_page()
    seen = {
        "page events": len(events),
        "the event's page is the one returned": events[0][0] is built,
        "url at the event": events[0][1],
        "url": built.url,
        "location": built.evaluate("location.href"),
        "readyState": built.evaluate("document.readyState"),
        "window.opener is set": built.evaluate("window.opener !== null"),
    }
    assert seen == {
        "page events": 1,
        "the event's page is the one returned": True,
        "url at the event": "about:blank",
        "url": "about:blank",
        "location": "about:blank",
        "readyState": "complete",
        "window.opener is set": False,
    }, seen


# 10. Commands on a popup with no URL, sent as soon as it is reported.

def _evaluate(popup: Any, site: _Site) -> Any:
    return popup.evaluate("[1 + 1, location.href]")


def _set_content(popup: Any, site: _Site) -> Any:
    popup.set_content("<title>set</title><p id=p>set content</p>", timeout=30000)
    return [popup.inner_text("#p"), popup.title()]


def _add_init_script(popup: Any, site: _Site) -> Any:
    popup.add_init_script("window.fromInit = 'yes'")
    popup.goto(site.url("/doc?k=init"), timeout=30000)
    return popup.evaluate("window.fromInit === undefined ? null : window.fromInit")


def _expose_function(popup: Any, site: _Site) -> Any:
    popup.expose_function("twice", lambda n: n * 2)
    return popup.evaluate("async () => await window.twice(4)")


def _set_viewport_size(popup: Any, site: _Site) -> Any:
    popup.set_viewport_size({"width": 501, "height": 402})
    return popup.evaluate("[innerWidth, innerHeight]")


def _screenshot(popup: Any, site: _Site) -> Any:
    return popup.screenshot(timeout=30000)[:8] == b"\x89PNG\r\n\x1a\n"


def _goto(popup: Any, site: _Site) -> Any:
    popup.goto(site.url("/doc?k=goto"), timeout=30000)
    return [site.rel(popup.url), popup.title()]


def _close(popup: Any, site: _Site) -> Any:
    popup.close()
    return popup.is_closed()


@pytest.mark.parametrize("command,expected", [
    (_evaluate, [2, "about:blank"]),
    (_set_content, ["set content", "set"]),
    (_add_init_script, "yes"),
    (_expose_function, 8),
    (_set_viewport_size, [501, 402]),
    (_screenshot, True),
    (_goto, ["/doc?k=goto", "doc"]),
    (_close, True),
], ids=["evaluate", "set_content", "add_init_script", "expose_function", "set_viewport_size", "screenshot", "goto", "close"])
def test_a_command_on_a_popup_with_no_url_runs_at_the_page_event(context, page, site, command, expected):
    popup = _popup(page, "nourl")
    assert command(popup, site) == expected
