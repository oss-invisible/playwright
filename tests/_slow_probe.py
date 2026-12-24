"""Probe (not for merge), Windows: where the processor, the memory and the goto time of the many-browsers loop go, arm by arm, in turns.

The parent serves the site, starts one Python per arm inside a job object, and samples its tree: every process and thread seen keeps an
open handle, so its processor time is read exactly at the end, even after it exited. Every two seconds a second thread reads the memory."""
import asyncio
import collections
import ctypes
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes as W

BROWSERS, CYCLES, TURNS = 6, 5, 3
ARMS = ("v77", "l6empty", "l6data", "l6real")  # the security state: 77 as published; the lab's; the lab's plus a data file; the core's own
FEW = ()
PREFS = {}
STEPS = ("t0", "started", "sent", "response", "committed", "dcl", "load")
COUNTERS = {"pages/s": r"\Memory\Pages/sec", "faults/s": r"\Memory\Page Faults/sec", "pagefile %": r"\Paging File(_Total)\% Usage",
            "disk MB/s": r"\PhysicalDisk(_Total)\Disk Bytes/sec"}


# ---------------------------------------------------------------- the arm

def keep(path):
    """A copy of a minidump or of its annotations into the evidence, the first time it is seen whole."""
    folder = os.path.join(os.environ["RUNNER_TEMP"], "dumps-kept")
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, os.path.basename(path))
    try:
        if not os.path.exists(target) or os.path.getsize(target) < os.path.getsize(path):
            shutil.copyfile(path, target)
    except OSError:
        pass


def record_juggler():
    """Time of arrival of the navigation messages of the browser, on the reader thread."""
    from invisible_core.juggler import connection

    seen = []
    plain = connection.Connection._deliver

    def timed(self, raw):
        if b"Page.navigation" in raw or b"Network.requestWillBeSent" in raw or b"Network.responseReceived" in raw or b"Page.eventFired" in raw:
            now = time.perf_counter()
            try:
                message = json.loads(raw.decode("utf-8"))
                seen.append((now, message.get("method"), message.get("sessionId"), message.get("params") or {}))
            except Exception:
                pass
        plain(self, raw)

    connection.Connection._deliver = timed
    return seen


def milestones(seen, gotos):
    sent = {}
    for now, method, session, params in seen:
        if method == "Network.requestWillBeSent" and params.get("navigationId"):
            sent.setdefault(params.get("url"), (now, session, params))
    for goto in gotos:
        found = sent.get(goto["url"])
        if not found:
            continue
        goto["sent"], session, request = found
        navigation, frame = request.get("navigationId"), request.get("frameId")
        for now, method, where, params in seen:
            if where != session:
                continue
            if method == "Page.navigationStarted" and params.get("navigationId") == navigation:
                goto.setdefault("started", now)
            elif method == "Network.responseReceived" and params.get("requestId") == request.get("requestId"):
                goto.setdefault("response", now)
            elif method == "Page.navigationCommitted" and params.get("navigationId") == navigation:
                goto.setdefault("committed", now)
            elif method == "Page.eventFired" and params.get("frameId") == frame and "committed" in goto and now >= goto["committed"]:
                goto.setdefault("dcl" if params.get("name") == "DOMContentLoaded" else "load", now)


async def cycle(browser, base, tag, took, gotos, failed):
    began = time.monotonic()
    context = await browser.new_context()
    await context.route("**/again*", lambda route: route.continue_())
    page = await context.new_page()
    took["new_context"].append(time.monotonic() - began)
    for path in ("/", "/again"):
        goto = {"url": "%s%s?g=%s%s" % (base, path, tag, path.strip("/")), "g": tag + path.strip("/")}
        try:
            goto["t0"] = time.perf_counter()
            await page.goto(goto["url"], wait_until="commit", timeout=60000)
            goto["returned"] = time.perf_counter()
            await page.wait_for_load_state("load", timeout=60000)
            goto["loaded"] = time.perf_counter()
            gotos.append(goto)
        except Exception as error:
            failed.append("%s %s" % (path, str(error).split("\n")[0][:200]))
            break
    await context.close()


