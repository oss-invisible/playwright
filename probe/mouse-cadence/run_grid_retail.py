"""The official Firefox, launched plain, driven by the device alone (no Marionette, no remote protocol).

    python run_retail.py --firefox firefox.exe --out out
"""
from __future__ import annotations

import argparse
import json
import random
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
        rnd = random.Random(1)
        pause = lambda: time.sleep(rnd.uniform(0.004, 0.05))

        def grid():
            steps = (lambda: device.send(1, 0), lambda: device.send(flags=device.LEFTDOWN),
                     lambda: device.send(flags=device.LEFTUP), lambda: device.key(False),
                     lambda: device.key(True), lambda: device.wheel())
            for _ in range(60):
                for step in steps:
                    pause()
                    step()
                pause()
                device.send(-1, 0)
            return []

        segments.append(rec.run("grid", park, grid))

        def flush(rate, press):
            def action():
                period = 1000.0 / rate
                t0 = device.now_ms() + 5
                for i in range(rate):  # one second of one-pixel reports, there and back
                    while device.now_ms() < t0 + i * period:
                        pass
                    device.send(1 if (i // 200) % 2 == 0 else -1, 0)
                    at = i % (rate // 10)
                    if at == rate // 20:
                        press(False)
                    elif at == rate // 20 + max(1, rate // 40):
                        press(True)
                return []
            return action

        button = lambda up: device.send(flags=device.LEFTUP if up else device.LEFTDOWN)
        for rate in (500, 1000):
            segments.append(rec.run(f"flush_down_{rate}", park, flush(rate, button)))
            segments.append(rec.run(f"flush_key_{rate}", park, flush(rate, device.key)))
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "retail.json").write_text(json.dumps({"ready": ready, "segments": segments}), encoding="utf-8")
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    if not all(s["events"] for s in segments):
        raise SystemExit("blocked: a segment recorded no event")


if __name__ == "__main__":
    main()
