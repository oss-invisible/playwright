"""Reads the matrix of matrix.py in a browser and keeps what the page posted, with the environment it was read in.

    python scripts/text_matrix/capture.py retail <folder of firefox.exe> <out-dir> [--scales 1.0,1.25,1.5] [--launches 1] [--branches product]
    python scripts/text_matrix/capture.py ours <out-dir> --binary <browser> [--scales 1.0,1.25,1.5] [--seeds 0,7]

``retail`` starts the official build twice on a new profile (the scale is ``layout.css.devPixelsPerPx``), on a page of this script on 127.0.0.1. The first launch
of a profile draws some text differently from every later one, so the reading kept is that of the second launch, which has no automation protocol; what the
first launch posted goes to the ``first-launch`` sub-folder under the label ``first-<label>`` (that launch has Marionette, to be quit cleanly). ``ours`` starts the product through the wrapper, with ``screen.dpr`` pinned to the scale. One file per launch and scale:
``<label>.json.gz``; ``meta-<label>.json`` says what ran (versions, sha256 of the libraries and of the font files). With ``--branches`` other than
``product`` each branch of BRANCHES writes into its own sub-folder, and after the page has posted a second launch reads, over Marionette, what about:support
says of its graphics (``about_support`` in the meta).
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
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import marionette  # noqa: E402
import matrix  # noqa: E402
import rendering  # noqa: E402

HERE = Path(__file__).resolve().parent
WAIT_SECONDS = 180
#: for a page that sends beats: how long for the browser to ask for it, and how long from one beat to the next
PAGE_SECONDS = 90
BEAT_SECONDS = 30
PREFS = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "app.update.disabledForTesting": True,
}
BRANCHES = {
    # Software WebRender and canvas in the content process: what the product declares, and what a runner without a GPU does.
    "product": {"gfx.webrender.software": True, "gfx.canvas.accelerated": False, "layers.gpu-process.enabled": False},
    # The build's own defaults on this machine.
    "asis": {},
    # The product's two prefs one at a time: which of them changes the bytes on a runner without a GPU.
    "swr": {"gfx.webrender.software": True},
    "nogpu": {"layers.gpu-process.enabled": False},
    "off": {"gfx.canvas.accelerated": False},
    # Accelerated canvas 2D needs hardware WebRender and the GPU process: all forced past the blocklist.
    "on": {"gfx.canvas.accelerated": True, "gfx.canvas.accelerated.force-enabled": True, "gfx.webrender.all": True, "gfx.webrender.software": False,
           "layers.acceleration.force-enabled": True, "layers.gpu-process.enabled": True, "layers.gpu-process.force-enabled": True,
           "webgl.force-enabled": True},
}
READ_PREFS = ["gfx.canvas.accelerated", "gfx.canvas.accelerated.force-enabled", "gfx.canvas.accelerated.min-size", "gfx.webrender.software",
              "gfx.webrender.all", "layers.gpu-process.enabled", "layout.css.devPixelsPerPx", "gfx.font_rendering.cleartype_params.gamma",
              "gfx.font_rendering.cleartype_params.enhanced_contrast", "gfx.font_rendering.cleartype_params.cleartype_level",
              "gfx.font_rendering.cleartype_params.pixel_structure", "gfx.font_rendering.cleartype_params.rendering_mode"]
ABOUT_SUPPORT = """
const resolve = arguments[arguments.length - 1];
const names = %s;
const read = name => {
  switch (Services.prefs.getPrefType(name)) {
    case 32: return Services.prefs.getStringPref(name);
    case 64: return Services.prefs.getIntPref(name);
    case 128: return Services.prefs.getBoolPref(name);
    default: return null;
  }
};
const { Troubleshoot } = ChromeUtils.importESModule("resource://gre/modules/Troubleshoot.sys.mjs");
Troubleshoot.snapshot().then(
  snapshot => resolve({graphics: snapshot.graphics, prefs: Object.fromEntries(names.map(name => [name, read(name)]))}),
  error => resolve({error: String(error)}));
