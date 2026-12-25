"""PROBE, not for any line: the cycle of test_browsers_of_one_loop_finish_every_action repeated, with the outcome of every cycle counted.

PROBE_ARM: A = the test as it is; B = the same with the hang monitor channel off; C = the download before the popup.
The page records the events it receives (passive listeners, in every arm) and is read only after a failure.
"""
from __future__ import annotations

import asyncio
import json
import os
import time

import psutil
import pytest

import _load

pytestmark = pytest.mark.e2e

BROWSERS = 6
CYCLES = 5
ARM = os.environ.get("PROBE_ARM", "A")
BUDGET_S = float(os.environ.get("PROBE_BUDGET_S", "360"))
OUT = os.environ.get("PROBE_OUT", "probe-out.jsonl")
STARTED = time.monotonic()

_load.PAGE = _load.PAGE + (b"<script>window.seen=[];for(const t of ['mousemove','mousedown','mouseup','click','visibilitychange'])"
                           b"addEventListener(t,()=>window.seen.push(t+' '+Math.round(performance.now())+(t==='visibilitychange'?' '+document.visibilityState:'')),true);</script>")

_STATE = """async () => { const at = Math.round(performance.now()); const vis = document.visibilityState; const gaps = []; let last = performance.now();
for (let i = 0; i < 2; i++) { const shown = await Promise.race([new Promise(r => requestAnimationFrame(() => r(true))), new Promise(r => setTimeout(() => r(false), 9000))]);
const now = performance.now(); gaps.push((shown ? '' : 'noframe>') + Math.round(now - last)); last = now; }
return {at, vis, focus: document.hasFocus(), rafGaps: gaps, seen: (window.seen || []).slice(-14)}; }"""


def _write(record):
    with open(OUT, "a", encoding="utf-8") as out:
        out.write(json.dumps(record) + "\n")


def _pref_in_profile():
    for process in psutil.Process().children(recursive=True):
        try:
            argv = process.cmdline()
        except psutil.Error:
            continue
        for flag, value in zip(argv, argv[1:]):
            if flag == "-profile":
                for name in ("user.js", "prefs.js"):
                    path = os.path.join(value, name)
                    if os.path.exists(path):
                        with open(path, encoding="utf-8", errors="replace") as prefs:
                            found = [line.strip() for line in prefs if "processHangMonitor" in line]
                        if found:
                            return "%s: %s" % (name, found[0])
                return "profile read, pref not written"
    return "no profile found"


@pytest.mark.parametrize("round_", range(80))
def test_probe_round(firefox_binary, round_):
    if time.monotonic() - STARTED > BUDGET_S:
        pytest.skip("budget spent")

    from invisible_playwright.async_api import InvisiblePlaywright

    extra = {"dom.ipc.processHangMonitor": False} if ARM == "B" else None
    cycles = []

    async def cycle(browser, base):
        out = {"ok": False, "stage": "new_context", "click_s": None}
        began = time.monotonic()
        page = None
        context = await browser.new_context()
        try:
            await context.route("**/again*", lambda route: route.continue_())
            page = await context.new_page()
            out["stage"] = "goto1"
            await page.goto(base + "/")
            out["stage"] = "goto2"
            await page.goto(base + "/again")
            out["stage"] = "wait_selector"
            await page.wait_for_selector("body[data-data]")

            async def popup_part():
                out["stage"] = "popup"
                async with page.expect_popup() as popup:
                    await page.focus("#open")
                    await page.keyboard.press("Enter")
                out["stage"] = "popup_close"
                await (await popup.value).close()

            async def download_part():
                out["stage"] = "download"
                async with page.expect_download() as download:
                    clicked = time.monotonic()
                    await page.click("#dl")
                    out["click_s"] = round(time.monotonic() - clicked, 3)
                out["stage"] = "download_path"
                await (await download.value).path()

            for part in ((download_part, popup_part) if ARM == "C" else (popup_part, download_part)):
                await part()
            out["stage"] = "context_close"
            await context.close()
            out["ok"] = True
        except Exception as error:
            out["error"] = str(error)[:200]
            out["failed_after_s"] = round(time.monotonic() - began, 1)
            if page is not None:
                try:
                    out["state"] = await asyncio.wait_for(page.evaluate(_STATE), 30)
                except Exception as again:
                    out["state"] = "unreadable: " + str(again)[:150]
            try:
                await asyncio.wait_for(context.close(), 30)
            except Exception:
                pass
        out["cycle_s"] = round(time.monotonic() - began, 2)
        cycles.append(out)

    async def one(base, first):
        async with InvisiblePlaywright(seed=20260723, binary_path=firefox_binary, headless=True, extra_prefs=extra) as browser:
            if first and round_ == 0:
                _write({"pref": _pref_in_profile()})
            await asyncio.gather(*(cycle(browser, base) for _ in range(CYCLES)))

    async def many(base):
        await asyncio.gather(*(one(base, index == 0) for index in range(BROWSERS)))

    started = time.monotonic()
    error = None
    try:
        with _load.Site() as base:
            asyncio.run(many(base))
    except Exception as whole:
        error = str(whole)[:300]
    _write({"round": round_, "s": round(time.monotonic() - started, 1), "cycles": cycles, "error": error})
