"""Probe (not part of the suite): which part of our launch moves fetchStart of a click (F264) and loses the favicon of broken-gzip (F232). The arms in turn on one runner.

Arms: retail (Marionette); prefs (the engine of the next candidate by Marionette with the preferences of the core, no pipe); juggler (that engine driven by our client's Juggler with the
preferences of the lab only, a context per reading); all (the client of the core, a context per reading); allnonet (all, with a copy of omni.ja that does not construct NetworkObserver).
The names stay under SHARE_READINGS: the table of the lab holds no other.

Criterion, written before any number, each road and each runner on its own, never added across runners:
F264: the share of readings with fetchStart > 0, only readings whose page loaded. An arm differs from retail when its share is above retail's on all 8 runners of the road (sign test p=0.0078; a tie is not above).
F232: only the runners where retail asked for the favicon at least once are counted; on them the arm differs when its count is below retail's with Fisher p < SHARE_P."""
import json, os, queue, re, shutil, struct, sys, tempfile, threading, time, zlib
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))

import _broken_sites as sites  # noqa: E402

ROAD = os.environ["PROBE_ROAD"]
RUNNER = os.environ["PROBE_RUNNER"]
READINGS = sites.SHARE_READINGS - 1
CLICK, GZIP = sites.ROWS["secure-connection-share"], sites.ROWS["broken-gzip"]
FAVICON = (("https", "site", "GET", "/favicon.ico"),)
# The construction of NetworkObserver, and the early proxy hold it adopts: left registered with nobody to release it, the hold would keep every proxied channel.
DROPS = ((rb"new NetworkObserver\([^;]*\);", b"void 0;", True), (rb"EarlyProxyHold\.register\(\)", b"null", False))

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


def drop(omni):
    """Rewrites juggler/components/Juggler.js inside omni.ja in place, each match of DROPS becoming its stand-in padded to the same length."""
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
    for pattern, stand_in, needed in DROPS:
        hits = re.findall(pattern, text)
        print("DROP %r x%d" % (pattern, len(hits)), flush=True)
        if len(hits) > 1 or (needed and not hits):
            raise RuntimeError("%r is in Juggler.js %d times" % (pattern, len(hits)))
        for hit in hits:
            text = text.replace(hit, stand_in.ljust(len(hit)))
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


FF78 = Path(os.environ["FF78"]).resolve()
shutil.copytree(FF78.parent, work / "nonet", symlinks=True)
drop(work / "nonet" / "omni.ja")
ARMS = ("retail", "prefs", "juggler", "all", "allnonet")

cpu = next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), "?")
print("RUNNER road=%s runner=%s cpus=%s cpu=%s" % (ROAD, RUNNER, os.cpu_count(), cpu), flush=True)
print("BINARY 78 %s" % " ".join(l for l in (FF78.parent / "application.ini").read_text().splitlines() if l.startswith("BuildID=")), flush=True)


class Own:
    """A thread of its own for one sync Playwright: a second one cannot start on a thread that has one."""

    def __init__(self):
        self.asked, self.said = queue.Queue(), queue.Queue()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while True:
            call = self.asked.get()
            if call is None:
                return
            try:
                self.said.put((call(), None))
            except BaseException as error:  # noqa: BLE001 - handed to the caller
                self.said.put((None, error))

    def __call__(self, call):
        self.asked.put(call)
        out, error = self.said.get()
        if error is not None:
            raise error
        return out


def profile():
    path = Path(tempfile.mkdtemp(prefix="probe-profile-", dir=work))
    sites.copy_trust_model(road.model, path)
    return path


