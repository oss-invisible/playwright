"""Probe (branch only, never merged): a page load in a new and in a warm content process, retail against the engine before and the engine of a candidate.

    python probe/arms/three.py <directory>    with INVPW_RETAIL_FIREFOX, FF_OLD and FF_NEW (the engines), PY_OLD and PY_NEW (the pythons with the wrapper and
                                              core of before and of the candidate), SEAL_<engine>_<core>; ROUNDS (31; the first is not counted)

Both engines run with the wrapper and core of the candidate, so only the engine differs between them; if the engine of before does not start with those, it
runs with its own, and the log says so.

Each launch is a new browser. The boot page (localhost) goes to 127.0.0.1, another site, so the first measured page is the first of a process of the spare
pool ("first"); it then goes to a second page of the same site ("warm"). The pages are those of point1.py (a small one; a "real" one with a stylesheet, a
script, eight images and about 1500 elements). Where the time falls, ms, from the page's own clock: doc (request to end of the document), css and js (the two
resources), wait (document received to the first script that runs: parse and the two resources), dom (1000 elements made), style (restyle), layout, tail (end of
that script to the end of DOMContentLoaded), then dcl, load, total (from the start of the navigation) and fcp. Nothing drives the browser while it measures.
"""
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import psutil

import point1 as p1
import point9 as p9

HERE = Path(__file__).resolve().parent
ARMS = ("retail", "old", "new")
SIZES = ("small", "real")
STEPS = ((1, "first"), (2, "warm"))
KEYS = {"small": ("dcl", "load", "total", "fcp", "doc", "wait", "tail"),
        "real": ("dcl", "load", "total", "fcp", "doc", "css", "js", "wait", "dom", "style", "layout", "tail")}

JS = (b"const s0 = performance.now(); const b = document.getElementById('b'); const f = document.createDocumentFragment();"
      b"for (let i = 0; i < 1000; i++) { const d = document.createElement('div'); d.className = 'c' + (i % 400); d.textContent = 'row ' + i; f.appendChild(d); }"
      b"b.appendChild(f); const s1 = performance.now(); getComputedStyle(b.lastChild).color; const s2 = performance.now(); b.offsetHeight;"
      b"window.marks = [s0, s1, s2, performance.now()];")

MEASURE = (
    "const inline = performance.now();"
    "const measure = () => new Promise(done => addEventListener('load', () => setTimeout(() => {"
    " const n = performance.getEntriesByType('navigation')[0]; const paint = performance.getEntriesByName('first-contentful-paint')[0];"
    " const m = window.marks || [inline, inline, inline, inline];"
    " const out = {dcl: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd, total: n.loadEventEnd - n.startTime,"
    " fcp: paint ? paint.startTime : -1, doc: n.responseEnd - n.requestStart, wait: m[0] - n.responseEnd, tail: n.domContentLoadedEventEnd - m[3]};"
    " if (window.marks) { out.dom = m[1] - m[0]; out.style = m[2] - m[1]; out.layout = m[3] - m[2];"
    " for (const r of performance.getEntriesByType('resource')) { const p = new URL(r.name).pathname;"
    " if (p == '/c') out.css = r.responseEnd - r.startTime; if (p == '/j') out.js = r.responseEnd - r.startTime; } }"
    " done(out); }, 300)));"
)


def measured(run_id, size, step):
    head = "<!doctype html><meta charset=utf-8><body>" + p1.content(size) + "<script>const ID = %s;" % json.dumps(run_id) + p9.POST + MEASURE
    if step == 1:
        then = "location.href = '/q2?id=%s&s=%s'" % (run_id, size)
        return head + "measure().then(o => { sessionStorage.first = JSON.stringify(o); %s; });</script>" % then
    return head + ("measure().then(o => { const a = JSON.parse(sessionStorage.first); const out = {};"
                   " for (const k in a) out[k + '1'] = a[k]; for (const k in o) out[k + '2'] = o[k]; post(out); });</script>")


class Handler(p1.Handler):
    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/q1", "/q2"):
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            p9.TRACE.append("%.2f %s" % (time.monotonic(), self.path[:200]))
            self._send(measured(q["id"], q["s"], int(u.path[2])))
        elif u.path == "/j":
            p9.TRACE.append("%.2f %s" % (time.monotonic(), self.path[:200]))
            self._bytes("text/javascript", JS)
        else:
            super().do_GET()


