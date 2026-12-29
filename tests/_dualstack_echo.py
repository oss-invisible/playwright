"""The echo server of the dual-stack lab: an HTTP server that answers with the family the client arrived with.

    python tests/_dualstack_echo.py serve --log FILE [--ports-file FILE] [--latency FILE]

One listening socket on the IPv6 wildcard with IPV6_V6ONLY off, so an IPv4 client and an IPv6 client reach the same socket (an IPv4 client appears as an IPv4-mapped address, and counts
as 4). ``GET /family`` answers ``{"family": 4}`` or ``{"family": 6}`` as text/plain (a page of JSON would be drawn by the browser's JSON viewer, and the probe reads the text), with
``Access-Control-Allow-Origin: *``. Any other path is a 404 with an empty body. The record (``--log``, one JSON object per line) holds the family and the path of each request and never
the client's address. The port is chosen by the system (port 0) and published: the server writes ``{"port": N}`` to ``--ports-file`` and prints it, then prints ``READY`` alone on a line once it is listening.

With ``--latency`` (the profile file of the lab's network, the one the lab's DNS and the services read) each connection the server accepts is told to the lab's DNS, as the sites tell theirs
(``_dualstack_latency.Accepts``, ``SiteServer._tell_accepted``): the negative HTTPS answer of a name that the lab holds until a connection of its client is accepted is released by that event, never by its guard of ten seconds.

Reusable: :func:`family_of` is the one place that turns a peer address into 4 or 6, and :class:`EchoServer` is the socket and the handler.
"""
from __future__ import annotations

import argparse
import json
import socket
import socketserver
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_lab as lab  # noqa: E402
from _dualstack_latency import Accepts  # noqa: E402
from _servers import LISTEN_QUEUE  # noqa: E402

# Run outside pytest too: every server of the standard library it makes listens with the queue of a real server.
socketserver.TCPServer.request_queue_size = LISTEN_QUEUE

FAMILY_PATH = "/family"
#: How long ``server_close`` waits for an idle worker to end: a bound for a worker that is stuck, never the pace of one that works.
STOP_SECONDS = 30.0


def family_of(peer: str) -> int:
    """6 for an IPv6 peer, 4 for an IPv4 peer and for an IPv4-mapped IPv6 one (what a dual-stack socket shows of an IPv4 client)."""
    text = peer.split("%", 1)[0].lower()
    if text.startswith("::ffff:") or ":" not in text:
        return 4
    return 6


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK
    server: "EchoServer"

    def do_GET(self) -> None:  # noqa: N802  (the name http.server calls)
        path = self.path.split("?", 1)[0]
        family = family_of(self.client_address[0])
        self.server.record({"family": family, "path": path})
        if path != FAMILY_PATH:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        body = json.dumps({"family": family}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


class EchoServer(HTTPServer):
    """The server of ``GET /family``. Each request is handed to an idle worker of the pool of the server (``lab.Workers``, started in the constructor, so before ``main`` says READY, and stopped by ``server_close``):
    no thread is born for a request. The pool reports a worker it had to create to the standard error, never to the log, which is read as requests."""

    address_family = socket.AF_INET6
    allow_reuse_address = True

    def __init__(self, port: int, log: Optional[lab.JsonLog], accepts: Optional[Accepts] = None) -> None:
        self._log = log
        #: Where each connection the server accepts is told to the lab's DNS (``_dualstack_latency.Accepts``); None tells nobody.
        self._accepts = accepts
        self._workers = lab.Workers("echo", lab.note_to_stderr)
        self._workers.start()
        try:
            super().__init__((lab.ANY6, port), _Handler)
        except BaseException:
            self._workers.stop(STOP_SECONDS)
            raise

    def process_request(self, request: Any, client_address: Tuple[Any, ...]) -> None:
        self._tell_accepted(client_address[0])
        self._workers.run(self._process_request_in_worker, "echo-request", request, client_address)

    def _tell_accepted(self, peer: str) -> None:
        """The connection from ``peer`` was accepted: the lab's DNS, another process, may send the answer that waits for it. Before anything is read from the connection, as the sites do."""
        if self._accepts is not None:
            try:
                self._accepts.record(lab.client_of_source(peer), family_of(peer))
            except OSError:
                pass      # the connection is served all the same: the answer that waited for it goes when its guard runs out, and its record says so (``released_on`` ``guard``)

    def _process_request_in_worker(self, request: Any, client_address: Tuple[Any, ...]) -> None:
        """What ``socketserver.ThreadingMixIn.process_request_thread`` does."""
        try:
            self.finish_request(request, client_address)
        except Exception:  # noqa: BLE001 - as the mixin: reported by ``handle_error``, never the end of the worker
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)

    def server_close(self) -> None:
        super().server_close()
        self._workers.stop(STOP_SECONDS)

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

    def record(self, record: dict) -> None:
        if self._log is not None:
            self._log(record)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--log", type=Path, required=True)
    serve.add_argument("--port", type=int, default=0, help="0 (the default): the system chooses, and the port is published")
    serve.add_argument("--ports-file", type=Path, help="write {\"port\": N} here before READY")
    serve.add_argument("--latency", type=Path, help="the profile file of the lab's network: each connection accepted is told to the lab's DNS through the folder derived from it")
    args = parser.parse_args(argv)
    server = EchoServer(args.port, lab.JsonLog(args.log), Accepts(args.latency) if args.latency is not None else None)
    port = server.server_address[1]
    if args.ports_file is not None:
        args.ports_file.write_text(json.dumps({"port": port}) + "\n", encoding="utf-8")
    print(json.dumps({"port": port}), flush=True)
    lab.say_ready()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
