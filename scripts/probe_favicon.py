"""Probe (not part of the suite): how often each browser asks for /favicon.ico after broken-gzip, per road, and in what order. Copies of the two browsers, the favicon actor logging each step."""
import json, math, os, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))

CHILD = "actors/LinkHandlerChild.sys.mjs"
PARENT = "actors/LinkHandlerParent.sys.mjs"
LOADER = "modules/FaviconLoader.sys.mjs"

PROBE_METHOD = """  probe(what) {
    try {
      this.sendAsyncMessage("Probe", { what, uri: this.document?.documentURI, at: Date.now() });
    } catch (e) {
      dump("PROBE send failed " + what + " " + e + "\\n");
    }
  }

"""


def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise SystemExit("probe: %s has %d of %r" % (path, text.count(old), old))
    path.write_text(text.replace(old, new), encoding="utf-8")


def instrument(binary, label):
    home = work / label
    shutil.copytree(Path(binary).resolve().parent, home, symlinks=True)
    log = work / (label + ".log")
    omni = home / "browser" / "omni.ja"
    tree = work / (label + "-omni")
    extract = ["7z", "x", "-y", "-bso0", "-o%s" % tree, str(omni)] if sys.platform == "win32" else ["unzip", "-q", str(omni), "-d", str(tree)]
    done = subprocess.run(extract)
    if done.returncode not in (0, 1, 2):
        raise SystemExit("probe: extract %d" % done.returncode)
    shutil.rmtree(tree / "jsloader", ignore_errors=True)
    child, parent, loader = tree / CHILD, tree / PARENT, tree / LOADER
    replace(child, "  addRootIcon() {\n", PROBE_METHOD + "  addRootIcon() {\n    this.probe(\"addRootIcon seen=\" + this.seenTabIcon + \" scheme=\" + this.document.documentURIObject.scheme);\n")
    replace(child, "  handleEvent(event) {\n", "  handleEvent(event) {\n    this.probe(\"event \" + event.type);\n")
    replace(parent, "  receiveMessage(aMsg) {\n", "  receiveMessage(aMsg) {\n    if (aMsg.name == \"Probe\") {\n      IOUtils.writeUTF8(%s, JSON.stringify(aMsg.data) + \"\\n\", { mode: \"appendOrCreate\" });\n      return;\n    }\n" % json.dumps(str(log)))
    replace(loader, "  addDefaultIcon(pageUri) {\n", "  addDefaultIcon(pageUri) {\n    this.actor.probe(\"addDefaultIcon \" + pageUri.spec);\n")
    replace(loader, "  loadIcons() {\n", "  loadIcons() {\n    this.actor.probe(\"loadIcons icons=\" + this.iconInfos.length);\n")
    replace(loader, "  async load(iconInfo) {\n    if (this._loader) {", "  async load(iconInfo) {\n    this.actor.probe(\"IconLoader.load \" + iconInfo.iconUri.spec);\n    if (this._loader) {")
    replace(loader, "this.tabIconLoader.load(tabIcon).catch(console.error);", "this.tabIconLoader.load(tabIcon).catch(e => this.actor.probe(\"load failed \" + e));")
    replace(loader, "  onPageHide() {\n    this.richIconLoader.cancel();", "  onPageHide() {\n    this.actor.probe(\"loader onPageHide armed=\" + this.iconTask.isArmed + \" icons=\" + this.iconInfos.length);\n    this.richIconLoader.cancel();")
    # The channel of the load: it can end after the window actor is gone, so it reports by the process message manager.
    replace(parent, "export class LinkHandlerParent", "Services.ppmm.addMessageListener(\"probe-channel\", m => IOUtils.writeUTF8(%s, JSON.stringify(m.data) + \"\\n\", { mode: \"appendOrCreate\" }));\n\nexport class LinkHandlerParent" % json.dumps(str(log)))
    replace(loader, "class IconLoader {", "function probeChannel(uri, what) {\n  Services.cpmm.sendAsyncMessage(\"probe-channel\", { what, uri, at: Date.now() });\n}\n\nfunction probeTimes(channel) {\n  try {\n    let t = channel.QueryInterface(Ci.nsITimedChannel);\n    let us = v => (v ? Math.round((v - t.asyncOpenTime) / 1000) : \"none\");\n    return \"connectStart=\" + us(t.connectStartTime) + \" requestStart=\" + us(t.requestStartTime) + \" responseStart=\" + us(t.responseStartTime);\n  } catch (e) {\n    return \"no times \" + e.name;\n  }\n}\n\nclass IconLoader {")
    replace(loader, "      this.channel.asyncOpen(this);\n", "      probeChannel(this.icon.iconUri.spec, \"channel open flags=\" + this.channel.loadFlags);\n      this.channel.asyncOpen(this);\n")
    replace(loader, "  onStartRequest() {}", "  onStartRequest(request) {\n    probeChannel(this.icon.iconUri.spec, \"channel onStart status=\" + request.status.toString(16) + \" \" + probeTimes(request));\n  }")
    replace(loader, "  async onStopRequest(request, statusCode) {\n", "  async onStopRequest(request, statusCode) {\n    probeChannel(this.icon.iconUri.spec, \"channel onStop status=\" + statusCode.toString(16) + \" \" + probeTimes(request));\n")
    replace(loader, "    this.channel.cancel(Cr.NS_BINDING_ABORTED);", "    probeChannel(this.icon.iconUri.spec, \"channel cancel\");\n    this.channel.cancel(Cr.NS_BINDING_ABORTED);")
    omni.unlink()
    with zipfile.ZipFile(omni, "w", zipfile.ZIP_STORED) as packed:
        for one in sorted(tree.rglob("*")):
            if one.is_file():
                packed.write(one, one.relative_to(tree).as_posix())
    return home / Path(binary).name, log


