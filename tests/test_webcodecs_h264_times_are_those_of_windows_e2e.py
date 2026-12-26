"""A `VideoDecoder` gives each H.264 frame the time the Windows decoder gives it, on every host.

What it fixes (`firefox-78`, `dom/media/StealthPresentationTimes`): on Linux Firefox decodes H.264 with libavcodec, which keeps on a
frame the time of the chunk the picture came from. Windows Firefox decodes with the Media Foundation decoder and, when WebCodecs asks
to keep the original times, gives the frames that come out the input times in increasing order (Mozilla's own rule,
`dom/media/platforms/wmf/WMFVideoMFTManager.cpp`, `CreateDecoderParams::Option::KeepOriginalPts`). A page that feeds chunks whose times
fall, or whose decode order differs from the display order, reads which of the two it is on.

The chunks are made by x264, and chunk `i` is given the time `1000 - i` ms. Three streams of 24 frames of 320x240 (no B frames; one B
frame; a B pyramid) carry `max_num_reorder_frames`. Two carry no bitstream restriction, so how many pictures are held back comes from
the profile, level and size: baseline 320x240 level 1.3 (7), and 64x64 level 3.0 with 40 frames (16, the most there is).
`tests/data/webcodecs_h264_times.json` holds the times retail Firefox 159 gave on Windows (`oss-invisible/WebCodecs`,
`captures/h264/retail-win-dpb-depth` and `retail-win-no-restriction`). Only the times are compared: how many frames are out after each chunk depends on the decoder.

On Windows that dependence reaches the times too: each frame takes the smallest time entered so far, and when the Media Foundation decoder gives the first frame with two
chunks in, the succession starts 999, 1000. Stock Firefox 159 does it too (1 decode in 200 of the `base` stream on a windows-latest runner). There the times are judged
by the rule (`_h264_times.py`), and the first frame must come out no earlier than retail's: how many are held back is set by the
stream, not by the load. On Linux our code takes from the packets only what a picture needs (`dom/media/StealthPresentationTimes`), whatever the decoder's
timing, and the succession is the one of retail.

An engine before `firefox-78` answers what the host's decoder answers, so there the test asserts only that every chunk gives a frame.
"""
from __future__ import annotations

import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

from _h264_times import as_windows_gives
from _servers import LocalServer

pytestmark = pytest.mark.e2e

STREAMS = json.loads((Path(__file__).parent / "data" / "webcodecs_h264_times.json").read_text(encoding="utf-8"))

DECODE = """async (stream) => {
  const times = [], errors = [];
  const decoder = new VideoDecoder({output: f => { times.push(f.timestamp / 1000); f.close(); }, error: e => errors.push(String(e))});
  const bytes = atob(stream.chunks[0].data);
  const sps = bytes.indexOf('\\x00\\x00\\x01\\x67') + 4;
  const hex = at => bytes.charCodeAt(at).toString(16).padStart(2, '0');
  decoder.configure({codec: 'avc1.' + hex(sps) + hex(sps + 1) + hex(sps + 2)});
  stream.chunks.forEach((c, i) => decoder.decode(new EncodedVideoChunk({
    type: c.key ? 'key' : 'delta', timestamp: (1000 - i) * 1000, data: Uint8Array.from(atob(c.data), x => x.charCodeAt(0))})));
  await decoder.flush().catch(e => errors.push(String(e)));
  return {times, errors};
}"""


class _Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b"<!doctype html><title>decode</title>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_the_times_of_decoded_h264_frames_are_those_of_retail_on_windows(firefox_binary, engine_reaches):
    from invisible_playwright import InvisiblePlaywright

    with LocalServer(("127.0.0.1", 0), _Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US",
                                     timezone="America/New_York") as browser:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                got = {stream["name"]: page.evaluate(DECODE, stream) for stream in STREAMS}
        finally:
            server.shutdown()

    # Every stream is read before the verdict, so one round names all the streams that differ.
    wrong = []
    for stream in STREAMS:
        answer = got[stream["name"]]
        if not engine_reaches("firefox-78"):
            times_hold = len(answer["times"]) == len(stream["chunks"])
        elif sys.platform == "win32":
            times_hold = as_windows_gives(answer["times"], [1000 - i for i in range(len(stream["chunks"]))], stream["retail_times"])
        else:
            times_hold = answer["times"] == stream["retail_times"]
        if answer["errors"] or not times_hold:
            wrong.append((stream["name"], answer["errors"], answer["times"]))
    assert not wrong, wrong
