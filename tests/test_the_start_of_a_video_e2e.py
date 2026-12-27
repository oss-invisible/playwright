"""The start of a video in a warm browser takes the time it takes on retail Firefox 162.

A page reads ``loadstart``, ``loadedmetadata`` and ``loadeddata`` of a ``<video>`` with ``performance.now()``, so the time from the first to each of the other two is
a reading of any site. Every media element asks its bytes of the network, so what the engine does with a request is in that time.

THE MEASURE. A server of the test (loopback, HTTP/1.1, byte ranges, ``no-store``) serves the page and a small VP8 video, the codec the two browsers decode with the
same library. Each visit starts two videos: one the parser meets (``parse``: an inline script sets its ``src`` while the document is read), one the page creates once
it is loaded and idle (``loaded``). The page posts the two times of each video to the server, and the test waits for that post, never for a fixed time. Ours and
retail are both open and warm, and take turns visit by visit, the order swapped at every pair, so a slower moment of the runner is in both. On Windows retail stands on a
hidden desktop of its own, as ours does with ``headless=True``: on the desktop of the job one window lies over the other and the page of the covered one reads
``visibilityState`` hidden, with times up to 39% apart between two retail browsers (ten machines, the run 52173853592 of the engine repository; on two hidden desktops
they stand within 0.25 ms).

THE VERDICT. The page's clock moves in steps of 1 ms and these times are a few steps long, so one visit says little: the visits of each browser are added in groups
of ``GROUP`` and the median of the sums of ours must be within ``MARGIN`` of the median of the sums of retail, both ways, for each of the two phases and each of the
two times; two times of a visit under a step of the page's clock apart are the same whatever their share (``told_apart``, scripts/ci_two_looks.py).
``VISITS`` is what the margin needs: retail against retail, over 40 visits a browser, differs by more than 5% about one time in five."""
from __future__ import annotations

import json
import os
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
from _watchdog_log import EVIDENCE_FOLDER
from _window_origin import CASES, DEADLINE_S, launch_case

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ci_two_looks import told_apart  # noqa: E402

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]     # the verdict reads durations: the e2e run gives such a test the machine alone

CASE = "1920x1080-dpr1.0"
VIDEO = Path(__file__).parent / "data" / "declared_codecs" / "vp8.webm"

#: The visits of each browser that are read, after ``WARM_UP`` that are not; ``GROUP`` consecutive ones are added before the median. Source: retail against retail, drawn
#: again from the visits of the run 51796143201 (Windows): with 600 visits a browser a reading of the four is past the margin about one time in a hundred.
VISITS = 600
WARM_UP = 10
GROUP = 10
#: The margin of a time of a load: under it two times are the same.
MARGIN = 0.05

PHASES = ("parse", "loaded")
TIMES = ("metadata", "data")
BROWSERS = ("ours", "retail")

PAGE = b"""<!doctype html><meta charset="utf-8"><title>the start of a video</title>
<video id="parsed" muted preload="auto"></video>
<script>
const visit = new URLSearchParams(location.search).get("visit");
const times = {};
let idle = false, started = false;
function report() {
  fetch("/times?visit=" + visit, {method: "POST", body: JSON.stringify(times)});
}
function read(video, phase, then) {
  let start;
  video.addEventListener("loadstart", () => { start = performance.now(); }, {once: true});
  video.addEventListener("loadedmetadata", () => { times[phase + "_metadata"] = performance.now() - start; }, {once: true});
  video.addEventListener("loadeddata", () => { times[phase + "_data"] = performance.now() - start; then(); }, {once: true});
  video.addEventListener("error", () => { times.error = phase + ": media error " + (video.error && video.error.code); report(); }, {once: true});
  video.src = "/video.webm?" + phase + "=" + visit;
}
function second() {
  if (started || !idle || times.parse_data === undefined) return;
  started = true;
  const video = document.createElement("video");
  video.muted = true;
  video.preload = "auto";
  document.body.appendChild(video);
  read(video, "loaded", report);
}
read(document.getElementById("parsed"), "parse", second);
addEventListener("load", () => requestIdleCallback(() => { idle = true; second(); }));
</script>"""


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args: Any) -> None:
        pass

    def _send(self, status: str, headers: Dict[str, str], body: bytes) -> None:
        """Head and body in one write: two would wait for the browser's acknowledgement between them, a time of the server in a reading of the browser."""
        head = "".join("%s: %s\r\n" % item for item in dict(headers, **{"Content-Length": str(len(body)), "Cache-Control": "no-store"}).items())
        self.wfile.write(("HTTP/1.1 %s\r\n%s\r\n" % (status, head)).encode("ascii") + body)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/page":
            self._send("200 OK", {"Content-Type": "text/html"}, PAGE)
        elif path == "/video.webm":
            self._send_video()
        else:
            self._send("404 Not Found", {"Content-Type": "text/plain"}, b"")

    def _send_video(self) -> None:
        video = self.server.video                                           # type: ignore[attr-defined]
        asked = self.headers.get("Range", "")
        if not asked.startswith("bytes="):
            self._send("200 OK", {"Content-Type": "video/webm", "Accept-Ranges": "bytes"}, video)
            return
        first, _, last = asked[len("bytes="):].partition("-")
        start = int(first or 0)
        end = min(int(last), len(video) - 1) if last else len(video) - 1
        headers = {"Content-Type": "video/webm", "Accept-Ranges": "bytes", "Content-Range": "bytes %d-%d/%d" % (start, end, len(video))}
        self._send("206 Partial Content", headers, video[start:end + 1])

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        visit = parse_qs(urlsplit(self.path).query)["visit"][0]
        self.server.times[visit] = json.loads(body)                         # type: ignore[attr-defined]
        self._send("200 OK", {"Content-Type": "text/plain"}, b"")
        self.server.arrived[visit].set()                                    # type: ignore[attr-defined]


