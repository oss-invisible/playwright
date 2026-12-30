"""Where the host has no sound card, every opening of the audio output takes the time a card takes.

A page reads it in the time `resume()` takes to resolve: of the first context, of a context opened after `close()`, of one at
another rate, in a frame of another site, while an `<audio>` plays or stays paused. On Firefox 162 on Windows with a card an
opening with no stream open, or with the card asleep (no sound for more than 5.5 seconds), takes a quarter of a second at
most, and with a stream open and the card awake a few tens of milliseconds. The ranges below are those of that Firefox on
the same pages (the context at another rate: the sheet `f554-every-stream-waits`), judged with the margin of two equal times,
10 ms or 10%. Two outputs asked in one click are ready in the order they were asked.

The times are read from the wall clock, so the tests are of the `wall_clock` lane. On an engine before `firefox-80` only the
first opening waits and these pages read otherwise; there a test asserts only that a context runs after a click.
"""
from __future__ import annotations

import json
import sys

import pytest

from _fission_frames import Sites

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: The launches of page (a): the first opening of a browser, read once per launch.
LAUNCHES = 20
#: The launches of page (b): each one a browser of its own, with its click three seconds after the load.
B_LAUNCHES = 5
#: The repetitions, in one browser, of a reading that does not need a new one.
CLICKS = 20

HEAD = """<!doctype html><meta charset=utf-8><button id=go>go</button><script>
const got = {};
const end = () => { document.body.dataset.got = JSON.stringify(got); };
const sleep = (s) => new Promise(r => setTimeout(r, s * 1000));
const wall = () => performance.timeOrigin + performance.now();
const run = async (ctx) => {
  const t = performance.now();
  await ctx.resume();
  return performance.now() - t;
};
const fresh = async (options) => {
  const c = new AudioContext(options), ms = await run(c);
  await sleep(0.5);
  await c.close();
  return ms;
};
const wav = (secs) => {
  const rate = 48000, n = Math.round(rate * secs), b = new DataView(new ArrayBuffer(44 + n * 2));
  const text = (at, s) => { for (let i = 0; i < s.length; i++) b.setUint8(at + i, s.charCodeAt(i)); };
  text(0, 'RIFF'); b.setUint32(4, 36 + n * 2, true); text(8, 'WAVEfmt '); b.setUint32(16, 16, true);
  b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, rate, true); b.setUint32(28, rate * 2, true);
  b.setUint16(32, 2, true); b.setUint16(34, 16, true); text(36, 'data'); b.setUint32(40, n * 2, true);
  return URL.createObjectURL(new Blob([b.buffer], {type: 'audio/wav'}));
};
const go = document.getElementById('go');
"""

# (a) a context, an <audio> and resume() in the click; then a second context.
A = HEAD + """go.onclick = () => {
  const t0 = performance.now();
  const ctx = new AudioContext();
  got.made = performance.now() - t0;
  const audio = new Audio(wav(1));
  audio.play();
  run(ctx).then(async (ms) => {
    got.first = ms;
    const again = new AudioContext();
    got.second = await run(again);
    got.state = ctx.state;
    end();
  });
};
</script>"""

# (b) a context made at the load, resume() in a click three seconds later; then a second context.
B = HEAD + """const ctx = new AudioContext();
go.onclick = async () => {
  got.first = await run(ctx);
  const again = new AudioContext();
  got.second = await run(again);
  got.state = ctx.state;
  end();
};
</script>"""

# (c) contexts at another rate while one runs; then, all closed, a new one after a pause shorter or longer than the card's.
C = HEAD + """go.onclick = async () => {
  const a = new AudioContext();
  got.first = await run(a);
  got.otherRate = [];
  for (let i = 0; i < 5; i++) got.otherRate.push(await fresh({sampleRate: 44100}));
  await a.close();
  got.after = [];
  for (const gap of [0.5, 0.5, 0.5, 0.5, 2, 12]) {
    await sleep(gap);
    got.after.push(await fresh());
  }
  end();
};
</script>"""

# (d) an <audio> alone: the first output of the browser. Read and reported, not judged.
D = HEAD + """go.onclick = async () => {
  const audio = new Audio(wav(0.5)), t = performance.now();
  audio.onplaying = () => { got.playing = performance.now() - t; };
  const ended = new Promise(ok => { audio.onended = ok; });
  await audio.play();
  got.played = performance.now() - t;
  await ended;
  end();
};
</script>"""

# (e) a context, closed; a second later one in a frame of another site.
E = HEAD + """go.onclick = async () => {
  got.frame = [];
  for (let i = 0; i < 5; i++) {
    await fresh();
    await sleep(1);
    const frame = document.createElement('iframe');
    const answered = new Promise(ok => { onmessage = (e) => ok(e.data); });
    frame.src = new URLSearchParams(location.search).get('frame');
    document.body.appendChild(frame);
    got.frame.push(await answered);
    frame.remove();
  }
  end();
};
</script>"""

