"""H: a program downloaded through a proxy of the lab, with the log of the reputation check, on ours and on retail Firefox.
S: a file a sandboxed iframe (no allow-downloads) asks for, with the same page without the sandbox as the control.

    python probe/d1/h.py ours <arm>      (INVPW_BINARY_PATH, INVISIBLE_SEAL_FILE name the arm's engine)
    python probe/d1/h.py retail          (INVPW_RETAIL_FIREFOX names the binary)

Only lines that begin with ROW are meant for the log: names and numbers. Each process writes its own log (%PID), and the total
number of lines of the logs is printed with the count, so that a count of zero is not read from a log that was never written.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from b import RETAIL_PREFS, kill_tree  # noqa: E402
from cd import SEEN, Handler, Server, ask, case, describe, start, watch  # noqa: E402

MODULES = "ApplicationReputation:5,nsHttp:3"
AUTO = b"<!doctype html><title>lab</title><body><script>setTimeout(function(){location.href='/setup.exe'},1500)</script>"
BOXED = b"<!doctype html><title>lab</title><iframe sandbox='allow-scripts' src='/inner'></iframe>"


class Lab(Handler):
    def do_GET(self):  # noqa: N802
        if self.path.endswith("/auto"):
            SEEN.append((time.monotonic(), "/auto"))
            self.close_connection = True
            self._send(AUTO, "text/html; charset=utf-8")
        else:
            if self.path.endswith("/boxed"):
                SEEN.append((time.monotonic(), "/boxed"))
                self.close_connection = True
                self._send(BOXED, "text/html; charset=utf-8")
                return
            super().do_GET()


def serve():
    import threading

    server = Server(("127.0.0.1", 0), Lab)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def prefs_of(port):
    return {"network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": port,
            "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": port, "network.proxy.no_proxies_on": "",
            "dom.security.https_first": False}


def counted(folder, mark):
    lines = []
    files = [p for p in folder.iterdir() if p.is_file()]
    for one in files:
        lines += one.read_text(encoding="utf-8", errors="replace").splitlines()
    names = [p for _, p in SEEN[mark:]]
    return "log_files=%d log_lines=%d reputation_log_lines=%d local_lookup_lines=%d through_proxy=%d sb_ssl=%d" % (
        len(files), len(lines), sum(1 for line in lines if "ApplicationReputation" in line),
        sum(1 for line in lines if "Checking DB service" in line),
        sum(1 for p in names if p == "/setup.exe"), sum(1 for p in names if "sb-ssl.google.com" in p))


def ours(arm):
    def run():
        port = serve()
        folder = Path(tempfile.mkdtemp(prefix="d1-rep-"))
        os.environ["MOZ_LOG"] = MODULES
        os.environ["MOZ_LOG_FILE"] = str(folder / "rep.%PID")
        mark = len(SEEN)
        try:
            session, browser = start(extra_prefs=prefs_of(port))
            try:
                context = browser.new_context(accept_downloads=True)
                page = context.new_page()
                heard, downloads = watch(context, page)
                page.goto("http://lab.example/page")
                got = ask(page, downloads, lambda: page.click("#exe"))
                text = describe(context, heard, got)
                page.wait_for_timeout(8000)
            finally:
                session.__exit__(None, None, None)
        finally:
            del os.environ["MOZ_LOG"], os.environ["MOZ_LOG_FILE"]
        return "%s %s" % (text, counted(folder, mark))

    case(arm, "H", run)


def boxed_ours(arm):
    for name, path in (("S-boxed", "boxed"), ("S-open", "frame")):
        def run(path=path):
            port = serve()
            mark = len(SEEN)
            session, browser = start(extra_prefs=prefs_of(port))
            try:
                context = browser.new_context(accept_downloads=True)
                page = context.new_page()
                heard, downloads = watch(context, page)
                page.goto("http://lab.example/" + path)
                page.wait_for_timeout(8000)
                text = describe(context, heard, downloads)
            finally:
                session.__exit__(None, None, None)
            return "%s file_requests=%d" % (text, sum(1 for _, p in SEEN[mark:] if p == "/file.bin"))

        case(arm, name, run)


def boxed_retail():
    for name, path in (("S-boxed", "boxed"), ("S-open", "frame")):
        def run(path=path):
            port = serve()
            profile = Path(tempfile.mkdtemp(prefix="d1-profile-"))
            downloads = Path(tempfile.mkdtemp(prefix="d1-downloads-"))
            prefs = dict(RETAIL_PREFS, **prefs_of(port))
            prefs["browser.download.dir"] = str(downloads)
            (profile / "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in sorted(prefs.items())),
                                             encoding="utf-8")
            mark = len(SEEN)
            process = subprocess.Popen([os.environ["INVPW_RETAIL_FIREFOX"], "-no-remote", "-profile", str(profile), "http://lab.example/" + path],
                                       env=dict(os.environ, MOZ_LAUNCHER_PROCESS="0", MOZ_CRASHREPORTER_DISABLE="1"),
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                end = time.monotonic() + 40
                while time.monotonic() < end and not any(p == "/file.bin" for _, p in SEEN[mark:]):
                    time.sleep(0.5)
                time.sleep(8)
            finally:
                kill_tree(process)
            saved = sum(1 for p in downloads.iterdir() if p.is_file())
            return "saved=%d file_requests=%d" % (saved, sum(1 for _, p in SEEN[mark:] if p == "/file.bin"))

        case("retail", name, run)


def retail():
    def run():
        port = serve()
        folder = Path(tempfile.mkdtemp(prefix="d1-rep-"))
        profile = Path(tempfile.mkdtemp(prefix="d1-profile-"))
        downloads = Path(tempfile.mkdtemp(prefix="d1-downloads-"))
        prefs = dict(RETAIL_PREFS, **prefs_of(port))
        prefs["browser.download.dir"] = str(downloads)
        (profile / "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in sorted(prefs.items())),
                                         encoding="utf-8")
        mark = len(SEEN)
        process = subprocess.Popen([os.environ["INVPW_RETAIL_FIREFOX"], "-no-remote", "-profile", str(profile), "http://lab.example/auto"],
                                   env=dict(os.environ, MOZ_LAUNCHER_PROCESS="0", MOZ_CRASHREPORTER_DISABLE="1",
                                            MOZ_LOG=MODULES, MOZ_LOG_FILE=str(folder / "rep.%PID")),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.monotonic() + 60
            while time.monotonic() < end and not any("sb-ssl.google.com" in p for _, p in SEEN[mark:]):
                time.sleep(0.5)
            time.sleep(8)
        finally:
            kill_tree(process)
        saved = [p for p in downloads.iterdir() if p.is_file()]
        return "saved=%s %s" % (",".join("%s:%d" % (p.name, p.stat().st_size) for p in saved) or "none", counted(folder, mark))

    case("retail", "H", run)


if __name__ == "__main__":
    if sys.argv[1] == "retail":
        retail()
        boxed_retail()
    else:
        ours(sys.argv[2])
        boxed_ours(sys.argv[2])
