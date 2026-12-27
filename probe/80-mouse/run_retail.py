"""The official Firefox, launched plain, driven by the device alone (SendInput), in the three places a page can listen from.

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


def one(firefox: str, rec: common.Recorder, case: str, window: dict) -> dict:
    profile = Path(tempfile.mkdtemp())
    (profile / "user.js").write_text(
        "".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in PREFS.items()), encoding="utf-8")
    device.warp(5, 5)
    rec.ready = None
    proc = subprocess.Popen([firefox, "-no-remote", "-profile", str(profile), rec.url(case)])
    try:
        ready = rec.wait_ready()
        # the window of every case is the same; the frame case takes the position the document case read from its top
        window.setdefault("ready", ready)
        ready = window["ready"]
        dpr = ready["dpr"]

        def phys(p):
            return (round((ready["mx"] + p[0]) * dpr), round((ready["my"] + p[1]) * dpr))

        # one real click on empty page: the window has the focus before anything is recorded (and the lock is taken)
        device.warp(*phys((500, 60)))
        device.send(1, 0)
        device.send(flags=device.LEFTDOWN)
        time.sleep(0.1)
        device.send(flags=device.LEFTUP)
        time.sleep(2.0)
        lock = case == "pointer-lock"
        at = phys(common.REST)
        if not lock:
            device.warp(*at)

        def walk():
            start = at
            for a, b in zip([common.REST] + common.TARGETS, common.TARGETS):
                points = [phys(p) for p in common.minimum_jerk(125, a, b)]
                device.replay(device.deltas_of(start, points), 125)
                start = points[-1]
                time.sleep(0.2)

        got = rec.segment(walk)
        got["ready"] = ready
        return got
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        time.sleep(2.0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firefox", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    device.setup()
    rec = common.Recorder()
    window = {}
    result = {case: one(args.firefox, rec, case, window) for case in common.CASES}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "retail.json").write_text(json.dumps(result), encoding="utf-8")
    if not all(s["events"] for s in result.values()):
        raise SystemExit("blocked: a case recorded no event")


if __name__ == "__main__":
    main()
