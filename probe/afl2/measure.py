"""A probe, never merged. The FIRST measureText of a fresh profile for characters the page's font does not have, and the same reading ten
seconds later: the official Firefox against the build under test, with what each must answer written before the run (EXPECTED).

    python probe/afl2/measure.py retail <out-dir> --folder <folder of firefox.exe> --wrapper-tests <dir>
    python probe/afl2/measure.py ours <out-dir> --binary <browser> --wrapper-tests <dir>

The reading is the first script of the first page. Arms, each launch on a new profile: `page` (every row in one script, in the order of ROWS)
and `alone:<row>` (one row only, so no row before it can have read or started to read a character map). `ms` is performance.now() around the
first reading of a row (the clock of a page has steps of 1 ms). After the last `page` launch the faces are read through Marionette and
InspectorUtils. The exit code is 1 when a reading is not the one EXPECTED has for that side."""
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
    ["cyrillic-ext-b", "16px Arial", "\ua640"],
    ["arabic-form", "16px Arial", "\ufc08"],
    ["cyr-a642", "16px Arial", "\ua642"],
    ["cyr-a662", "16px Arial", "\ua662"],
    ["cyr-a684", "16px Arial", "\ua684"],
    ["cyr-a698", "16px Arial", "\ua698"],
    ["music-a-1d1aa", "16px Arial", "a\U0001D1AA"],
    ["music-a-1d1ad", "16px Arial", "a\U0001D1AD"],
    ["music-alone", "16px Arial", "\U0001D1AA"],
]
#: [first, settled] of every row, in both arms. `retail`: the first eight are run 53083637286 (162.0.2, windows-2025, 5 launches); the next
#: one is the advance in the font file (hmtx, 16px) of the family DirectWrite answers; U+FC08 is in Courier New only, which DirectWrite is
#: not asked for, so its first reading is the missing glyph ("not settled"). `today`: the build of engine run 52180600477, whose search goes
#: through the families by name and at once: no first reading differs from the settled one, and coptic and cyrillic-ext-b
#: stop at Sans Serif Collection and Calibri. A build with the change answers `retail`.
#: The seven rows after arabic-form are computed from the bundled font files (hmtx, 16px): Segoe UI against Calibri for the Cyrillic;
#: for the music signs after an "a" Segoe UI Symbol against Sans Serif Collection (a mark of advance 0). A music sign ALONE is a run of
#: script COMMON, so Segoe UI Symbol comes from the common list on both sides: `music-alone` is the control that must not differ.
NEW = {"cyr-a642": (9.3167, 7.5), "cyr-a662": (13.8167, 11.6333), "cyr-a684": (17.2167, 15.5667), "cyr-a698": (21.2833, 18.2167),
       "music-a-1d1aa": (14.75, 8.9), "music-a-1d1ad": (13.8667, 8.9), "music-alone": (5.85, 5.85)}
EXPECTED = {
    "retail": {"khmer": [24.6, 24.6], "lao": [62.2833, 62.2833], "syriac": [44, 44], "coptic": [53.1, 53.1], "cjk-ext-g": [32, 32],
               "e5-arabic": [76.65, 76.7667], "e5-yahei": [111.3833, 111.9333], "flag": [16, 16], "cyrillic-ext-b": [9.3167, 9.3167],
               "arabic-form": ["not settled", 9.6]},
    "today": {"khmer": [24.6, 24.6], "lao": [62.2833, 62.2833], "syriac": [44, 44], "coptic": [59.3167, 59.3167], "cjk-ext-g": [32, 32],
              "e5-arabic": [76.7667, 76.7667], "e5-yahei": [111.9333, 111.9333], "flag": [16, 16], "cyrillic-ext-b": [7.5, 7.5],
              "arabic-form": [9.6, 9.6]},
}
for _name, (_retail, _today) in NEW.items():
    EXPECTED["retail"][_name] = [_retail, _retail]
    EXPECTED["today"][_name] = [_today, _today]
