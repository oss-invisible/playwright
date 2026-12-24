"""Probe (not for merge): the goto of the many-browsers loop that passes 30 s: late or never, and which event is missing."""
import asyncio
import os
import sys
import time

import psutil

import _load
from test_load_of_many_browsers_e2e import BROWSERS, CYCLES

ROUNDS = 6


def log(*what):
    print("%8.1f" % time.monotonic(), *what, flush=True)


async def cycle(browser, base, tag, bad):
    context = await browser.new_context()
    await context.route("**/again*", lambda route: route.continue_())
    page = await context.new_page()
    seen, start = [], time.monotonic()

    def note(what):
        seen.append("%.2f %s" % (time.monotonic() - start, what))

    for event in ("request", "response", "requestfinished", "requestfailed"):
        page.on(event, lambda value, event=event: note("%s %s" % (event, getattr(value, "url", "")[-20:])))
    page.on("framenavigated", lambda frame: note("navigated " + frame.url[-20:]))
    page.on("domcontentloaded", lambda _: note("domcontentloaded"))
    page.on("load", lambda _: note("load"))
    page.on("crash", lambda _: note("crash"))
    for path in ("/", "/again"):
        seen.clear()
        start = time.monotonic()
        try:
            await page.goto(base + path, timeout=30000)
        except Exception as error:
            bad.append(tag)
            log(tag, "goto", path, "FAILED", str(error).split("\n")[0])
            log(tag, "events so far", seen)
            try:
                await page.wait_for_load_state("load", timeout=120000)
                await asyncio.sleep(1)
            except Exception as late:
                log(tag, "no load in 120 s more:", str(late).split("\n")[0])
            log(tag, "events after", seen)
            try:
                log(tag, "page answers", await asyncio.wait_for(page.evaluate("[location.href, document.readyState]"), 20))
            except Exception as dead:
                log(tag, "page does not answer:", type(dead).__name__)
            for proc in psutil.Process().children(recursive=True):
                try:
                    if "firefox" in proc.name().lower():
                        log(tag, "pid", proc.pid, "threads", proc.num_threads(), "cpu", tuple(proc.cpu_times())[:2], proc.cmdline()[-1][-30:])
                except psutil.Error:
                    pass
            break
    await context.close()


async def main():
    from invisible_playwright.async_api import InvisiblePlaywright

    binary = os.environ["INVPW_BINARY_PATH"]
    bad = []

    async def one(base, round_, number):
        async with InvisiblePlaywright(seed=20260723, binary_path=binary, headless=True) as browser:
            await asyncio.gather(*(cycle(browser, base, "r%d b%d c%d" % (round_, number, i), bad) for i in range(CYCLES)))

    with _load.Site() as base:
        for round_ in range(ROUNDS):
            began = time.monotonic()
            await asyncio.gather(*(one(base, round_, number) for number in range(BROWSERS)), return_exceptions=False)
            log("round", round_, "took %.0f s, failed so far %d" % (time.monotonic() - began, len(bad)))
            if bad:
                break


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
