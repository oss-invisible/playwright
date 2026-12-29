"""Two small pages, each in a window of its own: a page with a hundred small scripts, the load that F460 made slower, and a page where a script makes a thousand nodes, what F516 and F517 made
slower. ``tests/test_the_times_of_a_long_page_e2e.py`` reads them besides the long page, on its new-page arm, on every browser.

THE PAGE. The small page of ``tests/test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e.py`` (100 scripts of 1 KiB, a comment each, ``no-store``), with the reading of that test,
``loadEventStart`` of the navigation entry. Here it is the FIRST load of a new window, which that test does not read.

THE WINDOWS. The page has the same size in every window: retail opens a new window and is sized until ``innerWidth`` and ``innerHeight`` of its page are the ones of ours. Its toolbars are
outside the page, so the chrome window is asked the page size wanted plus what that window has beyond its page.

THE WAIT. Between the new window and the ``goto``, the same wait on every browser (``SETTLE_S``): Firefox starts its spare content process 1000 ms after a window took the last one
(``dom.ipc.processPrelaunch.delayMs``), so a load sent sooner is timed on what the window before left behind. It conditions the reading; no verdict depends on it.

THE TWO CLIENTS. ``listening`` adds ``page.on("request")`` and ``page.on("response")`` to the new page of ours before the ``goto``. Without it the client registers no handler, which is its
default. Retail has no such client and is loaded the same way for both readings.

THE PAGE OF A THOUSAND NODES (``/nodes``). A style sheet of 400 rules, 200 paragraphs and a script at the end that makes 1000 ``div`` in a fragment, appends it, asks the style of the last
one and then ``offsetHeight``. Two readings: ``nodes_made``, the milliseconds from before the first ``createElement`` to after the append (F516), and ``nodes_layout``, the milliseconds of
``offsetHeight`` once the style is flushed, the layout of the whole page (F517). Both are the first work of a new process. The page is cross-origin isolated, so its clock moves in steps of
20 microseconds and not of 1 ms: retail takes about 1.4 ms to make the nodes.

THE PAGE OF A HUNDRED THOUSAND NODES (``/still``). The same style sheet, paragraphs and script with 100000 ``div``, followed by a loop of plain JavaScript that touches no DOM, and all of it
runs ``STILL_S`` after ``load``: the page has been still, and what a new process does at its birth is over. Three readings: ``still_nodes_made`` and ``still_nodes_layout``, as above, and
``still_script``, the milliseconds of the loop (about 12 ms on a runner). A thousand nodes take about a millisecond, which is the step of the clock of a page, so a creation a half slower reads
the same there; a hundred thousand take about a hundred. Nothing is asked of the page while it is still, and the new window is not waited for: the pause of the page is that wait.
The text of ``/still`` is in one web font that the page serves (``FONT``), the same bytes for every browser and every system: in the fonts of the system a browser on Linux that declares
Windows lays out the text in the Windows fonts while retail Firefox of the same runner lays it out in the fonts of Linux, so the two layouts read two different things.
``/still-system`` is the same page in the fonts of the system, one reading, ``still_system_nodes_layout``: on Windows every browser reads the same fonts there.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence
from urllib.parse import urlsplit

from _retail_reference import SIZE_JS, Driver, size_by_content
from _servers import LocalServer
from _stock_twin import BrokenControl
from _waits import wait_until
from _window_origin import DEADLINE_S
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window
from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import BODIES, HTML, READY_JS, SMALL_BYTES, _comment, _scripts_page

#: The reading of the load with a client that listens to nothing, then with one that listens to the network.
READINGS = ("scripts_load", "scripts_load_listening")
SETTLE_S = 2.0
PAGE_SIZE = "[innerWidth, innerHeight]"
#: The readings of the page of a thousand nodes, one load for both.
NODES_READINGS = ("nodes_made", "nodes_layout")
#: The readings of the page of a hundred thousand nodes, one load for the three, and how long after its load the page starts its work.
STILL_READINGS = ("still_nodes_made", "still_nodes_layout", "still_script")
STILL_PATH = "/still"
#: The same page in the fonts of the system, where the page of ``STILL_PATH`` has one web font for every browser. One reading, the layout.
STILL_SYSTEM_READINGS = ("still_system_nodes_layout",)
STILL_SYSTEM_PATH = "/still-system"
#: The web font of the page of ``STILL_PATH`` (``tests/data/fonts/sources.json``), served by the page's own server.
FONT_PATH = "/font.ttf"
FONT = Path(__file__).resolve().parent / "data" / "fonts" / "DejaVuSans.ttf"
STILL_S = 2.0
#: A cross-origin isolated page reads ``performance.now`` in steps of 20 microseconds.
ISOLATED = (("Cross-Origin-Opener-Policy", "same-origin"), ("Cross-Origin-Embedder-Policy", "require-corp"))
_NODES_HEAD = "<!doctype html><meta charset=utf-8><style>%s</style><body>%s<div id=b></div>" % (
    "".join(".c%d{margin:%dpx;padding:%dpx;color:#%06x;border-bottom:1px solid #ddd}" % (i, i % 7, i % 5, (i * 2654435761) % 0xFFFFFF) for i in range(400)),
    "".join('<p class="c%d">paragraph %d of the page, <b>with</b> <i>some</i> words to lay out</p>' % (i % 400, i) for i in range(200)))


def _make_and_lay_out(count: int) -> str:
    """The script that makes ``count`` nodes and asks a layout, with the clock read at each step."""
    return ("const s0 = performance.now(); const b = document.getElementById('b'); const f = document.createDocumentFragment();"
            "for (let i = 0; i < %d; i++) { const d = document.createElement('div'); d.className = 'c' + (i %% 400); d.textContent = 'row ' + i; f.appendChild(d); }"
            "b.appendChild(f); const s1 = performance.now(); getComputedStyle(b.lastChild).color; const s2 = performance.now(); b.offsetHeight; const s3 = performance.now();" % count)


NODES_PAGE = "%s<script>%sdocument.body.dataset.made = s1 - s0; document.body.dataset.layout = s3 - s2;</script>" % (_NODES_HEAD, _make_and_lay_out(1000))
# ``layout`` is written last: it is what says the work is over.
def _still_page(make_and_lay_out: str) -> str:
    """The page that does that work, and the loop after it, once it has been still for ``STILL_S``."""
    return "%s<script>addEventListener('load', () => setTimeout(() => {%s%s}, %d));</script>" % (
        _NODES_HEAD, make_and_lay_out,
        "let x = 0; for (let i = 0; i < 3000000; i++) { x = (x + i * 7) % 1000003; } const s4 = performance.now();"
        "document.body.dataset.x = x; document.body.dataset.made = s1 - s0; document.body.dataset.script = s4 - s3; document.body.dataset.layout = s3 - s2;",
        int(STILL_S * 1000))


STILL_SYSTEM_PAGE = _still_page(_make_and_lay_out(100000))
# The layout is -1 when the web font is not the one in use: ``load_still`` stops on it.
STILL_PAGE = STILL_SYSTEM_PAGE.replace("<style>", "<style>@font-face{font-family:probe;src:url(%s)}body{font-family:probe}" % FONT_PATH).replace(
    "document.body.dataset.layout = s3 - s2;", "document.body.dataset.layout = document.fonts.size === 1 && [...document.fonts][0].status === 'loaded' ? s3 - s2 : -1;")
NODES_READY_JS = "(() => !!(document.body && document.body.dataset.layout))()"
NODES_READ_JS = ("(() => ({nodes_made: Number(document.body.dataset.made), nodes_layout: Number(document.body.dataset.layout), isolated: self.crossOriginIsolated, "
                 "inner: [innerWidth, innerHeight]}))()")
STILL_READ_JS = ("(() => ({still_nodes_made: Number(document.body.dataset.made), still_nodes_layout: Number(document.body.dataset.layout), "
                 "still_script: Number(document.body.dataset.script), isolated: self.crossOriginIsolated, inner: [innerWidth, innerHeight]}))()")
MARKER = "/script-small/"
READ_JS = ("(() => ({load: performance.getEntriesByType('navigation')[0].loadEventStart, "
           "count: performance.getEntriesByType('resource').filter(e => e.name.includes(%s)).length, inner: [innerWidth, innerHeight]}))()" % json.dumps(MARKER))


class Site:
    """The local server of one browser: ``/page`` and its hundred scripts, ``/nodes``, ``/still``, and the pages a test gives, path to text, served as ``/nodes`` is."""

    def __init__(self, isolated_pages: Optional[Mapping[str, str]] = None) -> None:
        self._server: Optional[LocalServer] = None
        page = _scripts_page("small").encode("utf-8")
        scripts = {"%s%d.js" % (MARKER, index): _comment(index, SMALL_BYTES) for index in range(BODIES)}
        nodes = NODES_PAGE.encode("utf-8")
        still = STILL_PAGE.encode("utf-8")
        still_system = STILL_SYSTEM_PAGE.encode("utf-8")
        font = FONT.read_bytes()
        given = {path: text.encode("utf-8") for path, text in (isolated_pages or {}).items()}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                path = urlsplit(self.path).path
                extra = ()
                if path == "/nodes":
                    status, kind, body, extra = 200, HTML, nodes, ISOLATED
                elif path == STILL_PATH:
                    status, kind, body, extra = 200, HTML, still, ISOLATED
                elif path == STILL_SYSTEM_PATH:
                    status, kind, body, extra = 200, HTML, still_system, ISOLATED
                elif path == FONT_PATH:
                    status, kind, body, extra = 200, "font/ttf", font, ISOLATED
                elif path in given:
                    status, kind, body, extra = 200, HTML, given[path], ISOLATED
                elif path == "/page":
                    status, kind, body = 200, HTML, page
                elif path in scripts:
                    status, kind, body = 200, "text/javascript", scripts[path]
                else:
                    status, kind, body = 404, "text/plain", b""
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", kind)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    for name, value in extra:
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:         # the browser closed the connection (a window that was closed)
                    pass

        self._handler = Handler

    def url(self, path: str) -> str:
        assert self._server is not None
        return "http://127.0.0.1:%d%s" % (self._server.server_address[1], path)

    def __enter__(self) -> "Site":
        self._server = LocalServer(("127.0.0.1", 0), self._handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()


def size_as_page(driver: Driver, size: Sequence[float]) -> None:
    """Retail only: sizes the current window until the page in it has ``size``. BROKEN CONTROL when it does not take it."""
    session = driver.session                        # type: ignore[attr-defined]
    chrome = json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": SIZE_JS, "args": []})["value"])["inner"]
    page = driver.eval(PAGE_SIZE)
    size_by_content(session, [size[i] + chrome[i] - page[i] for i in range(2)])
    if not wait_until(lambda: driver.eval(PAGE_SIZE) == list(size), DEADLINE_S, lambda: driver.wait_for_timeout(50)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the page of the retail window was asked the size %r of ours and has %r" % (list(size), driver.eval(PAGE_SIZE)))


def load(driver: Driver, url: str, listening: bool, size: Optional[Sequence[float]] = None) -> Dict[str, Any]:
    """One load of the page at ``url`` in a new window of ``driver``. ``size`` is given to retail alone: the size of the page of ours. ``heard`` counts the scripts the client of ours was told
    of, by their request and by their response; it stays at zero for a client that does not listen."""
    heard = {"request": 0, "response": 0}

    def hear(kind: str) -> Callable[[Any], None]:
        def handler(told: Any) -> None:
            if MARKER in told.url:
                heard[kind] += 1
        return handler

    with _new_window(driver) as page:
        if page.kind != "ours":
            size_as_page(page, size)        # type: ignore[arg-type]
        elif listening:
            for kind in heard:
                page.page.on(kind, hear(kind))      # type: ignore[attr-defined]
        page.wait_for_timeout(int(SETTLE_S * 1000))
        page.goto(url)
        ready = READY_JS % {"marker": json.dumps(MARKER), "count": BODIES}
        if not wait_until(lambda: page.eval(ready), DEADLINE_S, lambda: page.wait_for_timeout(100)):
            raise AssertionError("the load of the page of %d scripts did not end within %d s on %s" % (BODIES, DEADLINE_S, page.kind))
        read = page.eval(READ_JS)
        if listening and page.kind == "ours":
            wait_until(lambda: min(heard.values()) >= BODIES, DEADLINE_S, lambda: page.wait_for_timeout(100))
    read["heard"] = heard
    return read


def load_nodes(driver: Driver, url: str, size: Optional[Sequence[float]] = None) -> Dict[str, Any]:
    """One load of the page of a thousand nodes at ``url`` in a new window of ``driver``. ``size`` is given to retail alone: the size of the page of ours."""
    with _new_window(driver) as page:
        if page.kind != "ours":
            size_as_page(page, size)        # type: ignore[arg-type]
        page.wait_for_timeout(int(SETTLE_S * 1000))
        page.goto(url)
        if not wait_until(lambda: page.eval(NODES_READY_JS), DEADLINE_S, lambda: page.wait_for_timeout(100)):
            raise AssertionError("the page of a thousand nodes did not run its script within %d s on %s" % (DEADLINE_S, page.kind))
        read = page.eval(NODES_READ_JS)
    if not read["isolated"]:
        raise AssertionError("the page of a thousand nodes is not cross-origin isolated on %s: its clock moves in steps of 1 ms" % driver.kind)
    return read


def load_still(driver: Driver, url: str, size: Optional[Sequence[float]] = None) -> Dict[str, Any]:
    """One load of the page of a hundred thousand nodes at ``url`` in a new window of ``driver``. ``size`` is given to retail alone: the size of the page of ours. Nothing is asked of the
    page while it waits to start its work."""
    with _new_window(driver) as page:
        if page.kind != "ours":
            size_as_page(page, size)        # type: ignore[arg-type]
        page.goto(url)
        page.wait_for_timeout(int((STILL_S + 0.5) * 1000))
        if not wait_until(lambda: page.eval(NODES_READY_JS), DEADLINE_S, lambda: page.wait_for_timeout(100)):
            raise AssertionError("the page of a hundred thousand nodes did not run its script within %d s on %s" % (DEADLINE_S, page.kind))
        read = page.eval(STILL_READ_JS)
    if read["still_nodes_layout"] < 0:
        raise AssertionError("the web font of the page of a hundred thousand nodes was not the one in use on %s" % driver.kind)
    if not read["isolated"]:
        raise AssertionError("the page of a hundred thousand nodes is not cross-origin isolated on %s: its clock moves in steps of 1 ms" % driver.kind)
    return read
