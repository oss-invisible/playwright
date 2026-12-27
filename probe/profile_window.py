"""Load timings and Gecko profile of a page on retail Firefox and on an engine of ours, the two alternated on one machine, our browser driven from a process of its own. Probe only.

    python probe/profile_window.py run <out> <same|new> <long|real> <rounds> <loads per round> <times|profile>
    python probe/profile_window.py child <same|new> <loads> <url> <rows file> <times|profile>     (our browser, started by run)
    python probe/profile_window.py analyze <out> <symbols of our engine>
    python probe/profile_window.py report <directory with the rows.jsonl of the jobs>

``run``: one browser per round and arm; our arm is a child process, so that the server of the page and the driver of our browser are not the same process, as in the test of the times.
``same``: a window of its own each time, the page loaded twice in it, the second load is measured. ``new``: a window of its own each time, one load.
``long`` is the page of the test of the times; ``real`` is a page with a stylesheet of 400 rules, 8 images, 200 paragraphs and a script that makes 1000 elements, all served with no-store.
The page leaves a user timing mark with its navigation timing, which places the windows on the clock of the profile. ``times``: no profiler. ``profile``: each browser is started with
MOZ_PROFILER_STARTUP and ends on its own, so that it writes its profile. ``analyze``: the samples inside each window, by bucket and by function, for the content, the parser and the
parent threads, and the network markers of the parent.
"""
from __future__ import annotations

import bisect
import collections
import gzip
import json
import os
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

PROFILER = {
    "MOZ_PROFILER_STARTUP": "1",
    "MOZ_PROFILER_STARTUP_INTERVAL": "0.5",
    "MOZ_PROFILER_STARTUP_ENTRIES": str(1 << 24),
    "MOZ_PROFILER_STARTUP_FEATURES": "js,stackwalk,cpu,ipcmessages",
    "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain,HTML5 Parser,StyleThread,Socket Thread",
}
# v: fetchStart, requestStart, responseStart, responseEnd, domInteractive, domContentLoadedEventEnd, loadEventEnd (all from the navigation start)
HEAD = ("<script>addEventListener('load', () => setTimeout(() => { const n = performance.getEntriesByType('navigation')[0], t = performance.now();"
        " const kind = !TWICE || sessionStorage.seen ? 'nav' : 'warm'; sessionStorage.seen = '1';"
        " const v = [n.fetchStart, n.requestStart, n.responseStart, n.responseEnd, n.domInteractive, n.domContentLoadedEventEnd, n.loadEventEnd];"
        " performance.mark(kind + '|' + t + '|' + v.join('|')); window.marked = {kind: kind, v: v}; }, 50));</script>")
SETTLE = 60.0     # seconds a browser sits after its first page: retail does its own start-up work (experiments, remote settings) there, which slows its loads

# suppressPingsender: the engine sends its shutdown ping from a second process of itself (a background task), which inherits MOZ_PROFILER_SHUTDOWN and overwrites the profile of the browser
PREFS = {"privacy.reduceTimerPrecision": False, "toolkit.telemetry.testing.suppressPingsender": True}     # profile only: the precision places the windows on the profile's clock

METRICS = ("fetch", "before", "wait", "response", "request", "parse", "dcl", "load", "total")
WINDOWS = (("fetchStart..requestStart", 0, 1), ("requestStart..responseEnd", 1, 3), ("responseEnd..domInteractive", 3, 4), ("responseEnd..loadEventEnd", 3, 6))


def metrics(v):
    fetch, request, response_start, response_end, interactive, dcl_end, load_end = v
    return {"fetch": fetch, "before": request - fetch, "wait": response_start - request, "response": response_end - response_start, "request": response_end - request,
            "parse": interactive - response_end, "dcl": dcl_end - response_end, "load": load_end - response_end, "total": load_end}


