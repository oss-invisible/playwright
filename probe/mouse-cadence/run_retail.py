"""The official Firefox, launched plain, driven by the device alone (no Marionette, no remote protocol).

    python run_retail.py --firefox firefox.exe --out out
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path

import common
import device

#: Only what keeps first-run pages and dialogs off the page; nothing here touches input or timers.
PREFS = {
    "browser.shell.checkDefaultBrowser": False, "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore", "termsofuse.bypassNotification": True,
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firefox", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    device.setup()
    rec = common.Recorder()
    profile = Path(tempfile.mkdtemp())
    (profile / "user.js").write_text(
        "".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in PREFS.items()), encoding="utf-8")
    device.warp(5, 5)
    proc = subprocess.Popen([args.firefox, "-no-remote", "-profile", str(profile), rec.url])
    segments = []
    try:
        ready = rec.wait_ready()
        print("ready", ready, flush=True)
        dpr = ready["dpr"]

        def phys(p):
            return (round((ready["mx"] + p[0]) * dpr), round((ready["my"] + p[1]) * dpr))

        start, end = phys(common.START), phys(common.END)
        # one real click on empty page: the window has the focus before anything is recorded
        device.warp(*phys((500, 100)))
        device.send(1, 0)
        device.send(flags=device.LEFTDOWN)
        time.sleep(0.1)
        device.send(flags=device.LEFTUP)
        time.sleep(1.5)
        park = lambda: device.warp(*start)
        for rate in common.RATES:
            pts = [phys(p) for p in common.minimum_jerk(rate, common.START, common.END)]
            deltas = device.deltas_of(start, pts)
            segments.append(rec.run(f"move_{rate}", park, lambda: device.replay(deltas, rate)))
            segments.append(rec.run(f"unit_{rate}", park, lambda: device.replay([(1, 0)] * 200, rate)))
        # reports that do not move: (0,0) after one real step, and two real steps there and back
        dup = [(10, 0), (0, 0), (0, 0), (10, 0), (0, 0), (0, 0), (0, 0), (10, 0), (-10, 0), (10, 0)]
        segments.append(rec.run("dup_125", park, lambda: device.replay(dup, 125)))
        segments.append(rec.run("dup_1000", park, lambda: device.replay(dup, 1000)))

        def drag():
            device.send(flags=device.LEFTDOWN)
            time.sleep(0.05)
            sent = device.replay(device.deltas_of(start, [phys(p) for p in common.minimum_jerk(500, common.START, common.END)]), 500)
            time.sleep(0.05)
            device.send(flags=device.LEFTUP)
            return sent

        segments.append(rec.run("drag_500", park, drag))
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "retail.json").write_text(json.dumps({"ready": ready, "segments": segments}), encoding="utf-8")
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    if not all(s["events"] for s in segments):
        raise SystemExit("blocked: a segment recorded no event")


if __name__ == "__main__":
    main()
