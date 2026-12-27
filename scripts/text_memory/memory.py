"""What the text of a page costs in memory: ours with the libraries on, ours with them off, and the retail on the second launch of its profile.

    python scripts/text_memory/memory.py <retail folder> <our firefox.exe> <out-dir> [--runs 3] [--page text|webfonts|webfonts-large]

One page on 127.0.0.1 in two phases: "idle" (one line of text), then "text" (ten Latin and ten CJK families in the DOM, on a canvas with fillText and
strokeText, and in SVG). At each phase every firefox.exe of that browser is read until the total private working set is still (three reads within 1 %,
60 s at most): working set, private working set and private bytes, summed by process type, and the content process that grew most (the page's), with the
font files it has mapped. The three browsers are read by turns, --runs times, and the table is the median.

With --page webfonts (up to 40 fonts of 1 MB at most) or webfonts-large (the 32 largest), the second phase loads the runner's .ttf files as web fonts and
draws a line of each on a canvas: what a page with many web fonts costs, with the bytes served in the table.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "text_matrix"))
import capture  # noqa: E402

PREF = "zoom.stealth.libraries.enabled"
PHASE_SECONDS = 180
SETTLE_SECONDS = 10
MB = 1024 * 1024

PAGE = """<!doctype html><meta charset="utf-8"><title>text memory</title><body><p id="one">one line</p><div id="text"></div><script>
const LATIN = ["Arial", "Times New Roman", "Segoe UI", "Courier New", "Calibri", "Cambria", "Consolas", "Georgia", "Verdana", "Tahoma"];
// Ideographs and Hangul syllables only: 600 code points from the kana run into bopomofo and jamo, and at U+312E the retail x64 on windows-11-arm stops for
// good in the system's DirectWrite (fail-fast in the global font fallback, run 52105499714).
const CJK = [["Microsoft YaHei", 0x4E00], ["SimSun", 0x5200], ["NSimSun", 0x5600], ["Microsoft JhengHei", 0x5A00], ["MingLiU", 0x5E00],
             ["MS Gothic", 0x6D00], ["Yu Gothic", 0x6200], ["Meiryo", 0x6600], ["Malgun Gothic", 0xAC00], ["DengXian", 0x6A00]];
const run = (first, count) => Array.from({length: count}, (_, i) => String.fromCodePoint(first + i)).join("");
const frames = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
const tell = body => fetch("/ready", {method: "POST", body: JSON.stringify(body)});
addEventListener("error", event => tell({phase: "error", error: String(event.message)}));
addEventListener("unhandledrejection", event => tell({phase: "error", error: String(event.reason)}));
// Each step says whether the window was visible: a hidden one gets no animation frame, and the step after it never comes.
const note = step => tell({phase: step, visibility: document.visibilityState});
addEventListener("visibilitychange", () => note("became " + document.visibilityState));

function present(name) {
  const c = document.createElement("canvas").getContext("2d");
  return ["monospace", "serif"].some(base => {
    c.font = "32px " + base;
    const without = c.measureText("mmmmmwwwwwlli 0123").width;
    c.font = "32px \\"" + name + "\\", " + base;
    return c.measureText("mmmmmwwwwwlli 0123").width !== without;
  });
}

function write() {
  const box = document.getElementById("text");
  const canvas = document.createElement("canvas");
  canvas.width = 1280;
  canvas.height = 1600;
  const c = canvas.getContext("2d");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("width", "1280");
  svg.setAttribute("height", "800");
  const latin = run(0x21, 94) + run(0xC0, 190);
  const all = LATIN.map(name => [name, latin]).concat(CJK.map(([name, first]) => [name, run(first, 600)]));
  let row = 0;
  all.forEach(([name, chars], n) => {
    for (const size of [16, 32]) {
      const p = document.createElement("p");
      p.style.font = size + "px \\"" + name + "\\"";
      p.style.wordBreak = "break-all";
      p.textContent = chars;
      box.appendChild(p);
      c.font = size + "px \\"" + name + "\\"";
      for (let i = 0; i < chars.length; i += 80) {
        const y = 20 + (row++ % 40) * 39;
        c.fillText(chars.slice(i, i + 40), 0, y);
        c.strokeText(chars.slice(i + 40, i + 80), 0, y);
      }
    }
    const t = document.createElementNS(svg.namespaceURI, "text");
    t.setAttribute("x", "0");
    t.setAttribute("y", String(20 + n * 39));
    t.setAttribute("font-family", name);
    t.setAttribute("font-size", "32");
    t.textContent = chars.slice(0, 40);
    svg.appendChild(t);
  });
  box.prepend(canvas, svg);
  c.getImageData(0, 0, 1, 1);
  return all.map(([name]) => name).filter(present);
}

