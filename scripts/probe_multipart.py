"""Probe, never merged: does a multipart/x-mixed-replace response load, as a document, in an iframe and in an <img>?

One server, three browsers that open the same pages: the published product (``ours``), stock Playwright's Firefox (``stock``)
and the retail build (``retail``, no automation at all). The page itself says what it saw (``sendBeacon``), so the three are
read the same way; the two Playwright arms also say what the client saw. Two kinds of server: it closes after the last part,
or the stream never ends.

    python scripts/probe_multipart.py ours|stock|retail
"""
import json
import os
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

PARTS = 3
GAP_S = 1.0
OBSERVE_S = 10.0
SCENARIOS = [(where, end) for where in ("main", "iframe", "img") for end in ("close", "open")]

LOG = []
STARTED = {}
STOP = threading.Event()


def note(scenario, event, value=""):
    LOG.append((round(time.monotonic() - STARTED.get(scenario, time.monotonic()), 2), scenario, event, str(value)))


def png(width):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

    row = b"\x00" + b"\x20\x80\xc0" * width
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row)) + chunk(b"IEND", b""))


def say_js(scenario):
    return ("const say = (ev, v) => navigator.sendBeacon('/report?s=%s&ev=' + ev + '&v=' + encodeURIComponent(v));" % scenario)


def part(kind, scenario, number):
    if kind == "img":
        return png(11 * number), b"image/png"
    html = ("<!doctype html><meta charset=utf-8><title>part %d</title><body>part %d<script>%s say('script', %d);"
            "addEventListener('load', () => say('load', %d));</script>") % (number, number, say_js(scenario), number, number)
    return html.encode(), b"text/html; charset=utf-8"


def host_page(where, scenario, end):
    head = "<!doctype html><meta charset=utf-8><title>host</title><body><script>%s addEventListener('load', () => say('docload', ''));</script>" % say_js(scenario)
    if where == "iframe":
        return head + ("<iframe src='/stream?kind=html&end=%s&s=%s' onload=\"say('iframeload', this.contentDocument && this.contentDocument.title)\"></iframe>" % (end, scenario))
    return head + ("<img id=i src='/stream?kind=img&end=%s&s=%s'><script>const i = document.getElementById('i');"
                   "i.addEventListener('load', () => say('imgload', i.naturalWidth));"
                   "i.addEventListener('error', () => say('imgerror', i.naturalWidth));"
                   "let last = -1; setInterval(() => { if (i.naturalWidth !== last) { last = i.naturalWidth; say('width', last); } }, 100);</script>") % (end, scenario)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def plain(self, body, ctype="text/html; charset=utf-8", status=200):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        scenario = query.get("s", "")
        try:
            if url.path == "/report":
                note(scenario, query["ev"], unquote(query.get("v", "")))
                self.plain(b"", "text/plain", 200)
            elif url.path == "/host":
                STARTED.setdefault(scenario, time.monotonic())
                where, end = scenario.split("-")
                self.plain(host_page(where, scenario, end).encode())
            elif url.path == "/stream":
                self.stream(scenario, query["kind"], query["end"])
            elif url.path == "/away":
                self.plain(b"<!doctype html><title>away</title>away")
            else:
                self.plain(b"", "text/plain", 404)
        except (BrokenPipeError, ConnectionError):
            note(scenario, "client_left")

    def stream(self, scenario, kind, end):
        STARTED.setdefault(scenario, time.monotonic())
        note(scenario, "stream_asked")
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        for number in range(1, PARTS + 1):
            body, ctype = part(kind, scenario, number)
            self.wfile.write(b"--frame\r\nContent-Type: %s\r\nContent-Length: %d\r\n\r\n%s\r\n" % (ctype, len(body), body))
            self.wfile.flush()
            note(scenario, "sent", number)
            if self.gone(GAP_S):
                return note(scenario, "client_left")
        if end == "close":
            self.wfile.write(b"--frame--\r\n")
            self.wfile.flush()
            return note(scenario, "server_closed")
        while not STOP.is_set():
            if self.gone(0.5):
                return note(scenario, "client_left")

    def gone(self, wait):
        """Wait ``wait`` seconds; True when the client closed the connection in that time."""
        until = time.monotonic() + wait
        while True:
            left = until - time.monotonic()
            if left <= 0:
                return False
            if select.select([self.connection], [], [], left)[0] and not self.connection.recv(4096):
                return True


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % server.server_address[1]


def start_url(base, where, end):
    scenario = "%s-%s" % (where, end)
    if where == "main":
        return "%s/stream?kind=html&end=%s&s=%s" % (base, end, scenario)
    return "%s/host?s=%s" % (base, scenario)


