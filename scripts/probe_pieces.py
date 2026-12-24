"""TEMPORARY probe, never merged: take one piece of Juggler out of omni.ja and measure.

    python scripts/probe_pieces.py <our firefox> <retail firefox> <out dir>

Arms: 0 the published engine; S no named worlds in sub-frames; L no actor for sub-frames (allFrames false); I the
agents of a sub-frame root without PageAgent (FrameTree only); F no channel proxy filter; R retail without
geckodriver's preferences. Cases: frames (F290), sync (100 appendChild of an iframe, what a page can time by itself),
away (F115), and one launch each of ours and retail with the HTTP log of the parent (no proxy, no credentials here).
"""
import glob
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time

import probe_arms as pa
import probe_juggler_messages as jm
import probe_parent_profile as base

SKIP = "      if (name && this.domWindow()?.browsingContext?.parent)\n        continue;\n"
VARIANTS = {
    "0": {},
    "S": {"juggler/content/FrameTree.js": [
        ("      if (name)\n        this._createIsolatedContext(name);", SKIP + "      if (name)\n        this._createIsolatedContext(name);"),
        ("      let executionContext = this._worldNameToContext.get(name);\n      if (!executionContext) {",
         SKIP + "      let executionContext = this._worldNameToContext.get(name);\n      if (!executionContext) {")]},
    "L": {"juggler/components/Juggler.js": [("allFrames: true,", "allFrames: false,")]},
    "I": {"juggler/content/main.js": [("data.pageAgent = new PageAgent(data.channel, data.frameTree);",
          "data.pageAgent = browsingContext.parent ? {onWindowEvent() {}, dispose() {}, enterCache() {}, leaveCache() {}}"
          " : new PageAgent(data.channel, data.frameTree);")]},
    "F": {"juggler/EarlyProxyHold.js": [("protocolProxyService.registerChannelFilter(filter, 0 /* position */);", ";")]},
}
MAIN_WORLD = "    this._createWorldContext('', 'main');"
VARIANTS["SL"] = {**VARIANTS["S"], **VARIANTS["L"]}
# M: no execution context at all in a sub-frame (the main world's too: its debuggee), plus L
VARIANTS["ML"] = {"juggler/content/FrameTree.js": [(MAIN_WORLD, "    if (this.domWindow()?.browsingContext?.parent)\n      return;\n" + MAIN_WORLD)],
                  **VARIANTS["L"]}
CASES = (("frames", ["0", "S", "L", "SL", "ML", "R"], 10, ("frame_ms",)),
         ("sync", ["0", "S", "L", "SL", "ML", "R"], 10, ("blank_ms", "srcdoc_ms")))
SYNC = """(() => { const r = {}; for (const kind of ['blank', 'srcdoc']) { const d = document.createElement('div');
document.body.appendChild(d); const t = performance.now(); for (let i = 0; i < 100; i++) { const f = document.createElement('iframe');
if (kind === 'srcdoc') f.srcdoc = '<p>x'; d.appendChild(f); } r[kind] = (performance.now() - t) / 100; d.remove(); } return r; })()"""


def patch(folder, changes):
    path = os.path.join(folder, "omni.ja")
    done = []
    with jm.zipfile.ZipFile(path + ".new", "w", jm.zipfile.ZIP_STORED) as new:
        for name, data in jm.entries(path):
            for suffix, pairs in changes.items():
                if name.endswith(suffix):
                    text = data.decode("utf-8")
                    for before, after in pairs:
                        assert text.count(before) == 1, (name, before, text.count(before))
                        text = text.replace(before, after)
                    data = text.encode("utf-8")
                    done.append(suffix)
            new.writestr(name, data)
    assert sorted(done) == sorted(changes), done
    os.replace(path + ".new", path)


plain_scenario = base.scenario


def scenario(case, goto, run, script, back, port):
    if case != "sync":
        return plain_scenario(case, goto, run, script, back, port)
    time.sleep(base.WARMUP_S)
    goto("http://a.test:%d/other" % port)
    got = [run(SYNC) for _ in range(5)][1:]
    return {kind + "_ms": round(statistics.median(g[kind] for g in got), 3) for kind in ("blank", "srcdoc")}


