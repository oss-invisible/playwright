"""Probe (not part of the suite). Third form, arms: retail, all (the product), traced (the product on a copy of omni.ja whose class methods are timed to the Juggler trace),
rethrow (a copy where NetworkRequest no longer keeps the exceptions of the channel's listener). Earlier form: which part of our launch moves fetchStart of a click (F264) and loses the favicon of broken-gzip (F232). The arms in turn on one runner.

Arms: retail (Marionette); prefs (the engine of the next candidate by Marionette with the preferences of the core, no pipe); juggler (that engine driven by our client's Juggler with the
preferences of the lab only, a context per reading); all (the client of the core, a context per reading); allnonet (all, with a copy of omni.ja that does not construct NetworkObserver).
The names stay under SHARE_READINGS: the table of the lab holds no other.

Criterion, written before any number, each road and each runner on its own, never added across runners:
F264: the share of readings with fetchStart > 0, only readings whose page loaded. An arm differs from retail when its share is above retail's on all 8 runners of the road (sign test p=0.0078; a tie is not above).
F232: only the runners where retail asked for the favicon at least once are counted; on them the arm differs when its count is below retail's with Fisher p < SHARE_P."""
import json, os, queue, re, shutil, struct, sys, tempfile, threading, time, zipfile, zlib
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))

import _broken_sites as sites  # noqa: E402

ROAD = os.environ["PROBE_ROAD"]
RUNNER = os.environ["PROBE_RUNNER"]
READINGS = sites.SHARE_READINGS - 1
CLICK, GZIP = sites.ROWS["secure-connection-share"], sites.ROWS["broken-gzip"]
FAVICON = (("https", "site", "GET", "/favicon.ico"),)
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


def entries(omni):
    """(name, bytes) of every entry, read from the central directory (zipfile does not read the optimized layout of omni.ja)."""
    data = omni.read_bytes()
    at = data.find(b"PK\x01\x02")
    while at >= 0 and data[at:at + 4] == b"PK\x01\x02":
        method, = struct.unpack_from("<H", data, at + 10)
        csize, = struct.unpack_from("<I", data, at + 20)
        nlen, extra, comment = struct.unpack_from("<HHH", data, at + 28)
        local, = struct.unpack_from("<I", data, at + 42)
        name = data[at + 46:at + 46 + nlen].decode("utf-8")
        lnlen, lextra = struct.unpack_from("<HH", data, local + 26)
        start = local + 30 + lnlen + lextra
        raw = data[start:start + csize]
        yield name, zlib.decompress(raw, -15) if method == 8 else raw
        at += 46 + nlen + extra + comment


SAY = "try{ChromeUtils.importESModule('resource://gre/modules/juggler/Trace.js').trace('probe',%s,%s);}catch(e){}"
# The files whose class methods are timed (SimpleChannel.js and Helper.js also run in workers, without ChromeUtils: left alone).
TIMED = ("juggler/content/FrameTree.js", "juggler/content/PageAgent.js", "juggler/JugglerFrameChild.sys.mjs", "juggler/JugglerFrameParent.sys.mjs",
         "juggler/NetworkObserver.js", "juggler/TargetRegistry.js", "juggler/FrameNavigations.js", "juggler/FrameLifecycle.js", "juggler/ContentMux.js",
         "juggler/protocol/PageHandler.js", "juggler/protocol/Dispatcher.js")
ALWAYS = "_onRequest|_onResponse|onStateChange|handleEvent|onLocationChange"
WRAP = """
for (const C of [%s]) for (const n of Object.getOwnPropertyNames(C.prototype)) {
  const f = Object.getOwnPropertyDescriptor(C.prototype, n).value;
  if (n === 'constructor' || typeof f !== 'function') continue;
  C.prototype[n] = function(...args) {
    const t = ChromeUtils.now();
    try { return f.apply(this, args); }
    finally {
      const ms = ChromeUtils.now() - t;
      if (ms >= 0.2 || /^(%s)$/.test(n)) {
        let url; try { url = args[0]?.URI?.spec || args[0]?.type; } catch (e) {}
        %s
      }
    }
  };
}
"""
# The three places where an exception of the channel's own listener stops in NetworkRequest.
SWALLOW = "// Be ready to original listener exceptions."
TEE = "if (this._reached(file))\n          return;"


def change(name, text, arm):
    if arm == "traced":
        for suffix in TIMED:
            if name.endswith(suffix):
                classes = re.findall(r"(?m)^(?:export )?class (\w+)", text)
                if suffix.endswith("NetworkObserver.js"):
                    if text.count(SWALLOW) != 2 or text.count(TEE) != 1:
                        raise RuntimeError("catches %d %d" % (text.count(SWALLOW), text.count(TEE)))
                    said = SAY % ("'swallowed'", "{error: String((e && (e.name || e.result)) || e), id: this.requestId}")
                    text = text.replace(SWALLOW, said).replace(TEE, "if (this._reached(file)) {\n          %s\n          return;\n        }" % said)
                if classes:
                    text += WRAP % (", ".join(classes), ALWAYS, SAY % ("C.name + '.' + n", "{ms: ms, url: url}"))
    elif name.endswith("juggler/NetworkObserver.js"):
        if text.count(SWALLOW) != 2 or text.count(TEE) != 1:
            raise RuntimeError("catches %d %d" % (text.count(SWALLOW), text.count(TEE)))
        text = text.replace(SWALLOW, "throw e;").replace(TEE, "if (this._reached(file))\n          throw e;")
    return text


