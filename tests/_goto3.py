"""Probe (not for merge): the many-browsers loop, stock, the published 77.65.2 and the candidate in turns on one server, time by phase."""
import asyncio
import json
import os
import statistics
import subprocess
import sys
import time

BROWSERS, CYCLES, TURNS = 6, 5, 4
ARMS = ("stock", "v77", "cand")
PHASES = ("launch", "new_context", "goto", "load")


async def cycle(browser, base, took, failed):
    began = time.monotonic()
    context = await browser.new_context()
    await context.route("**/again*", lambda route: route.continue_())
    page = await context.new_page()
    took["new_context"].append(time.monotonic() - began)
    for path in ("/", "/again"):
        try:
            began = time.monotonic()
            await page.goto(base + path, wait_until="commit", timeout=60000)
            took["goto"].append(time.monotonic() - began)
            began = time.monotonic()
            await page.wait_for_load_state("load", timeout=60000)
            took["load"].append(time.monotonic() - began)
        except Exception as error:
            failed.append("%s %s" % (path, str(error).split("\n")[0][:200]))
            break
    await context.close()


async def arm(name, base):
    took, failed = {phase: [] for phase in PHASES}, []

    async def cycles(browser, began):
        took["launch"].append(time.monotonic() - began)
        await asyncio.gather(*(cycle(browser, base, took, failed) for _ in range(CYCLES)))

    async def one():
        began = time.monotonic()
        if name == "stock":
            from playwright.async_api import async_playwright

            async with async_playwright() as playwright:
                browser = await playwright.firefox.launch(headless=False)
                try:
                    await cycles(browser, began)
                finally:
                    await browser.close()
        else:
            from invisible_playwright.async_api import InvisiblePlaywright

            extra = {"binary_path": os.environ["INVPW_BINARY_PATH"]} if name == "cand" else {}
            async with InvisiblePlaywright(seed=20260723, headless=True, **extra) as browser:
                await cycles(browser, began)

    began = time.monotonic()
    await asyncio.gather(*(one() for _ in range(BROWSERS)))
    print("JSON " + json.dumps({"wall": time.monotonic() - began, "took": took, "failed": failed}), flush=True)


def main():
    import _load

    pythons = {"stock": sys.executable, "cand": sys.executable, "v77": os.environ["PY77"]}
    total = {name: {phase: [] for phase in PHASES} for name in ARMS}
    walls = {name: [] for name in ARMS}
    with _load.Site() as base:
        for turn in range(TURNS):
            for name in ARMS[turn % 3:] + ARMS[:turn % 3]:
                env = dict(os.environ)
                if name == "v77":
                    for key in ("INVISIBLE_SEAL_FILE", "INVISIBLE_CORE_PIN", "INVPW_BINARY_PATH", "STEALTHFOX_E2E_BINARY", "PYTHONPATH"):
                        env.pop(key, None)
                run = subprocess.run([pythons[name], __file__, name, base], env=env, capture_output=True, text=True, timeout=600)
                lines = [line for line in run.stdout.splitlines() if line.startswith("JSON ")]
                if not lines:
                    print("TURN", turn, name, "NO RESULT, exit", run.returncode, run.stderr[-2000:], flush=True)
                    continue
                result = json.loads(lines[0][5:])
                walls[name].append(result["wall"])
                parts = []
                for phase in PHASES:
                    values = result["took"][phase]
                    total[name][phase] += values
                    if values:
                        parts.append("%s %.2f/%.2f" % (phase, statistics.median(values), max(values)))
                print("TURN", turn, name, "wall %.1f s, failed %d," % (result["wall"], len(result["failed"])), ", ".join(parts),
                      result["failed"][:3], flush=True)
    for name in ARMS:
        print("TOTAL", name, "wall median %.1f s;" % (statistics.median(walls[name]) if walls[name] else -1),
              ", ".join("%s median %.2f max %.2f sum %.0f n %d" % (phase, statistics.median(v), max(v), sum(v), len(v))
                        for phase, v in total[name].items() if v), flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        asyncio.run(arm(sys.argv[1], sys.argv[2]))
    else:
        main()