def channel_log(folder, out_lines):
    """The parent's lines around the channel of /other: from its AsyncOpen until it has asked the server."""
    lines = []
    for f in glob.glob(os.path.join(folder, "log-*")):
        for text in open(f, encoding="utf-8", errors="replace"):
            m = base.TS.match(text.rstrip("\n"))
            if m and m.group(2) == "Parent":
                lines.append((base.when_ms(m.group(1)), m.group(4) + " " + m.group(5)))
    lines.sort(key=lambda x: x[0])
    start = None
    for i, (_, text) in enumerate(lines):
        if "DocumentChannelParent Init" in text and re.search(r"uri=\S*/other\b", text):
            start = i
    if start is None:
        print("LOG no channel found, parent lines %d" % len(lines))
        return
    t0, own = lines[start][0], None
    shown = 0
    for t, text in lines[start:]:
        if own is None:
            got = re.search(r"nsHttpChannel::AsyncOpen(?:Internal)? \[this=(\w+)\]", text)
            own = got.group(1) if got else None
        if shown < out_lines and t - t0 <= 6.0:
            if re.search(r"Suspend|Resume|Tail|ContinueConnect|OnProxyAvailable|Classif|BeginConnect|AsyncOpen|PrepareToConnect|OnBeforeConnect|OnCacheEntry|nsHttpTransaction::Init|Intercept|OnStartRequest", text) or (own and own in text):
                print("LOG %7.3f %s" % (t - t0, text[:170]))
                shown += 1


def main():
    exe, retail_exe, out = sys.argv[1], sys.argv[2], os.path.abspath(sys.argv[3])
    os.makedirs(out, exist_ok=True)
    engines = {}
    for arm, changes in VARIANTS.items():
        copy = os.path.join(os.path.dirname(out), "engine-" + arm)
        shutil.copytree(os.path.dirname(exe), copy, symlinks=True)
        patch(copy, changes)
        engines[arm] = os.path.join(copy, os.path.basename(exe))
    server = subprocess.Popen([sys.executable, "-u", "-c", base.SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=open(os.path.join(out, "server.jsonl"), "w"), text=True)
    server.stdin.write(json.dumps(base.ROUTES) + "\n")
    server.stdin.flush()
    port = int(server.stdout.readline())
    base.scenario = scenario
    clean = dict(os.environ)

    def launcher(arm):
        return (base.retail_user, retail_exe) if arm == "R" else (base.ours, engines[arm])

    plain_set_env = base.set_env

    def http_env(folder, profiled):
        plain_set_env(folder, False)
        os.environ["MOZ_LOG"] = "nsHttp:5,nsChannelClassifier:5,DocumentChannel:5,timestamp,sync"

    base.set_env = http_env
    for arm in ("0", "R"):
        folder = os.path.join(out, "log-" + arm)
        os.makedirs(folder)
        row = pa.one("away", *launcher(arm), port, folder, True, out, clean)
        print("LOG ---- arm %s %s" % (arm, row.get("exception", "")), flush=True)
        channel_log(folder, 140)
        sys.stdout.flush()
        shutil.rmtree(folder, ignore_errors=True)
    base.set_env = plain_set_env
    rows = []
    for case, arms, rounds, _ in CASES:
        for n in range(rounds):
            k = n % len(arms)
            for arm in arms[k:] + arms[:k]:
                folder = os.path.join(out, "%s-%s-%02d" % (case, arm, n))
                os.makedirs(folder)
                row = dict(pa.one(case, *launcher(arm), port, folder, False, out, clean), case=case, arm=arm)
                print(json.dumps({k2: v for k2, v in row.items() if k2 != "frames"}), flush=True)
                rows.append(row)
                shutil.rmtree(folder, ignore_errors=True)
    for case, _, _, names in CASES:
        arms = next(c[1] for c in CASES if c[0] == case)
        for key in names:
            got = {}
            for arm in arms:
                sel = [r for r in rows if r["case"] == case and r["arm"] == arm]
                values = [x for r in sel for x in (r.get(key) or [])] if key == "frame_ms" else [r.get(key) for r in sel]
                print("== %s %s %s: %s | exceptions %d of %d" % (case, key, arm, pa.spread(values), sum("exception" in r for r in sel), len(sel)), flush=True)
                values = [v for v in values if v is not None]
                got[arm] = statistics.median(values) if values else None
            if all(v is not None for v in got.values()) and got["0"] != got["R"]:
                closed = {a: round((got["0"] - got[a]) / (got["0"] - got["R"]), 2) for a in arms if a not in ("0", "R")}
                print("== %s %s share of the gap closed: %s" % (case, key, closed), flush=True)
    server.kill()


if __name__ == "__main__":
    main()
