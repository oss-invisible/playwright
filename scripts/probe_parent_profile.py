"""TEMPORARY probe, never merged: what occupies the parent process's main thread, ours (published engine, driven by Juggler) against retail Firefox (driven by Marionette).

    python scripts/probe_parent_profile.py <our firefox> <retail firefox> <out dir>

Two cases, alternated between the arms, one fresh browser per launch, the Gecko Profiler on:
  away    a page leaves by a navigation of the client (the case the back-forward cache refuses): window = the content adds its DocumentChannel to the old
          page's loadgroup -> the parent decides whether the page may enter the cache ("Checking <url>").
  frames  six iframes of another site, one after the other: window = src set -> load.
Every process writes the profile to the same file at exit: each version is copied as it is closed, and the one of the parent with the most samples is read.
"""
import collections
import ctypes
import glob
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

SERVER = r'''
import sys, json, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ROUTES = json.loads(sys.stdin.readline())
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    served = 0
    def log_message(self, *a): pass
    def do_GET(self):
        arrived = time.time() * 1000
        self.served += 1
        ct, body = ROUTES.get(self.path.split("?")[0], ("text/plain", ""))
        data = body.replace("PORT", str(self.server.server_port)).encode()
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        sys.stderr.write(json.dumps({"path": self.path, "arrived": arrived, "sent": time.time() * 1000, "port": self.client_address[1],
                                     "nth": self.served, "agent_headers": list(self.headers.keys())}) + "\n")
        sys.stderr.flush()
s = ThreadingHTTPServer(("127.0.0.1", 0), H)
print(s.server_port, flush=True)
s.serve_forever()
'''
TOP = """<!doctype html><title>top</title><script>
window.__shown = []; addEventListener('pageshow', e => window.__shown.push(e.persisted));
window.__w = new Worker('/worker.js');
window.__ask = () => new Promise(r => { window.__w.onmessage = e => { if (e.data !== 'started') r(e.data); }; window.__w.postMessage('tick'); });
</script>"""
SIX = """<!doctype html><title>six</title><body><script>
window.__run = async () => {
  const out = [];
  for (let i = 0; i < 6; i++) {
    const f = document.createElement('iframe');
    const done = new Promise(r => f.onload = r);
    const a = performance.timeOrigin + performance.now();
    f.src = 'http://' + ['b', 'c'][i % 2] + '.test:PORT/other?i=' + i;
    document.body.appendChild(f);
    await done;
    out.push([a, performance.timeOrigin + performance.now()]);
  }
  return out;
};
</script>"""
ROUTES = {"/worker.js": ["text/javascript", "let n = 0; postMessage('started'); onmessage = () => postMessage(++n);"],
          "/top-worker": ["text/html", TOP], "/six": ["text/html", SIX], "/other": ["text/html", "<!doctype html><title>other</title><p>other"]}
PREFS = {"fission.autostart": True, "fission.webContentIsolationStrategy": 1, "dom.ipc.processCount.webIsolated": 4,
         "network.dns.localDomains": "a.test,b.test,c.test", "browser.sessionhistory.max_total_viewers": 8,
         "browser.low_commit_space_threshold_percent": 0, "browser.low_commit_space_threshold_mb": 0}
AWAY_ROUNDS, FRAME_ROUNDS = 40, 10
TS = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC - \[(\w+) (\d+): [^\]]*\]: [A-Z]/(\w+) (.*)$")


def when_ms(s):
    head, frac = s.split(".")
    return datetime.strptime(head + "." + frac[:6], "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=timezone.utc).timestamp() * 1000


def keep_every_version(folder, stop):
    """inotify: a copy of prof.json each time a process closes it (the last writer is not always the parent)."""
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK)
    libc.inotify_add_watch(fd, folder.encode(), 0x8 | 0x80)     # IN_CLOSE_WRITE | IN_MOVED_TO
    n = 0
    while True:
        try:
            buf = os.read(fd, 65536)
        except BlockingIOError:
            if stop.is_set():
                break
            time.sleep(0.005)
            continue
        if b"prof.json\0" in buf:
            n += 1
            try:
                shutil.copyfile(os.path.join(folder, "prof.json"), os.path.join(folder, "v%d.json" % n))
            except OSError:
                pass
    os.close(fd)


