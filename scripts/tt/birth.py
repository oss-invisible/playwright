"""TEMPORARY probe, never merged: what loading the content modules at process birth costs. Memory per content process, and navigationStart to responseEnd and to
DOMContentLoaded of the first load of a process, born on demand (prelaunch off) or preallocated."""
import json
import os
import statistics
import sys
import time

import psutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as base

N = 24


def contents(main):
    out = {}
    for p in psutil.Process(main).children(recursive=True):
        try:
            line = p.cmdline()
            if "-contentproc" in line and line[-1] == "tab":
                out[p.pid] = p.memory_full_info().uss / 1048576
        except psutil.Error:
            pass
    return out


def main():
    candidate = sys.argv[1]
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    site = base.Site("127.0.0.1", "0.0.0.0")
    port = site.server.server_address[1]
    number = 0
    for prelaunch in (True, False):
        os.environ["TT_PREFS"] = json.dumps({"dom.ipc.processPrelaunch.enabled": prelaunch})
        arms = {"candidate": base.Ours(sys.executable, candidate, 2841 + 10 * prelaunch, True),
                "preload": base.Ours(sys.executable, os.environ["PREFF"], 2842 + 10 * prelaunch, True)}
        time.sleep(8)
        mains = {a: d.where("-")[1] for a, d in arms.items()}
        for arm, driver in arms.items():
            idle = contents(mains[arm])
            print("TABLE mem prelaunch=%d %s | at start, before any new page | %d processes | uss MB %s" % (prelaunch, arm, len(idle), sorted(round(v, 1) for v in idle.values())), flush=True)
        rows = {a: [] for a in arms}
        for n in range(N):
            number += 1
            for arm in list(arms)[:: 1 if n % 2 else -1]:
                driver = arms[arm]
                url = "http://127.0.0.%d:%d/page?n=%d" % (2 + number % 250, port, number)
                t0 = time.time()
                driver.open("new", url)
                time.sleep(1.5)
                at = driver.send(do="times", page="new")
                pid = driver.where(url)[0]
                uss = contents(mains[arm]).get(pid)
                born = psutil.Process(pid).create_time() >= t0 - 0.05
                rows[arm].append((at[0], at[1], at[2], born, uss))
                driver.close("new")
                time.sleep(0.5)
        for arm, mine in rows.items():
            med = lambda k, keep: round(statistics.median(r[k] for r in keep), 1) if keep else None
            for born in (True, False):
                keep = [r for r in mine if r[3] == born]
                if keep:
                    print("TABLE birth prelaunch=%d %s born=%d | n %d | start to responseEnd %s | to DCL %s | to load %s | uss MB %s" % (
                        prelaunch, arm, born, len(keep), med(0, keep), med(1, keep), med(2, keep), med(4, keep)), flush=True)
            after = contents(mains[arm])
            print("TABLE mem prelaunch=%d %s | at the end | %d processes | uss MB %s | total %.1f" % (prelaunch, arm, len(after), sorted(round(v, 1) for v in after.values()), sum(after.values())), flush=True)
        for d in arms.values():
            d.p.stdin.write(json.dumps({"do": "quit"}) + "\n")
            d.p.stdin.flush()
            d.p.wait(timeout=60)


main()
