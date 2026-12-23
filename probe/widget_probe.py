"""Probe: the real X window of a popup against what is declared, with the widget log. Asserts nothing; prints one GEO line per reading."""
from __future__ import annotations

import json
import os
import subprocess

import pytest
from _fission_frames import Sites
from _window_origin import CASES

pytestmark = pytest.mark.e2e

LABEL = os.environ.get("GEO_LABEL", "?")
PAGE = """<!doctype html><meta charset=utf-8><title>%s</title><body style=margin:0>
<button id=b style="width:160px;height:40px" onclick="window.open('/pop','_blank','width=420,height=320')">open</button>"""
DECL = """() => ({s: devicePixelRatio, x: screenX, y: screenY, mx: mozInnerScreenX, my: mozInnerScreenY, ow: outerWidth, oh: outerHeight,
  iw: innerWidth, ih: innerHeight})"""


def x_windows():
    out = []
    tree = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True, timeout=30).stdout
    for line in tree.splitlines():
        if "Navigator" in line:
            ident = line.split()[0]
            info = subprocess.run(["xwininfo", "-id", ident], capture_output=True, text=True, timeout=30).stdout
            keep = ("Absolute", "Relative", "Width", "Height", "Map State")
            out.append([ident] + [part.strip() for part in info.splitlines() if part.strip().startswith(keep)])
    return out


@pytest.mark.parametrize("case", list(CASES))
def test_popup(firefox_binary, case):
    from invisible_playwright import InvisiblePlaywright

    dpr, panel = CASES[case]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    launcher = InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=False, humanize=False)
    with Sites() as sites, launcher as browser:
        for name in ("one", "pop"):
            sites.route("A", "/" + name, PAGE % name)
        context = browser.new_context(no_viewport=True)
        page = context.new_page()
        page.goto(sites.url("A", "/one"))
        with page.expect_popup() as info:
            page.click("#b")
        popup = info.value
        popup.wait_for_load_state()
        popup.wait_for_timeout(1500)
        print("GEO " + json.dumps({"env": LABEL, "case": case, "opener": page.evaluate(DECL), "popup": popup.evaluate(DECL),
                                   "x": x_windows()}), flush=True)
