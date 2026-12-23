import os, subprocess, tempfile, urllib.request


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
