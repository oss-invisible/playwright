"""PROBE, never merged, stock Firefox only: does a page still sometimes read an audio type as unsupported from mediaCapabilities.decodingInfo().

Each launch opens one local page that reads six audio types at once after load, keeps asking for about 1.9 s (the window in
which the decoder processes report what they support), and reads them again at 2 s. The browser writes PlatformDecoderModule
to MOZ_LOG_FILE; a launch's log is kept only when an answer was false, and the signature looked for is one thread that asked
the Utility WMF decoder twice in a row and got "supports" then "rejects".

Every launch is a fresh copy of the folder of the retail Firefox named by --exe, driven through Marionette.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "scripts")]

PAGE = b"""<!doctype html><meta charset=utf-8><title>probe</title><pre id="out"></pre><script>
(async () => {
  const T = {flac: 'audio/flac', opus: 'audio/webm; codecs="opus"', vorbis: 'audio/ogg; codecs="vorbis"',
             mp3: 'audio/mpeg', aac: 'audio/mp4; codecs="mp4a.40.2"', wav: 'audio/wav; codecs="1"'};
  const K = Object.keys(T);
  const ask = k => navigator.mediaCapabilities.decodingInfo(
      {type: 'file', audio: {contentType: T[k], channels: '2', bitrate: 128000, samplerate: 48000}})
    .then(r => '' + (+r.supported) + (+r.smooth) + (+r.powerEfficient), e => e.name);
  const readAll = async () => { const o = {}; for (const k of K) o[k] = await ask(k); return o; };
  const t0 = performance.now();
  const first = await readAll();
  const firstMs = Math.round(performance.now() - t0);
  const burst = {asked: 0, false: {}, firstFalseMs: null, lastFalseMs: null};
  while (performance.now() - t0 < 1900) {
    const batch = [];
    for (let i = 0; i < 4; i++) for (const k of K) batch.push(ask(k).then(v => [k, v]));
    for (const [k, v] of await Promise.all(batch)) {
      burst.asked++;
      if (v === '000') {
        burst.false[k] = (burst.false[k] || 0) + 1;
        const at = Math.round(performance.now() - t0);
        burst.firstFalseMs ??= at;
        burst.lastFalseMs = at;
      }
    }
  }
  await new Promise(r => setTimeout(r, Math.max(0, 2000 - (performance.now() - t0))));
  const later = await readAll();
  const o = document.getElementById('out');
  o.textContent = JSON.stringify({first, firstMs, burst, later, laterMs: Math.round(performance.now() - t0)});
  o.className = 'done';
})();
</script>"""

#: A line of the content process's question to one decoder module (dom/media/ipc/RemoteDecoderModule.cpp).
SANDBOX = re.compile(r"\[([^\]]+)\]: [A-Z]/PlatformDecoderModule Sandbox (.+?) decoder (supports|rejects) requested type (.+)$")


class Page(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def serve() -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % server.server_address[1]


def log_files(folder: Path):
    return sorted(p for p in folder.iterdir() if p.is_file())


def signature(folder: Path):
    """(Sandbox lines, {type: times one thread got WMF "supports" then "rejects"}, the lines of the first pairs)."""
    total, pairs, excerpt = 0, collections.Counter(), []
    for path in log_files(folder):
        last = {}
        with open(path, encoding="utf-8", errors="replace") as lines:
            for line in lines:
                found = SANDBOX.search(line.rstrip("\r\n"))
                if not found:
                    continue
                total += 1
                thread, module, verdict, mime = found.groups()
                before = last.get(thread)
                if module == "Utility WMF" and verdict == "rejects" and before and before[:3] == ("Utility WMF", "supports", mime):
                    pairs[mime] += 1
                    if len(excerpt) < 6:
                        excerpt.append(before[3])
                        excerpt.append(line.rstrip("\r\n")[:260])
                last[thread] = (module, verdict, mime, line.rstrip("\r\n")[:260])
    return total, dict(pairs), excerpt


def launch_stock(exe: str, url: str) -> dict:
    from _retail_reference import RetailDriver, RetailSession

    with RetailSession(exe, 1.0) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        deadline = time.monotonic() + 30
        while driver.eval("document.getElementById('out').className") != "done":
            if time.monotonic() > deadline:
                raise TimeoutError("the page did not finish")
            time.sleep(0.2)
        return json.loads(driver.eval("document.getElementById('out').textContent"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--minutes", type=float, default=6.5)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    url = serve()
    launch = launch_stock
    os.environ["MOZ_LOG"] = "timestamp,sync,PlatformDecoderModule:4"

    count = collections.Counter()
    first_false, later_false, burst_false, pairs_total = (collections.Counter() for _ in range(4))
    values = {"first": {}, "later": {}}
    cases, errors = [], []
    saved_burst = 0
    end = time.monotonic() + args.minutes * 60
    n = 0
    while time.monotonic() < end:
        n += 1
        work = Path(tempfile.mkdtemp(prefix="flacprobe-"))
        logs = work / "log"
        logs.mkdir()
        os.environ["MOZ_LOG_FILE"] = str(logs / "moz")
        try:
            shutil.copytree(Path(args.exe).parent, work / "ff")
            exe = str(work / "ff" / Path(args.exe).name)
            started = time.monotonic()
            got = launch(exe, url)
            count["launches"] += 1
            count["seconds_ms"] += int((time.monotonic() - started) * 1000)
            count["burst_asked"] += got["burst"]["asked"]
            lines, pairs, excerpt = signature(logs)
            count["sandbox_lines"] += lines
            count["launches_without_log"] += 0 if lines else 1
            for when, total in (("first", first_false), ("later", later_false)):
                for kind, value in got[when].items():
                    per = values[when].setdefault(kind, collections.Counter())
                    per[value] += 1
                    if value == "000":
                        total[kind] += 1
            burst_false.update(got["burst"]["false"])
            pairs_total.update(pairs)
            read_false = [k for k, v in got["first"].items() if v == "000"] + [k for k, v in got["later"].items() if v == "000"]
            any_false = bool(read_false or got["burst"]["false"])
            count["launches_read_false"] += 1 if read_false else 0
            count["launches_burst_false"] += 1 if got["burst"]["false"] else 0
            count["launches_with_pair"] += 1 if pairs else 0
            count["launches_false_without_pair"] += 1 if any_false and not pairs else 0
            if any_false:
                if len(cases) < 40:
                    cases.append({"launch": n, "got": got, "pairs": pairs, "lines": excerpt})
                if read_false or saved_burst < 2:
                    saved_burst += 0 if read_false else 1
                    for path in log_files(logs):
                        with open(path, "rb") as src, gzip.open(out / ("%s-launch%d-%s.gz" % (args.name, n, path.name)), "wb") as dst:
                            shutil.copyfileobj(src, dst)
        except Exception as e:  # noqa: BLE001 - a launch that fails is counted, the probe goes on
            count["errors"] += 1
            if len(errors) < 8:
                errors.append("launch %d: %s: %s\n%s" % (n, type(e).__name__, str(e)[:600], traceback.format_exc()[-900:]))
            if count["errors"] >= 8 and not count["launches"]:
                break
        finally:
            shutil.rmtree(work, ignore_errors=True)
        summary = {"name": args.name, "count": count, "first_false": first_false, "later_false": later_false,
                   "burst_false": burst_false, "pairs": pairs_total, "values": values, "cases": cases, "errors": errors}
        (out / (args.name + ".json")).write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print("SUMMARY " + json.dumps({"name": args.name, "count": count, "first_false": first_false, "later_false": later_false,
                      "burst_false": burst_false, "pairs": pairs_total, "errors": errors[:2]}))
    return 0 if count["launches"] else 1


if __name__ == "__main__":
    sys.exit(main())
