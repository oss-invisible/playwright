"""Probe (not part of the suite): how often /favicon.ico of broken-gzip reaches the server through the HTTP proxy, READINGS per arm, no instrument, each runner on its own.

One driver for every arm (Marionette, one process per arm for all its readings, the same user.js, proxy, server and lab root), the arms in turn:
retail; noactors (a copy of our binary whose omni.ja does not register the JugglerFrame actors); noimports (noactors whose Juggler.js imports nothing of juggler either);
retail_ouromni (a copy of retail with the omni.ja of noimports: our toolkit scripts on Mozilla's binaries).

Criterion, written before any number: the difference is real if our arms read 0 on every runner and retail reads above 0 on every runner; otherwise it is runner noise. Nothing is added across runners."""
import json, os, re, shutil, struct, sys, tempfile, time, zlib
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))
logs = Path("probe-logs").resolve()
logs.mkdir(exist_ok=True)

import _broken_sites as sites  # noqa: E402

sites.LINGER_S = 5.0
ROW = sites.ROWS["broken-gzip"]
READINGS = 40
RUNNER = os.environ["PROBE_RUNNER"]
FAVICON = (("https", "site", "GET", "/favicon.ico"),)
CALL = b"ActorManagerParent.addJSWindowActors("
NOTHING = b"void" + b" " * (len(CALL) - 5) + b"("

_settle = sites.Road.settle


def settle(self, row, host, read, poke, since, expect=()):
    return _settle(self, row, host, read, poke, since, expect or FAVICON)


sites.Road.settle = settle


def unregister(omni, imports=False):
    """Rewrites juggler/components/Juggler.js inside omni.ja in place: the call that registers the actors becomes `void (...)`; with `imports` the top-level lines that load juggler scripts become blank."""
    data = bytearray(omni.read_bytes())
    at, found = 0, []
    while True:
        at = data.find(b"PK\x01\x02", at)
        if at < 0:
            break
        method, = struct.unpack_from("<H", data, at + 10)
        crc, csize, usize, nlen = struct.unpack_from("<IIIH", data, at + 16)
        local, = struct.unpack_from("<I", data, at + 42)
        name = bytes(data[at + 46:at + 46 + nlen])
        if name.endswith(b"juggler/components/Juggler.js"):
            found.append((at, local, method, crc, csize, name))
        at += 4
    if len(found) != 1:
        raise RuntimeError("%s holds %d Juggler.js" % (omni, len(found)))
    at, local, method, crc, csize, name = found[0]
    lnlen, lextra = struct.unpack_from("<HH", data, local + 26)
    start = local + 30 + lnlen + lextra
    raw = bytes(data[start:start + csize])
    text = zlib.decompress(raw, -15) if method == 8 else raw
    if text.count(CALL) != 1:
        raise RuntimeError("the call is in Juggler.js %d times" % text.count(CALL))
    text = text.replace(CALL, NOTHING)
    if imports:
        head = text.index(b"// Load SimpleChannel")
        tail = text.index(b"const helper = new Helper();") + len(b"const helper = new Helper();")
        text = text[:head] + re.sub(rb"[^\n]", b" ", text[head:tail]) + text[tail:]
    if method == 8:
        pack = zlib.compressobj(9, zlib.DEFLATED, -15)
        out = pack.compress(text) + pack.flush()
    else:
        out = text
    if len(out) > csize:
        raise RuntimeError("the new entry is %d bytes, the old one %d" % (len(out), csize))
    data[start:start + len(out)] = out
    for head in (local + 14, at + 16):
        struct.pack_into("<III", data, head, zlib.crc32(text), len(out), len(text))
    omni.write_bytes(bytes(data))
    print("PATCHED %s entry=%s method=%d size=%d->%d" % (omni, name.decode(), method, csize, len(out)), flush=True)


OURS = Path(os.environ["FF"]).resolve()
RETAIL = Path(sites.retail.retail_executable()).resolve()
binaries = {"retail": str(RETAIL)}
for arm, imports in (("noactors", False), ("noimports", True)):
    shutil.copytree(OURS.parent, work / arm, symlinks=True)
    unregister(work / arm / "omni.ja", imports)
    binaries[arm] = str(work / arm / OURS.name)