E_FRAME = """<!doctype html><meta charset=utf-8><script>
(async () => {
  const c = new AudioContext(), t = performance.now();
  await c.resume();
  const ms = performance.now() - t;
  await new Promise(r => setTimeout(r, 500));
  await c.close();
  parent.postMessage(ms, '*');
})();
</script>"""

# (g) contexts while an <audio> plays; (p) while it is paused: after a second, and after ten more.
GP = HEAD + """go.onclick = async () => {
  const audio = new Audio(wav(60));
  const playing = new Promise(ok => { audio.onplaying = ok; });
  await audio.play();
  await playing;
  await sleep(1);
  got.playing = [];
  for (let i = 0; i < %(clicks)d; i++) got.playing.push(await fresh());
  audio.pause();
  await sleep(1);
  got.paused = [];
  for (let i = 0; i < %(clicks)d; i++) got.paused.push(await fresh());
  got.asleep = [];
  for (let i = 0; i < 3; i++) {
    await sleep(10);
    got.asleep.push(await fresh());
  }
  end();
};
</script>""" % {"clicks": CLICKS}

# Two contexts asked in one click, at two rates.
TWO = HEAD + """got.runs = [];
go.onclick = async () => {
  const a = new AudioContext({sampleRate: 48000}), b = new AudioContext({sampleRate: 44100});
  const at = {};
  await Promise.all([a.resume().then(() => { at.first = wall(); }), b.resume().then(() => { at.second = wall(); })]);
  await a.close();
  await b.close();
  await sleep(0.2);
  got.runs.push(at);
  end();
};
</script>"""

# A context of the page and one of a frame of another site, asked in one click.
TOP = HEAD + """got.runs = [];
const frame = document.createElement('iframe');
frame.src = new URLSearchParams(location.search).get('frame');
document.body.appendChild(frame);
let answer;
onmessage = (e) => answer(e.data);
go.onclick = async () => {
  const c = new AudioContext();
  const theirs = new Promise(ok => { answer = ok; });
  frame.contentWindow.postMessage('go', '*');
  const at = {};
  await c.resume().then(() => { at.first = wall(); });
  at.second = await theirs;
  await c.close();
  await sleep(0.2);
  got.runs.push(at);
  end();
};
</script>"""

TOP_FRAME = """<!doctype html><meta charset=utf-8><script>
onmessage = async (e) => {
  const c = new AudioContext();
  await c.resume();
  const at = performance.timeOrigin + performance.now();
  await c.close();
  e.source.postMessage(at, '*');
};
</script>"""


@pytest.fixture
def sites():
    with Sites() as served:
        for path, body in {"/a": A, "/b": B, "/c": C, "/d": D, "/e": E, "/gp": GP, "/two": TWO, "/top": TOP}.items():
            served.route("A", path, body)
        served.route("B", "/e-frame", E_FRAME)
        served.route("B", "/top-frame", TOP_FRAME)
        yield served


@pytest.fixture
def launched(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    def launch():
        return InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US",
                                   timezone="America/New_York")

    return launch


def _open(browser, url):
    page = browser.new_page()
    page.goto(url)
    return page


def _click(page):
    """One click, and what the page wrote when it was done."""
    page.evaluate("() => delete document.body.dataset.got")
    page.click("#go")
    page.wait_for_function("() => document.body.dataset.got", timeout=150_000)
    return json.loads(page.evaluate("() => document.body.dataset.got"))


def _runs_after_a_click(launched, sites):
    """The one assertion of an engine that does not carry the property."""
    with launched() as browser:
        assert _click(_open(browser, sites.url("A", "/b")))["state"] == "running"


def _within(what, values, low, high):
    def margin(t):
        return max(10.0, t / 10)

    out = [v for v in values if not low - margin(low) <= v <= high + margin(high)]
    assert not out, "%s: %d of %d outside %d..%d ms: %r" % (what, len(out), len(values), low, high, values)


def _report(record_property, name, value):
    record_property(name, json.dumps(value))
    print(name, json.dumps(value))


def test_the_first_opening_of_a_browser_takes_a_cards_time(launched, sites, engine_reaches, record_property):
    if not engine_reaches("firefox-80"):
        _runs_after_a_click(launched, sites)
        return
    readings = []
    for _ in range(LAUNCHES):
        with launched() as browser:
            readings.append(_click(_open(browser, sites.url("A", "/a"))))
    for name in ("made", "first", "second"):
        _report(record_property, "a " + name, [round(r[name]) for r in readings])

    # On Linux a runner with a sound server answers with the server's times: read, not judged.
    if sys.platform == "win32":
        _within("first resume()", [r["first"] for r in readings], 100, 331)
    assert all(r["second"] < 70 for r in readings), readings