addEventListener("load", async () => {
  await frames();
  await tell({phase: "idle", inner: [innerWidth, innerHeight], dpr: devicePixelRatio, visibility: document.visibilityState});
  await fetch("/go");
  const found = await write();
  await note("written");
  await document.fonts.ready;
  await note("fonts ready");
  await frames();
  await tell({phase: "text", present: found, visibility: document.visibilityState});
});
</script>"""


# What the second phase of a --page of web fonts does instead of writing the system's families.
WEBFONTS_WRITE = """const NAMES = __NAMES__;
async function write() {
  const canvas = document.createElement("canvas");
  canvas.width = 1280;
  canvas.height = 1600;
  const c = canvas.getContext("2d");
  const loaded = [];
  for (let i = 0; i < NAMES.length; i++) {
    const face = new FontFace("w" + i, "url(/f/" + i + ")");
    try { await face.load(); } catch (error) { continue; }
    document.fonts.add(face);
    c.font = "32px w" + i;
    c.fillText("Hamburgefonstiv 0123456789 AaBbCc", 0, 20 + (loaded.length % 40) * 39);
    loaded.push(NAMES[i]);
  }
  document.getElementById("text").prepend(canvas);
  c.getImageData(0, 0, 1, 1);
  return loaded;
}

"""
SYMBOL_FONTS = ("wingding", "webding", "symbol", "marlett", "holomdl", "segmdl", "segoeicons", "segfluenticons")
SHOWN = PAGE
FILES: list = []


def webfont_files(page: str) -> list:
    folder = Path(os.environ["SystemRoot"]) / "Fonts"
    files = sorted((f for f in folder.glob("*.ttf") if not f.name.lower().startswith(SYMBOL_FONTS)), key=lambda f: (f.stat().st_size, f.name))
    if page == "webfonts-large":
        return files[-32:]
    small = [f for f in files if f.stat().st_size <= MB]
    return small[:: max(1, len(small) // 40)][:40]


def webfonts_page(names: list) -> str:
    head = PAGE[: PAGE.index("function present(name)")]
    return head + WEBFONTS_WRITE.replace("__NAMES__", json.dumps(names)) + PAGE[PAGE.index('addEventListener("load"'):]


class Served:
    """The page on 127.0.0.1; it says when each phase is on the screen, and waits on /go to start the second one."""

    def __init__(self):
        self.said: dict = {}
        self.ready = {"idle": threading.Event(), "text": threading.Event()}
        self.go = threading.Event()
        served = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, status: int, body: bytes = b"", kind: str = "text/html; charset=utf-8"):
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", kind)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:  # the browser went while the answer was on its way
                    pass

            def do_GET(self):
                if self.path == "/":
                    self.answer(200, SHOWN.encode("utf-8"))
                elif self.path.startswith("/f/"):
                    self.answer(200, FILES[int(self.path[3:])].read_bytes(), "font/ttf")
                elif self.path == "/go":
                    self.answer(200 if served.go.wait(PHASE_SECONDS) else 504)
                else:
                    self.answer(404)

            def do_POST(self):
                said = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                served.said[said["phase"]] = said
                for phase, event in served.ready.items():
                    if said["phase"] in (phase, "error"):
                        event.set()
                self.answer(204)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/" % self.server.server_address[1]

    def wait(self, phase: str) -> dict:
        if not self.ready[phase].wait(PHASE_SECONDS):
            steps = ", ".join("%s (%s)" % (step, said.get("visibility")) for step, said in self.said.items())
            raise RuntimeError("the page did not reach the phase %s in %d s; it said: %s" % (phase, PHASE_SECONDS, steps))
        if "error" in self.said:
            raise RuntimeError("the page failed: %s" % self.said["error"]["error"])
        return self.said[phase]

    def close(self):
        self.go.set()
        self.server.shutdown()
        self.server.server_close()


def browsers(folder: Path) -> list:
    """The live firefox.exe processes of the browser in this folder."""
    found = []
    for process in psutil.process_iter(["name", "exe"]):
        exe = process.info["exe"]
        if (process.info["name"] or "").lower() == "firefox.exe" and (exe is None or Path(exe).parent.resolve() == folder):
            found.append(process)
    return found


def read(folder: Path) -> list:
    out = []
    for process in browsers(folder):
        try:
            command, parent = process.cmdline(), process.ppid()
            try:
                memory = process.memory_full_info()
            except psutil.AccessDenied:
                memory = process.memory_info()
            out.append({"pid": process.pid, "ppid": parent, "kind": command[-1] if "-contentproc" in command else "parent", "command": command,
                        "rss": memory.rss, "uss": getattr(memory, "uss", None), "private": getattr(memory, "private", None)})
        except psutil.NoSuchProcess:
            pass
    launchers = {p["ppid"] for p in out if p["kind"] == "parent"}
    for p in out:
        if p["kind"] == "parent" and p["pid"] in launchers:
            p["kind"] = "launcher"
    return out


def total(processes: list, key: str) -> int:
    return sum(p[key] or 0 for p in processes)


def settled(folder: Path) -> tuple:
    time.sleep(SETTLE_SECONDS)
    history, deadline = [], time.monotonic() + 60
    while True:
        snapshot = read(folder)
        history.append(total(snapshot, "uss") or total(snapshot, "rss"))
        still = len(history) >= 3 and max(history[-3:]) - min(history[-3:]) <= 0.01 * max(history[-3:])
        if still or time.monotonic() > deadline:
            return snapshot, still
        time.sleep(2)


def summary(processes: list) -> dict:
    kinds: dict = {}
    for p in processes:
        kind = kinds.setdefault(p["kind"], {"count": 0, "rss": 0, "uss": 0, "private": 0, "unread_uss": 0})
        kind["count"] += 1
        kind["unread_uss"] += p["uss"] is None
        for key in ("rss", "uss", "private"):
            kind[key] += p[key] or 0
    return {"kinds": kinds, **{key: total(processes, key) for key in ("rss", "uss", "private")}}


def mapped_fonts(pid: int) -> list:
    try:
        maps = psutil.Process(pid).memory_maps()
    except (psutil.AccessDenied, psutil.NoSuchProcess, OSError) as error:
        return ["unread: %s" % type(error).__name__]
    return sorted({Path(m.path).name.lower() for m in maps if Path(m.path).suffix.lower() in (".ttf", ".ttc", ".otf")})


def pref_of(processes: list) -> str:
    """What the profile the browser runs on says of the libraries' pref."""
    for p in processes:
        if p["kind"] == "parent" and "-profile" in p["command"]:
            profile = Path(p["command"][p["command"].index("-profile") + 1])
            for name in ("user.js", "prefs.js"):
                file = profile / name
                if file.is_file():
                    for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
                        if PREF in line:
                            return line.split(",", 1)[1].strip(" );")
            return "not in the profile"
    return "no profile on the command line"


