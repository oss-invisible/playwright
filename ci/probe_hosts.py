"""Probe (never merged): which names of the hosts file each browser uses, without a proxy."""
import re
import json, os, shutil, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765
NAMES = ["hostsprobe.test", "example.org", "example.com"]
HITS = []
HIT = threading.Condition()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        with HIT:
            HITS.append((self.headers.get("Host"), self.path))
            HIT.notify_all()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b"<title>local</title>served by the local server")

    def log_message(self, *a):
        pass


def hit(path, timeout):
    with HIT:
        return HIT.wait_for(lambda: any(p == path for _, p in HITS), timeout)


def retail(exe):
    for name in NAMES:
        profile = tempfile.mkdtemp()
        path = f"/retail-{name}"
        args = [exe, "--headless", "--no-remote", "--profile", profile, f"http://{name}:{PORT}{path}"]
        p = subprocess.Popen(args, start_new_session=os.name != "nt")
        try:
            print(f"retail {name}: local server reached = {hit(path, 90)}", flush=True)
        finally:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                os.killpg(p.pid, 9)
            p.wait()


def ours(label, **kw):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(**kw) as browser:
        for name in NAMES:
            path = f"/{label}-{name}"
            page = browser.new_page()
            try:
                r = page.goto(f"http://{name}:{PORT}{path}", timeout=60000)
                print(f"{label} {name}: status {r.status} address {r.server_addr()} title {page.title()!r}", flush=True)
            except Exception as e:
                print(f"{label} {name}: error {str(e).splitlines()[0]}", flush=True)
            print(f"{label} {name}: local server reached = {hit(path, 1)}", flush=True)
            page.close()


server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
for name in NAMES:
    print("getaddrinfo", name, sorted({a[4][0] for a in socket.getaddrinfo(name, PORT)}), flush=True)
exe = r"C:\Program Files\Mozilla Firefox\firefox.exe" if os.name == "nt" else shutil.which("firefox")
print(subprocess.run([exe, "--version"], capture_output=True, text=True).stdout or exe, flush=True)
retail(exe)
ours("ours")
ours("ours-trr-off", extra_prefs={"network.trr.mode": 5})
ours("ours-no-doh-uri", extra_prefs={"network.trr.uri": ""})

# HTTPS with nothing listening on 443: where does each browser connect for a name the hosts file maps?
MOZ = "timestamp,sync,nsSocketTransport:5,nsHostResolver:5,nsHttp:5"
VARIANTS = {"ours": {}, "ours-no-doh-uri": {"network.trr.uri": ""}, "ours-no-https-rr": {"network.dns.native_https_query": False}, "ours-no-h3": {"network.http.http3.enable": False}}
URLS = [f"https://{n}/" for n in NAMES]


def addresses(log_dir, label, name):
    seen = {}
    total = 0
    for f in sorted(os.listdir(log_dir)):
        with open(os.path.join(log_dir, f), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                total += 1
                low = line.lower()
                if any(k in low for k in ("trying address", "104.20.", "172.66.", "ip hint", "iphint", "httpssvc", "httpsrr", "https rr", "https record")) or (name in low and any(k in low for k in ("resolving host", "caching host", "completelookup", "connectioninfo", "dnsandsock", "dnsandconnect", "connection_refused", "804b000d", "errortype"))):
                    text = line.split(": ", 1)[-1].strip()[:200]
                    seen.setdefault(re.sub(r"[0-9a-fA-F]{8,}", "X", text), text)
    print(f"{label} log lines total {total}", flush=True)
    for line in list(seen.values())[:110]:
        print(f"{label} log: {line}", flush=True)


for name in ["example.com"]:
    url = f"https://{name}/"
    d = tempfile.mkdtemp()
    os.environ.update(MOZ_LOG=MOZ, MOZ_LOG_FILE=os.path.join(d, "moz"))
    shot = os.path.join(d, "shot.png")
    try:
        subprocess.run([exe, "--headless", "--no-remote", "--profile", tempfile.mkdtemp(), "--screenshot", shot, url], timeout=90, capture_output=True)
    except subprocess.TimeoutExpired:
        print("retail https timeout", url)
    print(f"retail {url}: screenshot bytes {os.path.getsize(shot) if os.path.exists(shot) else None}", flush=True)
    addresses(d, f"retail {url}", name)
    for label, prefs in {k: VARIANTS[k] for k in ("ours", "ours-no-https-rr")}.items():
        d = tempfile.mkdtemp()
        os.environ.update(MOZ_LOG=MOZ, MOZ_LOG_FILE=os.path.join(d, "moz"))
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(extra_prefs=prefs) as browser:
            page = browser.new_page()
            try:
                r = page.goto(url, timeout=60000)
                print(f"{label} {url}: status {r.status} address {r.server_addr()} title {page.title()!r}", flush=True)
            except Exception as e:
                print(f"{label} {url}: error {str(e).splitlines()[0]}", flush=True)
        addresses(d, f"{label} {url}", name)