TOLERANCE = 0.02
LAUNCHES = 2
SETTLE_MS = 10000
PREFS = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "app.update.disabledForTesting": True,
}
#: the persona of probe/80-e5-measure, which drove this same build (run 52349507914)
PERSONA = {
    "gpu.vendor": "Google Inc. (Intel)",
    "gpu.renderer": "ANGLE (Intel, Intel(R) HD Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)",
    "gpu.device": "icl_2145",
    "hardware.concurrency": 8,
    "webgl.render_noise_seed": 19,
}
MARIONETTE_ARGS = ["-marionette", "-remote-allow-system-access"]
PAGE = """<!doctype html><meta charset=utf-8><title>probe</title><body><script>
const ROWS = %s;
const g = document.createElement("canvas").getContext("2d");
const ms = [];
const read = (times) => ROWS.map(([name, font, text]) => {
  g.font = font;
  const t = performance.now();
  const w = g.measureText(text).width;
  if (times) times.push([name, performance.now() - t]);
  return [name, w];
});
const first = read(ms);
setTimeout(() => fetch("/r", {method: "POST", body: JSON.stringify({first, ms, settled: read()})}), %d);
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


def session(profile, tests: str):
    sys.path.insert(0, str(Path(tests).resolve()))
    from webfont_probe import _Marionette, marionette_active_port

    marionette = _Marionette(marionette_active_port(Path(profile) if profile else None))
    marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
    return marionette


def faces_of(marionette, rows: list) -> list:
    return marionette.call("WebDriver:ExecuteScript", {"script": FACES, "args": [rows], "sandbox": "system"})["value"]


def wait(done: threading.Event, got: list) -> dict:
    if not done.wait(120):
        raise SystemExit("the page did not post its reading")
    return got[0]


def retail(args, rows: list, faces: bool) -> dict:
    got: list = []
    done = threading.Event()
    server = serve((PAGE % (json.dumps(rows), SETTLE_MS)).encode("utf-8"), got, done)
    profile = tempfile.mkdtemp(prefix="afl-")
    Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v))
                                                for k, v in dict(PREFS, **{"marionette.port": 0}).items()), encoding="utf-8")
    browser = subprocess.Popen([str(Path(args.folder, "firefox.exe")), *MARIONETTE_ARGS, "-no-remote", "-wait-for-browser", "-profile",
                                profile, "about:blank"], env=dict(os.environ, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1"))
    try:
        marionette = session(profile, args.wrapper_tests)
        marionette.call("WebDriver:Navigate", {"url": "http://127.0.0.1:%d/" % server.server_address[1]})
        out = wait(done, got)
        if faces:
            out["faces"] = faces_of(marionette, rows)
        marionette.close()
        return out
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
        browser.wait(30)
        shutil.rmtree(profile, ignore_errors=True)
        server.shutdown()


def ours(args, rows: list, faces: bool) -> dict:
    from invisible_playwright import InvisiblePlaywright

    got: list = []
    done = threading.Event()
    server = serve((PAGE % (json.dumps(rows), SETTLE_MS)).encode("utf-8"), got, done)
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    extra = {"extra_args": MARIONETTE_ARGS, "extra_prefs": {"marionette.port": 0}} if faces else {}
    try:
        with InvisiblePlaywright(binary_path=args.binary, seed=42, headless=True, locale="en-US", timezone="Europe/Rome", pin=PERSONA,
                                 humanize=False, **extra) as browser:
            page = browser.new_page()
            page.goto("http://127.0.0.1:%d/" % server.server_address[1], wait_until="load", timeout=60000)
            page.wait_for_timeout(SETTLE_MS + 2000)
            out = wait(done, got)
            if faces:
                marionette = session(None, args.wrapper_tests)
                out["faces"] = faces_of(marionette, rows)
                marionette.close()
            return out
    finally:
        server.shutdown()


def same(got: float, want, settled: float) -> bool:
    if want == "not settled":
        return abs(got - settled) > TOLERANCE
    return abs(got - want) <= TOLERANCE


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("side", choices=["retail", "ours"])
    parser.add_argument("out")
    parser.add_argument("--folder")
    parser.add_argument("--binary")
    parser.add_argument("--expect", choices=sorted(EXPECTED), help="retail for the retail side; for ours `today`, or `retail` on a build with the change")
    parser.add_argument("--wrapper-tests", required=True)
    args = parser.parse_args()
    launch = retail if args.side == "retail" else ours
    expected = EXPECTED[args.expect or ("retail" if args.side == "retail" else "today")]
    readings: dict = {}
    Path(args.out).mkdir(parents=True, exist_ok=True)
    for n in range(1, LAUNCHES + 1):
        readings.setdefault("page", []).append(launch(args, ROWS, n == LAUNCHES))
        for row in ROWS:
            readings.setdefault("alone:" + row[0], []).append(launch(args, [row], False))
        Path(args.out, "readings.json").write_text(json.dumps(readings, indent=1), encoding="utf-8")
        print("launch %d read" % n, flush=True)

    wrong = 0
    for name, _font, _text in ROWS:
        for arm in ("page", "alone:" + name):
            for one in readings[arm]:
                first, settled = dict(one["first"])[name], dict(one["settled"])[name]
                ok = same(first, expected[name][0], settled) and same(settled, expected[name][1], settled)
                wrong += not ok
                print("%s %-15s %-6s first %9.4f settled %9.4f expected %s ms %s" % (
                    "OK" if ok else "NO", name, arm.split(":")[0], first, settled, expected[name], dict(one["ms"])[name]))
    for name, faces, width in readings["page"][-1]["faces"]:
        print("FACE %s %s %s" % (name, faces, round(width, 4)))
    print("%d readings are not the expected ones" % wrong)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
