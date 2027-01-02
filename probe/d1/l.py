"""The downloads of a context just born, one context for each scene, on the line, on the form that answers Firefox's
questions and on the form that reads Firefox's list: how many the client gets, their names, their bytes, the files left in the
temporary folder, the lines of the reputation check, the order with a popup, `goto` to a file, and the time of a new context.

    python probe/d1/l.py <arm>          (INVPW_BINARY_PATH, INVISIBLE_SEAL_FILE name the arm's engine)

Only lines that begin with ROW are meant for the log: names of the lab's own files, Firefox's public error names, numbers.
"""
from __future__ import annotations

import http.server
import os
import re
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2] / "tests"))

from _servers import LocalServer  # noqa: E402
from cd import case  # noqa: E402

PDF = b"%PDF-1.4\n%%EOF\n"
WEBP = b"RIFF\x1a\0\0\0WEBPVP8L\x0d\0\0\0/\0\0\0\x10\x07\x10\x11\x11\x88\x88\xfe\x07\0"
BIN = b"x" * 4096
#: path -> (bytes, Content-Type, name of the attachment or None)
FILES = {
    "/pdfbin/doc.pdf": (PDF, "binary/octet-stream", None),
    "/webp/pic.webp": (WEBP, "application/octet-stream", None),
    "/att/doc.pdf": (PDF, "application/pdf", "doc.pdf"),
    "/att/file.bin": (BIN, "application/octet-stream", "file.bin"),
    "/att/empty.bin": (b"", "application/octet-stream", "empty.bin"),
}
PAGE = b"""<!doctype html><title>lab</title><body>
<a id="pdfbin" href="/pdfbin/doc.pdf">a</a> <a id="webp" href="/webp/pic.webp">b</a> <a id="att" href="/att/file.bin">c</a>
<a id="empty" href="/att/empty.bin">d</a>
<button id="twicebin" onclick="for (const q of ['a', 'b']) add('/pdfbin/doc.pdf?' + q)">e</button>
<button id="twiceatt" onclick="for (const q of ['a', 'b']) add('/att/doc.pdf?' + q)">f</button>
<button id="blob" onclick="const a = document.createElement('a'); a.href = window.URL.createObjectURL(new Blob(['x']));
a.download = 'x.bin'; document.body.appendChild(a); a.click()">g</button>
<button id="popup" onclick="window.open('/att/file.bin')">h</button>
<script>function add(src) { const f = document.createElement('iframe'); f.src = src; document.body.appendChild(f); }
window.blurs = 0; addEventListener('blur', e => { if (e.target === window) window.blurs++; });</script>"""
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.close_connection = True
        path = self.path.partition("?")[0]
        if path == "/page":
            body, kind, name = PAGE, "text/html; charset=utf-8", None
        elif path in FILES:
            body, kind, name = FILES[path]
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        if name:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % name)
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, *args):
        pass


class Server(LocalServer):
    def handle_error(self, request, client_address):
        pass


def serve():
    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % server.server_address[1]


def left_in(folder):
    """The files of the scenes, and partial files, left in the temporary folder of the browser."""
    found = [p.name for p in Path(folder).rglob("*") if p.is_file()
             and (p.name.endswith(".part") or p.name.startswith(("doc", "pic", "empty", "file", "x.", "x(")))]
    return "%d%s" % (len(found), ":" + ",".join(sorted(found))[:80] if found else "")


def heard_by(context, page):
    heard, downloads = [], []

    def listen(one, who):
        def got(download):
            downloads.append(download)
            heard.append("download@" + who)

        one.on("download", got)

    listen(page, "page")

    def born(one):
        heard.append("popup")
        listen(one, "popup")

    context.on("page", born)
    return heard, downloads


def told(download, want):
    failure = download.failure()
    if failure is not None:
        return "name=%s failure=%r" % (download.suggested_filename, failure[:60])
    path = Path(download.path())
    data = path.read_bytes()
    return "name=%s uuid=%d bytes=%s" % (download.suggested_filename, bool(UUID.match(path.name)),
                                         "right" if data == want else "wrong:%d" % len(data))


def clicked(browser, base, temp, ident, count, want, **context_options):
    context = browser.new_context(**context_options)
    try:
        page = context.new_page()
        heard, downloads = heard_by(context, page)
        page.goto(base + "/page")
        page.click("#" + ident)
        end = time.monotonic() + 15
        while len(downloads) < count and time.monotonic() < end:
            page.wait_for_timeout(100)
        page.wait_for_timeout(3000)
        parts = "; ".join(told(d, want) for d in downloads)
        return "events=%d %s order=%s pages=%d blurs=%d temp_left=%s" % (
            len(downloads), parts, ">".join(heard), len(context.pages), page.evaluate("window.blurs"), left_in(temp))
    finally:
        context.close()


