"""Probe, never merged: which preferences that empty the style sheet cache does the browser write by itself, and when
does the Mozilla list update end. The test always fails, so that its lines are in the job log."""
from __future__ import annotations

import pathlib
import re
import time

import pytest
from test_a_sheet_from_the_memory_cache_is_told_as_on_stock_e2e import _server

pytestmark = pytest.mark.e2e

WATCHED = re.compile(r'user_pref\("((?:layout\.css\.|urlclassifier\.|privacy\.trackingprotection\.|browser\.safebrowsing\.provider\.mozilla\.|browser\.contentblocking\.)[^"]*)", (.*)\);')


def _watched(path):
    if not path.exists():
        return {}
    return dict(WATCHED.findall(path.read_text(encoding="utf-8", errors="replace")))


def test_probe_memory_cache_process(firefox_binary, tmp_path):
    from invisible_playwright import InvisiblePlaywright

    profile = tmp_path / "profile"
    launched = time.time()
    with _server() as server:
        origin = "http://127.0.0.1:%d" % server.server_port
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, profile_dir=profile) as context:
            events = []
            context.on("request", lambda request: events.append(request.url.replace(origin, "")))
            page = context.new_page()
            told = {}
            for path in ("/one", "/two"):
                del events[:]
                page.goto(origin + path, wait_until="networkidle")
                told[path] = ("/sheet.css" in events, round(time.time() - launched, 1))
            time.sleep(75)
    asked, written = _watched(profile / "user.js"), _watched(profile / "prefs.js")
    mine = {name: value for name, value in written.items() if asked.get(name) != value}
    lines = ["PROBELINE launched=%d told=%r user_js=%d" % (launched, told, len(asked))]
    lines += ["PROBEPREF %s = %s" % (name, mine[name][:60]) for name in sorted(mine)]
    pytest.fail("\n".join(lines))
