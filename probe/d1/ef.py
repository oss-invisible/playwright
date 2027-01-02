"""E and F: how long the browser takes to close after a download, and how long a download takes from the click of the
page to the file in the client's hands. One process is one arm; the workflow alternates the arms.

    python probe/d1/ef.py close <arm> <block> <times>     E: <times> browsers, one download each, then the close
    python probe/d1/ef.py small <arm> <block> <times>     F: one browser, <times> downloads of 64 KiB
    python probe/d1/ef.py big <arm> <block> <times>       F: one browser, <times> downloads of 1 GiB

INVPW_BINARY_PATH and INVISIBLE_SEAL_FILE name the arm's engine. Only lines that begin with ROW are meant for the log.
"""
from __future__ import annotations

import http.server
import json
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from _servers import LocalServer  # noqa: E402

BLOCK = 1024 * 1024
SIZES = {"close": 64 * 1024, "small": 64 * 1024, "big": 1024 * BLOCK}


def serve(size):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.close_connection = True
            if self.path != "/file":
                payload = b"<!doctype html><title>lab</title><a href='/file'>file</a>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="report.bin"')
            self.send_header("Content-Length", str(size))
            self.end_headers()
            block = b"\0" * BLOCK
            left = size
            try:
                while left:
                    n = min(left, BLOCK)
                    self.wfile.write(block[:n])
                    left -= n
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % server.server_address[1]


def start():
    from invisible_playwright import InvisiblePlaywright

    more = {"extra_prefs": json.loads(os.environ["EF_PREFS"])} if os.environ.get("EF_PREFS") else {}
    session = InvisiblePlaywright(seed=4242, binary_path=os.environ["INVPW_BINARY_PATH"], headless=True, **more)
    return session, session.__enter__()


def one_download(page, size):
    """Seconds from the click of the page to the path of the finished file, and whether the file is whole."""
    began = time.perf_counter()
    with page.expect_download(timeout=180000) as info:
        page.evaluate("() => document.querySelector('a').click()")
    download = info.value
    path = download.path()
    seconds = time.perf_counter() - began
    whole = Path(path).stat().st_size == size
    download.delete()
    return seconds, whole


def closing(arm, block, times, url, size):
    for n in range(1, times + 1):
        try:
            session, browser = start()
            began = None
            try:
                page = browser.new_context(accept_downloads=True).new_page()
                page.goto(url)
                seconds, whole = one_download(page, size)
                began = time.perf_counter()
                browser.close()
            finally:
                session.__exit__(None, None, None)
            took = time.perf_counter() - began
            print("ROW close %s block=%d n=%d whole=%s fetch_ms=%d close_ms=%d" % (
                arm, block, n, whole, seconds * 1000, took * 1000), flush=True)
        except Exception as e:
            print("ROW close %s block=%d n=%d raised=%s" % (arm, block, n, type(e).__name__), flush=True)
            traceback.print_exc()


def fetching(mode, arm, block, times, url, size):
    session, browser = start()
    try:
        page = browser.new_context(accept_downloads=True).new_page()
        page.goto(url)
        for n in range(1, times + 1):
            seconds, whole = one_download(page, size)
            print("ROW %s %s block=%d n=%d whole=%s fetch_ms=%d" % (mode, arm, block, n, whole, seconds * 1000), flush=True)
    finally:
        session.__exit__(None, None, None)


def retail(mode, arm, block, url, size):
    """The same link on the retail browser: from the click of the page to the whole file under its name, no `.part` left."""
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    target = Path(tempfile.mkdtemp(prefix="downloads-"))
    prefs = {"browser.download.folderList": 2, "browser.download.dir": str(target)}
    if arm == "retailtmp":
        prefs["browser.download.start_downloads_in_tmp_dir"] = True
    with RetailSession(retail_executable(), 1.0, prefs=prefs) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        done, part = target / "report.bin", target / "report.bin.part"
        began = time.perf_counter()
        driver.eval("(document.querySelector('a').click(), true)")
        while not (done.is_file() and done.stat().st_size == size and not part.exists()):
            if time.perf_counter() - began > 150:
                raise RuntimeError("the file did not arrive")
            time.sleep(0.02)
        seconds = time.perf_counter() - began
        print("ROW %s %s block=%d n=1 whole=True fetch_ms=%d" % (mode, arm, block, seconds * 1000), flush=True)
    done.unlink()


if __name__ == "__main__":
    mode, arm, block, times = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    url = serve(SIZES[mode])
    if arm.startswith("retail"):
        retail(mode, arm, block, url, SIZES[mode])
    elif mode == "close":
        closing(arm, block, times, url, SIZES[mode])
    else:
        fetching(mode, arm, block, times, url, SIZES[mode])
