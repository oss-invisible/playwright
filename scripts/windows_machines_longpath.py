"""TEMPORARY diagnostic (removed before the pull request): which long path stops the launch, the engine's or the
temporary folder's, for this browser and for the retail Firefox. Prints one line per combination; never fails."""
import ctypes
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback

import windows_machines_cell as cell
import windows_machines_host as host


def ours(binary, url, work, engine_kind, temp_kind):
    name = "engine-%s-temp-%s" % (engine_kind, temp_kind)
    engine_base = cell.base_of(engine_kind, work)
    temp = os.path.join(cell.base_of(temp_kind, work), "temp", name)
    os.makedirs(temp, exist_ok=True)
    engine = host.engine_copy(binary, engine_base)
    request = os.path.join(work, name + ".json")
    job = {k: v for k, v in os.environ.items() if k.startswith(("INVISIBLE_", "INVPW_"))}
    with open(request, "w", encoding="utf-8") as handle:
        json.dump({"binary": engine, "url": url, "temp": temp, "job": job, "environment": False, "desktop": False}, handle)
    started = time.monotonic()
    try:
        subprocess.run([sys.executable, cell.__file__, "--child", request], capture_output=True, timeout=150)
        with open(request + ".answer", encoding="utf-8") as handle:
            answer = json.load(handle)
        said = "read" if "read" in answer else answer["error"][-600:]
    except Exception:
        said = traceback.format_exc()[-300:]
    print("OURS %s exe=%d temp=%d %.0fs: %s" % (name, len(engine), len(temp), time.monotonic() - started, said))


def retail(url, work, engine_kind, temp_kind):
    name = "retail-%s-%s" % (engine_kind, temp_kind)
    source = os.path.dirname(os.environ["INVPW_RETAIL_FIREFOX"])
    target = os.path.join(cell.base_of(engine_kind, work), "retail")
    if not os.path.isdir(target):
        shutil.copytree(source, target)
    temp = os.path.join(cell.base_of(temp_kind, work), "temp", name)
    profile = os.path.join(temp, "invisible_profile_12345_abcdefgh")
    os.makedirs(profile, exist_ok=True)
    picture = os.path.join(work, name + ".png")
    env = dict(os.environ, TEMP=temp, TMP=temp, MOZ_DISABLE_AUTO_SAFE_MODE="1")
    exe = os.path.join(target, "firefox.exe")
    started = time.monotonic()
    try:
        done = subprocess.run([exe, "-headless", "-no-remote", "-wait-for-browser", "-profile", profile,
                               "--screenshot", picture, url], env=env, capture_output=True, timeout=90)
        said = "exit %d, picture %s" % (done.returncode, os.path.isfile(picture))
    except Exception as error:
        said = "%s, picture %s" % (type(error).__name__, os.path.isfile(picture))
    for process in host.processes_under(target):
        print("RETAIL left running:", process)
    subprocess.run(["taskkill", "/F", "/T", "/IM", "firefox.exe"], capture_output=True)
    print("RETAIL %s exe=%d profile=%d %.0fs: %s; profile files %d" % (name, len(exe), len(profile),
          time.monotonic() - started, said, len(os.listdir(profile))))


def metrics():
    user32 = ctypes.WinDLL("user32")
    for scale in (100, 150):
        host.set_scale(scale)
        print("METRICS scale=%d SM_CXMINTRACK=%d SM_CXSIZE=%d forDpi=%d" % (
            scale, user32.GetSystemMetrics(34), user32.GetSystemMetrics(30),
            user32.GetSystemMetricsForDpi(34, scale * 96 // 100)))
    host.set_scale(100)


def main(binary, work):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), cell.Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_port
    os.makedirs(work, exist_ok=True)
    metrics()
    for engine_kind, temp_kind in (("plain", "plain"), ("long", "plain"), ("plain", "long"), ("long", "long")):
        retail(url, work, engine_kind, temp_kind)
        ours(binary, url, work, engine_kind, temp_kind)
    server.shutdown()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