async def arm(name, base, tag):
    took, gotos, failed = {"launch": [], "new_context": []}, [], []
    seen = record_juggler()
    from invisible_playwright.async_api import InvisiblePlaywright

    extra = {}
    if not name.startswith("v77"):
        extra["binary_path"] = os.environ["INVPW_BINARY_PATH"]
    if name in PREFS:
        extra["extra_prefs"] = dict(PREFS[name])

    smoke = tag == "smoke"
    cycles = 1 if smoke else CYCLES

    async def one(number):
        began = time.monotonic()
        async with InvisiblePlaywright(seed=20260723, headless=True, **extra) as browser:
            took["launch"].append(time.monotonic() - began)
            await asyncio.gather(*(cycle(browser, base, "%s-%d-%d-" % (tag, number, n), took, gotos, failed)
                                   for n in range(cycles)))

    began = time.monotonic()
    await asyncio.gather(*(one(n) for n in range(1 if smoke else 2 if name in FEW else BROWSERS)))
    wall = time.monotonic() - began
    milestones(seen, gotos)
    print("JSON " + json.dumps({"wall": wall, "took": took, "gotos": gotos, "failed": failed}), flush=True)


# ---------------------------------------------------------------- the sampler

class THREADENTRY32(ctypes.Structure):
    _fields_ = [("size", W.DWORD), ("usage", W.DWORD), ("tid", W.DWORD), ("pid", W.DWORD),
                ("base", W.LONG), ("delta", W.LONG), ("flags", W.DWORD)]


class ACCOUNTING(ctypes.Structure):
    _fields_ = [("user", ctypes.c_longlong), ("kernel", ctypes.c_longlong), ("period_user", ctypes.c_longlong),
                ("period_kernel", ctypes.c_longlong), ("faults", W.DWORD), ("processes", W.DWORD), ("active", W.DWORD),
                ("terminated", W.DWORD)]


class PIDS(ctypes.Structure):
    _fields_ = [("assigned", W.DWORD), ("listed", W.DWORD), ("ids", ctypes.c_size_t * 4096)]


class IO(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("reads", "writes", "others", "read_bytes", "write_bytes", "other_bytes")]


class PERFORMANCE(ctypes.Structure):
    _fields_ = [("size", W.DWORD)] + [(n, ctypes.c_size_t) for n in (
        "commit", "commit_limit", "commit_peak", "physical", "available", "cache", "kernel", "paged", "nonpaged", "page")] + [
        (n, W.DWORD) for n in ("handles", "processes", "threads")]


class VALUE(ctypes.Structure):
    _fields_ = [("status", W.DWORD), ("value", ctypes.c_double)]


def kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    H = W.HANDLE
    P = ctypes.POINTER
    for name, result, arguments in (
        ("CreateJobObjectW", H, [ctypes.c_void_p, W.LPCWSTR]),
        ("AssignProcessToJobObject", W.BOOL, [H, H]),
        ("QueryInformationJobObject", W.BOOL, [H, ctypes.c_int, ctypes.c_void_p, W.DWORD, ctypes.c_void_p]),
        ("OpenProcess", H, [W.DWORD, W.BOOL, W.DWORD]),
        ("OpenThread", H, [W.DWORD, W.BOOL, W.DWORD]),
        ("GetProcessTimes", W.BOOL, [H] + [P(W.FILETIME)] * 4),
        ("GetThreadTimes", W.BOOL, [H] + [P(W.FILETIME)] * 4),
        ("GetProcessIoCounters", W.BOOL, [H, P(IO)]),
        ("GetThreadDescription", ctypes.c_long, [H, P(ctypes.c_void_p)]),
        ("LocalFree", ctypes.c_void_p, [ctypes.c_void_p]),
        ("CreateToolhelp32Snapshot", H, [W.DWORD, W.DWORD]),
        ("Thread32First", W.BOOL, [H, P(THREADENTRY32)]),
        ("Thread32Next", W.BOOL, [H, P(THREADENTRY32)]),
        ("CloseHandle", W.BOOL, [H]),
    ):
        function = getattr(k, name)
        function.restype, function.argtypes = result, arguments
    return k


