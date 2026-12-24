"""On Linux the engine decodes H.264 and AAC with its own libavcodec, as the system decoders of Windows do.

A page is told "probably" for H.264 and AAC on every host, because the answer is declared. Before the bundled
decoders a Linux host without libavcodec gave that answer and then failed to decode. Here the host's library is
hidden from the engine (empty files of its names, first in ``LD_LIBRARY_PATH``) and the media is decoded for real.

The control that the library is hidden: the H.264 encoder stays the host's, so ``VideoEncoder`` refuses the
configuration that the retail accepts. Samples: ``gizmo-short.mp4`` and ``adts.aac`` of Firefox's media tests.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e

DATA = Path(__file__).parent / "data" / "bundled_codecs"
#: WebCodecs exists in a secure context only (``VideoEncoder.webidl``: ``SecureContext``).
ORIGIN = "https://codecs.test"
TYPES = {"v.mp4": ("gizmo-short.mp4", "video/mp4"), "a.aac": ("adts.aac", "audio/aac")}
#: The library names Firefox's FFmpegRuntimeLinker tries, newest first.
HOST_LIBRARIES = ["libavcodec.so.%d" % version for version in range(53, 63)] + ["libavcodec-ffmpeg.so.%d" % version
                                                                              for version in range(56, 59)]

PROBE_JS = """async () => {
  const video = document.createElement("video");
  video.muted = true;
  const loaded = new Promise(done => { video.onloadeddata = () => done(true); video.onerror = () => done(false); });
  video.src = "/v.mp4";
  const frame = await loaded;
  let size = null, painted = false;
  if (frame) {
    size = [video.videoWidth, video.videoHeight];
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = size;
    const context = canvas.getContext("2d");
    context.drawImage(video, 0, 0);
    painted = context.getImageData(0, 0, ...size).data.some((v, i) => i % 4 !== 3 && v !== 0);
  }
  const audio = new OfflineAudioContext(1, 1, 44100);
  const bytes = await (await fetch("/a.aac")).arrayBuffer();
  const samples = await audio.decodeAudioData(bytes).then(buffer => buffer.length > 0, () => false);
  const encoder = await VideoEncoder.isConfigSupported({codec: "avc1.42001f", width: 640, height: 480});
  // The video with its AAC track plays to the end.
  const player = document.createElement("video");
  player.muted = true;
  const ended = new Promise(done => { player.onended = () => done(player.currentTime > 0.2); player.onerror = () => done(false); });
  player.src = "/v.mp4";
  player.play().catch(() => {});
  const played = await ended;
  const track = await audio.decodeAudioData(await (await fetch("/v.mp4")).arrayBuffer()).then(b => b.length > 0, () => false);
  // What the page is told, the same on every system (receiverH264 is that of a Windows Firefox with its OpenH264 plugin).
  const told = {};
  for (const type of ['video/mp4; codecs="avc1.42E01E"', 'video/mp4; codecs="mp4a.40.2"'])
    told[type] = [player.canPlayType(type), MediaSource.isTypeSupported(type)];
  const info = await navigator.mediaCapabilities.decodingInfo({type: "file",
    video: {contentType: 'video/mp4; codecs="avc1.42E01E"', width: 640, height: 480, bitrate: 1000000, framerate: 30}});
  told.decodingInfo = [info.supported, info.smooth];
  told.receiverH264 = RTCRtpReceiver.getCapabilities("video").codecs.some(c => c.mimeType === "video/H264");
  return {size, painted, samples, played, track, told, encoder: encoder.supported};
}"""


def _serve(route):
    name = route.request.url.rsplit("/", 1)[-1]
    if name in TYPES:
        file, mime = TYPES[name]
        route.fulfill(body=(DATA / file).read_bytes(), content_type=mime)
    else:
        route.fulfill(body="<title>codecs</title>", content_type="text/html")


def test_h264_and_aac_decode_with_the_host_library_hidden(firefox_binary, engine_reaches, tmp_path, monkeypatch):
    from invisible_playwright import InvisiblePlaywright

    linux = sys.platform == "linux"
    if linux:
        for name in HOST_LIBRARIES:
            (tmp_path / name).write_bytes(b"")
        monkeypatch.setenv("LD_LIBRARY_PATH", str(tmp_path), prepend=":")
    with InvisiblePlaywright(seed=4118, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.route(ORIGIN + "/**", _serve)
        page.goto(ORIGIN + "/")
        got = page.evaluate(PROBE_JS)
    assert got["encoder"] is (not linux), "the host's libavcodec was not hidden" if linux else "no H.264 encoder"
    decoded = {"size": [560, 320], "painted": True, "samples": True, "played": True, "track": True}
    if linux and not engine_reaches("firefox-78"):
        decoded = {"size": None, "painted": False, "samples": False, "played": False, "track": False}
    assert {key: got[key] for key in decoded} == decoded
    assert got["told"] == {'video/mp4; codecs="avc1.42E01E"': ["probably", True], 'video/mp4; codecs="mp4a.40.2"': ["probably", True],
                           "decodingInfo": [True, True], "receiverH264": True}
    if linux and engine_reaches("firefox-78"):
        # the LGPL notice of the FFmpeg code travels with its library
        folder = Path(firefox_binary).resolve().parent
        assert (folder / "libmozavcodec.so").is_file() and (folder / "LICENSE.ffvpx.txt").is_file()
