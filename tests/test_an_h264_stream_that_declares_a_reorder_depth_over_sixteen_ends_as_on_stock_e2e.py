"""An H.264 stream that declares more reordered pictures than any decoder holds ends as on stock Firefox.

What it fixes (`firefox-78`, `dom/media/StealthPresentationTimes`): the engine hands libavcodec the reorder depth the Windows decoder
uses, read from the first SPS of the stream. A page writes those bytes and the field has no ceiling when the SPS carries the
bitstream restriction; libavcodec aborts its process over 16 held pictures, so the engine caps it. The stream here is the first one of
`tests/data/webcodecs_h264_times.json` with an extra SPS that declares 1000 pictures before the real one.

The verdict is the one of stock Firefox on the same stream in the same job: the same answer about errors, the same number of
frames, and a page that still answers afterwards.
"""
from __future__ import annotations

import base64
import http.server
import json
import threading
from pathlib import Path

import pytest

from _popup_geometry import in_a_thread_of_its_own
from _servers import LocalServer
from _stock_twin import OwnDisplay, stock_client
import _reference_profile

pytestmark = pytest.mark.e2e

STREAMS = json.loads((Path(__file__).parent / "data" / "webcodecs_h264_times.json").read_text(encoding="utf-8"))

# Baseline profile, level 3.0, max_num_reorder_frames = max_dec_frame_buffering = 1000.
SPS_OF_A_THOUSAND = bytes.fromhex("00000001" "67 42 00 1e f4 21 34 03 c2 21 10 07 d2 00 fa 60")

DECODE = """async (stream) => {
  const times = [], errors = [];
  const decoder = new VideoDecoder({output: f => { times.push(f.timestamp / 1000); f.close(); }, error: e => errors.push(e.name)});
  decoder.configure({codec: stream.codec});
  stream.chunks.forEach((c, i) => decoder.decode(new EncodedVideoChunk({
    type: c.key ? 'key' : 'delta', timestamp: (1000 - i) * 1000, data: Uint8Array.from(atob(c.data), x => x.charCodeAt(0))})));
  await decoder.flush().catch(e => errors.push(e.name));
  return {frames: times.length, errors: errors.length > 0};
}"""


def _stream() -> dict:
    chunks = [dict(c) for c in STREAMS[0]["chunks"]]
    first = base64.b64decode(chunks[0]["data"])
    at = first.index(b"\x00\x00\x01\x67") + 4
    chunks[0]["data"] = base64.b64encode(SPS_OF_A_THOUSAND + first).decode("ascii")
    return {"codec": "avc1." + first[at:at + 3].hex(), "chunks": chunks}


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


def _decode_then_ask(browser, url: str, stream: dict) -> dict:
    page = browser.new_page()
    page.goto(url)
    answer = page.evaluate(DECODE, stream)
    answer["page_answers"] = page.evaluate("() => 1 + 1") == 2
    return answer


def test_a_stream_that_declares_a_reorder_depth_over_sixteen_ends_as_on_stock(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    stream = _stream()
    with LocalServer(("127.0.0.1", 0), _Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        try:
            def on_stock() -> dict:
                with OwnDisplay() as display, stock_client()() as p:
                    browser = p.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=_reference_profile.prefs())
                    try:
                        return _decode_then_ask(browser, url, stream)
                    finally:
                        browser.close()

            stock = in_a_thread_of_its_own(on_stock)
            with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US",
                                     timezone="America/New_York") as browser:
                ours = _decode_then_ask(browser, url, stream)
        finally:
            server.shutdown()

    assert stock["page_answers"], ("BROKEN CONTROL: the page of stock no longer answers", stock)
    assert ours == stock