class Tree:
    def __init__(self, k, process):
        self.k = k
        self.job = k.CreateJobObjectW(None, None)
        if not k.AssignProcessToJobObject(self.job, int(process._handle)):
            raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject")
        self.processes = {}  # pid -> [kind, handle]
        self.threads = {}    # tid -> [pid, name, handle]
        self.most = 0
        self.profiles = set()

    def crash(self, process, line):
        import psutil

        try:
            parent = process.parent()
            print("CRASHREPORTER", line, "| parent", parent.name(), parent.cmdline()[-6:], flush=True)
        except psutil.Error as error:
            print("CRASHREPORTER", line, "| parent gone", error, flush=True)
        for argument in line[1:]:
            if argument.endswith(".dmp"):
                keep(argument)
                keep(argument[:-4] + ".extra")

    def alive(self):
        listed = PIDS()
        self.k.QueryInformationJobObject(self.job, 3, ctypes.byref(listed), ctypes.sizeof(listed), None)
        return set(listed.ids[: listed.listed])

    def sweep(self):
        import psutil

        k = self.k
        alive = self.alive()
        self.most = max(self.most, len(alive))
        for pid in alive - self.processes.keys():
            try:
                process = psutil.Process(pid)
                kind, line = process.name().lower(), process.cmdline()
                if kind == "firefox.exe":
                    kind = line[-1] if "-contentproc" in line else "parent"
                    if kind == "parent" and "-profile" in line:
                        self.profiles.add(line[line.index("-profile") + 1])
                    kind = {"tab": "web"}.get(kind, kind)
                else:
                    if kind == "crashreporter.exe":
                        self.crash(process, line)
                    kind = kind.replace(".exe", "")
            except psutil.Error:
                kind = "?"
            self.processes[pid] = [kind, k.OpenProcess(0x1000, False, pid)]
        snapshot = k.CreateToolhelp32Snapshot(0x4, 0)
        entry = THREADENTRY32()
        entry.size = ctypes.sizeof(entry)
        more = k.Thread32First(snapshot, ctypes.byref(entry))
        while more:
            if entry.pid in alive and entry.tid not in self.threads:
                self.threads[entry.tid] = [entry.pid, "", k.OpenThread(0x0800, False, entry.tid)]
            more = k.Thread32Next(snapshot, ctypes.byref(entry))
        k.CloseHandle(snapshot)
        for thread in self.threads.values():
            if not thread[1]:
                thread[1] = self.name(thread[2])

    def name(self, handle):
        text = ctypes.c_void_p()
        if not handle or self.k.GetThreadDescription(handle, ctypes.byref(text)) < 0 or not text.value:
            return ""
        found = ctypes.wstring_at(text.value)
        self.k.LocalFree(text)
        return found

    def seconds(self, function, handle):
        times = [W.FILETIME() for _ in range(4)]
        if not handle or not function(handle, *(ctypes.byref(t) for t in times)):
            return 0.0
        return sum((t.dwHighDateTime << 32 | t.dwLowDateTime) for t in times[2:]) / 1e7

    def read(self):
        k = self.k
        out = {"cpu": collections.Counter(), "count": collections.Counter(), "read_mb": collections.Counter(),
               "written_mb": collections.Counter(), "other_mb": collections.Counter(), "threads": collections.defaultdict(collections.Counter), "most": self.most}
        for pid, (kind, handle) in self.processes.items():
            out["cpu"][kind] += self.seconds(k.GetProcessTimes, handle)
            out["count"][kind] += 1
            io = IO()
            if handle and k.GetProcessIoCounters(handle, ctypes.byref(io)):
                out["read_mb"][kind] += io.read_bytes / 1e6
                out["written_mb"][kind] += io.write_bytes / 1e6
                out["other_mb"][kind] += io.other_bytes / 1e6
        for pid, name, handle in self.threads.values():
            kind = self.processes.get(pid, ["?"])[0]
            out["threads"][kind][re.sub(r"[\s#-]*\d+$", "", name) or "(unnamed)"] += self.seconds(k.GetThreadTimes, handle)
            if handle:
                k.CloseHandle(handle)
        accounting = ACCOUNTING()
        k.QueryInformationJobObject(self.job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None)
        out["job_cpu"] = (accounting.user + accounting.kernel) / 1e7
        out["job_processes"] = accounting.processes
        out["job_faults"] = accounting.faults
        for kind, handle in self.processes.values():
            if handle:
                k.CloseHandle(handle)
        k.CloseHandle(self.job)
        return out


