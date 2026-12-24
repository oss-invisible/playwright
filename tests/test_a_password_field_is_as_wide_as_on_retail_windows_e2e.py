"""A password field of 40 characters is as wide as on retail Firefox on Windows: the engine masks it with U+25CF, on Linux and on Windows.

What it fixes: the character an ``<input type=password>`` is masked with. Windows retail masks with U+25CF (``widget/windows/nsLookAndFeel.cpp``), a GTK build with the ``invisible-char`` of a
GTK entry, which is ``*`` where the host's GTK picks it from its font list. A page cannot read the character, but it reads widths: the ``scrollWidth`` of a password field holding 40 x "a" is 40 times
the advance of the mask character in the field's font (Arial 16px: 387 px for U+25CF, 249 px for ``*``). The declared machine is a Windows one, so a page on it must read what a page reads on
retail Windows, whatever the host.

The page is the page of the retail capture, byte for byte (``tests/data/password_mask_page.html``, its sha256 is the capture's): it reads the width of the password field, and the widths of 40 x
each candidate mask character in the same box, in a text input (``scrollWidth``), an inline span and a canvas. The test reads the number the capture's analysis reads, ``fonts.arial16.password["40"].scrollWidth``
(a password field of 40 x "a", ``font-family:Arial;font-size:16px``, a box 20 px wide with no padding or border), and compares it with the retail value.

NO NUMBER OF RETAIL IS TYPED HERE. The retail width is read from ``ci/retail-password-mask.json``, which ``scripts/extract_retail_password_mask.py`` extracts from the retail capture (Firefox 159.0 on a
Windows Server 2025 runner, run 46769343558; the file carries the browser's version, build id and installer sha256 and the sha256 of every file read).

The launch is the product's, ``InvisiblePlaywright(seed=4, binary_path=..., headless=True)``: seed 4 declares a display of scale 1, the scale of the capture, and the test says so if it did not (a
reading at another scale is not the reading the capture holds). Linux and Windows run the same assertions.
The second test is the same launch with ``headless=False``: the window is on the screen of the runner (the X display of ``xvfb-run`` on Linux), the widget layer a user's window goes through.

Red on an engine whose GTK widget layer answers ``*`` (the width is 249, not 387); green where the widget layer gives U+25CF, as Windows does.

The third test launches the engine through the core's own launch with ``headless=True``, which passes ``-headless`` to Firefox (the wrapper's launch never does: it hides a real window). The
headless look and feel is another widget layer, and it answered U+2022 (224 px): the page posts its result, and the width it posts is compared with the same retail value.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

from _servers import LocalServer

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "tests" / "data" / "password_mask_page.html").read_bytes()
#: The retail reading: the file the extraction script writes from the capture; nothing below is typed.
RETAIL = json.loads((ROOT / "ci" / "retail-password-mask.json").read_text(encoding="utf-8"))
CASE = RETAIL["cases"]["arial16"]
#: The seed that declares a display of scale 1, the scale of the retail capture.
SEED = 4
DEADLINE_MS = 30_000


class _Page(BaseHTTPRequestHandler):
    """Serves the page of the capture; the page posts its result (the test reads ``window.__result``, so the body is only drained)."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


def test_a_password_field_of_40_characters_is_as_wide_as_on_retail_windows(firefox_binary):
    _the_wrappers_launch_masks_a_password_as_retail(firefox_binary, headless=True)


def test_a_password_field_in_a_window_on_the_screen_masks_as_retail_windows(firefox_binary):
    _the_wrappers_launch_masks_a_password_as_retail(firefox_binary, headless=False)


