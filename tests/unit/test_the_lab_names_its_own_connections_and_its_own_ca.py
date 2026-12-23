"""The two helpers of the lab that decide what a test may call a leak and which DoH a launch behind a proxy trusts."""
from __future__ import annotations

import socket
import threading
from types import SimpleNamespace
from unittest import mock

import _lab_pki
from _realness_support import ExitGateway
from invisible_playwright._juggler.server import BrowserTypeDispatcher


def _read(c, n):
    data = b""
    while len(data) < n:
        part = c.recv(n - len(data))
        assert part, "the gateway closed: %r" % data
        data += part
    return data


def _connect_by_name(gateway_port, name, port):
    c = socket.create_connection(("127.0.0.1", gateway_port), timeout=10)
    c.sendall(b"\x05\x01\x00")
    assert _read(c, 2) == b"\x05\x00"
    host = name.encode()
    c.sendall(b"\x05\x01\x00\x03" + bytes([len(host)]) + host + port.to_bytes(2, "big"))
    assert _read(c, 10)[:2] == b"\x05\x00"
    return c


def test_a_connection_opened_for_a_name_is_one_of_the_gateway():
    site = socket.create_server(("127.0.0.1", 0))
    peers = []

    def accept():
        conn, peer = site.accept()
        peers.append(peer[1])
        conn.close()

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    gateway = ExitGateway("exit", SimpleNamespace(address_of=lambda name: "127.0.0.1"))
    try:
        c = _connect_by_name(gateway.port, "site.test", site.getsockname()[1])
        thread.join(10)
        c.close()
        assert peers and gateway.came_through(peers[0]), (peers, gateway.upstream_ports)
    finally:
        gateway.close()
        site.close()


def test_only_a_launch_behind_a_proxy_and_with_no_profile_starts_on_the_profile_that_trusts_the_ca(monkeypatch):
    seen = []
    made = []

    def original(self, params, *args, **kwargs):
        seen.append(params)

    def add_ca(binary, profile, ca_b64, work):
        made.append((binary, ca_b64))
        profile.mkdir(parents=True)
        for name in _lab_pki.TRUST_DATABASE_FILES:
            (profile / name).write_bytes(b"x")

    monkeypatch.setattr(_lab_pki, "add_ca_to_profile", add_ca)
    ca = SimpleNamespace(ca_b64="QUFB")
    proxy = {"executablePath": "ff", "proxy": {"server": "socks5://127.0.0.1:1"}}
    bare = [{"executablePath": "ff"}, dict(proxy, userDataDir="mine"), {"proxy": proxy["proxy"]}]
    with mock.patch.object(BrowserTypeDispatcher, "op_launch", original):
        with _lab_pki.trust_on_proxied_launches(lambda: ca):
            for params in bare + [proxy, proxy]:
                BrowserTypeDispatcher.op_launch(None, params)
        with _lab_pki.trust_on_proxied_launches(lambda: None):
            BrowserTypeDispatcher.op_launch(None, proxy)
    assert seen[:3] == bare and seen[5] == proxy, seen
    assert seen[3]["userDataDir"] != seen[4]["userDataDir"] and made == [("ff", "QUFB")], (seen, made)
