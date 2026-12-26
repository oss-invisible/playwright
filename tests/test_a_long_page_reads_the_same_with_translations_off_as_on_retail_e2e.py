"""A long page in another language reads on ours as on retail Firefox 159, although ours has page translation switched off.

The product sets ``browser.translations.enable`` to false; retail has it true. With it on, the Translations actor runs on every http load, on the main thread of the content process. A page
cannot read the pref, so what could tell the two apart is what the actor does: the document, the requests the server sees, and time. All three are read here, on ours and on retail Firefox
159 (the reference of ``tests/_retail_reference.py``, driven by Marionette alone). Both browsers are open and their loads go in turn, one of retail and one of ours, so the load of the
machine at one moment falls on the two alike; each browser has a local server of its own, so a request is counted for the browser that made it.

THE PAGE. ``lang="fr"``, long text in French, German and Italian, no subresource. It records itself: its ``outerHTML`` 0, 2 and 10 seconds after ``load``, the entry of its navigation, the
long tasks it is told of (``PerformanceObserver``; the entry types a browser supports are part of the record) and the longest gap between two turns of a ``setTimeout(0)`` chain over the
first 2 seconds. ``LOADS`` loads on each browser, in rounds of one load each, the browser that goes first alternating, each in a window of its own, the same gesture on the two: ``new_page`` of the client is a new window on ours, so retail opens a new WINDOW too.

TWO ARMS, each a test of its own, with the same verdict: ``new-page`` judges the first load of the new window; ``same-page`` judges a second ``goto`` in a page that is already open (its first
load is not judged, and the second starts once that document has read itself 2 s after ``load``).

VERDICT. The same documents (each of the readings, in every load), the same supported entry types and the same requests seen by the server. The first ``DOCUMENT_LOADS`` loads of each browser wait for the
three readings of the document; the loads after them wait for the first two, and are read for the times. The requests are compared without ``/favicon.ico``, which retail too asks for in some loads
and not in others, and each request for the page is of one of two groups by its headers, the same rule on the two browsers (``_group``): the one a ``goto`` makes, with ``Sec-Fetch-User``, one per
``goto`` on ours as on retail; and the load in the background (a navigation of a document, ``Sec-Fetch-Site: none``, no ``Sec-Fetch-User``, no cookie, ``Pragma`` and ``Cache-Control``
``no-cache``). A request of neither group is red. The times are counted from ``responseEnd``, so the cost of the request itself is not in them. A retail that cannot be driven, or whose translation pref is not true, is BROKEN
CONTROL: no finding about ours.

A time reading that is not declared below: on the first ``DOCUMENT_LOADS`` loads, the exact one-sided rank-sum p that ours is longer, and the p that ours is shorter, are both above ``ALPHA`` (the
statistics of the twin of the response bodies).

DECLARED DIFFERENCE (F372), what is left of it: ours is longer than retail from ``responseEnd`` to ``domContentLoadedEventEnd`` and to ``loadEventEnd``, and in the longest gap of the timer chain (on a
new page under Windows and Linux, on the same page under Windows). Juggler's modules are imported at the birth of a content process, not at its first document; with that, in run 51581376226 (24 loads of a new page per browser,
medians, ms) retail read 26.5 from ``responseEnd`` to ``domContentLoadedEventEnd`` on Linux and 32 on Windows, ours 34.5 and 37 (47 and 47 without it); the gap 12 and 10.5, ours 14 and 14. A
declared reading is judged on all ``LOADS`` rounds, by the difference ours minus retail of each round, and of those differences the mean of the middle half. It is green from just above the floor to
the ceiling of ``DECLARED`` and red outside: at or below the floor the difference is gone (the declaration then goes; with a floor under zero, ours is shorter than retail by more than the
machines spread), above the ceiling it has grown.
stock-test: tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py::test_a_long_page_in_another_language_reads_as_on_retail

DECLARED DIFFERENCE (F383): retail sends the load in the background of a page that was visited many times and ours does not. In run 51609069431 each of the four jobs saw exactly one from retail,
295 to 297 s after the first ``goto``, and none from ours; with a different address at each ``goto`` (run 51606983255) retail sent none either. The cause is not proven; the likely one is the
thumbnail of the most visited sites of the new tab page, refreshed at the tick of five minutes (``browser/extensions/newtab/lib/SystemTickFeed.sys.mjs``, ``SYSTEM_TICK_INTERVAL``). The
declaration: retail sends at most one for each tick of five minutes of its session, ours none; red if ours sends one (the difference is gone, the declaration then goes).
stock-test: tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py::test_a_long_page_in_another_language_reads_as_on_retail

THE NUMBERS. A declared reading is not used with the rank-sum criterion (with ``LOADS`` = 10, 24, 40 it called the new-page difference of ``domContentLoadedEventEnd`` gone in 91, 44, 11 of 100
runs on Linux and 84, 15, 1 on Windows, bootstrap of the samples of run 51581376226). On a new page under Windows the difference grows with how slow the machine is (run 51614764635, 24 jobs,
one machine each: correlation 0.83 between the difference of ``loadEventEnd`` and the time of retail, difference from 7.3 to 32.1 ms), so a ceiling in ms measured in one run is not one of the
machines a run can get (gate 51610741143 was red at 21.9, 34.0 and 17.1 ms against 13, 13 and 7). The ceiling is there a ``Share`` of the median of retail over the loads of the same run: the
mean plus 3.09 standard deviations (99.9% of a normal distribution) of difference over median of retail in 25 jobs, those 24 and the job of that gate, rounded to the nearest 0.05: 0.60, 0.75, 1.30.
8 jobs with the published engine 77, whose content processes import Juggler at their first document (run 51616303405), read from 0.75 to 1.22 for ``domContentLoadedEventEnd`` and
from 0.76 to 1.06 for ``loadEventEnd``: losing the import at birth is red on both, not on the gap (0.54 to 1.29).
The gap of a new page under Windows has its floor there too, a ``Share``, by the same rule downwards: the difference of the gap grows with the machine as the others do (correlation 0.77 with the
median of retail; 6.0 ms, sd 3.6, from -0.15 to 14.1), and as a share it is closer to a normal one than in ms. 28 jobs of the engine 78 and 79, one machine each, the 24 of run 51614764635 and that
arm of the gates 51698951448, 51717192889, 51720888204 and 51726938765: mean of the middle half of each job over the median of retail, mean 0.457 (sd 0.228, from -0.014 to 0.940; skewness 0.42,
Jarque-Bera 0.9), mean -3.09 standard deviations -0.249, rounded to the nearest 0.05: -0.25. A floor of 0 was 2 standard deviations under the mean, and the job of gate 51726938765 read -0.15 ms
against a retail of 11: red for its machine. With this floor the loss of the difference of the gap alone is not told on a new page under Windows; the floors of 0 of the other two readings are
there for it (over the same 28 jobs they sit 3.50 and 3.06 standard deviations of the share under its mean). The ceilings on Linux new page are in ms, from the bootstrap of run 51581376226, and held in 8 Linux jobs of run 51614764635 (at
most 6.8, 7.7 and 3.6 ms against 17, 17 and 7); those of the same page on Linux come from run 51577868939. On the same page under Windows the ceilings of ``domContentLoadedEventEnd`` and
``loadEventEnd`` were in ms alone (6.8 and 8.0), the difference being said not to grow with the machine. That was wrong: over 60 readings of one engine in one job (27 jobs of the engine 78, 9 jobs of
gates of the 79, and the 12 jobs of runs 51828105778 and 51828487457, which read the 78 and the 79 side by side) the difference correlates 0.65 and 0.74 with the median of retail, and a job of the 79
on a slower machine was red (run 51823879333: 8.0 and 8.6 ms against a retail of 9.5 and 16). The difference has a part that does not move with the machine and one that grows: over the 27 jobs of
the engine 78 alone, one machine each (24 of run 51620968407 and that arm of the gates 51608221270, 51610741143 and 51617357981, the last one red on the gap with the rank-sum criterion), the
line on the median of retail is 2.11 ms plus 0.393 times it for ``domContentLoadedEventEnd`` (residual sd 0.37 ms) and 1.15 plus 0.354 for ``loadEventEnd`` (0.53 ms). So each ceiling is the widest
of two bounds, both the mean +3.09 standard deviations over those 27 jobs of the mean of the middle half of each job: in ms, rounded to 0.1 (``domContentLoadedEventEnd`` 5.19, sd 0.52: 6.8; ``loadEventEnd`` 5.62,
sd 0.79: 8.0), and as a ``Share``, that over the median of retail of the job, rounded to the nearest 0.05 (0.666, sd 0.058, from 0.567 to 0.783: 0.85; 0.446, sd 0.044, from 0.381 to 0.530: 0.60). The
share alone is too tight on a fast machine, where the part that does not move weighs more (run 51749191450: 5.45 ms against a retail of 6, of which 0.85 is 5.1), the ms alone on a slow one (run
51823879333). A difference twice as large is red. A shift of 0.4 ms is NOT told (the engine 79 of those 12 jobs was that much slower than the 78): only a paired comparison with
the published version in the same job, with an A/A arm, tells it. The gap does not grow with the machine (retail reads a longest gap of 6 or 7 ms in every job), so its floor and ceiling are in ms,
from the same 27 jobs: mean of the middle half of each job, then mean +-3.09 standard deviations over the jobs, rounded to 0.1 ms. Longest gap 0.46 (sd 0.43, at most 1.30; skewness 0.26, a
Jarque-Bera statistic of 1.9 does not tell it from a normal one), floor -0.9, ceiling 1.8. 8 jobs with the published engine 77 (run 51620972832) read 4.71, 5.59 and 0.80 (gap at most 1.65): the
difference is there in the published version. 8 Linux jobs of run 51620968407 read 1.90, 2.10 and 0.26, and the gap of the same page is not declared there. With the floor of -0.9 the loss of the
difference of the gap alone is not told (red only if it grows, or ours is shorter by more than 0.9 ms); the floors of 0 of the other two readings tell it. On Linux the gap of 2 ms is not told
from zero with certainty, so its floor is -1: only its growth, or ours shorter, is red.
stock-test: tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py::test_a_long_page_in_another_language_reads_as_on_retail
"""
from __future__ import annotations

