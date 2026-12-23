"""Probe (not part of the suite): the time between the birth of a request and its writing, as Resource Timing tells a page, in our browser, retail Firefox and stock Playwright on the same machine.

PROBE_ROAD = direct | http | socks5. PROBE_LOADS page loads a side and protocol, each of WARM requests one after another on a warm connection and COLD requests each on a new one."""
import functools, json, math, os, re, subprocess, sys, tempfile, time, shutil
from pathlib import Path

sys.path.insert(0, "tests")

import _retail_reference as retail  # noqa: E402
from _broken_sites import _SiteGateway, _SiteHttpProxy  # noqa: E402
from _doh_servers import DOH_HOST, DOH_PROVIDER_PREFS, FakeDoh  # noqa: E402
from _dualstack_cells import CellRetailSession, copy_trust_model, prepare_trust_model_by_retail  # noqa: E402
from _lab_pki import LabCa  # noqa: E402
from _popup_geometry import in_a_thread_of_its_own  # noqa: E402
from _session_end import EndingPlaywright  # noqa: E402
from _stock_twin import stock_client  # noqa: E402

ROAD = os.environ.get("PROBE_ROAD", "direct")
LOADS, ROUNDS, WARM, COLD = int(os.environ.get("PROBE_LOADS", "30")), 3, 20, 10
OUT = Path(os.environ.get("PROBE_OUT", "probe-out"))
#: PROBE_LOG: the same walk with the HTTP log of the main process on (the lab has no credential anywhere; never the "proxy" module), to see between which two lines the time goes.
LOG = os.environ.get("PROBE_LOG") == "1"
#: Happy Eyeballs pinned on every side (a user pref wins over Mozilla's rollout, which turns it on at run time).
HE = {"network.http.happy_eyeballs_enabled": os.environ.get("PROBE_HE", "off") == "on"}
PROTOCOLS = ("http", "h1") if LOG else ("http", "h1", "h2")


def moz_log(side):
    return {"MOZ_LOG": "timestamp,sync,nsHttp:5", "MOZ_LOG_FILE": str((OUT / ("moz-" + side + "-%PID")).resolve())} if LOG else {}
SIDES = ("ours", "retail", "stock")

PAGE = """<!doctype html><meta charset=utf-8><link rel=icon href=data:,><title>probe</title><script>(async()=>{
performance.setResourceTimingBufferSize(2000);
const q=new URLSearchParams(location.search),out=[];
async function one(kind,i){
  const u=location.origin+'/'+kind+'?l='+q.get('l')+'&i='+i;
  await (await fetch(u,{cache:'no-store'})).arrayBuffer();
  let e;for(let k=0;k<200&&!(e=performance.getEntriesByName(u)[0]);k++)await new Promise(r=>setTimeout(r,0));
  if(!e){out.push([kind,i,null,'']);return}
  const d=v=>v?Math.round((v-e.fetchStart)*1000)/1000:null;
  out.push([kind,i,[d(e.domainLookupStart),d(e.domainLookupEnd),d(e.connectStart),d(e.secureConnectionStart),d(e.connectEnd),d(e.requestStart),d(e.responseStart),d(e.responseEnd)],e.nextHopProtocol]);
}
for(let i=0;i<=__WARM__;i++)await one('s',i);
for(let i=0;i<=__COLD__;i++){await one('c',i);await new Promise(r=>setTimeout(r,30))}
document.documentElement.dataset.out=JSON.stringify({l:q.get('l'),r:out});
})().catch(e=>{document.documentElement.dataset.out=JSON.stringify({l:new URLSearchParams(location.search).get('l'),error:String(e)})});</script>""".replace("__WARM__", str(WARM)).replace("__COLD__", str(COLD))

READ = "return document.documentElement ? document.documentElement.dataset.out || null : null"


