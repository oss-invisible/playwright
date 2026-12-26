"""TEMPORARY probe, never merged: which part of Juggler makes a frame of another site start later than on retail.

    python scripts/probe_iframe_ablation.py <our firefox> <out dir>

Arms, alternated round by round in one launch of the machine: A retail; B ours as built; C no JugglerFrame actor in a
sub-frame; D the actor without initialize; E initialize without isolated worlds; F initialize without PageAgent.
C to F change only what a sub-frame's process does: the page is driven from the top document.

This run: A, B and G (ours as built, in the default container, as retail is). The page of each arm reads
prefers-reduced-motion at the end, and the job is red if two arms read two values.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
import test_a_frame_of_another_site_starts_as_on_retail_e2e as t  # noqa: E402

ARMS = "ABG"
t.LOADS = int(os.environ.get("LOADS", "40"))
MOTION = "matchMedia('(prefers-reduced-motion: reduce)').matches"
# F: in a frame the page agent is made 300 ms later, after the frame's first script has run. Never made, the
# client stops answering on the top page (run 51756035757): the parent waits to be told of the frame.
STUB = ("browsingContext.parent ? (() => { const stub = {gone: false, onWindowEvent() {}, enterCache() {}, leaveCache() {}, "
        "dispose() { this.gone = true; }}; ChromeUtils.importESModule('resource://gre/modules/Timer.sys.mjs').setTimeout(() => "
        "{ if (!stub.gone) data.pageAgent = new PageAgent(data.channel, data.frameTree); }, 300); return stub; })() "
        ": new PageAgent(data.channel, data.frameTree)")
PATCHES = {
    "C": {"juggler/components/Juggler.js": [("allFrames: true,", "allFrames: false,")]},
    "D": {"juggler/JugglerFrameChild.sys.mjs": [("    let agents = topBrowingContextToAgents.get(this.browsingContext);\n",
                                                 "    if (this.browsingContext.parent)\n      return;\n\n    let agents = topBrowingContextToAgents.get(this.browsingContext);\n")]},
    "E": {"juggler/content/FrameTree.js": [
        ("      if (name)\n        this._createIsolatedContext(name);\n", "      if (name && this.domWindow().browsingContext.parent)\n        continue;\n      if (name)\n        this._createIsolatedContext(name);\n"),
        ("            frame._createIsolatedContext(worldName);", "            if (!frame.domWindow().browsingContext.parent)\n              frame._createIsolatedContext(worldName);"),
        ("    if (worldName && !executionContext)\n      executionContext", "    if (worldName && !executionContext && !this.domWindow()?.browsingContext.parent)\n      executionContext"),
        ("      if (!executionContext) {\n        // A world declared", "      if (!executionContext && name && this.domWindow().browsingContext.parent)\n        continue;\n      if (!executionContext) {\n        // A world declared")]},
    "F": {"juggler/content/main.js": [("new PageAgent(data.channel, data.frameTree)", STUB)]},
}


def entries(path):
    """(name, bytes) of omni.ja: Mozilla puts the central directory at offset 4, which zipfile does not read."""
    with open(path, "rb") as fh:
        blob = fh.read()
    if blob[4:8] != b"PK\x01\x02":
        with zipfile.ZipFile(path) as z:
            return [(i.filename, z.read(i.filename)) for i in z.infolist()]
    out, pos = [], 4
    while blob[pos:pos + 4] == b"PK\x01\x02":
        method, csize = struct.unpack_from("<H", blob, pos + 10)[0], struct.unpack_from("<I", blob, pos + 20)[0]
        n, extra, comment = struct.unpack_from("<HHH", blob, pos + 28)
        local = struct.unpack_from("<I", blob, pos + 42)[0]
        name = blob[pos + 46:pos + 46 + n].decode("utf-8")
        ln, lx = struct.unpack_from("<HH", blob, local + 26)
        data = blob[local + 30 + ln + lx:local + 30 + ln + lx + csize]
        out.append((name, zlib.decompress(data, -15) if method == 8 else data))
        pos += 46 + n + extra + comment
    return out


def patch(engine_dir, arm):
    """Apply the changes of one arm to the omni.ja that holds each file; fail if an anchor is not there."""
    wanted = PATCHES.get(arm, {})
    done = set()
    for omni in [os.path.join(engine_dir, "omni.ja"), os.path.join(engine_dir, "browser", "omni.ja")]:
        found = entries(omni)
        hit = [s for s in wanted if any(n.endswith(s) for n, _ in found)]
        if not hit:
            continue
        with zipfile.ZipFile(omni + ".new", "w", zipfile.ZIP_STORED) as new:
            for name, data in found:
                for suffix in hit:
                    if name.endswith(suffix):
                        text = data.decode("utf-8").replace("\r\n", "\n")
                        for before, after in wanted[suffix]:
                            assert text.count(before) == 1, (arm, name, before, text.count(before))
                            text = text.replace(before, after)
                        data = text.encode("utf-8")
                        done.add(suffix)
                        print("arm %s: replaced %s" % (arm, name), flush=True)
                new.writestr(name, data)
        os.replace(omni + ".new", omni)
    if done != set(wanted):
        names = [n for o in [os.path.join(engine_dir, "omni.ja")] for n, _ in entries(o) if "juggler" in n.lower()]
        raise SystemExit("FAIL arm %s: replaced %s of %s; juggler entries: %s" % (arm, sorted(done), sorted(wanted), names))


def reads(call):
    try:
        call()
        return "yes"
    except Exception:       # noqa: BLE001
        return "no"


def reach(page, url):
    """What the client can do in the frame: the proof that the change of an arm is the one running."""
    page.goto(url)
    page.wait_for_function("window.result !== undefined", timeout=30000)
    frames = [f for f in page.frames if f != page.main_frame]
    if not frames:
        return {"frames": 0}
    f = frames[0]
    return {"frames": len(frames), "main": reads(lambda: f.wait_for_function("1", timeout=3000)),
            "utility": reads(lambda: f.locator("body").inner_html(timeout=3000))}


def main():
    exe, out = sys.argv[1], os.path.abspath(sys.argv[2])
    os.makedirs(out, exist_ok=True)
    engines, seals = {}, {}
    for arm in ARMS[1:]:
        copy = os.path.join(os.path.dirname(out), "engine-" + arm)
        shutil.copytree(os.path.dirname(exe), copy, symlinks=True)
        patch(copy, arm)
        engines[arm] = os.path.join(copy, os.path.basename(exe))
        seals[arm] = os.path.join(out, "seal-%s.json" % arm)
        subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", engines[arm], "--tag", os.environ["SEAL_TAG"], "-o", seals[arm]], check=True)
    result = {"reduce": {}, "rows": [], "broken": {}}
    for warm in (False, True):
        sites = {a: t._Site() for a in ARMS}
        browsers, drivers = [], {}
        # One thread per browser of ours: the sync client of Playwright is one per thread.
        hands = {a: ThreadPoolExecutor(max_workers=1) for a in ARMS}
        session = t.RetailSession(t.retail_executable(), t.CASES[t.CASE][0], prefs=t.RETAIL_FOCUS_PREFS)
        try:
            for a in ARMS:
                sites[a].__enter__()
            session.__enter__()
            drivers["A"] = t.RetailDriver(session)
            for a in ARMS[1:]:
                os.environ["INVPW_BINARY_PATH"], os.environ["INVISIBLE_SEAL_FILE"] = engines[a], seals[a]

                def start(a=a):
                    extra = {"profile_dir": tempfile.mkdtemp(prefix="invpw-default-")} if a == "G" else {}
                    launched = t.launch_case(engines[a], t.CASE, **extra)
                    opened = launched.__enter__()
                    browsers.append((a, launched))
                    if a == "G":
                        page = opened.pages[0] if opened.pages else opened.new_page()
                    else:
                        page = opened.new_context().new_page()
                    drivers[a] = t.PlaywrightDriver(page, None)

                hands[a].submit(start).result()
            for n in range(t.LOADS):
                k = n % len(ARMS)
                for a in ARMS[k:] + ARMS[:k]:
                    if a in result["broken"]:
                        continue
                    load = (drivers[a], sites[a].url(n, warm), warm)
                    try:
                        read = t._load(*load) if a == "A" else hands[a].submit(t._load, *load).result()
                    except Exception as exc:        # noqa: BLE001
                        if a in ARMS:
                            raise
                        result["broken"][a] = "load %d warm %d: %s" % (n, warm, str(exc)[:200])
                        print("broken", a, result["broken"][a], flush=True)
                        continue
                    result["rows"].append(dict(read, arm=a, warm=warm, round=n))
            for a in ARMS:
                def motion(driver=drivers[a]):
                    return driver.eval(MOTION)

                value = motion() if a == "A" else hands[a].submit(motion).result()
                result["reduce"].setdefault(a, []).append(value)
        finally:
            for a, launched in browsers:
                hands[a].submit(launched.__exit__, None, None, None).result()
            session.__exit__(None, None, None)
            for a in ARMS:
                sites[a].__exit__()
            with open(os.path.join(out, "rows.json"), "w") as fh:
                json.dump(result, fh)
    for warm in (False, True):
        for a in ARMS:
            sel = [r for r in result["rows"] if r["arm"] == a and r["warm"] == warm]
            print("warm=%d arm %s n=%d %s" % (warm, a, len(sel), {k: sorted(r[k] for r in sel)[len(sel) // 2] for k in t.TIMES} if sel else {}), flush=True)
    seen = {a: sorted({str(v) for v in values}) for a, values in result["reduce"].items()}
    same = len(seen) == len(ARMS) and len({tuple(v) for v in seen.values()}) == 1
    print("MOTION prefers-reduced-motion reduce %s %s" % (seen, "same" if same else "DIFFERENT"), flush=True)
    if not same:
        sys.exit(1)


if __name__ == "__main__":
    main()