def measure(folder: Path, served: Served) -> dict:
    served.wait("idle")
    idle, idle_still = settled(folder)
    served.go.set()
    said = served.wait("text")
    text, text_still = settled(folder)
    before = {p["pid"]: p for p in idle}
    tabs = [p for p in text if p["kind"] == "tab"]
    grew = lambda p: (p["uss"] or p["rss"]) - ((before[p["pid"]]["uss"] or before[p["pid"]]["rss"]) if p["pid"] in before else 0)
    page = max((p for p in tabs if p["pid"] in before), key=grew, default=None)
    out = {"idle": summary(idle), "text": summary(text), "still": [idle_still, text_still], "present": said["present"],
           "window": served.said["idle"]["inner"], "dpr": served.said["idle"]["dpr"], "pref": pref_of(text)}
    if page:
        out["page_process"] = {"idle": {k: before[page["pid"]][k] for k in ("rss", "uss", "private")},
                               "text": {k: page[k] for k in ("rss", "uss", "private")}, "fonts_mapped": mapped_fonts(page["pid"])}
    return out


def ours(binary: Path, libraries: bool) -> dict:
    from invisible_playwright import InvisiblePlaywright

    options = dict(seed=0, headless=False, locale="en-US", timezone="America/New_York", pin={"screen.dpr": 1.0}, show_cursor=False,
                   binary_path=str(binary))
    if not libraries:
        options["extra_prefs"] = {PREF: False}
    served = Served()
    try:
        with InvisiblePlaywright(**options) as browser:
            browser.new_page().goto(served.url, wait_until="commit")
            return measure(binary.parent, served)
    finally:
        served.close()


