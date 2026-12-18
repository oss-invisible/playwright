"""The SOCKS5 proxy that carries only TCP writes down every connection it accepts, on the clock of its refusals.

When a browser behind this proxy gets NS_ERROR_PROXY_CONNECTION_REFUSED, the record of what the proxy refused (``refused-destinations.json``, which the e2e jobs
upload) says nothing about the connections that never reached it, or that it took late: was the connection accepted at all, and when? `Gateway` already keeps
``t0``, ``wall0`` and ``accepted``; `Socks5TcpOnly` now keeps the same, and its record has ``accepted`` (``t`` in seconds from ``t0``, ``peer`` as ``host:port``)
and ``wall0`` next to ``refused``, so a refusal and an accept are on one clock.

Here, with no browser: three clients open one after the other and send the SOCKS greeting; the 2-byte answer is the event that proves the accept (it is sent by a
thread that starts after the accept is written down: no sleep, no time threshold); a fourth asks a CONNECT to a destination the lab refuses. The record, read from
the folder of ``RUNNER_TEMP``, lists the four peers in order, as the clients see their own address, with a ``t`` that never goes back, has ``wall0``, and its refusal
is not earlier than the accept of its own connection.

Known-bad input: the proxy before this change (no ``accepted`` and no ``wall0`` in the record). The green case is the record described above.
"""
from __future__ import annotations

import json
import socket
import struct

import pytest

import _socks_servers as servers
from _socks_servers import Socks5TcpOnly

pytestmark = pytest.mark.unit

#: A destination the lab refuses (a public address): the refusal is recorded, nothing is opened for it.
REFUSED = ("8.8.8.8", 443)


def _greeted(port: int) -> socket.socket:
    """A client that sent the greeting and read the answer: the proxy has accepted it."""
    client = socket.create_connection(("127.0.0.1", port), timeout=10)
    client.sendall(b"\x05\x01\x00")
    assert client.recv(2) == b"\x05\x00"
    return client


def test_the_tcp_only_proxy_writes_down_every_connection_it_accepts(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setattr(servers, "_own_interfaces", lambda: {})   # the addresses of this machine are not a fact of the test
    proxy = Socks5TcpOnly()
    clients = []
    try:
        for _ in range(3):
            clients.append(_greeted(proxy.port))
        last = _greeted(proxy.port)
        clients.append(last)
        last.sendall(b"\x05\x01\x00\x01" + socket.inet_aton(REFUSED[0]) + struct.pack("!H", REFUSED[1]))
        reply = b""
        while len(reply) < 10:
            chunk = last.recv(10 - len(reply))
            assert chunk, "the proxy closed the connection before it answered the CONNECT"
            reply += chunk
        assert reply[1] == 2, "the CONNECT to %s:%d was not refused (reply %d)" % (REFUSED + (reply[1],))
        peers = ["%s:%d" % client.getsockname()[:2] for client in clients]
    finally:
        for client in clients:
            client.close()
        proxy.close()

    files = sorted(tmp_path.rglob("refused-destinations.json"))
    assert len(files) == 1, files
    record = json.loads(files[0].read_text(encoding="utf-8"))
    assert "accepted" in record and "wall0" in record, "the record has no accepted connections and no wall0 (keys: %s)" % sorted(record)
    assert [a["peer"] for a in record["accepted"]] == peers, "the proxy accepted %s, the record says %s" % (peers, record["accepted"])
    times = [a["t"] for a in record["accepted"]]
    assert times[0] >= 0 and times == sorted(times), times
    assert record["wall0"] == proxy.wall0 and record["wall0"] > 0
    assert [(r["destination"], r["port"]) for r in record["refused"]] == [REFUSED]
    assert record["refused"][0]["t"] >= times[-1], "the refusal (t=%s) is earlier than the accept of its own connection (t=%s)" % (
        record["refused"][0]["t"], times[-1])
