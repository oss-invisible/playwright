"""Why does Mozilla's Firefox on Windows sometimes never ask for the URL of its command line? Probe only.

    python probe/opener_launch.py <out> <launches> <cmdline|homepage|remote>

Launches retail the way the F430 test does, waits for the request of the opener, and on a launch that never asks writes down what is on the machine: the Firefox processes and their command lines, the
top level windows, the connections to the server, and a picture of the screen. ``after-ours`` opens and closes the product before every launch, as a pair of the test does.
"""
from __future__ import annotations

import asyncio
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

WAIT_S = 30.0


def windows_of_the_machine():
    user32 = ctypes.WinDLL("user32")
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(window, _):
        title, kind, pid = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(200), wintypes.DWORD()
        user32.GetWindowTextW(window, title, 300)
        user32.GetClassNameW(window, kind, 200)
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if user32.IsWindowVisible(window) or "Mozilla" in kind.value:
            rect = wintypes.RECT()
            user32.GetWindowRect(window, ctypes.byref(rect))
            found.append((pid.value, bool(user32.IsWindowVisible(window)), kind.value, title.value, (rect.left, rect.top, rect.right, rect.bottom)))
        return True

    user32.EnumWindows(each, 0)
    return found


def diagnose(out: Path, label: str, port: int) -> None:
    import psutil

    print("---- %s: the opener was not asked in %.0f s" % (label, WAIT_S), flush=True)
    for proc in psutil.process_iter(["pid", "ppid", "name", "cmdline", "create_time", "status"]):
        info = proc.info
        if info["name"] and ("firefox" in info["name"].lower() or "pingsender" in info["name"].lower() or "launcher" in info["name"].lower()):
            print("process %s ppid %s %s %s %s" % (info["pid"], info["ppid"], info["status"], info["name"], " ".join(info["cmdline"] or [])[:300]), flush=True)
    for window in windows_of_the_machine():
        print("window pid=%s visible=%s class=%r title=%r rect=%s" % window, flush=True)
    answer = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
    for line in answer.splitlines():
        if ":%d " % port in line:
            print("netstat", line.strip(), flush=True)
    shot = str((out / (label + ".png")).resolve())
    script = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing; $b=[System.Windows.Forms.SystemInformation]::VirtualScreen; $i=New-Object System.Drawing.Bitmap $b.Width,$b.Height; "
              "$g=[System.Drawing.Graphics]::FromImage($i); $g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size); $i.Save('%s')" % shot)
    subprocess.run(["powershell", "-NoProfile", "-Command", script], timeout=60)


def launcher(case, variant):
    """The same retail, with the opener given to it by another road: ``homepage`` is the page of a new window as the preference says, ``remote`` is the address handed to the running browser
    (what a click on a link in another program does), ``cmdline`` is the address on the command line."""
    if variant == "cmdline":
        return case.Retail

    class Other(case.Retail):
        async def __aenter__(self):
            self.profile = tempfile.mkdtemp(prefix="opening-retail-")
            prefs = dict(case.PROFILE_PREFS, **{"widget.windows.window_occlusion_tracking.enabled": False})
            prefs.pop("marionette.port")
            if variant == "homepage":
                prefs.update({"browser.startup.page": 1, "browser.startup.homepage": self.url})
            Path(self.profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(name), json.dumps(value)) for name, value in sorted(prefs.items())), encoding="utf-8")
            window = {"screenX": str(self.shape[0]), "screenY": str(self.shape[1]), "width": str(self.shape[2]), "height": str(self.shape[3]), "sizemode": "normal"}
            Path(self.profile, "xulstore.json").write_text(json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": window}}), encoding="utf-8")
            env = dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1")
            self.process = subprocess.Popen([case.retail_executable(), "-no-remote", "-profile", self.profile] if variant == "homepage" else [case.retail_executable(), "-profile", self.profile],
                                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if variant == "remote":
                await asyncio.sleep(8)
                subprocess.run([case.retail_executable(), "-profile", self.profile, "-url", self.url], env=env, timeout=60)
            return self

    return Other


async def run(out: Path, launches: int, variant: str) -> None:
    import test_a_new_tab_and_a_popup_send_their_first_request_as_soon_as_on_retail_e2e as case
    from _servers import LocalServer

    out.mkdir(parents=True, exist_ok=True)
    server = LocalServer(("127.0.0.1", 0), case.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    url = "http://127.0.0.1:%d/o?run=" % port
    failed, took = 0, []
    for index in range(launches):
        if variant == "after-ours":
            async with case.Ours(url + "ours-%d" % index, os.environ["INVPW_BINARY_PATH"]):
                pass
        run_name = "retail-%d" % index
        started = time.monotonic()
        async with launcher(case, variant)(url + run_name, (0, 0, 1280, 720)) as browser:
            asked = await case.until(lambda: run_name in case.OPENERS, WAIT_S)
            if asked:
                took.append(time.monotonic() - started)
            else:
                failed += 1
                diagnose(out, run_name, port)
                asked = await case.until(lambda: run_name in case.OPENERS, 30.0)
                print("asked after another 30 s: %s; launcher exit code %s" % (asked, browser.process.poll()), flush=True)
        print("%s: %s" % (run_name, "asked" if run_name in case.OPENERS else "NOT asked"), flush=True)
    server.shutdown()
    server.server_close()
    print("== %s: %d launches, %d never asked in %.0f s; the others %s" % (variant, launches, failed, WAIT_S, json.dumps([round(t, 1) for t in took])), flush=True)


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]))
