"""Probe (branch only, never merged): what layout.frame_rate costs on a page load, in one window, with no profiler.

    python probe/arms/point1.py <directory>      with FF=<engine executable>, INVPW_RETAIL_FIREFOX, ROUNDS (31; the first is not counted)

Arms: retail, ours (the product: layout.frame_rate as the core declares it) and host (ours with layout.frame_rate -1, the vsync of the machine).
Each launch is a new browser. The boot page (localhost) goes to 127.0.0.1, another site, so the measured page takes a process of the spare pool; it reads
its own timings, its first contentful paint and 60 frame intervals, then goes to a second page of the same site, which reads the same, and posts all.
Nothing drives the browser while it measures. Two pages: a small one, and one with a stylesheet, a script, eight images and about 1500 elements.
"""
import json
import os
import statistics
import struct
import sys
import time
import threading
import zlib
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import point9 as p9

ARMS = ("retail", "ours", "host")
SIZES = ("small", "real")
METRICS = ("dcl1", "load1", "total1", "fcp1", "raf1", "rafp951", "dcl2", "load2", "total2", "fcp2", "raf2", "rafp952")


def png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\x00" + bytes(v for x in range(32) for v in (x * 8 % 256, y * 8 % 256, 128)) for y in range(32))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


PNG = png()
CSS = "".join(".c%d{margin:%dpx;padding:%dpx;color:#%06x;border-bottom:1px solid #ddd}" % (i, i % 7, i % 5, (i * 2654435761) % 0xFFFFFF) for i in range(400)).encode()
JS = (b"const b = document.getElementById('b'); const f = document.createDocumentFragment();"
      b"for (let i = 0; i < 1000; i++) { const d = document.createElement('div'); d.className = 'c' + (i % 400); d.textContent = 'row ' + i; f.appendChild(d); }"
      b"b.appendChild(f); b.offsetHeight;")

MEASURE = (
    "const measure = () => new Promise(done => addEventListener('load', () => setTimeout(() => {"
    " const n = performance.getEntriesByType('navigation')[0]; const paint = performance.getEntriesByName('first-contentful-paint')[0];"
    " const out = {dcl: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd, total: n.loadEventEnd - n.startTime,"
    " fcp: paint ? paint.startTime : -1}; const gaps = []; let last = 0;"
    " const tick = now => { if (last) gaps.push(now - last); last = now; if (gaps.length < 60) return requestAnimationFrame(tick);"
    " gaps.sort((a, b) => a - b); out.raf = gaps[30]; out.rafp95 = gaps[56]; done(out); }; requestAnimationFrame(tick); }, 300)));"
)


def content(size):
    if size == "small":
        return p9.DEFAULT_TEXT
    rows = "".join('<p class="c%d">paragraph %d of the page, <b>with</b> <i>some</i> words to lay out</p>' % (i % 400, i) for i in range(200))
    images = "".join('<img src="/i?%d" width=32 height=32>' % i for i in range(8))
    return '<link rel=stylesheet href="/c">' + images + rows + '<div id=b></div><script src="/j"></script>'


def measured(run_id, size, step):
    head = "<!doctype html><meta charset=utf-8><body>" + content(size) + "<script>const ID = %s;" % json.dumps(run_id) + p9.POST + MEASURE
    if step == 1:
        then = "location.href = '/q2?id=%s&s=%s'" % (run_id, size)
        return head + "measure().then(o => { sessionStorage.first = JSON.stringify(o); %s; });</script>" % then
    return head + ("measure().then(o => { const a = JSON.parse(sessionStorage.first); const out = {};"
                   " for (const k in a) out[k + '1'] = a[k]; for (const k in o) out[k + '2'] = o[k]; post(out); });</script>")


class Handler(p9.Handler):
    def _bytes(self, kind, data):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p9.TRACE.append("%.2f %s" % (time.monotonic(), self.path[:200]))
        if u.path == "/boot":
            self._send(p9.boot(q["id"], "http://127.0.0.1:%d/q1?id=%s&s=%s" % (p9.PORTS[0], q["id"], q["s"])))
        elif u.path in ("/q1", "/q2"):
            self._send(measured(q["id"], q["s"], int(u.path[2])))
        elif u.path == "/c":
            self._bytes("text/css", CSS)
        elif u.path == "/j":
            self._bytes("text/javascript", JS)
        elif u.path == "/i":
            self._bytes("image/png", PNG)
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()


def ours(url, run_id, extra):
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=4282, binary_path=os.environ["FF"], headless=False, **({"extra_prefs": extra} if extra else {})) as browser:
        tab = browser.new_page()
        tab.goto(url)
        event = p9.EVENTS.setdefault(run_id, threading.Event())
        end = time.monotonic() + p9.ANSWER_S
        while not event.is_set():
            if time.monotonic() > end:
                p9.lost(run_id)
                return None
            tab.wait_for_timeout(500)
        return p9.RESULTS[run_id]


def launch(arm, url, run_id):
    if arm == "retail":
        return p9.retail(url, run_id)
    return ours(url, run_id, {"layout.frame_rate": -1} if arm == "host" else None)


def main(out_dir):
    out = Path(out_dir)
    p9.Handler = Handler
    p9.serve()
    rows = []
    rounds = int(os.environ.get("ROUNDS", "31"))
    for r in range(rounds):
        for size in SIZES:
            order = ARMS[r % len(ARMS):] + ARMS[:r % len(ARMS)]
            for arm in order:
                run_id = "%s-%s-%d" % (arm, size, r)
                result = p9.answered(arm, lambda url, rid: launch(arm, url, rid), run_id,
                                     lambda rid: "http://localhost:%d/boot?id=%s&s=%s" % (p9.PORTS[0], rid, size))
                rows.append(dict(result, arm=arm, size=size, round=r))
        print("round %d done" % r, flush=True)
    (out / "point1.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    for size in SIZES:
        for key in METRICS:
            stat = {}
            for arm in ARMS:
                by_round = {row["round"]: row[key] for row in rows if row["arm"] == arm and row["size"] == size and row["round"] > 0}
                stat[arm] = by_round
            means = {arm: statistics.mean(stat[arm].values()) for arm in ARMS}
            diffs = [stat["ours"][r] - stat["host"][r] for r in stat["ours"] if r in stat["host"]]
            se = statistics.stdev(diffs) / len(diffs) ** 0.5
            print("%-5s %-7s retail %7.2f ours %7.2f host %7.2f | ours-host %+6.2f se %4.2f (%+5.1f%% of host) med %+6.2f | ours-retail %+6.2f host-retail %+6.2f"
                  % (size, key, means["retail"], means["ours"], means["host"], means["ours"] - means["host"], se,
                     100.0 * (means["ours"] - means["host"]) / means["host"], statistics.median(diffs), means["ours"] - means["retail"], means["host"] - means["retail"]))
    print("launches with no answer:", {arm: p9.NO_ANSWER.get(arm, []) for arm in ARMS})


if __name__ == "__main__":
    main(sys.argv[1])