WARMUP_S = 6.0          # both arms: the jobs of a brand new profile run first


def set_env(folder, profiled):
    os.environ.update({"MOZ_LOG": "LoadGroup:5,DocumentChannel:5,SHIPBFCache:5,nsChannelClassifier:5,UrlClassifier:3,timestamp,sync",
                       "MOZ_LOG_FILE": os.path.join(folder, "log-%PID")})
    if profiled:
        os.environ.update(profiler_env(folder))


def profiler_env(folder):
    return ({"MOZ_PROFILER_STARTUP": "1", "MOZ_PROFILER_STARTUP_FEATURES": "js,stackwalk,cpu,ipcmessages",
                       "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain", "MOZ_PROFILER_STARTUP_INTERVAL": "0.25",
                       "MOZ_PROFILER_STARTUP_ENTRIES": "4194304", "MOZ_PROFILER_SHUTDOWN": os.path.join(folder, "prof.json")})


def scenario(case, goto, run, script, back, base):
    time.sleep(WARMUP_S)
    if case.startswith("away"):
        goto("http://a.test:%d/top-worker?r=1" % base)
        run("window.__ask()"), run("window.__ask()")
        time.sleep(0.3)
        goto("http://a.test:%d/other" % base)
        back()
        shown = run("window.__shown")
        return {"restored": shown == [False, True]}
    goto("http://a.test:%d/six" % base)
    time.sleep(0.5)
    return {"frames": script()}


def ours(case, exe, port, folder, profiled):
    from invisible_core import environment
    from invisible_playwright import InvisiblePlaywright
    set_env(folder, profiled)
    # the core drops every MOZ_ variable of the host: this probe, and only it, lets the profiler's through
    environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(profiler_env(folder))
    with InvisiblePlaywright(seed=42, binary_path=exe, humanize=False, headless=False, extra_prefs=dict(PREFS)) as browser:
        page = browser.new_context().new_page()
        page.set_default_timeout(20000)
        return scenario(case, lambda u: page.goto(u), lambda js: page.evaluate(js), lambda: page.evaluate("window.__run()"), lambda: page.go_back(), port)


def retail(case, exe, port, folder, profiled):
    from selenium import webdriver
    from selenium.webdriver.firefox.options import Options
    from selenium.webdriver.firefox.service import Service
    set_env(folder, profiled)
    options = Options()
    options.binary_location = exe
    for k, v in PREFS.items():
        options.set_preference(k, v)
    if RECOMMENDED_OFF[0]:
        # geckodriver's own prefs off (Safe Browsing among them, RecommendedPreferences.sys.mjs): a user's Firefox
        options.set_preference("remote.prefs.recommended", False)
    service = Service(os.path.join(os.environ["GECKOWEBDRIVER"], "geckodriver"))
    driver = webdriver.Firefox(options=options, service=service)
    try:
        driver.set_page_load_timeout(20)
        driver.set_script_timeout(20)
        return scenario(case, driver.get, lambda js: driver.execute_script("return " + js),
                        lambda: driver.execute_async_script("const d = arguments[arguments.length-1]; window.__run().then(d)"), driver.back, port)
    finally:
        driver.quit()


RECOMMENDED_OFF = [False]


def retail_user(*args):
    RECOMMENDED_OFF[0] = True
    try:
        return retail(*args)
    finally:
        RECOMMENDED_OFF[0] = False


def parent_of(folder):
    """The profile of the parent: of every version written, the GeckoMain of the 'default' process with the most samples."""
    best = None
    for path in glob.glob(os.path.join(folder, "v*.json")) + glob.glob(os.path.join(folder, "prof.json")):
        try:
            prof = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for th in prof.get("threads", []):
            if th.get("name") == "GeckoMain" and th.get("processType") == "default" and (best is None or len(th["samples"]["data"]) > len(best[1]["samples"]["data"])):
                best = (prof, th)
    return best


