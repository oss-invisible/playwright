"""Writes ci/retail-math.json: what retail Firefox on Windows reads in tests/data/math_page.html.

Run on Windows, with the retail build of Mozilla extracted from its installer:

    python scripts/capture_retail_math.py <folder of firefox.exe>

The browser runs headless on an empty profile, on a server of this script on 127.0.0.1, and the
page posts what it read. The file carries the browser's version, build id and sha256, the
Windows build and ucrtbase.dll's version and sha256. It is never edited by hand.
"""
from __future__ import annotations

import configparser
import ctypes
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "tests" / "data" / "math_page.html").read_bytes()
OUT = ROOT / "ci" / "retail-math.json"
PREFS = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "app.update.disabledForTesting": True,
}
posted: list[bytes] = []
done = threading.Event()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def do_POST(self):
        posted.append(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()
        done.set()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def file_version(path: str) -> str:
    version = ctypes.windll.version
    size = version.GetFileVersionInfoSizeW(path, None)
    data = ctypes.create_string_buffer(size)
    version.GetFileVersionInfoW(path, 0, size, data)
    block, length = ctypes.c_void_p(), ctypes.c_uint()
    version.VerQueryValueW(data, "\\", ctypes.byref(block), ctypes.byref(length))
    words = ctypes.cast(block, ctypes.POINTER(ctypes.c_uint32))
    high, low = words[2], words[3]
    return "%d.%d.%d.%d" % (high >> 16, high & 0xFFFF, low >> 16, low & 0xFFFF)


def main() -> int:
    folder = Path(sys.argv[1]).resolve()
    ini = configparser.ConfigParser()
    ini.read(folder / "application.ini", encoding="utf-8")
    system32 = Path(os.environ["SystemRoot"]) / "System32"
    profile = tempfile.mkdtemp(prefix="retail-math-")
    Path(profile, "user.js").write_text(
        "".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in PREFS.items()), encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/?post" % server.server_address[1]
    browser = subprocess.Popen([str(folder / "firefox.exe"), "-headless", "-no-remote", "-profile", profile, url])
    try:
        arrived = done.wait(120)
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)
        browser.wait(30)
        server.shutdown()
        shutil.rmtree(profile, ignore_errors=True)
    if not arrived:
        print("the page posted nothing in 120 s")
        return 1
    record = {
        "about": "What retail Firefox on Windows reads in tests/data/math_page.html, written by scripts/capture_retail_math.py. Never edited by hand.",
        "page_sha256": hashlib.sha256(PAGE).hexdigest(),
        "browser": {"version": ini["App"]["Version"], "build_id": ini["App"]["BuildID"],
                    "firefox_exe_sha256": sha256(folder / "firefox.exe"), "xul_dll_sha256": sha256(folder / "xul.dll")},
        "host": {"windows": platform.version(), "ucrtbase_version": file_version(str(system32 / "ucrtbase.dll")),
                 "ucrtbase_sha256": sha256(system32 / "ucrtbase.dll")},
        "result": json.loads(posted[0]),
    }
    OUT.write_text(json.dumps(record, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print("%s: %d bytes, witness %s" % (OUT, OUT.stat().st_size, record["result"]["math"]["witness"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
