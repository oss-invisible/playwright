"""TEMPORARY hunt, never merged: (probe of this branch: stock, stock with the prefs of the core, ours) how often a closed tab loses the `navigator.sendBeacon` of its `pagehide`, and how often the keepalive fetch sent right after it.

    python scripts/hunt_closed_tab_beacon.py run <our firefox> <out dir>     one job: 3 worker processes, then <out>/job.json
    python scripts/hunt_closed_tab_beacon.py report <dir of job jsons> <out> the sum of the jobs, as a table

Legs, in blocks of 40 trials, a new browser per block: `stock` (the Firefox of the Playwright client), `ours` and `ours-trace`
(the published engine, `ours-trace` with INVISIBLE_JUGGLER_TRACE_DIR set), each with a routed context (as the journey) and without.
A loss is a request the site never received by the end of the worker: no wait decides it.
"""
import datetime
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

WORKERS = 3
BLOCK = 40
SECONDS = 720
SCHEDULE = [("stock", True), ("stock-prefs", True), ("ours", True), ("stock-lna", True),
            ("stock", False), ("stock-prefs", False), ("ours", False), ("stock-lna", False)]

ARRIVED = {}  # (id, n) -> perf_counter of the arrival
PORTS = {}


SERVED = []


def page_a():
    return "<!doctype html><title>a</title><a id=partner target=_blank href='about:blank'>Partner site</a>"


def page_o(ident):
    a = "http://127.0.0.1:%d" % PORTS["a"]
    return """<!doctype html><title>o</title><p id=marker>Partner</p><script>
const A = '%s', id = '%s', noop = () => {};
let open = 9;
window.__seen = [];
const done = (e) => { window.__seen.push(e && e.type ? e.type : String(e && e.status)); if (--open === 0) window.__done = true; };
for (let i = 0; i < 6; i++) fetch(A + '/r?k=' + i + '&i=' + id, {mode: 'no-cors'}).then(done, done);
for (let i = 0; i < 3; i++) {
  const f = document.createElement('iframe');
  f.onload = done;
  f.src = A + '/frame?n=' + i + '&i=' + id;
  document.documentElement.appendChild(f);
}
addEventListener('pagehide', () => {
  navigator.sendBeacon(A + '/bye?i=' + id + '&n=1', 'bye');
  fetch(A + '/bye?i=' + id + '&n=2', {method: 'POST', keepalive: true, mode: 'no-cors', body: 'x'}).catch(noop);
});
</script>""" % (a, ident)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", ctype="text/plain"):
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        ident = parse_qs(url.query).get("i", [""])[0]
        if url.path == "/":
            self.reply(200, page_a().encode(), "text/html")
        elif url.path == "/o":
            self.reply(200, page_o(ident).encode(), "text/html")
        elif url.path == "/frame":
            self.reply(200, b"<!doctype html><p>frame</p><script>fetch('/r?k=f').catch(() => {})</script>", "text/html")
        elif url.path == "/r":
            SERVED.append((ident, parse_qs(url.query).get("k", [""])[0]))
            self.reply(200, b"ok")
        else:
            self.reply(404)

    def do_POST(self):
        now = time.perf_counter()
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if url.path == "/bye":
            ARRIVED.setdefault((query["i"][0], int(query["n"][0])), now)
        self.reply(204)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

    def handle_error(self, request, client_address):
        pass


class Server6(Server):
    address_family = socket.AF_INET6


