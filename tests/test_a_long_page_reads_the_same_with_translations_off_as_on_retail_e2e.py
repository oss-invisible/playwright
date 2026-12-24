"""A long page in another language reads on ours as on retail Firefox 159, although ours has page translation switched off.

The product sets ``browser.translations.enable`` to false; retail has it true. With it on, the Translations actor runs on every http load, on the main thread of the content process. A page
cannot read the pref, so what could tell the two apart is what the actor does: the document, the requests the server sees, and time. All three are read here, on ours and on retail Firefox
159 (the reference of ``tests/_retail_reference.py``, driven by Marionette alone). Both browsers are open and their loads go in turn, one of retail and one of ours, so the load of the
machine at one moment falls on the two alike; each browser has a local server of its own, so a request is counted for the browser that made it.

THE PAGE. ``lang="fr"``, long text in French, German and Italian, no subresource. It records itself: its ``outerHTML`` 0, 2 and 10 seconds after ``load``, the entry of its navigation, the
long tasks it is told of (``PerformanceObserver``; the entry types a browser supports are part of the record) and the longest gap between two turns of a ``setTimeout(0)`` chain over the
first 2 seconds. ``LOADS`` loads on each browser, each in a window of its own, the same gesture on the two: ``new_page`` of the client is a new window on ours, so retail opens a new WINDOW too.

TWO ARMS, each a test of its own, with the same verdict: ``new-page`` judges the first load of the new window; ``same-page`` judges a second ``goto`` in a page that is already open (its first
load is not judged, and the second starts once that document has read itself 2 s after ``load``).

VERDICT. The same documents (each of the three readings, in every load), the same supported entry types, the same requests seen by the server, and no time that tells the two browsers apart
beyond the one declared below: for each reading of ``TIMES`` the exact one-sided rank-sum p that ours is longer, and the p that ours is shorter, are both above ``ALPHA`` (the statistics of the
twin of the response bodies). The requests are compared without ``/favicon.ico``, which retail too asks for in some loads and not in others. The times are counted from ``responseEnd``, so the cost of the request itself is not in them. A retail that cannot be driven, or whose translation pref is not true, is BROKEN
CONTROL: no finding about ours.

DECLARED DIFFERENCE (F372, GitHub run 51577868939), what is left of it: ours is longer than retail from ``responseEnd`` to ``domContentLoadedEventEnd`` and to ``loadEventEnd``. Juggler's
modules are imported at the birth of a content process, not at its first document; with that, in run 51581376226 (24 loads of a new page per browser, medians of the first interval, ms) retail
read 26.5 on Linux and 32 on Windows, ours 34.5 and 37 (47 and 47 without it). A known
difference from retail, held by this test: for ``DECLARED_LONGER`` the p that ours is longer must be ``ALPHA`` or below, so it is red when the difference is gone (the declaration then goes) or when
ours is shorter; on every other reading a difference is red.
stock-test: tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py::test_a_long_page_in_another_language_reads_as_on_retail
"""
from __future__ import annotations

import contextlib
import threading
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable, Dict, Iterator, List

import pytest
from _retail_reference import Driver, PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _stock_twin import MARIONETTE_ARGS, RETAIL_FOCUS_PREFS, BrokenControl, Chrome
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S, launch_case
from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import ALPHA, _fresh_page, _handles, _keep, _rank_sum_p

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
LOADS = 10
PREF = "browser.translations.enable"
PREF_JS = "return JSON.stringify({value: Services.prefs.getBoolPref('%s')});" % PREF
#: The readings of time, per load, in ms, and what each is.
TIMES = {"dom_content_loaded": "responseEnd to domContentLoadedEventEnd",
         "load": "responseEnd to loadEventEnd",
         "longest_gap": "the longest gap between two turns of the zero-delay timer chain in the first 2 s",
         "long_tasks": "the total duration of the long tasks"}
#: The readings of time that F372 declares (module docstring).
DECLARED_LONGER = ("dom_content_loaded", "load")
#: The three instants, in ms after ``load``, at which the page reads its own document.
SNAPSHOTS = (0, 2000, 10000)