def _the_wrappers_launch_masks_a_password_as_retail(firefox_binary, headless):
    from invisible_playwright import InvisiblePlaywright

    served = hashlib.sha256(PAGE).hexdigest()
    assert served == RETAIL["page"]["sha256"], "BROKEN CONTROL, no finding about ours: the page served is %s and the page of the capture is %s" % (served, RETAIL["page"]["sha256"])
    with LocalServer(("127.0.0.1", 0), _Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=headless) as browser:
                page = browser.new_context().new_page()
                page.goto("http://127.0.0.1:%d/index.html?dpr1" % server.server_address[1], timeout=DEADLINE_MS)
                page.wait_for_function("window.__result !== undefined && document.title === 'done'", timeout=DEADLINE_MS)
                result = page.evaluate("window.__result")
        finally:
            server.shutdown()
    assert "error" not in result, "BROKEN CONTROL, no finding about ours: the page recorded an error: %s" % result.get("error")
    env = result["env"]
    assert env["devicePixelRatio"] == CASE["devicePixelRatio"], (
        "BROKEN CONTROL, no finding about ours: the page ran at devicePixelRatio %r and the retail capture at %r (seed %d)" % (env["devicePixelRatio"], CASE["devicePixelRatio"], SEED))
    font = result["fonts"]["arial16"]
    width = font["password"][str(RETAIL["n"])]["scrollWidth"]
    masks = font["verdict"]["by_text_input_scrollWidth"]
    assert width == CASE["password_scrollWidth"], (
        "a password field of %d x 'a' in Arial 16px is %r px wide (scrollWidth) on this engine, and %r px on retail Firefox %s on Windows: the mask character the page's widths name is %s here, %s on retail "
        "(per-character advance %r px here; a text input of 40 x U+25CF reads %r px, 40 x '*' reads %r px). navigator.platform %r, devicePixelRatio %r, computed font-family %r"
        % (RETAIL["n"], width, CASE["password_scrollWidth"], RETAIL["capture"]["browser"]["firefox_version"], masks, CASE["mask"], font["password"]["per_char"],
           font["refs"]["U+25CF"]["text_input"][str(RETAIL["n"])]["scrollWidth"], font["refs"]["*"]["text_input"][str(RETAIL["n"])]["scrollWidth"],
           env["platform"], env["devicePixelRatio"], font["input_font_family"]))


def test_the_headless_launch_of_the_core_masks_a_password_as_retail_windows(firefox_binary):
    from invisible_core import get_default_stealth_prefs
    from invisible_core.juggler import instance
    from invisible_core.launch import build_launch_plan

    served = hashlib.sha256(PAGE).hexdigest()
    assert served == RETAIL["page"]["sha256"], "BROKEN CONTROL, no finding about ours: the page served is %s and the page of the capture is %s" % (served, RETAIL["page"]["sha256"])
    posted = []
    arrived = threading.Event()

    class Recording(_Page):
        def do_POST(self):
            posted.append(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
            arrived.set()

    profile_dir = tempfile.mkdtemp(prefix="password_headless_e2e_")
    plan = build_launch_plan(SEED, profile_dir=profile_dir, binary_path=firefox_binary, timezone="UTC", locale="en-US")
    with LocalServer(("127.0.0.1", 0), Recording) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = instance.launch(firefox_binary, prefs=get_default_stealth_prefs(SEED, timezone="UTC", locale="en-US"), profile_dir=profile_dir, env=plan.env, headless=True, exit=None, seed=SEED)
            try:
                page = browser.new_context().new_page()
                page.lifecycle.goto("http://127.0.0.1:%d/index.html?dpr1" % server.server_address[1], until="load", timeout=DEADLINE_MS / 1000)
                assert arrived.wait(DEADLINE_MS / 1000), "BROKEN CONTROL, no finding about ours: the page posted no result"
            finally:
                browser.close()
        finally:
            server.shutdown()
    result = json.loads(posted[0])
    assert "error" not in result, "BROKEN CONTROL, no finding about ours: the page recorded an error: %s" % result.get("error")
    env = result["env"]
    assert env["devicePixelRatio"] == CASE["devicePixelRatio"], (
        "BROKEN CONTROL, no finding about ours: the page ran at devicePixelRatio %r and the retail capture at %r" % (env["devicePixelRatio"], CASE["devicePixelRatio"]))
    width = result["fonts"]["arial16"]["password"][str(RETAIL["n"])]["scrollWidth"]
    assert width == CASE["password_scrollWidth"], (
        "under -headless a password field of %d x 'a' in Arial 16px is %r px wide (scrollWidth), and %r px on retail Firefox on Windows"
        % (RETAIL["n"], width, CASE["password_scrollWidth"]))