def serve(cls, host, port):
    server = cls((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def start_site():
    PORTS["a"] = serve(Server, "127.0.0.1", 0)
    PORTS["o"] = serve(Server, "127.0.0.1", 0)
    try:
        serve(Server6, "::1", PORTS["o"])  # `localhost` may resolve to ::1 first
    except OSError as exc:
        print("no ::1 listener:", exc, flush=True)


def wait_arrival(page, key, seconds):
    """Waits through the client (never a Python sleep): the route handlers of the context run only while a call of the client does."""
    limit = time.perf_counter() + seconds
    while key not in ARRIVED and time.perf_counter() < limit:
        page.wait_for_timeout(5)


def one_trial(context, page, ident):
    page.evaluate("u => { document.getElementById('partner').href = u }", "http://localhost:%d/o?i=%s" % (PORTS["o"], ident))
    with context.expect_page() as info:
        page.click("#partner")
    tab = info.value
    tab.wait_for_load_state("load")
    try:
        tab.wait_for_function("window.__done === true")
    except Exception:
        print("STUCK", ident, "served", sorted(k for i, k in SERVED if i == ident), tab.evaluate("() => [document.readyState, window.__seen, performance.getEntriesByType('resource').map(e => e.name.split('/').pop() + ':' + Math.round(e.duration))]"), flush=True)
        raise
    closed = time.time()
    tab.close()
    wait_arrival(page, (ident, 2), 30)
    wait_arrival(page, (ident, 1), 3)
    return closed


STAMP = re.compile(rb"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC")
WANTED = re.compile(rb"HttpChannelParent|HttpBackgroundChannel|HttpChannelChild|TryInvokeAsyncOpen|CleanupBackgroundChannel|ActorDestroy|WaitForBgParent|/bye\?")


def keep_log_lines(folder, trials, out):
    """Of the engine log of a block, keeps the useful lines 2 s around the close of each trial in `trials`, one file per trial."""
    kept = {t["id"]: [] for t in trials}
    for path in sorted(glob.glob(os.path.join(folder, "*"))):
        name = os.path.basename(path)
        current = None
        with open(path, "rb") as handle:
            for line in handle:
                found = STAMP.match(line)
                if found:
                    current = datetime.datetime.strptime(found.group(1).decode(), "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=datetime.timezone.utc).timestamp()
                if current is None or not WANTED.search(line):
                    continue
                for t in trials:
                    if t["closed"] - 0.5 <= current <= t["closed"] + 1.5:
                        kept[t["id"]].append((current, name, line.decode("utf-8", "replace").rstrip()[:400]))
    for t in trials:
        with open(os.path.join(out, "log-%s-%s.txt" % (t["verdict"], t["id"])), "w", encoding="utf-8") as handle:
            handle.write("%s\n" % json.dumps(t))
            for _, name, text in sorted(kept[t["id"]])[:1500]:
                handle.write("%s| %s\n" % (name, text))


def run_block(pw, binary, leg, routed, block, worker, out, deadline, trials, errors):
    saved = dict(os.environ)
    raw = os.path.join(out, "raw-w%d-b%d" % (worker, block))
    mozlog = os.environ.get("HUNT_MOZLOG") == "1"
    server = browser = None
    mine = []
    try:
        if mozlog:
            os.makedirs(raw, exist_ok=True)
            os.environ["MOZ_LOG"] = "timestamp,nsHttp:4"
            os.environ["MOZ_LOG_FILE"] = os.path.join(raw, "engine%PID")
        if leg == "ours-trace":
            os.environ["INVISIBLE_JUGGLER_TRACE_DIR"] = os.path.join(out, "trace-w%d-b%d" % (worker, block))
            os.makedirs(os.environ["INVISIBLE_JUGGLER_TRACE_DIR"], exist_ok=True)
        if leg == "stock":
            browser = pw.firefox.launch(env=dict(os.environ))
        elif leg in ("stock-prefs", "stock-lna"):
            from invisible_core.config import get_default_stealth_prefs
            prefs = get_default_stealth_prefs(seed=1, locale="en-US", timezone="Europe/Rome", invisible_libraries=False)
            if leg == "stock-lna":
                prefs = dict(prefs, **{"network.lna.enabled": True, "network.lna.blocking": True})
            browser = pw.firefox.launch(env=dict(os.environ), firefox_user_prefs=prefs)
        else:
            from invisible_playwright._juggler.remote import launch_server
            server = launch_server(headless=True, binary_path=binary, locale="en-US", timezone="Europe/Rome")
            browser = pw.firefox.connect(server.ws_endpoint)
        context = browser.new_context()
        context.set_default_timeout(30000)
        if routed:
            context.route("**/*", lambda route: route.continue_())
        page = context.new_page()
        page.goto("http://127.0.0.1:%d/" % PORTS["a"])
        for k in range(BLOCK):
            if time.perf_counter() > deadline:
                break
            ident = "%s-%s-w%d-b%d-%d" % (os.environ.get("HUNT_JOB", "local"), leg, worker, block, k)
            closed = one_trial(context, page, ident)
            mine.append({"id": ident, "leg": leg, "routed": routed, "mozlog": mozlog, "closed": closed})
        page.wait_for_timeout(2000)
    except Exception:
        errors.append("%s block %d: %s" % (leg, block, traceback.format_exc()[-600:]))
        print(errors[-1], flush=True)
    finally:
        for closing in (browser, server):
            try:
                if closing is not None:
                    closing.close()
            except Exception as exc:
                print("close:", exc, flush=True)
        os.environ.clear()
        os.environ.update(saved)
    trials.extend(mine)
    if leg == "ours-trace":
        shutil.rmtree(os.path.join(out, "trace-w%d-b%d" % (worker, block)), ignore_errors=True)
    if mozlog:
        lost = [dict(t, verdict="lost") for t in mine if (t["id"], 1) not in ARRIVED or (t["id"], 2) not in ARRIVED]
        good = [dict(t, verdict="ok") for t in mine if (t["id"], 1) in ARRIVED and (t["id"], 2) in ARRIVED]
        if lost:
            keep_log_lines(raw, lost[:10] + good[:2], out)
        shutil.rmtree(raw, ignore_errors=True)


def worker_main(binary, out, worker):
    from playwright.sync_api import sync_playwright

    start_site()
    trials, errors = [], []
    deadline = time.perf_counter() + SECONDS
    block = 0
    with sync_playwright() as pw:
        while time.perf_counter() < deadline and len(errors) < 12:
            # each worker starts at another place of the schedule, so the legs overlap on the machine
            leg, routed = SCHEDULE[(block + worker * 3) % len(SCHEDULE)]
            run_block(pw, binary, leg, routed, block, worker, out, deadline, trials, errors)
            done = [t for t in trials if (t["id"], 1) not in ARRIVED]
            print("w%d block %d %s routed=%s: %d trials so far, %d without n=1" % (worker, block, leg, routed, len(trials), len(done)), flush=True)
            block += 1
    time.sleep(10)
    for t in trials:
        one, two = ARRIVED.get((t["id"], 1)), ARRIVED.get((t["id"], 2))
        t["lost1"], t["lost2"] = one is None, two is None
        t["delay_ms"] = None if one is None or two is None else round((one - two) * 1000, 3)
    with open(os.path.join(out, "worker-%d.json" % worker), "w", encoding="utf-8") as handle:
        json.dump({"trials": trials, "errors": errors}, handle)


def run_main(binary, out):
    os.makedirs(out, exist_ok=True)
    procs = [subprocess.Popen([sys.executable, "-u", __file__, "worker", binary, out, str(w)]) for w in range(WORKERS)]
    codes = [p.wait(timeout=SECONDS + 420) for p in procs]
    trials, errors = [], []
    for w in range(WORKERS):
        path = os.path.join(out, "worker-%d.json" % w)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            trials += data["trials"]
            errors += data["errors"]
            os.remove(path)
    job = {"system": os.environ.get("RUNNER_OS", sys.platform), "job": os.environ.get("HUNT_JOB", "local"), "codes": codes,
           "errors": errors, "trials": trials}
    with open(os.path.join(out, "job.json"), "w", encoding="utf-8") as handle:
        json.dump(job, handle)
    print(table([job]))
    if any(codes) or not trials:
        sys.exit(1)


def table(jobs):
    def rows(title, key):
        groups = {}
        for job in jobs:
            for t in job["trials"]:
                groups.setdefault((job["system"],) + key(t), []).append(t)
        lines = ["", "### " + title, "", "| group | trials | n=1 lost | n=2 lost | n=1 after n=2 ms: median | p95 | max |", "|---|---|---|---|---|---|---|"]
        for name in sorted(groups):
            ts = groups[name]
            d = sorted(t["delay_ms"] for t in ts if t["delay_ms"] is not None)
            q = lambda f, d=d: d[min(len(d) - 1, int(f * len(d)))] if d else "-"
            lines.append("| %s | %d | %d | %d | %s | %s | %s |" % (" ".join(map(str, name)), len(ts), sum(t["lost1"] for t in ts),
                                                                sum(t["lost2"] for t in ts), q(0.5), q(0.95), d[-1] if d else "-"))
        return lines

    lines = rows("system x leg", lambda t: (t["leg"],))
    lines += rows("by route", lambda t: (t["leg"], "routed" if t["routed"] else "plain"))
    lines += rows("by engine log", lambda t: (t["leg"], "mozlog" if t["mozlog"] else "nolog"))
    lines += ["", "jobs: %d, block errors: %d" % (len(jobs), sum(len(j["errors"]) for j in jobs))]
    return "\n".join(lines)


def report_main(folder, out):
    jobs = []
    for path in glob.glob(os.path.join(folder, "**", "job.json"), recursive=True):
        with open(path, encoding="utf-8") as handle:
            jobs.append(json.load(handle))
    os.makedirs(out, exist_ok=True)
    text = table(jobs)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(text + "\n")
    with open(os.path.join(out, "table.md"), "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    lost = [dict(t, system=j["system"]) for j in jobs for t in j["trials"] if t["lost1"] or t["lost2"]]
    with open(os.path.join(out, "lost.json"), "w", encoding="utf-8") as handle:
        json.dump({"lost": lost, "errors": [e for j in jobs for e in j["errors"]]}, handle, indent=1)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "run":
        run_main(sys.argv[2], sys.argv[3])
    elif mode == "worker":
        worker_main(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    else:
        report_main(sys.argv[2], sys.argv[3])
