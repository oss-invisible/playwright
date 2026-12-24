"""TEMPORARY probe, never merged: the largest content process after the loads of the page, before and after "Minimize memory usage" (GC and CC forced), candidate against
the modules loaded at process birth. 8 launches per arm, in turn."""
import json
import os
import statistics
import sys
import time

import psutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as base
from birth import contents

LAUNCHES = 8
LOADS = 24
REPORT = """const done = arguments[arguments.length - 1];
const pid = arguments[0];
const groups = {}, sums = {nonheap: 0};
const mgr = Cc["@mozilla.org/memory-reporter-manager;1"].getService(Ci.nsIMemoryReporterManager);
let name = "";
mgr.getReports((process, path, kind, units, amount) => {
  const m = /\\(pid[ =]*(\\d+)/.exec(process) || /pid[ =](\\d+)/.exec(process);
  if (!m || Number(m[1]) !== pid || units !== 0) return;
  name = process.replace(/\\(.*/, "").trim();
  if (path.startsWith("explicit/")) {
    if (kind === 0) sums.nonheap += amount;
    const parts = path.split("/");
    const deep = parts[1].startsWith("js-non-window") || parts[1].startsWith("heap-overhead") || parts[1].startsWith("script-preloader") || parts[1].startsWith("xpc");
    const key = parts.slice(0, deep ? 3 : 2).join("/").replace(/\\(.*?\\)/g, "");
    groups[key] = (groups[key] || 0) + amount;
  } else if (path.startsWith("js-main-runtime-gc-heap-committed/")) {
    sums.gcheap = (sums.gcheap || 0) + amount;
  } else if (path === "heap-allocated" || path === "resident-unique") {
    sums[path] = amount;
  }
}, null, () => {
  sums.explicit = sums.nonheap + (sums["heap-allocated"] || 0);
  done(JSON.stringify({name, sums, groups}));
}, null, false);"""
MINIMIZE = """const done = arguments[arguments.length - 1];
Services.obs.notifyObservers(null, "child-mmu-request");
Cc["@mozilla.org/memory-reporter-manager;1"].getService(Ci.nsIMemoryReporterManager).minimizeMemoryUsage(() => done("ok"));"""
MB = 1048576.0


def script(driver, body, *args):
    return driver.m.call("WebDriver:ExecuteAsyncScript", {"script": body, "args": list(args), "scriptTimeout": 60000})["value"]


def look(driver, pid):
    got = json.loads(script(driver, REPORT, pid))
    got["sums"]["uss"] = psutil.Process(pid).memory_full_info().uss
    return got


def one(binary, port, site, number):
    driver = base.Ours(sys.executable, binary, port, True)
    try:
        time.sleep(8)
        main = driver.where("-")[1]
        for n in range(LOADS):
            url = "http://127.0.0.%d:%d/page?n=%d" % (2 + (number + n) % 250, site.server.server_address[1], number + n)
            driver.open("new", url)
            time.sleep(0.8)
            driver.close("new")
            time.sleep(0.3)
        time.sleep(3)
        sizes = contents(main)
        pid = max(sizes, key=sizes.get)
        before = look(driver, pid)
        script(driver, MINIMIZE)
        time.sleep(5)
        return before, look(driver, pid), len(sizes)
    finally:
        driver.p.stdin.write(json.dumps({"do": "quit"}) + "\n")
        driver.p.stdin.flush()
        driver.p.wait(timeout=60)


def main():
    candidate = sys.argv[1]
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    site = base.Site("127.0.0.1", "0.0.0.0")
    binaries = {"candidate": candidate, "preload": os.environ["PREFF"]}
    port, number = 2860, 0
    for prelaunch in (True, False):
        os.environ["TT_PREFS"] = json.dumps({"dom.ipc.processPrelaunch.enabled": prelaunch})
        rows = {a: [] for a in binaries}
        for launch in range(LAUNCHES):
            for arm in list(binaries)[:: 1 if launch % 2 else -1]:
                port, number = port + 1, number + LOADS
                before, after, processes = one(binaries[arm], port, site, number)
                rows[arm].append((before, after))
                print("TABLE run prelaunch=%d %s launch %d | %d processes | %s | uss/gcheap/explicit before %s after %s" % (
                    prelaunch, arm, launch, processes, before["name"],
                    [round(before["sums"].get(k, 0) / MB, 1) for k in ("uss", "gcheap", "explicit")],
                    [round(after["sums"].get(k, 0) / MB, 1) for k in ("uss", "gcheap", "explicit")]), flush=True)
        for when, at in (("before", 0), ("after", 1)):
            med = lambda arm, part, key: statistics.median(r[at][part].get(key, 0) for r in rows[arm]) / MB
            for key in ("uss", "gcheap", "explicit", "heap-allocated"):
                c, p = med("candidate", "sums", key), med("preload", "sums", key)
                print("TABLE mem prelaunch=%d %s minimize | %s | candidate %.1f preload %.1f diff %+.1f MB" % (prelaunch, when, key, c, p, p - c), flush=True)
            keys = {k for arm in rows for r in rows[arm] for k in r[at]["groups"]}
            diffs = sorted(((med("preload", "groups", k) - med("candidate", "groups", k), k) for k in keys), key=lambda d: -abs(d[0]))
            for diff, key in diffs[:10]:
                print("TABLE group prelaunch=%d %s minimize | %s | diff %+.2f MB" % (prelaunch, when, key, diff), flush=True)


main()