def _png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + bytes(v for x in range(32) for v in (x * 8 % 256, y * 8 % 256, 128)) for y in range(32))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class _Real:
    """The page with sub-resources, served from a thread of this process."""

    def __init__(self, head: str) -> None:
        css = "".join(".c%d{margin:%dpx;padding:%dpx;color:#%06x;border-bottom:1px solid #ddd}" % (i, i % 7, i % 5, (i * 2654435761) % 0xFFFFFF) for i in range(400))
        script = ("const b = document.getElementById('b'); const f = document.createDocumentFragment();"
                  "for (let i = 0; i < 1000; i++) { const d = document.createElement('div'); d.className = 'c' + (i % 400); d.textContent = 'row ' + i; f.appendChild(d); }"
                  "b.appendChild(f); b.offsetHeight;")
        rows = "".join('<p class="c%d">paragraph %d of the page, <b>with</b> <i>some</i> words to lay out</p>' % (i % 400, i) for i in range(200))
        images = "".join('<img src="/i?%d" width=32 height=32>' % i for i in range(8))
        page = "<!doctype html><meta charset=utf-8><body>" + head + '<link rel=stylesheet href="/c">' + images + rows + '<div id=b></div><script src="/j"></script>'
        served = {"/page": ("text/html; charset=utf-8", page.encode()), "/c": ("text/css", css.encode()), "/j": ("text/javascript", script.encode()), "/i": ("image/png", _png())}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                kind, body = served.get(urlparse(self.path).path, ("text/plain", b""))
                self.send_response(200 if body else 404)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)

    def url(self, path: str) -> str:
        return "http://127.0.0.1:%d%s" % (self._server.server_address[1], path)

    def __enter__(self):
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()


def _written(path: Path, seconds: float = 180.0) -> None:
    end, last, since = time.time() + seconds, -1, time.time()
    while time.time() < end:
        size = path.stat().st_size if path.exists() else -1
        if size != last:
            last, since = size, time.time()
        elif size > 0 and time.time() - since > 3:
            return
        time.sleep(0.25)
    raise RuntimeError("no profile at %s after %.0f s" % (path, seconds))


def loads_of(driver, url: str, mode: str, loads: int) -> list:
    from _waits import wait_until
    from _window_origin import DEADLINE_S
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

    def marked(page):
        assert wait_until(lambda: page.eval("!!window.marked"), DEADLINE_S, lambda: page.wait_for_timeout(100)), "no mark"
        return json.loads(page.eval("JSON.stringify(window.marked)"))

    with _new_window(driver) as page:
        page.goto(url)
        marked(page)
    time.sleep(SETTLE)
    got = []
    for _ in range(loads):
        with _new_window(driver) as page:
            page.goto(url)
            value = marked(page)
            if mode == "same":
                page.goto(url)
                value = marked(page)
        assert value["kind"] == "nav", value
        got.append(value["v"])
    return got


def child(mode: str, loads: int, url: str, rows: Path, kind: str) -> None:
    import pytest

    import _lab_egress
    from _retail_reference import PlaywrightDriver
    from _window_origin import launch_case
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE

    profiling = kind == "profile"
    if profiling:
        import invisible_core.environment as environment

        environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(PROFILER) + ("MOZ_PROFILER_SHUTDOWN",)    # the core drops every MOZ_ of the caller
    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))
    try:
        with launch_case(os.environ["INVPW_BINARY_PATH"], CASE, **({"extra_prefs": dict(PREFS)} if profiling else {})) as browser:
            got = loads_of(PlaywrightDriver(browser.new_context().new_page(), None), url, mode, loads)
        rows.write_text(json.dumps(got))
    finally:
        patch.undo()