class Lab:
    """The three servers and the road to them."""

    def __init__(self, directory: Path):
        self.directory = directory
        self.names = frozenset("%s.probe.test" % p for p in PROTOCOLS)
        self.ca = LabCa(directory)
        cert, key = self.ca.leaf("probe", sorted(self.names), [], None)
        (directory / "page.html").write_text(PAGE, encoding="utf-8")
        self.server = subprocess.Popen(["node", "scripts/probe_request_times_server.js", str(cert), str(key), str(directory / "page.html")], stdout=subprocess.PIPE, text=True)
        self.ports = dict(zip(PROTOCOLS, map(int, self.server.stdout.readline().split())))
        self.doh = self.proxy = None
        if ROAD != "direct":
            self.doh = FakeDoh({h: "127.0.0.1" for h in self.names})
            self.doh.use_certificate(*self.ca.leaf("doh", [DOH_HOST], ["127.0.0.1"], None))
            self.proxy = _SiteHttpProxy(self.doh, self) if ROAD == "http" else _SiteGateway(self.doh, self)
        self.model = directory / "trust"
        prepare_trust_model_by_retail(retail.retail_executable(), str(self.ca.ca_pem), self.model)

    def target(self, host: str, port: int) -> int:
        return port

    def url(self, protocol: str, label: str) -> str:
        return "%s://%s.probe.test:%d/page?l=%s" % ("http" if protocol == "http" else "https", protocol, self.ports[protocol], label)

    def retail_prefs(self):
        if ROAD == "direct":
            return {"network.dns.localDomains": ",".join(sorted(self.names)), **HE}
        prefs = {**HE, "network.proxy.type": 1, "network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": ""}
        port = int(self.proxy.server.rsplit(":", 1)[1])
        if ROAD == "http":
            prefs.update({"network.proxy.http": "127.0.0.1", "network.proxy.http_port": port, "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": port})
        else:
            prefs.update({"network.proxy.socks": "127.0.0.1", "network.proxy.socks_port": port, "network.proxy.socks_version": 5, "network.proxy.socks_remote_dns": True})
        return prefs

    def profile(self) -> Path:
        profile = Path(tempfile.mkdtemp(prefix="probe-profile-", dir=self.directory))
        copy_trust_model(self.model, profile)
        return profile

    def close(self):
        self.server.kill()
        for one in (self.proxy, self.doh):
            if one is not None:
                one.close()


def by_client(context, urls):
    """The loads of ``urls`` by a Playwright client, ours or stock: one page, one look every 300 ms, the same as the retail side."""
    page = context.new_page()
    for protocol, label, url in urls:
        page.goto(url, wait_until="load", timeout=60000)
        deadline = time.monotonic() + 90
        while True:
            page.wait_for_timeout(300)
            text = page.evaluate("() => { %s }" % READ)
            if text and json.loads(text)["l"] == label:
                break
            if time.monotonic() > deadline:
                raise RuntimeError("no result for %s" % url)
        yield protocol, label, json.loads(text)
    page.close()


def by_retail(session, urls):
    def command(name, params):
        out = session.call("content", name, params)
        return out["value"] if isinstance(out, dict) and "value" in out else out

    for protocol, label, url in urls:
        command("WebDriver:Navigate", {"url": url})
        deadline = time.monotonic() + 90
        while True:
            time.sleep(0.3)
            try:
                text = command("WebDriver:ExecuteScript", {"script": READ, "args": []})
            except RuntimeError:
                text = None
            if text and json.loads(text)["l"] == label:
                break
            if time.monotonic() > deadline:
                raise RuntimeError("no result for %s" % url)
        yield protocol, label, json.loads(text)