import contextlib
import functools
import statistics
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable, Dict, Iterator, List, Tuple

import pytest
from _retail_reference import Driver, PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _stock_twin import MARIONETTE_ARGS, RETAIL_FOCUS_PREFS, BrokenControl, Chrome
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S, launch_case
from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import ALPHA, _fresh_page, _handles, _keep, _rank_sum_p

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
LOADS = 40
DOCUMENT_LOADS = 10
PREF = "browser.translations.enable"
PREF_JS = "return JSON.stringify({value: Services.prefs.getBoolPref('%s')});" % PREF
#: The readings of time, per load, in ms, and what each is.
TIMES = {"dom_content_loaded": "responseEnd to domContentLoadedEventEnd",
         "load": "responseEnd to loadEventEnd",
         "longest_gap": "the longest gap between two turns of the zero-delay timer chain in the first 2 s",
         "long_tasks": "the total duration of the long tasks"}
class Share(float):
    """A floor or a ceiling given as a share of the median of retail over the loads of the run, for a difference that grows with how slow the machine is."""


#: What F372 declares, per (system, arm): for each declared reading the floor and the ceiling, each in ms or a ``Share`` (a ceiling also both, in a tuple: the widest counts), of the mean of the
#: middle half of the per-round differences ours minus retail (module docstring).
DECLARED = {
    ("win32", False): {"dom_content_loaded": (0, Share(0.60)), "load": (0, Share(0.75)), "longest_gap": (Share(-0.25), Share(1.30))},
    ("linux", False): {"dom_content_loaded": (0, 17), "load": (0, 17), "longest_gap": (-1, 7)},
    ("win32", True): {"dom_content_loaded": (0, (6.8, Share(0.85))), "load": (0, (8.0, Share(0.60))), "longest_gap": (-0.9, 1.8)},
    ("linux", True): {"dom_content_loaded": (0, 7), "load": (0, 7)},
}
#: The tick at which retail may load a most visited page in the background (F383), in seconds: ``SYSTEM_TICK_INTERVAL`` of ``SystemTickFeed.sys.mjs``.
BACKGROUND_TICK_S = 300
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
    """The local server of one browser of the twin; ``requests`` is the path and the headers (names in lower case) of every request, in the order of arrival."""

    def __init__(self) -> None:
        self.requests: List[Tuple[str, Dict[str, str]]] = []
        lock = threading.Lock()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                with lock:
                    site.requests.append((self.path, {name.lower(): value for name, value in self.headers.items()}))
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