shutil.copytree(RETAIL.parent, work / "retail_ouromni", symlinks=True)
shutil.copyfile(work / "noimports" / "omni.ja", work / "retail_ouromni" / "omni.ja")
binaries["retail_ouromni"] = str(work / "retail_ouromni" / RETAIL.name)
ARMS = tuple(binaries)
for arm, binary in binaries.items():
    ini = Path(binary).parent / "application.ini"
    print("BINARY arm=%s %s" % (arm, " ".join(l for l in ini.read_text().splitlines() if l.startswith(("Version=", "BuildID=", "SourceStamp=")))), flush=True)

LOADED_JS = """
const [resolve] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
let actor;
try { win.gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.getActor("JugglerFrame"); actor = "registered"; }
catch (e) { actor = "absent " + e.name; }
const out = ["actor=" + actor];
for (const name of ["TargetRegistry.js", "NetworkObserver.js", "protocol/Dispatcher.js", "Helper.js"])
  out.push(name.split("/").pop() + "=" + Cu.isESModuleLoaded("resource://gre/modules/juggler/" + name));
resolve(out.join(" "));
"""

road = sites.Road(os.environ["PROBE_ROAD"], str(OURS), Path(tempfile.mkdtemp(prefix="probe-road-", dir=work)))
road.repeating = ROW.name
TALLY = {}


def session_of(arm):
    return sites.CellRetailSession(binaries[arm], road._retail_prefs(False), {}, trust_model=road.model,
                                   session_parameters={"pageLoadStrategy": "none", "unhandledPromptBehavior": "ignore"})


def chrome(session, script, *args):
    return session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": script, "args": list(args)})["value"]


def visit(session, again):
    road._pair = ((False, ""), (None, session))
    host = road.addresses(ROW, "goto-load", again)[0]
    since = road.sites.mark()
    road.theirs(ROW, "goto-load", again)
    time.sleep(1)
    return any(one[3] == "/favicon.ico" for one in road.sites.seen(host, since))


def control(arm, again):
    session = session_of(arm)
    session.__enter__()
    try:
        time.sleep(1)
        visit(session, again)
        print("CONTROL runner=%s arm=%s %s" % (RUNNER, arm, chrome(session, LOADED_JS)), flush=True)
    finally:
        road._pair = None
        session.__exit__(None, None, None)


open_sessions = {}
try:
    for k, arm in enumerate(ARMS):
        try:
            control(arm, k + 1)
        except Exception as error:  # noqa: BLE001
            print("CONTROL runner=%s arm=%s dropped: %r" % (RUNNER, arm, error), flush=True)
            ARMS = tuple(a for a in ARMS if a != arm)
    for arm in ARMS:
        open_sessions[arm] = session_of(arm)
        open_sessions[arm].__enter__()
    # one reading per arm in turn, so a slow spell of the runner falls on all of them; the order rotates
    for n in range(READINGS):
        for k in range(len(ARMS)):
            arm = ARMS[(n + k) % len(ARMS)]
            began, failed, got = time.time(), "", False
            try:
                got = visit(open_sessions[arm], (list(binaries).index(arm) + 1) * READINGS + n)
            except Exception as error:  # noqa: BLE001
                failed = " raised %r" % error
            asked, done = TALLY.get(arm, (0, 0))
            if not failed:
                TALLY[arm] = (asked + got, done + 1)
            print("READING runner=%s arm=%s n=%d took=%.1f asked=%s%s" % (RUNNER, arm, n, time.time() - began, got, failed), flush=True)
finally:
    road._pair = None
    for session in open_sessions.values():
        session.__exit__(None, None, None)
    road.close()
    base = TALLY.get("retail", (0, 0))
    for arm, (asked, done) in TALLY.items():
        line = "TOTAL runner=%s arm=%s favicon %d/%d" % (RUNNER, arm, asked, done)
        if arm != "retail" and done and base[1]:
            line += " fisher_p_vs_retail=%.3g" % sites.fisher_exact(asked, done, base[0], base[1])
        print(line, flush=True)