_TEXT = {
    "fr": "Le petit village se réveille lentement sous la brume du matin, et les boulangers préparent le pain avant que les premiers voisins ne traversent la place.",
    "de": "Am frühen Morgen öffnen die Händler ihre Läden, während die Kinder mit ihren Fahrrädern zur Schule fahren und die Straßen langsam voller werden.",
    "it": "Nel pomeriggio il mercato si riempie di voci, di profumi di frutta matura e di persone che discutono del tempo e dei prezzi del giorno.",
}
_BODY = "".join('<section lang="%s">%s</section>' % (lang, "".join("<p>%s</p>" % text for _ in range(120))) for lang, text in _TEXT.items())
PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Une journée au village</title><script>
window.probe = {snapshots: [], gap: 0, longTasks: [], types: PerformanceObserver.supportedEntryTypes.slice(), done: false};
if (probe.types.includes('longtask')) { new PerformanceObserver(list => { for (const e of list.getEntries()) probe.longTasks.push(e.duration); }).observe({entryTypes: ['longtask']}); }
{ const start = performance.now(); let last = start;
  const turn = () => { const now = performance.now(); probe.gap = Math.max(probe.gap, now - last); last = now; if (now - start < 2000) setTimeout(turn, 0); };
  setTimeout(turn, 0); }
addEventListener('load', () => { for (const ms of %s) setTimeout(() => {
  probe.snapshots.push(document.documentElement.outerHTML);
  if (probe.snapshots.length === %d) probe.done = true;
}, ms); });
</script></head><body>%s</body></html>""" % (list(SNAPSHOTS), len(SNAPSHOTS), _BODY)

READ_JS = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {snapshots: window.probe.snapshots, types: window.probe.types,
          times: {dom_content_loaded: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd, longest_gap: window.probe.gap,
                  long_tasks: window.probe.longTasks.reduce((a, b) => a + b, 0)}}; })()"""


