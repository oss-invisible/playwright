"""TEMPORARY probe, never merged: the lazy worlds code (W) against the engine as built (0) and retail (R).

    python scripts/probe_lazy.py <our firefox> <retail firefox> <out dir>
"""
import json
import os
import shutil
import statistics
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lazy"))
import probe_arms as pa  # noqa: E402
import probe_parent_profile as base  # noqa: E402
from swap import swap  # noqa: E402

SYNC = """(async () => { const r = {}; for (const kind of ['blank', 'srcdoc', 'cross']) { const d = document.createElement('div');
document.body.appendChild(d); const loads = []; const t = performance.now(); for (let i = 0; i < 100; i++) { const f = document.createElement('iframe');
if (kind === 'srcdoc') f.srcdoc = '<p>x'; if (kind === 'cross') { loads.push(new Promise(res => f.onload = res)); f.src = location.origin.replace('a.test', 'b.test') + '/other?' + i; }
d.appendChild(f); } r[kind] = (performance.now() - t) / 100; await Promise.all(loads); if (kind === 'cross') r.cross_load = (performance.now() - t) / 100; d.remove(); } return r; })()"""
ADD = """(async () => { const loads = []; for (let i = 0; i < 50; i++) { const f = document.createElement('iframe'); %s document.body.appendChild(f); }
await Promise.all(loads); return 1; })()"""
MEM = {"mem_blank": ADD % "",
       "mem_cross": ADD % "loads.push(new Promise(res => f.onload = res)); f.src = location.origin.replace('a.test', 'b.test') + '/other?' + i;"}
CASES = (("frames", 10, ("frame_ms",)), ("sync", 10, ("blank_ms", "srcdoc_ms", "cross_ms", "cross_load_ms")),
         ("mem_blank", 6, ("uss_before_mb", "uss_after_mb", "uss_added_mb")), ("mem_cross", 6, ("uss_before_mb", "uss_after_mb", "uss_added_mb")))


def content_uss_mb():
    """Unique set size of every web content process of the machine (one browser runs at a time)."""
    total = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            argv = open("/proc/%s/cmdline" % pid, "rb").read().split(b"\0")
            if b"-contentproc" not in argv or not {b"tab", b"web"} & set(argv):
                continue
            for line in open("/proc/%s/smaps_rollup" % pid):
                if line.startswith(("Private_Clean:", "Private_Dirty:")):
                    total += int(line.split()[1])
        except OSError:
            continue
    return round(total / 1024, 1)


plain_scenario = base.scenario


def scenario(case, goto, run, script, back, port):
    if case == "frames":
        return plain_scenario(case, goto, run, script, back, port)
    time.sleep(base.WARMUP_S)
    goto("http://a.test:%d/other" % port)
    if case == "sync":
        got = [run(SYNC) for _ in range(5)][1:]
        return {k + "_ms": round(statistics.median(g[k] for g in got), 3) for k in ("blank", "srcdoc", "cross", "cross_load")}
    time.sleep(3)
    before = content_uss_mb()
    run(MEM[case])
    time.sleep(5)
    after = content_uss_mb()
    return {"uss_before_mb": before, "uss_after_mb": after, "uss_added_mb": round(after - before, 1)}


def main():
    exe, retail_exe, out = sys.argv[1], sys.argv[2], os.path.abspath(sys.argv[3])
    os.makedirs(out, exist_ok=True)
    engines = {}
    for arm in ("0", "W"):
        copy = os.path.join(os.path.dirname(out), "engine-" + arm)
        shutil.copytree(os.path.dirname(exe), copy, symlinks=True)
        if arm == "W":
            swap(copy)
        engines[arm] = os.path.join(copy, os.path.basename(exe))
    server = subprocess.Popen([sys.executable, "-u", "-c", base.SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=open(os.path.join(out, "server.jsonl"), "w"), text=True)
    server.stdin.write(json.dumps(base.ROUTES) + "\n")
    server.stdin.flush()
    port = int(server.stdout.readline())
    base.scenario = scenario
    clean = dict(os.environ)
    arms = ["0", "W", "R"]
    rows = []
    for case, rounds, _ in CASES:
        for n in range(rounds):
            k = n % len(arms)
            for arm in arms[k:] + arms[:k]:
                folder = os.path.join(out, "%s-%s-%02d" % (case, arm, n))
                os.makedirs(folder)
                launch = (base.retail_user, retail_exe) if arm == "R" else (base.ours, engines[arm])
                row = dict(pa.one(case, *launch, port, folder, False, out, clean), case=case, arm=arm)
                print(json.dumps({a: b for a, b in row.items() if a != "frames"}), flush=True)
                rows.append(row)
                shutil.rmtree(folder, ignore_errors=True)
    for case, _, names in CASES:
        for key in names:
            for arm in arms:
                sel = [r for r in rows if r["case"] == case and r["arm"] == arm]
                values = [x for r in sel for x in (r.get(key) or [])] if key == "frame_ms" else [r.get(key) for r in sel]
                print("== %s %s %s: %s | exceptions %d of %d" % (case, key, arm, pa.spread(values), sum("exception" in r for r in sel), len(sel)), flush=True)
    server.kill()


if __name__ == "__main__":
    main()
