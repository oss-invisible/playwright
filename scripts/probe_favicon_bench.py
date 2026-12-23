"""Probe (not part of the suite): is the parent main thread of ours' binary slower than the retail's, and what runs on it between the favicon's channel constructor and its AsyncOpen.

Same driver for both arms (Marionette, a new process and profile per launch, the same user.js, proxy, server and lab root): the retail and ours' binary with no Juggler client.
(a) no log, no profiler: PAIRS launches per arm, in pairs, the order swapped every pair; three timings from chrome scope on the parent main thread, cold (after the start) and warm (after one visit of broken-gzip).
(b) PROFILES launches per arm: the profiler is started from chrome scope after the first visit, the second visit is made, the profile is written to probe-logs."""
import os, statistics, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))
logs = Path("probe-logs").resolve()
logs.mkdir(exist_ok=True)

import _broken_sites as sites  # noqa: E402

sites.LINGER_S = 2.0
ROW = sites.ROWS["broken-gzip"]
PAIRS, PROFILES, REPEATS = 20, 5, 5
METRICS = ("chain1000", "burst1000", "jsloop", "layout200")
ARMS = ("retail", "nojuggler")

BENCH_JS = """
const [repeats, resolve] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
const now = () => win.performance.now();
const chain = () => new Promise(done => { let n = 0; const t = now(); const step = () => { if (++n < 1000) Services.tm.dispatchToMainThread(step); else done(now() - t); }; Services.tm.dispatchToMainThread(step); });
const burst = () => new Promise(done => { let n = 0; const t = now(); const step = () => { if (++n == 1000) done(now() - t); }; for (let i = 0; i < 1000; i++) Services.tm.dispatchToMainThread(step); });
const jsloop = () => { const t = now(); let x = 0; for (let i = 0; i < 20000000; i++) x = (Math.imul(x, 31) + i) | 0; return [now() - t, x][0]; };
const layout = () => { const root = win.document.documentElement; const was = root.style.fontSize; const t = now(); for (let i = 0; i < 200; i++) { root.style.fontSize = (11 + i % 2) + "px"; root.getBoundingClientRect(); win.document.getElementById("urlbar").getBoundingClientRect(); } const took = now() - t; root.style.fontSize = was; return took; };
(async () => {
  const out = {chain1000: [], burst1000: [], jsloop: [], layout200: []};
  for (let r = 0; r < repeats; r++) { out.chain1000.push(await chain()); out.burst1000.push(await burst()); out.jsloop.push(jsloop()); out.layout200.push(layout()); }
  resolve(out);
})().catch(e => resolve({error: String(e)}));
"""
START_JS = """
const [resolve] = arguments;
Services.profiler.StartProfiler(1 << 22, 1, ["js", "cpu", "ipcmessages"], ["GeckoMain"]).then(() => resolve("ok"), e => resolve(String(e)));
"""
DUMP_JS = """
const [path, resolve] = arguments;
Services.profiler.dumpProfileToFileAsync(path).then(() => Services.profiler.StopProfiler()).then(() => resolve("ok"), e => resolve(String(e)));
"""

road = sites.Road(os.environ["PROBE_ROAD"], os.environ["FF"], Path(tempfile.mkdtemp(prefix="probe-road-", dir=work)))
road.repeating = ROW.name
binaries = {"retail": sites.retail.retail_executable(), "nojuggler": os.environ["FF"]}

SITE = ["sites.test"]
_addresses = sites.Road.addresses


def addresses(row, way, again=0):
    host, url, start = _addresses(road, row, way, again)
    other = host.replace(".sites.test", "." + SITE[0])
    return other, url.replace(host, other), start


road.addresses = addresses


def chrome(session, script, *args):
    return session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": script, "args": list(args)})["value"]


def visit(session, again, site="sites.test"):
    SITE[0] = site
    road._pair = ((False, ""), (None, session))
    host = road.addresses(ROW, "goto-load", again)[0]
    since = road.sites.mark()
    road.theirs(ROW, "goto-load", again)
    time.sleep(1)
    return any(one[3] == "/favicon.ico" for one in road.sites.seen(host, since))


class Launch:
    def __init__(self, arm):
        self.session = sites.CellRetailSession(binaries[arm], road._retail_prefs(False), {}, trust_model=road.model,
                                               session_parameters={"pageLoadStrategy": "none", "unhandledPromptBehavior": "ignore"})

    def __enter__(self):
        self.session.__enter__()
        time.sleep(1)
        return self.session

    def __exit__(self, *exc):
        road._pair = None
        self.session.__exit__(None, None, None)


got = {}
try:
    for n in range(PAIRS):
        for arm in (ARMS if n % 2 == 0 else ARMS[::-1]):
            with Launch(arm) as session:
                for state in ("cold", "warm"):
                    if state == "warm":
                        visit(session, n + 1)
                    out = chrome(session, BENCH_JS, REPEATS)
                    if "error" in out:
                        raise RuntimeError(out["error"])
                    for metric in METRICS:
                        got.setdefault((arm, state, metric), []).append(statistics.median(out[metric]))
                    print("BENCH pair=%d arm=%s state=%s %s" % (n, arm, state, " ".join("%s=%.2f" % (m, got[(arm, state, m)][-1]) for m in METRICS)), flush=True)
    for state in ("cold", "warm"):
        for metric in METRICS:
            a, b = got[("retail", state, metric)], got[("nojuggler", state, metric)]
            print("SUMMARY state=%s metric=%s retail=%.2f nojuggler=%.2f median_ratio=%.3f ours_slower_in=%d/%d" % (
                state, metric, statistics.median(a), statistics.median(b), statistics.median(y / x for x, y in zip(a, b)), sum(y > x for x, y in zip(a, b)), len(a)), flush=True)
    for n in range(PROFILES):
        for arm in ARMS:
            with Launch(arm) as session:
                visit(session, n + 1)
                started = chrome(session, START_JS)
                asked = visit(session, n + 1 + PROFILES, "other.test")
                dumped = chrome(session, DUMP_JS, str(logs / ("%s-%d.json" % (arm, n))))
                print("PROFILE arm=%s launch=%d asked=%s start=%s dump=%s" % (arm, n, asked, started, dumped), flush=True)
finally:
    road.close()