class _Site(LocalServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.video = VIDEO.read_bytes()
        self.times: Dict[str, Dict[str, Any]] = {}
        self.arrived: Dict[str, threading.Event] = {}

    def visit(self, goto: Callable[[str], Any], visit: str) -> Dict[str, float]:
        """One visit of a browser: the four times its page posted."""
        arrived = self.arrived[visit] = threading.Event()
        goto("http://127.0.0.1:%d/page?visit=%s" % (self.server_port, visit))
        assert arrived.wait(DEADLINE_S), "visit %s: the page posted no time in %s s" % (visit, DEADLINE_S)
        times = self.times[visit]
        assert "error" not in times, "visit %s: %s" % (visit, times["error"])
        return times


def _median_of_sums(values: List[float]) -> float:
    return statistics.median(sum(values[at:at + GROUP]) for at in range(0, len(values) - GROUP + 1, GROUP))


def _keep(record: Dict[str, Any]) -> None:
    """Every raw time, in the folder the e2e jobs upload; nothing off a runner. A failed write never replaces the verdict."""
    runner = os.environ.get("RUNNER_TEMP")
    if not runner:
        return
    path = Path(runner) / EVIDENCE_FOLDER / "the-start-of-a-video.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    except OSError:
        pass


def test_the_start_of_a_video_takes_the_time_of_retail(firefox_binary):
    executable = retail_executable()
    site = _Site()
    threading.Thread(target=site.serve_forever, daemon=True).start()
    visits: Dict[str, List[Dict[str, float]]] = {name: [] for name in BROWSERS}
    try:
        with launch_case(firefox_binary, CASE) as browser:
            page = browser.new_page()
            reference = RetailSession(executable, CASES[CASE][0], hidden=True)
            reference.warm = True       # the reference is the second launch of its profile, never the first
            with reference as session:
                session.set_window_size(tuple(page.evaluate("[outerWidth, outerHeight]")))
                goto = {"ours": page.goto, "retail": lambda url: session.call("content", "WebDriver:Navigate", {"url": url})}
                for turn in range(WARM_UP + VISITS):
                    for name in (BROWSERS if turn % 2 == 0 else BROWSERS[::-1]):
                        times = site.visit(goto[name], "%s-%d" % (name, turn))
                        if turn >= WARM_UP:
                            visits[name].append(times)
    finally:
        site.shutdown()
        site.server_close()
        _keep(visits)

    readings, red = [], []
    for phase in PHASES:
        for time_name in TIMES:
            key = "%s_%s" % (phase, time_name)
            ours, retail = (_median_of_sums([times[key] for times in visits[name]]) for name in BROWSERS)
            line = "%s, loadstart to loaded%s: ours %.1f ms, retail %.1f ms (%+.1f%%)" % (phase, time_name, ours / GROUP, retail / GROUP, 100.0 * (ours - retail) / retail)
            readings.append(line)
            if abs(ours - retail) > MARGIN * retail and told_apart((ours - retail) / GROUP):
                red.append(line)
    print("\n".join(readings))
    assert not red, ("the start of a video is past %d%% and a step of the page's clock from retail Firefox 162 (median of the sums of %d visits, %d visits a browser):\n  %s"
                     % (round(100 * MARGIN), GROUP, VISITS, "\n  ".join(readings)))
