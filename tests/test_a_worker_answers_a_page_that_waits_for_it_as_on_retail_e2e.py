"""A page that waits for its worker without yielding hears it, when the client first looks inside the page while the worker is busy, as on retail.

A document of which nothing was asked is born without the agents, and the first command that looks inside it makes them while its worker may
be running. Agents that then load a script of their own into the worker make the worker wait for the thread of the page, and a page that waits
for the worker in a loop (two threads and a SharedArrayBuffer) waits for that thread: the two hold each other until the loop gives up. The
worker here is still on its first script when the client looks, and the page starts to wait only after the look, so the order is the same in
every run. The first script ends a set time after the page began to wait, told through shared memory, so how long the look takes on a slow
machine does not decide whether the page had to wait. The load of the page is held until after the look, so that nothing else makes the agents first. Retail Firefox, on the same page
over the same server, gives the same answer.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import pytest
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _window_origin import CASES, DEADLINE_S, launch_case, wait_for

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
#: seconds the server waits for the test, and the test for the server: a bound on a wait, never a measure
PATIENCE = 30

#: the page starts to wait only when the server answers ``go``, which the test asks of it after its first look; ``waited`` says how long it
#: waited, which is what was left of the first script of the worker
PAGE = b"""<!doctype html>
<script>
const say = (name, value) => document.documentElement.setAttribute('data-' + name, value);
say('isolated', String(self.crossOriginIsolated));
const worker = new Worker('w.js');
worker.onmessage = event => {
  const waiting = event.data;
  fetch('busy');
  fetch('go').then(() => {
    const cell = new Int32Array(new SharedArrayBuffer(4));
    worker.postMessage(cell);
    const begun = performance.now();
    Atomics.store(waiting, 0, 1);
    while (Atomics.load(cell, 0) != 1 && performance.now() - begun < 5000) {}
    say('waited', String(Math.round(performance.now() - begun)));
    say('got', Atomics.load(cell, 0) == 1 ? 'answered' : 'held');
  });
};
</script>
<img src="pixel" alt="">
"""
#: the first script of the worker runs until the page says it began to wait, and a second and a half more, and only then does the worker read
#: what the page sends; the half a minute bounds a page that never says it
WORKER = b"""const waiting = new Int32Array(new SharedArrayBuffer(4));
postMessage(waiting);
const bound = Date.now() + 30000;
while (Atomics.load(waiting, 0) != 1 && Date.now() < bound) {}
const until = Date.now() + 1500;
while (Date.now() < until) {}
onmessage = event => Atomics.store(event.data, 0, 1);
"""
ATTRIBUTE = "document.documentElement.getAttribute('data-{}')"
READ = "[" + ", ".join(ATTRIBUTE.format(name) for name in ("isolated", "got", "waited")) + "]"
DONE = ATTRIBUTE.format("got")


class _Pages(BaseHTTPRequestHandler):
    """The page and its worker, both cross-origin isolated; ``busy`` says that the worker started, ``go`` is held until the test says so, and
    so is the image of the page, which holds its load, when ``hold_load`` is set."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        kind, body = "text/plain", b""
        if self.path == "/":
            kind, body = "text/html", PAGE
        elif self.path == "/w.js":
            kind, body = "text/javascript", WORKER
        elif self.path == "/busy":
            self.server.busy.set()
        elif self.path == "/go" or (self.path == "/pixel" and self.server.hold_load):
            self.server.go.wait(PATIENCE)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server():
    pages = LocalServer(("127.0.0.1", 0), _Pages)
    pages.busy, pages.go = threading.Event(), threading.Event()
    threading.Thread(target=pages.serve_forever, daemon=True).start()
    try:
        yield pages
    finally:
        pages.go.set()
        pages.shutdown()
        pages.server_close()


def _url(server, hold_load: bool) -> str:
    server.busy.clear()
    server.go.clear()
    server.hold_load = hold_load
    return f"http://127.0.0.1:{server.server_address[1]}/"


def _retail(server):
    url = _url(server, hold_load=False)  # the retail driver waits for the load, and has no agents to make
    with RetailSession(retail_executable(), CASES[CASE][0]) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        assert server.busy.wait(PATIENCE), "retail: the worker of the page never started"
        server.go.set()
        wait_for(driver, lambda: driver.eval(DONE) is not None, DEADLINE_S)
        return driver.eval(READ)


def _ours(firefox_binary, server):
    url = _url(server, hold_load=True)
    with launch_case(firefox_binary, CASE) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="commit", timeout=30000)
        # no command before the worker says it started: the look below is the first one, and it finds the worker busy
        assert server.busy.wait(PATIENCE), "ours: the worker of the page never started"
        page.evaluate("0")
        server.go.set()
        wait_for(page, lambda: page.evaluate(DONE) is not None, DEADLINE_S)
        return page.evaluate(READ)


def test_the_worker_of_a_page_looked_at_while_it_starts_answers_a_page_that_waits_for_it(firefox_binary, server):
    isolated, got, waited = _retail(server)
    # the control: on retail the worker answered, and the page had to wait for it, so it was still busy when the page began
    assert (isolated, got) == ("true", "answered") and int(waited) > 500, (isolated, got, waited)
    ours = _ours(firefox_binary, server)
    assert ours[:2] == [isolated, got] and int(ours[2]) > 500, f"ours {ours!r}, retail {[isolated, got, waited]!r}"
