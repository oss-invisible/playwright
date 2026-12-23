"""F233, a measurement: what a page is told about HEVC and about encoding, by retail Firefox 159 on Windows and by
the product (on Linux with and without the host's libavcodec). Prints one line per case and writes a JSON file."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

PAGE = r"""<!doctype html><meta charset=utf-8><script>
const TYPES = ['video/mp4; codecs="hvc1.1.6.L93.B0"', 'video/mp4; codecs="hev1.1.6.L93.B0"',
  'video/mp4; codecs="hvc1.2.4.L120.B0"', 'video/mp4; codecs="avc1.42E01E"', 'video/mp4; codecs="mp4a.40.2"',
  'video/webm; codecs="vp9"', 'video/webm; codecs="vp8"', 'video/mp4; codecs="av01.0.04M.08"',
  'audio/webm; codecs="opus"', 'audio/ogg; codecs="opus"', 'audio/mp4', 'video/mp4', 'video/webm'];
const VIDEO = ['hvc1.1.6.L93.B0', 'hev1.1.6.L93.B0', 'avc1.42001f', 'avc1.4d002a', 'vp8', 'vp09.00.10.08',
  'av01.0.04M.08'];
const AUDIO = ['mp4a.40.2', 'opus', 'vorbis', 'flac', 'mp3', 'pcm-s16'];
const out = {};
const put = async (name, f) => {
  try {
    out[name] = await Promise.race([Promise.resolve().then(f),
      new Promise(r => setTimeout(() => r("no answer in 10 s"), 10000))]);
  } catch (e) { out[name] = e.name + ": " + e.message; }
};
const info = i => [i.supported, i.smooth, i.powerEfficient].join(" ");
(async () => {
  const video = document.createElement("video");
  for (const t of TYPES) {
    await put("canPlayType " + t, () => video.canPlayType(t));
    await put("MediaSource.isTypeSupported " + t, () => MediaSource.isTypeSupported(t));
    await put("MediaRecorder.isTypeSupported " + t, () => MediaRecorder.isTypeSupported(t));
    const kind = t.startsWith("audio") ? "audio" : "video";
    if (!t.includes("codecs")) continue;
    const config = kind === "audio" ? {contentType: t, channels: "2", bitrate: 128000, samplerate: 48000}
      : {contentType: t, width: 1280, height: 720, bitrate: 2000000, framerate: 30};
    for (const type of ["file", "media-source"])
      await put("decodingInfo " + type + " " + t,
        async () => info(await navigator.mediaCapabilities.decodingInfo({type, [kind]: config})));
    for (const type of ["record", "webrtc"])
      await put("encodingInfo " + type + " " + t,
        async () => info(await navigator.mediaCapabilities.encodingInfo({type, [kind]: config})));
  }
  for (const t of ["video/H265", "video/H264", "video/VP8", "video/VP9", "video/AV1"]) {
    const config = {contentType: t, width: 1280, height: 720, bitrate: 2000000, framerate: 30};
    await put("encodingInfo webrtc " + t,
      async () => info(await navigator.mediaCapabilities.encodingInfo({type: "webrtc", video: config})));
    await put("decodingInfo webrtc " + t,
      async () => info(await navigator.mediaCapabilities.decodingInfo({type: "webrtc", video: config})));
  }
  await put("RTCRtpSender video codecs", () => RTCRtpSender.getCapabilities("video").codecs.map(c => c.mimeType).join(" "));
  await put("RTCRtpReceiver video codecs", () => RTCRtpReceiver.getCapabilities("video").codecs.map(c => c.mimeType).join(" "));
  for (const codec of VIDEO) {
    for (const acceleration of ["no-preference", "prefer-hardware", "prefer-software"]) {
      const c = {codec, hardwareAcceleration: acceleration};
      await put("VideoDecoder " + codec + " " + acceleration, async () => (await VideoDecoder.isConfigSupported(c)).supported);
      await put("VideoEncoder " + codec + " " + acceleration, async () => (await VideoEncoder.isConfigSupported(
        {...c, width: 1280, height: 720, bitrate: 2000000, framerate: 30})).supported);
    }
  }
  for (const codec of AUDIO) {
    const c = {codec, sampleRate: 48000, numberOfChannels: 2};
    await put("AudioDecoder " + codec, async () => (await AudioDecoder.isConfigSupported(c)).supported);
    await put("AudioEncoder " + codec, async () => (await AudioEncoder.isConfigSupported({...c, bitrate: 128000})).supported);
  }
  await fetch("/", {method: "POST", body: JSON.stringify(out)});
})();
</script>"""

posted: list = []


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode())

    def do_POST(self):
        posted.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


def wait() -> dict:
    end = time.monotonic() + 300
    while time.monotonic() < end:
        if posted:
            return posted.pop()
        time.sleep(0.2)
    raise TimeoutError("the page posted nothing")


def retail(url: str) -> dict:
    import _retail_reference

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        prefs = dict(_retail_reference.PROFILE_PREFS)
        Path(profile, "user.js").write_text(
            "".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()), encoding="utf-8")
        process = subprocess.Popen([_retail_reference.retail_executable(), "-headless", "-no-remote", "-profile",
                                    profile, url])
        try:
            return wait()
        finally:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
            process.wait(30)


def ours(url: str) -> dict:
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, headless=True) as browser:
        page = browser.new_page()
        page.goto(url)
        return wait()


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    out = {}
    for name in sys.argv[1:]:
        out[name] = (retail if name == "retail" else ours)(url)
    server.shutdown()
    for case in out[sys.argv[1]]:
        print("%s | %s" % (case, " | ".join("%s=%s" % (name, out[name].get(case)) for name in out)), flush=True)
    Path(os.environ.get("F233_EVIDENCE", "f233.json")).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
