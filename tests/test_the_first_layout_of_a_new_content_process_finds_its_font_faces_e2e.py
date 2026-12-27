"""The first layout of a new content process finds its font faces ready.

A new content process creates, at its first layout, one DirectWrite face from a bundled file for each font the page uses: the
tables of the file and the locale data of the names in it, milliseconds that a retail browser does not pay (it takes the system
collection, prepared once for every process). A page reads it in the time of its first layout. The spare process creates the
faces of a first layout (serif and sans-serif with their bold, monospace, the interface font) before a page takes it.

With ``MOZ_LOG=fontfaces:5`` the engine writes one line for each face it creates from a file: ``ahead`` from the spare,
``on demand`` from a page; one file for each process. The process that served a page is the one that wrote the line of the
family only that page uses. The module is off unless asked, and no page reads it.

Two pages: the first one of a new browser, then one of another site, so another process. Before each, the test waits for the
pool of spare processes to have its faces, which the log says; each page must then create only the face of its own family. On an
engine without the change no line says ``ahead``: the first wait ends at its guard and the test is red.
"""
from __future__ import annotations

import http.server
import re
import sys
import threading

import pytest

from _servers import LocalServer
from _waits import spare_processes, watch

pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(sys.platform != "win32", reason="the faces are created by DirectWrite from the bundled files, which is Windows'")]

ENGINE_WITH_THE_CHANGE = "firefox-80"
#: A guard against a wait that never ends, never a result: a wait that reaches it is a red "blocked".
DEADLINE_S = 60
#: The faces of a first layout: serif, serif bold, sans-serif, sans-serif bold, monospace, system-ui.
FACES_AHEAD = 6
#: A family only one of the two pages uses: its line names the process that served that page.
FAMILY_A, FAMILY_B = "Georgia", "Verdana"

LINE = re.compile(r"face from file: (.+) \((ahead|on demand)\)\s*$")


def _page(extra: str) -> bytes:
    rows = "".join('<p style="font-family:%s">regular <b>bold</b></p>' % name for name in ("serif", "sans-serif"))
    rows += "".join('<p style="font-family:%s">regular</p>' % name for name in ("monospace", "system-ui", extra))
    return ('<!doctype html><html lang=en><meta charset=utf-8><body>%s' % rows).encode()


def _serve():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = _page(FAMILY_B if self.path.startswith("/b") else FAMILY_A)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def _faces(folder):
    """For each process, the faces it created: [(name, "ahead" or "on demand"), ...]."""
    found = {}
    for path in folder.glob("fontfaces*"):
        lines = [LINE.search(line) for line in path.read_text(encoding="utf-8", errors="replace").splitlines()]
        found[path.name] = [(m.group(1), m.group(2)) for m in lines if m]
    return found


def _ready(folder):
    """The processes that have created the faces ahead and none for a page."""
    return [name for name, faces in _faces(folder).items()
            if sum(1 for _, who in faces if who == "ahead") >= FACES_AHEAD and not any(who == "on demand" for _, who in faces)]


def _assert_only_its_own_font(folder, family):
    served = {name: faces for name, faces in _faces(folder).items() if any(family in face for face, _ in faces)}
    assert len(served) == 1, "exactly one process lays out %s; faces by process: %r" % (family, _faces(folder))
    faces = next(iter(served.values()))
    on_demand = [face for face, who in faces if who == "on demand"]
    assert on_demand and all(family in face for face in on_demand), (
        "the page of %s created faces at its layout that the spare had not: %r (all of its process: %r)" % (family, on_demand, faces))
    assert sum(1 for _, who in faces if who == "ahead") >= FACES_AHEAD, "the process of the page was not a spare: %r" % (faces,)


def test_the_page_of_a_new_process_creates_only_the_faces_of_its_own_fonts(firefox_binary, engine_at_least, monkeypatch, tmp_path):
    engine_at_least(ENGINE_WITH_THE_CHANGE)
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setenv("MOZ_LOG", "sync,fontfaces:5")
    monkeypatch.setenv("MOZ_LOG_FILE", str(tmp_path / "fontfaces%PID"))
    spares = spare_processes(None)
    server, port = _serve()
    try:
        with InvisiblePlaywright(seed=4282, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_page()
            for url in ("http://127.0.0.1:%d/a" % port, "http://localhost:%d/b" % port):
                ready = watch(lambda: len(_ready(tmp_path)), lambda count: count >= spares, DEADLINE_S,
                              lambda: page.wait_for_timeout(100))
                assert ready.ok, "blocked: fewer than %d processes with %d faces ahead before %s; faces by process: %r" % (
                    spares, FACES_AHEAD, url, _faces(tmp_path))
                page.goto(url)
                page.evaluate("document.body.offsetHeight")
    finally:
        server.shutdown()
    _assert_only_its_own_font(tmp_path, FAMILY_A)
    _assert_only_its_own_font(tmp_path, FAMILY_B)
