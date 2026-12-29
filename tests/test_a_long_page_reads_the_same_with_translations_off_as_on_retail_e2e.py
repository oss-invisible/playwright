"""A long page in another language reads on ours as on retail Firefox 162, although ours has page translation switched off.

The product sets ``browser.translations.enable`` to false; retail has it true. With it on, the Translations actor runs on every http load, on the main thread of the content process. A page
cannot read the pref, so what could tell the two apart is what the actor does: the document, the requests the server sees, and time. The document and the requests are read here, on ours and on retail Firefox
162 (the reference of ``tests/_retail_reference.py``, driven by Marionette alone). Both browsers are open and their loads go in turn, one of retail and one of ours, so the load of the
machine at one moment falls on the two alike; each browser has a local server of its own, so a request is counted for the browser that made it.

THE PAGE. ``lang="fr"``, long text in French, German and Italian, no subresource. It records itself: its ``outerHTML`` 0, 2 and 10 seconds after ``load``, the entry of its navigation, the
long tasks it is told of (``PerformanceObserver``; the entry types a browser supports are part of the record) and the longest gap between two turns of a ``setTimeout(0)`` chain over the
first 2 seconds. ``LOADS`` loads on each browser, in rounds of one load each, the browser that goes first alternating, each in a window of its own, the same gesture on the two: ``new_page`` of the client is a new window on ours, so retail opens a new WINDOW too.

TWO ARMS, each a test of its own, with the same verdict: ``new-page`` judges the first load of the new window; ``same-page`` judges a second ``goto`` in a page that is already open (its first
load is not judged, and the second starts once that document has read itself 2 s after ``load``).

VERDICT. The same documents (each of the readings, in every load), the same supported entry types and the same requests seen by the server. The first ``DOCUMENT_LOADS`` loads of each browser wait for the
three readings of the document; the loads after them wait for the first two. The requests are compared without ``/favicon.ico``, which retail too asks for in some loads and not in others, and each request for the
page is of one of two groups by its headers, the same rule on the two browsers (``_group``): the one a ``goto`` makes, with ``Sec-Fetch-User``, one per ``goto`` on ours as on retail; and the load in the
background (below; a navigation of a document, ``Sec-Fetch-Site: none``, no ``Sec-Fetch-User``, no cookie, ``Pragma`` and ``Cache-Control`` ``no-cache``). A request of neither group is red. A retail that cannot be
driven, whose translation pref is not true, or that sends no load in the background, is BROKEN CONTROL: no finding about ours.

THE LOAD IN THE BACKGROUND (F383). At the tick of five minutes of a session (``browser/extensions/newtab/lib/SystemTickFeed.sys.mjs``, ``SYSTEM_TICK_INTERVAL``) Firefox asks again for the pages its new tab
shows as most visited, to keep a picture of each (``TopSitesFeed``, ``BackgroundPageThumbs``). The recommended prefs of Marionette turn that off (``browser.pagethumbnails.capturing_disabled``), so both browsers
are started without them. The tick is skipped when the user has given no sign of activity for five minutes (``idleTime``). Retail runs here on a display of its own, where the X server's pointer rests over its
window, and Firefox counts the pointer event it makes there as activity of the user (``EventStateManager::PreHandleEvent``, ``dom/events/EventStateManager.cpp:997`` of Firefox 162.0.2). Ours takes no pointer
from the machine, so after its ``goto`` its client moves the mouse to the middle of that display, as a user's mouse would be there; a retail whose pointer is outside its window does not send the load either.
Once the loads are done the two are held until each has sent the load or is ``BACKGROUND_SLACK_S`` past its first tick. Red: ours sends none where retail sends it; either sends more than
one for each tick of its session; ours is not made as retail makes it (the same headers in the same order, with the same values but for those of ``IDENTITY``); those are not the ones of the pages of the session.
The context it goes out by is judged by ``tests/test_the_picture_of_a_much_visited_page_is_taken_by_the_context_that_visited_it_last_e2e.py``.

THE TIMES of this page are not judged here: ``tests/test_the_times_of_a_long_page_e2e.py`` reads them on three browsers in one job and ``scripts/ci_two_looks.py`` judges them, F372 included.
"""
from __future__ import annotations

