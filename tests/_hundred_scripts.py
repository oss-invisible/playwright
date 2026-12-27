"""A page with a hundred small scripts in a window of its own, the load that F460 made slower: what ``tests/test_the_times_of_a_long_page_e2e.py`` reads besides the long page, on its new-page
arm, on every browser.

THE PAGE. The small page of ``tests/test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e.py`` (100 scripts of 1 KiB, a comment each, ``no-store``), with the reading of that test,
``loadEventStart`` of the navigation entry. Here it is the FIRST load of a new window, which that test does not read.

THE WINDOWS. The page has the same size in every window: retail opens a new window and is sized until ``innerWidth`` and ``innerHeight`` of its page are the ones of ours. Its toolbars are
outside the page, so the chrome window is asked the page size wanted plus what that window has beyond its page.

THE WAIT. Between the new window and the ``goto``, the same wait on every browser (``SETTLE_S``): Firefox starts its spare content process 1000 ms after a window took the last one
(``dom.ipc.processPrelaunch.delayMs``), so a load sent sooner is timed on what the window before left behind. It conditions the reading; no verdict depends on it.

THE TWO CLIENTS. ``listening`` adds ``page.on("request")`` and ``page.on("response")`` to the new page of ours before the ``goto``. Without it the client registers no handler, which is its
default. Retail has no such client and is loaded the same way for both readings.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable, Dict, Optional, Sequence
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
MARKER = "/script-small/"
READ_JS = ("(() => ({load: performance.getEntriesByType('navigation')[0].loadEventStart, "
           "count: performance.getEntriesByType('resource').filter(e => e.name.includes(%s)).length, inner: [innerWidth, innerHeight]}))()" % json.dumps(MARKER))


class Site:
    """The local server of one browser: ``/page`` and its hundred scripts."""

    def __init__(self) -> None:
        self._server: Optional[LocalServer] = None
        page = _scripts_page("small").encode("utf-8")
        scripts = {"%s%d.js" % (MARKER, index): _comment(index, SMALL_BYTES) for index in range(BODIES)}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                path = urlsplit(self.path).path
                if path == "/page":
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
