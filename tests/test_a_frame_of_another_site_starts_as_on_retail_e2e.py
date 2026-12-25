"""How long a frame of another site takes to start, on ours against retail Firefox 159.

A page with one frame of another site reads two things of the start of that frame: inside it, the entry of its navigation and the instant its first script runs; outside it, whether the message
of that script arrives before the ``load`` of the frame and by how much. On ours the content process of the frame has more to do before the first document (F372: Juggler's modules), so the
three are read here on ours and on retail Firefox 159 (``tests/_retail_reference.py``, driven by Marionette alone). Both browsers are open and their loads go in turn, the browser that goes
first alternating, each on a local server of its own, so the load of the machine at one moment falls on the two alike.

THE PAGE. The top document is on ``127.0.0.1``. After its ``load`` it creates ONE frame on another loopback address, which is another site, and records ``load`` of the frame and the message
of the frame's inline script. The frame, after its own ``load``, sends the entry of its navigation.

TWO ARMS, each a test of its own. ``new-process``: every load uses a site never seen before, so the frame starts in a content process that had no document of it; ``PAUSE_MS`` pass before each
load, the time the browser takes to have its next spare process ready. ``warm-process``: the top document first loads a frame of the same site and keeps it, so the frame that is read starts in
a process already running.

VERDICT. For each reading, the difference ours minus retail of each round, and of those differences the mean of the middle half. It is green above the floor up to the ceiling of ``DECLARED``
and red outside: at or below the floor the difference is gone (the declaration then goes), above the ceiling it has grown. A retail that cannot be driven is BROKEN CONTROL: no finding about ours.

DECLARED DIFFERENCE (F372), read on a frame: ours is longer than retail from ``responseEnd`` to the first script of the frame and to ``domInteractive``, and its ``load`` comes later after the
message of that script.
stock-test: tests/test_a_frame_of_another_site_starts_as_on_retail_e2e.py::test_a_frame_of_another_site_starts_as_on_retail

THE NUMBERS
THE NUMBERS. Run 51746834955: this test as it is, one job per machine, ``LOADS`` rounds per arm, the engine of run 51735735887 (asset of 79) with the core of run 51732487352: 24 jobs on Windows
and 24 on Linux. Of each job and reading: the mean of the middle half of the differences, and the median of retail. Floor and ceiling of ``DECLARED`` are the mean over the jobs
minus and plus 3.09 standard deviations (99.9% of a normal distribution). Where the difference grows with how slow the machine is (correlation with the median of retail 0.8 or more: on Windows,
``script`` and ``interactive`` of both arms and ``load_after_message`` of ``new-process``) they are a ``Share`` of that median, rounded to the nearest 0.05; elsewhere ms, to the nearest 0.1. Mean
difference, new-process / warm-process, ms on Linux: ``script`` 5.5 / 4.2, ``interactive`` 6.2 / 4.4, ``load_after_message`` 1.2 / 0.6. On Windows, over the median of
retail: ``script`` 0.57 / 0.75, ``interactive`` 0.62 / 0.71, ``load_after_message`` 1.01 new-process (0.69 ms warm-process). In a process already running the difference of
``load_after_message`` is about a tick of the clock and its floor is under zero: the loss of the difference is not told by that reading of that arm; the other readings tell it.

With the published engine 77, whose content processes import Juggler at their first document (run 51745062028, wrapper 77.66.0; another page, one frame after the ``onload`` of a page that had
other frames before, so to set beside these numbers and not to judge by them), medians in ms of ``script``, ``interactive`` and ``load_after_message``, ours against retail: Windows, a new
process, 67 / 70 / 6 against 19 / 21 / 3; Windows, a running one, 11 / 12 / 2 against 6 / 7 / 1; Linux, a new process, ``script`` 28 against 14.
"""
from __future__ import annotations

import contextlib
import statistics
import sys
import threading
from http.server import BaseHTTPRequestHandler
from typing import Any, Dict, Iterator, List, Tuple

import pytest
from _retail_reference import Driver, PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _stock_twin import RETAIL_FOCUS_PREFS, BrokenControl
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S, launch_case
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import Share, _middle_mean
from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import _keep

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
LOADS = 40
#: The pause before each load of the ``new-process`` arm.
PAUSE_MS = 1500
#: The readings, per load, in ms, and what each is.
TIMES = {"script": "responseEnd of the frame to its first script",
         "interactive": "responseEnd of the frame to its domInteractive",
         "load_after_message": "the message of the frame's script to the load of the frame, in the parent"}
#: What F372 declares, per (system, arm): for each reading the floor and the ceiling, each in ms or a ``Share`` of the median of retail over the loads of the run (module docstring).
DECLARED = {
    ("linux", False): {"script": (2.2, 8.9), "interactive": (2.6, 9.7), "load_after_message": (0.4, 2.1)},
    ("linux", True): {"script": (1.8, 6.6), "interactive": (2.0, 6.7), "load_after_message": (-0.1, 1.2)},
    ("win32", False): {"script": (Share(0.35), Share(0.75)), "interactive": (Share(0.50), Share(0.75)), "load_after_message": (Share(0.70), Share(1.35))},
    ("win32", True): {"script": (Share(0.40), Share(1.10)), "interactive": (Share(0.35), Share(1.05)), "load_after_message": (-0.3, 1.7)},
}