""" % json.dumps(READ_PREFS)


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
        self.requested = False
        self.beats: list = []
        self.born = self.last = time.monotonic()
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
                served.requested, served.last = True, time.monotonic()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                served.last = time.monotonic()
                data = self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(204)
                self.end_headers()
                if self.path == "/log":
                    served.beats.append("%.0fs %s" % (served.last - served.born, data.decode("utf-8", "replace")))
                    print("  page: %s" % served.beats[-1], flush=True)
                    return
                served.posted.append(data)
                served.done.set()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/" % self.server.server_address[1]

    def wait(self, first: float, between: float, alive=lambda: True, deadline: float = float("inf")) -> str:
        """Waits for the reading for as long as the page makes progress: ``first`` seconds for the page to be asked for, then ``between`` seconds
        from one beat to the next. "" when the page posted its reading, else why not and where it had got to."""
        began = time.monotonic()
        while not self.done.wait(0.5):
            now = time.monotonic()
            if not alive():
                why = "the browser exited"
            elif now > deadline:
                why = "the time cap of the whole run was reached"
            elif self.requested and now - self.last > between:
                why = "no beat for %d s" % between
            elif not self.requested and now - began > first:
                why = "the browser did not ask for the page in %d s" % first
            else:
                continue
            where = self.beats[-1] if self.beats else "the page was served, no beat" if self.requested else "the page was never served"
            errors = [beat for beat in self.beats if beat.split(" ", 1)[1].startswith("error:")]
            return "%s; got to: %s%s" % (why, where, "; page errors: %s" % errors[:3] if errors else "")
        return ""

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
        out["rendering"] = rendering.read()
    return out


def keep(out: Path, label: str, read: dict, meta: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with gzip.open(out / (label + ".json.gz"), "wt", encoding="utf-8") as f:
        json.dump(read, f)
    (out / ("meta-%s.json" % label)).write_text(json.dumps(meta, indent=1, sort_keys=True), encoding="utf-8")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start(firefox: Path, prefs: dict, arguments: list, env: dict = None, profile: str = "") -> tuple:
    """The official build on this profile, or on a new one, with these prefs; returns the process and the profile folder."""
    profile = profile or tempfile.mkdtemp(prefix="text-matrix-")
    Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()), encoding="utf-8")
    return subprocess.Popen([str(firefox), "-no-remote", "-wait-for-browser", "-profile", profile] + arguments, env={**os.environ, **(env or {})}), profile


def stop(browser, profile: str) -> None:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
    browser.wait(30)
    shutil.rmtree(profile, ignore_errors=True)


def quit_browser(browser, port: int) -> None:
    """Ends the browser the way a user's ends (the windows are closed, the profile is written and unlocked), so that the next launch of its profile is
    an ordinary second launch and restores nothing."""
    client = marionette.Marionette(port, timeout=PAGE_SECONDS)
    try:
        client.command("WebDriver:NewSession", {})
        try:
            client.command("Marionette:Quit", {"flags": ["eAttemptQuit"]})
        except OSError:  # the connection closed before the answer: the browser is going
            pass
    finally:
        client.close()
    browser.wait(60)


def first_launch(firefox: Path, prefs: dict, body: bytes, out: Path, label: str, meta: dict) -> tuple:
    """The first launch of a new profile: what it posts is kept under `label` in `out`, and the browser is quit cleanly. Returns the profile and "",
    or "" and why there is nothing to read on (the profile is then removed)."""
    port = free_port()
    served = Served(body)
    browser, profile = start(firefox, {**prefs, "marionette.port": port, "remote.prefs.recommended": False}, ["-marionette", served.url + "?retail=1"])
    why = "the first launch was not finished"
    try:
        why = served.wait(PAGE_SECONDS, BEAT_SECONDS, alive=lambda: browser.poll() is None)
        if not why:
            quit_browser(browser, port)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        why = "the first launch did not quit: %s: %s" % (type(error).__name__, error)
    finally:
        served.close()
        if why:
            stop(browser, profile)
    if why:
        return "", why
    keep(out, label, served.result(), meta)
    return profile, ""


def about_support(firefox: Path, prefs: dict) -> dict:
    """A second launch on the same prefs, with Marionette: what about:support says of its graphics. The launch that reads has no Marionette."""
    port = free_port()
    browser, profile = start(firefox, {**prefs, "marionette.port": port, "remote.prefs.recommended": False}, ["-marionette", "-remote-allow-system-access"], {"MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1"})
    try:
        client = marionette.Marionette(port)
        try:
            return client.chrome(ABOUT_SUPPORT)
        finally:
            client.close()
    except (OSError, RuntimeError, ValueError) as error:
        return {"error": "%s: %s" % (type(error).__name__, error)}
    finally:
        stop(browser, profile)


def retail(folder: Path, out: Path, scales: list, launches: int, branches: list) -> None:
    firefox = folder / "firefox.exe"
    base = {"browser": "retail", "application": application(folder), "libraries": libraries(folder), "host": host(),
            "fonts": fonts_of(Path(os.environ["SystemRoot"]) / "Fonts")}
    body = page()
    asked = branches != ["product"]
    silent = []
    for branch, launch, scale in ((b, n, s) for b in branches for n in range(1, launches + 1) for s in scales):
        label = "retail-s%s-l%d" % (scale, launch)
        print("%s %s" % (branch, label), flush=True)
        prefs = {**PREFS, **BRANCHES[branch], "layout.css.devPixelsPerPx": scale}
        meta = {**base, "scale": scale, "launch": launch, "branch": branch}
        kept = out / branch if asked else out
        profile, why = first_launch(firefox, prefs, body, kept / "first-launch", "first-" + label, {**meta, "first_launch": True})
        if not why:
            served = Served(body)
            browser, _ = start(firefox, prefs, [served.url + "?retail=1"], profile=profile)
            try:
                why = served.wait(PAGE_SECONDS, BEAT_SECONDS, alive=lambda: browser.poll() is None)
            finally:
                stop(browser, profile)
                served.close()
        if why:
            print("  %s %s: %s" % (branch, label, why), flush=True)
            silent.append("%s %s" % (branch, label))
            continue
        if asked:
            state = about_support(firefox, prefs)
            meta["about_support"] = state
            graphics = state.get("graphics", {})
            features = {f.get("name"): f.get("status") for f in graphics.get("featureLog", {}).get("features", [])}
            print("  adapter %s; accelerated canvas %s; webrender %s; %s" % (graphics.get("adapterDescription"), features.get("ACCELERATED_CANVAS2D"),
                                                                            features.get("WEBRENDER"), state.get("error", "")), flush=True)
        keep(kept, label, served.result(), meta)
    if silent:
        raise SystemExit("no reading from: %s" % ", ".join(silent))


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
    parser.add_argument("--branches", default="product")
    parser.add_argument("--seeds", default="0")
    args = parser.parse_args()
    scales = args.scales.split(",")
    if args.who == "retail":
        folder, out = map(Path, args.paths)
        retail(folder, out, scales, args.launches, args.branches.split(","))
    else:
        (out,) = map(Path, args.paths)
        ours(Path(args.binary), out, scales, [int(s) for s in args.seeds.split(",")])


if __name__ == "__main__":
    main()
