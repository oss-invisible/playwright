"""F413 variants: which part of the web platform page makes the worker of a page just opened stay held. Serves the page of the suite (testharness and all) and counts, on ours and on retail, how often
the second message of the page is not answered in 1 s. ``window``: the page opens as the bank opens it (a new window, the old one closed, goto to the commit). ``after-page``: the same, and a plain page of
the same origin is visited in a window of its own first, as the bank runs a page before this one."""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "wpt_bank"))

import pytest

import _lab_egress
import test_a_worker_of_a_page_just_opened_answers_as_on_retail_e2e as case
from _servers import LocalServer
from judge import fisher

FILES = Path(os.environ["WPT_FILES"])
PAGE = (FILES / "page.html").read_bytes().replace(b"30*1000", b"1000")
REPORT = b"add_completion_callback(tests => { window.answer = tests[0].status === 0 ? 'parallel' : 'held'; });\n"
ISOLATED = (("Cross-Origin-Opener-Policy", "same-origin"), ("Cross-Origin-Embedder-Policy", "require-corp"))
ROUTES = {
    "/workers/Worker-postMessage-happens-in-parallel.https.html": (PAGE, "text/html; charset=utf-8", ISOLATED),
    "/workers/support/Worker-postMessage-happens-in-parallel.js": ((FILES / "worker.js").read_bytes(), "text/javascript", ISOLATED),
    "/resources/testharness.js": ((FILES / "testharness.js").read_bytes(), "text/javascript", ()),
    "/resources/testharnessreport.js": (REPORT, "text/javascript", ()),
    "/plain.html": (b"<!doctype html><title>plain</title><p>plain</p>", "text/html; charset=utf-8", ()),
}
PAGE_PATH = next(iter(ROUTES))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        body, kind, more = ROUTES.get(self.path, (b"", "text/plain", ()))
        self.send_response(200 if body else 404)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), *more):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


def answer(read):
    end = time.monotonic() + 60
    while time.monotonic() < end:
        got = read()
        if got:
            return got
        time.sleep(0.05)
    raise AssertionError("the page never read an answer")


def passes_ours(binary, variant, origin, count):
    held = 0
    with case.launch_case(binary, case.CASE) as browser:
        context = browser.new_context()
        old = context.new_page()

        def go(path):
            nonlocal old
            page = context.new_page()
            old.close()
            old = page
            page.goto(origin + path, wait_until="commit")

        for _ in range(count):
            if variant == "after-page":
                go("/plain.html")
                old.wait_for_load_state("load")
            go(PAGE_PATH)
            held += answer(lambda: old.evaluate("window.answer || null")) == "held"
    return held


def passes_retail(variant, origin, count):
    held = 0
    session = case.RetailSession(case.retail_executable(), case.CASES[case.CASE][0], prefs=case.RETAIL_FOCUS_PREFS)
    session.__enter__()
    try:
        def go(path):
            window = session.call("content", "WebDriver:NewWindow", {"type": "window", "focus": True})["handle"]
            session.call("content", "WebDriver:CloseWindow", {})
            session.call("content", "WebDriver:SwitchToWindow", {"handle": window, "focus": True})
            session.call("content", "WebDriver:Navigate", {"url": origin + path})

        def read():
            got = session.call("content", "WebDriver:ExecuteScript", {"script": "return window.wrappedJSObject ? window.wrappedJSObject.answer || null : window.answer || null", "args": []})
            return got.get("value") if isinstance(got, dict) else got

        for _ in range(count):
            if variant == "after-page":
                go("/plain.html")
            go(PAGE_PATH)
            held += answer(read) == "held"
    finally:
        session.__exit__(None, None, None)
    return held


def main(count, blocks):
    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = "http://127.0.0.1:%d" % server.server_address[1]
    binary = os.environ["INVPW_BINARY_PATH"]
    with pytest.MonkeyPatch.context() as patch:
        _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="lab")))
        for variant in ("window", "after-page"):
            held = {"ours": 0, "retail": 0}
            for block in range(blocks):
                for arm in ("ours", "retail") if block % 2 == 0 else ("retail", "ours"):
                    started = time.monotonic()
                    got = passes_ours(binary, variant, origin, count) if arm == "ours" else passes_retail(variant, origin, count)
                    held[arm] += got
                    print("%s block %d %s: held %d/%d in %.0f s" % (variant, block, arm, got, count, time.monotonic() - started), flush=True)
            total = blocks * count
            print("== %s: ours %d/%d retail %d/%d p %.1e" % (variant, held["ours"], total, held["retail"], total, fisher(held["ours"], total, held["retail"], total)), flush=True)
    server.shutdown()
    server.server_close()


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]))
