"""The lab server asks the system for a listen queue of 128, not the 5 of `socketserver`.

A page that opens many connections together fills a queue of 5 when the thread that does `accept` is slow, and a connect that finds the queue full is
retried by Windows after 250 and then 500 ms: the page reads it in `connectStart`/`connectEnd` of the resource timing and in `loadEventStart`. The
test of the bodies of the responses loads 100 scripts over HTTP/1.0, 6 at a time, and its server shares the GIL with the server of the wrapper.

Here the backlog that `server_activate` passes to the socket is recorded with no browser and no connection: it is at least 128 and it is the
`request_queue_size` of the object.

Known-bad input: a class that does not set `request_queue_size`, which is the 5 of `socketserver.TCPServer`. The green case is `LocalServer`.
"""
from __future__ import annotations

import socket
import socketserver

import pytest

from _servers import LocalServer

pytestmark = pytest.mark.unit


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        pass


def test_the_lab_server_listens_with_a_queue_of_at_least_128(monkeypatch):
    backlogs = []
    # conftest.py gives every server of the standard library the queue; here the 5 is back, so the class under test must set its own.
    monkeypatch.setattr(socketserver.TCPServer, "request_queue_size", 5)
    original = socket.socket.listen

    def recording_listen(self, *args):
        backlogs.append(args[0] if args else None)
        return original(self, *args)

    monkeypatch.setattr(socket.socket, "listen", recording_listen)
    server = LocalServer(("127.0.0.1", 0), _Handler)
    try:
        assert len(backlogs) == 1, backlogs
        assert backlogs[0] is not None and backlogs[0] >= 128, backlogs
        assert backlogs[0] == server.request_queue_size
    finally:
        server.server_close()
