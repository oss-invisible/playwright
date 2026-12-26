"""PROBE, never merged: stock Firefox on Linux, the pingsender background task against a local endpoint that holds its POST: which
processes of the tree live meanwhile and whether any thread is a sandbox file broker (FSBroker*), the trigger of the crash at the
exit of a background task."""
from __future__ import annotations

import argparse
import collections
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOLD_S = 8.0
POSTS = []


class Endpoint(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        POSTS.append(time.monotonic())
        time.sleep(HOLD_S)
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


def tree(root: int):
    parents = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                stat = Path("/proc", entry, "stat").read_text()
            except OSError:
                continue
            parents[int(entry)] = int(stat.rsplit(")", 1)[1].split()[1])
    found, frontier = [root], [root]
    while frontier:
        frontier = [pid for pid, ppid in parents.items() if ppid in frontier and pid not in found]
        found += frontier
    return found


def look(pid: int):
    try:
        argv = Path("/proc", str(pid), "cmdline").read_bytes().split(b"\0")
        names = []
        for task in os.listdir("/proc/%d/task" % pid):
            try:
                names.append(Path("/proc", str(pid), "task", task, "comm").read_text().strip())
            except OSError:
                pass
    except OSError:
        return None, []
    kind = "parent" if b"-contentproc" not in argv else [a for a in argv if a][-1].decode("utf-8", "replace")
    return kind, names


def one(exe: str, url: str, work: Path) -> dict:
    ping = work / "ping.json"
    ping.write_text(json.dumps({"type": "main", "id": "probe", "payload": {}}), encoding="utf-8")
    env = dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1")
    before = len(POSTS)
    process = subprocess.Popen([exe, "--backgroundtask", "pingsender", url, str(ping)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    output = []
    reader = threading.Thread(target=lambda: output.extend(process.stdout.read().decode("utf-8", "replace").splitlines()), daemon=True)
    reader.start()
    kinds, brokers, deadline = collections.Counter(), set(), time.monotonic() + 90
    while process.poll() is None and time.monotonic() < deadline:
        for pid in tree(process.pid):
            kind, names = look(pid)
            if kind is None:
                continue
            kinds[kind] += 1
            brokers.update("%s in %s" % (n, kind) for n in names if n.startswith("FSBroker"))
        time.sleep(0.05)
    timed_out = process.poll() is None
    if timed_out:
        process.kill()
    process.wait()
    reader.join(5)
    return {"posted": len(POSTS) > before, "exit": process.returncode, "timed_out": timed_out, "processes": sorted(kinds),
            "brokers": sorted(brokers), "sent": not ping.exists(), "output": output[-8:]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--runs", type=int, default=15)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://localhost:%d/submit" % server.server_address[1]
    runs = []
    for _ in range(args.runs):
        with tempfile.TemporaryDirectory() as work:
            runs.append(one(args.exe, url, Path(work)))
        print("RUN %s" % json.dumps(runs[-1]), flush=True)
    (args.out / "bgtask.json").write_text(json.dumps(runs, indent=1), encoding="utf-8")
    count = collections.Counter()
    for r in runs:
        count["posted"] += r["posted"]
        count["sent"] += r["sent"]
        count["with_a_broker_thread"] += bool(r["brokers"])
        count["exit_%s" % r["exit"]] += 1
        count.update("process_%s" % p for p in r["processes"])
    print("SUMMARY runs=%d %s brokers=%s" % (len(runs), json.dumps(count), sorted({b for r in runs for b in r["brokers"]})), flush=True)
    return 0 if count["posted"] else 1


if __name__ == "__main__":
    sys.exit(main())