def ours(label, core, url, run_id, folder):
    """One engine with the wrapper and core of one python; that process keeps the browser until this one says the page has answered."""
    flag = Path(folder, run_id)
    env = dict(os.environ, INVPW_BINARY_PATH=os.environ["FF_" + label], INVISIBLE_SEAL_FILE=os.environ["SEAL_%s_%s" % (label, core)],
               INVISIBLE_CORE_AUTOFIX="off", INVISIBLE_CORE_PIN="allow")
    child = subprocess.Popen([os.environ["PY_" + core], str(HERE / "child.py"), url, str(flag)], env=env)
    event = p9.EVENTS.setdefault(run_id, threading.Event())
    end = time.monotonic() + p9.ANSWER_S
    while not event.wait(0.2) and time.monotonic() < end:
        if child.poll() is not None:
            raise SystemExit("FAIL the launcher of %s ended with %s before the page answered" % (run_id, child.returncode))
    answered = event.is_set()
    if not answered:
        p9.lost(run_id)
    flag.write_text("done")
    try:
        child.wait(60)
    except subprocess.TimeoutExpired:
        mine = [psutil.Process(child.pid)]
        mine += mine[0].children(recursive=True)
        for proc in mine:
            try:
                proc.kill()
            except psutil.NoSuchProcess:
                pass
        child.wait(30)
        print("launcher of %s killed with its tree" % run_id, flush=True)
    return p9.RESULTS[run_id] if answered else None


def boot_url(run_id, size):
    return "http://localhost:%d/boot?id=%s&s=%s" % (p9.PORTS[0], run_id, size)


def core_of_old(folder):
    try:
        result = ours("OLD", "NEW", boot_url("first-old", "small"), "first-old", folder)
    except SystemExit as failure:
        print(failure)
        result = None
    core = "NEW" if result else "OLD"
    print("the engine of before runs with the %s wrapper and core" % ("candidate's" if core == "NEW" else "earlier"), flush=True)
    return core


def main(out_dir):
    out = Path(out_dir)
    p9.ANSWER_S = 60
    p9.Handler = Handler
    p9.serve()
    folder = tempfile.mkdtemp(prefix="p-three-")
    cores = {"old": core_of_old(folder), "new": "NEW"}
    rows = []
    rounds = int(os.environ.get("ROUNDS", "31"))
    for r in range(rounds):
        for size in SIZES:
            for arm in ARMS[r % len(ARMS):] + ARMS[:r % len(ARMS)]:
                run_id = "%s-%s-%d" % (arm, size, r)
                launch = p9.retail if arm == "retail" else (lambda url, rid, arm=arm: ours(arm.upper(), cores[arm], url, rid, folder))
                result = p9.answered(arm, launch, run_id, lambda rid: boot_url(rid, size))
                rows.append(dict(result, arm=arm, size=size, round=r))
        print("round %d done" % r, flush=True)
    shutil.rmtree(folder, ignore_errors=True)
    (out / "three.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    report(rows)
    print("launches with no answer:", {arm: p9.NO_ANSWER.get(arm, []) for arm in ARMS})


def report(rows):
    for size in SIZES:
        for step, process in STEPS:
            for key in KEYS[size]:
                name = "%s%d" % (key, step)
                by = {arm: {row["round"]: row[name] for row in rows if row["arm"] == arm and row["size"] == size and row["round"] > 0 and name in row} for arm in ARMS}
                if not all(by.values()):
                    continue
                mean = {arm: statistics.mean(by[arm].values()) for arm in ARMS}
                parts = []
                for a, b in (("new", "retail"), ("old", "retail"), ("new", "old")):
                    diffs = [by[a][r] - by[b][r] for r in by[a] if r in by[b]]
                    se = statistics.stdev(diffs) / len(diffs) ** 0.5 if len(diffs) > 1 else 0.0
                    share = 100.0 * statistics.mean(diffs) / mean[b] if mean[b] else 0.0
                    parts.append("%s-%s %+7.2f se %5.2f (%+6.1f%%)" % (a, b, statistics.mean(diffs), se, share))
                print("%-5s %-5s %-6s retail %7.2f old %7.2f new %7.2f | %s" % (size, process, key, mean["retail"], mean["old"], mean["new"], " | ".join(parts)))


if __name__ == "__main__":
    main(sys.argv[1])
