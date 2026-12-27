"""The time of drawing text on a canvas, cold and warm: ours with the libraries on, ours with them off, and the retail.

    python scripts/text_proof/times.py <our browser> <out-dir> [--retail <folder of firefox.exe>] [--runs 5]

One page on 127.0.0.1, in a new process and a new profile each run, the browsers by turns. Each pass draws every family at every size with fillText,
strokeText and measureText and is flushed with getImageData:
  cold    the first pass of the process: the fonts are read and every glyph is new;
  sizes   the same families at other sizes: the fonts are loaded, the glyphs are new;
  warm    the first pass again, 20 times: every glyph is cached; the median pass.
The table is the median of --runs with the smallest and the largest, and ours with the libraries over ours without them.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "text_matrix"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "text_memory"))
import capture  # noqa: E402
import memory  # noqa: E402

PREF = memory.PREF
PAGE_SECONDS = 180

PAGE = """<!doctype html><meta charset="utf-8"><title>times</title>
<body>
<script>
const run = (first, count) => Array.from({length: count}, (_, i) => String.fromCodePoint(first + i)).join("");
const latin = run(0x21, 94) + run(0xC0, 190);
const GROUPS = {
  latin: [["Segoe UI", latin], ["Arial", latin], ["Times New Roman", latin], ["Consolas", latin], ["Calibri", latin]],
  cjk: [["Microsoft YaHei", run(0x4E00, 600)], ["MS Gothic", run(0x3041, 180)], ["Malgun Gothic", run(0xAC00, 600)]],
  emoji: [["Segoe UI Emoji", run(0x1F600, 80) + run(0x1F300, 120)]],
};
const canvas = document.createElement("canvas");
canvas.width = 2048;
canvas.height = 1600;
document.body.appendChild(canvas);
const c = canvas.getContext("2d");

function pass(sizes) {
  const took = {};
  let row = 0, widths = 0;
  for (const [group, families] of Object.entries(GROUPS)) {
    const start = performance.now();
    for (const [family, text] of families) {
      const chars = Array.from(text);
      for (const size of sizes) {
        c.font = size + "px \\"" + family + "\\"";
        for (let i = 0; i < chars.length; i += 40) {
          const line = chars.slice(i, i + 40).join("");
          const y = 40 + (row++ % 38) * 40;
          c.fillText(line, 0, y);
          c.strokeText(line, 0, y + 20);
          widths += c.measureText(line).width;
        }
      }
    }
    c.getImageData(0, 0, 1, 1);
    took[group] = performance.now() - start;
  }
  took.total = Object.values(took).reduce((a, b) => a + b, 0);
  took.widths = widths;
  return took;
}

const median = values => values.sort((a, b) => a - b)[values.length >> 1];
const tell = body => fetch("/done", {method: "POST", body: JSON.stringify(body)});
addEventListener("error", event => tell({error: String(event.message)}));
addEventListener("load", () => setTimeout(() => {
  const cold = pass([13, 16, 24, 32]);
  const sizes = pass([14, 18, 28, 40]);
  const warm = Array.from({length: 20}, () => pass([13, 16, 24, 32]));
  const out = {dpr: devicePixelRatio, isolated: crossOriginIsolated, cold, sizes, warm: {}};
  for (const key of Object.keys(cold)) out.warm[key] = median(warm.map(one => one[key]));
  tell(out);
}, 3000));
</script>"""


class Served:
    """The page on 127.0.0.1, cross-origin isolated for the fine clock, and the one reading it posts back."""

    def __init__(self):
        self.done = threading.Event()
        self.said: dict = {}
        served = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, status: int, body: bytes = b""):
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cross-Origin-Opener-Policy", "same-origin")
                self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/":
                    self.answer(200, PAGE.encode("utf-8"))
                else:
                    self.answer(404)

            def do_POST(self):
                served.said = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.answer(204)
                served.done.set()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/" % self.server.server_address[1]

    def reading(self) -> dict:
        if not self.done.wait(PAGE_SECONDS):
            raise RuntimeError("the page posted nothing in %d s" % PAGE_SECONDS)
        if "error" in self.said:
            raise RuntimeError("the page failed: %s" % self.said["error"])
        return self.said

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def ours(binary: Path, libraries: bool) -> dict:
    from invisible_playwright import InvisiblePlaywright

    options = dict(seed=0, headless=True, locale="en-US", timezone="America/New_York", pin={"screen.dpr": 1.0}, show_cursor=False,
                   binary_path=str(binary))
    if not libraries:
        options["extra_prefs"] = {PREF: False}
    served = Served()
    try:
        with InvisiblePlaywright(**options) as browser:
            browser.new_page().goto(served.url)
            read = served.reading()
            if sys.platform == "win32":
                read["pref"] = memory.pref_of(memory.read(binary.parent.resolve()))
            return read
    finally:
        served.close()


def retail(folder: Path) -> dict:
    prefs = {**capture.PREFS, **capture.BRANCHES["product"], "layout.css.devPixelsPerPx": "1.0",
             "widget.windows.window_occlusion_tracking.enabled": False}
    served = Served()
    browser, profile = capture.start(folder / "firefox.exe", prefs, [served.url])
    try:
        return served.reading()
    finally:
        capture.stop(browser, profile)
        served.close()


def table(results: dict) -> str:
    who = list(results)
    rows = ["%-14s" % "ms" + "".join(" %28s" % name for name in who) + "   with/without"]
    for phase in ("cold", "sizes", "warm"):
        for key in ("latin", "cjk", "emoji", "total"):
            row, medians = "%-14s" % ("%s.%s" % (phase, key)), {}
            for name in who:
                values = [one[phase][key] for one in results[name] if "error" not in one]
                if values:
                    medians[name] = statistics.median(values)
                    row += " %28s" % ("%.2f (%.2f..%.2f)" % (medians[name], min(values), max(values)))
                else:
                    row += " %28s" % "no reading"
            with_, without = medians.get("ours-libraries"), medians.get("ours-without")
            row += "   %.3f" % (with_ / without) if with_ is not None and without else "   -"
            rows.append(row)
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--retail", type=Path)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    binary = args.binary.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    readers = {"ours-libraries": lambda: ours(binary, True), "ours-without": lambda: ours(binary, False)}
    if args.retail:
        readers["retail"] = lambda: retail(args.retail.resolve())
    results: dict = {name: [] for name in readers}
    failed = []
    for n in range(1, args.runs + 1):
        for name, reader in readers.items():
            try:
                one = reader()
                print("%s run %d: cold %.1f ms, sizes %.1f ms, warm %.2f ms, dpr %s, isolated %s, pref %s" % (
                    name, n, one["cold"]["total"], one["sizes"]["total"], one["warm"]["total"], one["dpr"], one["isolated"], one.get("pref", "-")), flush=True)
            except Exception as error:  # one reading that fails does not take the others with it
                one = {"error": "%s: %s" % (type(error).__name__, error)}
                print("%s run %d: %s" % (name, n, one["error"][:300]), flush=True)
                failed.append("%s run %d" % (name, n))
            results[name].append(one)
            (args.out / "times.json").write_text(json.dumps({"host": capture.host(), "results": results}, indent=1), encoding="utf-8")
    text = table(results)
    print(text, flush=True)
    (args.out / "times.txt").write_text(text, encoding="utf-8")
    if failed:
        raise SystemExit("no reading from: %s" % ", ".join(failed))


if __name__ == "__main__":
    main()
