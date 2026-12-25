"""Probe F410 (never merged): who composites once a second. One long session of the old test page under the Gecko profiler."""
import gzip
import json
import os
import subprocess
import sys
import threading
import time

from _fission_frames import Sites
from invisible_core import environment, persona_file
from invisible_core._fpforge import generate_profile
from invisible_core.prefs import translate_profile_to_prefs

from invisible_playwright import InvisiblePlaywright

PROF = ("MOZ_PROFILER_STARTUP", "MOZ_PROFILER_STARTUP_FEATURES", "MOZ_PROFILER_STARTUP_FILTERS",
        "MOZ_PROFILER_STARTUP_INTERVAL", "MOZ_PROFILER_SHUTDOWN")
environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + PROF
polls = [0, 0]
_poll = persona_file.PersonaWatcher.poll


def poll(self):
    polls[0] += 1
    change = _poll(self)
    if change is not None:
        polls[1] += 1
        print("F410 persona applied", change, file=sys.stderr, flush=True)
    return change


persona_file.PersonaWatcher.poll = poll

PAGE = """<!doctype html><meta charset=utf-8><title>still</title><p>still</p>
<script>
window.__raw = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const frame = () => new Promise(r => requestAnimationFrame(r));
window.run = async () => {
  await sleep(1500);
  while (performance.now() < 30000) {
    const pause = 80 + Math.random() * 170;
    await sleep(pause);
    const asked = performance.now();
    const s = [];
    for (let k = 0; k < 3; k++) s.push(await frame());
    window.__raw.push([pause, asked, s[0], s[1], s[2]]);
  }
  window.__done = true;
};
</script>"""


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError as exc:
        return str(exc)


def keep_the_browser_profile(path, real, stop):
    """A background task the browser starts while it shuts down inherits the variables and writes its own short profile over the same path:
    the browser's own file is moved away as soon as it is large (the move keeps the file that is still being written)."""
    while not stop.is_set():
        try:
            if os.path.getsize(path) > 5_000_000:
                os.replace(path, real)
        except OSError:
            pass
        time.sleep(0.02)


def session(tag, profiled, out, ff):
    for key in PROF:
        os.environ.pop(key, None)
    path = os.path.join(out, "prof-%s.json" % tag)
    if profiled:
        os.environ.update({"MOZ_PROFILER_STARTUP": "1", "MOZ_PROFILER_STARTUP_FEATURES": "js,stackwalk,ipcmessages",
                           "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain,Compositor,Renderer,SoftwareVsync,RefreshDriver",
                           "MOZ_PROFILER_STARTUP_INTERVAL": "5", "MOZ_PROFILER_SHUTDOWN": path})
    period = 1000.0 / translate_profile_to_prefs(generate_profile(1), timezone="America/New_York")["layout.frame_rate"]
    before = list(polls)
    real, stop = os.path.join(out, "prof-%s.real.json" % tag), threading.Event()
    watcher = threading.Thread(target=keep_the_browser_profile, args=(path, real, stop))
    watcher.start()
    with Sites() as sites:
        sites.route("A", "/still", PAGE)
        with InvisiblePlaywright(seed=1, headless=True, binary_path=ff) as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/still"))
            page.evaluate("() => { window.run(); }")
            page.wait_for_function("window.__done === true", timeout=120_000)
            raw, origin = page.evaluate("[window.__raw, performance.timeOrigin]")
            ps = subprocess.run(["ps", "-eo", "pid,ppid,comm,times,pcpu"], capture_output=True, text=True).stdout
            machine = {"cpu": next((x.split(":", 1)[1].strip() for x in read("/proc/cpuinfo").splitlines() if x.startswith("model name")), "?"),
                       "nproc": os.cpu_count(), "meminfo": read("/proc/meminfo").splitlines()[:3], "loadavg": read("/proc/loadavg").strip(),
                       "psi": {k: read("/proc/pressure/" + k).strip() for k in ("memory", "cpu", "io")}, "kernel": os.uname().release}
    time.sleep(3)
    stop.set()
    watcher.join()
    path = real if os.path.exists(real) else path
    def whole(rows):
        rows = [r for r in rows if r[4] - r[3] <= 1.5 * period]
        return [sum(r[4] - r[3] >= 0.9 * period for r in rows), len(rows)]
    late, every = whole([r for r in raw if r[1] > 12000]), whole(raw)
    bad = bool(late[1]) and late[0] / late[1] > 0.40
    data = {"tag": tag, "profiled": profiled, "period": period, "origin": origin, "raw": raw, "late": late, "all": every, "bad": bad,
            "persona": [polls[0] - before[0], polls[1] - before[1]], "ps": ps, "machine": machine,
            "profile_bytes": os.path.getsize(path) if os.path.exists(path) else 0}
    with open(os.path.join(out, "s-%s.json" % tag), "w") as f:
        json.dump(data, f)
    print("F410PROF", tag, "profiled=%d bad=%d late=%d/%d all=%d/%d persona=%s profile=%d cpu=%s n=%d %s psi_mem=%s" % (
        profiled, bad, *late, *every, data["persona"], data["profile_bytes"], machine["cpu"], machine["nproc"],
        " ".join(" ".join(x.split()) for x in machine["meminfo"]), machine["psi"]["memory"].replace("\n", " | ")), flush=True)
    return bad, path


