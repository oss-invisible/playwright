"""PROBE, never merged: what keeps the browser busy when 6 browsers hold 5 windows each, and what the drawn pointer of Juggler is in it.

Every job runs one round of each arm of its group, one after the other on the same machine, in an order that changes with the job.
  group g (all windows exist first, then goto "/" and "/again" in every window, then 10 s idle), on Windows and on Linux:
    N    the candidate's engine with the sheet quiet-throbber.css emptied: the loading animations of a tab are drawn
    NH   the candidate's engine as it is
  Both are copies made by engines.py, with omni.ja rewritten the same way.
"""
import argparse
import collections
import json
import os
import ctypes
import queue
import subprocess
import sys
import threading
import time

import psutil

import engines

if os.name == "nt":
    import threads_win
else:
    import threads_linux as threads_win

BROWSERS, CYCLES, IDLE = 6, 5, 10.0
HERE = os.path.dirname(os.path.abspath(__file__))
ARMS = {"N": ("ours", "goto", ""), "NH": ("ours", "goto", "")}
ENGINES = {"N": "bare", "NH": "sheet"}
GROUPS = {"g": ("N", "NH")}


def is_firefox(process):
    """A process of the browser: on Linux a content process is named after what it does, so the file it runs says it."""
    try:
        if os.name == "nt":
            return process.name().lower().startswith("firefox")
        return os.path.basename(process.exe()).startswith("firefox")
    except psutil.Error:
        return False


class Sampler(threading.Thread):
    """CPU seconds per kind of process and per thread between open() and close(), and the busy share of the machine."""

    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.seen = {}
        self.window = None
        self.kinds = {}
        self.pid_kind = {}
        self.parents = {}  # the firefox processes that are not content processes: their switches and who started them
        self.threads = threads_win.Threads()

    def kind(self, process, key):
        if key not in self.kinds:
            name = process.name().lower()
            try:
                line = process.cmdline() if is_firefox(process) or name.startswith(("python", "py-spy")) else []
            except psutil.Error:
                line = []
            if is_firefox(process):
                self.kinds[key] = "firefox:" + (line[-1] if "-contentproc" in line else "parent")
                if "-contentproc" not in line:
                    try:
                        above = process.parent().name() if process.parent() else "gone"
                    except psutil.Error:
                        above = "unreadable"
                    words = " ".join(a for a in line[1:] if a.startswith("-")) if line else "command line unreadable"
                    self.parents[key] = [words, above, process.pid, process.ppid()]
            elif name.startswith("python"):
                text = " ".join(line)
                self.kinds[key] = ("python:driver" if "driver.py" in text else "python:site" if "site_server" in text
                                   else "python:sampler" if process.pid == os.getpid() else "python:other")
            else:
                self.kinds[key] = "node" if name.startswith("node") else "other:" + name
        return self.kinds[key]

    def read(self):
        firefox = 0
        for process in psutil.process_iter():
            if process.pid == 0:  # the idle "process" is not work
                continue
            try:
                key = (process.pid, process.create_time())
                times = process.cpu_times()
                kind = self.kind(process, key)
            except psutil.Error:
                continue
            self.seen[key] = (kind, times.user + times.system)
            self.pid_kind[process.pid] = kind
            firefox += kind.startswith("firefox")
        return firefox

    def watched(self):
        return {pid for pid, kind in self.pid_kind.items() if kind.startswith(("firefox", "python:driver", "node", "other:dwm"))}

    def spent(self):
        by_kind = collections.Counter()
        for key, (kind, seconds) in self.seen.items():
            by_kind[kind] += seconds - self.window["base"].get(key, 0.0)
        return by_kind

    def run(self):
        psutil.cpu_percent(None)
        tick = 0
        while True:
            time.sleep(0.5)
            with self.lock:
                if self.window is None:
                    continue
                tick += 1
                live = self.read()
                self.window["busy"].append(psutil.cpu_percent(None))
                self.window["firefox_alive"] = max(self.window["firefox_alive"], live)
                coarse = collections.Counter()
                for kind, seconds in self.spent().items():
                    coarse[kind if kind.startswith("firefox") else kind.split(":")[0]] += seconds
                self.window["series"].append((round(time.time() - self.window["start"], 2), {k: round(v, 2) for k, v in coarse.items() if v > 0.05}))
                if tick % 2 == 0:
                    self.threads.read(self.watched())

    def open(self):
        with self.lock:
            self.seen = {}
            self.read()
            self.threads.start(self.watched())
            total = psutil.cpu_times()
            psutil.cpu_percent(None)
            self.window = {"base": {k: v[1] for k, v in self.seen.items()}, "total": total, "busy": [], "firefox_alive": 0,
                           "series": [], "start": time.time()}

    def close(self):
        with self.lock:
            self.read()
            self.threads.read(self.watched())
            total = psutil.cpu_times()
            by_kind, by_thread = self.spent(), self.threads.totals(self.pid_kind)
            parents = [self.parents[k] + [round(v[1] - self.window["base"].get(k, 0.0), 2), round(k[1] - self.window["start"], 1)]
                       for k, v in self.seen.items() if k in self.parents]
            window, self.window = self.window, None
            self.threads.close()
            first = window["total"]
            machine = sum(total) - sum(first) - (total.idle - first.idle)
        return {"cpu_by_kind": {k: round(v, 3) for k, v in by_kind.items() if v > 0.05}, "cpu_machine": round(machine, 2),
                "cpu_by_thread": by_thread, "busy": window["busy"], "series": window["series"],
                "firefox_alive_max": window["firefox_alive"], "parents": parents}

    def drop(self):
        with self.lock:
            self.window = None
            self.threads.close()