_TOP = """<!doctype html><meta charset="utf-8"><body><script>
const q = new URLSearchParams(location.search), other = 'http://' + q.get('site') + ':' + location.port;
window.result = undefined;
function frame(path, loaded) { const f = document.createElement('iframe'); f.onload = loaded; f.src = other + path; document.body.appendChild(f); return f; }
function measure() {
  let message = null, load = null, entry = null;
  const done = () => { if (message !== null && load !== null && entry) window.result = {script: entry.script, interactive: entry.interactive, load_after_message: load - message}; };
  const f = frame('/frame', () => { load = performance.now(); done(); });
  addEventListener('message', e => {
    if (e.source !== f.contentWindow) return;
    if (e.data === 'script') message = performance.now(); else entry = e.data;
    done();
  });
}
onload = () => { if (q.get('keep')) frame('/kept', measure); else measure(); };
</script>"""
_FRAME = """<!doctype html><meta charset="utf-8"><script>
const run = performance.now();
parent.postMessage('script', '*');
addEventListener('load', () => { const later = new MessageChannel(); later.port1.onmessage = () => {
  const n = performance.getEntriesByType('navigation')[0];
  parent.postMessage({script: run - n.responseEnd, interactive: n.domInteractive - n.responseEnd}, '*');
}; later.port2.postMessage(0); });
</script>"""
_PAGES = {"/top": _TOP, "/frame": _FRAME, "/kept": "<!doctype html><title>kept</title>"}


class _Site:
    """The local server of one browser of the twin, on every loopback address: each address is a site."""

    def __init__(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                page = _PAGES.get(self.path.split("?")[0])
                body = (page or "").encode("utf-8")
                self.send_response(200 if page else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self._handler = Handler
        self._server = None

    def __enter__(self) -> "_Site":
        self._server = LocalServer(("0.0.0.0", 0), self._handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()

    def url(self, round_: int, warm: bool) -> str:
        assert self._server is not None
        site = "127.0.0.2" if warm else "127.0.%d.%d" % (1 + round_ // 250, 1 + round_ % 250)
        return "http://127.0.0.1:%d/top?site=%s%s" % (self._server.server_address[1], site, "&keep=1" if warm else "")


def _load(driver: Driver, url: str, warm: bool) -> Dict[str, float]:
    """One load of the top page and the three readings of its frame."""
    if not warm:
        driver.wait_for_timeout(PAUSE_MS)
    driver.goto(url)
    wait_until(lambda: driver.eval("window.result !== undefined"), DEADLINE_S, lambda: driver.wait_for_timeout(100))
    return driver.eval("window.result")


@contextlib.contextmanager
def _reference() -> Iterator[None]:
    """A step on retail: whatever stops it stops no finding about ours."""
    try:
        yield
    except Exception as exc:        # noqa: BLE001
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159 could not be driven: %s: %s" % (type(exc).__name__, exc)) from exc


def _verdict(retail: List[Dict[str, float]], ours: List[Dict[str, float]], declared: Dict[str, Tuple[float, float]]) -> List[str]:
    """What the two lists of loads, one per round, say against the declaration."""
    out: List[str] = []
    if len(ours) != LOADS or len(retail) != LOADS:
        return ["rounds read: ours %d, retail %d, of %d" % (len(ours), len(retail), LOADS)]
    for name, what in TIMES.items():
        theirs = [load[name] for load in retail]
        mine = [load[name] for load in ours]
        floor, ceiling = (bound * statistics.median(theirs) if isinstance(bound, Share) else bound for bound in declared[name])
        middle = _middle_mean([m - t for m, t in zip(mine, theirs)])
        if middle <= floor:
            out.append("%s (%s): what F372 declares is gone, ours minus retail %.1f ms, floor %.1f ms: ours %r, retail %r" % (name, what, middle, floor, mine, theirs))
        elif middle > ceiling:
            out.append("%s (%s): what F372 declares has grown, ours minus retail %.1f ms, ceiling %.1f ms: ours %r, retail %r" % (name, what, middle, ceiling, mine, theirs))
    return out


@pytest.mark.wall_clock       # the verdict reads durations of loads: the e2e run gives such a test the machine alone
@pytest.mark.parametrize("warm", [False, True], ids=["new-process", "warm-process"])
def test_a_frame_of_another_site_starts_as_on_retail(warm, firefox_binary, monkeypatch, request):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    executable = retail_executable()
    retail_loads: List[Dict[str, float]] = []
    ours_loads: List[Dict[str, float]] = []
    with _Site() as retail_site, _Site() as ours_site:
        session = RetailSession(executable, CASES[CASE][0], prefs=RETAIL_FOCUS_PREFS)
        with _reference():
            session.__enter__()
        try:
            with _reference():
                retail = RetailDriver(session)
            with launch_case(firefox_binary, CASE) as browser:
                ours = PlaywrightDriver(browser.new_context().new_page(), None)

                def turn_ours(round_: int) -> None:
                    ours_loads.append(_load(ours, ours_site.url(round_, warm), warm))

                def turn_retail(round_: int) -> None:
                    with _reference():
                        retail_loads.append(_load(retail, retail_site.url(round_, warm), warm))

                for round_ in range(LOADS):
                    for turn in ((turn_ours, turn_retail) if round_ % 2 else (turn_retail, turn_ours)):
                        turn(round_)
        finally:
            with _reference():
                session.__exit__(None, None, None)
    _keep(request.node.name, {"retail": retail_loads, "ours": ours_loads})
    problems = _verdict(retail_loads, ours_loads, DECLARED["win32" if sys.platform == "win32" else "linux", warm])
    assert not problems, "a frame of another site does not start as declared against retail Firefox 159:\n  %s" % "\n  ".join(problems)