class _Site:
    """The local server of one browser of the twin; ``requests`` is the path of every request, in the order of arrival."""

    def __init__(self) -> None:
        self.requests: List[str] = []
        lock = threading.Lock()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                with lock:
                    site.requests.append(self.path)
                found = self.path == "/page"
                body = PAGE.encode("utf-8") if found else b""
                self.send_response(200 if found else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self._handler = Handler
        self._server = None

    def __enter__(self) -> "_Site":
        self._server = LocalServer(("127.0.0.1", 0), self._handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()

    def url(self, path: str) -> str:
        assert self._server is not None
        return "http://127.0.0.1:%d%s" % (self._server.server_address[1], path)


@contextlib.contextmanager
def _new_window(driver: Driver) -> Iterator[Driver]:
    """A window of its own for the steps of the block, closed at its end: ``new_page`` of the client on ours (``_fresh_page``), a new window of the same Marionette session on retail."""
    if driver.kind == "ours":
        with _fresh_page(driver) as page:
            yield page
        return
    session = driver.session                        # type: ignore[attr-defined]
    opened = session.call("content", "WebDriver:NewWindow", {"type": "window", "focus": True})["handle"]
    session.call("content", "WebDriver:SwitchToWindow", {"handle": opened, "name": opened, "focus": True})
    try:
        yield driver
    finally:
        left = _handles(session.call("content", "WebDriver:CloseWindow", {}))
        session.call("content", "WebDriver:SwitchToWindow", {"handle": left[0], "name": left[0], "focus": True})


def _load(site: _Site, driver: Driver, same_page: bool) -> Dict[str, Any]:
    """One judged load of the page in a window of its own: its first load, or with ``same_page`` the second ``goto`` of the page already open."""
    with _new_window(driver) as page:
        page.goto(site.url("/page"))
        if same_page:
            wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
            page.goto(site.url("/page"))
        wait_until(lambda: page.eval("window.probe.done"), DEADLINE_S, lambda: page.wait_for_timeout(100))
        return page.eval(READ_JS)


def _reference(step: Callable[[], Any]) -> Any:
    """A step on retail: whatever stops it stops no finding about ours."""
    try:
        return step()
    except Exception as exc:        # noqa: BLE001
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 could not be driven: %s: %s" % (type(exc).__name__, exc)) from exc


def _verdict(retail: Dict[str, Any], ours: Dict[str, Any]) -> List[str]:
    """What tells ours from retail in the two records."""
    out: List[str] = []
    if ours["requests"] != retail["requests"]:
        out.append("the requests the server saw: ours %r, retail %r" % (ours["requests"], retail["requests"]))
    reference = retail["loads"][0]
    for number, load in enumerate(ours["loads"], 1):
        if load["types"] != reference["types"]:
            out.append("load %d: the entry types of PerformanceObserver: ours %r, retail %r" % (number, load["types"], reference["types"]))
        for at, mine, theirs in zip(SNAPSHOTS, load["snapshots"], reference["snapshots"]):
            if mine != theirs:
                where = next((i for i, (a, b) in enumerate(zip(mine, theirs)) if a != b), min(len(mine), len(theirs)))
                out.append("load %d: the document %d ms after load differs at character %d: ours %r, retail %r" % (number, at, where, mine[where - 40:where + 80], theirs[where - 40:where + 80]))
        if len(load["snapshots"]) != len(SNAPSHOTS):
            out.append("load %d: the page read its document %d times (%d expected)" % (number, len(load["snapshots"]), len(SNAPSHOTS)))
    for name, what in TIMES.items():
        theirs = [load["times"][name] for load in retail["loads"]]
        mine = [load["times"][name] for load in ours["loads"]]
        for direction, p in (("longer", _rank_sum_p(theirs, mine)), ("shorter", _rank_sum_p(mine, theirs))):
            if direction == "longer" and name in DECLARED_LONGER:
                if p > ALPHA:
                    out.append("%s (%s): what F372 declares (run 51577868939) is gone, ours is no longer longer than retail, p %.2g: ours %r, retail %r" % (name, what, p, mine, theirs))
            elif p <= ALPHA:
                out.append("%s (%s): ours is %s than retail, p %.2g: ours %r, retail %r" % (name, what, direction, p, mine, theirs))
    return out


@pytest.mark.wall_clock       # the verdict reads durations of loads: the e2e run gives such a test the machine alone
@pytest.mark.parametrize("same_page", [False, True], ids=["new-page", "same-page"])
def test_a_long_page_in_another_language_reads_as_on_retail(same_page, firefox_binary, monkeypatch, request):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    executable = retail_executable()
    with _Site() as retail_site, _Site() as ours_site:
        # Marionette's recommended prefs turn translations off (remote/shared/RecommendedPreferences.sys.mjs:219): this reference reads them as a user's Firefox has them, and, its loads being
        # timed beside a window of ours that can cover it, with no occlusion tracking.
        session = RetailSession(executable, CASES[CASE][0], prefs=RETAIL_FOCUS_PREFS)
        _reference(session.__enter__)
        try:
            retail_driver = _reference(lambda: RetailDriver(session))
            retail_pref = _reference(lambda: retail_driver.chrome.script(PREF_JS)["value"])
            if retail_pref is not True:
                raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail profile has %s = %r" % (PREF, retail_pref))
            with launch_case(firefox_binary, CASE, extra_args=MARIONETTE_ARGS, extra_prefs={"marionette.port": 0}) as browser:
                context = browser.new_context()
                page = context.new_page()
                chrome = Chrome(page)
                try:
                    ours_pref = chrome.script(PREF_JS)["value"]
                    ours_driver = PlaywrightDriver(page, chrome)
                    retail_loads: List[Dict[str, Any]] = []
                    ours_loads: List[Dict[str, Any]] = []
                    for _ in range(LOADS):
                        retail_loads.append(_reference(lambda: _load(retail_site, retail_driver, same_page)))
                        ours_loads.append(_load(ours_site, ours_driver, same_page))
                finally:
                    chrome.close()
        finally:
            _reference(lambda: session.__exit__(None, None, None))
        retail = {"loads": retail_loads, "requests": sorted(path for path in retail_site.requests if path != "/favicon.ico")}
        ours = {"loads": ours_loads, "requests": sorted(path for path in ours_site.requests if path != "/favicon.ico")}
    _keep(request.node.name, {"retail": retail, "ours": ours, "pref": {"retail": retail_pref, "ours": ours_pref}})
    problems = _verdict(retail, ours)
    assert not problems, "a long page in another language (%s: retail %r, ours %r) does not read as on retail Firefox 159:\n  %s" % (PREF, retail_pref, ours_pref, "\n  ".join(problems))