class Memory(threading.Thread):
    """Every two seconds: the machine (RAM, commit, paging) and, by type of process, private bytes, USS and how many."""

    def __init__(self, tree):
        super().__init__(daemon=True)
        self.files = {}  # (profile, path) -> [mtime, size, times seen changed, bytes grown]
        self.cpu = []  # (seconds, processor seconds of the parents so far)
        self.dated = set()  # the generated_at the profiles were given
        self.tree, self.stop, self.samples = tree, threading.Event(), []
        self.pdh, self.psapi = ctypes.WinDLL("pdh"), ctypes.WinDLL("psapi")
        self.query = W.HANDLE()
        self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query))
        self.counters = {}
        for key, path in COUNTERS.items():
            counter = W.HANDLE()
            if self.pdh.PdhAddEnglishCounterW(self.query, path, None, ctypes.byref(counter)) == 0:
                self.counters[key] = counter
            else:
                print("no counter", path, flush=True)
        self.pdh.PdhCollectQueryData(self.query)

    def run(self):
        import psutil

        began = time.monotonic()
        while not self.stop.wait(2):
            self.walk()
            parents = sum(self.tree.seconds(self.tree.k.GetProcessTimes, handle) for kind, handle in list(self.tree.processes.values()) if kind == "parent")
            self.cpu.append((time.monotonic() - began, parents))
            sample = {"private": collections.Counter(), "uss": collections.Counter(), "n": collections.Counter()}
            performance = PERFORMANCE()
            performance.size = ctypes.sizeof(performance)
            self.psapi.GetPerformanceInfo(ctypes.byref(performance), performance.size)
            sample["available MB"] = performance.available * performance.page / 1e6
            sample["commit MB"] = performance.commit * performance.page / 1e6
            sample["commit limit MB"] = performance.commit_limit * performance.page / 1e6
            sample["swap used MB"] = psutil.swap_memory().used / 1e6
            self.pdh.PdhCollectQueryData(self.query)
            for key, counter in self.counters.items():
                value = VALUE()
                if self.pdh.PdhGetFormattedCounterValue(counter, 0x200, None, ctypes.byref(value)) == 0:
                    sample[key] = value.value / (1e6 if key == "disk MB/s" else 1)
            for pid in self.tree.alive():
                kind = self.tree.processes.get(pid, ["?"])[0]
                try:
                    info = psutil.Process(pid).memory_full_info()
                except psutil.Error:
                    continue
                sample["n"][kind] += 1
                sample["private"][kind] += info.private / 1e6
                sample["uss"][kind] += info.uss / 1e6
            self.samples.append(sample)

    def walk(self):
        for profile in list(self.tree.profiles):
            for folder, _, names in os.walk(profile):
                for name in names:
                    path = os.path.join(folder, name)
                    try:
                        found = os.stat(path)
                    except OSError:
                        continue
                    key = (profile, os.path.relpath(path, profile))
                    if name.endswith((".dmp", ".extra")):
                        keep(path)
                    if name == "user.js":
                        try:
                            with open(path, encoding="utf-8") as text:
                                self.dated.update(re.findall(r'securitystate\.generated_at", (\d+)', text.read()))
                        except OSError:
                            pass
                    before = self.files.get(key)
                    if before is None:
                        self.files[key] = [found.st_mtime_ns, found.st_size, 1, found.st_size]
                    elif before[0] != found.st_mtime_ns or before[1] != found.st_size:
                        before[2] += 1
                        before[3] += max(0, found.st_size - before[1])
                        before[0], before[1] = found.st_mtime_ns, found.st_size

    def done(self):
        self.stop.set()
        self.join()
        self.pdh.PdhCloseQuery(self.query)
        return self.samples


