"""A probe, never merged. What the official Firefox answers to the FIRST measureText of a fresh profile for characters its own fonts do not
have, and what it answers ten seconds later.

    python probe/afl/measure.py <folder of firefox.exe> <out-dir> --wrapper-tests <dir>

The reading is the first script of the first page. Three arms, each launch on a new profile: `page` (every row in one script, in the order of
ROWS), `alone` (one row only, so no row before it can have started a load) and `sync` (every row, with gfx.font_rendering.fallback.async
false). After the settled reading of the last `page` launch the face of every row is read through Marionette and InspectorUtils."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ARABIC = "\u0645\u0631\u062d\u0628\u0627 \u0628\u0627\u0644\u0639\u0627\u0644\u0645"
LIGATURES = "\u00c0\u00c9\u00ce\u00d5\u00dc \u00df \ufb01 \ufb02 ffl"
ROWS = [
    ["khmer", "16px Arial", "\u1781\u17d2\u1798\u17c2\u179a"],
    ["lao", "16px Arial", "\u0e9e\u0eb2\u0eaa\u0eb2\u0ea5\u0eb2\u0ea7"],
    ["syriac", "16px Arial", "\u0723\u0718\u072a\u071d\u071d\u0710"],
    ["coptic", "16px Arial", "\u2c98\u2c89\u2ca7\u2ca2\u2c89\u2c99"],
    ["cjk-ext-g", "16px Arial", "\U00030000\U00030001"],
    ["e5-arabic", "italic 15px 'Segoe UI'", ARABIC],
    ["e5-yahei", "16px 'Microsoft YaHei'", LIGATURES],
    ["flag", "16px Arial", "\U0001F1EE\U0001F1F9"],
]
LAUNCHES = 5
SETTLE_MS = 10000
PREFS = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "app.update.disabledForTesting": True,
}
MARIONETTE_ARGS = ["-marionette", "-remote-allow-system-access"]
PAGE = """<!doctype html><meta charset=utf-8><title>probe</title><body><script>
const ROWS = %s;
const g = document.createElement("canvas").getContext("2d");
const read = () => ROWS.map(([name, font, text]) => { g.font = font; return [name, g.measureText(text).width]; });
const first = read();
setTimeout(() => fetch("/r", {method: "POST", body: JSON.stringify({first, settled: read()})}), %d);
</script></body>"""
FACES = """
const [ROWS] = arguments;
const IU = typeof InspectorUtils !== "undefined" ? InspectorUtils : window.InspectorUtils;
return ROWS.map(([name, font, text]) => {
  const s = document.createElement("span");
  s.style.font = font;
  s.style.whiteSpace = "nowrap";
  s.textContent = text;
  document.body.appendChild(s);
  const r = document.createRange();
  r.selectNodeContents(s.firstChild);
  const out = [name, Array.from(IU.getUsedFontFaces(r), x => x.name), s.getBoundingClientRect().width];
  s.remove();
  return out;
});
"""


def serve(body: bytes, got: list, done: threading.Event) -> ThreadingHTTPServer:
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


def launch(folder: str, tests: str, rows: list, prefs: dict, faces: bool) -> dict:
    got: list = []
    done = threading.Event()
    server = serve((PAGE % (json.dumps(rows), SETTLE_MS)).encode("utf-8"), got, done)
    profile = tempfile.mkdtemp(prefix="afl-")
    every = dict(PREFS, **prefs, **{"marionette.port": 0})
    Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in every.items()),
                                        encoding="utf-8")
    browser = subprocess.Popen([str(Path(folder, "firefox.exe")), *MARIONETTE_ARGS, "-no-remote", "-wait-for-browser", "-profile",
                                profile, "about:blank"], env=dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1"))
    try:
        sys.path.insert(0, str(Path(tests).resolve()))
        from webfont_probe import _Marionette, marionette_active_port

        marionette = _Marionette(marionette_active_port(Path(profile)))
        marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
        marionette.call("WebDriver:Navigate", {"url": "http://127.0.0.1:%d/" % server.server_address[1]})
        if not done.wait(120):
            raise SystemExit("the page did not post its reading")
        out = got[0]
        if faces:
            out["faces"] = marionette.call("WebDriver:ExecuteScript", {"script": FACES, "args": [rows], "sandbox": "system"})["value"]
        marionette.close()
        return out
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
        browser.wait(30)
        shutil.rmtree(profile, ignore_errors=True)
        server.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("out")
    parser.add_argument("--wrapper-tests", required=True)
    args = parser.parse_args()
    readings: dict = {}
    for n in range(1, LAUNCHES + 1):
        readings.setdefault("page", []).append(launch(args.folder, args.wrapper_tests, ROWS, {}, n == LAUNCHES))
        for row in ROWS:
            readings.setdefault("alone:" + row[0], []).append(launch(args.folder, args.wrapper_tests, [row], {}, False))
        readings.setdefault("sync", []).append(
            launch(args.folder, args.wrapper_tests, ROWS, {"gfx.font_rendering.fallback.async": False}, n == LAUNCHES))
        print("launch %d read" % n, flush=True)
    Path(args.out).mkdir(parents=True, exist_ok=True)
    Path(args.out, "readings.json").write_text(json.dumps(readings, indent=1), encoding="utf-8")

    def values(arm: str, when: str, name: str) -> list:
        return [round(dict(one[when])[name], 4) for one in readings[arm]]

    for name, _font, _text in ROWS:
        print("ROW %s" % name)
        for arm in ("page", "alone:" + name, "sync"):
            print("  %-16s first %s settled %s" % (arm.split(":")[0], values(arm, "first", name), values(arm, "settled", name)))
    for arm in ("page", "sync"):
        for name, faces, width in readings[arm][-1]["faces"]:
            print("FACE %s %s %s %s" % (arm, name, faces, round(width, 4)))


if __name__ == "__main__":
    main()
