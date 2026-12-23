"""Probe (never merged): HTTPS with names the hosts file maps to 127.0.0.1 and nothing on 443.

The oracle is the address each browser opens a socket to, from its own MOZ_LOG."""
import os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request

NAMES = ["example.com", "example.org", "github.com", "hostsprobe.test"]
MOZ = "timestamp,sync,nsHostResolver:4,nsSocketTransport:5"


def download_159():
    work = tempfile.mkdtemp()
    base = "https://archive.mozilla.org/pub/firefox/releases/159.0"
    if os.name == "nt":
        setup = os.path.join(work, "setup.exe")
        urllib.request.urlretrieve(base + "/win64/en-US/Firefox%20Setup%20159.0.exe", setup)
        dest = os.path.join(work, "ff")
        subprocess.run([setup, "/S", "/InstallDirectoryPath=" + dest, "/MaintenanceService=false"], check=True, timeout=300)
        return os.path.join(dest, "firefox.exe")
    tar = os.path.join(work, "ff.tar.xz")
    urllib.request.urlretrieve(base + "/linux-x86_64/en-US/firefox-159.0.tar.xz", tar)
    subprocess.run(["tar", "xf", tar, "-C", work], check=True)
    return os.path.join(work, "firefox", "firefox")


def kill(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        os.killpg(p.pid, 9)
    p.wait()


def report(log_dir, label, name):
    addresses, lines, total = {}, {}, 0
    for f in sorted(os.listdir(log_dir)):
        if not f.startswith("moz"):
            continue
        with open(os.path.join(log_dir, f), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                total += 1
                m = re.search(r"trying address: (\S+)", line)
                if m:
                    addresses[m.group(1)] = addresses.get(m.group(1), 0) + 1
                if "[" + name + "]" in line or "host:" + name in line or "CompleteLookup: " + name in line:
                    text = line.split(": ", 1)[-1].strip()[:170]
                    lines.setdefault(re.sub(r"[0-9a-fA-F]{8,}", "X", text), text)
    print(f"{label} {name}: log lines {total}, addresses tried {addresses}", flush=True)
    for line in list(lines.values())[:14]:
        print(f"{label} {name} log: {line}", flush=True)


def log_env():
    d = tempfile.mkdtemp()
    return d, dict(os.environ, MOZ_LOG=MOZ, MOZ_LOG_FILE=os.path.join(d, "moz"))


def retail(exe, label):
    print(label, subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.strip(), flush=True)
    for name in NAMES:
        d, env = log_env()
        p = subprocess.Popen([exe, "--headless", "--no-remote", "--profile", tempfile.mkdtemp(), f"https://{name}/"],
                             env=env, start_new_session=os.name != "nt")
        time.sleep(45)
        kill(p)
        report(d, label, name)


def ours():
    from invisible_playwright import InvisiblePlaywright

    for name in NAMES:
        d, env = log_env()
        os.environ.update(MOZ_LOG=env["MOZ_LOG"], MOZ_LOG_FILE=env["MOZ_LOG_FILE"])
        with InvisiblePlaywright() as browser:
            page = browser.new_page()
            try:
                r = page.goto(f"https://{name}/", timeout=60000)
                print(f"ours {name}: status {r.status} address {r.server_addr()}", flush=True)
            except Exception as e:
                print(f"ours {name}: error {str(e).splitlines()[0]}", flush=True)
        report(d, "ours", name)


for name in NAMES:
    print("getaddrinfo", name, sorted({a[4][0] for a in socket.getaddrinfo(name, 443)}), flush=True)
retail(download_159(), "retail159")
retail(r"C:\Program Files\Mozilla Firefox\firefox.exe" if os.name == "nt" else shutil.which("firefox"), "retail-runner")
ours()