# ---------------------------------------------------------------- the parent

def segments(goto, server):
    """The pieces of one goto, in milliseconds; a piece with a missing end is left out."""
    out = {}
    for before, after in zip(STEPS, STEPS[1:]):
        if before in goto and after in goto:
            out[before + ">" + after] = (goto[after] - goto[before]) * 1000
    if goto["g"] in server:
        arrived, answered = server[goto["g"]]
        if "sent" in goto:
            out["sent>server"] = (arrived - goto["sent"]) * 1000
        if "response" in goto:
            out["server>response"] = (goto["response"] - answered) * 1000
    out["goto"] = (goto["returned"] - goto["t0"]) * 1000
    out["load_wait"] = (goto["loaded"] - goto["returned"]) * 1000
    return out


def line(values):
    ordered = sorted(values)
    return "%.0f/%.0f/%.0f" % (statistics.median(ordered), ordered[int(len(ordered) * 0.9)], ordered[-1])


def memory_report(tag, arm_name, runs):
    samples = [s for one in runs for s in one["memory"]]
    if not samples:
        return

    def column(key):
        return [s[key] for s in samples if key in s] or [0]

    print(tag, arm_name, "memory: RAM free min %.0f MB; commit max %.0f of %.0f MB; swap used max %.0f MB; %s" % (
        min(column("available MB")), max(column("commit MB")), max(column("commit limit MB")), max(column("swap used MB")),
        "; ".join("%s mean %.0f max %.0f" % (key, statistics.mean(column(key)), max(column(key))) for key in COUNTERS)), flush=True)
    peak = max(samples, key=lambda s: sum(s["private"].values()))
    print(tag, arm_name, "at the peak of private bytes, MB private / USS (processes):", ", ".join(
        "%s %.0f / %.0f (%d)" % (kind, value, peak["uss"][kind], peak["n"][kind]) for kind, value in peak["private"].most_common()),
          "; total %.0f / %.0f" % (sum(peak["private"].values()), sum(peak["uss"].values())), flush=True)


def files_report(tag, arm_name, runs):
    """By path inside a profile, numbers folded: per run, files seen, times a change was seen, MB they grew."""
    total = collections.defaultdict(lambda: [0, 0, 0.0])
    for one in runs:
        for (_, path), (_, _, changes, grown) in one["files"].items():
            parts = re.sub(r"[0-9A-F]{16,}|\d+", "N", path.replace("\\", "/")).split("/")
            entry = total["/".join(parts[:5])]
            entry[0] += 1
            entry[1] += changes
            entry[2] += grown / 1e6
    n = len(runs)
    print(tag, arm_name, "profile files (files, changes seen, MB grown):", "; ".join(
        "%s %.0f %.0f %.1f" % (path, v[0] / n, v[1] / n, v[2] / n) for path, v in sorted(total.items(), key=lambda i: -(i[1][2] + i[1][1] / 20))[:25]))
    print(tag, arm_name, "parent cpu s at second:", " ".join("%.0f:%.0f" % point for point in runs[0]["timeline"][::4]))


