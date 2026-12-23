"""Probe: the window a page reads against the real X window, one cell per process. Asserts nothing; prints one CELL line."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from invisible_playwright import InvisiblePlaywright

READ = """() => ({ow: outerWidth, oh: outerHeight, iw: innerWidth, ih: innerHeight, sw: screen.width, sh: screen.height,
  aw: screen.availWidth, ah: screen.availHeight, x: screenX, y: screenY, mx: mozInnerScreenX, my: mozInnerScreenY, s: devicePixelRatio})"""


def x_windows():
    out = []
    tree = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True, timeout=30).stdout
    for line in tree.splitlines():
        if "Navigator" in line:
            info = subprocess.run(["xwininfo", "-id", line.split()[0]], capture_output=True, text=True, timeout=30).stdout
            out.append([p.strip() for p in info.splitlines() if p.strip().startswith(("Absolute", "Width", "Height", "Map State"))])
    return out


def main():
    headless, page_kind, label = sys.argv[1] == "headless", sys.argv[2], sys.argv[3]
    binary = os.environ.get("PROBE_BINARY") or None
    pin = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=headless, humanize=False) as browser:
        page = browser.new_context(no_viewport=True).new_page() if page_kind == "noview" else browser.new_page()
        page.goto("data:text/html,<title>cell</title>")
        time.sleep(3)
        print("CELL " + json.dumps({"cell": label, "page": page.evaluate(READ), "x": x_windows()}), flush=True)


if __name__ == "__main__":
    main()