def drive(browser, base, where, end):
    """One scenario on a Playwright browser: what the client saw of it."""
    scenario = "%s-%s" % (where, end)
    seen = {}
    page = browser.new_page()
    for event in ("request", "response", "requestfinished", "requestfailed"):
        page.on(event, lambda r, event=event: "/report" in r.url or seen.__setitem__(event, seen.get(event, 0) + 1))
    for event in ("load", "domcontentloaded", "framenavigated"):
        page.on(event, lambda _, event=event: seen.__setitem__(event, seen.get(event, 0) + 1))
    began = time.monotonic()
    try:
        page.goto(start_url(base, where, end), timeout=8000)
        goto = "ok %.1fs" % (time.monotonic() - began)
    except Exception as error:
        goto = "%s: %s" % (type(error).__name__, str(error).splitlines()[0][:120])
    page.wait_for_timeout(max(0.0, OBSERVE_S - (time.monotonic() - began)) * 1000)
    try:
        title = page.wait_for_function("() => document.title || true", timeout=3000).json_value()
    except Exception as error:
        title = "unreadable: %s" % type(error).__name__
    client = {"goto": goto, "title": title, "events": dict(seen)}
    try:
        page.goto(base + "/away", timeout=8000)
        client["away"] = "ok"
    except Exception as error:
        client["away"] = "%s: %s" % (type(error).__name__, str(error).splitlines()[0][:120])
    began = time.monotonic()
    page.close()
    client["close_s"] = round(time.monotonic() - began, 1)
    return scenario, client


def retail(base, where, end):
    """One scenario on the retail build, which nobody drives: a new profile and the address on the command line."""
    scenario = "%s-%s" % (where, end)
    profile = tempfile.mkdtemp(prefix="retail-")
    prefs = {
        "browser.shell.checkDefaultBrowser": False, "browser.aboutwelcome.enabled": False, "browser.startup.page": 0,
        "startup.homepage_welcome_url": "", "startup.homepage_override_url": "",
        "browser.startup.homepage_override.mstone": "ignore", "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
        "toolkit.telemetry.reportingpolicy.firstRun": False, "app.update.auto": False,
    }
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as out:
        out.write("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()))
    windows = sys.platform == "win32"
    command = [os.environ["INVPW_RETAIL_FIREFOX"], "-no-remote", "-profile", profile] + (["-wait-for-browser"] if windows else []) + [start_url(base, where, end)]
    process = subprocess.Popen(command, start_new_session=not windows, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    until = time.monotonic() + 90
    while scenario not in STARTED and time.monotonic() < until:
        time.sleep(0.2)
    client = {"asked": scenario in STARTED, "alive_at_start": process.poll() is None}
    time.sleep(OBSERVE_S)
    if windows:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=30)
    time.sleep(2)
    shutil.rmtree(profile, ignore_errors=True)
    return scenario, client


def record(scenario, client):
    mine = [(t, event, value) for t, s, event, value in LOG if s == scenario]

    def values(name):
        return ",".join(value for _, event, value in mine if event == name)

    return {
        "scenario": scenario,
        "sent": values("sent"),
        "script": values("script"),
        "load": values("load"),
        "docload": sum(event == "docload" for _, event, _ in mine),
        "iframeload": values("iframeload"),
        "imgload": values("imgload"),
        "imgerror": values("imgerror"),
        "width": values("width"),
        "server_closed": sum(event == "server_closed" for _, event, _ in mine),
        "client_left": next((t for t, event, _ in mine if event == "client_left"), None),
        "client": client,
        "log": mine,
    }


def show(arm, row):
    where = "%s %s %s" % (sys.platform, arm, row["scenario"])
    print("RESULT %s | sent=%s script=%s load=%s docload=%s iframeload=%s imgload=%s imgerror=%s width=%s closed=%s left=%s"
          % (where, row["sent"], row["script"], row["load"], row["docload"], row["iframeload"], row["imgload"], row["imgerror"],
             row["width"], row["server_closed"], row["client_left"]), flush=True)
    print("CLIENT %s | %s" % (where, json.dumps(row["client"], sort_keys=True)), flush=True)


def main(arm):
    base = serve()
    rows = []
    if arm == "retail":
        for where, end in SCENARIOS:
            rows.append(record(*retail(base, where, end)))
            show(arm, rows[-1])
    else:
        if arm == "ours":
            from invisible_playwright import InvisiblePlaywright
            launch = InvisiblePlaywright(seed=1, headless=True)
        else:
            from playwright.sync_api import sync_playwright
            manager = sync_playwright()

            class Stock:
                def __enter__(self):
                    self.playwright = manager.__enter__()
                    self.browser = self.playwright.firefox.launch(headless=True)
                    return self.browser

                def __exit__(self, *exc):
                    self.browser.close()
                    return manager.__exit__(*exc)

            launch = Stock()
        with launch as browser:
            print("BROWSER %s %s %s" % (sys.platform, arm, browser.version), flush=True)
            for where, end in SCENARIOS:
                rows.append(record(*drive(browser, base, where, end)))
                show(arm, rows[-1])
            began = time.monotonic()
        print("CLOSE %s %s %.1fs" % (sys.platform, arm, time.monotonic() - began), flush=True)
    STOP.set()
    os.makedirs("out", exist_ok=True)
    with open(os.path.join("out", "multipart-%s-%s.json" % (arm, sys.platform)), "w", encoding="utf-8") as out:
        json.dump(rows, out, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
