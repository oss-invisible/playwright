"""``two.py <folder of the copies> <arm>...``: what a page of one context reads while another context downloads, which attachments
reach the client, and whether a download comes back at the next launch. One line per scenario and arm: numbers and fixed words."""
from __future__ import annotations

import asyncio
import contextlib
import http.server
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from _lab_pki import LabCa, TlsPage  # noqa: E402
from _servers import LocalServer  # noqa: E402
from invisible_playwright.async_api import InvisiblePlaywright  # noqa: E402

TYPES = {"pdf": "application/pdf", "webp": "image/webp", "svg": "image/svg+xml", "xml": "text/xml"}
COUNTERS = """() => { window.__blur = 0; window.addEventListener('blur', e => { if (e.target === window) window.__blur++; }); }"""
BLOB = """() => setTimeout(() => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['x']));
a.download = 'x.bin'; document.body.appendChild(a); a.click(); }, 500)"""
asked = {"forever": 0}


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, kind, body, name=None):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        if name:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % name)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        self.close_connection = True
        path = self.path.strip("/")
        if path == "page":
            links = "".join("<p><a id=%s href=/%s>%s</a></p>" % (n, n, n) for n in ("small", "slow", "forever", *TYPES))
            return self._send("text/html", ("<!doctype html><title>lab</title>%s<p id=p>text</p>" % links).encode())
        if path == "small":
            return self._send("application/octet-stream", b"x" * 1024, "small.bin")
        if path == "slow":  # still arriving when Firefox counts the downloads in progress
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="slow.bin"')
            self.send_header("Content-Length", str(8 * 4096))
            self.end_headers()
            with contextlib.suppress(OSError):
                for _ in range(8):
                    self.wfile.write(b"\0" * 4096)
                    time.sleep(0.25)
            return
        if path in TYPES:
            body = {"pdf": b"%PDF-1.4\n%%EOF\n", "webp": b"RIFF\x04\x00\x00\x00WEBP", "svg": b"<svg xmlns='http://www.w3.org/2000/svg'/>",
                    "xml": b"<?xml version='1.0'?><a/>"}[path]
            return self._send(TYPES[path], body, "file." + path)
        if path == "forever":
            asked["forever"] += 1
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="long.bin"')
            self.send_header("Content-Length", str(1 << 30))
            self.end_headers()
            with contextlib.suppress(OSError):
                while True:
                    self.wfile.write(b"\0" * 4096)
                    time.sleep(0.25)
            return
        self.send_error(404)


class Server(LocalServer):
    def handle_error(self, request, client_address):
        pass


async def two(browser, base):
    """The contexts A and B, each with the page loaded."""
    pages = []
    for _ in range(2):
        context = await browser.new_context(accept_downloads=True, ignore_https_errors=True)
        page = await context.new_page()
        await page.goto(base + "page")
        pages.append(page)
    return pages


async def blurs(page):
    return "blur=%d focus=%s" % (await page.evaluate("() => window.__blur"), await page.evaluate("() => document.hasFocus()"))


async def behind(launch, base, secure):
    """A, not in front, downloads by script while the client is on B: the first download of the launch."""
    async with launch() as browser:
        a, b = await two(browser, base)
        got = []
        a.on("download", lambda download: got.append(download))
        await b.click("#p")
        await b.evaluate(COUNTERS)
        await a.evaluate(BLOB)
        await asyncio.sleep(5)
        return "a_events=%d B:%s" % (len(got), await blurs(b))


async def count(launch, base, secure, other=True, name="slow"):
    """B downloads while a download of A runs; `other` false is the same gesture of B with no download anywhere else."""
    async with launch() as browser:
        a, b = await two(browser, base)
        if other:
            async with a.expect_download(timeout=20000):
                await a.click("#forever")
            await asyncio.sleep(2)
        await b.click("#p")
        await asyncio.sleep(1)
        await b.evaluate(COUNTERS)
        async with b.expect_download(timeout=20000):
            await b.click("#" + name)
        await asyncio.sleep(3)
        return "B:%s" % await blurs(b)


async def alone(launch, base, secure):
    return await count(launch, base, secure, other=False)