def _load(site: _Site, driver: Driver, same_page: bool, document: bool) -> Dict[str, Any]:
    """One judged load of the page in a window of its own: its first load, or with ``same_page`` the second ``goto`` of the page already open."""
    with _new_window(driver) as page:
        page.goto(site.url("/page"))
        if same_page:
            wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
            page.goto(site.url("/page"))
        ready = "window.probe.done" if document else "window.probe.snapshots.length >= 2"
        wait_until(lambda: page.eval(ready), DEADLINE_S, lambda: page.wait_for_timeout(100))
        return page.eval(READ_JS)


def _reference(step: Callable[[], Any]) -> Any:
    """A step on retail: whatever stops it stops no finding about ours."""
    try:
        return step()
    except Exception as exc:        # noqa: BLE001
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 could not be driven: %s: %s" % (type(exc).__name__, exc)) from exc


def _group(path: str, headers: Dict[str, str]) -> str:
    """``goto``, ``background`` or ``neither``: what made a request, by its headers alone."""
    navigation = path == "/page" and headers.get("sec-fetch-dest") == "document" and headers.get("sec-fetch-mode") == "navigate" and headers.get("sec-fetch-site") == "none"
    cache = (headers.get("pragma"), headers.get("cache-control"))
    if navigation and headers.get("sec-fetch-user") == "?1" and cache == (None, None):
        return "goto"
    if navigation and "sec-fetch-user" not in headers and "cookie" not in headers and cache == ("no-cache", "no-cache"):
        return "background"
    return "neither"


