"""A frame of another site runs its first script as long after its response as on retail Firefox 162.

A frame of another site reads the ``responseEnd`` of its navigation and the instant its first script runs, and tells the parent what it likes. What the content process of the frame does between
the two has to take what it takes on a retail Firefox: whatever is added there is a time any site reads.

THE MEASURE. The top page is on ``127.0.0.1``. After its ``load`` it makes one frame on another loopback address, which is another site; the inline script of the frame reads
``performance.now()`` first and, after the frame's ``load``, sends its distance from ``responseEnd`` to the parent, which posts it to the server of the test; the test waits for that post, never
for a fixed time. Ours and retail are both open and warm and take turns visit by visit, the order swapped at every pair, so a slower moment of the runner is in both.

TWO ARMS, each a test of its own. ``new-process``: every visit uses a site never seen before, so the frame starts in a content process that had no document of it, and the two browsers wait
``PAUSE_MS`` before each pair of visits, the time Firefox takes to have its spare process ready. ``warm-process``: the top page first loads a frame of the same site and keeps it, so the frame
that is read starts in a process already running.

THE VERDICT. As ``tests/test_the_start_of_a_video_e2e.py``: the clock of a page moves in steps, so the visits of each browser are added in groups of ``GROUP`` and the median of the sums of ours
must be within ``MARGIN`` of that of retail, both ways. Two times are also the same when a visit of the one is less than a step of the page's clock from a visit of the other, whatever the share
(``told_apart`` of ``scripts/ci_two_looks.py``): a page has nothing to read in such a difference."""
from __future__ import annotations

import json
import statistics
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Callable, Dict, List
from urllib.parse import parse_qs, urlsplit

import pytest

from _retail_reference import RetailSession, retail_executable
from _servers import LocalServer
from _window_origin import CASES, DEADLINE_S, launch_case
from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import _keep

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ci_two_looks import told_apart  # noqa: E402

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]     # the verdict reads durations: the e2e run gives such a test the machine alone

CASE = "1920x1080-dpr1.0"
#: The visits of each browser that are read in each arm, after ``WARM_UP`` that are not; ``GROUP`` consecutive ones are added before the median. Chosen from the raw times of a run of GitHub, both
#: ways round: enough visits that two samples of retail alone rarely differ by ``MARGIN``, and few enough that each arm ends inside the 420 s a test has in the e2e cells (the ``PAUSE_MS`` of
#: ``new-process`` is most of its time).
VISITS = {"new-process": 200, "warm-process": 1200}
WARM_UP = 10
GROUP = 10
#: The margin of a time of a load: under it two times are the same.
MARGIN = 0.05
#: The pause before each pair of visits of the ``new-process`` arm: Firefox starts its spare content process 1000 ms after a window took the last one.
PAUSE_MS = 1500
BROWSERS = ("ours", "retail")

_PAGES = {
    "/top": b"""<!doctype html><meta charset="utf-8"><title>a frame of another site</title><body><script>
const q = new URLSearchParams(location.search), other = "http://" + q.get("site") + ":" + location.port;
function frame(path, loaded) {
  const f = document.createElement("iframe");
  f.onload = loaded;
  f.src = other + path;
  document.body.appendChild(f);
  return f;
}
function measure() {
  const f = frame("/frame");
  addEventListener("message", e => {
    if (e.source === f.contentWindow) fetch("/times?visit=" + q.get("visit"), {method: "POST", body: JSON.stringify(e.data)});
  });
}
onload = () => { if (q.get("keep")) frame("/kept", measure); else measure(); };
</script>""",
    "/frame": b"""<!doctype html><meta charset="utf-8"><script>
const run = performance.now();
addEventListener("load", () => {
  const later = new MessageChannel();
  later.port1.onmessage = () => parent.postMessage(run - performance.getEntriesByType("navigation")[0].responseEnd, "*");
  later.port2.postMessage(0);
});
</script>""",
    "/kept": b"""<!doctype html><title>kept</title>""",
}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK

    def log_message(self, *args: Any) -> None:
        pass

    def _send(self, status: str, body: bytes) -> None:
        """Head and body in one write: two would wait for the browser's acknowledgement between them, a time of the server in a reading of the browser."""
        head = "HTTP/1.1 %s\r\nContent-Type: text/html\r\nContent-Length: %d\r\nCache-Control: no-store\r\n\r\n" % (status, len(body))
        self.wfile.write(head.encode("ascii") + body)

    def do_GET(self) -> None:
        page = _PAGES.get(urlsplit(self.path).path)
        self._send("200 OK" if page else "404 Not Found", page or b"")

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        visit = parse_qs(urlsplit(self.path).query)["visit"][0]
        self.server.times[visit] = json.loads(body)                         # type: ignore[attr-defined]
        self._send("200 OK", b"")
        self.server.arrived[visit].set()                                    # type: ignore[attr-defined]


