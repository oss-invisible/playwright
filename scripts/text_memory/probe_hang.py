"""Which call of the memory page never returns in the retail on windows-11-arm, and where its threads wait (a probe, removed once the cause is known).

    python scripts/text_memory/probe_hang.py <retail folder> <out-dir>

One launch per variant, each on a page that tells every call before it starts. On the first hang the debugger is fetched and dumps the stacks of the page's
process and of the parent, with Mozilla's and Microsoft's symbols.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent))
import memory  # noqa: E402
import capture  # noqa: E402

memory.PHASE_SECONDS = 45
# the lines that stop hold characters of U+30FF to U+3298 (gothic-kana and gothic-ideographs return): one call for each, so the last told is the one that stops
NARROW = range(0x30FF, 0x3299)
VARIANTS = {
    "one-char-dom": [["MS Gothic", None, 0, ["chars-dom"]]],
    "one-char-fill": [["MS Gothic", None, 0, ["chars-fill"]]],
    "bopomofo": [["MS Gothic", 0x3100, 49, ["dom"]]],
    "hangul-jamo": [["MS Gothic", 0x3131, 95, ["dom"]]],
    "kanbun-strokes": [["MS Gothic", 0x3190, 96, ["dom"]]],
    "enclosed": [["MS Gothic", 0x3200, 153, ["dom"]]],
}

PAGE = """<!doctype html><meta charset="utf-8"><title>hang probe</title><body><div id="text"></div><script>
const SPEC = __SPEC__;
const run = (first, count) => Array.from({length: count}, (_, i) => String.fromCodePoint(first + i)).join("");
const frames = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
const tell = body => fetch("/ready", {method: "POST", body: JSON.stringify(body)});
addEventListener("error", event => tell({phase: "error", error: String(event.message)}));
addEventListener("unhandledrejection", event => tell({phase: "error", error: String(event.reason)}));
const step = name => { const r = new XMLHttpRequest(); r.open("POST", "/step", false); r.send(name); };
function each(c, box, name, ops) {
  const hex = n => "U+" + n.toString(16);
  for (let n = __FIRST__; n <= __LAST__; n++) {
    if (ops.includes("chars-fill")) {
      c.font = "16px \\"" + name + "\\"";
      step("fillText " + hex(n));
      c.fillText(String.fromCodePoint(n), 0, 20);
    } else {
      const p = document.createElement("span");
      p.style.font = "16px \\"" + name + "\\"";
      p.textContent = String.fromCodePoint(n);
      box.appendChild(p);
      step("layout " + hex(n));
      box.offsetHeight;
    }
  }
}
function write() {
  const box = document.getElementById("text");
  const c = document.createElement("canvas").getContext("2d");
  c.canvas.width = 1280;
  c.canvas.height = 1600;
  let row = 0;
  for (const [name, first, count, ops] of SPEC) {
    if (first === null) { each(c, box, name, ops); continue; }
    const chars = run(first, count);
    for (const size of [16, 32]) {
      if (ops.includes("dom")) {
        step("dom " + name + " " + size);
        const p = document.createElement("p");
        p.style.font = size + "px \\"" + name + "\\"";
        p.style.wordBreak = "break-all";
        p.textContent = chars;
        box.appendChild(p);
        step("layout " + name + " " + size);
        box.offsetHeight;
      }
      step("font " + name + " " + size);
      c.font = size + "px \\"" + name + "\\"";
      for (let i = 0; i < chars.length; i += 80) {
        const y = 20 + (row++ % 40) * 39;
        const at = k => "U+" + (chars.codePointAt(k) || 0).toString(16);
        if (ops.includes("fill")) {
          step("fillText " + name + " " + size + " from " + at(i));
          c.fillText(chars.slice(i, i + 40), 0, y);
        }
        if (ops.includes("stroke") && i + 40 < chars.length) {
          step("strokeText " + name + " " + size + " from " + at(i + 40));
          c.strokeText(chars.slice(i + 40, i + 80), 0, y);
        }
      }
    }
  }
  step("getImageData");
  c.getImageData(0, 0, 1, 1);
}
addEventListener("load", async () => {
  await frames();
  await tell({phase: "idle", visibility: document.visibilityState});
  await fetch("/go");
  write();
  await frames();
  await tell({phase: "text", visibility: document.visibilityState});
});
</script>"""


def debugger(work: Path) -> Path:
    """cdb.exe for x64, out of the WinDbg package Microsoft publishes."""
    appinstaller = urllib.request.urlopen("https://aka.ms/windbg/download", timeout=60).read()
    uri = ElementTree.fromstring(appinstaller).find(".//{*}MainBundle").get("Uri")
    with zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(uri, timeout=300).read())) as bundle:
        name = next(n for n in bundle.namelist() if n.lower().endswith("x64.msix"))
        with zipfile.ZipFile(io.BytesIO(bundle.read(name))) as package:
            package.extractall(work, [n for n in package.namelist() if n.lower().startswith("amd64/")])
    return work / "amd64" / "cdb.exe"


def stacks(cdb: Path, pid: int, file: Path, symbols: Path) -> None:
    path = "srv*%s*https://symbols.mozilla.org;srv*%s*https://msdl.microsoft.com/download/symbols" % (symbols, symbols)
    done = subprocess.run([str(cdb), "-pv", "-p", str(pid), "-y", path, "-c", "~*kc 60; qd"], capture_output=True, text=True, errors="replace",
                          timeout=900, stdin=subprocess.DEVNULL)
    file.write_text(done.stdout + done.stderr, encoding="utf-8")


def autopsy(folder: Path, out: Path, name: str, tools: list) -> None:
    before = {p.pid: sum(p.cpu_times()[:2]) for p in memory.browsers(folder)}
    time.sleep(5)
    alive = []
    for p in memory.read(folder):
        try:
            cpu = sum(psutil.Process(p["pid"]).cpu_times()[:2])
        except psutil.NoSuchProcess:
            continue
        alive.append((cpu, p))
        print("  alive: %s pid %d, %.1f s of CPU, %.1f in the last 5 s, %d MB" % (p["kind"], p["pid"], cpu, cpu - before.get(p["pid"], cpu), p["rss"] // memory.MB))
    for _, p in alive:
        if p["kind"] == "tab":
            print("  fonts mapped by tab %d: %s" % (p["pid"], memory.mapped_fonts(p["pid"])), flush=True)
    if not tools:
        work = Path(os.environ["TEMP"], "cdb")
        work.mkdir(exist_ok=True)
        tools.append(debugger(work))
        for p in [a[1] for a in alive if a[1]["kind"] in ("tab", "parent")]:
            file = out / ("stacks-%s-%s-%d.txt" % (name, p["kind"], p["pid"]))
            stacks(tools[0], p["pid"], file, work / "symbols")
            print("  stacks of %s %d in %s, %d bytes" % (p["kind"], p["pid"], file.name, file.stat().st_size), flush=True)


def main() -> None:
    folder, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    prefs = {**capture.PREFS, **capture.BRANCHES["product"], "layout.css.devPixelsPerPx": "1.0",
             "widget.windows.window_occlusion_tracking.enabled": False}
    tools: list = []
    for name, spec in VARIANTS.items():
        memory.PAGE = PAGE.replace("__SPEC__", json.dumps(spec)).replace("__FIRST__", str(NARROW[0])).replace("__LAST__", str(NARROW[-1]))
        served = memory.Served()
        browser, profile = capture.start(folder / "firefox.exe", prefs, [served.url])
        started = time.monotonic()
        try:
            served.wait("idle")
            served.go.set()
            served.wait("text")
            print("%s: returned, %d calls, %.0f s" % (name, len(served.steps), time.monotonic() - started), flush=True)
        except RuntimeError as error:
            print("%s: HUNG after %d calls, the last: %s; %s" % (name, len(served.steps), served.steps[-2:], str(error)[:120]), flush=True)
            try:
                autopsy(folder, out, name, tools)
            except Exception as failure:  # the stacks are extra: a debugger that cannot be fetched does not stop the variants
                print("  autopsy failed: %s: %s" % (type(failure).__name__, failure), flush=True)
        finally:
            capture.stop(browser, profile)
            served.close()
            memory.gone(folder)


if __name__ == "__main__":
    main()
