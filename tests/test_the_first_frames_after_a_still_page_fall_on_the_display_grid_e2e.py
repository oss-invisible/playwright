"""The frames after a still page fall on a grid that the page did not start: the interval between the second and the third ``requestAnimationFrame`` is what is left of a period, not a whole one.

Retail Firefox on Windows ticks at once when a page asks for a frame again, and then at the next vertical blank of the display (``D3DVsyncSource::VBlankLoop``), so that interval is spread between 1 ms and a period.
We declare the refresh rate (``layout.frame_rate``), so the software vsync drives the frames. The stock one ticks a whole period after the first tick: after every still moment the interval is one period.
Red on an engine whose software vsync starts its phase again when it is enabled.

The pause before each sample has to be long enough for the clock to stop. After a composition Mozilla keeps the vsync running until more than ``gfx.vsync.compositor.unobserve-count`` ticks have had nothing to compose,
so after a shorter pause a sound browser too can give a whole period.

With the phase of the pause at random, at 60 Hz 84 intervals in 100 are under 0.9 periods on the grid and none when the phase starts again. Half of them is asked: of 200, a sound browser gives under 100
with a probability under 1e-20. A sample whose second interval is over 1.5 periods lost a frame to a busy runner: it counts neither way, and samples are taken until 200 count. If too many are lost the test says that the runner is loaded, not that the browser is wrong.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites
from invisible_core._fpforge import generate_profile
from invisible_core.prefs import translate_profile_to_prefs

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

SEED = 1
SAMPLES = 200
# Samples taken at most: three for each one that counts.
ATTEMPTS = 3 * SAMPLES
# Over this many periods the second interval is a lost frame.
LOST = 1.5
# Mozilla's gfx.vsync.compositor.unobserve-count (StaticPrefList.yaml:8234): the vsync stops at the first tick with nothing to compose once more than this many
# such ticks came before it since the last composition (CompositorVsyncScheduler.cpp:278-280), so at the twelfth tick.
UNOBSERVE_COUNT = 10
STOPS_AFTER = UNOBSERVE_COUNT + 2
# The pause in periods: half as long again as the clock needs to stop, plus a random part of whole periods so the frame is asked at any phase.
PAUSE = STOPS_AFTER * 3 // 2
RANDOM_PART = 6

PAGE = """<!doctype html><meta charset=utf-8><title>still</title><p>still</p>
<script>
window.__out = [];
window.__taken = 0;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const frame = () => new Promise(r => requestAnimationFrame(r));
window.run = async (valid, attempts, longest, pause, random) => {
  await sleep(1500);
  while (window.__out.length < valid && window.__taken < attempts) {
    window.__taken++;
    // Long enough for the frames to stop, and of a random length so the frame is asked at any phase.
    await sleep(pause + Math.random() * random);
    const s = [];
    for (let k = 0; k < 3; k++) s.push(await frame());
    if (s[2] - s[1] <= longest) window.__out.push(s);
  }
  window.__done = true;
};
</script>"""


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
        page.evaluate("([v, a, l, p, r]) => { window.run(v, a, l, p, r); }", [SAMPLES, ATTEMPTS, LOST * period, PAUSE * period, RANDOM_PART * period])
        page.wait_for_function("window.__done === true", timeout=300_000)
        samples, taken = page.evaluate("[window.__out, window.__taken]")
    if len(samples) < SAMPLES:
        pytest.fail("runner too loaded: %d valid of %d samples, no verdict on the browser" % (len(samples), taken))
    second = sorted(s[2] - s[1] for s in samples)
    shorter = sum(interval < 0.9 * period for interval in second)
    assert shorter >= SAMPLES // 2, "period %.3f ms: %d of %d second intervals under 0.9 periods (p05 %.2f, median %.2f, p95 %.2f)" % (
        period, shorter, len(second), second[SAMPLES // 20], second[SAMPLES // 2], second[SAMPLES * 19 // 20])
