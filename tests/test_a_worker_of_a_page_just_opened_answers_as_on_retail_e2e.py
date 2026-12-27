"""A worker of a page just opened answers while the script of the page is busy, as often as on retail.

A page reads this: it starts a worker, posts it a ``SharedArrayBuffer`` and spins on it until the worker writes. On a browser where the message reaches the worker only after the script of the page gives the
thread back, the page sees no answer. Retail Firefox does that on some loads too, so the two browsers are compared by how often, with the exact test and the level of the frequency rule of the web-platform bank
(``wpt_bank/judge.py``). The page is the one of the web-platform test ``/workers/Worker-postMessage-happens-in-parallel.https.html`` without its harness, on a local server with the same two isolation headers,
and every pass is a page of its own, opened and loaded at once, as the bank runs it. Ours and retail take turns in blocks on the same machine.
"""
from __future__ import annotations

import contextlib
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

import _lab_egress
from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _stock_twin import RETAIL_FOCUS_PREFS
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S, launch_case
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wpt_bank"))
from judge import FREQUENCY_P, fisher  # noqa: E402

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

CASE = "1920x1080-dpr1.0"
BLOCKS = 10  # blocks of each browser
PASSES = 30  # loads of a block
WAIT_MS = 1000  # how long the page spins for the answer; a worker that runs in parallel answers in milliseconds

PAGE = b"""<!doctype html><meta charset=utf-8><title>worker</title>
<script>
const worker = new Worker('w.js');
worker.postMessage('init');
worker.onmessage = () => {
  const cell = new Uint8Array(new SharedArrayBuffer(16));
  worker.postMessage(cell);
  const end = performance.now() + %d;
  while (cell[0] != 1 && performance.now() < end) {}
  window.answer = cell[0] == 1 ? 'parallel' : 'held';
};
</script>
""" % WAIT_MS
WORKER = b"onmessage = e => { if (e.data == 'init') postMessage(0); else e.data[0] = 1; };\n"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        body, kind = (WORKER, "text/javascript") if self.path.startswith("/w.js") else (PAGE, "text/html; charset=utf-8")
        self.send_response(200)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                            ("Cross-Origin-Opener-Policy", "same-origin"), ("Cross-Origin-Embedder-Policy", "require-corp")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


def _passes(driver, url):
    held = 0
    for _ in range(PASSES):
        with _new_window(driver) as page:
            page.goto(url)
            assert wait_until(lambda page=page: page.eval("window.answer !== undefined"), DEADLINE_S, lambda page=page: page.wait_for_timeout(50)), "the page never read an answer"
            held += page.eval("window.answer") == "held"
    return held


@contextlib.contextmanager
def _ours(binary):
    with launch_case(binary, CASE) as browser:
        yield PlaywrightDriver(browser.new_context().new_page(), None)


@contextlib.contextmanager
def _retail():
    session = RetailSession(retail_executable(), CASES[CASE][0], prefs=RETAIL_FOCUS_PREFS)
    session.__enter__()
    try:
        yield RetailDriver(session)
    finally:
        session.__exit__(None, None, None)


@pytest.fixture(scope="module")
def held(firefox_binary, tmp_path_factory):
    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    counts = {"ours": 0, "retail": 0}
    try:
        with pytest.MonkeyPatch.context() as patch:
            _lab_egress.install(patch, tmp_path_factory.mktemp("lab"))
            for block in range(BLOCKS):
                for arm in ("ours", "retail") if block % 2 == 0 else ("retail", "ours"):
                    with (_ours(str(firefox_binary)) if arm == "ours" else _retail()) as driver:
                        counts[arm] += _passes(driver, url)
    finally:
        server.shutdown()
        server.server_close()
    return counts


def test_a_worker_of_a_page_just_opened_answers_as_often_as_on_retail(held):
    total = BLOCKS * PASSES
    ours, retail = held["ours"], held["retail"]
    p = fisher(ours, total, retail, total)
    report = "the worker was held: ours %d/%d, retail %d/%d, p %.1e (red under %.0e when ours is held more often)" % (ours, total, retail, total, p, FREQUENCY_P)
    print(report)
    assert not (ours > retail and p < FREQUENCY_P), report
