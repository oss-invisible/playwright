"""A lab proxy answers success to a CONNECT whose site takes the connection and resets it, and closes the tunnel, as a real proxy.

The reset can reach the proxy before its own ``connect`` comes back (seen on Linux, F316): the proxy then got
``ConnectionResetError`` and gave the browser no answer (HTTP) or "cannot connect" (SOCKS5), so which the browser read depended
on a race. Here ``create_connection`` raises that error every time, for the site only.
"""
from __future__ import annotations

import socket

import pytest

from _doh_servers import DohGateway, FakeDoh
from _http_proxy import HttpProxy
from _socks_servers import Gateway, EXIT
from test_a_site_with_no_https_is_opened_by_goto_e2e import SiteGateway, SiteProxy
from test_the_gateways_of_the_tests_carry_only_the_lab import V4, _connect
from test_the_http_proxy_helper_asks_for_credentials import _connect_raw

pytestmark = pytest.mark.unit

SITE = "page-a.test"
PORT = 9          # never opened: the connect to it is the one that resets


@pytest.fixture
def reset(monkeypatch):
    opened = socket.create_connection

    def connect(address, *args, **kwargs):
        if address[1] in (PORT, 443):
            raise ConnectionResetError(104, "Connection reset by peer")
        return opened(address, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", connect)


@pytest.fixture
def doh():
    with FakeDoh({SITE: "127.0.0.1"}) as server:
        yield server


@pytest.mark.parametrize("make, port", [(lambda doh: HttpProxy("lab", doh), PORT), (lambda doh: SiteProxy(doh, PORT, SITE), 443)],
                         ids=["http_proxy", "site_proxy"])
def test_an_http_proxy_answers_200_and_records_it(reset, doh, make, port):
    target = "%s:%d" % (SITE, port)
    with make(doh) as proxy:
        s, status, _headers = _connect_raw(proxy, target)
        try:
            assert status.split()[1:2] == ["200"], status
            assert s.recv(1) == b"", "the tunnel is closed"
        finally:
            s.close()
        assert [(r.method, r.host, r.port, r.status) for r in proxy.seen] == [("CONNECT", SITE, port, 200)]


@pytest.mark.parametrize("make, port", [(lambda doh: Gateway(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT), PORT),
                                        (lambda doh: DohGateway("lab", doh), PORT),
                                        (lambda doh: SiteGateway(doh, SITE, PORT, PORT), 443)],
                         ids=["gateway", "doh_gateway", "site_gateway"])
def test_a_socks5_gateway_replies_success(reset, doh, make, port):
    gateway = make(doh)
    try:
        s, code = _connect(gateway.port, "127.0.0.90" if type(gateway) is SiteGateway else "127.0.0.1", port, V4)
        try:
            assert code == 0, code
            assert s.recv(1) == b"", "the tunnel is closed"
        finally:
            s.close()
    finally:
        gateway.close()
