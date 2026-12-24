"""Probe (not part of the suite): fetchStart of a navigation by click (F264) and the favicon of broken-gzip (F232), the arms in turn on one runner.

Arms: retail (Marionette); ours (our client, so Juggler drives); oursmn (our binary by Marionette, the Juggler actors registered, no pipe); noactors (oursmn with a copy of omni.ja that does
not register the actors); ours78 (the binary of the candidate of the next engine by Marionette). One browser per arm; every reading of a row is on a name the browser of its arm has not seen.
The names stay under SHARE_READINGS: the table of the lab holds no other (a name outside it is a 502 of the proxy, and the page never loads).

Criterion, written before any number, each road and each runner on its own, never added across runners:
F264: the share of readings with fetchStart > 0, only readings whose page loaded. An arm differs from retail when its share is above retail's on all 8 runners of the road (sign test p=0.0078; a tie is not above).
"noactors goes back to retail": oursmn is above retail on all 8 and noactors is not.
F232: only the runners where retail asked for the favicon at least once are counted; on them the arm's count is read against retail's (Fisher, SHARE_P)."""
import json, os, re, shutil, struct, sys, tempfile, time, zlib
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))

import _broken_sites as sites  # noqa: E402

ROAD = os.environ["PROBE_ROAD"]
RUNNER = os.environ["PROBE_RUNNER"]
READINGS = sites.SHARE_READINGS - 1
CLICK, GZIP = sites.ROWS["secure-connection-share"], sites.ROWS["broken-gzip"]
FAVICON = (("https", "site", "GET", "/favicon.ico"),)
CALL = b"ActorManagerParent.addJSWindowActors("
NOTHING = b"void" + b" " * (len(CALL) - 5) + b"("

_settle = sites.Road.settle


def settle(self, row, host, read, poke, since, expect=()):
    return _settle(self, row, host, read, poke, since, expect or (FAVICON if row.name == GZIP.name else ()))


sites.Road.settle = settle
_prefs = sites.Road._retail_prefs


def retail_prefs(self, refused):
    prefs = _prefs(self, refused)
    if self.name == "direct":
        prefs["network.dns.localDomains"] = ",".join(self.again[CLICK.name] + self.again[GZIP.name] + list(self.hosts))
    return prefs


sites.Road._retail_prefs = retail_prefs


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
        if bytes(data[at + 46:at + 46 + nlen]).endswith(b"juggler/components/Juggler.js"):
            found.append((at, local, method, csize))
        at += 4
    if len(found) != 1:
        raise RuntimeError("%s holds %d Juggler.js" % (omni, len(found)))
    at, local, method, csize = found[0]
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


OURS = Path(os.environ["FF"]).resolve()
shutil.copytree(OURS.parent, work / "noactors", symlinks=True)
unregister(work / "noactors" / "omni.ja")
MARIONETTE = {"retail": str(sites.retail.retail_executable()), "oursmn": str(OURS), "noactors": str(work / "noactors" / OURS.name), "ours78": os.environ["FF78"]}
ARMS = ("retail", "ours", "oursmn", "noactors", "ours78")

cpu = next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), "?")
print("RUNNER road=%s runner=%s cpus=%s cpu=%s" % (ROAD, RUNNER, os.cpu_count(), cpu), flush=True)
for arm, binary in dict(MARIONETTE, ours=str(OURS)).items():
    ini = Path(binary).parent / "application.ini"
    print("BINARY arm=%s %s" % (arm, " ".join(l for l in ini.read_text().splitlines() if l.startswith("BuildID="))), flush=True)

road = sites.Road(ROAD, str(OURS), Path(tempfile.mkdtemp(prefix="probe-road-", dir=work)))
road.repeating = CLICK.name
LOADED, ASKED, STARTS = {}, {}, {}
open_sessions = {}


def reading(arm, row, n):
    sites.LINGER_S = 5.0 if row is GZIP else 1.0
    way = "goto-load" if row is GZIP else "click"
    if arm == "ours":
        run = road.ours
    else:
        road._pair = (key, (browser, open_sessions[arm]))
        run = road.theirs
    since = road.sites.mark()
    host = road.addresses(row, way, n)[0]
    began, failed, out = time.time(), "", {}
    try:
        out = run(row, way, n)
    except Exception as error:  # noqa: BLE001
        failed = " raised %r" % str(error)[:200]
    finally:
        road._pair = (key, (browser, retail_session))
    time.sleep(1)
    seen = road.sites.seen(host, since)
    loaded = not failed and any(one[3] == row.path for one in seen)
    favicon = any(one[3] == "/favicon.ico" for one in seen)
    timing = out.get("timing") or ""
    if loaded:
        LOADED[(arm, row.name)] = LOADED.get((arm, row.name), 0) + 1
        if row is GZIP:
            ASKED[arm] = ASKED.get(arm, 0) + favicon
        elif timing:
            STARTS.setdefault(arm, []).append(json.loads(timing)[0])
    print("READING road=%s runner=%s arm=%s row=%s n=%d took=%.1f loaded=%s favicon=%s timing=%s%s" % (
        ROAD, RUNNER, arm, row.name, n, time.time() - began, loaded, favicon, timing, failed), flush=True)


try:
    road.pair(False)
    key, (browser, retail_session) = road._pair
    open_sessions["retail"] = retail_session
    for arm in ARMS:
        if arm in ("retail", "ours"):
            continue
        session = sites.CellRetailSession(MARIONETTE[arm], road._retail_prefs(False), {}, trust_model=road.model,
                                          session_parameters={"pageLoadStrategy": "none", "unhandledPromptBehavior": "ignore"})
        session.__enter__()
        open_sessions[arm] = session
    # one reading per arm in turn, the order rotating, so a slow spell of the runner falls on all of them
    for row in (CLICK, GZIP):
        for n in range(1, READINGS + 1):
            for k in range(len(ARMS)):
                reading(ARMS[(n + k) % len(ARMS)], row, n)
finally:
    for arm, session in open_sessions.items():
        if arm != "retail":
            session.__exit__(None, None, None)
    road.close()
    for arm in ARMS:
        values = sorted(STARTS.get(arm, []))
        print("TOTAL row=click road=%s runner=%s arm=%s loaded=%d fetchStart_above_0=%d/%d median=%s max=%s" % (
            ROAD, RUNNER, arm, LOADED.get((arm, CLICK.name), 0), sum(v > 0 for v in values), len(values),
            values[len(values) // 2] if values else "-", values[-1] if values else "-"), flush=True)
        done = LOADED.get((arm, GZIP.name), 0)
        print("TOTAL row=gzip road=%s runner=%s arm=%s favicon %d/%d" % (ROAD, RUNNER, arm, ASKED.get(arm, 0), done), flush=True)