def windows_of_away(folder):
    lines = []
    for f in glob.glob(os.path.join(folder, "log-*")):
        for text in open(f, encoding="utf-8", errors="replace"):
            m = TS.match(text.rstrip("\n"))
            if m:
                lines.append((when_ms(m.group(1)), m.group(2), m.group(5)))
    lines.sort()
    top = r"http://a\.test:\d+/top-worker\?r=1"
    add = init = None
    for ts, proc, msg in lines:
        if add is None and re.match(r"Adding request documentchannel:http://a\.test:\d+/other to loadgroup for " + top, msg):
            add = ts
        elif add is not None and init is None and proc == "Parent" and re.match(r"DocumentChannelParent Init .*uri=http://a\.test:\d+/other", msg):
            init = ts
        elif add is not None and proc == "Parent" and re.match(r"Checking " + top, msg):
            return [[add, ts]], {"init_at": init, "checking_at": ts, "claim_ms": None if init is None else init - add, "decision_ms": ts - add, "claim_first": init is not None}
    return [], {"log_lines": len(lines)}


def analyse(folder, windows):
    """Samples and markers of the parent's main thread inside the windows (epoch ms)."""
    found = parent_of(folder)
    if not found:
        return None
    prof, th = found
    t0 = prof["meta"]["startTime"]
    cats = [c["name"] for c in prof["meta"]["categories"]]
    s = th["stringTable"]
    st, ft = th["stackTable"], th["frameTable"]
    stp, stf, fs = st["schema"]["prefix"], st["schema"]["frame"], ft["schema"]
    ss, ms = th["samples"]["schema"], th["markers"]["schema"]
    out = {"samples": 0, "idle": 0, "js": collections.Counter(), "label": collections.Counter(), "category": collections.Counter(),
           "juggler": 0, "markers": collections.Counter()}
    inside = lambda t: any(a - t0 <= t <= b - t0 for a, b in windows)
    for row in th["samples"]["data"]:
        if not inside(row[ss["time"]]) or row[ss["stack"]] is None:
            continue
        out["samples"] += 1
        cur, js, label, cat, jug = row[ss["stack"]], None, None, None, False
        while cur is not None:
            srow = st["data"][cur]
            fr = ft["data"][srow[stf]]
            loc = s[fr[fs["location"]]]
            if cat is None and "category" in fs and len(fr) > fs["category"] and fr[fs["category"]] is not None:
                cat = cats[fr[fs["category"]]]
            if "chrome://juggler" in loc:
                jug = True
            if js is None and len(fr) > fs["implementation"] and fr[fs["implementation"]] is not None:
                js = loc
            if label is None and not loc.startswith("0x"):
                label = loc
            cur = srow[stp]
        if cat == "Idle":
            out["idle"] += 1
            continue
        out["category"][cat] += 1
        out["juggler"] += jug
        out["js"][js or "(no JavaScript)"] += 1
        out["label"][label or "(native)"] += 1
    for m in th["markers"]["data"]:
        if not inside(m[ms["startTime"]] if m[ms["startTime"]] is not None else m[ms["endTime"]]):
            continue
        name = s[m[ms["name"]]] if isinstance(m[ms["name"]], int) else m[ms["name"]]
        d = m[ms["data"]] if len(m) > ms["data"] and isinstance(m[ms["data"]], dict) else {}
        extra = " ".join("%s=%s" % (k, s[v] if k in ("name", "messageType") and isinstance(v, int) else v) for k, v in sorted(d.items())
                         if k in ("name", "actor", "messageType", "eventType"))
        out["markers"]["%s %s" % (name, extra[:90])] += 1
    return out


