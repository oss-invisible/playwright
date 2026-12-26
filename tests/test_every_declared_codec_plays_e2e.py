"""Every codec the engine declares as playable plays in it, and every one it declares unplayable does not (F458).

A page asks with ``canPlayType``, ``MediaCapabilities.decodingInfo``, ``MediaSource.isTypeSupported`` and
``VideoDecoder.isConfigSupported``, then plays the media: the answers and the playback must agree, or the browser lies
about its codecs. Declaring HEVC "probably" on a host with no HEVC decoder did that: yes to the question, an error at
the playback.

Each row of ``data/declared_codecs/manifest.json`` is one codec in one container (clips and commands in SOURCES.md).
The rows of the containers every Windows Firefox plays are also asserted to be declared and to play, HEVC aside, so a
browser that declares nothing and plays nothing does not pass.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e

DATA = Path(__file__).parent / "data" / "declared_codecs"
#: WebCodecs exists in a secure context only (``VideoDecoder.webidl``: ``SecureContext``).
ORIGIN = "https://codecs.test"
#: Each file is served with the MIME of its row, the one the page asks about.
MIME = {name: row["types"][0].split(";")[0]
        for row in json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
        for name in (row["file"], row["mse"]) if name}
MIME["manifest.json"] = "application/json"
#: The containers every Windows Firefox plays; ``mkv`` is outside, its audio types change with the Firefox version.
SURE = ("mp4", "webm", "ogg", "mp3", "flac", "wav")

#: Starts the probe and returns at once: ``window.codecProbe`` says what it found, and what it still waits for.
PROBE_JS = """() => {
  const state = window.codecProbe = {done: false, error: null, rows: [], waiting: {}};
  const run = async () => {
  const rows = await (await fetch("/manifest.json")).json();
  const info = async (row, type) => {
    const contentType = row.types[0];
    const config = {type};
    if (row.kind === "video") config.video = {contentType, width: 320, height: 240, bitrate: 300000, framerate: 30};
    else config.audio = {contentType, channels: "1", bitrate: 64000, samplerate: 48000};
    // decodingInfo answers a TypeError to a type with no codec (audio/mpeg): that is no answer to judge.
    try { return (await navigator.mediaCapabilities.decodingInfo(config)).supported; } catch (e) { return null; }
  };
  const drawn = video => {
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = [32, 24];
    const context = canvas.getContext("2d");
    context.drawImage(video, 0, 0, 32, 24);
    const data = context.getImageData(0, 0, 32, 24).data;
    let low = 255, high = 0;
    for (let i = 1; i < data.length; i += 4) { low = Math.min(low, data[i]); high = Math.max(high, data[i]); }
    return high - low > 20;
  };
  // "played", or why not.
  const play = (row, attach) => new Promise(resolve => {
    const element = document.createElement(row.kind);
    element.muted = true;
    document.body.appendChild(element);
    let done = false;
    const finish = why => {
      if (done) return;
      done = true;
      if (why === "ended" && row.kind === "video" &&
          !(element.videoWidth === 320 && element.videoHeight === 240 && drawn(element))) why = "ended blank";
      if (why === "ended" && row.kind === "audio" && element.currentTime < 0.9) why = "ended early";
      if (element.error) why += " code " + element.error.code;
      element.pause(); element.removeAttribute("src"); element.load(); element.remove();
      resolve(why === "ended" ? "played" : why);
    };
    element.onended = () => finish("ended");
    element.onerror = () => finish("error");
    attach(element, finish);
    // A load that fails fires "error" before it rejects play(), so the code of the error is read by then.
    element.play().catch(error => finish("play " + error.name));
  });
  const viaMse = async row => {
    const bytes = await (await fetch("/" + row.mse)).arrayBuffer();
    return play(row, (element, finish) => {
      const source = new MediaSource();
      source.addEventListener("sourceopen", () => {
        try {
          const buffer = source.addSourceBuffer(row.types[0]);
          buffer.addEventListener("error", () => finish("sourcebuffer error"));
          buffer.addEventListener("updateend", () => { if (source.readyState === "open") source.endOfStream(); },
                                  {once: true});
          buffer.appendBuffer(bytes);
        } catch (error) { finish("add " + error.name); }
      }, {once: true});
      element.src = URL.createObjectURL(source);
    });
  };
  const probe = async row => {
    const element = document.createElement(row.kind);
    const out = {name: row.id + "/" + row.container, container: row.container,
                 canPlay: element.canPlayType(row.types[0]) !== "", decodingInfo: await info(row, "file"),
                 file: await play(row, video => { video.src = "/" + row.file; })};
    if (row.mse) Object.assign(out, {isTypeSupported: MediaSource.isTypeSupported(row.types[0]),
                                     decodingInfoMse: await info(row, "media-source"), mse: await viaMse(row)});
    if (row.kind === "video") out.webCodecs = (await VideoDecoder.isConfigSupported(
        {codec: /codecs="([^"]+)"/.exec(row.types[0])[1], codedWidth: 320, codedHeight: 240})).supported;
    return out;
  };
  const queue = rows.slice();
  await Promise.all([1, 2, 3, 4].map(async () => {
    while (queue.length) {
      const row = queue.shift(), name = row.id + "/" + row.container;
      state.waiting[name] = true;
      state.rows.push(await probe(row));
      delete state.waiting[name];
    }
  }));
  };
  run().then(() => { state.done = true; }, error => { state.error = String(error); state.done = true; });
}"""


def disagreements(rows):
    """What a page could catch: an answer that does not match the playback, and a sure codec that is not there."""
    wrong = []
    for row in rows:
        name = row["name"]
        ways = [("file", ("canPlay", "decodingInfo", "webCodecs"))]
        if "mse" in row:
            ways.append(("mse", ("isTypeSupported", "decodingInfoMse")))
        for way, answers in ways:
            played = row[way] == "played"
            for answer in answers:
                if row.get(answer) is not None and row[answer] is not played:
                    wrong.append("%s: %s says %s, %s playback: %s" % (name, answer, row[answer], way, row[way]))
        if name.startswith("hevc") or row["container"] not in SURE:
            continue
        if not (row["canPlay"] and row["file"] == "played"):
            wrong.append("%s: must be declared and play, canPlay %s, file playback: %s" % (name, row["canPlay"], row["file"]))
        if row["container"] in ("mp4", "webm") and not (row["isTypeSupported"] and row["mse"] == "played"):
            wrong.append("%s: must be declared and play in Media Source, isTypeSupported %s, playback: %s" % (
                name, row["isTypeSupported"], row["mse"]))
    return wrong


def _serve(route):
    name = route.request.url.rsplit("/", 1)[-1]
    if name in MIME:
        route.fulfill(body=(DATA / name).read_bytes(), content_type=MIME[name])
    else:
        route.fulfill(body="<title>codecs</title>", content_type="text/html")


def test_every_declared_codec_plays_and_no_other_does(firefox_binary):
    from invisible_playwright import InvisiblePlaywright
    from invisible_playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    with InvisiblePlaywright(seed=4118, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.route(ORIGIN + "/**", _serve)
        page.goto(ORIGIN + "/")
        page.evaluate(PROBE_JS)
        try:
            page.wait_for_function("() => window.codecProbe.done", timeout=120_000)
        except PlaywrightTimeoutError:
            pytest.fail("no playback answered for: %s" % page.evaluate("() => Object.keys(window.codecProbe.waiting)"))
        error, rows = page.evaluate("() => [window.codecProbe.error, window.codecProbe.rows]")
    assert error is None
    assert len(rows) == 43
    assert disagreements(rows) == []
