"""Audio plays where the host has no sound device, as it does on every Windows PC with a sound card.

What it fixes (series folder `fingerprint/audio/silent-output`, `firefox-78`): with no cubeb context or no output channel, a
machine with no sound server left `AudioContext` suspended and `<audio>` without a clock, while the persona declares a sound
card. A page reads that from `resume()` never settling and from `currentTime` standing still. The engine now runs a silent
output with a real clock when an output latency is declared and the host cannot open a device.

The page is started by a click, as the autoplay policy of Firefox wants. The same page then reads: the context runs, its
`currentTime` advances with the clock, a one-second `<audio>` ends. The browser is then closed with the context still running:
the thread of the silent output is joined there, and a close that waits for a thread that never ends does not return.

On a runner with a sound server the engine takes the real output, and the same assertions hold. An engine before `firefox-78`
answers what the host answers, so there the test asserts only that the page can build a context.
"""
from __future__ import annotations

import time

import pytest

pytestmark = pytest.mark.e2e

PAGE = """<button id=go>go</button><script>
const wav = () => {
  const rate = 48000, n = rate, b = new DataView(new ArrayBuffer(44 + n * 2));
  const text = (at, s) => { for (let i = 0; i < s.length; i++) b.setUint8(at + i, s.charCodeAt(i)); };
  text(0, 'RIFF'); b.setUint32(4, 36 + n * 2, true); text(8, 'WAVEfmt '); b.setUint32(16, 16, true);
  b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, rate, true); b.setUint32(28, rate * 2, true);
  b.setUint16(32, 2, true); b.setUint16(34, 16, true); text(36, 'data'); b.setUint32(40, n * 2, true);
  return URL.createObjectURL(new Blob([b.buffer], {type: 'audio/wav'}));
};
const wait = ms => new Promise(r => setTimeout(r, ms));
document.getElementById('go').onclick = () => {
  const ctx = window.ctx = new AudioContext();
  const audio = new Audio(wav());
  const ended = new Promise(r => audio.addEventListener('ended', () => r(true)));
  const played = audio.play().then(() => true, e => String(e));
  window.result = (async () => {
    const running = await Promise.race([ctx.resume().then(() => ctx.state), wait(20000).then(() => 'no answer')]);
    const t0 = ctx.currentTime, w0 = performance.now();
    await wait(1000);
    const rate = (ctx.currentTime - t0) / ((performance.now() - w0) / 1000);
    return {running, rate, played: await Promise.race([played, wait(20000).then(() => 'no answer')]),
            ended: await Promise.race([ended, wait(20000).then(() => false)])};
  })();
};
</script>"""


def test_audio_runs_and_the_browser_closes_where_the_host_has_no_device(firefox_binary, engine_reaches):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US",
                             timezone="America/New_York") as browser:
        page = browser.new_page()
        page.set_content(PAGE)
        page.click("#go")
        if not engine_reaches("firefox-78"):
            assert page.evaluate("() => ctx.state") in ("suspended", "running")
            return
        result = page.evaluate("() => result")
        closing = time.monotonic()
    closed_in = time.monotonic() - closing

    assert result["running"] == "running", result
    assert 0.8 < result["rate"] < 1.2, result
    assert result["played"] is True, result
    assert result["ended"] is True, result
    assert closed_in < 30, closed_in
