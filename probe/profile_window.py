"""Gecko profile of the long page between responseEnd and domInteractive, retail Firefox 162 and the candidate alternated on one machine. Probe only.

    python probe/profile_window.py run <out> <same|new> <rounds> <loads per round>
    python probe/profile_window.py analyze <out> <symbols of the candidate>

``run``: one browser per round and arm, started with MOZ_PROFILER_STARTUP, loads the page ``loads`` times (``same``: warm, one tab; ``new``: a window of its own each time) and ends on its own, so that it
writes its profile (MOZ_PROFILER_SHUTDOWN). The page leaves a user timing mark with its navigation timing, which places the window on the clock of the profile.
``analyze``: the time of the samples inside each window, by bucket and by function, for the main thread of the content process, its HTML5 parser thread and the main thread of the parent.
"""
from __future__ import annotations

import bisect
import collections
import gzip
import json
import os
import re
import shutil
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

PROFILER = {
    "MOZ_PROFILER_STARTUP": "1",
    "MOZ_PROFILER_STARTUP_INTERVAL": "0.5",
    "MOZ_PROFILER_STARTUP_ENTRIES": str(1 << 24),
    "MOZ_PROFILER_STARTUP_FEATURES": "js,stackwalk,cpu,ipcmessages",
    "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain,HTML5 Parser,StyleThread,Socket Thread",
}
# TWICE: a window of the same-tab case loads the page twice, as the test of the times does, and only its second load is measured (the first is marked 'warm')
HEAD = ("<script>addEventListener('load', () => setTimeout(() => { const n = performance.getEntriesByType('navigation')[0], t = performance.now();"
        " const kind = !TWICE || sessionStorage.seen ? 'nav' : 'warm'; sessionStorage.seen = '1';"
        " performance.mark(kind + '|' + t + '|' + n.responseEnd + '|' + n.domInteractive + '|' + n.requestStart + '|' + n.domContentLoadedEventEnd); window.marked = true; }, 50));</script>")
SETTLE = 60.0     # seconds a browser sits after its first page: retail does its own start-up work (experiments, remote settings) there, which slows its loads

# suppressPingsender: the engine sends its shutdown ping from a second process of itself (a background task), which inherits MOZ_PROFILER_SHUTDOWN and overwrites the profile of the browser
PREFS = {"privacy.reduceTimerPrecision": False, "toolkit.telemetry.testing.suppressPingsender": True}     # precision: the mark places the window on the profile's clock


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


def run(out: Path, mode: str, rounds: int, loads: int) -> None:
    import invisible_core.environment as environment
    import pytest

    import _lab_egress
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
    from _stock_twin import RETAIL_FOCUS_PREFS
    from _waits import wait_until
    from _window_origin import CASES, DEADLINE_S, launch_case
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import CASE, _Site, _new_window

    environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(PROFILER) + ("MOZ_PROFILER_SHUTDOWN",)    # the core drops every MOZ_ of the caller
    patch = pytest.MonkeyPatch()
    out.mkdir(parents=True, exist_ok=True)
    (out / "mode").write_text(mode)
    _lab_egress.install(patch, out / "lab")
    patch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    for name, value in PROFILER.items():
        patch.setenv(name, value)

    def one(driver, url):
        def marked(page):
            assert wait_until(lambda: page.eval("window.marked === true"), DEADLINE_S, lambda: page.wait_for_timeout(100)), "no mark"

        with _new_window(driver) as page:
            page.goto(url)
            marked(page)
        time.sleep(SETTLE)
        for _ in range(loads):
            with _new_window(driver) as page:
                page.goto(url)
                marked(page)
                if mode == "same":
                    page.goto(url)
                    marked(page)

    with _Site(HEAD.replace("TWICE", "true" if mode == "same" else "false")) as site:
        url = site.url("/page")
        for round_ in range(rounds):
            for arm in (("retail", "candidate") if round_ % 2 == 0 else ("candidate", "retail")):
                profile = (out / ("%s-%d.json" % (arm, round_))).resolve()
                patch.setenv("MOZ_PROFILER_SHUTDOWN", str(profile))
                started = time.time()
                if arm == "retail":
                    session = RetailSession(retail_executable(), CASES[CASE][0], prefs=dict(RETAIL_FOCUS_PREFS, **PREFS))
                    session.__enter__()
                    try:
                        one(RetailDriver(session), url)
                        session.quit()
                        _written(profile)
                    finally:
                        session.__exit__(None, None, None)
                else:
                    with launch_case(os.environ["INVPW_BINARY_PATH"], CASE, extra_prefs=dict(PREFS)) as browser:
                        one(PlaywrightDriver(browser.new_context().new_page(), None), url)
                    _written(profile)
                print("%s round %d: %.0f s, %.1f MB" % (arm, round_, time.time() - started, profile.stat().st_size / 1e6), flush=True)
    patch.undo()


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