async def count_small(launch, base, secure):
    """The same with a file that has arrived when Firefox counts."""
    return await count(launch, base, secure, name="small")


async def blocked(launch, base, secure):
    """A, not in front, is refused an insecure file while the client is on B."""
    async with launch() as browser:
        a, b = await two(browser, base)
        await a.goto(secure)
        got = []
        a.on("download", lambda download: got.append(download))
        await b.click("#p")
        await b.evaluate(COUNTERS)
        await a.evaluate("() => setTimeout(() => document.getElementById('get').click(), 500)")
        await asyncio.sleep(6)
        failure = await asyncio.wait_for(got[0].failure(), 20) if got else "none"
        return "a_events=%d blocked=%s B:%s" % (len(got), failure == "Download blocked.", await blurs(b))


async def same(launch, base, secure):
    """One context with two pages: the one behind downloads by script while the client is on the other, as one person would."""
    async with launch() as browser:
        context = await browser.new_context(accept_downloads=True)
        a, b = await context.new_page(), await context.new_page()
        for page in (a, b):
            await page.goto(base + "page")
        got = []
        a.on("download", lambda download: got.append(download))
        await b.click("#p")
        await b.evaluate(COUNTERS)
        await a.evaluate(BLOB)
        await asyncio.sleep(5)
        return "a_events=%d B:%s" % (len(got), await blurs(b))


async def kinds(launch, base, secure):
    """An attachment Firefox can show: whether the client has its event and how many pages its context has after."""
    said = []
    async with launch() as browser:
        for name in TYPES:
            context = await browser.new_context(accept_downloads=True)
            page = await context.new_page()
            await page.goto(base + "page")
            try:
                async with page.expect_download(timeout=12000):
                    await page.click("#" + name)
                event = "event"
            except Exception as e:  # noqa: BLE001
                event = type(e).__name__
            await asyncio.sleep(2)
            said.append("%s=%s,pages=%d" % (name, event, len(context.pages)))
            await context.close()
    return " ".join(said)


async def relaunch(launch, base, secure):
    """A persistent profile closed with a download running, and opened again."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        before = asked["forever"]
        async with launch(profile_dir=folder) as context:
            page = await context.new_page()
            await page.goto(base + "page")
            async with page.expect_download(timeout=20000):
                await page.click("#forever")
        first = asked["forever"] - before
        async with launch(profile_dir=folder) as context:
            await (await context.new_page()).goto(base + "page")
            await asyncio.sleep(10)
        return "requests_first=%d requests_after_relaunch=%d" % (first, asked["forever"] - before - first)


async def main():
    copies, arms = Path(sys.argv[1]), sys.argv[2:]
    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/" % server.server_address[1]
    import socket
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.connect(("10.255.255.255", 9))
    address = probe.getsockname()[0]
    probe.close()
    plain = Server((address, 0), Handler)
    threading.Thread(target=plain.serve_forever, daemon=True).start()
    leaf, key = LabCa(Path(tempfile.mkdtemp())).leaf("page", [], [address], None)
    secure_page = TlsPage(leaf, key, "<a id=get href='http://%s:%d/small'>file</a>" % (address, plain.server_address[1]), address=address)
    secure = "https://%s:%d/" % (address, secure_page.port)
    for scenario in (behind, alone, count, count_small, blocked, same, relaunch):
        for arm in arms:
            exe = str(copies / arm / ("firefox.exe" if os.name == "nt" else "firefox"))

            def launch(**more):
                os.environ["INVPW_BINARY_PATH"] = exe
                os.environ["INVISIBLE_SEAL_FILE"] = str(Path(os.environ["RUNNER_TEMP"]) / (arm + ".seal.json"))
                return InvisiblePlaywright(seed=4271, binary_path=exe, headless=True, **more)

            for turn in (1, 2, 3):
                try:
                    said = await asyncio.wait_for(scenario(launch, base, secure), 90)
                except Exception as e:  # noqa: BLE001
                    said = "raised " + type(e).__name__
                print("HEARD %s %s %d %s" % (arm, scenario.__name__, turn, said), flush=True)
    os._exit(0)


asyncio.run(main())
