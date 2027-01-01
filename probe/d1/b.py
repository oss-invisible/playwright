"""B: a page over https makes the browser download a 64 MB file over http. What the file server could send, and what
the browser kept, for retail Firefox and for ours. The same page over http is the control: there the file is not
insecure and has to arrive whole.

    python probe/d1/b.py retail <rounds>          (INVPW_RETAIL_FIREFOX names the retail binary)
    python probe/d1/b.py ours <arm> <rounds>      (INVPW_BINARY_PATH, INVISIBLE_SEAL_FILE name ours)

Only lines that begin with ROW are meant for the log: names and numbers.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import http.server
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from _lab_pki import TRUST_DATABASE_FILES, LabCa, TlsPage, add_ca_to_profile, launch_on_profile  # noqa: E402
from _servers import LocalServer  # noqa: E402

SIZE = 64 * 1024 * 1024
CHUNK = 256 * 1024
#: Between two chunks: the whole file takes about 4 s, so a request that is refused at its headers is closed long before.
PAUSE = 0.016
BODY = "<script>setTimeout(function(){location.href='http://%s:%d/file'+location.search},300)</script>"
#: The profile of the retail browser: the first-run pages are off and the download folder is one of its own.
RETAIL_PREFS = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "startup.homepage_welcome_url": "",
    "startup.homepage_override_url": "",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "toolkit.telemetry.reportingpolicy.firstRun": False,
    "app.update.auto": False,
    "browser.download.folderList": 2,
    "browser.download.useDownloadDir": True,
}


def address():
    """The address of this machine that is not the loopback one: a loopback origin is trusted over http too."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 9))  # no packet is sent: only the road is chosen
        found = probe.getsockname()[0]
    finally:
        probe.close()
    assert not found.startswith("127."), found
    return found


