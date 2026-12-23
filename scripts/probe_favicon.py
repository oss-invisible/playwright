"""Probe (not part of the suite): where the /favicon.ico request of broken-gzip is lost. Copies of the two browsers, the favicon actor logging each step."""
import json, os, shutil, subprocess, sys, tempfile, time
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
    done = subprocess.run(["unzip", "-q", str(omni), "-d", str(tree)])
    if done.returncode not in (0, 1, 2):
        raise SystemExit("probe: unzip %d" % done.returncode)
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
    subprocess.run(["zip", "-q", "-r", "-9", "-X", "-D", str(omni), "."], cwd=tree, check=True)
    return home / Path(binary).name, log


retail_copy, retail_log = instrument(os.environ["INVPW_RETAIL_FIREFOX"], "retail")
ours_copy, ours_log = instrument(os.environ["FF"], "ours")
os.environ["INVPW_RETAIL_FIREFOX"] = str(retail_copy)

import _broken_sites as sites  # noqa: E402

FAVICON = (("https", "site", "GET", "/favicon.ico"),)
row = sites.ROWS["broken-gzip"]
for name in ("direct", "http_proxy"):
    road = sites.Road(name, str(ours_copy), Path(tempfile.mkdtemp(prefix="probe-road-", dir=work)))
    road.repeating = row.name
    try:
        for way in ("goto-load", "open"):
            for side, log in (("ours", ours_log), ("retail", retail_log)):
                asked = 0
                for again in range(1, sites.REPEATS):
                    before = len(log.read_text().splitlines()) if log.exists() else 0
                    since = road.sites.mark()
                    host = road.addresses(row, way, again)[0]
                    try:
                        if side == "ours":
                            road.ours(row, way, again, FAVICON)
                        else:
                            road.theirs(row, way, again)
                            time.sleep(4)
                        failed = ""
                    except Exception as error:  # noqa: BLE001
                        failed = " raised %r" % error
                    got = any(one[3] == "/favicon.ico" for one in road.sites.seen(host, since))
                    asked += got
                    lines = [json.loads(one) for one in log.read_text().splitlines()[before:]] if log.exists() else []
                    lines = [one for one in lines if host.split(".")[0] + "." in (one["uri"] or "") or "start.test" not in (one["uri"] or "")]
                    start = lines[0]["at"] if lines else 0
                    print("READING road=%s way=%s side=%s n=%d server_favicon=%s%s" % (name, way, side, again, got, failed))
                    for one in lines:
                        print("    +%5d %s  [%s]" % (one["at"] - start, one["what"], (one["uri"] or "")[:90]))
                print("TOTAL road=%s way=%s side=%s favicon %d/%d" % (name, way, side, asked, sites.REPEATS - 1), flush=True)
    finally:
        road.close()