def gone_to(browser, base, temp, path, want, **context_options):
    context = browser.new_context(**context_options)
    try:
        page = context.new_page()
        heard, downloads = heard_by(context, page)
        page.goto(base + "/page")
        at = time.perf_counter()
        try:
            page.goto(base + path, timeout=15000)
            end = "loaded"
        except Exception as e:
            line = str(e).splitlines()[0]
            end = line.replace(base, "").replace("Page.goto: ", "")[:70]
        spent = int((time.perf_counter() - at) * 1000)
        page.wait_for_timeout(3000)
        parts = "; ".join(told(d, want) for d in downloads)
        return "goto=%r ms=%d events=%d %s pages=%d temp_left=%s" % (end, spent, len(downloads), parts, len(context.pages), left_in(temp))
    finally:
        context.close()


def without_download_options():
    """A client that never sends download options (selenium, puppeteer)."""
    from invisible_playwright._juggler import server

    for obj in list(vars(server).values()):
        if isinstance(obj, type) and "_context_send" in vars(obj):
            sent = obj._context_send

            def send(self, command, params, _sent=sent):
                if command != "Browser.setDownloadOptions":
                    return _sent(self, command, params)

            obj._context_send = send


def count_log(logs):
    files = [one for one in logs.iterdir() if one.is_file()]
    lines = [line for one in files for line in one.read_text(encoding="utf-8", errors="replace").splitlines()]
    return "log files=%d lines=%d reputation=%d" % (len(files), len(lines), sum(1 for line in lines if "ApplicationReputation" in line))


def new_log():
    logs = Path(tempfile.mkdtemp(prefix="lab-log-"))
    os.environ["MOZ_LOG_FILE"] = str(logs / "rep.%PID")
    return logs


def main(arm):
    temp = tempfile.mkdtemp(prefix="lab-tmp-")
    os.environ.update(TMPDIR=temp, TMP=temp, TEMP=temp, MOZ_LOG="ApplicationReputation:5,nsHttp:3")
    tempfile.tempdir = None
    from invisible_playwright import InvisiblePlaywright

    def browse():
        return InvisiblePlaywright(seed=4242, binary_path=os.environ["INVPW_BINARY_PATH"], headless=True)

    base = serve()
    logs = new_log()
    with browse() as browser:
        for name, ident, count, want in [
            ("pdfbin", "pdfbin", 1, PDF), ("webp", "webp", 1, WEBP), ("twicebin", "twicebin", 2, PDF), ("twiceatt", "twiceatt", 2, PDF),
            ("empty", "empty", 1, b""), ("blob", "blob", 1, b"x"), ("popup", "popup", 1, BIN), ("att", "att", 1, BIN),
        ]:
            case(arm, name, lambda: clicked(browser, base, temp, ident, count, want))
        case(arm, "goto-att", lambda: gone_to(browser, base, temp, "/att/file.bin", BIN))
        case(arm, "goto-pdfbin", lambda: gone_to(browser, base, temp, "/pdfbin/doc.pdf", PDF))
        case(arm, "deny-att", lambda: clicked(browser, base, temp, "att", 1, BIN, accept_downloads=False))
        case(arm, "deny-pdfbin", lambda: clicked(browser, base, temp, "pdfbin", 1, PDF, accept_downloads=False))
        case(arm, "deny-blob", lambda: clicked(browser, base, temp, "blob", 1, b"x", accept_downloads=False))

        def born():
            spent = []
            for _ in range(30):
                at = time.perf_counter()
                context = browser.new_context()
                spent.append((time.perf_counter() - at) * 1000)
                context.close()
            return "median_ms=%.1f" % statistics.median(spent)

        case(arm, "new_context", born)
    print("ROW %s with-options %s" % (arm, count_log(logs)), flush=True)

    # What every client waits when it enables the browser.
    del os.environ["MOZ_LOG"]
    def launched():
        spent = []
        for _ in range(8):
            at = time.perf_counter()
            with browse():
                spent.append((time.perf_counter() - at) * 1000)
        return "median_ms=%.0f min_ms=%.0f" % (statistics.median(spent), min(spent))

    case(arm, "launch", launched)

    os.environ["MOZ_LOG"] = "ApplicationReputation:5,nsHttp:3"
    without_download_options()
    logs = new_log()
    with browse() as browser:
        case(arm, "noopts-goto-att", lambda: gone_to(browser, base, temp, "/att/file.bin", BIN))
        case(arm, "noopts-goto-pdfbin", lambda: gone_to(browser, base, temp, "/pdfbin/doc.pdf", PDF))
    print("ROW %s without-options %s" % (arm, count_log(logs)), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
