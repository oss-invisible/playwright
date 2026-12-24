"""TEMPORARY probe: the stalls of every part of a run, as one table, and the main-thread stacks of the parent."""
import collections
import json
import pathlib
import subprocess
import sys

art, walker, symbols = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
stalls, dead, wmnull_alive = [], [], []

for part in sorted(art.glob("probe-*"), key=lambda p: int(p.name.split("-")[1])):
    err = part / "watchdog.err"
    died = err.exists() and "Traceback" in err.read_text(errors="replace")
    if died:
        dead.append(part.name)
    log = part / "watchdog" / "watchdog.jsonl"
    rows = []
    for line in log.read_text(encoding="utf-8").split("\n") if log.exists() else []:
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    spans = []
    for i, r in enumerate(rows):
        if r["k"] == "machinegap":
            print("MACHINEGAP", part.name, r["s"], r["machine"]["cpu"])
        if r["k"] not in ("stall", "stall-nodump"):
            continue
        pid = r["pid"]
        age = r.get("why", {}).get("beatAgeMs", r.get("beatAgeMs"))
        back = next((x for x in rows[i + 1:] if x["k"] == "resumed" and x["pid"] == pid), None)
        own = [w for d in r.get("desktops", {}).values() for w in d["rows"] if w["pid"] == pid]
        # the episode itself takes a few seconds: the stall is at least `age` and, if a resume was seen, at most the second figure
        span = {"part": part.name, "n": r.get("n"), "pid": pid, "w": r["w"], "atLeast": age / 1000,
                "atMost": (back["w"] - r["w"] + age) / 1000 if back else None,
                "windows": "%d/%d answered" % (sum(w["answered"] for w in own), len(own)),
                "mainTid": r.get("mainTid"), "threadsCpu": r.get("threadsCpu", [])[:3], "gone": r.get("gone"),
                "cpu": r.get("machine", {}).get("cpu"), "availMB": r.get("machine", {}).get("availMB"),
                "busy": r.get("machine", {}).get("busy", [])[:4], "tray": r.get("tray")}
        spans.append(span)
    for r in rows:
        if r["k"] == "wmnull" and not any(s["pid"] == r["pid"] and s["w"] - s["atLeast"] * 1000 - 2000 <= r["w"] <= s["w"] + ((s["atMost"] or 60)) * 1000 for s in spans):
            wmnull_alive.append((part.name, r["pid"], r["w"]))
    stalls += spans

print("parts read %d, watchdog died in %d: %s" % (len(list(art.glob("probe-*"))), len(dead), " ".join(dead)))
print("stalls (heartbeat stopped) %d, resumed %d" % (len(stalls), sum(1 for s in stalls if s["atMost"] is not None)))
for s in sorted(stalls, key=lambda s: -(s["atMost"] or s["atLeast"])):
    print("STALL", json.dumps(s))
alive = collections.defaultdict(list)
for part, pid, at in wmnull_alive:
    alive[(part, pid)].append(at)
print("windows not answering with the heartbeat alive: %d browsers" % len(alive))
for (part, pid), at in sorted(alive.items(), key=lambda item: -(max(item[1]) - min(item[1]))):
    print("WMNULL-ALIVE", part, pid, "pings", len(at), "over_s", (max(at) - min(at)) / 1000 + 1.5)

# the stacks
groups, by_dump = collections.defaultdict(list), {}
for part in art.glob("probe-*"):
    main_tid = {s["n"]: s["mainTid"] for s in stalls if s["part"] == part.name}
    for dmp in sorted((part / "watchdog").glob("*.dmp")):
        run = subprocess.run([walker, "--json", "--symbols-path", symbols, "--symbols-url", "https://symbols.mozilla.org/",
                              "--symbols-cache", str(art.parent / "symcache"), str(dmp)], capture_output=True, text=True, timeout=600)
        name = "%s/%s" % (part.name, dmp.name)
        try:
            report = json.loads(run.stdout)
        except ValueError:
            print("UNREAD", name, run.stderr[-300:])
            continue
        threads = []
        for thread in report["threads"]:
            frames = []
            for f in thread.get("frames", [])[:25]:
                text = "%s!%s" % (f.get("module"), f.get("function") or f.get("module_offset"))
                if f.get("file"):
                    text += " %s:%s" % (f["file"].replace("\\", "/").split("/")[-1], f.get("line"))
                frames.append(text)
            threads.append((thread.get("thread_id"), thread.get("thread_name"), frames))
        dmp.with_suffix(".txt").write_text(json.dumps(threads, indent=1), encoding="utf-8")
        number = int(dmp.name[5:7])
        main = next((t for t in threads if "-parent-" in dmp.name and t[0] == main_tid.get(number)), threads[0])
        by_dump[name] = (main, threads)
        if "-parent-" in dmp.name:
            groups[tuple(main[2])].append(name)

for stack, names in sorted(groups.items(), key=lambda item: -len(item[1])):
    print("STACK x%d %s" % (len(names), " ".join(names[:8])))
    for frame in stack:
        print("    " + frame)

for s in sorted(stalls, key=lambda s: -(s["atMost"] or s["atLeast"]))[:3]:
    for name, (main, threads) in sorted(by_dump.items()):
        if name.startswith(s["part"] + "/stall%02d-" % (s["n"] or 0)):
            print("LONGEST", s["part"], s["n"], name, "main", main[0], main[1])
            for frame in main[2]:
                print("    " + frame)
            for tid, thread_name, frames in threads:
                if tid != main[0] and thread_name in ("Renderer", "Compositor", "WRRenderBackend#1"):
                    print("  thread", thread_name, json.dumps(frames[:12]))
