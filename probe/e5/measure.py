"""A probe, never merged. Reads `c2d.measure` and `dom.span_boxes` of tests/page_bytes_probe.js VALUE BY VALUE (the e2e keeps only a hash of
them), in the official Firefox and in the build under test.

    python probe/e5/measure.py retail <folder of firefox.exe> <out-dir> --probe <page_bytes_probe.js>
    python probe/e5/measure.py ours <out-dir> --probe <page_bytes_probe.js> --binary <browser>
    python probe/e5/measure.py fonts <out-dir> <label>=<folder> ...

The page is the probe itself, unchanged but for one line in `put` that also returns the two values whole. A row of the output holds the index of
the font and of the text in FONTS and TEXTS of the probe, then numbers. The hashes the probe itself computes are kept, so that the reading can be
checked against the reference files."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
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


def serve(page: str, got: list, done: threading.Event) -> ThreadingHTTPServer:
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
            done.set()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def retail(folder: str, out: str, probe: str) -> None:
    page = PAGE.replace("<body></body>", '<body><script>window.addEventListener("load", async () => {\nconst r = await (\n%s\n);\n'
                        'await fetch("/r", {method: "POST", body: JSON.stringify(r)});\n});</script></body>' % expression(probe))
    for launch in range(1, LAUNCHES + 1):
        got: list = []
        done = threading.Event()
        server = serve(page, got, done)
        profile = tempfile.mkdtemp(prefix="e5-")
        Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in PREFS.items()),
                                            encoding="utf-8")
        browser = subprocess.Popen([str(Path(folder, "firefox.exe")), "-no-remote", "-wait-for-browser", "-profile", profile,
                                    "http://127.0.0.1:%d/" % server.server_address[1]])
        try:
            if not done.wait(180):
                raise SystemExit("retail did not post its reading")
        finally:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
            browser.wait(30)
            shutil.rmtree(profile, ignore_errors=True)
            server.shutdown()
        keep(out, "retail-%d.json" % launch, reading(got[0]))


def ours(out: str, probe: str, binary: str) -> None:
    from invisible_playwright import InvisiblePlaywright

    server = serve(PAGE, [], threading.Event())
    text = expression(probe)
    for launch in range(1, LAUNCHES + 1):
        with InvisiblePlaywright(binary_path=binary, seed=42, headless=True, locale="en-US", timezone="Europe/Rome", pin=PERSONA) as browser:
            page = browser.new_page()
            page.goto("http://127.0.0.1:%d/" % server.server_address[1], wait_until="load", timeout=60000)
            result = page.evaluate(text)
        keep(out, "ours-%d.json" % launch, reading(result))
    server.shutdown()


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
    parser.add_argument("side", choices=("retail", "ours", "fonts"))
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--probe")
    parser.add_argument("--binary")
    args = parser.parse_args()
    if args.side == "retail":
        retail(args.paths[0], args.paths[1], args.probe)
    elif args.side == "ours":
        ours(args.paths[0], args.probe, args.binary)
    else:
        fonts(args.paths[0], args.paths[1:])


if __name__ == "__main__":
    main()
