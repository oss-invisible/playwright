"""Probe, never merged: when the sheet of the second document is told to the client, without any log.

Stock first, as the test does, then our browser: as launched, with the Mozilla list update off, and fifteen seconds
after the launch; two pairs of documents in each session. The test always fails, so that its line is in the job log.
"""
from __future__ import annotations

import time

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import OwnDisplay, stock_client
from test_a_sheet_from_the_memory_cache_is_told_as_on_stock_e2e import _told

pytestmark = pytest.mark.e2e

VARIANTS = (
    ("as-is", {}, 0.0),
    ("no-list-update", {"browser.safebrowsing.provider.mozilla.updateURL": ""}, 0.0),
    ("after-15s", {}, 15.0),
)


def test_probe_memory_cache_process(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    def on_stock():
        with stock_client()() as p, OwnDisplay() as display:
            browser = p.firefox.launch(headless=False, env=display.environ())
            try:
                return _told(browser)
            finally:
                browser.close()

    summary = ["stock=%d" % ("/sheet.css" in in_a_thread_of_its_own(on_stock)["/two"]["told"])]
    for name, prefs, wait in VARIANTS:
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, extra_prefs=prefs) as browser:
            time.sleep(wait)
            pairs = [_told(browser) for _ in range(2)]
        summary.append("%s=%s" % (name, "".join("1" if "/sheet.css" in r["/two"]["told"] else "0" for r in pairs)))
    pytest.fail("PROBELINE " + " ".join(summary))