class Files:
    """The file server (plain http), which also serves the control page."""

    def __init__(self, at):
        self.requests = {}  # tag -> [record of each request of /file]
        self.pages = {}  # tag -> GETs of the control page
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                path, _, tag = self.path.partition("?")
                self.close_connection = True
                if path == "/page":
                    outer.pages[tag] = outer.pages.get(tag, 0) + 1
                    payload = ("<!doctype html><title>lab</title><body>" + BODY % (at, outer.port)).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                if path != "/file":
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                record = {"bytes": 0, "complete": False, "over": False, "start": time.monotonic(), "seconds": 0.0}
                outer.requests.setdefault(tag, []).append(record)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", 'attachment; filename="report.bin"')
                    self.send_header("Content-Length", str(SIZE))
                    self.end_headers()
                    block = b"\0" * CHUNK
                    while record["bytes"] < SIZE:
                        self.wfile.write(block)
                        record["bytes"] += CHUNK
                        time.sleep(PAUSE)
                    record["complete"] = True
                except OSError:
                    pass
                finally:
                    record["seconds"] = time.monotonic() - record["start"]
                    record["over"] = True

            def log_message(self, *args):
                pass

        class Server(LocalServer):
            def handle_error(self, request, client_address):
                pass

        self._server = Server((at, 0), Handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def wait(self, tag, seconds, pause):
        """Until every request of ``tag`` is over, or ``seconds``. ``pause`` is how the caller waits (ours keeps its client served)."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            got = self.requests.get(tag)
            if got and all(r["over"] for r in got):
                return
            pause(0.2)


class Lab:
    def __init__(self, engine):
        """``engine``: a binary of ours, whose xpcshell writes the NSS database that trusts the CA of the lab."""
        self.work = Path(tempfile.mkdtemp(prefix="d1-lab-"))
        at = address()
        ca = LabCa(self.work)
        leaf, key = ca.leaf("page", [], [at], None)
        self.files = Files(at)
        self.tls = TlsPage(leaf, key, BODY % (at, self.files.port), address=at)
        self.urls = {"https": "https://%s:%d/page?" % (at, self.tls.port), "http": "http://%s:%d/page?" % (at, self.files.port)}
        self.model = self.work / "model"
        add_ca_to_profile(engine, self.model, ca.ca_b64, self.work / "xpcshell")

    def profile(self):
        made = Path(tempfile.mkdtemp(prefix="profile-", dir=self.work))
        for name in TRUST_DATABASE_FILES:
            (made / name).write_bytes((self.model / name).read_bytes())
        return made

    def pages(self, scheme, tag):
        if scheme == "http":
            return self.files.pages.get(tag, 0)
        return sum(1 for path, _ in self.tls.sent if path == "/page?" + tag)

    def row(self, arm, scheme, n, tag, more):
        got = self.files.requests.get(tag, [])
        print("ROW %s %s round=%d page_gets=%d requests=%d sent=%s complete=%s over=%s seconds=%s %s" % (
            arm, scheme, n, self.pages(scheme, tag), len(got), [r["bytes"] for r in got], [r["complete"] for r in got],
            [r["over"] for r in got], [round(r["seconds"], 2) for r in got], more), flush=True)


def kill_tree(process):
    import psutil

    try:
        parent = psutil.Process(process.pid)
        family = parent.children(recursive=True) + [parent]
    except psutil.NoSuchProcess:
        return 0
    for one in family:
        try:
            one.kill()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(family, timeout=20)
    return len(alive)


def retail(rounds):
    executable = os.environ["INVPW_RETAIL_FIREFOX"]
    lab = Lab(os.environ["INVPW_BINARY_PATH"])
    for n in range(1, rounds + 1):
        for scheme in ("https", "http"):
            tag = "retail-%s-%d" % (scheme, n)
            profile = lab.profile()
            downloads = Path(tempfile.mkdtemp(prefix="downloads-", dir=lab.work))
            prefs = dict(RETAIL_PREFS, **{"browser.download.dir": str(downloads)})
            (profile / "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in sorted(prefs.items())), encoding="utf-8")
            process = subprocess.Popen([executable, "-no-remote", "-profile", str(profile), lab.urls[scheme] + tag],
                                       env=dict(os.environ, MOZ_LAUNCHER_PROCESS="0", MOZ_CRASHREPORTER_DISABLE="1"),
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                lab.files.wait(tag, 60, time.sleep)
                time.sleep(3)
                kept = sorted(p.stat().st_size for p in downloads.iterdir())
            finally:
                left = kill_tree(process)
            lab.row("retail", scheme, n, tag, "kept=%s left_alive=%d" % (kept, left))


def ours(arm, rounds):
    from invisible_playwright import InvisiblePlaywright

    executable = os.environ["INVPW_BINARY_PATH"]
    lab = Lab(executable)
    for n in range(1, rounds + 1):
        for scheme in ("https", "http"):
            tag = "%s-%s-%d" % (arm, scheme, n)
            try:
                session = InvisiblePlaywright(seed=4242, binary_path=executable, headless=True)
                with launch_on_profile(lab.profile()):
                    browser = session.__enter__()
                try:
                    context = browser.new_context(accept_downloads=True)
                    page = context.new_page()
                    got = []
                    page.on("download", lambda d: got.append(d))  # the client cannot wrap a builtin method
                    page.goto(lab.urls[scheme] + tag)
                    lab.files.wait(tag, 60, lambda s: page.wait_for_timeout(s * 1000))
                    page.wait_for_timeout(3000)
                    failure, kept = None, []
                    if got:
                        failure = got[0].failure()
                        if failure is None:
                            kept = [Path(got[0].path()).stat().st_size]
                    more = "events=%d failure=%r kept=%s pages=%d" % (len(got), failure, kept, len(context.pages))
                finally:
                    session.__exit__(None, None, None)
            except Exception as e:  # a round that dies is a row too: the others still measure
                at = ["%s:%d" % (Path(f.filename).name, f.lineno) for f in traceback.extract_tb(e.__traceback__)]
                more = "raised=%s at=%s" % (type(e).__name__, ",".join(at[-4:]))
                traceback.print_exc()
            lab.row("ours-" + arm, scheme, n, tag, more)


if __name__ == "__main__":
    if sys.argv[1] == "retail":
        retail(int(sys.argv[2]))
    else:
        ours(sys.argv[2], int(sys.argv[3]))
