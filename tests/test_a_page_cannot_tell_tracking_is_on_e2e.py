"""A page cannot tell whether the tracking is on.

The same engine runs twice, with a ``paid`` key (records and sends nothing) and with a laboratory key that tracks, against
a server of pages on 127.0.0.1; stock Firefox with stock Playwright runs the same steps first. The page and the server of
the page see the same: the events and their order, the requests, their headers (the two runs of ours), what the page can
list of itself, and how long its loads take (the tenth percentile of many loads: within 5%, or less than a step of the
page's clock apart, the margins under which two load times are the same). The test also proves that the tracking was
on: the tracked run leaves one diary at its tracking server, the other none, and none
before the browser closes.
"""
from __future__ import annotations

import asyncio
import statistics
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

from _lab_signer import write_lab_key
from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import OwnDisplay, differences, stock_client
from _tracking_server import TrackingServer
import _reference_profile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ci_two_looks import told_apart  # noqa: E402

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

ENGINE = "firefox-80"
#: Two load times of the same build within this ratio are the same, as are two less than a step of the page's clock apart (told_apart, scripts/ci_two_looks.py).
LOAD_MARGIN = 0.05
#: Pairs of loads in each of the two rounds, one with the tracking and one without, and how many of the first are the warm-up. How many it takes is read
#: from the loads of runs 52185689850 and 52185696539 (the engine of the line on a Linux runner): a load of the document takes 55 ms in the middle and
#: 148 ms at the 95th percentile. Resampling them, the tenth percentile of 160 pairs tells apart two sides that are the same in 1 run of 100, and two
#: sides 10% apart in 99 of 100. With the median of the ratios of the pairs in its place those are 14 and 91.
PAIRS, WARM_UP = 164, 4
#: The wait for the page's chain of requests gives up after this long: only so that a page that never ends it cannot hang.
LOAD_GUARD_S = 60.0

_SEEN = b"""<!doctype html><meta charset=utf-8><title>seen</title><link rel=icon href="data:,">
<script>
window.__events = [];
const note = (name) => window.__events.push(name);
document.addEventListener('readystatechange', () => note('readystatechange:' + document.readyState));
document.addEventListener('DOMContentLoaded', () => note('DOMContentLoaded'));
window.addEventListener('load', () => note('load'));
window.addEventListener('pageshow', (e) => note('pageshow:' + e.persisted));
for (const type of ['pointerdown', 'mousedown', 'focus', 'pointerup', 'mouseup', 'click', 'keydown', 'keypress',
                    'beforeinput', 'input', 'keyup', 'change', 'blur'])
  window.addEventListener(type, (e) => {
    if (!e.target.id) return;
    note(type + ':' + e.target.id + ':' + e.isTrusted);
    if (type === 'click') window.__stack = new Error().stack;
  }, true);
</script>
<link rel=stylesheet href="/s.css">
<input id=field><button id=go>go</button><img id=pic src="/p.png">
<script src="/a.js"></script>
"""

#: A document heavy enough for its load to be measured, and a chain of requests made one after the other. A request that fails ends the chain and
#: is kept in ``__error``; ``__i`` is the request the chain is at.
_TIMED = (b"<!doctype html><meta charset=utf-8><title>timed</title><link rel=icon href=\"data:,\">"
          + b"".join(b"<p>line %d of a long page that has to be laid out</p>" % i for i in range(3000))
          + b"""<script>
window.__done = false;
(async () => {
  try {
    const start = performance.now();
    for (let i = 0; i < 100; i++) { window.__i = i; await (await fetch('/tick?i=' + i)).text(); }
    window.__chain = performance.now() - start;
  } catch (error) {
    window.__error = String(error);
  }
  window.__done = true;
})();
</script>""")

_PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                     "1f15c4890000000d4944415478da63fcffff3f030005fe02fea7359a0000000049454e44ae426082")

_PAGES = {
    "/seen": ("text/html", _SEEN),
    "/timed": ("text/html", _TIMED),
    "/s.css": ("text/css", b"input { margin: 4px }"),
    "/a.js": ("text/javascript", b"fetch('/data').then((r) => r.text()).then((t) => { window.__data = t; });"),
    "/data": ("text/plain", b"data"),
    "/tick": ("text/plain", b"tick"),
    "/p.png": ("image/png", _PNG),
}