JS_URL = re.compile(r"\(((?:chrome|resource|http|https|moz-src|about):[^)]*?)(?::\d+)*\)$|^((?:chrome|resource|http|https|moz-src):\S+?)(?::\d+)+$")
RULES = (
    ("parser", ("nsHtml5", "nsExpatDriver", "nsParser")),
    ("style", ("style::", "Servo_", "ServoStyleSet", "geckoservo", "servo_arc", "selectors::", "RestyleManager", "css::Loader", "StyleSheet")),
    ("text shaping and fonts", ("gfxTextRun", "gfxFont", "gfxShapedText", "gfxHarfBuzz", "hb_", "hb::", "gfxDWrite", "DWrite", "gfxPlatformFontList", "gfxFcFont", "FT_", "Fc", "mozilla::intl::", "gfxScriptItemizer", "gfxSkipChars")),
    ("layout", ("nsBlockFrame", "nsTextFrame", "nsLineLayout", "nsIFrame", "nsContainerFrame", "PresShell", "nsCSSFrameConstructor", "ReflowInput", "nsLayoutUtils", "BlockReflowState", "nsFrame", "Flex", "Grid")),
    ("gc and cc", ("js::gc", "nsCycleCollector", "CycleCollect", "GCRuntime", "js::Nursery")),
    ("paint", ("nsDisplayList", "wr_", "webrender", "nsViewManager", "WebRender", "LayerManager")),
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
                name = where[:110]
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
        self.window = self.parse = self.dcl = self.before = 0.0
        self.by = collections.defaultdict(collections.Counter)      # thread role -> bucket -> ms
        self.self_ = collections.defaultdict(collections.Counter)
        self.incl = collections.defaultdict(collections.Counter)
        self.wake = collections.Counter()
        self.stacks = collections.Counter()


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
            if role == "content main":
                if label == "idle":
                    idle_since = times[i] if idle_since is None else idle_since
                elif idle_since is not None:
                    if times[i] - idle_since > 0.3:
                        got = [m for t, m in ipc if idle_since - 0.2 <= t <= times[i] + 0.6]
                        reason = got[-1] if got else "no IPC message; woke in " + " < ".join(n for n in names[-12:-7] if not n.startswith("0x"))[:150]
                        total.wake[reason] += times[i] - idle_since
                    idle_since = None
        i += 1
    if idle_since is not None:
        total.wake["idle until the end of the window"] += b - idle_since
    total.by[role]["not sampled"] += max(b - a - covered, 0.0)


def read(path: Path, total: Sum, symbols: Symbols) -> None:
    profile = json.loads(path.read_bytes())
    root = profile["meta"]["startTime"]
    step = profile["meta"].get("interval", 0.5)
    every = [Thread(p, o, t, symbols) for p, o, t in threads(profile, root)]
    parents = [t for t in every if t.t.get("name") == "GeckoMain" and t.t.get("processType", "default") == "default"]
    windows = []
    for thread in every:
        if thread.t.get("name") != "GeckoMain":
            continue
        for name, at, data in thread.markers():
            for value in data.values():
                text = thread.text(value)
                if isinstance(text, str) and text.startswith("nav|"):
                    now, response_end, interactive, request_start, dcl_end = (float(x) for x in text.split("|")[1:])
                    base = at - now
                    windows.append((thread, base + response_end, base + interactive, interactive - response_end, dcl_end - response_end, response_end - request_start))
                    break
    if not windows:
        print("%s: NO load mark found; threads: %s" % (path.name, sorted({(t.t.get("processType"), t.t.get("name")) for t in every})), flush=True)
        return
    if path.stem.endswith("-0"):
        print("%s: threads %s" % (path.name, sorted({(str(t.t.get("processType")), str(t.t.get("name"))) for t in every})), flush=True)
    # the first load of a ``same`` tab is its warm-up: the mark of it is the earliest of its thread
    if (path.parent / "mode").read_text() == "same":
        first = min(windows, key=lambda w: w[1])
        windows.remove(first)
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

    for thread, a, b, parse, dcl, before in windows:
        total.loads += 1
        total.window += b - a
        total.parse += parse
        total.dcl += dcl
        total.before += before
        times, stacks, ipc = sampled(thread)
        add(total, "content main", thread, times, stacks, a, b, step, ipc)
        for other in every:
            role = None
            if other.t.get("name", "").startswith("HTML5 Parser") and other.t.get("pid") == thread.t.get("pid"):
                role = "content parser thread"
            elif parents and other is parents[0]:
                role = "parent main"
            if role:
                times, stacks, ipc = sampled(other)
                add(total, role, other, times, stacks, a, b, step, ipc)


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
    totals = {}
    for arm in ("retail", "candidate"):
        totals[arm] = Sum()
        for path in sorted(out.glob("%s-*.json" % arm)):
            read(path, totals[arm], symbols)
    a, b = totals["retail"], totals["candidate"]
    if not a.loads or not b.loads:
        raise SystemExit("loads found: retail %d, candidate %d" % (a.loads, b.loads))
    print("== loads: retail %d, candidate %d" % (a.loads, b.loads))
    for name, x, y in (("requestStart to responseEnd", a.before / a.loads, b.before / b.loads), ("responseEnd to domInteractive (the window)", a.parse / a.loads, b.parse / b.loads),
                       ("responseEnd to domContentLoadedEventEnd", a.dcl / a.loads, b.dcl / b.loads)):
        print("  %7.3f %7.3f %+7.3f  %s" % (x, y, y - x, name))
    for role in ("content main", "content parser thread", "parent main"):
        table("%s, by bucket" % role, a.by[role], b.by[role], a, b, 60, 0.02)
    for role, top in (("content main", 45), ("content parser thread", 12), ("parent main", 20)):
        table("%s, by function, inclusive" % role, a.incl[role], b.incl[role], a, b, top, 0.1)
        table("%s, by function, self" % role, a.self_[role], b.self_[role], a, b, top, 0.05)
    table("content main idle, by what ended the wait", a.wake, b.wake, a, b, 25, 0.02)


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5]))
    else:
        analyze(Path(sys.argv[2]), Path(sys.argv[3]))