import contextlib
import functools
import threading
import time
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import pytest
from _frames_after_a_pause import third_frames_after_a_pause
from _retail_reference import Driver, PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
import _marionette
from _stock_twin import RETAIL_FOCUS_PREFS, BrokenControl, Chrome
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S, launch_case
from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import _fresh_page, _handles, _keep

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
#: The tick at which Firefox loads a much visited page in the background (F383), in seconds: ``SYSTEM_TICK_INTERVAL`` of ``SystemTickFeed.sys.mjs``.
BACKGROUND_TICK_S = 300
#: How long past its first tick a browser may take to send that load: a tenth of the tick.
BACKGROUND_SLACK_S = 30
#: The headers that name the browser and the person: a load in the background carries those of the pages of its own session.
IDENTITY = ("user-agent", "accept-language")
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
#: The frame of the page's own site that ``_Site(frame=True)`` puts first in its body (F547).
FRAME = "<!doctype html><meta charset=utf-8><p>frame</p>"

READ_JS = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {snapshots: window.probe.snapshots, types: window.probe.types,
          times: {dom_content_loaded: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd, longest_gap: window.probe.gap,
                  long_tasks: window.probe.longTasks.reduce((a, b) => a + b, 0)}}; })()"""


class _Site:
    """The local server of one browser of the twin; ``requests`` is the path and the headers (names in lower case) of every request, in the order of arrival. ``head`` goes into the head of
    the page it serves, before the script that reads it: nothing, but for the proofs of the judge of the times (``tests/test_the_times_of_a_long_page_e2e.py``). With ``frame`` the body of the
    page begins with a frame of the same site, ``FRAME``, served at ``/frame``."""

    def __init__(self, head: str = "", frame: bool = False) -> None:
        self.requests: List[Tuple[str, Dict[str, str]]] = []
        page = PAGE.replace('<meta charset="utf-8">', '<meta charset="utf-8">' + head, 1)
        served = {"/page": page.encode("utf-8")}
        if frame:
            served = {"/page": page.replace("<body>", '<body><iframe src="/frame"></iframe>', 1).encode("utf-8"), "/frame": FRAME.encode("utf-8")}
        lock = threading.Lock()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                with lock:
                    site.requests.append((self.path, {name.lower(): value for name, value in self.headers.items()}))
                found = self.path in served
                body = served.get(self.path, b"")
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


def _load(site: _Site, driver: Driver, same_page: bool, document: bool, size: Optional[Sequence[float]] = None, after_pause: bool = False) -> Dict[str, Any]:
    """One judged load of the page in a window of its own: its first load, or with ``same_page`` the second ``goto`` of the page already open. ``size`` is given to retail alone, where the times are
    read: the size of the page of ours, which its new window is sized to. ``inner`` in what it returns is the size the page had. With ``after_pause`` the times carry ``frames_after_pause``,
    read after all the others: the third frame after a pause, in ms of a screen of 60 Hz (``_frames_after_a_pause``)."""
    from _hundred_scripts import PAGE_SIZE, size_as_page      # that module imports ``_new_window`` of this one
    with _new_window(driver) as page:
        if size is not None and page.kind != "ours":
            size_as_page(page, size)
        page.goto(site.url("/page"))
        if page.kind == "ours":
            page.move(960, 540)  # retail's pointer already rests over its window: see the load in the background above
        if same_page:
            wait_until(lambda: page.eval("window.probe.snapshots.length >= 2"), DEADLINE_S, lambda: page.wait_for_timeout(100))
            page.goto(site.url("/page"))
        ready = "window.probe.done" if document else "window.probe.snapshots.length >= 2"
        wait_until(lambda: page.eval(ready), DEADLINE_S, lambda: page.wait_for_timeout(100))
        read = dict(page.eval(READ_JS), inner=page.eval(PAGE_SIZE))
        if after_pause:
            read["times"]["frames_after_pause"] = third_frames_after_a_pause(page, 1)[0] * 1000 / 60
        return read


def _reference(step: Callable[[], Any]) -> Any:
    """A step on retail: whatever stops it stops no finding about ours."""
    try:
        return step()
    except Exception as exc:        # noqa: BLE001
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 could not be driven: %s: %s" % (type(exc).__name__, exc)) from exc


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
    """The requests of one browser by group, ``/favicon.ico`` left out: the paths of the ``goto``s and the identities they carry, and the headers of each load in the background, in their order
    and without ``host`` (each browser has a server, so a port, of its own)."""
    out: Dict[str, Any] = {"requests": [], "identity": [], "background": [], "neither": []}
    for path, headers in requests:
        if path == "/favicon.ico":
            continue
        group = _group(path, headers)
        if group == "goto":
            out["requests"].append(path)
            identity = [headers.get(name) for name in IDENTITY]
            if identity not in out["identity"]:
                out["identity"].append(identity)
        elif group == "background":
            out["background"].append([[name, value] for name, value in headers.items() if name != "host"])
        else:
            out["neither"].append((path, sorted((name, value) for name, value in headers.items() if name.startswith("sec-") or name in ("pragma", "cache-control", "cookie"))))
    out["requests"].sort()
    return out


def _shape(sent: List[List[str]]) -> List[Tuple[str, Any]]:
    """What a load in the background is made of, the values of ``IDENTITY`` left out: on Linux retail is a Linux Firefox."""
    return [(name, None if name in IDENTITY else value) for name, value in sent]


def _verdict(retail: Dict[str, Any], ours: Dict[str, Any]) -> List[str]:
    """What tells ours from retail in the two records: the requests, the entry types and the document."""
    out: List[str] = []
    if ours["requests"] != retail["requests"] or len(ours["requests"]) != ours["gotos"]:
        out.append("the requests the server saw of the gotos, one each of %d: ours %r, retail %r" % (ours["gotos"], ours["requests"], retail["requests"]))
    for who, record in (("ours", ours), ("retail", retail)):
        if record["neither"]:
            out.append("the requests the server saw: %s sent requests that are neither of a goto nor a load in the background: %r" % (who, record["neither"]))
    for who, record in (("ours", ours), ("retail", retail)):
        ticks = int(record["seconds"] // BACKGROUND_TICK_S)
        if len(record["background"]) > ticks:
            out.append("%s sent %d loads in the background in %.0f s: at most one for each of the %d ticks of five minutes" % (who, len(record["background"]), record["seconds"], ticks))
        for sent in record["background"]:
            identity = [dict(sent).get(name) for name in IDENTITY]
            if identity not in record["identity"]:
                out.append("%s: a load in the background names another browser than the pages: %r, the pages %r" % (who, identity, record["identity"]))
    if retail["background"]:
        if not ours["background"]:
            out.append("ours sent no load in the background in %.0f s, where retail sends it" % ours["seconds"])
        shapes = [_shape(sent) for sent in retail["background"]]
        for sent in ours["background"]:
            if _shape(sent) not in shapes:
                out.append("a load in the background is not made as retail makes it: ours %r, retail %r" % (_shape(sent), shapes[0]))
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
    if not retail["background"] and not out:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 162 sent no load in the background in %.0f s" % retail["seconds"])
    return out


@pytest.mark.wall_clock       # F383 is a tick of five minutes of the session: the e2e run gives such a test the machine alone
@pytest.mark.parametrize("same_page", [False, True], ids=["new-page", "same-page"])
def test_a_long_page_in_another_language_reads_as_on_retail(same_page, firefox_binary, monkeypatch, request):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    executable = retail_executable()
    with _Site() as retail_site, _Site() as ours_site:
        # Marionette's recommended prefs turn translations off (remote/shared/RecommendedPreferences.sys.mjs:219), and ``_marionette`` keeps them off: this reference reads them as a user's Firefox has them, and, its loads being
        # timed beside a window of ours that can cover it, with no occlusion tracking.
        session = RetailSession(executable, CASES[CASE][0], prefs=RETAIL_FOCUS_PREFS)
        retail_born = time.monotonic()
        _reference(session.__enter__)
        try:
            retail_driver = _reference(lambda: RetailDriver(session))
            retail_pref = _reference(lambda: retail_driver.chrome.script(PREF_JS)["value"])
            if retail_pref is not True:
                raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail profile has %s = %r" % (PREF, retail_pref))
            ours_born = time.monotonic()
            with launch_case(firefox_binary, CASE, **_marionette.launch()) as browser:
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
                    # The load in the background comes at the tick of five minutes of each session (F383): both are held until it came or its time is past.
                    held = BACKGROUND_TICK_S + BACKGROUND_SLACK_S
                    wait_until(lambda: all(_seen(site.requests)["background"] or time.monotonic() - born > held for site, born in ((retail_site, retail_born), (ours_site, ours_born))),
                               held, lambda: page.wait_for_timeout(1000))
                finally:
                    chrome.close()
        finally:
            _reference(lambda: session.__exit__(None, None, None))
        ended = time.monotonic()
        gotos = LOADS * (2 if same_page else 1)
        retail = {"loads": retail_loads, "gotos": gotos, "seconds": ended - retail_born, **_seen(retail_site.requests)}
        ours = {"loads": ours_loads, "gotos": gotos, "seconds": ended - ours_born, **_seen(ours_site.requests)}
    _keep(request.node.name, {"retail": retail, "ours": ours, "pref": {"retail": retail_pref, "ours": ours_pref}})
    problems = _verdict(retail, ours)
    assert not problems, "a long page in another language (%s: retail %r, ours %r) does not read as on retail Firefox 162:\n  %s" % (PREF, retail_pref, ours_pref, "\n  ".join(problems))