def symbolize(path, ff):
    """Names for the raw native addresses of a profile, from the symbol table of the engine's libraries."""
    import bisect
    import re
    import shutil
    tables = {}

    def table(lib):
        name = lib.get("path") or ""
        local = os.path.join(os.path.dirname(ff), os.path.basename(name))
        name = local if os.path.exists(local) else name
        if name not in tables:
            addr, sym = [], []
            for extra in ((), ("-D",)):
                text = subprocess.run(["nm", "-n", "-C", "--defined-only", *extra, name], capture_output=True, text=True, errors="replace").stdout
                for line in text.splitlines():
                    parts = line.split(" ", 2)
                    if len(parts) == 3 and parts[1] in "tTwW":
                        addr.append(int(parts[0], 16))
                        sym.append(parts[2])
                if addr:
                    break
            print("F410SYM", os.path.basename(name), "symbols", len(addr), flush=True)
            tables[name] = (addr, sym)
        return tables[name]

    def walk(node, libs):
        if isinstance(node, dict):
            libs = node.get("libs", libs)
            strings = node.get("stringTable") or node.get("stringArray")
            if isinstance(strings, list):
                for i, s in enumerate(strings):
                    if isinstance(s, str) and re.fullmatch(r"0x[0-9a-f]+", s):
                        a = int(s, 16)
                        for lib in libs:
                            if lib["start"] <= a < lib["end"]:
                                addr, sym = table(lib)
                                rel = a - lib["start"] + lib.get("offset", 0)
                                j = bisect.bisect_right(addr, rel) - 1
                                strings[i] = "%s!%s" % (lib.get("name"), sym[j][:200]) if j >= 0 else "%s+0x%x" % (lib.get("name"), rel)
                                break
            for v in node.values():
                walk(v, libs)
        elif isinstance(node, list):
            for v in node:
                if isinstance(v, (dict, list)):
                    walk(v, libs)

    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    walk(profile, profile.get("libs", []))
    with gzip.open(path + ".gz", "wt", encoding="utf-8") as f:
        json.dump(profile, f)
    os.remove(path)


def main():
    out, ff, job = os.environ["F410_OUT"], os.environ["FF"], os.environ["F410_JOB"]
    keep = []
    bad, path = session(job + "-p1", True, out, ff)
    if bad or job in ("h00", "h01"):
        keep.append(path)
    if not bad:
        bad_plain, _ = session(job + "-u", False, out, ff)
        if bad_plain:
            bad2, path2 = session(job + "-p2", True, out, ff)
            keep.append(path2)
    for name in os.listdir(out):
        full = os.path.join(out, name)
        if name.startswith("prof-") and full not in keep:
            os.remove(full)
    for p in keep:
        if os.path.exists(p):
            try:
                symbolize(p, ff)
            except Exception as exc:  # the raw profile is still worth keeping
                print("F410SYM failed", type(exc).__name__, exc, flush=True)
        else:
            print("F410 no profile file", os.path.basename(p), flush=True)


if __name__ == "__main__":
    main()
