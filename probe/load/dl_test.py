"""A measure, copied to tests/ by the job that runs it: 30 downloads by click on many browsers of one loop, ours or stock
(``PROBE_SIDE``), and for each one where its time went. Only numbers are printed."""
from __future__ import annotations

import asyncio
import contextlib
import importlib
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import _reference_profile
from _stock_twin import OwnDisplay

pytestmark = [pytest.mark.e2e, pytest.mark.timeout(1200)]
BROWSERS = 6
CYCLES = 5
WAIT = 180000


def test_downloads_under_load(firefox_binary, tmp_path):
    side = os.environ["PROBE_SIDE"]
    turn = os.environ["PROBE_TURN"]
    log = tmp_path / "site.log"
    log.touch()
    site = subprocess.Popen([sys.executable, str(Path(__file__).resolve().parents[1] / "probe" / "load" / "site.py"), str(log)],
                            stdout=subprocess.PIPE, text=True)
    base = "http://127.0.0.1:%d" % int(site.stdout.readline())
    records, errors = {}, []

    async def cycle(browser, number):
        record = records[number] = {}
        step = "context"
        try:
            context = await browser.new_context()
            await context.route("**/again*", lambda route: route.continue_())
            page = await context.new_page()
            step, began = "goto", time.time()
            await page.goto(base + "/?c=%d" % number, timeout=WAIT)
            await page.goto(base + "/again?c=%d" % number, timeout=WAIT)
            record["goto"] = time.time() - began
            step = "selector"
            await page.wait_for_selector("body[data-data]", timeout=WAIT)
            page.on("download", lambda download: record.setdefault("event", time.time()))
            step = "download"
            record["start"] = time.time()
            async with page.expect_download(timeout=WAIT) as download:
                await page.click("#dl", timeout=WAIT)
                record["clicked"] = time.time()
            value = await download.value
            step = "path"
            await value.path()
            record["path"] = time.time()
            step = "popup"
            async with page.expect_popup(timeout=WAIT) as popup:
                await page.focus("#open")
                await page.keyboard.press("Enter")
            await (await popup.value).close()
            await context.close()
        except Exception as error:
            errors.append((number, step, type(error).__name__, str(error).splitlines()[0][:160]))

    @contextlib.asynccontextmanager
    async def launched():
        if side == "ours":
            from invisible_playwright.async_api import InvisiblePlaywright

            async with InvisiblePlaywright(seed=20260723, binary_path=firefox_binary, headless=True) as browser:
                yield browser
        else:
            async_api = importlib.import_module("playwright.async_api")
            with OwnDisplay() as display:
                async with async_api.async_playwright() as playwright:
                    browser = await playwright.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=_reference_profile.prefs())
                    try:
                        yield browser
                    finally:
                        await browser.close()

    async def one(index):
        async with launched() as browser:
            await asyncio.gather(*(cycle(browser, index * CYCLES + turn_of) for turn_of in range(CYCLES)))

    async def many():
        await asyncio.gather(*(one(index) for index in range(BROWSERS)))

    began = time.time()
    try:
        asyncio.run(many())
    finally:
        site.kill()
        site.wait()

    served = {}
    for line in log.read_text().splitlines():
        arrived, written, query = line.split()
        served[int(query[2:])] = (float(arrived), float(written))
    parts = {"goto": [], "click": [], "to_request": [], "to_answer": [], "to_event": [], "to_path": []}
    lost = 0
    for number, record in sorted(records.items()):
        row = {"goto": record.get("goto")}
        if "start" in record:
            start = record["start"]
            row["click"] = record["clicked"] - start if "clicked" in record else None
            if number in served:
                arrived, written = served[number]
                row["to_request"], row["to_answer"] = arrived - start, written - arrived
                if "event" in record:
                    row["to_event"] = record["event"] - written
                    if "path" in record:
                        row["to_path"] = record["path"] - record["event"]
            if "event" not in record:
                lost += 1
                print("DL %s %s NOEVENT cycle=%d request=%s clicked=%s" % (side, turn, number, number in served, "clicked" in record))
        for key, value in row.items():
            if value is not None:
                parts[key].append(value)
        if any(value is not None and value > 10 for key, value in row.items() if key != "goto"):
            print("DL %s %s SLOW cycle=%d %s" % (side, turn, number, " ".join("%s=%.1f" % (k, v) for k, v in row.items() if v is not None)))
    for error in errors:
        print("DL %s %s ERROR cycle=%d step=%s %s: %s" % ((side, turn) + error))
    print("DL %s %s SUM downloads=%d served=%d noevent=%d errors=%d seconds=%.0f %s" % (
        side, turn, sum(1 for r in records.values() if "start" in r), len(served), lost, len(errors), time.time() - began,
        " ".join("%s_max=%.1f" % (key, max(values)) for key, values in parts.items() if values)))
