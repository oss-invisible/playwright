"""A probe, never merged (F554). Retail Firefox as the first program that touches audio on a fresh Windows runner (no sound
card): how long new AudioContext() takes in a click, on three launches one after the other.

    python probe/f554/cold_retail.py <firefox.exe> <wrapper tests dir> <label> [--log]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = b"""<!doctype html><meta charset=utf-8><button id=go>go</button><script>
document.getElementById('go').onclick = () => {
  const got = {click: performance.timeOrigin + performance.now()};
  const t0 = performance.now();
  const ctx = new AudioContext();
  got.made = performance.now() - t0;
  const t = performance.now();
  ctx.resume().then(() => { got.first = performance.now() - t; });
  setTimeout(() => {
    const s = performance.now();
    new AudioContext();
    got.madeAgain = performance.now() - s;
    got.state = ctx.state;
    got.rate = ctx.sampleRate;
    got.maxChannels = ctx.destination.maxChannelCount;
    document.body.dataset.got = JSON.stringify(got);
  }, 3000);
};
</script>"""
PREFS = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "app.update.disabledForTesting": True,
    "marionette.port": 0,
}
MODULES = "timestamp,sync,cubeb:5,audioipc2_server::*:4,audioipc2_client::*:4"
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"

EXE, TESTS, LABEL = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.append(str(Path(TESTS).resolve()))
from webfont_probe import _Marionette, marionette_active_port  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(PAGE)


def once(url: str, launch: int, log: bool) -> None:
    profile = tempfile.mkdtemp(prefix="f554-cold-")
    folder = Path(tempfile.mkdtemp(prefix="f554-cold-log-"))
    Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in PREFS.items()),
                                        encoding="utf-8")
    env = dict(os.environ)
    if log:
        env["MOZ_LOG"] = MODULES
        env["MOZ_LOG_FILE"] = str(folder / "moz")
    started = time.monotonic()
    browser = subprocess.Popen([EXE, "-marionette", "-headless", "-no-remote", "-wait-for-browser", "-profile", profile,
                                "about:blank"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        m = _Marionette(marionette_active_port(Path(profile)))
        m.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
        m.call("WebDriver:Navigate", {"url": url})
        found = m.call("WebDriver:FindElement", {"using": "css selector", "value": "#go"})["value"]
        m.call("WebDriver:ElementClick", {"id": found[ELEMENT]})
        deadline = time.monotonic() + 30
        got = None
        while not got and time.monotonic() < deadline:
            time.sleep(0.25)
            got = m.call("WebDriver:ExecuteScript", {"script": "return document.body.getAttribute('data-got')", "args": []})["value"]
        m.close()
        row = json.loads(got) if got else {"timeout": True}
        print("ROW retail %s launch %d up %.1f s %s" % (LABEL, launch, time.monotonic() - started,
              json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items()})), flush=True)
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
        browser.wait(30)
    if log:
        for path in sorted(folder.iterdir()):
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            print("LOG %s %d %s: %d lines" % (LABEL, launch, path.name, len(lines)), flush=True)
            for line in lines[:150]:
                print("LOG %s %d %s| %s" % (LABEL, launch, path.name, line[11:230]), flush=True)
    shutil.rmtree(profile, ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    for launch in (1, 2, 3):
        once(url, launch, "--log" in sys.argv)


if __name__ == "__main__":
    main()
