"""Probe F410 (never merged): the second and third rAF after a pause, against the length of the pause.

argv: arm names. Each sample is [pause asked, time since the last frame, s1 - s0, s2 - s1] in ms. Lines starting with F410 are the answer; the raw samples go to F410_OUT."""
from __future__ import annotations

import json
import os
import sys

from _fission_frames import Sites
from invisible_core._fpforge import generate_profile
from invisible_core.prefs import translate_profile_to_prefs

from invisible_playwright import InvisiblePlaywright

SEED = 1
PAGE = """<!doctype html><meta charset=utf-8><title>still</title><p>still</p>
<script>
const sleep = ms => new Promise(r => setTimeout(r, ms));
let n = 0;
const frame = () => new Promise(r => requestAnimationFrame(t => { CHANGE r(t); }));
window.run = async (count, fixed, spread) => {
  window.__out = []; window.__done = false;
  await sleep(1500);
  let last = performance.now();
  while (window.__out.length < count) {
    const asked = fixed + Math.random() * spread;
    await sleep(asked);
    const waited = performance.now() - last;
    const s = [];
    for (let k = 0; k < 3; k++) s.push(await frame());
    last = performance.now();
    window.__out.push([asked, waited, s[1] - s[0], s[2] - s[1]]);
  }
  window.__done = true;
};
</script>"""
# The still page is the page of the test as it is today; the moving one changes what it shows at every frame.
PAGES = {"still": PAGE.replace("CHANGE", ""), "moving": PAGE.replace("CHANGE", "document.querySelector('p').textContent = 'moving ' + (++n);")}

PERIOD = 1000.0 / translate_profile_to_prefs(generate_profile(SEED), timezone="America/New_York")["layout.frame_rate"]
TODAY = (80.0, 170.0)
NEW = (18 * PERIOD, 6 * PERIOD)
# name: (page, pause, browsers one after the other, samples per browser)
ARMS = {
    "a1": ("still", TODAY, 8, 60),
    "a2": ("moving", TODAY, 2, 150),
    "a3": ("moving", NEW, 1, 100),
    "fix": ("still", NEW, 2, 100),
    "old-new-still": ("still", NEW, 1, 100),
    "old-new-moving": ("moving", NEW, 1, 100),
}


def line(tag, rows):
    good = [r for r in rows if r[3] <= 1.5 * PERIOD]
    short = sum(r[3] < 0.9 * PERIOD for r in good)
    d2 = sorted(r[3] for r in good)
    print("F410 %s: short %d of %d (lost %d), d2 p05 %.2f median %.2f p95 %.2f" % (
        tag, short, len(good), len(rows) - len(good), d2[len(d2) // 20], d2[len(d2) // 2], d2[len(d2) * 19 // 20]), flush=True)


def buckets(tag, rows):
    out = {}
    for r in rows:
        if r[3] <= 1.5 * PERIOD:
            low = int(r[0] // 10) * 10
            got = out.setdefault(low, [0, 0])
            got[0] += r[3] < 0.9 * PERIOD
            got[1] += 1
    print("F410 %s by pause asked (ms: short/samples): %s" % (tag, " ".join("%d:%d/%d" % (k, v[0], v[1]) for k, v in sorted(out.items()))), flush=True)


def main():
    binary = os.environ["FF"]
    engine = os.environ["F410_ENGINE"]
    print("F410 period %.3f ms, engine %s" % (PERIOD, engine), flush=True)
    with Sites() as served:
        for name, page_html in PAGES.items():
            served.route("A", "/" + name, page_html)
        for arm in sys.argv[1:]:
            kind, (fixed, spread), browsers, count = ARMS[arm]
            count = int(os.environ.get("F410_N") or count)
            every = []
            for number in range(browsers):
                with InvisiblePlaywright(seed=SEED, headless=True, binary_path=binary) as browser:
                    page = browser.new_page()
                    page.goto(served.url("A", "/" + kind))
                    page.evaluate("([c, f, s]) => { window.run(c, f, s); }", [count, fixed, spread])
                    page.wait_for_function("window.__done === true", timeout=300_000)
                    rows = page.evaluate("window.__out")
                every.append(rows)
                line("engine %s %s browser %d" % (engine, arm, number), rows)
            flat = [r for rows in every for r in rows]
            line("engine %s %s ALL (%s page, pause %.0f+%.0f)" % (engine, arm, kind, fixed, spread), flat)
            buckets("engine %s %s" % (engine, arm), flat)
            with open(os.path.join(os.environ["F410_OUT"], "%s-%s.json" % (engine, arm)), "w") as out:
                json.dump(every, out)


if __name__ == "__main__":
    main()
