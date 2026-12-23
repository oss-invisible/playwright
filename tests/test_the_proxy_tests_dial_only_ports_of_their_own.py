"""A test of the fake proxies dials only ports that the test listens on: the answer of any other port is the choice of the machine the test runs on."""
from __future__ import annotations

import socket

import pytest

import _dualstack_proxies as px
import test_dualstack_proxies as proxies
from test_dualstack_proxies import env, sites  # noqa: F401 (the fixtures of the test under judgement)

pytestmark = pytest.mark.unit


def test_the_connect_to_any_port_is_dialled_to_ports_of_the_test_only(env, sites, monkeypatch):  # noqa: F811
    listened, dialled = {sites.tcp_port}, []
    listen, dial = socket.socket.listen, px.Proxy._dial

    def listen_and_note(sock, *args):
        listen(sock, *args)
        listened.add(sock.getsockname()[1])

    def note_and_dial(proxy, host, port, *args, **kwargs):
        dialled.append(port)
        return dial(proxy, host, port, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "listen", listen_and_note)
    monkeypatch.setattr(px.Proxy, "_dial", note_and_dial)
    proxies.test_without_connect_ports_a_connect_to_any_port_is_dialled_as_before(env, sites)
    assert dialled, "the test under judgement dialled nothing"
    assert set(dialled) <= listened, "dialled ports that no listener of the test has: %s" % sorted(set(dialled) - listened)
