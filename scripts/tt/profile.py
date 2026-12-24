"""TEMPORARY probe, never merged: a Gecko profile of retail and of the candidate while the long page loads; what the content main thread does between responseEnd and
domContentLoadedEventEnd, and between responseEnd and loadEventEnd.

    python scripts/tt/profile.py <candidate binary> <folder>"""
import collections
import gzip
import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as base
from _retail_reference import RetailSession, retail_executable
from _stock_twin import RETAIL_FOCUS_PREFS

N = 25
STAMPS = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return [performance.timeOrigin + n.responseEnd, performance.timeOrigin + n.domContentLoadedEventEnd, performance.timeOrigin + n.loadEventEnd]; })()"""
START = """Services.profiler.StartProfiler(16 * 1024 * 1024, 0.5, ["js", "stackwalk", "cpu"], ["GeckoMain"]); return true;"""
DUMP = """const done = arguments[arguments.length - 1];
Services.profiler.dumpProfileToFileAsync(arguments[0]).then(() => { Services.profiler.StopProfiler(); done("ok"); }, e => done(String(e)));"""


def chrome(driver, script, args=(), how="WebDriver:ExecuteScript"):
    params = {"script": script, "args": list(args)}
    if isinstance(driver, base.Retail):
        return driver.s.call("chrome", how, params)["value"]
    return driver.m.call(how, params)["value"]


def stamps(driver, name):
    if isinstance(driver, base.Retail):
        driver.switch(driver.handles[name])
        return json.loads(driver.s.call("content", "WebDriver:ExecuteScript", {"script": "return JSON.stringify(%s);" % STAMPS, "args": []})["value"])
    return driver.send(do="stamps", page=name)


def record(label, driver, arm, folder):
    site = base.Site("127.0.0.1" if arm == "new" else "localhost")
    if arm == "same":
        driver.open("held", site.url(0))
        time.sleep(2.3)
    time.sleep(3)
    chrome(driver, START)
    time.sleep(1)
    loads = []
    for n in range(1, N + 1):
        name = "new" if arm == "new" else "held"
        url = site.url(n)
        (driver.open if arm == "new" else driver.goto)(name, url)
        time.sleep(0.6)
        loads.append({"at": stamps(driver, name), "pid": driver.where(url)[0]})
        if arm == "new":
            driver.close(name)
        time.sleep(0.4)
    path = os.path.join(folder, "%s-%s.json" % (label, arm))
    answer = chrome(driver, DUMP, [path], "WebDriver:ExecuteAsyncScript")
    assert answer == "ok", answer
    if arm == "same":
        driver.close("held")
    return path, loads


def processes(profile):
    yield profile
    for child in profile.get("processes", []):
        yield from processes(child)


def column(table):
    return {k: i for k, i in table["schema"].items()}


def analyse(label, arm, path, loads, end):
    with open(path, "rb") as fh:
        blob = fh.read()
    profile = json.loads(gzip.decompress(blob) if blob[:2] == b"\x1f\x8b" else blob)
    content = {}
    parent = None
    for p in processes(profile):
        for th in p.get("threads", []):
            if th.get("name") == "GeckoMain":
                if th.get("processType") == "default":
                    parent = (p["meta"]["startTime"], th, p)
                content[int(th["pid"])] = (p["meta"]["startTime"], th, p)
    totals = collections.defaultdict(collections.Counter)
    spans, found = [], 0
    for load in loads:
        start, stop = load["at"][0], load["at"][end]
        spans.append(stop - start)
        for who, entry in (("content", content.get(load["pid"])), ("parent", parent)):
            if not entry:
                continue
            origin, th, _ = entry
            found += who == "content"
            strings = th["stringTable"]
            s, st, fr, mk = column(th["samples"]), column(th["stackTable"]), column(th["frameTable"]), column(th["markers"])
            a, b = start - origin, stop - origin
            for row in th["samples"]["data"]:
                if not a <= row[s["time"]] <= b:
                    continue
                totals[who, "n"]["samples"] += 1
                if "threadCPUDelta" in s and len(row) > s["threadCPUDelta"] and row[s["threadCPUDelta"]]:
                    totals[who, "n"]["cpu"] += row[s["threadCPUDelta"]]
                stack, seen, leaf = row[s["stack"]], set(), None
                while stack is not None:
                    node = th["stackTable"]["data"][stack]
                    text = strings[th["frameTable"]["data"][node[st["frame"]]][fr["location"]]]
                    if not text.startswith("0x"):
                        leaf = leaf or text
                        seen.add(text)
                    stack = node[st["prefix"]]
                for text in seen:
                    totals[who, "stack"][text] += 1
                totals[who, "leaf"][leaf] += 1
                for text in seen:
                    if "juggler" in text.lower():
                        totals[who, "juggler"][text] += 1
            for row in th["markers"]["data"]:
                begin = row[mk["startTime"]] if row[mk["startTime"]] is not None else row[mk["endTime"]]
                if a <= begin <= b:
                    stop_at = row[mk["endTime"]] or begin
                    key = strings[row[mk["name"]]]
                    data = row[mk["data"]] if len(row) > mk["data"] else None
                    if isinstance(data, dict) and data.get("eventType"):
                        key += " " + data["eventType"]
                    totals[who, "markers"][key] += 1
                    totals[who, "markerms"][key] += max(0.0, min(stop_at, b) - begin)
    units = profile["meta"].get("sampleUnits", {}).get("threadCPUDelta")
    what = "%s %s to %s" % (label, arm, "DCL" if end == 1 else "load")
    print("PROF == %s: %d loads, span median %.1f ms, content thread found %d, cpu unit %s" % (what, len(loads), statistics.median(spans), found, units))
    for who in ("content", "parent"):
        print("PROF %s | %s | samples/load %.1f cpu/load %.0f" % (what, who, totals[who, "n"]["samples"] / len(loads), totals[who, "n"]["cpu"] / len(loads)))
        for kind, top in (("juggler", 15), ("stack", 30), ("leaf", 12), ("markers", 30)):
            for text, count in totals[who, kind].most_common(top):
                extra = " %.2f ms/load" % (totals[who, "markerms"][text] / len(loads)) if kind == "markers" else ""
                print("PROF %s | %s | %s | %.2f per load%s | %s" % (what, who, kind, count / len(loads), extra, str(text)[:200]))


def main():
    candidate, folder = sys.argv[1:3]
    os.makedirs(folder, exist_ok=True)
    folder = os.path.abspath(folder)
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    results = []
    with RetailSession(retail_executable(), 1.0, prefs=RETAIL_FOCUS_PREFS) as session:
        for arm in ("same", "new"):
            results.append(("retail", arm) + record("retail", base.Retail(session, "tab" if arm == "same" else "window"), arm, folder))
    cand = base.Ours(sys.executable, candidate, 2841, True)
    for arm in ("same", "new"):
        results.append(("candidate", arm) + record("candidate", cand, arm, folder))
    cand.p.stdin.write(json.dumps({"do": "quit"}) + "\n")
    cand.p.stdin.flush()
    cand.p.wait(timeout=60)
    for label, arm, path, loads in results:
        for end in (1, 2):
            try:
                analyse(label, arm, path, loads, end)
            except Exception as exc:        # noqa: BLE001
                print("PROF ERROR %s %s %r" % (label, arm, exc))


main()