def maximized_and_quit(browser, port: int) -> None:
    """Ends the first launch with its window maximized, so that the second one opens the window ours has: the memory of a window grows with its size.

    From the second run of a build on, its window is drawn before the profile is read (PreXULSkeletonUI, from values the registry keeps for this
    firefox.exe) and is maximized already: MaximizeWindow then changes nothing, no size mode is written to the profile, and the launch without Marionette
    opens the window of a new profile. The window is given a size first, so that maximizing it is a change.
    """
    client = capture.marionette.Marionette(port, timeout=capture.PAGE_SECONDS)
    try:
        client.command("WebDriver:NewSession", {})
        client.command("WebDriver:SetWindowRect", {"width": 1000, "height": 700})
        client.command("WebDriver:MaximizeWindow", {})
        try:
            client.command("Marionette:Quit", {"flags": ["eAttemptQuit"]})
        except OSError:  # the connection closed before the answer: the browser is going
            pass
    finally:
        client.close()
    browser.wait(60)


def retail(folder: Path) -> dict:
    firefox = folder / "firefox.exe"
    # Occlusion tracking off: a window the runner's desktop covers stops drawing, and there would be no text to weigh.
    prefs = {**capture.PREFS, **capture.BRANCHES["product"], "layout.css.devPixelsPerPx": "1.0",
             "widget.windows.window_occlusion_tracking.enabled": False}
    port = capture.free_port()
    first = Served()
    browser, profile = capture.start(firefox, {**prefs, "marionette.port": port, "remote.prefs.recommended": False}, ["-marionette", first.url])
    try:
        first.wait("idle")
        maximized_and_quit(browser, port)
    except BaseException:
        capture.stop(browser, profile)
        raise
    finally:
        first.close()
    served = Served()
    browser, _ = capture.start(firefox, prefs, [served.url], profile=profile)
    try:
        return measure(folder, served)
    finally:
        capture.stop(browser, profile)
        served.close()


def gone(folder: Path) -> None:
    left = browsers(folder)
    _, alive = psutil.wait_procs(left, timeout=30)
    if alive:
        raise RuntimeError("%d processes of the browser are still alive after it was closed" % len(alive))


def machine(exe: Path) -> str:
    data = exe.read_bytes()[:4096]
    at = struct.unpack_from("<I", data, 0x3C)[0]
    code = struct.unpack_from("<H", data, at + 4)[0]
    return {0x8664: "x64", 0xAA64: "arm64", 0x14C: "x86"}.get(code, hex(code))


