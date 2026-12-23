"""Probe (not part of the suite): how often /favicon.ico of broken-gzip reaches the server through the HTTP proxy, READINGS per arm, no instrument.

One driver for the four arms (Marionette, one process per arm for all its readings, the same user.js, proxy, server and lab root), so one thing changes between them:
retail; ours77 (our binary as it is, no Juggler client); noactors (a copy of ours77 whose omni.ja does not register the JugglerFrame actors); ours78 (the binary of the candidate, as it is).
Before the readings are read, a control outside them: a profile of one visit per arm says which juggler URLs appear in which process.

Criterion, written before any number: an arm is "under retail" when its count is lower and the two-sided Fisher p is < SHARE_P (0.001) of the bench."""
import json, os, re, shutil, struct, sys, tempfile, time, zlib
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))
logs = Path("probe-logs").resolve()
logs.mkdir(exist_ok=True)

import _broken_sites as sites  # noqa: E402

sites.LINGER_S = 5.0
ROW = sites.ROWS["broken-gzip"]
READINGS = 20
FAVICON = (("https", "site", "GET", "/favicon.ico"),)
CALL = b"ActorManagerParent.addJSWindowActors("
NOTHING = b"void" + b" " * (len(CALL) - 5) + b"("

_settle = sites.Road.settle


def settle(self, row, host, read, poke, since, expect=()):
    return _settle(self, row, host, read, poke, since, expect or FAVICON)


sites.Road.settle = settle


def unregister(omni):
    """Rewrites juggler/components/Juggler.js inside omni.ja in place: the call that registers the actors becomes `void (...)`."""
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
shutil.copytree(OURS.parent, work / "noactors", symlinks=True)
unregister(work / "noactors" / "omni.ja")
binaries = {"retail": sites.retail.retail_executable(), "ours77": str(OURS), "noactors": str(work / "noactors" / OURS.name),
            "ours78": os.environ["FF78"]}
ARMS = tuple(binaries)
for arm, binary in binaries.items():
    ini = Path(binary).parent / "application.ini"
    print("BINARY arm=%s %s" % (arm, " ".join(l for l in ini.read_text().splitlines() if l.startswith(("Version=", "BuildID=", "SourceStamp=")))), flush=True)

START_JS = """
const [resolve] = arguments;
Services.profiler.StartProfiler(1 << 22, 1, ["js", "ipcmessages"], ["GeckoMain"]).then(() => resolve("ok"), e => resolve(String(e)));
"""
DUMP_JS = """
const [path, resolve] = arguments;
Services.profiler.dumpProfileToFileAsync(path).then(() => Services.profiler.StopProfiler()).then(() => resolve("ok"), e => resolve(String(e)));
"""
ACTOR_JS = """
const [resolve] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
try { win.gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.getActor("JugglerFrame"); resolve("registered"); }
catch (e) { resolve("absent " + e.name); }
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
        started = chrome(session, START_JS)
        visit(session, again)
        actor = chrome(session, ACTOR_JS)
        path = logs / ("control-%s.json" % arm)
        dumped = chrome(session, DUMP_JS, str(path))
    finally:
        road._pair = None
        session.__exit__(None, None, None)
    profile = json.loads(path.read_text(errors="replace"))
    processes, todo = [], [profile]
    while todo:
        one = todo.pop()
        processes.append(one)
        todo.extend(one.get("processes", []))
    seen = {}
    for one in processes:
        own = {k: v for k, v in one.items() if k != "processes"}
        kinds = sorted({str(t.get("processType")) for t in own.get("threads", [])})
        urls = set(re.findall(r"(?:resource|chrome)://[\w./-]*[Jj]uggler[\w./-]*", json.dumps(own)))
        for kind in kinds:
            seen.setdefault(kind, set()).update(urls)
    for kind, urls in sorted(seen.items()):
        print("CONTROL arm=%s process=%s juggler_urls=%d %s" % (arm, kind, len(urls), " ".join(sorted(u.rsplit("/", 1)[-1] for u in urls))), flush=True)
    print("CONTROL arm=%s actor=%s start=%s dump=%s processes=%d" % (arm, actor, started, dumped, len(processes)), flush=True)


open_sessions = {}
try:
    for k, arm in enumerate(ARMS[1:]):
        control(arm, k + 1)
    for arm in ARMS:
        open_sessions[arm] = session_of(arm)
        open_sessions[arm].__enter__()
    # one reading per arm in turn, so a slow spell of the runner falls on all of them; the order rotates
    for n in range(READINGS):
        for k in range(len(ARMS)):
            arm = ARMS[(n + k) % len(ARMS)]
            began, failed, got = time.time(), "", False
            try:
                got = visit(open_sessions[arm], (ARMS.index(arm) + 1) * READINGS + n)
            except Exception as error:  # noqa: BLE001
                failed = " raised %r" % error
            asked, done = TALLY.get(arm, (0, 0))
            if not failed:
                TALLY[arm] = (asked + got, done + 1)
            print("READING arm=%s n=%d took=%.1f asked=%s%s" % (arm, n, time.time() - began, got, failed), flush=True)
finally:
    road._pair = None
    for session in open_sessions.values():
        session.__exit__(None, None, None)
    road.close()
    base = TALLY.get("retail", (0, 0))
    for arm, (asked, done) in TALLY.items():
        line = "TOTAL arm=%s favicon %d/%d" % (arm, asked, done)
        if arm != "retail" and done and base[1]:
            p = sites.fisher_exact(asked, done, base[0], base[1])
            line += " fisher_p_vs_retail=%.3g under_retail=%s" % (p, p < sites.SHARE_P and asked / done < base[0] / base[1])
        print(line, flush=True)
