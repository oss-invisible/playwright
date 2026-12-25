"""Probe F410 (never merged): the hunt for the sessions in which the old pause gives few short intervals.

One browser after the other, each as the test opens it (seed 1, headless, the page of the test as it is), 60 samples that alternate the old pause and the new one. Sample: [old, pause asked, instant of the request, s0, s1, s2]."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from _fission_frames import Sites
from invisible_core._fpforge import generate_profile
from invisible_core.prefs import translate_profile_to_prefs

from invisible_playwright import InvisiblePlaywright

SEED = 1
SAMPLES = 60
PAGE = """<!doctype html><meta charset=utf-8><title>still</title><p>still</p>
<script>
const sleep = ms => new Promise(r => setTimeout(r, ms));
const frame = () => new Promise(r => requestAnimationFrame(r));
window.run = async (count, period) => {
  window.__out = []; window.__done = false;
  await sleep(1500);
  for (let i = 0; i < count; i++) {
    const old = i % 2 === 0;
    const asked = old ? 80 + Math.random() * 170 : (18 + Math.random() * 6) * period;
    await sleep(asked);
    const t = performance.now();
    const s = [];
    for (let k = 0; k < 3; k++) s.push(await frame());
    window.__out.push([old ? 1 : 0, asked, t, s[0], s[1], s[2]]);
  }
  window.__done = true;
};
</script>"""
# A light load: two processes, each busy 12 ms of every 20.
BUSY = "import time\nwhile True:\n    t = time.perf_counter()\n    while time.perf_counter() - t < 0.012: pass\n    time.sleep(0.008)"
PERIOD = 1000.0 / translate_profile_to_prefs(generate_profile(SEED), timezone="America/New_York")["layout.frame_rate"]


def share(rows):
    good = [r for r in rows if r[5] - r[4] <= 1.5 * PERIOD]
    return sum(r[5] - r[4] < 0.9 * PERIOD for r in good), len(good)


def main():
    job, load = os.environ["F410_JOB"], os.environ["F410_LOAD"]
    stop = min(time.time() + 8 * 60, float(os.environ["F410_END"]))
    busy = [subprocess.Popen([sys.executable, "-c", BUSY]) for _ in range(2)] if load == "1" else []
    sessions, totals, failed = [], {1: [0, 0], 0: [0, 0]}, 0
    lowest, good_sessions = 1.0, 0

    def summary():
        print("F410SUM job=%s load=%s sessions=%d good=%d failed=%d old=%d/%d new=%d/%d lowest_old=%.2f" % (
            job, load, len(sessions), good_sessions, failed, totals[1][0], totals[1][1], totals[0][0], totals[0][1], lowest), flush=True)

    try:
        with Sites() as served:
            served.route("A", "/still", PAGE)
            while time.time() < stop - 30:
                try:
                    with InvisiblePlaywright(seed=SEED, headless=True, binary_path=os.environ["FF"]) as browser:
                        page = browser.new_page()
                        page.goto(served.url("A", "/still"))
                        page.evaluate("([c, p]) => { window.run(c, p); }", [SAMPLES, PERIOD])
                        page.wait_for_function("window.__done === true", timeout=60_000)
                        rows = page.evaluate("window.__out")
                except Exception as error:  # a failed launch must not lose the sessions already read
                    failed += 1
                    print("F410ERR job=%s %s" % (job, str(error).splitlines()[0][:150]), flush=True)
                    continue
                number = len(sessions)
                sessions.append(rows)
                old = [r for r in rows if r[0] == 1]
                new = [r for r in rows if r[0] == 0]
                (a, b), (c, d) = share(old), share(new)
                for key, (x, y) in ((1, (a, b)), (0, (c, d))):
                    totals[key][0] += x
                    totals[key][1] += y
                lowest = min(lowest, a / b if b else 1.0)
                if b and a / b < 0.65:
                    good_sessions += 1
                    buckets = {}
                    for r in old:
                        if r[5] - r[4] <= 1.5 * PERIOD:
                            got = buckets.setdefault(int((r[1] - 80) // 20) * 20 + 80, [0, 0])
                            got[0] += r[5] - r[4] < 0.9 * PERIOD
                            got[1] += 1
                    print("F410GOOD job=%s load=%s s=%d old=%d/%d new=%d/%d old_by_pause %s" % (
                        job, load, number, a, b, c, d, " ".join("%d:%d/%d" % (k, v[0], v[1]) for k, v in sorted(buckets.items()))), flush=True)
                with open(os.path.join(os.environ["F410_OUT"], "hunt-%s.json" % job), "w") as out:
                    json.dump({"load": load, "period": PERIOD, "sessions": sessions}, out)
                if len(sessions) % 8 == 0:
                    summary()
    finally:
        for process in busy:
            process.kill()
        summary()


if __name__ == "__main__":
    main()
