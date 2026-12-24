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

DECLARED DIFFERENCE (F372), what is left of it: ours is longer than retail from ``responseEnd`` to ``domContentLoadedEventEnd`` and to ``loadEventEnd``, and on a new page under Windows and Linux in
the longest gap of the timer chain. Juggler's modules are imported at the birth of a content process, not at its first document; with that, in run 51581376226 (24 loads of a new page per browser,
medians, ms) retail read 26.5 from ``responseEnd`` to ``domContentLoadedEventEnd`` on Linux and 32 on Windows, ours 34.5 and 37 (47 and 47 without it); the gap 12 and 10.5, ours 14 and 14. A
declared reading is judged on all ``LOADS`` rounds, by the difference ours minus retail of each round, and of those differences the mean of the middle half. It is green from just above the floor to
the ceiling of ``DECLARED`` and red outside: at or below the floor the difference is gone (the declaration then goes), above the ceiling it has grown.
stock-test: tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py::test_a_long_page_in_another_language_reads_as_on_retail

DECLARED DIFFERENCE (F383): retail sends the load in the background of a page that was visited many times and ours does not. In run 51609069431 each of the four jobs saw exactly one from retail,
295 to 297 s after the first ``goto``, and none from ours; with a different address at each ``goto`` (run 51606983255) retail sent none either. The cause is not proven; the likely one is the
thumbnail of the most visited sites of the new tab page, refreshed at the tick of five minutes (``browser/extensions/newtab/lib/SystemTickFeed.sys.mjs``, ``SYSTEM_TICK_INTERVAL``). The
declaration: retail sends at most one for each tick of five minutes of its session, ours none; red if ours sends one (the difference is gone, the declaration then goes).
stock-test: tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py::test_a_long_page_in_another_language_reads_as_on_retail

THE NUMBERS. Bootstrap of the verdict, the rounds resampled whole, on the samples of run 51581376226 (24 loads of a new page per browser, modules at birth) and of run 51577868939 (same
page, which the import does not touch). With ``LOADS`` = 10, 24, 40 the rank-sum criterion at ``ALPHA`` called the new-page difference of ``domContentLoadedEventEnd`` gone in 91, 44, 11 of 100 runs
on Linux and 84, 15, 1 on Windows: it is not used on the declared readings. This criterion, at 40, calls a declared difference that is there gone or grown in under 1 run of 1000 for every arm and
system (the worst is a new page on Linux: 7 of 10000 for ``loadEventEnd``, 10 of 10000 for any of its three readings; at 32 ``loadEventEnd`` alone is 17). The price: if a difference went to
zero, one run would call it gone only about 1 time in 2. Without the import at birth the new-page difference of the two instants is called grown in 98 and more of 100 runs. On Linux the gap of
2 ms is not told from zero with that certainty, so its floor is -1: only its growth, or ours shorter, is red.
stock-test: tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py::test_a_long_page_in_another_language_reads_as_on_retail
"""
from __future__ import annotations

import contextlib
import functools
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable, Dict, Iterator, List, Tuple

import pytest
from _retail_reference import Driver, PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _stock_twin import MARIONETTE_ARGS, BrokenControl, Chrome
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
#: What F372 declares, per (system, arm): for each declared reading the floor and the ceiling in ms of the mean of the middle half of the per-round differences ours minus retail (module docstring).
_SAME_PAGE = {"dom_content_loaded": (0, 7), "load": (0, 7)}
DECLARED = {
    ("win32", False): {"dom_content_loaded": (0, 13), "load": (0, 13), "longest_gap": (0, 7)},
    ("linux", False): {"dom_content_loaded": (0, 17), "load": (0, 17), "longest_gap": (-1, 7)},
    ("win32", True): _SAME_PAGE,
    ("linux", True): _SAME_PAGE,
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
window.probe = {snapshots: [], gaps: [], gap: 0, longTasks: [], types: PerformanceObserver.supportedEntryTypes.slice(), done: false};
if (probe.types.includes('longtask')) { new PerformanceObserver(list => { for (const e of list.getEntries()) probe.longTasks.push(e.duration); }).observe({entryTypes: ['longtask']}); }
{ const start = performance.now(); let last = start;
  const turn = () => { const now = performance.now(); probe.gap = Math.max(probe.gap, now - last); if (now - last > 4) probe.gaps.push([Math.round(last), Math.round(now - last)]); last = now; if (now - start < 2000) setTimeout(turn, 0); };
  setTimeout(turn, 0); }
addEventListener('load', () => { for (const ms of %s) setTimeout(() => {
  probe.snapshots.push(document.documentElement.outerHTML);
  if (probe.snapshots.length === %d) probe.done = true;
}, ms); });
</script></head><body>%s</body></html>""" % (list(SNAPSHOTS), len(SNAPSHOTS), _BODY)