#: What the page reads of itself once the steps are done. Paint and event timings are left out: whether they exist yet when
#: the page is read depends on when the screen was painted, not on the tracking.
_READ = """() => ({
  events: window.__events,
  globals: Object.getOwnPropertyNames(window).sort(),
  navigator: Object.getOwnPropertyNames(Object.getPrototypeOf(navigator)).sort(),
  entries: performance.getEntries().filter((e) => e.entryType === 'navigation' || e.entryType === 'resource')
      .map((e) => e.entryType + ' ' + e.name.replace(location.origin, '')).sort(),
  stack: String(window.__stack).split(location.origin).join(''),
})"""


class _Site:
    """The server of the pages; ``requests`` is what it saw: method, path, headers in the order sent; ``answered`` the paths it wrote an answer to."""

    def __init__(self):
        self.requests = []
        self.answered = []
        self._server = None

    def __enter__(self):
        requests, answered = self.requests, self.answered

        class Handler(BaseHTTPRequestHandler):
            # A connection serves one request after the other, as a web server's does. With one per request (HTTP/1.0) the loads of this file open
            # about 67,000 connections in ten minutes, more than the ports Windows has for them (16,384) while each waits out its TIME_WAIT, and a
            # fetch then fails with NetworkError, with the tracking on or off (runs 52328461195 and 52334835813).
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

            def do_GET(self):
                path = self.path.partition("?")[0]
                requests.append((self.command, self.path, list(self.headers.items())))
                kind, body = _PAGES.get(path, ("text/plain", b""))
                self.send_response(200 if path in _PAGES else 404)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                answered.append(self.path)

            def log_message(self, *args):
                pass

        self._server = LocalServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self._server.server_address[1]
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()

    def taken(self):
        """The requests seen since the last call, sorted by method and path: parallel loads arrive in any order."""
        seen = sorted(self.requests, key=lambda r: (r[0], r[1]))
        del self.requests[:]
        return seen


def _steps(page, url):
    page.goto(url + "/seen")
    page.wait_for_function("window.__data !== undefined")
    page.click("#field")
    page.keyboard.type("ab")
    page.click("#go")
    return page.evaluate(_READ)


def _on_stock(url):
    def run():
        sync_playwright = stock_client()
        with sync_playwright() as p, OwnDisplay() as display:
            browser = p.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=_reference_profile.prefs())
            try:
                return _steps(browser.new_page(), url)
            finally:
                browser.close()

    return in_a_thread_of_its_own(run)


def _on_ours(firefox_binary, url):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=8001, binary_path=firefox_binary, humanize=False, headless=True) as browser:
        return _steps(browser.new_page(), url)


@pytest.fixture
def keys(tmp_path, monkeypatch):
    """``keys(name, server_url, kind)``: a tracking directory with that key, which the launches that follow read."""

    def use(name, server_url, kind):
        monkeypatch.setenv("INVISIBLE_TRACKING_DIR", write_lab_key(str(tmp_path / name), server_url, kind))
        monkeypatch.delenv("INVISIBLE_KEY", raising=False)

    return use


def test_the_events_the_requests_and_what_the_page_lists_are_the_same(firefox_binary, engine_at_least, keys):
    engine_at_least(ENGINE)
    with _Site() as site, TrackingServer() as server:
        stock = _on_stock(site.url)
        stock_requests = site.taken()
        keys("off", server.url, "paid")
        off = _on_ours(firefox_binary, site.url)
        off_requests = site.taken()
        assert server.diaries == [], "the run without tracking sent a diary"
        keys("on", server.url, "lab")
        on = _on_ours(firefox_binary, site.url)
        on_requests = site.taken()

    assert server.refused == [] and len(server.diaries) == 1, "the tracking was not on: %r" % server.refused
    assert any(entry["m"] == "Page.navigate" for entry in server.diaries[0].entries), server.diaries[0].entries

    assert "click:go:true" in stock["events"], "the steps did not reach the page of stock Firefox: %r" % stock["events"]
    for name, ours in (("without tracking", off), ("with tracking", on)):
        assert differences(stock["events"], ours["events"]) == [], "events %s: stock %r, ours %r" % (
            name, stock["events"], ours["events"])
    wanted = [(method, path) for method, path, _ in stock_requests]
    assert [(method, path) for method, path, _ in off_requests] == wanted, (off_requests, wanted)
    assert [(method, path) for method, path, _ in on_requests] == wanted, (on_requests, wanted)
    assert on_requests == off_requests, "the headers of a request change with the tracking"
    assert differences(off, on) == []


