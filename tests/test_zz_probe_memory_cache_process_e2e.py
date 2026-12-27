"""Probe, never merged: which content process loads the sheet of the second document, and what decides it.

Per variant: whether the client is told of sheet.css on /two, and what the CSS loader of each process logs for it. The
test always fails, so that its summary is in the job log.
"""
from __future__ import annotations

import glob
import os
import re

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import OwnDisplay, stock_client
from test_a_sheet_from_the_memory_cache_is_told_as_on_stock_e2e import _told

pytestmark = pytest.mark.e2e

VARIANTS = (
    ("ours-as-is", "ours", {}),
    ("ours-no-bfcache-in-parent", "ours", {"fission.bfcacheInParent": False}),
    ("ours-one-web-process", "ours", {"dom.ipc.processCount.webIsolated": 1}),
    ("stock-as-is", "stock", {}),
    ("stock-bfcache-in-parent", "stock", {"fission.bfcacheInParent": True}),
)


def _loads(log_base):
    """Per process that asked its CSS loader for the sheet: what the loader answered, in order."""
    out = []
    for path in sorted(glob.glob(log_base + "*")):
        with open(path, errors="replace") as handle:
            lines = handle.read().splitlines()
        answers = []
        for index, line in enumerate(lines):
            if "CreateSheet(" not in line or "sheet.css" not in line:
                continue
            who = re.search(r"\[(\w+ \d+)", line)
            found = next((l for l in lines[index + 1:index + 12] if "Hit cache" in l or "Needs parser" in l), "")
            answers.append("%s:%s" % (who.group(1) if who else "?",
                                      "cache " + found.split("state:")[-1].strip() if "Hit" in found else "parser"))
        if answers:
            out.append(" ".join(answers))
    return out


def test_probe_memory_cache_process(firefox_binary, tmp_path, monkeypatch):
    from invisible_playwright import InvisiblePlaywright

    summary = []
    for name, who, prefs in VARIANTS:
        directory = tmp_path / name
        directory.mkdir()
        log_base = str(directory / "moz")
        monkeypatch.setenv("MOZ_LOG", "nsCSSLoader:4")
        monkeypatch.setenv("MOZ_LOG_FILE", log_base)

        if who == "ours":
            with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, extra_prefs=prefs) as browser:
                record = _told(browser)
        else:
            def on_stock():
                with stock_client()() as p, OwnDisplay() as display:
                    browser = p.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=prefs)
                    try:
                        return _told(browser)
                    finally:
                        browser.close()

            record = in_a_thread_of_its_own(on_stock)
        summary.append("%s told_two=%s loads=%s" % (name, "/sheet.css" in record["/two"]["told"], _loads(log_base)))
    pytest.fail("PROBE\n" + "\n".join(summary))