def marker(stream, out):
    """Reads the driver's stdout on a thread: its own lines go to the log, the markers to a queue."""
    def read():
        for line in stream:
            if line.startswith("##"):
                out.put(line.strip())
            else:
                sys.stdout.write("    [driver] " + line[:300])
        out.put("##EOF")

    threading.Thread(target=read, daemon=True).start()


def expect(marks, name, seconds):
    got = marks.get(timeout=seconds)
    if not got.startswith(name):
        raise RuntimeError("the driver said %s, %s was expected" % (got, name))
    return got


def kill_tree(process):
    try:
        whole = psutil.Process(process.pid)
        for one in whole.children(recursive=True) + [whole]:
            try:
                one.kill()
            except psutil.Error:
                pass
    except psutil.Error:
        pass


def quantile(values, q):
    return values[min(len(values) - 1, int(len(values) * q))] if values else -1.0


def settle():
    """No Firefox of the round before is left when the next one starts: waits for them to exit, ends what stays after 30 s."""
    def left():
        return [p for p in psutil.process_iter() if is_firefox(p)]

    start = time.time()
    while left() and time.time() - start < 30:
        time.sleep(0.5)
    stayed = left()
    for process in stayed:  # every Firefox of this runner was started by this script
        try:
            process.kill()
        except psutil.Error:
            pass
    time.sleep(5)
    return time.time() - start, len(stayed)


