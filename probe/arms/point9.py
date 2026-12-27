"""Probe (branch only, never merged): what the first layout and the first use of N families cost in a new content process, retail against ours, no profiler.

    python probe/arms/point9.py <directory>      with FF=<engine executable>, INVPW_RETAIL_FIREFOX, ROUNDS (31; the first is not counted)

Each launch is a new browser. The first page (localhost) goes to 127.0.0.1 (another site, so a process of the spare pool), which lays out a default text,
measures that first layout, then adds N families it has not used and measures their layout, then adds a frame of a third site (another process) that
measures its own first layout. The page posts its numbers to the server, so both browsers are timed the same way and nothing drives them.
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import psutil

WINDOWS = sys.platform == "win32"
DEFAULTS = {"times new roman", "arial", "consolas", "courier new", "segoe ui", "dejavu sans", "dejavu serif", "dejavu sans mono"}
ANSWER_S = 90
ATTEMPTS = 3
NO_ANSWER = {}
RESULTS, EVENTS, FAMILIES = {}, {}, {"candidates": [], "items": {}}
TRACE = []
BOOT_MS = 3000

DEFAULT_TEXT = ('<p style="font-family:serif">serif text <b>bold</b></p><p style="font-family:sans-serif">sans text <b>bold</b></p>'
                '<p style="font-family:monospace">mono text</p><p style="font-family:system-ui">ui text</p>')
# The attribution of Linux: the same measure with no text at all, and with one letter. What the difference keeps without text is not fonts.
TEXTS = {"all": DEFAULT_TEXT, "one": '<p style="font-family:serif">a</p>', "none": '<div style="width:10px;height:10px"></div>' * 6}
VARIANTS = ["all"] if WINDOWS else ["all", "one", "none"]
FIRST = ("<script>let a = performance.now(); document.body.offsetHeight; let b = performance.now();"
         "const first = b - a; const nav = () => { const n = performance.getEntriesByType('navigation')[0];"
         " return n.domContentLoadedEventEnd - n.responseEnd; };</script>")
POST = "const post = o => fetch('/r?id=' + ID, {method: 'POST', body: JSON.stringify(o)});"


def stages(run_id):
    """A script that says to the server how far the page got: in every round, the same requests from both browsers."""
    return ("<script>const stage = s => { fetch('/s?id=%s&s=' + encodeURIComponent(s)); };"
            " onerror = (m, u, l, c) => stage('error ' + m + ' @' + l + ':' + c); stage('parsed');</script>"
            % run_id)


def page(run_id, count, ports, text):
    items = FAMILIES["items"].get(count, [])
    return (
        "<!doctype html><meta charset=utf-8><body>" + stages(run_id) + TEXTS[text] + FIRST
        + "<div id=c></div><div id=w></div><script>const ID = %s, ITEMS = %s;" % (json.dumps(run_id), json.dumps(items)) + POST
        + "const block = el => { const a = performance.now(); el.innerHTML = ITEMS.map(([f, w, s]) =>"
          " `<span style=\"font-family:'${f}';font-weight:${w};font-style:${s}\">abcdefg ABC 0123</span><br>`).join(''); el.offsetHeight;"
          " return performance.now() - a; };"
          "addEventListener('load', () => stage('onload'));"
          "addEventListener('load', () => setTimeout(() => { stage('load'); const out = {first, dcl: nav()};"
          " out.fam = block(c); stage('fam'); out.famWarm = block(w); stage('famWarm'); c.innerHTML = ''; w.innerHTML = '';"
          " const t = performance.now(); const f = document.createElement('iframe');"
          " addEventListener('message', e => { out.frameFirst = e.data.first; out.frameDcl = e.data.dcl; });"
          " f.onload = () => { stage('frame'); out.frameLoad = performance.now() - t; setTimeout(() => post(out), 200); };"
          " f.src = 'http://127.0.0.2:%d/f?t=%s&id=' + ID; document.body.appendChild(f); }, 1500));</script>" % (ports[1], text)
    )


def frame(text):
    return ("<!doctype html><meta charset=utf-8><body>" + TEXTS[text] + FIRST
            + "<script>addEventListener('load', () => parent.postMessage({first, dcl: nav()}, '*'));</script>")


def boot(run_id, target):
    return "<!doctype html><meta charset=utf-8><body>boot<script>setTimeout(() => location.replace(%s), %d);</script>" % (json.dumps(target), BOOT_MS)


def detect(run_id):
    return ("<!doctype html><meta charset=utf-8><body><script>const ID = %s, C = %s;" % (json.dumps(run_id), json.dumps(FAMILIES["candidates"])) + POST
            + "const x = document.createElement('canvas').getContext('2d'); const T = 'mmmmmmmmmmlli WWWW 0123 Ag';"
              "const width = f => { x.font = '72px ' + f; return x.measureText(T).width; };"
              "addEventListener('load', () => setTimeout(() => post(C.filter(n => ['monospace', 'serif'].some(g => width(`'${n}', ${g}`) !== width(g)))), 1000));</script>")


class Handler(BaseHTTPRequestHandler):
    def _send(self, body):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        TRACE.append("%.2f %s %s" % (time.monotonic(), self.server.server_address[0], self.path[:200]))
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        ports = PORTS
        if u.path == "/boot":
            kind = q["kind"]
            target = "http://127.0.0.1:%d/%s?id=%s&n=%s&t=%s" % (ports[0], kind, q["id"], q.get("n", "0"), q.get("t", "all"))
            self._send(boot(q["id"], target))
        elif u.path == "/p":
            self._send(page(q["id"], int(q.get("n", 0)), ports, q.get("t", "all")))
        elif u.path == "/d":
            self._send(detect(q["id"]))
        elif u.path == "/s":
            self._send("ok")
        elif u.path == "/f":
            self._send(frame(q.get("t", "all")))
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def do_POST(self):
        u = urlparse(self.path)
        run_id = parse_qs(u.query)["id"][0]
        RESULTS[run_id] = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode())
        EVENTS.setdefault(run_id, threading.Event()).set()
        self._send("ok")

    def log_message(self, *args):
        pass


PORTS = []


def serve():
    for host in ("127.0.0.1", "127.0.0.2"):
        server = ThreadingHTTPServer((host, 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        PORTS.append(server.server_address[1])


def lost(run_id):
    print("requests seen last (of %d):" % len(TRACE))
    print("\n".join(TRACE[-25:]))
    print("processes:", [(p.info["pid"], p.info["name"]) for p in psutil.process_iter(["pid", "name"]) if "firefox" in (p.info["name"] or "").lower()])


def wait(run_id):
    event = EVENTS.setdefault(run_id, threading.Event())
    if not event.wait(ANSWER_S):
        lost(run_id)
        return None
    return RESULTS[run_id]


def answered(name, launch, run_id, url_for):
    """One launch, again on a new browser and profile if the page never answers; every lost launch is kept and printed at the end."""
    for attempt in range(ATTEMPTS):
        rid = run_id if not attempt else "%s-again%d" % (run_id, attempt)
        result = launch(url_for(rid), rid)
        if result is not None:
            return result
        NO_ANSWER.setdefault(name, []).append(rid)
        print("NO ANSWER of %s in %d s (lost %s so far: %d)" % (rid, ANSWER_S, name, len(NO_ANSWER[name])), flush=True)
    raise SystemExit("FAIL blocked: %s never answered in %d launches" % (run_id, ATTEMPTS))


def kill_profile(folder):
    """End the processes this probe started on a profile of its own (matched by the exact path of that profile)."""
    mine = []
    for proc in psutil.process_iter(["cmdline"]):
        if any(folder in part for part in (proc.info["cmdline"] or [])):
            mine.append(proc)
            mine.extend(proc.children(recursive=True))
    for proc in mine:
        try:
            proc.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(mine, timeout=15)


def retail(url, run_id):
    folder = tempfile.mkdtemp(prefix="p9-retail-")
    prefs = {"browser.shell.checkDefaultBrowser": False, "browser.aboutwelcome.enabled": False, "datareporting.policy.dataSubmissionEnabled": False,
             "toolkit.telemetry.reportingpolicy.firstRun": False, "browser.startup.homepage_override.mstone": "ignore", "app.update.disabledForTesting": True,
             # the rest of tests/_retail_reference.py PROFILE_PREFS: without the bypass of the data notice retail 162 on Windows shows it first and never loads the page
             "datareporting.policy.dataSubmissionPolicyBypassNotification": True, "browser.startup.page": 0, "browser.startup.homepage": "about:blank",
             "startup.homepage_welcome_url": "", "startup.homepage_override_url": "", "browser.tabs.warnOnClose": False}
    Path(folder, "user.js").write_text("".join('user_pref("%s", %s);\n' % (k, json.dumps(v)) for k, v in prefs.items()), encoding="utf-8")
    subprocess.Popen([os.environ["INVPW_RETAIL_FIREFOX"], "-no-remote", "-profile", folder, "-url", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        return wait(run_id)
    finally:
        kill_profile(folder)
        shutil.rmtree(folder, ignore_errors=True)


def ours(url, run_id):
    from invisible_playwright import InvisiblePlaywright
    with InvisiblePlaywright(seed=4282, binary_path=os.environ["FF"], headless=False) as browser:
        tab = browser.new_page()
        tab.goto(url)
        event = EVENTS.setdefault(run_id, threading.Event())
        end = time.monotonic() + ANSWER_S
        while not event.is_set():
            if time.monotonic() > end:
                lost(run_id)
                return None
            tab.wait_for_timeout(100)
        return RESULTS[run_id]


BROWSERS = {"retail": retail, "ours": ours}


def url_of(kind, run_id, n=0, text="all"):
    return "http://localhost:%d/boot?kind=%s&id=%s&n=%d&t=%s" % (PORTS[0], kind, run_id, n, text)


def candidates():
    if WINDOWS:
        cmd = ["powershell", "-NoProfile", "-Command",
               "Add-Type -AssemblyName System.Drawing; (New-Object System.Drawing.Text.InstalledFontCollection).Families | ForEach-Object { $_.Name }"]
        names = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.splitlines()
    else:
        out = subprocess.run(["fc-list", ":", "family"], check=True, capture_output=True, text=True).stdout
        names = [line.split(",")[0] for line in out.splitlines()]
    return sorted({n.strip() for n in names if n.strip() and "'" not in n and n.strip().lower() not in DEFAULTS})


def items_of(families, count):
    faces = [(f, w, s) for w, s in ((400, "normal"), (700, "normal"), (400, "italic"), (700, "italic")) for f in families]
    return faces[:count]


def main(out_dir):
    out = Path(out_dir)
    serve()
    FAMILIES["candidates"] = candidates()
    seen = {name: set(answered(name, BROWSERS[name], "det-" + name, lambda rid: url_of("d", rid))) for name in BROWSERS}
    both = sorted(seen["retail"] & seen["ours"])
    print("candidates %d, retail sees %d, ours sees %d, both %d" % (len(FAMILIES["candidates"]), len(seen["retail"]), len(seen["ours"]), len(both)))
    print("both: %s" % ", ".join(both))
    (out / "families.json").write_text(json.dumps({"retail": sorted(seen["retail"]), "ours": sorted(seen["ours"]), "both": both}), encoding="utf-8")
    counts = [20, 100] if len(both) >= 5 else [0]
    for n in counts:
        FAMILIES["items"][n] = items_of(both, n)
        print("N=%d: %d items, %d families" % (n, len(FAMILIES["items"][n]), len({i[0] for i in FAMILIES["items"][n]})))
    rows = []
    rounds = int(os.environ.get("ROUNDS", "31"))
    for r in range(rounds):
        for n, t in [(n, t) for n in counts for t in VARIANTS]:
            for name in (("retail", "ours") if r % 2 == 0 else ("ours", "retail")):
                run_id = "%s-%d-%s-%d" % (name, n, t, r)
                result = answered(name, BROWSERS[name], run_id, lambda rid: url_of("p", rid, n, t))
                rows.append(dict(result, browser=name, n=n, t=t, round=r))
        print("round %d done" % r, flush=True)
    (out / "point9.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    keys = ("first", "dcl", "fam", "famWarm", "frameFirst", "frameDcl", "frameLoad")
    for n, t in [(n, t) for n in counts for t in VARIANTS]:
        for key in keys:
            means = {}
            for name in BROWSERS:
                values = [row[key] for row in rows if row["browser"] == name and row["n"] == n and row["t"] == t and row["round"] > 0 and key in row]
                means[name] = (statistics.mean(values), statistics.median(values), statistics.pstdev(values) / max(1, len(values) - 1) ** 0.5, len(values))
            a, b = means["retail"], means["ours"]
            print("N=%-3d text=%-4s %-10s retail mean %7.2f med %7.2f se %5.2f | ours mean %7.2f med %7.2f se %5.2f | ours-retail %+7.2f (n %d/%d)"
                  % (n, t, key, a[0], a[1], a[2], b[0], b[1], b[2], b[0] - a[0], a[3], b[3]))
    print("launches with no answer:", {name: NO_ANSWER.get(name, []) for name in BROWSERS})


if __name__ == "__main__":
    main(sys.argv[1])
