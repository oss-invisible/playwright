"""PROBE, never merged: stock Firefox on Linux, a few launches with env_shim.so preloaded: which new environment names are added in the
parent after GLib threads exist (the condition of a getenv crash inside libc with glibc before 2.41). Run it inside xvfb-run."""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

GLIB_THREAD = re.compile(r"^(gmain|gdbus|pool|dconf)", re.I)
PREFS = {"browser.shell.checkDefaultBrowser": False, "datareporting.policy.dataSubmissionEnabled": False,
         "toolkit.telemetry.reportingpolicy.firstRun": False, "app.update.disabledForTesting": True, "browser.aboutwelcome.enabled": False}


def launch(exe: str, shim: str, log: Path, seconds: float) -> None:
    profile = Path(tempfile.mkdtemp(prefix="envprobe-"))
    (profile / "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in PREFS.items()), encoding="utf-8")
    env = dict(os.environ, LD_PRELOAD=shim, ENVSHIM_OUT=str(log), MOZ_CRASHREPORTER_DISABLE="1")
    process = subprocess.Popen([exe, "--no-remote", "--profile", str(profile), "about:blank"], env=env, start_new_session=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        process.wait(timeout=seconds)
        print("EXITED by itself with %s" % process.returncode, flush=True)
    except subprocess.TimeoutExpired:
        pass
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--shim", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--launches", type=int, default=8)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    print("glibc", os.confstr("CS_GNU_LIBC_VERSION"), flush=True)
    adds = collections.Counter()
    for n in range(args.launches):
        log = args.out / ("env-%d.log" % n)
        launch(args.exe, args.shim, log, 25)
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []
        for line in lines:
            if not line.startswith("ADD\t"):
                continue
            _, at, pid, kind, thread, func, name, threads = line.split("\t", 7)
            if kind != "parent":
                continue
            glib = sorted({t for t in threads.split("|") if GLIB_THREAD.match(t)})
            adds[(name, thread, ",".join(glib))] += 1
    for (name, thread, glib), count in sorted(adds.items()):
        print("SUMMARY new name %s by thread %s, GLib threads alive: [%s] in %d of %d launches" % (name, thread, glib, count, args.launches))
    print("SUMMARY total: %d distinct (name, thread, GLib) lines; %d with a GLib thread alive" % (len(adds), sum(1 for k in adds if k[2])), flush=True)
    return 0 if adds else 1


if __name__ == "__main__":
    sys.exit(main())
