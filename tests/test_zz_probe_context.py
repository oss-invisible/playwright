"""Study probe (branch probe/context-requests, never merged): every request a site gets, during 40 visits and until 345 s after the
first, comes from the gateway of the context that visits it.

One browser per job (PROBE_ARM). The session and the context have a SOCKS gateway each or none; the pointer moves every 20 s. The site
tells the gateway of a request by the port it comes from, so no window of time is involved. The record goes to
$RUNNER_TEMP/probe/<arm>.json and one line starting with RESULT goes to the log."""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Dict, List

import pytest

from _retail_reference import PlaywrightDriver
from _servers import LocalServer
from _socks_servers import EXIT, coherent
from _udp_line import measure_servers
from _window_origin import launch_case
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import DOCUMENT_LOADS, LOADS, PAGE, _load

pytestmark = pytest.mark.e2e

ARM = os.environ.get("PROBE_ARM", "")
CASE = "1920x1080-dpr1.0"
WAIT_S = 345
#: arm -> (the session has a proxy, the context has a proxy of its own, the gateway every request must come from)
ARMS = {"o-ctxonly": (False, True, "context"), "o-ctxproxy": (True, True, "context"), "o-browserproxy": (True, False, "session")}


class _Site:
    """200 on /page, 404 elsewhere, no-store; one connection a request. Each request is written with the gateway that opened it."""

    def __init__(self, host: str, dialed: Dict[int, str]) -> None:
        self.host = host
        self.log: List[Dict[str, Any]] = []
        lock = threading.Lock()
        site = self
        body_page = PAGE.encode("utf-8")

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                port = self.client_address[1]
                with lock:
                    site.log.append({"t": time.monotonic(), "path": self.path, "from": dialed.pop(port, "none"),
                                     "headers": [[name, value] for name, value in self.headers.items()]})
                found = self.path == "/page"
                body = body_page if found else b""
                self.send_response(200 if found else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self._server = LocalServer((host, 0), Handler)

    def __enter__(self) -> "_Site":
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._server.shutdown()
        self._server.server_close()

    def url(self, path: str) -> str:
        return "http://%s:%d%s" % (self.host, self._server.server_address[1], path)


def _own_address() -> str:
    """The address of this machine on its own default route: a UDP connect picks it and sends no packet."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.connect(("192.0.2.1", 9))
        return udp.getsockname()[0]


def _note_ports(gateway: Any, name: str, dialed: Dict[int, str]) -> None:
    """Write the source port of every connection ``gateway`` opens towards a server."""
    dial = gateway._open_upstream

    def open_upstream(target: Any) -> Any:
        upstream = dial(target)
        dialed[upstream.getsockname()[1]] = name
        return upstream

    gateway._open_upstream = open_upstream


def test_every_request_comes_from_the_gateway_of_its_context(firefox_binary, _the_lab_declares_the_exit):
    session_proxy, context_proxy, expected = ARMS[ARM]
    dialed: Dict[int, str] = {}
    with coherent(exit_ip=EXIT) as of_the_session, coherent(exit_ip=EXIT) as of_the_context, _Site(_own_address(), dialed) as site:
        _note_ports(of_the_session, "session", dialed)
        _note_ports(of_the_context, "context", dialed)
        extra = ({"proxy": of_the_session.proxy, "udp_stun_servers": measure_servers(of_the_session), "timezone": "auto"}
                 if session_proxy else {})
        with launch_case(firefox_binary, CASE, **extra) as browser:
            context = browser.new_context(**({"proxy": of_the_context.proxy} if context_proxy else {}))
            page = context.new_page()
            driver = PlaywrightDriver(page, None)
            for n in range(LOADS):
                _load(site, driver, False, n < DOCUMENT_LOADS)
            end = site.log[0]["t"] + WAIT_S
            moves = 0
            while time.monotonic() < end:
                time.sleep(20)
                moves += 1
                page.mouse.move(100 + 7 * moves, 100 + 3 * moves)
    first = site.log[0]["t"]
    by = dict(Counter(entry["from"] for entry in site.log))
    unasked = [round(entry["t"] - first) for entry in site.log
               if entry["path"] == "/page" and "sec-fetch-user" not in {name.lower() for name, _ in entry["headers"]}]
    line = "RESULT %s %s requests=%d from=%s page_without_gesture=%d@%s" % (
        sys.platform, ARM, len(site.log), by, len(unasked), unasked)
    folder = Path(os.environ.get("RUNNER_TEMP") or ".") / "probe"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (ARM + ".json")).write_text(json.dumps({"arm": ARM, "platform": sys.platform, "requests": site.log}, indent=1) + "\n",
                                          encoding="utf-8")
    print("\n" + line, flush=True)
    assert len(site.log) >= LOADS, line
    assert by == {expected: len(site.log)}, line