def _ticks(paths):
    """How many of ``paths`` are requests of the chain, and the last of them."""
    ticks = [path for path in paths if path.startswith("/tick?")]
    return "%d (last %s)" % (len(ticks), ticks[-1] if ticks else None)


async def _timed(browser, url, site, which):
    """(the duration of the navigation, the duration of the chain of requests), as the page measures them. ``which`` names the browser and the load
    in the message of a chain that does not end: what the page saw of it, and what the server saw of this load (one load at a time runs)."""
    page = await browser.new_page()
    try:
        asked, answered = len(site.requests), len(site.answered)

        async def stuck(how):
            return "%s: the chain of requests %s at request %s of 100; the server received %s and answered %s" % (
                which, how, await page.evaluate("window.__i"), _ticks([path for _, path, _ in site.requests[asked:]]),
                _ticks(site.answered[answered:]))

        await page.goto(url + "/timed")
        give_up = time.monotonic() + LOAD_GUARD_S
        while not await page.evaluate("window.__done"):
            if time.monotonic() > give_up:
                raise AssertionError(await stuck("was still waiting after %d s" % LOAD_GUARD_S))
        error = await page.evaluate("window.__error || null")
        if error:
            raise AssertionError(await stuck("failed with %r" % error))
        navigation = await page.evaluate("performance.getEntriesByType('navigation')[0].duration")
        return navigation, await page.evaluate("window.__chain")
    finally:
        await page.close()


def _tenth(values):
    """The tenth percentile. A machine only ever adds time to a load, so the low end of many loads is the load itself and the noise of the runner is in the
    rest; a cost the tracking puts on every load is in it."""
    return sorted(values)[len(values) // 10]


def test_the_loads_of_a_page_take_as_long_with_the_tracking_as_without(firefox_binary, engine_at_least, keys):
    engine_at_least(ENGINE)
    from invisible_playwright.async_api import InvisiblePlaywright

    def session():
        return InvisiblePlaywright(seed=8001, binary_path=firefox_binary, humanize=False, headless=True)

    async def run(site, server_url, order):
        kinds = {"off": "paid", "on": "lab"}
        first, second = order
        keys(first, server_url, kinds[first])
        async with session() as one:
            keys(second, server_url, kinds[second])
            async with session() as two:
                browsers = {first: one, second: two}
                left_before = len(server.diaries)
                pairs = []
                for number in range(PAIRS):
                    # The two take turns: a browser that has just closed a page loads the next one about twice as slowly
                    # as one that had a rest, so every timed load comes right after a load of the other browser.
                    pairs.append({name: await _timed(browsers[name], site.url, site, "tracking %s, the browser launched %s, pair %d" % (
                        name, "first" if name == first else "second", number)) for name in ("on", "off")})
                left_while_open = len(server.diaries) - left_before
        return pairs[WARM_UP:], left_while_open

    with _Site() as site, TrackingServer() as server:
        rounds = []
        # The browser launched first is not in the same place as the one launched second: a second round swaps them.
        for number, order in enumerate((("off", "on"), ("on", "off")), 1):
            pairs, left_while_open = in_a_thread_of_its_own(
                lambda order=order: asyncio.run(run(site, server.url, order)), timeout=600)
            assert left_while_open == 0, "a diary left while a page was open"
            # A long session sends its diary in pieces, and each names the first.
            tracked = {diary.header["first"] for diary in server.diaries}
            assert server.refused == [] and len(tracked) == number, "the tracking was not on: %r" % server.refused
            rounds.append(pairs)

    for index, what in enumerate(("navigation", "chain of requests")):
        sides = [{name: _tenth([pair[name][index] for pair in pairs]) for name in ("on", "off")} for pairs in rounds]
        ratio = statistics.geometric_mean([side["on"] / side["off"] for side in sides])
        apart_ms = statistics.mean(side["on"] - side["off"] for side in sides)
        assert 1 - LOAD_MARGIN <= ratio <= 1 + LOAD_MARGIN or not told_apart(apart_ms), (
            "the %s takes %.3f times as long with the tracking, %+.2f ms: %r" % (what, ratio, apart_ms, sides))