def changed_copy(binary, to, arm):
    shutil.copytree(binary.parent, to, symlinks=True)
    omni, made, done, total = to / "omni.ja", to / "omni.new", [], 0
    with zipfile.ZipFile(made, "w", zipfile.ZIP_STORED) as out:
        for name, body in entries(omni):
            if name.startswith("jsloader/") and "juggler" in name:
                continue
            if "juggler/" in name and name.endswith((".js", ".mjs")):
                text = body.decode("utf-8")
                new = change(name, text, arm)
                if new != text:
                    done.append(name.rsplit("/", 1)[1])
                    body = new.encode("utf-8")
            out.writestr(name, body)
            total += 1
    os.replace(made, omni)
    print("COPY arm=%s entries=%d changed=%s" % (arm, total, ",".join(sorted(done))), flush=True)
    if len(done) != (len(TIMED) if arm == "traced" else 1):
        raise RuntimeError("changed %d files" % len(done))
    return to / binary.name


FF78 = Path(os.environ["FF78"]).resolve()
TRACES = Path(os.environ.get("RUNNER_TEMP", str(work))) / "juggler-trace"
TRACES.mkdir(exist_ok=True)
WINDOWS = []
COPIES = {arm: changed_copy(FF78, work / arm, arm) for arm in ("traced", "rethrow")}
ARMS = ("retail", "all", "traced", "rethrow")
GZIP_READINGS = 10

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
    if arm == "traced":
        start = json.loads(out["timing"])[0] if out.get("timing") else None
        WINDOWS.append({"row": row.name, "host": host, "began": began * 1000, "ended": time.time() * 1000, "start": start})
    print("API arm=%s row=%s n=%d %s" % (arm, row.name, n, str(out.get("api"))[:160]), flush=True) if row is GZIP else None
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


def lines_of_trace():
    out = []
    for path in TRACES.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return sorted(out, key=lambda one: one["t"])


def analyse():
    """click: what of ours ran, and how long, before the channel of the clicked document reached the parent. gzip: what happened to the document and to the favicon."""
    lines = lines_of_trace()
    print("TRACE lines=%d" % len(lines), flush=True)
    sums, counts, samples = {}, {}, {}
    for read in WINDOWS:
        inside = [one for one in lines if read["began"] <= one["t"] <= read["ended"]]
        if read["row"] == CLICK.name:
            docs = [one for one in inside if one.get("what") == "NetworkObserver._onRequest" and read["host"] in str((one.get("detail") or {}).get("url"))]
            if len(docs) < 2 or read["start"] is None:
                continue
            at = docs[1]["t"] - docs[1]["detail"]["ms"]
            span = [one for one in inside if isinstance(one.get("detail"), dict) and "ms" in one["detail"] and at - 40 <= one["t"] <= at + 0.5]
            group = "late" if read["start"] > 0 else "zero"
            counts[group] = counts.get(group, 0) + 1
            for one in span:
                key = (group, one.get("proc"), one.get("what"))
                e = sums.setdefault(key, [0, 0.0])
                e[0] += 1
                e[1] += one["detail"]["ms"]
            if samples.get(group, 0) < 2:
                samples[group] = samples.get(group, 0) + 1
                for one in span:
                    print("SEQ %s fetchStart=%s at=%.1f ms=%.2f %s %s %s" % (group, read["start"], one["t"] - one["detail"]["ms"] - at, one["detail"]["ms"],
                                                                        one.get("proc"), one.get("what"), str(one["detail"].get("url"))[-40:]), flush=True)
        elif samples.get("gzip", 0) < 2:
            samples["gzip"] = samples.get("gzip", 0) + 1
            for one in inside:
                detail = json.dumps(one.get("detail"))
                if re.search("swallowed|stop|_onRequest|_onResponse|handleEvent|onStateChange|favicon", "%s %s" % (one.get("what"), detail)):
                    print("GZ +%.0f %s %s %s" % (one["t"] - read["began"], one.get("proc"), one.get("what"), detail[:150]), flush=True)
    print("SPAN readings %s" % counts, flush=True)
    for (group, proc, what), (n, ms) in sorted(sums.items(), key=lambda kv: (kv[0][0], -kv[1][1]))[:60]:
        print("SUM %s %s %s calls_per_reading=%.2f ms_per_reading=%.3f" % (group, proc, what, n / counts[group], ms / counts[group]), flush=True)


try:
    sessions["retail"] = marionette(sites.retail.retail_executable(), {})
    enders.append(lambda: sessions["retail"].__exit__(None, None, None))
    for arm, start, binary in (("all", client, FF78), ("traced", client, COPIES["traced"]), ("rethrow", client, COPIES["rethrow"])):
        if arm == "traced":
            os.environ["INVISIBLE_JUGGLER_TRACE_DIR"] = str(TRACES)
        else:
            os.environ.pop("INVISIBLE_JUGGLER_TRACE_DIR", None)
        thread = Own()
        try:
            browser, end = thread(lambda begin=start, at=binary: begin(at))
        except Exception as error:  # noqa: BLE001
            print("NOLAUNCH arm=%s %r" % (arm, str(error)[:300]), flush=True)
            continue
        ours[arm] = (thread, browser)
        enders.append(lambda t=thread, e=end: t(e))
    for row in (CLICK, GZIP):
        for n in range(1, (GZIP_READINGS if row is GZIP else READINGS) + 1):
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
    analyse()