def run(out: Path, mode: str, page: str, rounds: int, loads: int, kind: str) -> None:
    import pytest

    import _lab_egress
    from _retail_reference import RetailDriver, RetailSession, retail_executable
    from _stock_twin import RETAIL_FOCUS_PREFS
    from _window_origin import CASES
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _Site

    profiling = kind == "profile"
    patch = pytest.MonkeyPatch()
    out.mkdir(parents=True, exist_ok=True)
    (out / "mode").write_text(mode)
    _lab_egress.install(patch, out / "lab")
    patch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    if profiling:
        for name, value in PROFILER.items():
            patch.setenv(name, value)
    head = HEAD.replace("TWICE", "true" if mode == "same" else "false")
    rows = []
    with (_Site(head) if page == "long" else _Real(head)) as site:
        url = site.url("/page")
        for round_ in range(rounds):
            for arm in (("retail", "candidate") if round_ % 2 == 0 else ("candidate", "retail")):
                profile = (out / ("%s-%d.json" % (arm, round_))).resolve()
                if profiling:
                    patch.setenv("MOZ_PROFILER_SHUTDOWN", str(profile))
                started = time.time()
                if arm == "retail":
                    session = RetailSession(retail_executable(), CASES[CASE][0], prefs=dict(RETAIL_FOCUS_PREFS, **(PREFS if profiling else {})))
                    session.__enter__()
                    try:
                        got = loads_of(RetailDriver(session), url, mode, loads)
                        session.quit()
                        if profiling:
                            _written(profile)
                    finally:
                        session.__exit__(None, None, None)
                else:
                    answer = (out / ("answer-%d.txt" % round_)).resolve()
                    subprocess.run([sys.executable, "-u", str(Path(__file__).resolve()), "child", mode, str(loads), url, str(answer), kind], check=True, timeout=900)
                    got = json.loads(answer.read_text())
                    if profiling:
                        _written(profile)
                rows += [{"arm": arm, "round": round_, "i": i, "v": v, "system": os.environ.get("SYSTEM", ""), "mode": mode, "page": page,
                          "machine": os.environ.get("MACHINE", "")} for i, v in enumerate(got)]
                print("%s round %d: %.0f s, %d loads" % (arm, round_, time.time() - started, len(got)), flush=True)
    (out / "rows.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    report(out)
    patch.undo()


def report(out: Path) -> None:
    rows = [json.loads(line) for path in sorted(out.rglob("rows.jsonl")) for line in path.read_text(encoding="utf-8").splitlines()]
    groups = sorted({(r["system"], r["mode"], r["page"]) for r in rows})
    for group in groups:
        here = [r for r in rows if (r["system"], r["mode"], r["page"]) == group]
        machines = sorted({r["machine"] for r in here})
        print("== %s %s %s: machines %s, loads retail %d candidate %d" % (group + (",".join(machines),) + tuple(sum(r["arm"] == a for r in here) for a in ("retail", "candidate"))))
        for key in METRICS:
            values = {arm: [metrics(r["v"])[key] for r in here if r["arm"] == arm] for arm in ("retail", "candidate")}
            if not all(values.values()):
                continue
            means = {arm: statistics.mean(x) for arm, x in values.items()}
            errors = {arm: (statistics.stdev(x) / len(x) ** 0.5 if len(x) > 1 else 0.0) for arm, x in values.items()}
            diff = means["candidate"] - means["retail"]
            per_machine = []
            for machine in machines:
                pair = [[metrics(r["v"])[key] for r in here if r["arm"] == arm and r["machine"] == machine] for arm in ("retail", "candidate")]
                if all(pair):
                    per_machine.append("%+.2f" % (statistics.mean(pair[1]) - statistics.mean(pair[0])))
            print("  %-8s retail %8.2f candidate %8.2f diff %+7.2f se %5.2f (%+6.1f%%) med %8.2f/%8.2f per machine %s"
                  % (key, means["retail"], means["candidate"], diff, (errors["retail"] ** 2 + errors["candidate"] ** 2) ** 0.5,
                     100.0 * diff / means["retail"] if means["retail"] else 0.0, statistics.median(values["retail"]), statistics.median(values["candidate"]), " ".join(per_machine)))


class Symbols:
    """Function names from breakpad .sym files: those of the candidate from its artifact, the others from Mozilla's symbol server."""

    def __init__(self, local: Path, cache: Path) -> None:
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)
        self.local = {}
        if local.exists():
            for archive in list(local.rglob("*.zip")):
                with zipfile.ZipFile(archive) as z:
                    z.extractall(archive.with_suffix(".d"))
            for archive in list(local.rglob("*.tar.zst")):
                import zstandard

                with open(archive, "rb") as fh, zstandard.ZstdDecompressor().stream_reader(fh) as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
                    tar.extractall(str(archive) + ".d")
            for sym in local.rglob("*.sym"):
                with open(sym, "r", encoding="utf-8", errors="replace") as fh:
                    head = fh.readline().split(None, 4)
                if len(head) == 5 and head[0] == "MODULE":
                    self.local[(head[4].strip(), head[3])] = sym
        print("candidate symbol files: %d" % len(self.local), flush=True)
        self.tables = {}

    def _file(self, name: str, ident: str):
        if (name, ident) in self.local:
            return self.local[(name, ident)]
        sym = (name[:-4] if name.lower().endswith(".pdb") else name) + ".sym"
        target = self.cache / ("%s-%s" % (ident, sym))
        if not target.exists():
            url = "https://symbols.mozilla.org/%s/%s/%s" % (name, ident, sym)
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "profile-probe", "Accept-Encoding": "gzip"})
                with urllib.request.urlopen(request, timeout=300) as answer:
                    body = gzip.GzipFile(fileobj=answer) if answer.headers.get("Content-Encoding") == "gzip" else answer
                    with open(target, "wb") as fh:
                        shutil.copyfileobj(body, fh)
            except Exception as failure:        # noqa: BLE001
                print("no symbols for %s %s: %s" % (name, ident, failure), flush=True)
                return None
        return target

    def table(self, name: str, ident: str):
        key = (name, ident)
        if key not in self.tables:
            starts, names = [], []
            found = self._file(name, ident)
            if found is not None:
                rows = []
                with open(found, "r", encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        if line.startswith("FUNC "):
                            part = line.rstrip("\n").split(" ")
                            skip = 1 if part[1] == "m" else 0
                            rows.append((int(part[1 + skip], 16), " ".join(part[4 + skip:])))
                        elif line.startswith("PUBLIC "):
                            part = line.rstrip("\n").split(" ")
                            skip = 1 if part[1] == "m" else 0
                            rows.append((int(part[1 + skip], 16), " ".join(part[3 + skip:])))
                rows.sort()
                starts, names = [r[0] for r in rows], [r[1] for r in rows]
            self.tables[key] = (starts, names)
        return self.tables[key]


def short(name: str) -> str:
    """A function name without its argument list and template arguments."""
    name = re.sub(r"<(?:[^<>]|<(?:[^<>]|<(?:[^<>]|<[^<>]*>)*>)*>)*>", "<>", name)
    name = name.replace("(anonymous namespace)::", "")
    cut = name.find("(")
    return (name[:cut] if cut > 0 else name)[-110:]


JS_URL = re.compile(r"\(((?:chrome|resource|http|https|moz-src|about):[^)]*?)(?::\d+)*\)(?:\[\d+\])?$|^((?:chrome|resource|http|https|moz-src):\S+?)(?::\d+)+(?:\[\d+\])?$")
RULES = (
    ("parser", ("nsHtml5", "nsExpatDriver", "nsParser")),
    ("style", ("style::", "Servo_", "ServoStyleSet", "geckoservo", "servo_arc", "selectors::", "RestyleManager", "css::Loader", "StyleSheet")),
    ("text shaping and fonts", ("gfxTextRun", "gfxFont", "gfxShapedText", "gfxHarfBuzz", "hb_", "hb::", "gfxDWrite", "DWrite", "gfxPlatformFontList", "gfxFcFont", "FT_", "Fc", "mozilla::intl::", "gfxScriptItemizer", "gfxSkipChars")),
    ("layout", ("nsBlockFrame", "nsTextFrame", "nsLineLayout", "nsIFrame", "nsContainerFrame", "PresShell", "nsCSSFrameConstructor", "ReflowInput", "nsLayoutUtils", "BlockReflowState", "nsFrame", "Flex", "Grid")),
    ("gc and cc", ("js::gc", "nsCycleCollector", "CycleCollect", "GCRuntime", "js::Nursery")),
    ("paint", ("nsDisplayList", "wr_", "webrender", "nsViewManager", "WebRender", "LayerManager")),
    ("network", ("nsHttp", "nsSocket", "mozilla::net::", "nsIOService", "nsStandardURL", "nsDNS", "nsHostResolver")),
    ("DOM serialisation and construction", ("nsContentUtils::", "nsDocumentEncoder", "FragmentOrElement", "nsINode", "Element::", "nsTextNode", "CharacterData")),
)
WAITS = ("NtWaitForSingleObject", "NtWaitForMultipleObjects", "NtWaitForAlertByThreadId", "NtUserMsgWaitForMultipleObjectsEx", "ZwWaitForSingleObject", "ZwWaitForMultipleObjects", "ZwWaitForAlertByThreadId",
         "ZwUserMsgWaitForMultipleObjectsEx", "poll", "__poll", "__GI___poll", "epoll_wait", "__futex_abstimed_wait_common64", "__futex_abstimed_wait_common", "syscall")


def bucket(names, urls, idle):
    """``names`` and ``urls`` leaf first; the bucket of a sample."""
    if any("WaitForSyncNotify" in n or "WaitForIncomingMessage" in n for n in names):
        return "IPC wait (synchronous)"
    for url in urls:
        if url:
            if url.startswith("http"):
                return "JS of the page"
            kind = "Juggler" if "juggler" in url else "Marionette" if ("chrome://remote/" in url or "marionette" in url) else "Firefox"
            return "JS %s: %s" % (kind, url.rsplit("/", 1)[-1])
    if idle:
        return "idle"
    for name in names:
        for label, needles in RULES:
            if any(name.startswith(x) or ("::" + x) in name or (x.endswith("::") and x in name) for x in needles):
                return label
    if any("XPConnect" in n or "XPCWrapped" in n or "XPC_WN" in n for n in names):
        return "XPConnect without a JS frame"
    if any(n.startswith("mozilla::ipc::") or "IPDL" in n or "::OnMessageReceived" in n for n in names):
        return "IPC (receive and dispatch)"
    return "other native"


def threads(profile, root_start):
    offset = profile["meta"]["startTime"] - root_start
    for thread in profile.get("threads", []):
        yield profile, offset, thread
    for process in profile.get("processes", []):
        yield from threads(process, root_start)


class Thread:
    def __init__(self, profile, offset, thread, symbols):
        self.offset, self.t, self.symbols = offset, thread, symbols
        self.categories = [c["name"] for c in profile["meta"].get("categories", [])]
        libs = sorted(profile.get("libs", []), key=lambda lib: lib["start"])
        self.libs, self.lib_starts = libs, [lib["start"] for lib in libs]
        self.strings = thread["stringTable"]
        self.frames, self.stacks = {}, {}

    def frame(self, index):
        if index not in self.frames:
            table = self.t["frameTable"]
            schema, row = table["schema"], table["data"][index]
            where = self.strings[row[schema["location"]]]
            category = row[schema["category"]] if len(row) > schema["category"] else None
            url = None
            if where.startswith("0x"):
                address = int(where, 16)
                i = bisect.bisect_right(self.lib_starts, address) - 1
                name = where
                if i >= 0 and address < self.libs[i]["end"]:
                    lib = self.libs[i]
                    relative = address - lib["start"] + lib.get("offset", 0) - 1
                    starts, names = self.symbols.table(lib["debugName"], lib["breakpadId"])
                    j = bisect.bisect_right(starts, relative) - 1
                    name = short(names[j]) if j >= 0 else "%s+?" % lib["debugName"]
            else:
                found = JS_URL.search(where)
                if found and "self-hosted" not in where:
                    url = (found.group(1) or found.group(2)).split(" line ")[0]
                pretty = re.match(r"^(.*?) \((?:\S*/)?([^/\s)]+?):(\d+)(?::\d+)?\)(?:\[\d+\])?$", where)
                name = "%s %s:%s" % (pretty.group(1)[-60:], pretty.group(2), pretty.group(3)) if url and pretty else where[:110]
            self.frames[index] = (name, url, self.categories[category] if category is not None and category < len(self.categories) else None)
        return self.frames[index]

    def stack(self, index):
        """(names leaf first, urls leaf first, idle)."""
        if index not in self.stacks:
            table = self.t["stackTable"]
            prefix, frame = table["schema"]["prefix"], table["schema"]["frame"]
            names, urls, category, i = [], [], None, index
            while i is not None:
                row = table["data"][i]
                name, url, cat = self.frame(row[frame])
                names.append(name)
                urls.append(url)
                if category is None and cat is not None:
                    category = cat
                i = row[prefix]
            idle = category == "Idle" or bool(names and names[0] in WAITS)
            self.stacks[index] = (names, urls, idle)
        return self.stacks[index]

    def samples(self):
        data, schema = self.t["samples"]["data"], self.t["samples"]["schema"]
        rows = [(row[schema["time"]] + self.offset, row[schema["stack"]]) for row in data if row[schema["stack"]] is not None]
        rows.sort()
        return [r[0] for r in rows], [r[1] for r in rows]

    def markers(self):
        table = self.t.get("markers", {"data": []})
        if not table["data"]:
            return
        schema = table["schema"]
        for row in table["data"]:
            data = row[schema["data"]] if len(row) > schema["data"] else None
            if isinstance(data, dict):
                start = row[schema["startTime"]]
                end = row[schema["endTime"]] if len(row) > schema["endTime"] else None
                yield self.strings[row[schema["name"]]], (start if start is not None else end) + self.offset, data

    def text(self, value):
        return self.strings[value] if isinstance(value, int) and 0 <= value < len(self.strings) else value


class Sum:
    def __init__(self):
        self.loads = 0
        self.window = 0.0
        self.by = collections.defaultdict(collections.Counter)      # thread role -> bucket -> ms
        self.self_ = collections.defaultdict(collections.Counter)
        self.incl = collections.defaultdict(collections.Counter)
        self.wake = collections.defaultdict(collections.Counter)    # thread role -> what ended an idle wait -> ms


def add(total: Sum, role: str, thread: Thread, times, stacks, a: float, b: float, step: float, ipc):
    i = max(bisect.bisect_right(times, a) - 1, 0)
    idle_since = None
    covered = 0.0
    while i < len(times) and times[i] < b:
        end = times[i + 1] if i + 1 < len(times) else times[i] + step
        weight = min(end, b) - max(times[i], a)
        weight = min(max(weight, 0.0), 5.0)
        if weight > 0:
            names, urls, idle = thread.stack(stacks[i])
            label = bucket(names, urls, idle)
            total.by[role][label] += weight
            covered += weight
            total.self_[role][names[0]] += weight
            for name in set(names):
                total.incl[role][name] += weight
            if role != "content parser thread":
                if label == "idle":
                    idle_since = times[i] if idle_since is None else idle_since
                elif idle_since is not None:
                    if times[i] - idle_since > 0.3:
                        got = [m for t, m in ipc if idle_since - 0.2 <= t <= times[i] + 0.6]
                        reason = got[-1] if got else "no IPC message; woke in " + " < ".join(n for n in names[-12:-7] if not n.startswith("0x"))[:150]
                        total.wake[role][reason] += times[i] - idle_since
                    idle_since = None
        i += 1
    if idle_since is not None:
        total.wake[role]["idle until the end of the window"] += b - idle_since
    total.by[role]["not sampled"] += max(b - a - covered, 0.0)


def read(path: Path, totals: dict, nets: dict, symbols: Symbols) -> None:
    profile = json.loads(path.read_bytes())
    root = profile["meta"]["startTime"]
    step = profile["meta"].get("interval", 0.5)
    every = [Thread(p, o, t, symbols) for p, o, t in threads(profile, root)]
    parents = [t for t in every if t.t.get("name") == "GeckoMain" and t.t.get("processType", "default") == "default"]
    sockets = [t for t in every if t.t.get("name") == "Socket Thread" and parents and t.t.get("pid") == parents[0].t.get("pid")]
    windows = []
    for thread in every:
        if thread.t.get("name") != "GeckoMain":
            continue
        for name, at, data in thread.markers():
            for value in data.values():
                text = thread.text(value)
                if isinstance(text, str) and text.startswith("nav|"):
                    parts = [float(x) for x in text.split("|")[1:]]
                    windows.append((thread, at - parts[0], parts[1:]))
                    break
    if not windows:
        print("%s: NO load mark found; threads: %s" % (path.name, sorted({(str(t.t.get("processType")), str(t.t.get("name"))) for t in every})), flush=True)
        return
    if (path.parent / "mode").read_text() == "new":          # the window before the settle is marked too: it is the earliest of the profile
        windows.remove(min(windows, key=lambda w: w[1] + w[2][3]))
    found = []
    if parents and "markers" in parents[0].t:
        parent = parents[0]
        for name, at, d in parent.markers():
            if d.get("type") != "Network" or d.get("status") != "STATUS_STOP" or not str(parent.text(d.get("URI", ""))).endswith("/page") or "requestStart" not in d or "responseEnd" not in d:
                continue
            found.append((parent.offset + d["responseEnd"], parent.offset, d, at))
    cache = {}

    def sampled(thread):
        if id(thread) not in cache:
            times, stacks = thread.samples()
            ipc = []
            for name, at, data in thread.markers():
                if data.get("type") == "IPC" and str(thread.text(data.get("direction"))) == "receiving":
                    ipc.append((at, str(thread.text(data.get("messageType")))))
            ipc.sort()
            cache[id(thread)] = (times, stacks, ipc)
        return cache[id(thread)]

    for thread, base, v in windows:
        roles = [("content main", thread)] + [("content parser thread", o) for o in every if o.t.get("name", "").startswith("HTML5 Parser") and o.t.get("pid") == thread.t.get("pid")]
        roles += [("parent main", o) for o in parents[:1]] + [("parent socket", o) for o in sockets[:1]]
        for title, i, j in WINDOWS:
            a, b = base + v[i], base + v[j]
            total = totals[title]
            total.loads += 1
            total.window += b - a
            for role, other in roles:
                times, stacks, ipc = sampled(other)
                add(total, role, other, times, stacks, a, b, step, ipc)
        if found:
            end, offset, d, at = min(found, key=lambda f: abs(f[0] - (base + v[3])))
            start = offset + d.get("startTime", at - offset)
            net = nets["sum"]
            net["loads"] += 1
            net["page fetchStart - marker start"] += base + v[0] - start
            net["page requestStart - marker start"] += base + v[1] - start
            for key, value in d.items():
                if isinstance(value, (int, float)) and (key.endswith("Start") or key.endswith("End")) and key != "startTime":
                    net["%s - marker start" % key] += offset + value - start
                    nets["n"]["%s - marker start" % key] += 1


def table(title: str, retail: collections.Counter, cand: collections.Counter, a: Sum, b: Sum, top: int, smallest: float) -> None:
    keys = set(retail) | set(cand)
    rows = [(cand[k] / b.loads - retail[k] / a.loads, retail[k] / a.loads, cand[k] / b.loads, k) for k in keys]
    rows = [r for r in rows if abs(r[0]) >= smallest]
    rows.sort(key=lambda r: -abs(r[0]))
    print("-- %s (ms per load: retail, candidate, candidate - retail)" % title)
    for diff, r, c, k in rows[:top]:
        print("  %7.3f %7.3f %+7.3f  %s" % (r, c, diff, k))


def analyze(out: Path, local: Path) -> None:
    symbols = Symbols(local, out / "sym-cache")
    totals, nets = {}, {}
    for arm in ("retail", "candidate"):
        totals[arm] = {title: Sum() for title, _i, _j in WINDOWS}
        nets[arm] = {"sum": collections.Counter(), "n": collections.Counter()}
        for path in sorted(out.glob("%s-*.json" % arm)):
            read(path, totals[arm], nets[arm], symbols)
    for title, _i, _j in WINDOWS:
        a, b = totals["retail"][title], totals["candidate"][title]
        if not a.loads or not b.loads:
            raise SystemExit("loads found: retail %d, candidate %d" % (a.loads, b.loads))
        print("\n######## WINDOW %s: retail %.3f ms, candidate %.3f ms, %+.3f (loads %d/%d)" % (title, a.window / a.loads, b.window / b.loads, b.window / b.loads - a.window / a.loads, a.loads, b.loads))
        for role in ("content main", "content parser thread", "parent main", "parent socket"):
            table("[%s] %s, by bucket" % (title, role), a.by[role], b.by[role], a, b, 25, 0.03)
        for role, top in (("content main", 30), ("parent main", 30), ("parent socket", 8)):
            table("[%s] %s, by function, inclusive" % (title, role), a.incl[role], b.incl[role], a, b, top, 0.08)
            table("[%s] %s, by function, self" % (title, role), a.self_[role], b.self_[role], a, b, 15, 0.05)
        for role in ("content main", "parent main"):
            table("[%s] %s idle, by what ended the wait" % (title, role), a.wake[role], b.wake[role], a, b, 12, 0.03)
    print("\n######## NETWORK markers of /page in the parent, ms from the start of the marker (retail, candidate)")
    for key in sorted(set(nets["retail"]["sum"]) | set(nets["candidate"]["sum"])):
        if key == "loads":
            continue
        values = []
        for arm in ("retail", "candidate"):
            count = nets[arm]["n"].get(key) or nets[arm]["sum"].get("loads") or 1
            values.append(nets[arm]["sum"].get(key, 0.0) / count)
        print("  %9.3f %9.3f %+8.3f  %s" % (values[0], values[1], values[1] - values[0], key))
    print("  loads with a marker: retail %d, candidate %d" % (nets["retail"]["sum"]["loads"], nets["candidate"]["sum"]["loads"]))


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "run":
        run(Path(sys.argv[2]), sys.argv[3], sys.argv[4], int(sys.argv[5]), int(sys.argv[6]), sys.argv[7])
    elif command == "child":
        child(sys.argv[2], int(sys.argv[3]), sys.argv[4], Path(sys.argv[5]), sys.argv[6])
    elif command == "report":
        report(Path(sys.argv[2]))
    else:
        analyze(Path(sys.argv[2]), Path(sys.argv[3]))