def report(tag, arm_name, runs):
    cpu, count, read_mb, written_mb = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    threads = collections.defaultdict(collections.Counter)
    pieces = collections.defaultdict(list)
    n = len(runs)
    for one in runs:
        tree = one["tree"]
        for total, key in ((cpu, "cpu"), (count, "count"), (read_mb, "read_mb"), (written_mb, "written_mb")):
            total.update(tree[key])
        for kind, names in tree["threads"].items():
            threads[kind].update(names)
        for goto in one["result"]["gotos"]:
            for key, value in segments(goto, one["server"]).items():
                pieces[key].append(value)
    print(tag, arm_name, "wall %.1f s; job cpu %.1f s; machine busy %.0f%%; processes at once %d, started %.0f; page faults %.0f k; failed %d" % (
        statistics.median(r["result"]["wall"] for r in runs), sum(r["tree"]["job_cpu"] for r in runs) / n, sum(r["busy"] for r in runs) / n,
        max(r["tree"]["most"] for r in runs), sum(r["tree"]["job_processes"] for r in runs) / n,
        sum(r["tree"]["job_faults"] for r in runs) / n / 1000, sum(len(r["result"]["failed"]) for r in runs)), flush=True)
    print(tag, arm_name, "cpu s by type (processes):", ", ".join("%s %.1f (%.1f)" % (k, v / n, count[k] / n) for k, v in cpu.most_common()))
    print(tag, arm_name, "network MB received/sent by the machine per run: %.1f / %.1f; other MB of the parents: %.1f; generated_at: %s" % (
        sum(r["net"][0] for r in runs) / n, sum(r["net"][1] for r in runs) / n, sum(r["tree"]["other_mb"]["parent"] for r in runs) / n,
        sorted(set().union(*(r["dated"] for r in runs)))), flush=True)
    print(tag, arm_name, "read/written MB by type:", ", ".join("%s %.0f/%.0f" % (k, v / n, written_mb[k] / n) for k, v in read_mb.most_common()))
    for kind, _ in cpu.most_common():
        if threads[kind]:
            print(tag, arm_name, "threads", kind + ":", ", ".join("%s %.1f" % (name, v / n) for name, v in threads[kind].most_common(10)))
    memory_report(tag, arm_name, runs)
    files_report(tag, arm_name, runs)
    print(tag, arm_name, "seconds median/p90/max:", ", ".join(
        "%s %s" % (k, "/".join("%.1f" % (float(x) / 1000) for x in line([v * 1000 for r in runs for v in r["result"]["took"][k]]).split("/")))
        for k in ("launch", "new_context")))
    print(tag, arm_name, "goto ms median/p90/max:", ", ".join("%s %s" % (k, line(pieces[k])) for k in
          ["goto", "load_wait"] + [a + ">" + b for a, b in zip(STEPS, STEPS[1:])] + ["sent>server", "server>response"] if pieces[k]), flush=True)


def network():
    """Bytes received and sent by the machine, loopback left out (the site is served on it)."""
    import psutil

    nics = [v for name, v in psutil.net_io_counters(pernic=True).items() if "loopback" not in name.lower()]
    return sum(v.bytes_recv for v in nics), sum(v.bytes_sent for v in nics)