def _seen(requests: List[Tuple[str, Dict[str, str]]]) -> Dict[str, Any]:
    """The requests of one browser by group, ``/favicon.ico`` left out."""
    out: Dict[str, Any] = {"requests": [], "background": 0, "neither": []}
    for path, headers in requests:
        if path == "/favicon.ico":
            continue
        group = _group(path, headers)
        if group == "goto":
            out["requests"].append(path)
        elif group == "background":
            out["background"] += 1
        else:
            out["neither"].append((path, sorted((name, value) for name, value in headers.items() if name.startswith("sec-") or name in ("pragma", "cache-control", "cookie"))))
    out["requests"].sort()
    return out


def _middle_mean(values: List[float]) -> float:
    """The mean of the middle half of ``values``."""
    ordered = sorted(values)
    cut = len(ordered) // 4
    middle = ordered[cut:len(ordered) - cut]
    return sum(middle) / len(middle)


def _bound(bound: Any, median: float) -> float:
    """A bound of ``DECLARED`` in ms: a number as it is, a ``Share`` of ``median``, of a tuple (a ceiling) the widest of its bounds."""
    if isinstance(bound, tuple):
        return max(_bound(part, median) for part in bound)
    return bound * median if isinstance(bound, Share) else bound


def _verdict(retail: Dict[str, Any], ours: Dict[str, Any], declared: Dict[str, Tuple[float, Any]]) -> List[str]:
    """What tells ours from retail in the two records."""
    out: List[str] = []
    if ours["requests"] != retail["requests"] or len(ours["requests"]) != ours["gotos"]:
        out.append("the requests the server saw of the gotos, one each of %d: ours %r, retail %r" % (ours["gotos"], ours["requests"], retail["requests"]))
    for who, record in (("ours", ours), ("retail", retail)):
        if record["neither"]:
            out.append("the requests the server saw: %s sent requests that are neither of a goto nor a load in the background: %r" % (who, record["neither"]))
    if ours["background"]:
        out.append("ours sent %d loads in the background: what F383 declares is gone" % ours["background"])
    ticks = int(retail["seconds"] // BACKGROUND_TICK_S)
    if retail["background"] > ticks:
        out.append("retail sent %d loads in the background in %.0f s: F383 declares at most one for each of the %d ticks" % (retail["background"], retail["seconds"], ticks))
    reference = retail["loads"][0]
    for number, load in enumerate(ours["loads"], 1):
        if load["types"] != reference["types"]:
            out.append("load %d: the entry types of PerformanceObserver: ours %r, retail %r" % (number, load["types"], reference["types"]))
        for at, mine, theirs in zip(SNAPSHOTS, load["snapshots"], reference["snapshots"]):
            if mine != theirs:
                where = next((i for i, (a, b) in enumerate(zip(mine, theirs)) if a != b), min(len(mine), len(theirs)))
                out.append("load %d: the document %d ms after load differs at character %d: ours %r, retail %r" % (number, at, where, mine[where - 40:where + 80], theirs[where - 40:where + 80]))
        expected = len(SNAPSHOTS) if number <= DOCUMENT_LOADS else 2
        if len(load["snapshots"]) < expected:
            out.append("load %d: the page read its document %d times (%d expected)" % (number, len(load["snapshots"]), expected))
    for name, what in TIMES.items():
        theirs = [load["times"][name] for load in retail["loads"]]
        mine = [load["times"][name] for load in ours["loads"]]
        if name in declared:
            floor, limit = (_bound(bound, statistics.median(theirs)) for bound in declared[name])
            middle = _middle_mean([m - t for m, t in zip(mine, theirs)])
            if middle <= floor:
                out.append("%s (%s): what F372 declares is gone, ours minus retail %.1f ms, floor %.1f ms: ours %r, retail %r" % (name, what, middle, floor, mine, theirs))
            elif middle > limit:
                out.append("%s (%s): what F372 declares has grown, ours minus retail %.1f ms, ceiling %.1f ms: ours %r, retail %r" % (name, what, middle, limit, mine, theirs))
            continue
        theirs, mine = theirs[:DOCUMENT_LOADS], mine[:DOCUMENT_LOADS]
        for direction, p in (("longer", _rank_sum_p(theirs, mine)), ("shorter", _rank_sum_p(mine, theirs))):
            if p <= ALPHA:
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
        started = time.monotonic()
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
                    for round_ in range(LOADS):
                        document = round_ < DOCUMENT_LOADS
                        for ours_turn in (True, False) if round_ % 2 else (False, True):
                            if ours_turn:
                                ours_loads.append(_load(ours_site, ours_driver, same_page, document))
                            else:
                                retail_loads.append(_reference(functools.partial(_load, retail_site, retail_driver, same_page, document)))
                finally:
                    chrome.close()
        finally:
            _reference(lambda: session.__exit__(None, None, None))
        seconds = time.monotonic() - started
        gotos = LOADS * (2 if same_page else 1)
        retail = {"loads": retail_loads, "gotos": gotos, "seconds": seconds, **_seen(retail_site.requests)}
        ours = {"loads": ours_loads, "gotos": gotos, "seconds": seconds, **_seen(ours_site.requests)}
    _keep(request.node.name, {"retail": retail, "ours": ours, "pref": {"retail": retail_pref, "ours": ours_pref}})
    problems = _verdict(retail, ours, DECLARED["win32" if sys.platform == "win32" else "linux", same_page])
    assert not problems, "a long page in another language (%s: retail %r, ours %r) does not read as on retail Firefox 159:\n  %s" % (PREF, retail_pref, ours_pref, "\n  ".join(problems))
