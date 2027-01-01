"""C, D, G, H, I, L: the other things a download of the browser does, with the downloads of the line and with those of
the form, and for I against retail Firefox too.

    python probe/d1/cd.py ours <arm>          C D G H L (no window) and I (a window)
    python probe/d1/cd.py retail              I only (INVPW_RETAIL_FIREFOX names the binary, INVPW_BINARY_PATH the xpcshell)

INVPW_BINARY_PATH and INVISIBLE_SEAL_FILE name the arm's engine. Only lines that begin with ROW are meant for the log:
names of the lab's own files, Firefox's public error names, and numbers.
"""
from __future__ import annotations

import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2] / "tests"))

from _lab_pki import TRUST_DATABASE_FILES, LabCa, TlsPage, add_ca_to_profile, launch_on_profile  # noqa: E402
from _servers import LocalServer  # noqa: E402
from b import RETAIL_PREFS, address, kill_tree  # noqa: E402

SEEN = []  # (time, path) of every request of the http lab
LOGS = []  # what the http page of I sent back, with its query

PAGE = """<!doctype html><title>lab</title><body>
<a id="pdf" href="/doc.pdf">pdf</a> <a id="webp" href="/pic.webp">webp</a> <a id="drop" href="/drop">drop</a>
<a id="exe" href="/setup.exe">exe</a>
<button id="blob" onclick="window.open(URL.createObjectURL(new Blob(['x'],{type:'application/octet-stream'})))">blob</button>
<button id="redir" onclick="window.open('/redir')">redir</button>
"""
#: I: what the page hears while a file arrives (or is refused), sent back to its own origin.
EAR = """<!doctype html><title>lab</title><body><button id="b" onclick="clicks++">press</button><script>
var clicks = 0, heard = [];
for (const name of ['blur', 'focus']) addEventListener(name, e => { if (e.target === window) heard.push(name); });
document.addEventListener('visibilitychange', () => heard.push(document.visibilityState));
setTimeout(() => { heard.push('start:' + document.hasFocus()); location.href = '%s'; }, 2500);
setTimeout(() => { heard.push('end:' + document.hasFocus()); fetch('/log?' + encodeURIComponent(heard.join(',') + '|' + location.search)); }, 7500);
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, body, kind, name=None, length=None, extra=()):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body) if length is None else length))
        if name:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % name)
        for key, value in extra:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        self.close_connection = True
        # a request through a proxy arrives with the whole address
        split = urllib.parse.urlsplit(self.path)
        path = split.path
        SEEN.append((time.monotonic(), path))
        try:
            if path == "/log":
                LOGS.append(self.path)
                self._send(b"", "text/plain")
            elif path == "/page":
                self._send(PAGE.encode(), "text/html; charset=utf-8")
            elif path == "/frame":
                self._send(b"<!doctype html><title>lab</title><iframe src='/inner'></iframe>", "text/html; charset=utf-8")
            elif path == "/inner":
                self._send(b"<!doctype html><script>setTimeout(()=>location.href='/file.bin',1000)</script>", "text/html")
            elif path == "/ear":
                self._send((EAR % "/file.bin").encode(), "text/html; charset=utf-8")
            elif path == "/doc.pdf":
                self._send(b"%PDF-1.4\n%%EOF\n", "application/pdf", "doc.pdf")
            elif path == "/pic.webp":
                self._send(b"RIFF\x1a\0\0\0WEBPVP8L\x0d\0\0\0/\0\0\0\x10\x07\x10\x11\x11\x88\x88\xfe\x07\0", "image/webp", "pic.webp")
            elif path == "/file.bin":
                self._send(b"x" * 4096, "application/octet-stream", "file.bin")
            elif path == "/setup.exe":
                self._send(b"MZ" + b"\0" * 4094, "application/octet-stream", "setup.exe")
            elif path == "/redir":
                self.send_response(302)
                self.send_header("Location", "/file.bin")
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif path == "/drop":
                self._send(b"x" * 262144, "application/octet-stream", "drop.bin", length=1048576)
            elif path == "/slow":
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="slow.bin"')
                self.send_header("Content-Length", str(256 * 262144))
                self.end_headers()
                for _ in range(256):
                    self.wfile.write(b"\0" * 262144)
                    time.sleep(0.25)
            else:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
        except OSError:
            pass

    def do_CONNECT(self):  # noqa: N802 - only the proxy of H is asked to: it writes the name and refuses
        SEEN.append((time.monotonic(), "CONNECT " + self.path.rsplit(":", 1)[0]))
        self.send_response(502)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


class Server(LocalServer):
    def handle_error(self, request, client_address):
        pass


def serve(at="127.0.0.1"):
    server = Server((at, 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def start(headless=True, **more):
    from invisible_playwright import InvisiblePlaywright

    session = InvisiblePlaywright(seed=4242, binary_path=os.environ["INVPW_BINARY_PATH"], headless=headless, **more)
    return session, session.__enter__()


def row(arm, case, text):
    print("ROW %s %s %s" % (arm, case, text), flush=True)


def case(arm, name, run):
    try:
        row(arm, name, run())
    except Exception as e:
        at = ["%s:%d" % (Path(f.filename).name, f.lineno) for f in traceback.extract_tb(e.__traceback__)]
        row(arm, name, "raised=%s at=%s" % (type(e).__name__, ",".join(at[-4:])))
        traceback.print_exc()


def watch(context, opener):
    """The order of what the client hears: a new page, a download and on which page, a page closing."""
    heard, downloads = [], []

    def listen(page, who):
        def got(download):
            downloads.append(download)
            heard.append("download@" + who)

        page.on("download", got)
        page.on("close", lambda *_: heard.append("close@" + who))

    listen(opener, "page")

    def born(page):
        heard.append("popup")
        listen(page, "popup")

    context.on("page", born)
    return heard, downloads


def ask(page, downloads, act, seconds=20):
    """Do ``act`` and wait for a download to be announced and ended; ``page`` keeps the client served."""
    had = len(downloads)
    act()
    end = time.monotonic() + seconds
    while len(downloads) == had and time.monotonic() < end:
        page.wait_for_timeout(100)
    page.wait_for_timeout(2000)
    return downloads[had:]


def describe(context, heard, got):
    parts = []
    for download in got:
        failure = download.failure()
        size = Path(download.path()).stat().st_size if failure is None else -1
        parts.append("name=%s failure=%r size=%d" % (download.suggested_filename, failure, size))
    return "events=%d %s order=%s pages=%d" % (len(got), "; ".join(parts), ">".join(heard), len(context.pages))


def own_downloads():
    folder = Path.home() / "Downloads"
    return {str(p) for p in folder.rglob("*")} if folder.is_dir() else set()


def parts_in_temp():
    return sum(1 for _ in Path(tempfile.gettempdir()).rglob("*.part"))


def c_d_l(arm, base):
    before = own_downloads()
    session, browser = start()
    try:
        for name, path, act in [
            ("C-pdf", "page", lambda p: p.click("#pdf")),
            ("C-webp", "page", lambda p: p.click("#webp")),
            ("D-drop", "page", lambda p: p.click("#drop")),
            ("D-popup-blob", "page", lambda p: p.click("#blob")),
            ("D-popup-redirect", "page", lambda p: p.click("#redir")),
            ("D-frame", "frame", None),
        ]:
            def run(path=path, act=act):
                context = browser.new_context(accept_downloads=True)
                try:
                    page = context.new_page()
                    heard, downloads = watch(context, page)
                    if act is None:
                        got = ask(page, downloads, lambda: page.goto(base + path))
                    else:
                        page.goto(base + path)
                        got = ask(page, downloads, lambda: act(page))
                    text = describe(context, heard, got)
                    return text + " new_in_Downloads=%d parts_in_temp=%d" % (len(own_downloads() - before), parts_in_temp())
                finally:
                    context.close()

            case(arm, name, run)
    finally:
        session.__exit__(None, None, None)
    row(arm, "L-after-close", "new_in_Downloads=%d parts_in_temp=%d" % (len(own_downloads() - before), parts_in_temp()))


def g(arm, base):
    def run():
        profile = tempfile.mkdtemp(prefix="d1-lasting-")
        session, context = start(profile_dir=profile)
        try:
            page = context.new_page()
            page.goto(base + "page")
            with page.expect_download(timeout=30000) as info:
                page.evaluate("() => { location.href = '/slow'; }")
            info.value.suggested_filename
            page.wait_for_timeout(3000)
        finally:
            session.__exit__(None, None, None)
        kept = Path(profile) / "downloads.json"
        listed = len(json.loads(kept.read_text(encoding="utf-8")).get("list", [])) if kept.is_file() else -1
        closed_at = time.monotonic()
        session, context = start(profile_dir=profile)
        try:
            context.new_page().wait_for_timeout(20000)
        finally:
            session.__exit__(None, None, None)
        again = sum(1 for at, path in SEEN if at > closed_at and path == "/slow")
        return "downloads_json_entries=%d requests_after_relaunch=%d" % (listed, again)

    case(arm, "G", run)


def h(arm):
    def run():
        port = serve()
        log = Path(tempfile.mkdtemp(prefix="d1-rep-")) / "rep"
        os.environ["MOZ_LOG"] = "ApplicationReputation:5"
        os.environ["MOZ_LOG_FILE"] = str(log)
        try:
            prefs = {"network.proxy.type": 1, "network.proxy.http": "127.0.0.1", "network.proxy.http_port": port,
                     "network.proxy.ssl": "127.0.0.1", "network.proxy.ssl_port": port, "network.proxy.no_proxies_on": ""}
            mark = len(SEEN)
            session, browser = start(extra_prefs=prefs)
            try:
                context = browser.new_context(accept_downloads=True)
                page = context.new_page()
                heard, downloads = watch(context, page)
                page.goto("http://lab.example/page")
                got = ask(page, downloads, lambda: page.click("#exe"))
                text = describe(context, heard, got)
                page.wait_for_timeout(5000)
            finally:
                session.__exit__(None, None, None)
        finally:
            del os.environ["MOZ_LOG"], os.environ["MOZ_LOG_FILE"]
        lines = []
        for one in log.parent.iterdir():
            lines += [line for line in one.read_text(encoding="utf-8", errors="replace").splitlines() if "ApplicationReputation" in line]
        names = [p for _, p in SEEN[mark:]]
        return "%s through_proxy=%d sb_ssl=%d connects=%d reputation_log_lines=%d" % (
            text, sum(1 for p in names if p == "/setup.exe"), sum(1 for p in names if "sb-ssl.google.com" in p),
            sum(1 for p in names if p.startswith("CONNECT ")), len(lines))

    case(arm, "H", run)


class Ears:
    """The two pages of I: a file over http from an http page (taken), and from an https page (refused)."""

    def __init__(self):
        self.work = Path(tempfile.mkdtemp(prefix="d1-ears-"))
        at = address()
        ca = LabCa(self.work)
        leaf, key = ca.leaf("page", [], [at], None)
        port = serve(at)
        self.tls = TlsPage(leaf, key, EAR % ("http://%s:%d/file.bin" % (at, port)), address=at)
        self.urls = {"taken": "http://%s:%d/ear?" % (at, port), "refused": "https://%s:%d/ear?" % (at, self.tls.port)}
        self.model = self.work / "model"
        add_ca_to_profile(os.environ["INVPW_BINARY_PATH"], self.model, ca.ca_b64, self.work / "xpcshell")

    def profile(self):
        made = Path(tempfile.mkdtemp(prefix="profile-", dir=self.work))
        for name in TRUST_DATABASE_FILES:
            (made / name).write_bytes((self.model / name).read_bytes())
        return made

    def said(self, kind, tag, pause, seconds=40):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            paths = [p for p, _ in self.tls.sent] if kind == "refused" else list(LOGS)
            for path in paths:
                if path.startswith("/log?"):
                    text = urllib.parse.unquote(path[5:])
                    if text.endswith("?" + tag):
                        return text.split("|")[0]
            pause(0.2)
        return "no-report"


def i_ours(arm):
    ears = Ears()
    for kind in ("taken", "refused"):
        def run(kind=kind):
            tag = "%s-%s" % (arm, kind)
            with launch_on_profile(ears.profile()):
                session, browser = start(headless=False)
            try:
                context = browser.new_context(accept_downloads=True)
                page = context.new_page()
                got = []
                page.on("download", lambda d: got.append(d))
                page.goto(ears.urls[kind] + tag)
                heard = ears.said(kind, tag, lambda s: page.wait_for_timeout(s * 1000))
                failure = got[0].failure() if got else "no-event"
                try:
                    page.click("#b", timeout=10000)
                    pressed = page.evaluate("() => clicks")
                except Exception as e:
                    pressed = type(e).__name__
                return "heard=%s events=%d failure=%r clicks_after=%s" % (heard, len(got), failure, pressed)
            finally:
                session.__exit__(None, None, None)

        case(arm, "I-" + kind, run)


def i_retail():
    executable = os.environ["INVPW_RETAIL_FIREFOX"]
    ears = Ears()
    for kind in ("taken", "refused"):
        def run(kind=kind):
            tag = "retail-" + kind
            profile = ears.profile()
            downloads = Path(tempfile.mkdtemp(prefix="downloads-", dir=ears.work))
            prefs = dict(RETAIL_PREFS, **{"browser.download.dir": str(downloads)})
            (profile / "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in sorted(prefs.items())), encoding="utf-8")
            process = subprocess.Popen([executable, "-no-remote", "-profile", str(profile), ears.urls[kind] + tag],
                                       env=dict(os.environ, MOZ_LAUNCHER_PROCESS="0", MOZ_CRASHREPORTER_DISABLE="1"),
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                heard = ears.said(kind, tag, time.sleep, 60)
            finally:
                kill_tree(process)
            return "heard=%s" % heard

        case("retail", "I-" + kind, run)


if __name__ == "__main__":
    if sys.argv[1] == "retail":
        i_retail()
    else:
        arm = sys.argv[2]
        base = "http://127.0.0.1:%d/" % serve()
        c_d_l(arm, base)
        g(arm, base)
        h(arm)
        i_ours(arm)