retail_copy, retail_log = instrument(os.environ["INVPW_RETAIL_FIREFOX"], "retail")
ours_copy, ours_log = instrument(os.environ["FF"], "ours")
os.environ["INVPW_RETAIL_FIREFOX"] = str(retail_copy)

import _broken_sites as sites  # noqa: E402

# The transport's own account of each side: MOZ_LOG of nsHttp and RequestContext alone (never the proxy module; the lab proxies carry no credentials), one file per browser, set just before that browser starts.
MOZ_LOGS = Path(os.environ["MOZLOG_DIR"])
MOZ_LOGS.mkdir(parents=True, exist_ok=True)


def logged(cls, side):
    enter = cls.__enter__

    def with_log(self, *a, **k):
        os.environ["MOZ_LOG"] = "timestamp,sync,nsHttp:5,RequestContext:5"
        os.environ["MOZ_LOG_FILE"] = str(MOZ_LOGS / ("%s-%s-%%PID" % (os.environ["PROBE_ROAD"], side)))  # one file per process: a later process of the same browser must not truncate it
        try:
            return enter(self, *a, **k)
        finally:
            del os.environ["MOZ_LOG"], os.environ["MOZ_LOG_FILE"]

    cls.__enter__ = with_log


logged(sites.CellRetailSession, "retail")
logged(sites.EndingPlaywright, "ours")

ROW = sites.ROWS["broken-gzip"]
ROADS = os.environ["PROBE_ROAD"].split(",")
READINGS = 10
FAVICON = (("https", "site", "GET", "/favicon.ico"),)

# Every side waits for the favicon (or the lab's linger) before its page goes away, so that closing or navigating away cancels nothing early.
SETTLED = []
_settle = sites.Road.settle


def settle(self, row, host, read, poke, since, expect=()):
    out = _settle(self, row, host, read, poke, since, expect or FAVICON)
    SETTLED.append((time.time() * 1000, out.get("uri", "")))
    return out


sites.Road.settle = settle

# The server's clock: when the gzip response had been written, and when the favicon request arrived.
SERVER = []
_answer = sites.BrokenServers._answer


def answer(self, request):
    arrived = time.time() * 1000
    keep = _answer(self, request)
    if request.path == "/favicon.ico":
        SERVER.append((arrived, request.host, "server: favicon request arrived"))
    elif request.host.endswith(".sites.test"):
        SERVER.append((time.time() * 1000, request.host, "server: response %s written" % request.path))
    return keep


sites.BrokenServers._answer = answer


def fisher(a, na, b, nb):
    """Two-sided Fisher exact p of a/na against b/nb."""
    k = a + b
    def p(x):
        return math.comb(na, x) * math.comb(nb, k - x) / math.comb(na + nb, k)
    seen = p(a)
    return min(1.0, sum(p(x) for x in range(max(0, k - nb), min(k, na) + 1) if p(x) <= seen * (1 + 1e-9)))


for name in ROADS:
    road = sites.Road(name, str(ours_copy), Path(tempfile.mkdtemp(prefix="probe-road-", dir=work)))
    road.repeating = ROW.name
    counts = {}
    try:
        for side, log, run in (("ours", ours_log, road.ours), ("retail", retail_log, road.theirs)):
            asked = done = 0
            for again in range(READINGS):
                before = len(log.read_text().splitlines()) if log and log.exists() else 0
                del SERVER[:], SETTLED[:]
                since = road.sites.mark()
                host = road.addresses(ROW, "goto-load", again)[0]
                failed = ""
                try:
                    run(ROW, "goto-load", again)
                except Exception as error:  # noqa: BLE001
                    failed = " raised %r" % error
                time.sleep(1)
                got = any(one[3] == "/favicon.ico" for one in road.sites.seen(host, since))
                lines = [json.loads(one) for one in log.read_text().splitlines()[before:]] if log and log.exists() else []
                lines = [one for one in lines if host.split(".")[0] + "." in (one["uri"] or "") or "start.test" not in (one["uri"] or "")]
                events = [(at, what) for at, who, what in SERVER if who == host]
                events += [(one["at"], "%s  [%s]" % (one["what"], (one["uri"] or "")[:70])) for one in lines]
                events += [(at, "client: reading settled, uri=%s" % uri[:70]) for at, uri in SETTLED]
                events.sort()
                start = next((at for at, what in events if what.startswith("server: response /")), events[0][0] if events else 0)
                if not failed:
                    done += 1
                    asked += got
                print("READING road=%s side=%s n=%d asked=%s%s" % (name, side, again, got, failed))
                for at, what in events:
                    print("    %+6d %s" % (at - start, what))
                sys.stdout.flush()
            counts[side] = (asked, done)
            print("TOTAL os=%s road=%s side=%s favicon %d/%d" % (sys.platform, name, side, asked, done), flush=True)
        ours, retail = counts["ours"], counts["retail"]
        print("FISHER os=%s road=%s ours %d/%d retail %d/%d p=%.6f" % (sys.platform, name, *ours, *retail, fisher(*ours, *retail)), flush=True)
    finally:
        road.close()