def table(results: dict) -> str:
    def median(who: str, pick) -> float:
        values = [pick(r) for r in results[who] if "error" not in r]
        return statistics.median(values) / MB if values else float("nan")

    rows = []
    for scope, at in (("page process", lambda r, phase: r["page_process"][phase]), ("all processes", lambda r, phase: r[phase])):
        for key, label in (("uss", "private working set"), ("rss", "working set"), ("private", "private bytes")):
            rows.append("%s, %s (MB)" % (scope, label))
            rows.append("  %-16s %10s %10s %10s" % ("", "idle", "text", "text-idle"))
            for who in results:
                idle, text = (median(who, lambda r: at(r, phase)[key] or 0) for phase in ("idle", "text"))
                rows.append("  %-16s %10.1f %10.1f %10.1f" % (who, idle, text, median(who, lambda r: (at(r, "text")[key] or 0) - (at(r, "idle")[key] or 0))))
    known = sorted({name for runs in results.values() for one in runs if "error" not in one for name in one["present"]})
    rows.append("window and families")
    for who, runs in results.items():
        read = [one for one in runs if "error" not in one]
        if read:
            absent = ", ".join(name for name in known if name not in read[0]["present"]) or "none"
            rows.append("  %-16s window %s, not drawn with its own family: %s" % (who, read[0]["window"], absent))
    return "\n".join(rows)


def windows(results: dict) -> set:
    return {tuple(one["window"]) for runs in results.values() for one in runs if "error" not in one}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("retail", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--page", default="text", choices=["text", "webfonts", "webfonts-large"])
    args = parser.parse_args()
    global SHOWN, FILES
    if args.page != "text":
        FILES = webfont_files(args.page)
        SHOWN = webfonts_page([f.name for f in FILES])
    retail_folder, binary = args.retail.resolve(), args.binary.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    meta = {"host": capture.host(), "retail": {**capture.application(retail_folder), "machine": machine(retail_folder / "firefox.exe")},
            "ours": {**capture.application(binary.parent), "machine": machine(binary)}, "page": args.page,
            "web_fonts": len(FILES), "web_font_bytes": sum(f.stat().st_size for f in FILES)}
    readers = {"ours-libraries": lambda: ours(binary, True), "ours-without": lambda: ours(binary, False), "retail": lambda: retail(retail_folder)}
    results: dict = {who: [] for who in readers}
    failed = []
    for n in range(1, args.runs + 1):
        for who, reader in readers.items():
            print("%s, run %d" % (who, n), flush=True)
            folder = retail_folder if who == "retail" else binary.parent
            try:
                one = reader()
                gone(folder)
                if "page_process" not in one:
                    raise RuntimeError("no content process was there in both phases")
                print("  window %s, dpr %s, pref %s, still %s, %d families, %d font files mapped by the page process" % (
                    one["window"], one["dpr"], one["pref"], one["still"], len(one["present"]), len(one["page_process"]["fonts_mapped"])), flush=True)
            except Exception as error:  # one reading that fails does not take the others with it
                one = {"error": "%s: %s" % (type(error).__name__, error)}
                print("  " + one["error"][:300], flush=True)
                failed.append("%s run %d" % (who, n))
                for process in browsers(folder):
                    process.kill()
            results[who].append(one)
            (args.out / "memory.json").write_text(json.dumps({"meta": meta, "results": results}, indent=1), encoding="utf-8")
    text = "retail %s %s, ours %s %s\n%s" % (meta["retail"]["version"], meta["retail"]["machine"], meta["ours"]["version"], meta["ours"]["machine"],
                                           table(results))
    if FILES:
        text += "\nweb fonts served: %d, %.1f MB" % (meta["web_fonts"], meta["web_font_bytes"] / MB)
    print(text, flush=True)
    (args.out / "memory.txt").write_text(text, encoding="utf-8")
    if failed:
        raise SystemExit("no reading from: %s" % ", ".join(failed))
    if len(windows(results)) > 1:
        raise SystemExit("the readers are not compared at the same window size: %s" % sorted(windows(results)))


if __name__ == "__main__":
    main()
