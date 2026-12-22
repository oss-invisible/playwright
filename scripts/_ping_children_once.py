"""One-off measure (Linux): which processes the pingsender background task starts, and which of them have a file-system broker.

The endpoint holds its answer, so the task is alive while /proc is read. For every process that descends from a
`--backgroundtask pingsender` process: its command line and name. For the task itself: its `FSBroker<pid>` threads."""
import http.server
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tests"))

from _session_end import EndingPlaywright  # noqa: E402

HOLD = 3.0
requests = []


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 20

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        requests.append(self.headers.get("User-Agent"))
        time.sleep(HOLD)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


def read(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def table():
    out = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        stat = read("/proc/%s/stat" % name)
        if not stat:
            continue
        ppid = int(stat.rsplit(")", 1)[1].split()[1])
        out[int(name)] = (ppid, read("/proc/%s/cmdline" % name).split("\0"), read("/proc/%s/comm" % name).strip())
    return out


tasks, children, brokers = {}, {}, {}
stop = threading.Event()


def sample():
    while not stop.is_set():
        procs = table()
        for pid, (_, argv, _) in procs.items():
            if "pingsender" in argv and any(a.endswith("backgroundtask") for a in argv):
                tasks.setdefault(pid, argv[1:3])
        family = set(tasks) | set(children)
        grown = True
        while grown:
            grown = False
            for pid, (ppid, argv, comm) in procs.items():
                if ppid in family and pid not in family:
                    family.add(pid)
                    grown = True
        for pid in family - set(tasks):
            if pid in procs:
                ppid, argv, comm = procs[pid]
                # the last argument of a child is its process type; no environment is read, no proxy exists here
                children.setdefault(pid, {})["%s | ... %s" % (comm, " ".join(a for a in argv[-4:] if a))] = ppid
        for pid in list(tasks):
            try:
                tids = os.listdir("/proc/%d/task" % pid)
            except OSError:
                continue
            for tid in tids:
                comm = read("/proc/%d/task/%s/comm" % (pid, tid)).strip()
                if comm.startswith("FSBroker"):
                    brokers.setdefault(pid, set()).add(comm)
        time.sleep(0.01)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
sampler = threading.Thread(target=sample)
sampler.start()
try:
    for run in range(3):
        prefs = {"toolkit.telemetry.server": "http://localhost:%d" % server.server_address[1]}
        with EndingPlaywright(seed=42, binary_path=os.environ["FF"], headless=True, humanize=False, locale="en-US",
                              timezone="America/New_York", extra_prefs=prefs) as browser:
            browser.new_page().goto("about:blank", timeout=60_000)
        time.sleep(HOLD + 2)
finally:
    stop.set()
    sampler.join()
    server.shutdown()
result = {"requests": requests, "tasks": tasks,
          "children": {p: sorted(v.items()) for p, v in children.items()},
          "brokers": {p: sorted(v) for p, v in brokers.items()}}
print(json.dumps(result, indent=1))
assert tasks, "no pingsender task was seen: the measure is empty"
