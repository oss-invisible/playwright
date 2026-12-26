"""Reads the matrix of matrix.py in a browser and keeps what the page posted, with the environment it was read in.

    python scripts/text_matrix/capture.py retail <folder of firefox.exe> <out-dir> [--scales 1.0,1.25,1.5] [--launches 1]
    python scripts/text_matrix/capture.py ours <out-dir> --binary <browser> [--scales 1.0,1.25,1.5] [--seeds 0,7]

``retail`` starts the official build on a new profile (the scale is ``layout.css.devPixelsPerPx``), on a page of this script on 127.0.0.1, with no automation
protocol. ``ours`` starts the product through the wrapper, with ``screen.dpr`` pinned to the scale. One file per launch and scale:
``<label>.json.gz``; ``meta-<label>.json`` says what ran (versions, sha256 of the libraries and of the font files).
"""
from __future__ import annotations

import argparse
import configparser
import datetime
import gzip
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import matrix  # noqa: E402

HERE = Path(__file__).resolve().parent
WAIT_SECONDS = 900
PREFS = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "app.update.disabledForTesting": True,
    # Software WebRender and canvas in the content process: what the product declares, and what a runner without a GPU does.
    "gfx.webrender.software": True,
    "gfx.canvas.accelerated": False,
    "layers.gpu-process.enabled": False,
}


def page() -> bytes:
    spec = json.dumps(matrix.drawings() + matrix.metrics_only(), ensure_ascii=False).replace("</", "<\\/")
    script = (HERE / "page.js").read_text(encoding="utf-8")
    return ('<!doctype html><meta charset="utf-8"><title>text matrix</title><body>'
            '<script type="application/json" id="spec">%s</script><script>%s</script>' % (spec, script)).encode("utf-8")


class Served:
    """The page on 127.0.0.1 and the one reading the page posts back."""

    def __init__(self, body: bytes):
        self.posted: list = []
        self.done = threading.Event()
        served = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path.split("?")[0] != "/":
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                data = self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(204)
                self.end_headers()
                if self.path == "/log":
                    print("  page: %s" % data.decode("utf-8", "replace"), flush=True)
                    return
                served.posted.append(data)
                served.done.set()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/" % self.server.server_address[1]

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def result(self) -> dict:
        read = json.loads(self.posted[0])
        if "error" in read:
            raise SystemExit("the page failed: %s" % read["error"])
        errors = {k: v["err"] for k, v in read["items"].items() if "err" in v}
        print("  read %d items, %d with an error" % (len(read["items"]), len(errors)), flush=True)
        for name, error in list(errors.items())[:10]:
            print("    %s: %s" % (name, error))
        return read


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fonts_of(folder: Path) -> dict:
    return {p.name.lower(): sha256(p) for p in sorted(folder.rglob("*")) if p.suffix.lower() in (".ttf", ".ttc", ".otf") and p.is_file()}


def application(folder: Path) -> dict:
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(folder / "application.ini", encoding="utf-8")
    return {"version": ini.get("App", "Version", fallback=None), "buildID": ini.get("App", "BuildID", fallback=None)}


def libraries(folder: Path) -> dict:
    names = ("firefox.exe", "xul.dll", "firefox", "libxul.so", "DWriteCore.dll", "mozglue.dll")
    return {n: sha256(folder / n) for n in names if (folder / n).is_file()}


def host() -> dict:
    out = {"platform": platform.platform(), "machine": platform.machine(), "read": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            out["windows"] = "%s.%s" % tuple(winreg.QueryValueEx(key, n)[0] for n in ("CurrentBuild", "UBR"))
        dll = Path(os.environ["SystemRoot"]) / "System32" / "dwrite.dll"
        out["dwrite"] = {"sha256": sha256(dll), "version": subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-Item '%s').VersionInfo.FileVersion" % dll], capture_output=True, text=True).stdout.strip()}
    return out


def keep(out: Path, label: str, read: dict, meta: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with gzip.open(out / (label + ".json.gz"), "wt", encoding="utf-8") as f:
        json.dump(read, f)
    (out / ("meta-%s.json" % label)).write_text(json.dumps(meta, indent=1, sort_keys=True), encoding="utf-8")


def retail(folder: Path, out: Path, scales: list, launches: int) -> None:
    firefox = folder / "firefox.exe"
    base = {"browser": "retail", "application": application(folder), "libraries": libraries(folder), "host": host(),
            "fonts": fonts_of(Path(os.environ["SystemRoot"]) / "Fonts")}
    body = page()
    for launch in range(1, launches + 1):
        for scale in scales:
            label = "retail-s%s-l%d" % (scale, launch)
            print(label, flush=True)
            served = Served(body)
            profile = tempfile.mkdtemp(prefix="text-matrix-")
            prefs = {**PREFS, "layout.css.devPixelsPerPx": scale}
            Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()), encoding="utf-8")
            browser = subprocess.Popen([str(firefox), "-no-remote", "-wait-for-browser", "-profile", profile, served.url + "?retail=1"])
            try:
                if not served.done.wait(WAIT_SECONDS):
                    raise SystemExit("%s: the page posted nothing in %ds" % (label, WAIT_SECONDS))
            finally:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
                browser.wait(30)
                served.close()
                shutil.rmtree(profile, ignore_errors=True)
            keep(out, label, served.result(), {**base, "scale": scale, "launch": launch})


def ours(binary: Path, out: Path, scales: list, seeds: list) -> None:
    from importlib.metadata import version

    from invisible_playwright import InvisiblePlaywright

    folder = binary.parent
    base = {"browser": "ours", "application": application(folder), "libraries": libraries(folder), "host": host(), "fonts": fonts_of(folder),
            "packages": {n: version(n) for n in ("invisible_playwright", "invisible_core", "playwright")}}
    body = page()
    for seed in seeds:
        for scale in scales:
            label = "ours-%s-s%s-seed%d" % ("windows" if sys.platform == "win32" else "linux", scale, seed)
            print(label, flush=True)
            served = Served(body)
            try:
                with InvisiblePlaywright(seed=seed, headless=True, locale="en-US", timezone="America/New_York", pin={"screen.dpr": float(scale)},
                                         show_cursor=False, binary_path=str(binary)) as browser:
                    tab = browser.new_page()
                    tab.goto(served.url)
                    for _ in range(WAIT_SECONDS * 5):
                        if served.done.is_set():
                            break
                        tab.wait_for_timeout(200)
                    else:
                        raise SystemExit("%s: the page posted nothing in %ds" % (label, WAIT_SECONDS))
            finally:
                served.close()
            keep(out, label, served.result(), {**base, "scale": scale, "seed": seed})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("who", choices=["retail", "ours"])
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--binary")
    parser.add_argument("--scales", default="1.0,1.25,1.5")
    parser.add_argument("--launches", type=int, default=1)
    parser.add_argument("--seeds", default="0")
    args = parser.parse_args()
    scales = args.scales.split(",")
    if args.who == "retail":
        folder, out = map(Path, args.paths)
        retail(folder, out, scales, args.launches)
    else:
        (out,) = map(Path, args.paths)
        ours(Path(args.binary), out, scales, [int(s) for s in args.seeds.split(",")])


if __name__ == "__main__":
    main()
