"""Probe (branch only, never merged): the first page of a browser just launched. Is its process a preallocated one, and what does making the font families
it asks for cost (parent InitializeFamily, content SendInitializeFamily)?

    python probe/arms/first.py <directory>        with FF=<engine executable>; MODE=log|prof, LAUNCHES (20)

MODE=log reads the Process log of the parent for the navigation to the page; MODE=prof writes one Gecko profile per launch (parent and content main threads).
"""
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = (b"<!doctype html><meta charset=utf-8><p style='font-family:serif'>serif <b>bold</b></p><p style='font-family:sans-serif'>sans <b>bold</b></p>"
        b"<p style='font-family:monospace'>mono 123</p><p style='font-family:system-ui'>ui</p><p style='font-family:Georgia'>geo</p>")
LINE = re.compile(r"\[(Parent) \d+: [^\]]*\]: \w/Process (.*)")


class _Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def outcome(lines):
    """What the parent did for the navigation to the page, from the lines after the first request for its remote type."""
    start = next((i for i, text in enumerate(lines) if "for type webIsolated=http://127.0.0.1" in text or "for type web=" in text), None)
    if start is None:
        return "no request seen"
    for text in lines[start:]:
        if "Use prealloc process" in text:
            return "prealloc, still launching" if "still launching" in text else "prealloc"
        if "new immediate process" in text or "Launching new process immediately" in text:
            return "new process"
        if "Reused process" in text or "Existing host process" in text:
            return "reused process"
    return "nothing matched"


def main(out_dir):
    ff, out, mode = os.environ["FF"], Path(out_dir), os.environ.get("MODE", "log")
    launches = int(os.environ.get("LAUNCHES", "20"))
    if mode == "prof":
        from invisible_core import environment          # the core drops every MOZ_* of the shell from the engine

        os.environ.update(MOZ_PROFILER_STARTUP="1", MOZ_PROFILER_STARTUP_INTERVAL="0.2", MOZ_PROFILER_STARTUP_ENTRIES="8000000",
                          MOZ_PROFILER_STARTUP_FEATURES="stackwalk,cpu", MOZ_PROFILER_STARTUP_FILTERS="GeckoMain")
        environment.FAMILIES_PASSED += tuple(k for k in ("MOZ_PROFILER_STARTUP", "MOZ_PROFILER_STARTUP_INTERVAL", "MOZ_PROFILER_STARTUP_ENTRIES",
                                                         "MOZ_PROFILER_STARTUP_FEATURES", "MOZ_PROFILER_STARTUP_FILTERS", "MOZ_PROFILER_SHUTDOWN"))
    from invisible_playwright import InvisiblePlaywright

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/page" % server.server_address[1]
    summary = {}
    for wait in (0, 3) if mode == "log" else (0,):
        for i in range(launches):
            here = out / ("%s-%d-%02d" % (mode, wait, i))
            here.mkdir(parents=True, exist_ok=True)
            if mode == "log":
                os.environ["MOZ_LOG"] = "timestamp,sync,Process:5"
                os.environ["MOZ_LOG_FILE"] = str(here / "ff-%PID")
            else:
                os.environ["MOZ_PROFILER_SHUTDOWN"] = str(here / "profile-%p.json")
            with InvisiblePlaywright(seed=42, binary_path=ff, headless=False, humanize=False) as browser:
                time.sleep(wait)
                page = browser.new_page()
                page.goto(url)
                page.evaluate("document.fonts.ready.then(() => 1)")
            if mode == "log":
                lines = []
                for path in sorted(here.glob("ff-*")):
                    text = path.read_text(encoding="utf-8", errors="replace")
                    lines += [m.group(2) for m in (LINE.search(row) for row in text.splitlines()) if m]
                got = outcome(lines)
                summary.setdefault(wait, []).append(got)
                print("wait %d launch %02d: %s" % (wait, i, got), flush=True)
                if i == 0:
                    for row in lines[:60]:
                        print("    " + row[:200], flush=True)
            else:
                print("launch %02d: %s" % (i, [(f.name, f.stat().st_size) for f in here.glob("*.json")]), flush=True)
    for wait, got in summary.items():
        print("SUMMARY wait %ds: %s" % (wait, json.dumps({k: got.count(k) for k in sorted(set(got))})), flush=True)
    server.shutdown()


if __name__ == "__main__":
    main(sys.argv[1])