READ_JS = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {snapshots: window.probe.snapshots, types: window.probe.types,
          gaps: window.probe.gaps, nav: {origin: performance.timeOrigin, fetchStart: n.fetchStart, requestStart: n.requestStart, responseStart: n.responseStart, responseEnd: n.responseEnd, domInteractive: n.domInteractive, dcl: n.domContentLoadedEventEnd, load: n.loadEventEnd},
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


#: PROBE (not for the line): what the processes of each browser were at each load.
PROBE: Dict[str, Any] = {}
_PIDS_JS = "const out = []; for (const w of Services.wm.getEnumerator('navigator:browser')) for (const b of w.gBrowser.browsers) if (b.currentURI.spec.endsWith('/page')) out.push(b.browsingContext.currentWindowGlobal.osPid); return JSON.stringify({pids: out});"


def _procs(kind: str, t_window: float, t_goto: float) -> Dict[str, Any]:
    import os
    import psutil
    doc = PROBE[kind].script(_PIDS_JS)["pids"]
    home = os.path.normcase(os.path.realpath(os.path.dirname(PROBE["exe"][kind])))
    procs = []
    for proc in psutil.process_iter(["name"]):
        try:
            if not (proc.info["name"] or "").lower().startswith(("firefox", "isolated web co", "web content", "privileged", "webextensions")):
                continue
            if os.path.normcase(os.path.realpath(os.path.dirname(proc.exe()))) != home:
                continue
            cmd = proc.cmdline()
            if "-contentproc" not in cmd:
                continue
            cpu = proc.cpu_times()
            procs.append([proc.pid, round((proc.create_time() - t_goto) * 1000), cmd[-1], round((cpu.user + cpu.system) * 1000)])
        except psutil.Error:
            pass
    return {"doc": doc, "t_goto": round(t_goto * 1000), "window_ms": round((t_window - t_goto) * 1000), "procs": procs}


def _load(site: _Site, driver: Driver, same_page: bool, document: bool) -> Dict[str, Any]:
    """One judged load of the page in a window of its own: its first load, or with ``same_page`` the second ``goto`` of the page already open."""
    t_window = time.time()
    with _new_window(driver) as page:
        t_goto = time.time()
        page.goto(site.url("/page"))
        if same_page:
            wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
            page.goto(site.url("/page"))
        ready = "window.probe.done" if document else "window.probe.snapshots.length >= 2"
        wait_until(lambda: page.eval(ready), DEADLINE_S, lambda: page.wait_for_timeout(100))
        out = page.eval(READ_JS)
        out["proc"] = _procs(driver.kind, t_window, t_goto)
        return out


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


def _verdict(retail: Dict[str, Any], ours: Dict[str, Any], declared: Dict[str, Tuple[float, float]]) -> List[str]:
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
            floor, ceiling = declared[name]
            middle = _middle_mean([m - t for m, t in zip(mine, theirs)])
            if middle <= floor:
                out.append("%s (%s): what F372 declares is gone, ours minus retail %.1f ms, floor %s: ours %r, retail %r" % (name, what, middle, floor, mine, theirs))
            elif middle > ceiling:
                out.append("%s (%s): what F372 declares has grown, ours minus retail %.1f ms, ceiling %s: ours %r, retail %r" % (name, what, middle, ceiling, mine, theirs))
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
        session = RetailSession(executable, CASES[CASE][0])
        session.prefs.update({"remote.prefs.recommended": False, "widget.windows.window_occlusion_tracking.enabled": False})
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
                    PROBE.update({"ours": chrome, "retail": retail_driver.chrome, "exe": {"ours": str(firefox_binary), "retail": str(executable)}})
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
    for who, record in (("ours", ours), ("retail", retail)):
        for number, load in enumerate(record["loads"]):
            print("LOAD " + json.dumps({"who": who, "n": number, "first": "ours" if number % 2 else "retail", "times": load["times"], "nav": load["nav"], "gaps": load["gaps"], "proc": load["proc"]}, separators=(",", ":")))
    for name in TIMES:
        mine = [load["times"][name] for load in ours["loads"]]
        theirs = [load["times"][name] for load in retail["loads"]]
        print("SUM " + json.dumps({"reading": name, "middle": round(_middle_mean([m - t for m, t in zip(mine, theirs)]), 2), "ours": sorted(mine)[len(mine) // 2], "retail": sorted(theirs)[len(theirs) // 2]}))
    problems = _verdict(retail, ours, DECLARED["win32" if sys.platform == "win32" else "linux", same_page])
    assert not problems, "a long page in another language (%s: retail %r, ours %r) does not read as on retail Firefox 159:\n  %s" % (PREF, retail_pref, ours_pref, "\n  ".join(problems))
