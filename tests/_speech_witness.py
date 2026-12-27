"""The page of the speech recognition reading and the two servers it is read against: the page's own and the model catalogue's.

Shared by `test_speech_recognition_as_retail_e2e.py` and `scripts/capture_retail_speech.py`, so retail Firefox and ours read one page from one pair of servers. Standard library only.

The catalogue of the models is what Firefox asks with a HEAD whether a model of speech recognition can be downloaded (``browser.ml.modelHubRootUrl``, by default
``https://model-hub.mozilla.org/``). Here it is a server on the loopback, named ``localhost``: the name Firefox's own URL checker lets through without a list of
hosts. It listens on both loopback families, on one port, because ``localhost`` is both.
"""
from __future__ import annotations

import http.server
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import List, Tuple

from _servers import LocalServer

PAGE = Path(__file__).resolve().parent / "data" / "speech_recognition_page.html"
CATALOGUE_PREF = "browser.ml.modelHubRootUrl"
#: The paths of the requests the test or a navigation of its own makes to the catalogue, which are not the browser asking for a model.
OWN_PATHS = ("/control-", "/favicon.ico")


def catalogue_url(port: int) -> str:
    return "http://localhost:%d/" % port


def closed_port() -> int:
    """A port of the loopback nothing listens on."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(server) -> None:
    threading.Thread(target=server.serve_forever, daemon=True).start()


class PageServer:
    """The page, on 127.0.0.1: a secure context, which the interface needs. ``body`` serves other bytes in its place."""

    def __init__(self, body: bytes = None) -> None:
        body = PAGE.read_bytes() if body is None else body

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._server = LocalServer(("127.0.0.1", 0), Handler)
        _serve(self._server)
        self.url = "http://127.0.0.1:%d/speech" % self._server.server_port

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


class _LocalServer6(LocalServer):
    address_family = socket.AF_INET6


class _CatalogueServers:
    """The two servers of the catalogue's stand-in, in the catalogue's own process (:func:`main`): the record of what was asked and the waits before an answer."""

    def __init__(self) -> None:
        requests: List[Tuple[str, str]] = []
        self.requests = requests
        delays = self.delays = []
        lock = threading.Lock()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _answer(self, with_body: bool) -> None:
                requests.append((self.command, self.path))
                if delays and not self.path.startswith(OWN_PATHS):
                    with lock:
                        wait = delays.pop(0) if len(delays) > 1 else delays[0]
                    time.sleep(wait / 1000)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", "2")
                self.end_headers()
                if with_body:
                    self.wfile.write(b"{}")

            def do_HEAD(self):
                self._answer(False)

            def do_GET(self):
                self._answer(True)

        for attempt in range(20):
            first = LocalServer(("127.0.0.1", 0), Handler)
            try:
                second = _LocalServer6(("::1", first.server_port), Handler)
            except OSError:
                first.server_close()
                if attempt == 19:
                    raise
                continue
            break
        self._servers = (first, second)
        for server in self._servers:
            _serve(server)
        self.port = first.server_port

    def close(self) -> None:
        for server in self._servers:
            server.shutdown()
            server.server_close()


def main() -> None:
    """The catalogue's process: both servers, their port on a line, then for each order read from stdin the record as it stands, until stdin closes."""
    servers = _CatalogueServers()
    print(servers.port, flush=True)
    for line in sys.stdin:
        order, arguments = json.loads(line)
        if order == "slow":
            servers.delays[:] = arguments
        elif order == "forget":
            del servers.requests[:]
        print(json.dumps(servers.requests), flush=True)
    servers.close()


class Catalogue:
    """The stand-in of the model catalogue: it says yes to every HEAD and GET and records ``(method, path)`` in :attr:`requests`.

    It answers from a process of its own. In the test's process its threads stood still whenever that process did: on Windows that happened during the first call of
    every browser measured, for up to 857 ms, and the test counted the wait as the browser's time."""

    def __init__(self) -> None:
        self._process = subprocess.Popen([sys.executable, str(Path(__file__).resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        line = self._process.stdout.readline()
        if not line:
            raise RuntimeError("the catalogue's process ended before it listened")
        self.port = int(line)
        self.url = catalogue_url(self.port)

    def _order(self, order: str, *arguments: int) -> List[Tuple[str, str]]:
        self._process.stdin.write(json.dumps([order, arguments]) + "\n")
        self._process.stdin.flush()
        return [(method, path) for method, path in json.loads(self._process.stdout.readline())]

    @property
    def requests(self) -> List[Tuple[str, str]]:
        """What was asked of the catalogue so far, in the order of arrival."""
        return self._order("requests")

    def forget(self) -> None:
        """Empties :attr:`requests`."""
        self._order("forget")

    def slow(self, first_ms: int, later_ms: int) -> None:
        """From now on the first request for a model is answered after ``first_ms``, each later one after ``later_ms``: the time a far catalogue takes."""
        self._order("slow", first_ms, later_ms)

    def asked(self) -> List[List[str]]:
        """What the browser asked of the catalogue, as a set in order: ``[method, path]``, without the test's own paths."""
        return sorted([method, path] for method, path in set(self.requests) if not path.startswith(OWN_PATHS))

    def close(self) -> None:
        self._process.stdin.close()
        try:
            self._process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        self._process.stdout.close()


if __name__ == "__main__":
    main()
