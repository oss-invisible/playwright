"""The frames after a still page fall on a grid that the page did not start: the interval between the second and the third ``requestAnimationFrame`` is what is left of a period, not a whole one.

Retail Firefox on Windows ticks at once when a page asks for a frame again, and then at the next vertical blank of the display (``D3DVsyncSource::VBlankLoop``), so that interval is spread between 1 ms and a period.
We declare the refresh rate (``layout.frame_rate``), so the software vsync drives the frames. The stock one ticks a whole period after the first tick: after every still moment the interval is one period.
Red on an engine whose software vsync starts its phase again when it is enabled.

With the phase of the pause at random, at 60 Hz 84 intervals in 100 are under 0.9 periods on the grid and none when the phase starts again. Half of them is asked: of 200, a sound browser gives under 100
with a probability under 1e-20, so a busy runner that loses a frame in a third of the samples still passes.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites
from invisible_core._fpforge import generate_profile
from invisible_core.prefs import translate_profile_to_prefs

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

SEED = 1
SAMPLES = 200

PAGE = """<!doctype html><meta charset=utf-8><title>still</title><p>still</p>
<script>
window.__out = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const frame = () => new Promise(r => requestAnimationFrame(r));
(async () => {
  await sleep(1500);
  for (let i = 0; i < %d; i++) {
    // Long enough for the frames to stop, and of a random length so the frame is asked at any phase.
    await sleep(80 + Math.random() * 170);
    const s = [];
    for (let k = 0; k < 3; k++) s.push(await frame());
    window.__out.push(s);
  }
  window.__done = true;
})();
</script>""" % SAMPLES


@pytest.fixture
def sites():
    with Sites() as served:
        served.route("A", "/still", PAGE)
        yield served


def test_the_second_interval_after_a_still_page_is_what_is_left_of_a_period(firefox_binary, sites):
    from invisible_playwright import InvisiblePlaywright

    period = 1000.0 / translate_profile_to_prefs(generate_profile(SEED), timezone="America/New_York")["layout.frame_rate"]
    with InvisiblePlaywright(seed=SEED, headless=True, binary_path=firefox_binary) as browser:
        page = browser.new_page()
        page.goto(sites.url("A", "/still"))
        page.wait_for_function("window.__done === true", timeout=120_000)
        samples = page.evaluate("window.__out")
    second = sorted(s[2] - s[1] for s in samples)
    shorter = sum(interval < 0.9 * period for interval in second)
    assert shorter >= SAMPLES // 2, "period %.3f ms: %d of %d second intervals under 0.9 periods (p05 %.2f, median %.2f, p95 %.2f)" % (
        period, shorter, len(second), second[SAMPLES // 20], second[SAMPLES // 2], second[SAMPLES * 19 // 20])