class _Site(LocalServer):
    """The server of the two browsers, on every loopback address: each address is a site."""

    def __init__(self) -> None:
        super().__init__(("0.0.0.0", 0), _Handler)
        self.times: Dict[str, float] = {}
        self.arrived: Dict[str, threading.Event] = {}

    def visit(self, goto: Callable[[str], Any], visit: str, site: str, keep: bool) -> float:
        """One visit of a browser: the time its frame told."""
        arrived = self.arrived[visit] = threading.Event()
        goto("http://127.0.0.1:%d/top?visit=%s&site=%s%s" % (self.server_port, visit, site, "&keep=1" if keep else ""))
        assert arrived.wait(DEADLINE_S), "visit %s: the frame told no time in %s s" % (visit, DEADLINE_S)
        return self.times[visit]


def _median_of_sums(values: List[float]) -> float:
    return statistics.median(sum(values[at:at + GROUP]) for at in range(0, len(values) - GROUP + 1, GROUP))


@pytest.mark.parametrize("arm", sorted(VISITS))
def test_a_frame_of_another_site_starts_as_on_retail(arm, firefox_binary, request):
    executable = retail_executable()
    keep = arm == "warm-process"
    site = _Site()
    threading.Thread(target=site.serve_forever, daemon=True).start()
    times: Dict[str, List[float]] = {name: [] for name in BROWSERS}
    try:
        with launch_case(firefox_binary, CASE) as browser:
            page = browser.new_page()
            reference = RetailSession(executable, CASES[CASE][0], hidden=True)
            reference.warm = True       # the reference is the second launch of its profile, never the first
            with reference as session:
                session.set_window_size(tuple(page.evaluate("[outerWidth, outerHeight]")))
                goto = {"ours": page.goto, "retail": lambda url: session.call("content", "WebDriver:Navigate", {"url": url})}
                for turn in range(WARM_UP + VISITS[arm]):
                    if not keep:
                        page.wait_for_timeout(PAUSE_MS)
                    for name in (BROWSERS if turn % 2 == 0 else BROWSERS[::-1]):
                        nth = 2 * turn + BROWSERS.index(name)
                        address = "127.0.0.2" if keep else "127.0.%d.%d" % (1 + nth // 250, 1 + nth % 250)
                        time_ms = site.visit(goto[name], "%s-%d" % (name, turn), address, keep)
                        if turn >= WARM_UP:
                            times[name].append(time_ms)
    finally:
        site.shutdown()
        site.server_close()
        _keep(request.node.name, times)

    ours, retail = (_median_of_sums(times[name]) for name in BROWSERS)
    line = "responseEnd of the frame to its first script: ours %.2f ms, retail %.2f ms (%+.1f%%)" % (ours / GROUP, retail / GROUP, 100.0 * (ours - retail) / retail)
    print(line)
    assert abs(ours - retail) <= MARGIN * retail or not told_apart((ours - retail) / GROUP), ("a frame of another site does not start as on retail Firefox 162, within %d%% (median of the sums of %d visits, %d visits a browser):\n  %s"
                                                  % (round(100 * MARGIN), GROUP, VISITS[arm], line))
