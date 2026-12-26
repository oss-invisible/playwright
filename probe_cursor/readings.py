"""PROBE, never merged: what a page reads of the clock of the frames and of its load times, on two copies of retail Firefox 159 as a user runs it (S, S2), on ours twice (N, N2)
and on ours with the loading animations of the tabs running but not drawn (NH). One browser of each in one job, their loads in turn; nothing is judged here.

``PYTHONPATH=tests PROBE_ENGINES=<dir> python probe_cursor/readings.py <job> <out.json>``
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import engines
import pages
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _window_origin import CASES
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _Site, _load

ROUNDS = 10
ENGINES = {"N": "n", "N2": "n2", "NH": "hidden"}
RETAILS = ["S", "S2"]
NAMES = RETAILS + list(ENGINES)


class Arm:
    def __init__(self, key):
        self.process = subprocess.Popen([sys.executable, "-u", str(Path(__file__).with_name("readings_arm.py"))], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8", env=engines.environment(os.environ["PROBE_ENGINES"], key))
        self.answer()

    def answer(self):
        for line in self.process.stdout:
            if line.startswith("ARM "):
                return json.loads(line[4:])
            sys.stderr.write(line)
        raise RuntimeError("the arm ended with %r" % self.process.wait())

    def ask(self, **what):
        self.process.stdin.write(json.dumps(what) + "\n")
        self.process.stdin.flush()
        return self.answer()

    def close(self):
        self.process.stdin.close()
        self.process.wait(120)


def retail_page(driver, url):
    driver.goto(url)
    deadline = time.monotonic() + 120
    while not driver.eval("window.out.done"):
        assert time.monotonic() < deadline, "the page did not finish"
        time.sleep(0.5)
    out = driver.eval("window.out")
    driver.goto("about:blank")
    return out


def main(job, out):
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    base = pages.serve()
    record = {"job": job, "loads": {name: {"asks": [], "cadence": [], "long_new": [], "long_same": [], "still": []} for name in NAMES}, "prefs": {}}
    started = time.monotonic()
    with _Site() as site:
        def session():
            return RetailSession(retail_executable(), CASES[CASE][0], prefs={"remote.prefs.recommended": False, "ui.prefersReducedMotion": 0})

        with session() as first, session() as second:
            retails = {"S": RetailDriver(first), "S2": RetailDriver(second)}
            for name, retail in retails.items():
                record["prefs"][name] = retail.chrome.script(
                    "return JSON.stringify({recommended: Services.prefs.getBoolPref('remote.prefs.recommended', true), reducedMotion: Services.prefs.getIntPref('ui.prefersReducedMotion', -1),"
                    " frameRate: Services.prefs.getIntPref('layout.frame_rate', -1)});")
            print("retail prefs %r" % record["prefs"], flush=True)
            if os.name == "nt":  # both on the job's desktop: the second window is moved so that it never covers the whole of the first (a covered retail stops drawing)
                where = "if (window.windowState == window.STATE_MAXIMIZED) window.restore(); window.moveTo(%d, 0); return JSON.stringify([window.screenX, window.screenY, window.outerWidth, window.outerHeight]);"
                record["geometry"] = {name: retails[name].chrome.script(where % x) for name, x in (("S", 0), ("S2", 300))}
                print("retail windows %r" % record["geometry"], flush=True)
            arms = {name: Arm(key) for name, key in ENGINES.items()}
            print("the arms are up after %.0f s" % (time.monotonic() - started), flush=True)

            def take(name, what, url, same_page=None):
                if name in RETAILS:
                    if what == "long":
                        return _load(site, retails[name], same_page, False)["times"]
                    return retail_page(retails[name], url)
                if what == "long":
                    return arms[name].ask(what="long", url=url, same_page=same_page)
                return arms[name].ask(what="page", url=url)

            for round_ in range(ROUNDS):
                shift = (round_ + job) % len(NAMES)
                order = NAMES[shift:] + NAMES[:shift]
                if (round_ // len(NAMES)) % 2:
                    order = order[::-1]
                for name in order:
                    loads = record["loads"][name]
                    loads["asks"].append(take(name, "page", base + "/asks?slow=3000&after=1500"))
                    loads["cadence"].append(take(name, "page", base + "/cadence?slow=1500&after=1500"))
                    loads["long_new"].append(take(name, "long", site.url("/page"), False))
                    loads["long_same"].append(take(name, "long", site.url("/page"), True))
                print("round %d of %d after %.0f s" % (round_ + 1, ROUNDS, time.monotonic() - started), flush=True)
            for name in NAMES[job % len(NAMES):] + NAMES[:job % len(NAMES)]:
                record["loads"][name]["still"].append(take(name, "page", base + "/asks?slow=0&after=24000"))
            print("the still pages after %.0f s" % (time.monotonic() - started), flush=True)
            for arm in arms.values():
                arm.close()
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(record), encoding="utf-8")


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
