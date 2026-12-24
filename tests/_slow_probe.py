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

BROWSERS, CYCLES, TURNS = 6, 5, 4
ARMS = ("v77", "cand", "delay60", "cache77", "nodwcore", "v77two", "candtwo")
FEW = ("v77two", "candtwo")  # two browsers instead of six
PREFS = {
    "delay60": {"gfx.font_loader.delay": 60000},
    # What the engine does when the core writes none of the three (F132): StaticPrefList.yaml of the source.
    "cache77": {"browser.cache.disk.smart_size.enabled": True, "browser.cache.disk.capacity": 256000,
                "browser.cache.memory.capacity": -1},
}
STEPS = ("t0", "started", "sent", "response", "committed", "dcl", "load")
COUNTERS = {"pages/s": r"\Memory\Pages/sec", "faults/s": r"\Memory\Page Faults/sec", "pagefile %": r"\Paging File(_Total)\% Usage",
            "disk MB/s": r"\PhysicalDisk(_Total)\Disk Bytes/sec"}


# ---------------------------------------------------------------- the arm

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
        extra["binary_path"] = os.environ["FF_NODW" if name == "nodwcore" else "INVPW_BINARY_PATH"]
    if name in PREFS:
        extra["extra_prefs"] = dict(PREFS[name])

    async def one(number):
        began = time.monotonic()
        async with InvisiblePlaywright(seed=20260723, headless=True, **extra) as browser:
            took["launch"].append(time.monotonic() - began)
            await asyncio.gather(*(cycle(browser, base, "%s-%d-%d-" % (tag, number, n), took, gotos, failed)
                                   for n in range(CYCLES)))

    began = time.monotonic()
    await asyncio.gather(*(one(n) for n in range(2 if name in FEW else BROWSERS)))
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
                    kind = {"tab": "web"}.get(kind, kind)
                else:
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
               "written_mb": collections.Counter(), "threads": collections.defaultdict(collections.Counter), "most": self.most}
        for pid, (kind, handle) in self.processes.items():
            out["cpu"][kind] += self.seconds(k.GetProcessTimes, handle)
            out["count"][kind] += 1
            io = IO()
            if handle and k.GetProcessIoCounters(handle, ctypes.byref(io)):
                out["read_mb"][kind] += io.read_bytes / 1e6
                out["written_mb"][kind] += io.write_bytes / 1e6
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

        while not self.stop.wait(2):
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
    print(tag, arm_name, "read/written MB by type:", ", ".join("%s %.0f/%.0f" % (k, v / n, written_mb[k] / n) for k, v in read_mb.most_common()))
    for kind, _ in cpu.most_common():
        if threads[kind]:
            print(tag, arm_name, "threads", kind + ":", ", ".join("%s %.1f" % (name, v / n) for name, v in threads[kind].most_common(10)))
    memory_report(tag, arm_name, runs)
    print(tag, arm_name, "goto ms median/p90/max:", ", ".join("%s %s" % (k, line(pieces[k])) for k in
          ["goto", "load_wait"] + [a + ">" + b for a, b in zip(STEPS, STEPS[1:])] + ["sent>server", "server>response"] if pieces[k]), flush=True)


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
    engine = os.path.dirname(os.environ["INVPW_BINARY_PATH"])
    copy = os.path.join(os.environ["RUNNER_TEMP"], "engine-nodw")
    shutil.copytree(engine, copy)
    library = os.path.join(copy, "DWriteCore.dll")
    print("candidate engine has DWriteCore.dll", os.path.exists(library), flush=True)
    if os.path.exists(library):
        os.remove(library)
    os.environ["FF_NODW"] = os.path.join(copy, "firefox.exe")
    print("cores", psutil.cpu_count(), "RAM MB %.0f" % (psutil.virtual_memory().total / 1e6), flush=True)

    k = kernel()
    pythons = {name: os.environ["PY77"] if name.startswith("v77") else sys.executable for name in ARMS}
    every = {name: [] for name in ARMS}
    with _load.Site() as base:
        for turn in range(TURNS):
            for name in ARMS[turn:] + ARMS[:turn]:
                env = dict(os.environ)
                if name.startswith("v77"):
                    for key in ("INVISIBLE_SEAL_FILE", "INVISIBLE_CORE_PIN", "INVPW_BINARY_PATH", "STEALTHFOX_E2E_BINARY", "PYTHONPATH"):
                        env.pop(key, None)
                server.clear()
                with tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as err:
                    psutil.cpu_percent()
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
                    samples = memory.done()
                    reading = tree.read()
                    out.seek(0)
                    err.seek(0)
                    lines = [one for one in out.read().splitlines() if one.startswith("JSON ")]
                    if not lines:
                        print("TURN", turn, name, "NO RESULT, exit", run.returncode, err.read()[-3000:], flush=True)
                        continue
                one = {"result": json.loads(lines[0][5:]), "tree": reading, "busy": busy, "server": dict(server), "memory": samples}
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
