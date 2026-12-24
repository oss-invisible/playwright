"""Probe, never merged (F382): a resource a service worker serves after a reload, and what the client hears of it.

Usage: probe_f382.py <candidate firefox> <arm> [<arm> ...]; arm is asis, fix or stock (Playwright's Firefox). The candidate's
omni.ja is instrumented in a copy: traces in NetworkObserver.js (read through INVISIBLE_JUGGLER_TRACE_DIR)."""
import glob
import json
import os
import shutil
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from probe_f382_patches import FIX, TRACE  # noqa: E402

PAGE = """<link rel="stylesheet" href="style.css">
<script>
window.registrationPromise = navigator.serviceWorker.register('sw.js');
window.activationPromise = new Promise(r => navigator.serviceWorker.oncontrollerchange = r);
</script>
"""
MORE = PAGE + '<script src="script.js"></script><img src="img.png">\n'
SW = """self.addEventListener('fetch', e => { e.respondWith(fetch(e.request)); });
self.addEventListener('activate', e => { e.waitUntil(clients.claim()); });
"""
HITS = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        HITS.append(self.path)
        name = self.path.rsplit("/", 1)[1]
        kind, body = {"sw.html": ("text/html", MORE if "/more/" in self.path else PAGE), "sw.js": ("text/javascript", SW),
                      "style.css": ("text/css", "div { color: red }"), "script.js": ("text/javascript", "1"),
                      "img.png": ("image/png", "x"), "x": ("text/plain", "x")}.get(name, ("text/plain", ""))
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def entries(path):
    """(name, bytes) of omni.ja: Mozilla puts the central directory at offset 4, which zipfile does not read."""
    import struct
    import zlib
    with open(path, "rb") as fh:
        blob = fh.read()
    if blob[4:8] != b"PK\x01\x02":
        with zipfile.ZipFile(path) as z:
            return [(i.filename, z.read(i.filename)) for i in z.infolist()]
    out, pos = [], 4
    while blob[pos:pos + 4] == b"PK\x01\x02":
        method, csize = struct.unpack_from("<H", blob, pos + 10)[0], struct.unpack_from("<I", blob, pos + 20)[0]
        n, extra, comment = struct.unpack_from("<HHH", blob, pos + 28)
        local = struct.unpack_from("<I", blob, pos + 42)[0]
        name = blob[pos + 46:pos + 46 + n].decode("utf-8")
        ln, lx = struct.unpack_from("<HH", blob, local + 26)
        data = blob[local + 30 + ln + lx:local + 30 + ln + lx + csize]
        out.append((name, zlib.decompress(data, -15) if method == 8 else data))
        pos += 46 + n + extra + comment
    return out


def patched(exe, arm):
    """A copy of the candidate whose NetworkObserver.js carries the traces, and the fix in the `fix` arm."""
    folder = os.path.join(tempfile.mkdtemp(), "ff")
    shutil.copytree(os.path.dirname(exe), folder, symlinks=True)
    path = os.path.join(folder, "omni.ja")
    patches = TRACE + (FIX if arm == "fix" else [])
    done = False
    with zipfile.ZipFile(path + ".new", "w", zipfile.ZIP_STORED) as new:
        for name, data in entries(path):
            if name.endswith("juggler/NetworkObserver.js"):
                text = data.decode("utf-8")
                for before, after in patches:
                    assert before in text, (name, before)
                    text = text.replace(before, after, 1)
                data, done = text.encode("utf-8"), True
            new.writestr(name, data)
    assert done
    os.replace(path + ".new", path)
    return os.path.join(folder, os.path.basename(exe))


def wrapper(executable):
    from invisible_playwright import InvisiblePlaywright
    return InvisiblePlaywright(seed=1, headless=True, binary_path=executable)


def run(exe, arm, port):
    from playwright.sync_api import sync_playwright
    trace = tempfile.mkdtemp()
    if arm != "stock":
            # The candidate is a newer engine than the published core's seal: the two version checks are turned off here only.
            import invisible_playwright._engine as engine
            import invisible_playwright.launcher as launcher
            engine.verify_engine = lambda path, *args, **kwargs: path
            launcher.assert_wire_version = lambda browser: None
    os.environ["INVISIBLE_JUGGLER_TRACE_DIR"] = trace
    with (sync_playwright() if arm == "stock" else wrapper(patched(exe, arm))) as opened:
        browser = opened.firefox.launch() if arm == "stock" else opened
        for case in ("sw", "more"):
            page = browser.new_page()
            events = []

            def add(kind, request, extra=""):
                events.append("%s %s %s" % (kind, request.url.rsplit("/", 1)[1], extra))
            page.on("request", lambda r: add("request", r))
            page.on("response", lambda r: add("response", r.request, "sw=%s status=%s" % (r.from_service_worker, r.status)))
            page.on("requestfinished", lambda r: add("finished", r))
            page.on("requestfailed", lambda r: add("failed", r, r.failure))
            page.goto("http://localhost:%d/%s/sw.html" % (port, case), wait_until="load")
            page.evaluate("() => window.activationPromise.then(() => 1)")
            page.wait_for_timeout(500)
            for step in ("reload", "reload2", "goto"):
                del events[:]
                del HITS[:]
                if step == "goto":
                    page.goto("http://localhost:%d/%s/sw.html" % (port, case), wait_until="load")
                else:
                    page.reload(wait_until="load")
                page.wait_for_timeout(1500)
                seen = page.evaluate("() => performance.getEntriesByType('resource').map(e => e.name.split('/').pop()"
                                     " + (e.workerStart > 0 ? ':worker' : ''))")
                print("== %s %s %s" % (arm, case, step), flush=True)
                print("   server %s" % sorted(HITS), flush=True)
                print("   page %s" % seen, flush=True)
                for line in events:
                    print("   client %s" % line, flush=True)
            page.close()
        if arm == "stock":
            browser.close()
    for path in glob.glob(os.path.join(trace, "*.jsonl")):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                entry = json.loads(line)
                if entry.get("where") in ("probe", "network"):
                    print("T %s %s %s %s" % (arm, entry.get("where"), entry.get("what"), json.dumps(entry.get("detail"))), flush=True)


def main():
    exe, arms = sys.argv[1], sys.argv[2:]
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for arm in arms:
        run(exe, arm, server.server_address[1])


if __name__ == "__main__":
    main()
