"""A probe, never merged. Reads `c2d.measure` and `dom.span_boxes` of tests/page_bytes_probe.js VALUE BY VALUE (the e2e keeps only a hash of
them), in the official Firefox and in the build under test.

    python probe/e5/measure.py retail <folder of firefox.exe> <out-dir> --probe <page_bytes_probe.js> --wrapper-tests <dir>
    python probe/e5/measure.py ours <out-dir> --probe <page_bytes_probe.js> --binary <browser> --wrapper-tests <dir>
    python probe/e5/measure.py fonts <out-dir> <label>=<folder> ...
    python probe/e5/measure.py tables <out-dir> <label>=<folder> ... --probe <page_bytes_probe.js>

`retail` reads three things: the values of a first reading, the values read again in the same page ten seconds later, and the values with the
font fallback made synchronous (the preference the old reference was read with). Both sides then report, through Marionette and InspectorUtils,
the face the fallback chose for every character of every row. `tables` reports, for every font file of a folder, the advances in font units of
the characters of the texts.

The page is the probe itself, unchanged but for one line in `put` that also returns the two values whole. A row of the output holds the index of
the font and of the text in FONTS and TEXTS of the probe, then numbers. The hashes the probe itself computes are kept, so that the reading can be
checked against the reference files."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

KEYS = ("c2d.measure", "dom.span_boxes")
ANCHOR = "function put(k, v, w) {\n"
RAW = '    if (k === "c2d.measure" || k === "dom.span_boxes") out["raw." + k] = v;\n'
PAGE = "<!doctype html><meta charset=utf-8><title>probe</title><body></body>"
#: the persona the reference of the e2e is taken on (tests/test_software_compositing_is_declared_e2e.py)
PERSONA = {
    "gpu.vendor": "Google Inc. (Intel)",
    "gpu.renderer": "ANGLE (Intel, Intel(R) HD Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)",
    "gpu.device": "icl_2145",
    "hardware.concurrency": 8,
    "webgl.render_noise_seed": 19,
}
PREFS = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "app.update.disabledForTesting": True,
}
LAUNCHES = 2
MARIONETTE_ARGS = ["-marionette", "-remote-allow-system-access"]
SETTLE_MS = 10000
FACES = """
const [FONTS, TEXTS] = arguments;
const IU = typeof InspectorUtils !== "undefined" ? InspectorUtils : window.InspectorUtils;
const box = document.createElement("div");
box.style.cssText = "position:absolute;left:0;top:0;white-space:nowrap";
document.body.appendChild(box);
const g = document.createElement("canvas").getContext("2d");
const out = [];
FONTS.forEach((f, fi) => TEXTS.forEach((t, ti) => {
  const s = document.createElement("span");
  s.style.font = f;
  s.textContent = t;
  box.appendChild(s);
  const width = s.getBoundingClientRect().width;
  g.font = f;
  const whole = g.measureText(t).width;
  const chars = [];
  let off = 0;
  for (const ch of t) {
    const r = document.createRange();
    r.setStart(s.firstChild, off);
    off += ch.length;
    r.setEnd(s.firstChild, off);
    chars.push([ch.codePointAt(0), Array.from(IU.getUsedFontFaces(r), x => x.name), g.measureText(ch).width]);
  }
  out.push([fi, ti, width, whole, chars]);
  box.removeChild(s);
}));
box.remove();
return out;
"""


def constant(probe: str, name: str) -> list:
    found = re.search(r"const %s = (\[.*?\]);" % name, Path(probe).read_text(encoding="utf-8"), re.S)
    return json.loads(found.group(1))


def session(profile, tests: str):
    sys.path.insert(0, str(Path(tests).resolve()))
    from webfont_probe import _Marionette, marionette_active_port

    marionette = _Marionette(marionette_active_port(Path(profile) if profile else None))
    marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
    return marionette


def faces(marionette, probe: str) -> list:
    got = marionette.call("WebDriver:ExecuteScript", {"script": FACES, "args": [constant(probe, "FONTS"), constant(probe, "TEXTS")],
                                                     "sandbox": "system"})
    return got["value"]


def expression(probe: str) -> str:
    text = Path(probe).read_text(encoding="utf-8").replace("\r\n", "\n")
    if text.count(ANCHOR) != 1 or "</script" in text:
        raise SystemExit("the probe page is not the one this script was written for")
    return text.replace(ANCHOR, ANCHOR + RAW)


def reading(result: dict) -> dict:
    out = {}
    for key in KEYS:
        rows = result["raw." + key]
        fonts = list(dict.fromkeys(row[0] for row in rows))
        texts = list(dict.fromkeys(row[1] for row in rows))
        out[key] = {"hash": {k: v for k, v in result[key].items() if k in ("h", "n")}, "fonts": fonts,
                    "rows": [[fonts.index(r[0]), texts.index(r[1])] + r[2:] for r in rows]}
        print("%s: %d rows, %s" % (key, len(rows), out[key]["hash"]), flush=True)
    return out


def keep(out: str, name: str, value) -> None:
    Path(out).mkdir(parents=True, exist_ok=True)
    Path(out, name).write_text(json.dumps(value, indent=1), encoding="utf-8")


def serve(page: str, got: list, done: threading.Event, wanted: int = 1) -> ThreadingHTTPServer:
    body = page.encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()
            if len(got) >= wanted:
                done.set()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def retail(folder: str, out: str, probe: str, tests: str) -> None:
    script = ('<body><script>window.addEventListener("load", async () => {\nconst read = async () => await (\n%s\n);\n'
              'const send = async (r) => await fetch("/r", {method: "POST", body: JSON.stringify(r)});\n'
              'await send(await read());\nawait new Promise((done) => setTimeout(done, %d));\nawait send(await read());\n});</script></body>'
              % (expression(probe), SETTLE_MS))
    page = PAGE.replace("<body></body>", script)
    arms = [("default", {}, launch) for launch in range(1, LAUNCHES + 1)]
    arms += [("sync", {"gfx.font_rendering.fallback.async": False}, launch) for launch in range(1, LAUNCHES + 1)]
    for arm, extra, launch in arms:
        got: list = []
        done = threading.Event()
        server = serve(page, got, done, wanted=2)
        profile = tempfile.mkdtemp(prefix="e5-")
        prefs = dict(PREFS, **extra, **{"marionette.port": 0})
        Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()),
                                            encoding="utf-8")
        browser = subprocess.Popen([str(Path(folder, "firefox.exe")), *MARIONETTE_ARGS, "-no-remote", "-wait-for-browser", "-profile",
                                    profile, "about:blank"],
                                   env=dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1"))
        try:
            marionette = session(profile, tests)
            marionette.call("WebDriver:Navigate", {"url": "http://127.0.0.1:%d/" % server.server_address[1]})
            if not done.wait(180):
                raise SystemExit("retail did not post its readings (%d of 2)" % len(got))
            print("retail %s, launch %d" % (arm, launch), flush=True)
            keep(out, "retail-%s-first-%d.json" % (arm, launch), reading(got[0]))
            keep(out, "retail-%s-settled-%d.json" % (arm, launch), reading(got[1]))
            keep(out, "retail-%s-faces-%d.json" % (arm, launch), faces(marionette, probe))
            marionette.close()
        finally:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
            browser.wait(30)
            shutil.rmtree(profile, ignore_errors=True)
            server.shutdown()


def ours(out: str, probe: str, binary: str, tests: str) -> None:
    from invisible_playwright import InvisiblePlaywright

    server = serve(PAGE, [], threading.Event())
    text = expression(probe)
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    for launch in range(1, LAUNCHES + 1):
        with InvisiblePlaywright(binary_path=binary, seed=42, headless=True, locale="en-US", timezone="Europe/Rome", pin=PERSONA,
                                 humanize=False, extra_args=["-marionette", "-remote-allow-system-access"],
                                 extra_prefs={"marionette.port": 0}) as browser:
            page = browser.new_page()
            page.goto("http://127.0.0.1:%d/" % server.server_address[1], wait_until="load", timeout=60000)
            result = page.evaluate(text)
            keep(out, "ours-%d.json" % launch, reading(result))
            page.wait_for_timeout(SETTLE_MS)
            keep(out, "ours-settled-%d.json" % launch, reading(page.evaluate(text)))
            marionette = session(None, tests)
            keep(out, "ours-faces-%d.json" % launch, faces(marionette, probe))
            marionette.close()
    server.shutdown()


def tables(out: str, folders: list, probe: str) -> None:
    from fontTools.ttLib import TTFont

    wanted = sorted({ord(c) for text in constant(probe, "TEXTS") for c in text})
    listing = {}
    for item in folders:
        label, folder = item.split("=", 1)
        rows = []
        for path in sorted(Path(folder).rglob("*")):
            if path.suffix.lower() not in (".ttf", ".ttc", ".otf") or not path.is_file():
                continue
            data = path.read_bytes()
            count = int.from_bytes(data[8:12], "big") if data[:4] == b"ttcf" else 1
            for index in range(count):
                font = TTFont(str(path), fontNumber=index, lazy=True)
                cmap = font.getBestCmap() or {}
                metrics = font["hmtx"]
                rows.append({"file": path.name.lower(), "index": index, "sha256": hashlib.sha256(data).hexdigest()[:16],
                             "full": font["name"].getDebugName(4), "family": font["name"].getDebugName(1),
                             "version": font["name"].getDebugName(5), "upem": font["head"].unitsPerEm,
                             "advance": {str(cp): metrics[cmap[cp]][0] for cp in wanted if cp in cmap}})
                font.close()
        listing[label] = rows
        print("%s: %d faces" % (label, len(rows)), flush=True)
    keep(out, "tables.json", listing)


def fonts(out: str, folders: list) -> None:
    listing = {}
    for item in folders:
        label, folder = item.split("=", 1)
        listing[label] = {p.name.lower(): hashlib.sha256(p.read_bytes()).hexdigest()[:16]
                          for p in sorted(Path(folder).rglob("*")) if p.suffix.lower() in (".ttf", ".ttc", ".otf") and p.is_file()}
        print("%s: %d font files" % (label, len(listing[label])), flush=True)
    keep(out, "fonts.json", listing)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("side", choices=("retail", "ours", "fonts", "tables"))
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--probe")
    parser.add_argument("--binary")
    parser.add_argument("--wrapper-tests")
    args = parser.parse_args()
    if args.side == "retail":
        retail(args.paths[0], args.paths[1], args.probe, args.wrapper_tests)
    elif args.side == "ours":
        ours(args.paths[0], args.probe, args.binary, args.wrapper_tests)
    elif args.side == "tables":
        tables(args.paths[0], args.paths[1:], args.probe)
    else:
        fonts(args.paths[0], args.paths[1:])


if __name__ == "__main__":
    main()