def test_a_context_made_at_the_load_waits_at_its_first_resume(launched, sites, engine_reaches, record_property):
    if not engine_reaches("firefox-80"):
        _runs_after_a_click(launched, sites)
        return
    readings = []
    for _ in range(B_LAUNCHES):
        with launched() as browser:
            page = _open(browser, sites.url("A", "/b"))
            page.wait_for_timeout(3000)
            readings.append(_click(page))
    for name in ("first", "second"):
        _report(record_property, "b " + name, [round(r[name]) for r in readings])

    _within("first resume()", [r["first"] for r in readings], 77, 250)
    assert all(r["second"] < 70 for r in readings), readings


def test_the_audio_server_is_reached_in_the_constructor(launched, sites, engine_reaches, monkeypatch, tmp_path):
    """Retail opens its connection to the audio server inside `new AudioContext()`, on the main thread of the page, so a
    page whose server is busy waits in the constructor and not in `resume()`. The log of the module says where it happens."""
    monkeypatch.setenv("MOZ_LOG", "timestamp,sync,cubeb:5")
    monkeypatch.setenv("MOZ_LOG_FILE", str(tmp_path / "cubeb"))
    if not engine_reaches("firefox-80"):
        _runs_after_a_click(launched, sites)
        return
    with launched() as browser:
        _open(browser, sites.url("A", "/b"))
        lines = [line for log in tmp_path.iterdir()
                 for line in log.read_text(encoding="utf-8", errors="replace").splitlines()]
    opened = [line for line in lines if "media.audioipc.stack_size" in line and "[Child" in line]
    assert opened, "a page made a context and no content process reached the audio server: %d log lines" % len(lines)
    assert all(": Main Thread]" in line for line in opened), opened


def test_a_context_after_close_or_at_another_rate_waits_too(launched, sites, engine_reaches, record_property):
    if not engine_reaches("firefox-80"):
        _runs_after_a_click(launched, sites)
        return
    with launched() as browser:
        _report(record_property, "d", _click(_open(browser, sites.url("A", "/d"))))
    with launched() as browser:
        got = _click(_open(browser, sites.url("A", "/c")))
    _report(record_property, "c", got)

    _within("44100 Hz beside a running context", got["otherRate"], 48, 233)
    _within("after close()", got["after"], 78, 208)


def test_a_frame_of_another_site_waits_too(launched, sites, engine_reaches, record_property):
    if not engine_reaches("firefox-80"):
        _runs_after_a_click(launched, sites)
        return
    with launched() as browser:
        got = _click(_open(browser, sites.url("A", "/e?frame=") + sites.url("B", "/e-frame")))
    _report(record_property, "e", got["frame"])

    _within("in the frame", got["frame"], 102, 201)


def test_an_open_stream_shortens_the_wait_while_the_card_is_awake(launched, sites, engine_reaches, record_property):
    if not engine_reaches("firefox-80"):
        _runs_after_a_click(launched, sites)
        return
    with launched() as browser:
        got = _click(_open(browser, sites.url("A", "/gp")))
    _report(record_property, "g, p", got)

    _within("while the <audio> plays", got["playing"], 34, 169)
    _within("while the <audio> is paused for a second", got["paused"], 34, 169)
    _within("after ten seconds of silence", got["asleep"], 77, 432)


def test_two_outputs_asked_in_one_click_are_ready_in_that_order(launched, sites, engine_reaches, record_property):
    if not engine_reaches("firefox-80"):
        _runs_after_a_click(launched, sites)
        return
    with launched() as browser:
        page = _open(browser, sites.url("A", "/two"))
        for _ in range(CLICKS):
            got = _click(page)
    later = [run["second"] - run["first"] for run in got["runs"]]
    _report(record_property, "two contexts", [round(ms) for ms in later])

    assert len(later) == CLICKS
    assert all(ms >= 28 for ms in later), later


def test_a_page_and_its_cross_site_frame_are_ready_in_the_order_they_asked(launched, sites, engine_reaches,
                                                                          record_property):
    if not engine_reaches("firefox-80"):
        _runs_after_a_click(launched, sites)
        return
    with launched() as browser:
        page = _open(browser, sites.url("A", "/top?frame=") + sites.url("B", "/top-frame"))
        for _ in range(CLICKS):
            got = _click(page)
    later = [run["second"] - run["first"] for run in got["runs"]]
    _report(record_property, "page and frame", [round(ms) for ms in later])

    assert len(later) == CLICKS
    assert all(ms > 0 for ms in later), later