def client(binary):
    """The browser of the client of the core, launched as Road.pair launches ours."""
    prefs = road._retail_prefs(False)
    launch = {"extra_prefs": prefs} if road.name == "direct" else {
        "proxy": road.proxy.proxy, "extra_prefs": {**sites.GESTURE_NEVER_EXPIRES, "network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **sites.DOH_PROVIDER_PREFS}}
    session = sites.EndingPlaywright(seed=42, binary_path=str(binary), headless=True, humanize=False, timezone="America/New_York", locale="en-US", profile_dir=profile(), **launch)
    context = session.__enter__()
    session._patch_new_context_defaults(context.browser)
    return context.browser, lambda: session.__exit__(None, None, None)


def juggler_only(binary):
    from invisible_playwright._pw.sync_api import sync_playwright

    manager = sync_playwright()
    driver = manager.__enter__()
    context = driver.firefox.launch_persistent_context(str(profile()), executable_path=str(binary), headless=True, firefox_user_prefs=road._retail_prefs(False))

    def end():
        context.close()
        manager.__exit__(None, None, None)

    return context.browser, end


def core_prefs():
    """What the core writes into the profile of a launch of ours."""
    path = profile()
    session = sites.EndingPlaywright(seed=42, binary_path=str(FF78), headless=True, humanize=False, timezone="America/New_York", locale="en-US", profile_dir=path)
    session.__enter__()
    session.__exit__(None, None, None)
    found = {}
    for line in (path / "user.js").read_text(encoding="utf-8").splitlines():
        if line.startswith("user_pref(") and line.endswith(");"):
            name, value = json.loads("[" + line[len("user_pref("):-2] + "]")
            found[name] = value
    return found


def marionette(binary, under):
    usual = sites.retail.PROFILE_PREFS
    sites.retail.PROFILE_PREFS = {**under, **usual}
    try:
        session = sites.CellRetailSession(str(binary), road._retail_prefs(False), {}, trust_model=road.model,
                                          session_parameters={"pageLoadStrategy": "none", "unhandledPromptBehavior": "ignore"})
        session.__enter__()
    finally:
        sites.retail.PROFILE_PREFS = usual
    return session


road = sites.Road(ROAD, str(FF78), Path(tempfile.mkdtemp(prefix="probe-road-", dir=work)))
road.repeating = CLICK.name
KEY = (False, CLICK.name if ROAD == "direct" else "")
LOADED, ASKED, STARTS, FAILS = {}, {}, {}, {}
sessions, ours, enders = {}, {}, []


def reading(arm, row, n):
    if FAILS.get((arm, row.name), 0) >= 3:
        return
    sites.LINGER_S = 5.0 if row is GZIP else 1.0
    way = "goto-load" if row is GZIP else "click"
    since = road.sites.mark()
    host = road.addresses(row, way, n)[0]
    began, failed, out = time.time(), "", {}
    try:
        if arm in sessions:
            road._pair = (KEY, (None, sessions[arm]))
            out = road.theirs(row, way, n)
        else:
            thread, browser = ours[arm]

            def drive():
                context = browser.new_context()
                try:
                    return road._drive(context, context.new_page, row, way, n)
                finally:
                    context.close()

            out = thread(drive)
    except Exception as error:  # noqa: BLE001
        failed = " raised %r" % str(error)[:200]
    time.sleep(1)
    seen = road.sites.seen(host, since)
    loaded = any(one[3] == row.path for one in seen)
    favicon = any(one[3] == "/favicon.ico" for one in seen)
    timing = out.get("timing") or ""
    FAILS[(arm, row.name)] = FAILS.get((arm, row.name), 0) + 1 if failed or not loaded else 0
    if loaded:
        LOADED[(arm, row.name)] = LOADED.get((arm, row.name), 0) + 1
        if row is GZIP:
            ASKED[arm] = ASKED.get(arm, 0) + favicon
        elif timing:
            STARTS.setdefault(arm, []).append(json.loads(timing)[0])
    print("READING road=%s runner=%s arm=%s row=%s n=%d took=%.1f loaded=%s favicon=%s timing=%s%s" % (
        ROAD, RUNNER, arm, row.name, n, time.time() - began, loaded, favicon, timing, failed), flush=True)


try:
    under = core_prefs()
    print("CORE prefs %d" % len(under), flush=True)
    sessions["retail"] = marionette(sites.retail.retail_executable(), {})
    enders.append(lambda: sessions["retail"].__exit__(None, None, None))
    sessions["prefs"] = marionette(FF78, under)
    enders.append(lambda: sessions["prefs"].__exit__(None, None, None))
    for arm, start, binary in (("juggler", juggler_only, FF78), ("all", client, FF78), ("allnonet", client, work / "nonet" / FF78.name)):
        thread = Own()
        try:
            browser, end = thread(lambda begin=start, at=binary: begin(at))
        except Exception as error:  # noqa: BLE001
            print("NOLAUNCH arm=%s %r" % (arm, str(error)[:300]), flush=True)
            continue
        ours[arm] = (thread, browser)
        enders.append(lambda t=thread, e=end: t(e))
    for row in (CLICK, GZIP):
        for n in range(1, READINGS + 1):
            for k in range(len(ARMS)):
                arm = ARMS[(n + k) % len(ARMS)]
                if arm in sessions or arm in ours:
                    reading(arm, row, n)
finally:
    for arm in ARMS:
        values = sorted(STARTS.get(arm, []))
        print("TOTAL row=click road=%s runner=%s arm=%s loaded=%d fetchStart_above_0=%d/%d median=%s max=%s" % (
            ROAD, RUNNER, arm, LOADED.get((arm, CLICK.name), 0), sum(v > 0 for v in values), len(values),
            values[len(values) // 2] if values else "-", values[-1] if values else "-"), flush=True)
        print("TOTAL row=gzip road=%s runner=%s arm=%s favicon %d/%d" % (ROAD, RUNNER, arm, ASKED.get(arm, 0), LOADED.get((arm, GZIP.name), 0)), flush=True)
    road._pair = None
    for end in reversed(enders):
        try:
            end()
        except Exception as error:  # noqa: BLE001
            print("END %r" % str(error)[:200], flush=True)
    road.close()