def round_of(arm, label, site, sampler, out_dir, browsers=BROWSERS, cycles=CYCLES, dpr=1.0, gecko=False):
    client, mode, variant = ARMS[arm]
    path = os.path.join(out_dir, "%s-driver.json" % label)
    command = [sys.executable, "-u", os.path.join(HERE, "driver.py"), "--arm", client, "--mode", mode, "--variant", variant,
               "--browsers", str(browsers), "--cycles", str(cycles), "--base", site, "--label", label, "--out", path, "--dpr", str(dpr)]
    profile = os.path.join(out_dir, "gecko-%s.json" % label)
    if gecko:
        command += ["--gecko", profile]
    patience = 3 if gecko else 1
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", errors="replace",
                               env=engines.environment(os.environ["PROBE_ENGINES"], ENGINES[arm]))
    marks = queue.Queue()
    marker(process.stdout, marks)

    def tell(word):
        process.stdin.write(word + "\n")
        process.stdin.flush()

    waited, ended = settle()
    print("    before %s: %.1f s for the Firefox of before, %d ended" % (label, waited, ended), flush=True)
    windows = {}
    try:
        expect(marks, "##READY", 120)
        tell("start")
        expect(marks, "##SETUP", 200 * patience)
        sampler.open()
        start = time.time()
        tell("go")
        if mode == "goto":
            expect(marks, "##LOADED", 150 * patience)
            duration = time.time() - start
            windows["load"] = sampler.close()
            sampler.open()
            time.sleep(IDLE)
            windows["idle"] = sampler.close()
            tell("close")
            expect(marks, "##DONE", 150 * patience)
        else:
            expect(marks, "##DONE", 200)
            duration = time.time() - start
            windows["load"] = sampler.close()
        tell("bye")
        process.wait(timeout=90 * patience)
    except Exception as failure:
        print("round %s FAILED: %r" % (label, failure), flush=True)
        sampler.drop()
        kill_tree(process)
        return
    part = json.load(open(path, encoding="utf-8"))
    os.remove(path)
    if gecko:
        print("    gecko profile %s" % (os.path.getsize(profile) if os.path.exists(profile) else "MISSING"), flush=True)
    result = {"label": label, "arm": arm, "duration": round(duration, 3), "driver": part, "windows": windows}
    with open(os.path.join(out_dir, "round-%s.json" % label), "w", encoding="utf-8") as out:
        json.dump(result, out)
    words = []
    for step, name in (("/", "goto1"), ("/again", "goto2")):
        rows = [r for r in part["goto"] if r[1] == step]
        client_took = sorted(r[3] - r[2] for r in rows if r[3])
        page_took = sorted(r[4] - r[2] for r in rows if r[4])
        over = sum(1 for r in rows if (r[4] is None) or (r[4] - r[2] > 30))
        words.append("%s n %d client p50 %.2f p95 %.2f | page p50 %.2f p95 %.2f | over30 %d" % (
            name, len(rows), quantile(client_took, 0.5), quantile(client_took, 0.95), quantile(page_took, 0.5), quantile(page_took, 0.95), over))
    cpu = {w: {k: round(v, 1) for k, v in data["cpu_by_kind"].items() if k.startswith("firefox") and v >= 0.2} for w, data in windows.items()}
    print("round %-10s %6.1f s | %s | %s | cpu %s | errors %d" % (label, duration, words[0], words[1], json.dumps(cpu), len(part["errors"])), flush=True)
    for w, data in windows.items():
        print("    %s threads " % w + "; ".join("%s %.1f(%d)" % (k, v[0], v[1]) for k, v in sorted(data["cpu_by_thread"].items(), key=lambda kv: -kv[1][0])[:8]), flush=True)
    for one in part["geometry"][:6]:
        print("    geometry %s" % json.dumps(one), flush=True)
    for error in part["errors"][:4]:
        print("    error %s" % json.dumps(error)[:600], flush=True)
    print("    prefs %s" % json.dumps(part["prefs"]), flush=True)
    return part


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", choices=sorted(GROUPS), required=True)
    ap.add_argument("--job", type=int, required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    print("cpus %d, memory %.1f GB" % (psutil.cpu_count(), psutil.virtual_memory().total / 2**30), flush=True)
    site_process = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "site_server.py")],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    site = "http://127.0.0.1:%s" % site_process.stdout.readline().split()[1]
    sampler = Sampler()
    sampler.start()
    arms = GROUPS[args.group]
    round_of(arms[0], "warm" + arms[0], site, sampler, args.out, browsers=1, cycles=1)  # one window: warms the disk caches
    shift = (args.job - 1) % len(arms)
    for arm in arms[shift:] + arms[:shift]:
        round_of(arm, "%s%d%s" % (args.group, args.job, arm), site, sampler, args.out)
    site_process.stdin.close()


if __name__ == "__main__":
    main()