def main():
    import psutil

    import _load

    server = {}

    class Timed(_load._Site):
        def do_GET(self):
            arrived = time.perf_counter()
            super().do_GET()
            self.wfile.flush()
            if "?g=" in self.path:
                server[self.path.split("?g=")[1]] = (arrived, time.perf_counter())

    _load._Site = Timed
    dated = os.environ["STEALTHFOX_SECURITY_STATE"]  # the lab's, which holds security_state/
    empty = os.path.join(os.environ["RUNNER_TEMP"], "state-without-data")
    shutil.copytree(dated, empty, ignore=shutil.ignore_patterns("security_state"))
    print("lab state", sorted(os.listdir(dated)), "-> without data", sorted(os.listdir(empty)), flush=True)
    own = dict(os.environ)
    del own["STEALTHFOX_SECURITY_STATE"]
    began = time.monotonic()
    made = subprocess.run([sys.executable, "-c", "import os; from invisible_core._security_state import ensure_security_state as e; "
                           "r = e(engine=os.environ['INVPW_BINARY_PATH']); print(r); print(r and sorted(os.listdir(r.path)), "
                           "r and sorted(os.listdir(os.path.join(r.path, 'security_state'))))"], env=own, capture_output=True, text=True, timeout=600)
    print("the core's own state in %.0f s:" % (time.monotonic() - began), made.stdout[-1500:], made.stderr[-1500:], flush=True)
    print("cores", psutil.cpu_count(), "RAM MB %.0f" % (psutil.virtual_memory().total / 1e6), flush=True)

    k = kernel()
    pythons = {name: os.environ["PY77"] if name.startswith("v77") else sys.executable for name in ARMS}
    every = {name: [] for name in ARMS}

    def environment(name):
        env = dict(os.environ)
        if name == "v77":
            for key in ("INVISIBLE_SEAL_FILE", "INVISIBLE_CORE_PIN", "INVPW_BINARY_PATH", "STEALTHFOX_E2E_BINARY", "PYTHONPATH"):
                env.pop(key, None)
        if name in ("v77", "l6empty"):
            env["STEALTHFOX_SECURITY_STATE"] = empty
        elif name == "l6real":
            del env["STEALTHFOX_SECURITY_STATE"]
        return env

    with _load.Site() as base:
        broken = []
        for name in ARMS:
            run = subprocess.run([pythons[name], __file__, name, base, "smoke"], env=environment(name), input="go\n",
                                 capture_output=True, text=True, timeout=300)
            lines = [one for one in run.stdout.splitlines() if one.startswith("JSON ")]
            result = json.loads(lines[0][5:]) if lines else None
            ok = bool(result) and not result["failed"] and len(result["gotos"]) == 2
            print("SMOKE", name, "ok" if ok else "BROKEN exit %s %s %s" % (run.returncode, result and result["failed"], run.stderr[-3000:]), flush=True)
            if not ok:
                broken.append(name)
        if broken:
            sys.exit("arms that do not start: %s" % broken)
        for turn in range(TURNS):
            for name in ARMS[turn:] + ARMS[:turn]:
                env = environment(name)
                server.clear()
                with tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as err:
                    psutil.cpu_percent()
                    net = network()
                    # The arm waits for a line before it starts anything, so the whole tree is born inside the job.
                    run = subprocess.Popen([pythons[name], __file__, name, base, "t%d" % turn], env=env, stdin=subprocess.PIPE,
                                           stdout=out, stderr=err, text=True)
                    tree = Tree(k, run)
                    memory = Memory(tree)
                    memory.start()
                    run.stdin.write("go\n")
                    run.stdin.close()
                    deadline = time.monotonic() + 600
                    while run.poll() is None and time.monotonic() < deadline:
                        tree.sweep()
                        time.sleep(0.25)
                    if run.poll() is None:
                        run.kill()
                    busy = psutil.cpu_percent()
                    net = [(after - before) / 1e6 for before, after in zip(net, network())]
                    samples = memory.done()
                    reading = tree.read()
                    out.seek(0)
                    err.seek(0)
                    lines = [one for one in out.read().splitlines() if one.startswith("JSON ")]
                    if not lines:
                        print("TURN", turn, name, "NO RESULT, exit", run.returncode, err.read()[-3000:], flush=True)
                        continue
                one = {"result": json.loads(lines[0][5:]), "tree": reading, "busy": busy, "server": dict(server), "memory": samples,
                       "files": memory.files, "timeline": memory.cpu, "net": net, "dated": memory.dated}
                every[name].append(one)
                if one["result"]["failed"]:
                    print("TURN", turn, name, "failures", one["result"]["failed"][:3])
                report("TURN %d" % turn, name, [one])
    for name in ARMS:
        if every[name]:
            report("TOTAL", name, every[name])


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.stdin.readline()
        asyncio.run(arm(*sys.argv[1:4]))
    else:
        main()
