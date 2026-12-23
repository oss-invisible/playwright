"""`AudioContext.outputLatency` and `destination.maxChannelCount` are the values the session declares.

What it fixes (series folder `fingerprint/audio/context-values`): the hooks answer `zoom.stealth.audio.output_latency_ms` / 1000
and `zoom.stealth.audio.max_channel_count` when the pref is > 0, where Firefox asks the audio device. The core declares both
for every persona, because the host's answer is the machine's sound card. The channels are born at
`CubebUtils::MaxNumberOfChannels` and the latency at `AudioCallbackDriver::AudioOutputLatency`; before firefox-78 the hooks
were at `AudioContext::MaxChannelCount`, which answered offline contexts too, and `AudioContext::OutputLatency`, which
answered a context that had no output stream yet (retail reads 0 there).

A page reads both on an `AudioContext` once it runs after a click, with no permission. The values declared here (37 ms and 6 channels) are ones no runner
produces: a runner with no audio device answers 0 or 2. From firefox-78 such a host plays into the silent output and its context runs; on the engines before,
its context never plays and both are read on a context no gesture has started.

Negative control, in the same test: with the engine off (`hw_seed` 0, stock Firefox: an active engine refuses a declaration pref cleared) the same page reads the host's values,
and they differ from the declared ones. The control reads what the host answers without asserting what it is: a runner with no audio
device may refuse the context, and that refusal is also not the declared value.

The prefs are set through `extra_prefs`, the overlay the core applies last.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

OUTPUT_LATENCY = "zoom.stealth.audio.output_latency_ms"
MAX_CHANNELS = "zoom.stealth.audio.max_channel_count"
HW_SEED = "zoom.stealth.fpp.hw_seed"

# `before` is a context that no gesture has started; `running` is read once it plays and the
# backend has answered, or after 10 s of answering 0; `suspended` and `second` are later reads.
PAGE = """<button onclick="window.ctx.resume()">go</button><script>
window.ctx = new AudioContext();
window.before = window.ctx.outputLatency;
window.stamp = window.ctx.getOutputTimestamp().contextTime;
</script>"""

SETTLED = """() => window.ctx.state === 'running' && (window.ctx.outputLatency > 0 ||
  (window.since ??= performance.now(), performance.now() - window.since > 10000))"""

LATER = """async () => {
  const running = window.ctx.outputLatency;
  await window.ctx.suspend();
  return {before: window.before, stamp: window.stamp, running, suspended: window.ctx.outputLatency,
          second: new AudioContext({sampleRate: window.ctx.sampleRate}).outputLatency,
          maxChannelCount: window.ctx.destination.maxChannelCount};
}"""


# The engines before firefox-78 answer the declared card on a context that no gesture has started and have no silent output:
# on a host with no audio device their context never plays, so nothing there waits for `running`.
READ = """() => {
  const ctx = new AudioContext();
  return {outputLatency: ctx.outputLatency, maxChannelCount: ctx.destination.maxChannelCount};
}"""


def read_before_firefox_78(binary, prefs):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=binary, headless=True, locale="en-US",
                             timezone="America/New_York", extra_prefs=prefs) as browser:
        page = browser.new_page()
        page.goto("about:blank", timeout=60_000)
        return page.evaluate(READ)


def read(binary, prefs):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=binary, headless=True, locale="en-US",
                             timezone="America/New_York", extra_prefs=prefs) as browser:
        page = browser.new_page()
        page.set_content(PAGE, timeout=60_000)
        page.click("button")
        page.wait_for_function(SETTLED, timeout=30_000)
        return page.evaluate(LATER)


def test_the_audio_context_answers_the_declared_latency_and_channel_count(firefox_binary, engine_reaches):
    if not engine_reaches("firefox-78"):
        declared = read_before_firefox_78(firefox_binary, {OUTPUT_LATENCY: 37, MAX_CHANNELS: 6})
        assert declared == {"outputLatency": 0.037, "maxChannelCount": 6}, declared
        host = read_before_firefox_78(firefox_binary, {HW_SEED: 0})
        assert host["outputLatency"] != 0.037 and host["maxChannelCount"] != 6, host
        return
    declared = read(firefox_binary, {OUTPUT_LATENCY: 37, MAX_CHANNELS: 6})
    assert declared["maxChannelCount"] == 6, declared
    assert declared["running"] == declared["suspended"] == declared["second"] == 0.037, declared
    # Retail: nothing to report before the output stream has started.
    assert declared["before"] == 0 and declared["stamp"] == 0, declared

    host = read(firefox_binary, {HW_SEED: 0})
    assert host["running"] != 0.037, host
    assert host["maxChannelCount"] != 6, host


# The channels a page can render offline are its own request: Firefox reads the sound card only for a
# realtime context (AudioContext::MaxChannelCount), and a declared card changes nothing offline.
OFFLINE = """() => {
  const out = [];
  for (let n = 1; n <= 32; n++) {
    const d = new OfflineAudioContext(n, 1, 44100).destination;
    let set = 'ok';
    try { d.channelCount = n; } catch (e) { set = e.name; }
    out.push([n, d.maxChannelCount, set]);
  }
  return {offline: out, realtime: new AudioContext().destination.maxChannelCount};
}"""


def test_an_offline_context_has_the_channels_it_was_asked_for(firefox_binary, engine_reaches):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US",
                             timezone="America/New_York", extra_prefs={MAX_CHANNELS: 6}) as browser:
        page = browser.new_page()
        page.goto("about:blank", timeout=60_000)
        got = page.evaluate(OFFLINE)

    assert got["realtime"] == 6, got
    if not engine_reaches("firefox-78"):
        # The engines before it answer the declared card offline too: retail answers the request.
        assert {answered for _, answered, _ in got["offline"]} == {6}, got
        return
    assert got["offline"] == [[n, n, "ok"] for n in range(1, 33)], got
