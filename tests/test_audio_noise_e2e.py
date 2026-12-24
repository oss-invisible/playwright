"""No audio noise: the values a page reads carry no seed, the engine adds nothing of its own to them.

Four values are read in one rendered graph (oscillator, compressor, analyser, destination of an
`OfflineAudioContext(1, 5000, 44100)`): the rendered samples, the analyser's frequency data, the analyser's time-domain data and the
compressor's reduction. Each is hashed over its float bits in the page, so a one-bit change shows.

The code that computes them in `dom/media/webaudio/` is Firefox's, so two sessions whose `zoom.stealth.fpp.hw_seed` differs read the
same bytes, as two installs of the retail on the same machine do. A hook that derives anything from the seed on one of the four paths
makes the two readings differ. A page reads these values with no permission and no device (an offline context renders without an audio
output), so a runner with no sound card gives the same answers.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

HW_SEED = "zoom.stealth.fpp.hw_seed"
VALUES = ("offline", "frequency", "time", "reduction")

# FNV-1a over the 32-bit patterns of a float array, so equality is bit equality and -Infinity (a silent analyser bin) needs no JSON.
RENDER = """async () => {
  const hash = (floats) => {
    const bits = new Uint32Array(new Float32Array(floats).buffer);
    let h = 0x811c9dc5;
    for (let i = 0; i < bits.length; i++) { h ^= bits[i]; h = Math.imul(h, 0x01000193) >>> 0; }
    return h.toString(16) + ':' + bits.length;
  };
  const ctx = new OfflineAudioContext(1, 5000, 44100);
  const osc = ctx.createOscillator();
  osc.type = 'triangle';
  osc.frequency.value = 10000;
  const comp = ctx.createDynamicsCompressor();
  comp.threshold.value = -50;
  comp.knee.value = 40;
  comp.ratio.value = 12;
  comp.attack.value = 0;
  comp.release.value = 0.25;
  const analyser = ctx.createAnalyser();
  osc.connect(comp);
  comp.connect(analyser);
  analyser.connect(ctx.destination);
  osc.start(0);
  const rendered = await ctx.startRendering();
  const freq = new Float32Array(analyser.frequencyBinCount);
  analyser.getFloatFrequencyData(freq);
  const time = new Float32Array(analyser.fftSize);
  analyser.getFloatTimeDomainData(time);
  return {
    offline: hash(rendered.getChannelData(0)),
    frequency: hash(freq),
    time: hash(time),
    reduction: hash([comp.reduction]),
  };
}"""


def read_values(binary, fixture_server, hw_seed):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=binary, headless=True, locale="en-US",
                             timezone="America/New_York", extra_prefs={HW_SEED: hw_seed}) as browser:
        page = browser.new_page()
        page.goto(fixture_server + "/from-network", timeout=60_000)
        return page.evaluate(RENDER)


def test_the_four_audio_readings_are_the_same_bytes_whatever_the_seed(firefox_binary, fixture_server):
    seed_11 = read_values(firefox_binary, fixture_server, 11)
    seed_22 = read_values(firefox_binary, fixture_server, 22)

    # Every value was read (a hash of N floats, N > 0).
    for name in VALUES:
        for run in (seed_11, seed_22):
            assert not run[name].endswith(":0"), (name, run)

    assert seed_11 == seed_22, (seed_11, seed_22)
