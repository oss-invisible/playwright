"""What the files of a new engine package cost: time until a page is ready, and private memory of the browser.

Two engines (the old package and the new one) are launched alternately in the same job, so both see the same machine. Every launch is its own Python process (the seal
of an engine is read once per process), loads the same page of text from a server on 127.0.0.1, and reports:

- ``ready_s``: from the start of the launch to the page loaded and ``document.fonts.ready`` resolved;
- ``private_mb``: the sum of the private memory (psutil ``uss``) of every process whose executable lies in the engine's folder, read after the page is ready and the
  browser has had ``SETTLE_S`` seconds to finish starting (the same for both engines).

The files of the package are mapped and shared, so the private cost of the new one may only be that of its indexes. Red (exit 1) if the median time of the new
package is more than 5% AND more than 50 ms above the old one, or if its median private memory is more than 10 MB above. A first launch of each engine is made and
thrown away (the file cache of the machine is cold for it).

    python scripts/measure_start_and_memory.py --old-exe A --new-exe B [--old-seal S] [--new-seal S] [--runs 20] [--out r.json]
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

SETTLE_S = 2.0
TIME_PERCENT = 5.0
TIME_MS = 50.0
MEMORY_MB = 10.0
LAUNCH_LIMIT_S = 180

FAMILIES = ("Arial", "Times New Roman", "Courier New", "Segoe UI", "Calibri", "Cambria", "Verdana", "Georgia", "Microsoft YaHei", "Yu Gothic", "Malgun Gothic",
            "serif", "sans-serif", "monospace")
TEXT = "The quick brown fox jumps over the lazy dog 0123456789. "
PAGE = "<!doctype html><meta charset=utf-8><title>text</title>" + "".join(
    '<p style="font-family: \'%s\'">%s</p>' % (family, TEXT * 6) if " " in family else '<p style="font-family: %s">%s</p>' % (family, TEXT * 6)
    for family in FAMILIES)


def browser_processes(exe: Path):
    """The processes whose executable lies in the folder of the engine ``exe`` (the parent and every child of it)."""
    import psutil

    folder = os.path.normcase(str(exe.resolve().parent)) + os.sep
    found = []
    for process in psutil.process_iter():
        try:
            if os.path.normcase(process.exe()).startswith(folder):
                found.append(process)
        except (psutil.Error, OSError):
            continue  # ended while it was read, or a process of another user
    return found


def child(exe: Path, url: str) -> None:
    """One launch: prints one line of JSON with the time to ready, the private memory and the number of processes."""
    from invisible_playwright import InvisiblePlaywright

    start = time.perf_counter()
    with InvisiblePlaywright(seed=42, binary_path=str(exe), headless=True, humanize=False) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=60000)
        page.evaluate("() => document.fonts.ready.then(() => 1)")
        ready = time.perf_counter() - start
        time.sleep(SETTLE_S)
        processes = browser_processes(exe)
        if len(processes) < 2:
            raise SystemExit("FAIL %d process of the browser found under %s: the memory would not be that of the browser" % (len(processes), exe.parent))
        import psutil

        private = 0
        for process in processes:
            try:
                private += process.memory_full_info().uss
            except psutil.NoSuchProcess:
                pass  # ended between the listing and the reading: it holds no memory
    print(json.dumps({"ready_s": ready, "private_mb": private / (1024 * 1024), "processes": len(processes)}))


def launch(exe: Path, seal: str, url: str) -> dict:
    env = dict(os.environ)
    env.pop("INVISIBLE_SEAL_FILE", None)
    if seal:
        env.update(INVISIBLE_SEAL_FILE=seal, INVISIBLE_CORE_PIN="allow", INVISIBLE_CORE_AUTOFIX="off")
    done = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--child", str(exe), url], env=dict(env, PYTHONUTF8="1"), capture_output=True, text=True, encoding="utf-8", timeout=LAUNCH_LIMIT_S)
    if done.returncode:
        raise SystemExit("FAIL the launch of %s ended with %d:\n%s%s" % (exe, done.returncode, done.stdout[-2000:], done.stderr[-4000:]))
    return json.loads(done.stdout.strip().splitlines()[-1])


def judge(old: list, new: list) -> list:
    """The medians of the two engines and the reasons to be red (an empty list: green)."""
    time_old, time_new = (statistics.median(r["ready_s"] for r in runs) for runs in (old, new))
    memory_old, memory_new = (statistics.median(r["private_mb"] for r in runs) for runs in (old, new))
    slower_ms = (time_new - time_old) * 1000.0
    slower_percent = (time_new / time_old - 1.0) * 100.0
    heavier_mb = memory_new - memory_old
    print("ready, median: old %.3f s, new %.3f s: %+.0f ms (%+.1f%%)" % (time_old, time_new, slower_ms, slower_percent))
    print("private memory, median: old %.1f MB, new %.1f MB: %+.1f MB" % (memory_old, memory_new, heavier_mb))
    reasons = []
    if slower_percent > TIME_PERCENT and slower_ms > TIME_MS:
        reasons.append("the new package is ready %+.0f ms (%+.1f%%) later; the limit is %.0f%% and %.0f ms" % (slower_ms, slower_percent, TIME_PERCENT, TIME_MS))
    if heavier_mb > MEMORY_MB:
        reasons.append("the new package has %+.1f MB of private memory more; the limit is %.0f MB" % (heavier_mb, MEMORY_MB))
    return reasons


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (the name http.server calls)
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main() -> int:
    if sys.argv[1:2] == ["--child"]:
        child(Path(sys.argv[2]), sys.argv[3])
        return 0
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--old-exe", required=True, type=Path)
    parser.add_argument("--new-exe", required=True, type=Path)
    parser.add_argument("--old-seal", default="")
    parser.add_argument("--new-seal", default="")
    parser.add_argument("--runs", type=int, default=20, help="launches of each engine")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.old_exe.resolve() == args.new_exe.resolve():
        raise SystemExit("FAIL the old and the new engine are the same executable (%s): there is nothing to compare" % args.old_exe)
    engines = (("old", args.old_exe, args.old_seal), ("new", args.new_exe, args.new_seal))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    results = {"old": [], "new": []}
    try:
        for name, exe, seal in engines:
            launch(exe, seal, url)
        for turn in range(args.runs):
            # old, new, then new, old: a machine that drifts does not favour one of the two
            for name, exe, seal in engines if turn % 2 == 0 else engines[::-1]:
                result = launch(exe, seal, url)
                results[name].append(result)
                print("%2d %s ready %.3f s, private %.1f MB, %d processes" % (turn + 1, name, result["ready_s"], result["private_mb"], result["processes"]), flush=True)
    finally:
        server.shutdown()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    reasons = judge(results["old"], results["new"])
    for reason in reasons:
        print("FAIL " + reason)
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
