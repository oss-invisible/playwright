"""Measurement: when does Mozilla's happy-eyeballs rollout reach a browser (ms after process start), on a new profile and on the second
start of the same profile, retail 159 and ours. Reads the pref change and the first connection from MOZ_LOG (no proxy, no credentials)."""
import datetime
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import webfont_probe  # noqa: E402
from _stock_twin import MARIONETTE_ARGS  # noqa: E402

PREF = "network.http.happy_eyeballs_enabled"
WAIT = float(os.environ.get("PROBE_WAIT", "90"))
READ = ("return {pref: Services.prefs.getBoolPref('%s'), user: Services.prefs.prefHasUserValue('%s'), "
        "start: Services.startup.getStartupInfo().process.getTime()};" % (PREF, PREF))


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<!doctype html><title>p</title>"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def read(profile):
    marionette = webfont_probe._Marionette(webfont_probe.marionette_active_port(profile))
    marionette.call("WebDriver:NewSession", {})
    marionette.call("Marionette:SetContext", {"value": "chrome"})
    return marionette, marionette.call("WebDriver:ExecuteScript", {"script": READ, "args": []})["value"]


def analyse(logs, start_ms):
    lines = []
    for path in logs:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            stamp = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{6}) UTC - \[([^:\]]+)", line)
            if stamp:
                at = datetime.datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=datetime.timezone.utc)
                lines.append((at.timestamp() * 1000 - start_ms, stamp.group(2), line))
    lines.sort(key=lambda item: item[0])
    found = {}
    for label, needle in (("flip", "PrefsChanged [pref=%s]" % PREF), ("first_classic", "DnsAndConnectSocket::DnsAndConnectSocket"),
                          ("first_happy", "HappyEyeballsConnectionAttempt::"), ("first_http", "nsHttpHandler::AsyncOpen"),
                          ("first_channel", "nsHttpChannel::AsyncOpen")):
        hits = [ms for ms, _, line in lines if needle in line]
        found[label] = (round(hits[0]), len(hits)) if hits else None
    return found


def user_js(profile, port_pref):
    prefs = {"marionette.port": 0, "remote.prefs.recommended": False} if port_pref else {}
    Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()), encoding="utf-8")


def run(side, profile, number, url):
    logs = Path(tempfile.mkdtemp(prefix="moz-%s-%d-" % (side, number)))
    os.environ["MOZ_LOG"] = "timestamp,sync,nsHttp:5"
    os.environ["MOZ_LOG_FILE"] = str(logs / "log")
    if side == "retail":
        user_js(profile, True)
        process = subprocess.Popen([os.environ["INVPW_RETAIL_FIREFOX"], "--marionette", "--headless", "--no-remote", "-profile", str(profile), url])
        time.sleep(WAIT)
        marionette, value = read(profile)
        marionette.call("Marionette:Quit", {"flags": ["eForceQuit"]})
        process.wait(timeout=60)
    else:
        from invisible_playwright import InvisiblePlaywright
        with InvisiblePlaywright(seed=7, headless=True, binary_path=os.environ["STEALTHFOX_E2E_BINARY"], profile_dir=str(profile),
                                 extra_args=list(MARIONETTE_ARGS), extra_prefs={"marionette.port": 0}) as context:
            context.new_page().goto(url)
            time.sleep(WAIT)
            marionette, value = read(profile)
            marionette.close()
    del os.environ["MOZ_LOG"], os.environ["MOZ_LOG_FILE"]
    out = {"side": side, "start": number, "pref_at_end": value["pref"], "user_value": value["user"], **analyse(sorted(logs.glob("log*")), value["start"])}
    print("RESULT " + json.dumps(out), flush=True)


def main():
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    for sample in range(int(os.environ.get("PROBE_SAMPLES", "3"))):
        for side in ("retail", "ours"):
            profile = tempfile.mkdtemp(prefix="%s-%d-" % (side, sample))
            for number in (1, 2):
                try:
                    run(side, profile, number, url)
                except Exception as failure:  # a measurement: say it and go on
                    print("FAILED", side, number, repr(failure)[:600], flush=True)


if __name__ == "__main__":
    main()
