"""``requestAnimationFrame`` comes at the declared refresh rate: the median interval is one period, as on retail Firefox on Windows at that rate.

We declare the refresh rate (``layout.frame_rate``), so Firefox drives the frames with its software vsync on both systems. Its next wake-up was posted with the delay cut to a whole millisecond, so on
Linux, where the timer does not round up, it came up to 1 ms before its point of the grid and the page read the instant of the wake-up: median 17.08 ms at 60 Hz, mean 16.67 (run 51498667300).

The same numbers are asked of Windows and of Linux, each against the declared period, so that the two systems read alike. Red on Linux on an engine that posts the cut delay.
"""
from __future__ import annotations

import statistics

import pytest
from _fission_frames import Sites
from invisible_core._fpforge import generate_profile
from invisible_core.prefs import translate_profile_to_prefs

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

SEED = 1
#: Frames dropped at the start, while the page and its first paints settle.
WARM_UP = 120
MEASURED_MS = 10_000

PAGE = """<!doctype html><meta charset=utf-8><title>raf</title><canvas id=c width=200 height=200></canvas>
<script>
window.__ts = [];
const c = document.getElementById('c').getContext('2d');
let n = 0, start = 0;
function frame(t) {
  c.fillStyle = n & 1 ? '#000' : '#fff';
  c.fillRect(0, 0, 200, 200);
  if (++n > %d) { start = start || t; window.__ts.push(t); }
  if (!start || t - start < %d) requestAnimationFrame(frame);
  else window.__done = true;
}
requestAnimationFrame(frame);
</script>""" % (WARM_UP, MEASURED_MS)


@pytest.fixture
def sites():
    with Sites() as served:
        served.route("A", "/raf", PAGE)
        yield served


def test_the_median_frame_interval_is_one_declared_period(firefox_binary, sites):
    from invisible_playwright import InvisiblePlaywright

    period = 1000.0 / translate_profile_to_prefs(generate_profile(SEED), timezone="America/New_York")["layout.frame_rate"]
    with InvisiblePlaywright(seed=SEED, headless=True, binary_path=firefox_binary) as browser:
        page = browser.new_page()
        page.goto(sites.url("A", "/raf"))
        page.wait_for_function("window.__done === true", timeout=60_000)
        ts = page.evaluate("window.__ts")
    intervals = sorted(b - a for a, b in zip(ts, ts[1:]))
    read = {
        "median": statistics.median(intervals),
        # Time per period of the grid: a skipped frame counts as two, so it does not move this number.
        "mean": sum(intervals) / sum(max(1, round(i / period)) for i in intervals),
        "p5": intervals[len(intervals) // 20],
        "p95": intervals[len(intervals) * 19 // 20],
    }
    allowed = {"median": 0.2, "mean": 0.05, "p5": 1.5, "p95": 1.5}
    off = {name: round(value, 3) for name, value in read.items() if abs(value - period) > allowed[name]}
    assert not off, "period %.3f ms over %d intervals, off: %s, read: %s" % (period, len(intervals), off, {k: round(v, 3) for k, v in read.items()})