def main():
    exe, retail_exe, out = sys.argv[1], sys.argv[2], os.path.abspath(sys.argv[3])
    os.makedirs(out, exist_ok=True)
    server = subprocess.Popen([sys.executable, "-u", "-c", SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(os.path.join(out, "server.jsonl"), "w"), text=True)
    server.stdin.write(json.dumps(ROUTES) + "\n")
    server.stdin.flush()
    port = int(server.stdout.readline())
    clean = dict(os.environ)
    rows = []
    for case, rounds, profiled in (("away", AWAY_ROUNDS, False),):
        tag = case + ("-prof" if profiled else "-plain")
        for n in range(rounds):
            arms = [("ours", ours, exe), ("retail", retail, retail_exe), ("retail-user", retail_user, retail_exe)]
            for arm, launch, binary in arms[n % 3:] + arms[:n % 3]:
                folder = os.path.join(out, "%s-%s-%02d" % (tag, arm, n))
                os.makedirs(folder, exist_ok=True)
                before = sum(1 for x in open(os.path.join(out, "server.jsonl")) if x.startswith("{"))
                stop = threading.Event()
                watcher = threading.Thread(target=keep_every_version, args=(folder, stop))
                watcher.start()
                row = {"case": tag, "arm": arm, "n": n}
                try:
                    row.update(launch(case, binary, port, folder, profiled))
                except Exception as exc:  # noqa: BLE001 - a launch that failed is its own finding
                    row["exception"] = str(exc).splitlines()[0][:200]
                time.sleep(1.0)
                stop.set()
                watcher.join()
                os.environ.clear()
                os.environ.update(clean)
                seen = [json.loads(x) for x in open(os.path.join(out, "server.jsonl")) if x.startswith("{")][before:]
                row["server"] = seen
                windows = []
                if case.startswith("away"):
                    windows, times = windows_of_away(folder)
                    row.update(times)
                elif row.get("frames"):
                    windows = row["frames"][1:]
                    row["frame_ms"] = [round(b - a, 1) for a, b in windows]
                got = analyse(folder, windows) if windows else None
                row["versions"] = len(glob.glob(os.path.join(folder, "v*.json")))
                last = [x for x in row["server"] if x["path"] == "/other"]
                if last and row.get("init_at"):
                    o = last[-1]
                    row.update({"arrived_after_init": round(o["arrived"] - row["init_at"], 2), "served_in": round(o["sent"] - o["arrived"], 2),
                                "checking_after_sent": round(row["checking_at"] - o["sent"], 2), "nth_on_connection": o["nth"],
                                "connections": len({x["port"] for x in row["server"]}), "header_names": o["agent_headers"]})
                print(json.dumps({k: v for k, v in row.items() if k not in ("frames", "server")}), flush=True)
                row["profile"] = got
                rows.append(row)
                if n >= 2:          # keep the raw files of the first launches only
                    shutil.rmtree(folder, ignore_errors=True)
    json.dump(rows, open(os.path.join(out, "rows.json"), "w", encoding="utf-8"))
    report(rows)
    server.kill()


def report(rows):
    for case in ("away-plain",):
        for arm in ("ours", "retail", "retail-user"):
            sel = [r for r in rows if r["case"] == case and r["arm"] == arm]
            got = [r["profile"] for r in sel if r.get("profile")]
            med = lambda k, sel=sel: round(statistics.median([r[k] for r in sel if r.get(k) is not None]), 2) if any(r.get(k) is not None for r in sel) else None
            print("\n== %s %s: launches %d, profiles with a window %d, failed %d" % (case, arm, len(sel), len(got), sum("exception" in r for r in sel)))
            if case.startswith("away"):
                print("   restored %d | claim first %d | claim ms %s | decision ms %s" % (sum(bool(r.get("restored")) for r in sel), sum(bool(r.get("claim_first")) for r in sel),
                                                                                      med("claim_ms"), med("decision_ms")))
                print("   arrived after Init ms %s | served ms %s" % (med("arrived_after_init"), med("served_in")))
            else:
                ms = [x for r in sel for x in r.get("frame_ms", [])]
                print("   frame ms median %s (n %d)" % (statistics.median(ms) if ms else None, len(ms)))
            total = sum(g["samples"] for g in got)
            busy = total - sum(g["idle"] for g in got)
            print("   samples %d, busy %d, with a juggler frame %d" % (total, busy, sum(g["juggler"] for g in got)))
            for key in ("category", "js", "label", "markers"):
                c = collections.Counter()
                for g in got:
                    c.update(g[key])
                per = len(got) or 1
                print("   -- %s (%s)" % (key, "per launch" if key == "markers" else "share of busy"))
                for name, n in c.most_common(30 if key == "markers" else 18):
                    print("      %7.2f  %s" % (n / per if key == "markers" else 100.0 * n / max(busy, 1), str(name)[:170]))


if __name__ == "__main__":
    main()