def run(lab: Lab, sink):
    theirs = CellRetailSession(retail.retail_executable(), lab.retail_prefs(), {}, trust_model=lab.model, session_parameters={"pageLoadStrategy": "none"},
                               environment=moz_log("retail"))
    theirs.__enter__()
    launch = {"extra_prefs": lab.retail_prefs()} if ROAD == "direct" else {
        "proxy": lab.proxy.proxy, "extra_prefs": {**HE, "network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS}}
    session = EndingPlaywright(seed=42, binary_path=os.environ["FF"], headless=True, humanize=False, timezone="America/New_York", locale="en-US", profile_dir=lab.profile(), **launch)
    os.environ.update(moz_log("ours"))
    browser = session.__enter__().browser
    for name in moz_log("ours"):
        os.environ.pop(name)
    session._patch_new_context_defaults(browser)

    def stock(urls):
        with stock_client()() as playwright:
            options = {} if ROAD == "direct" else {"proxy": lab.proxy.proxy}
            prefs = lab.retail_prefs() if ROAD == "direct" else {**HE, "network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": ""}
            context = playwright.firefox.launch_persistent_context(str(lab.profile()), headless=True, locale="en-US", timezone_id="America/New_York", firefox_user_prefs=prefs, env={**os.environ, **moz_log("stock")}, **options)
            try:
                return list(by_client(context, urls))
            finally:
                context.close()

    def record(side, readings):
        for protocol, label, got in readings:
            sink.write(json.dumps({"road": ROAD, "he": HE["network.http.happy_eyeballs_enabled"], "side": side, "protocol": protocol, "load": label, **got}) + "\n")
            sink.flush()

    try:
        per_round = max(1, LOADS // ROUNDS)
        for turn in range(ROUNDS):
            urls = {side: [(p, "%s-%d-%d-%s" % (side, turn, n, p), lab.url(p, "%s-%d-%d-%s" % (side, turn, n, p))) for n in range(per_round) for p in PROTOCOLS] for side in SIDES}
            context = browser.new_context()
            # One load of ours, one of retail, so a slow minute of the runner falls on both.
            ours = by_client(context, urls["ours"])
            them = by_retail(theirs, urls["retail"])
            for _ in urls["ours"]:
                record("ours", [next(ours)])
                record("retail", [next(them)])
            list(ours)
            context.close()
            record("stock", in_a_thread_of_its_own(functools.partial(stock, urls["stock"]), timeout=900))
            print("round %d done" % (turn + 1))
    finally:
        session.__exit__(None, None, None)
        theirs.__exit__(None, None, None)


# --------------------------------------------------------------------------------------------------------------------- the reading

def span(t, a, b):
    return None if t[a] is None or t[b] is None else t[b] - t[a]


METRICS = {"fetch->requestStart": lambda t: t[5], "connect": lambda t: span(t, 2, 4), "tls": lambda t: span(t, 3, 4), "dns": lambda t: span(t, 0, 1),
           "requestStart->responseStart": lambda t: span(t, 5, 6), "fetch->connectStart": lambda t: t[2], "connectEnd->requestStart": lambda t: span(t, 4, 5),
           "secureConnectionStart>0": lambda t: 0 if t[3] is None else 1}


def mann_whitney(a, b):
    """Two-sided p of the rank sum, normal approximation with ties."""
    pooled = sorted((v, side) for side, values in enumerate((a, b)) for v in values)
    n, rank_a, ties, i = len(pooled), 0.0, 0.0, 0
    while i < n:
        j = i
        while j < n and pooled[j][0] == pooled[i][0]:
            j += 1
        rank_a += sum(1 for k in range(i, j) if pooled[k][1] == 0) * (i + j + 1) / 2
        ties += (j - i) ** 3 - (j - i)
        i = j
    u = rank_a - len(a) * (len(a) + 1) / 2
    var = len(a) * len(b) / 12 * (n + 1 - ties / (n * (n - 1)))
    if var <= 0:
        return 1.0
    z = max(0.0, abs(u - len(a) * len(b) / 2) - 0.5) / math.sqrt(var)
    return math.erfc(z / math.sqrt(2))


def report(path: Path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    for row in rows:
        if "error" in row:
            print("ERROR", row["side"], row["load"], row["error"])
    for protocol in PROTOCOLS:
        for kind, what in (("s", "warm"), ("c", "cold")):
            got = {side: [[x for x in row.get("r", []) if x[0] == kind and x[1] > 0 and x[2]] for row in rows if row["side"] == side and row["protocol"] == protocol] for side in SIDES}
            used = {side: sorted({x[3] for load in got[side] for x in load}) for side in SIDES}
            print("\n== road=%s protocol=%s %s  nextHopProtocol=%s  requests=%s" % (ROAD, protocol, what, used, {s: sum(map(len, got[s])) for s in SIDES}))
            print("%-30s %-24s %-24s %-24s %9s %9s" % ("ms: mean/median/p90", *SIDES, "p o-r", "p s-r"))
            for name, value in METRICS.items():
                cells, means = [], {}
                for side in SIDES:
                    values = sorted(v for load in got[side] for x in load if (v := value(x[2])) is not None)
                    means[side] = [sum(v) / len(v) for load in got[side] if (v := [y for x in load if (y := value(x[2])) is not None])]
                    cells.append("-" if not values else "%.3f/%.3f/%.3f" % (sum(values) / len(values), values[len(values) // 2], values[int(len(values) * 0.9)]))
                p = ["-" if not means[s] or not means["retail"] else "%.2g" % mann_whitney(means[s], means["retail"]) for s in ("ours", "stock")]
                print("%-30s %-24s %-24s %-24s %9s %9s" % (name, *cells, *p))


STAMP = re.compile(r"^\d{4}-\d\d-\d\d (\d\d):(\d\d):(\d\d\.\d+) UTC - \[([^\]]*)\]: \w/(\w+) (.*)$")


def log_report(kind: str):
    """For each side: the warm requests (``kind``) of the main process's log, each from its channel's Init to the next one, and the median time of the first occurrence of every message since AsyncOpen."""
    for side in SIDES:
        windows, now = [], None
        for path in sorted(OUT.glob("moz-%s*" % side)):
            if ".child" in path.name:
                continue
            entries = []
            for line in path.read_text(errors="replace").splitlines():
                m = STAMP.match(line)
                if m:
                    entries.append([int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]), m[4].split(": ")[-1], m[6]])
                elif entries:
                    entries[-1][2] += " " + line.strip()
            for at, thread, text in entries:
                if "uri=" in text and "probe.test" in text:
                    now = [] if "/%s?" % kind in text and "%s.probe.test" % "h1" in text else None
                    if now is not None:
                        windows.append(now)
                if now is not None:
                    now.append((at, thread, re.sub(r"0x[0-9a-f]+|\b[0-9a-f]{8,}\b|\d+", "#", text)[:90]))
        seen = {}
        for window in windows:
            origin = next((at for at, _, text in window if text.startswith("nsHttpChannel::AsyncOpen [")), None)
            if origin is None:
                continue
            first = {}
            for at, thread, text in window:
                first.setdefault((thread, text), (at - origin) * 1000)
            for key, value in first.items():
                seen.setdefault(key, []).append(value)
        print("\n== log side=%s h1 /%s windows=%d" % (side, kind, len(windows)))
        for (thread, text), values in sorted(seen.items(), key=lambda item: sorted(item[1])[len(item[1]) // 2]):
            middle = sorted(values)[len(values) // 2]
            if len(values) >= 0.7 * len(windows) and -2 <= middle <= 20:
                print("%8.3f %4d %-14.14s %s" % (middle, len(values), thread, text))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / ("times-%s.jsonl" % ROAD)
    work = Path(tempfile.mkdtemp(prefix="probe-times-", dir=os.environ.get("RUNNER_TEMP")))
    lab = Lab(work)
    try:
        with open(path, "w") as sink:
            run(lab, sink)
    finally:
        lab.close()
        shutil.rmtree(work, ignore_errors=True)
        if path.exists():
            report(path)
        if LOG:
            log_report("s")


if __name__ == "__main__":
    main()
