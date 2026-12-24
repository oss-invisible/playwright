"""A proxy double of the lab that declared its exit carries the question of the exit to the echo of the lab, and one that did not refuses it (no browser).

The core measures where a launch leaves from THROUGH the proxy it is given (``invisible_core._geo.measure_exit``: the echoes by name and by address, on 443 and on 80). The lab answers that question
with ONE echo on loopback (``tests/_lab_echo.py``) and a table that says which exit a connection of which source address belongs to. A double declares its exit (``_socks_servers.declare_exit``) and
carries the CONNECT of the question to the echo from its own source address; the gateways of ``_socks_servers`` and the HTTP proxy of the tests did it already. This file is the proof for the two doubles
that did not, with the real measurement of the core and nothing replaced:

* ``LabProxy`` (``tests/_proxy_lab.py``, the HTTP, HTTPS and SOCKS5 doubles of the lab, over ``_dualstack_proxies.Proxy``): after ``declare_exit`` the measurement through it sees the exit it declared, in every family the
  exit has, by name and by address, and the echo read the source of the double; a double that takes names only still refuses the literal of an echo; an echo at another port, and a double that declared nothing,
  are what they were (refused as outside the lab); a host of ``serve_hosts`` is served where it was told, whatever the exit; ``stop`` takes the declaration away;
* ``_start_proxy`` of the lab declares the exit of the doubles it starts;
* ``DohGateway`` (``tests/_doh_servers.py``): a gateway whose exit a test declared carries the question to the echo and a gateway nobody declared an exit for refuses it, as before;
* ``CounterProxy`` (the proxy of the launch-counter e2e test): declared, it carries the CONNECT of the question to the echo; undeclared, it refuses it and records it.
"""
from __future__ import annotations

import socket
import struct
import threading
import types
from urllib.parse import urlsplit

import pytest

import _dualstack_proxies as dsp
import _lab_echo
import _proxy_lab as lab
import _socks_servers as servers
from _ipv6_documentation import V6_EXIT
from _lab_pki import LabCa
from _servers import LISTEN_QUEUE

pytestmark = pytest.mark.unit

#: Address types of a SOCKS5 request (RFC 1928).
V4, NAMED, V6 = 1, 3, 4


def _hosts():
    """``{"name4", "name6", "literal4", "literal6"}``: one echo host of each kind, from the tables of the core (read, never written here)."""
    from invisible_core import _geo

    def host(table, question):
        return urlsplit(table[question][0]).hostname

    return {"name4": host(_geo._NAME_ECHOES, "v4"), "name6": host(_geo._NAME_ECHOES, "v6"), "literal4": host(_geo._LITERAL_ECHOES, "v4"), "literal6": host(_geo._LITERAL_ECHOES, "v6")}


@pytest.fixture(autouse=True)
def _the_echo_is_trusted(monkeypatch):
    _lab_echo.trust_the_echo(monkeypatch)


def _config(kind, tmp_path, names_only=False, cert=None):
    return dsp.ProxyConfig(name="unit-" + kind, kind=kind, host="127.0.0.1", udp=dsp.UDP_NONE, names_only=names_only,
                           cert=str(cert[0]) if cert else None, key=str(cert[1]) if cert else None)


def _start(kind, tmp_path, names_only=False, cert=None):
    proxy = lab.LabProxy(_config(kind, tmp_path, names_only, cert), lambda _name: [], None)
    proxy.start()
    return proxy


def _measure(proxy):
    """The real measurement of the core through ``proxy``, with no UDP exchange."""
    from invisible_core import _geo

    return _geo.measure_exit({"server": proxy.server}, (), timeout=3, budget=6)


def _socks5_connect(port, host, dport):
    """A SOCKS5 CONNECT by name or by address to the proxy at ``port``: the socket and the reply code."""
    sock = socket.create_connection(("127.0.0.1", port), timeout=10)
    sock.sendall(b"\x05\x01\x00")
    assert sock.recv(2) == b"\x05\x00"
    try:
        address = socket.inet_pton(socket.AF_INET6, host)
        atyp = V6
    except OSError:
        try:
            address = socket.inet_aton(host)
            atyp = V4
        except OSError:
            address, atyp = bytes([len(host)]) + host.encode(), NAMED
    sock.sendall(b"\x05\x01\x00" + bytes([atyp]) + address + struct.pack("!H", dport))
    reply = b""
    while len(reply) < 10:
        chunk = sock.recv(10 - len(reply))
        if not chunk:
            break
        reply += chunk
    return sock, (reply[1] if len(reply) > 1 else None)


@pytest.mark.parametrize("kind", [dsp.HTTP, dsp.SOCKS5])
def test_a_lab_proxy_that_declared_its_exit_is_measured_through_to_the_echo_of_the_lab(kind, tmp_path):
    """Known bad: the double of the lab refuses every echo (a name the lab does not know, an address outside it), so the measurement sees no address and takes no form. After ``declare_exit`` the
    measurement through it is the exit the double declared, by name and by address and on port 80, and the echo read the source of the double."""
    from invisible_core._exit import ACCEPTED

    proxy = _start(kind, tmp_path)
    try:
        proxy.declare_exit(servers.EXIT)
        source = servers.echo_source_of(proxy.server)
        measured = _measure(proxy)
        arrived = _lab_echo.current().requests_from(source)
    finally:
        proxy.stop()
    assert measured.seen == servers.EXIT and measured.v4 == servers.EXIT and measured.v6 is None, measured
    assert tuple(measured.forms) == (ACCEPTED, ACCEPTED, ACCEPTED), "the double tunnels a name, an address and the port 80: %r" % (measured.forms,)
    assert source is not None and source.startswith("127.0.0.") and arrived, "the echo saw no request from the source of the double: %r" % (arrived,)
    assert {r.tls for r in arrived} == {True, False}, "the questions of the exit are asked on 443 and on 80: %r" % ([(r.host, r.tls) for r in arrived],)


@pytest.mark.parametrize("kind", [dsp.HTTP, dsp.SOCKS5])
def test_a_lab_proxy_that_declared_nothing_refuses_the_question_of_the_exit(kind, tmp_path):
    """The control: the same double with no declaration sees no address; nothing is carried to the echo."""
    proxy = _start(kind, tmp_path)
    try:
        measured = _measure(proxy)
        source = servers.echo_source_of(proxy.server)
    finally:
        proxy.stop()
    assert source is None and measured.seen is None and measured.seen_error is not None, (source, measured)


def test_a_lab_proxy_that_takes_names_only_still_refuses_the_literal_of_an_echo_and_takes_its_name(tmp_path):
    """A provider that takes names only refuses a CONNECT to an address: the declared exit changes nothing of it. The measurement sees the exit by name; the form of the address is refused."""
    from invisible_core._exit import ACCEPTED, REFUSED

    hosts = _hosts()
    proxy = _start(dsp.SOCKS5, tmp_path, names_only=True)
    try:
        proxy.declare_exit(servers.EXIT)
        sock, refused = _socks5_connect(proxy.port, hosts["literal4"], 443)
        sock.close()
        sock, accepted = _socks5_connect(proxy.port, hosts["name4"], 443)
        sock.close()
        measured = _measure(proxy)
    finally:
        proxy.stop()
    assert refused == 2 and accepted == 0, "the literal of an echo is refused (reply 2) and its name is carried (reply 0): %r, %r" % (refused, accepted)
    assert measured.seen == servers.EXIT and measured.forms.name == ACCEPTED and measured.forms.address == REFUSED, measured


def test_an_echo_at_another_port_and_a_literal_the_lab_does_not_serve_stay_refused(tmp_path):
    """The declared exit opens the echoes on 443 and on 80 and nothing else: the same host at another port is a name the lab does not know (reply 4) or an address outside it (reply 2), and nothing is dialled."""
    hosts = _hosts()
    proxy = _start(dsp.SOCKS5, tmp_path)
    try:
        proxy.declare_exit(servers.EXIT)
        replies = {}
        for key, host, port in (("name443", hosts["name4"], 443), ("name80", hosts["name4"], 80), ("name8443", hosts["name4"], 8443), ("literal443", hosts["literal4"], 443), ("literal8443", hosts["literal4"], 8443),
                                ("other", "8.8.8.8", 443)):
            sock, replies[key] = _socks5_connect(proxy.port, host, port)
            sock.close()
    finally:
        proxy.stop()
    assert replies == {"name443": 0, "name80": 0, "name8443": 4, "literal443": 0, "literal8443": 2, "other": 2}, replies


def test_an_echo_of_a_family_the_declared_exit_has_not_is_a_host_with_no_address(tmp_path):
    """An exit with IPv4 only has no route to an echo of IPv6 (reply 4: host unreachable); with an IPv6 exit it is carried, and the echo answers that exit."""
    hosts = _hosts()
    proxy = _start(dsp.SOCKS5, tmp_path)
    try:
        proxy.declare_exit(servers.EXIT)
        sock, only4 = _socks5_connect(proxy.port, hosts["name6"], 443)
        sock.close()
        proxy.declare_exit(servers.EXIT, V6_EXIT)
        sock, both = _socks5_connect(proxy.port, hosts["name6"], 443)
        sock.close()
        measured = _measure(proxy)
    finally:
        proxy.stop()
    assert only4 == 4 and both == 0, (only4, both)
    assert measured.v4 == servers.EXIT and measured.v6 == V6_EXIT, measured


def test_a_host_of_serve_hosts_is_served_where_it_was_told_and_not_at_the_echo(tmp_path):
    """The fake web routes the echoes to a server of its own (``serve_hosts``); a declared exit must not take them over: the connection goes to that server, and the echo of the lab hears nothing."""
    hosts = _hosts()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(LISTEN_QUEUE)

    def serve():
        try:
            connection, _peer = listener.accept()
            connection.sendall(b"routed")
            connection.close()
        except OSError:
            pass

    threading.Thread(target=serve, daemon=True).start()
    proxy = _start(dsp.SOCKS5, tmp_path)
    try:
        proxy.declare_exit(servers.EXIT)
        proxy.serve_hosts([hosts["name4"]], ("127.0.0.1", listener.getsockname()[1]), 443)
        source = servers.echo_source_of(proxy.server)
        heard = len(_lab_echo.current().requests_from(source))
        sock, reply = _socks5_connect(proxy.port, hosts["name4"], 443)
        try:
            said = sock.recv(16)
        finally:
            sock.close()
        after = len(_lab_echo.current().requests_from(source))
    finally:
        proxy.stop()
        listener.close()
    assert reply == 0 and said == b"routed" and after == heard, (reply, said, heard, after)


def test_the_relay_of_a_lab_proxy_is_measured_coherent_against_a_stun_server_of_the_lab_and_a_relay_that_refuses_udp_is_measured_no(tmp_path):
    """The core measures the UDP of a SOCKS5 proxy with a STUN Binding through its relay and compares the mapped address with the TCP exit. The relay of the lab carries the datagram to a STUN server on loopback
    (``FakeStun``, answering the exit the proxy declared), and the verdict is ``coherent``: the core tells the engine ``whole``, the road of an e2e file that needs HTTP/3 behind the proxy. A proxy of the lab that refuses
    UDP ASSOCIATE gets ``no`` at once, from the same measurement. (A relay that carries nothing to the server asked ends ``unmeasured`` only at the end of the schedule of the exchange, 11.1 s: not waited for here.)"""
    from invisible_core import _geo, _udp_exit

    stun = servers.FakeStun(servers.EXIT)
    proxy = lab.LabProxy(dsp.ProxyConfig(name="unit-udp", kind=dsp.SOCKS5, host="127.0.0.1", udp=dsp.UDP_BOTH), lambda _name: [], None)
    refusing = lab.LabProxy(dsp.ProxyConfig(name="unit-udp-none", kind=dsp.SOCKS5, host="127.0.0.1", udp=dsp.UDP_NONE), lambda _name: [], None)
    try:
        proxy.start()
        refusing.start()
        proxy.declare_exit(servers.EXIT)
        refusing.declare_exit(servers.EXIT)
        servers_of_the_lab = _udp_exit.stun_servers(["%s:%d" % stun.address])
        coherent = _geo.measure_exit({"server": proxy.server}, servers_of_the_lab, timeout=3, budget=6)
        no = _geo.measure_exit({"server": refusing.server}, servers_of_the_lab, timeout=3, budget=6)
    finally:
        proxy.stop()
        refusing.stop()
        stun.close()
    assert coherent.seen == servers.EXIT and coherent.udp_verdict == "coherent", (coherent, coherent.udp)
    assert no.seen == servers.EXIT and no.udp_verdict == "no", (no, no.udp)


def _counter_proxy(tmp_path):
    """The proxy of the launch-counter test (an e2e file whose class is the one that test launches behind), with a leaf for a made-up host: the tests below ask it the question of the exit and nothing else."""
    from _doh_servers import FakeDoh
    from test_the_launch_counter_is_one_plain_get_before_any_page_e2e import CounterProxy, Order

    ca = LabCa(tmp_path, "unit counter CA")
    leaf, key = ca.leaf("counter", ["counter.invalid"], [], None)
    doh = FakeDoh({})
    return CounterProxy("counter.invalid", 443, leaf, key, Order(), doh), doh


def test_the_proxy_of_the_launch_counter_test_that_declared_its_exit_carries_the_question_of_the_exit_to_the_echo(tmp_path):
    """Known bad: the proxy of the launch-counter test answered every CONNECT that was not the counter's or the DoH's with 403, so the measurement of the exit through it saw no address and the launch was refused
    (``the proxy opened no tunnel to any destination asked``). Declared (as the test does), it carries the CONNECT of the question to the echo of the lab and the measurement sees the exit; the counter's own
    CONNECT and the GETs it records are not touched by it."""
    proxy, doh = _counter_proxy(tmp_path)
    try:
        servers.declare_exit(proxy.server, servers.EXIT)
        source = servers.echo_source_of(proxy.server)
        measured = _geo_measure(proxy)
        arrived = _lab_echo.current().requests_from(source)
        other, gets = list(proxy.other), proxy.seen()
    finally:
        servers.forget_exit(proxy.server)
        proxy.close()
        doh.close()
    assert measured.seen == servers.EXIT and measured.v4 == servers.EXIT, measured
    assert arrived and gets == [], (arrived, gets)
    assert [t for t in other if t.startswith("CONNECT") and any(host in t for host in _hosts().values())] == [], "a CONNECT to an echo was refused: %s" % (other,)


def test_the_proxy_of_the_launch_counter_test_that_declared_nothing_still_refuses_the_question_of_the_exit(tmp_path):
    """The control: with no declaration the same proxy refuses every CONNECT to an echo, and records it."""
    proxy, doh = _counter_proxy(tmp_path)
    try:
        measured = _geo_measure(proxy)
        other = list(proxy.other)
    finally:
        proxy.close()
        doh.close()
    assert measured.seen is None and other, (measured, other)


def _geo_measure(proxy):
    from invisible_core import _geo

    return _geo.measure_exit({"server": proxy.server}, (), timeout=3, budget=6)


def test_stopping_a_lab_proxy_takes_its_declared_exit_away(tmp_path):
    proxy = _start(dsp.SOCKS5, tmp_path)
    proxy.declare_exit(servers.EXIT)
    server, source = proxy.server, servers.echo_source_of(proxy.server)
    assert source is not None and _lab_echo.exit_of(source) == (servers.EXIT, None) and servers.declared_exit_of(server) == servers.EXIT
    proxy.stop()
    assert servers.echo_source_of(server) is None and _lab_echo.exit_of(source) is None and servers.declared_exit_of(server) is None


def _the_lab_of(tmp_path):
    """The part of a ``Lab`` that ``_start_proxy`` reads: the resolver, the log and the certificate of an HTTPS proxy."""
    ca = LabCa(tmp_path, "unit proxy CA")
    return types.SimpleNamespace(resolve=lambda _name: [], proxy_log=[], proxy_certificate=ca.leaf("proxy", [], ["127.0.0.1"], None)), ca


@pytest.mark.parametrize("kind", ["http", "https", "socks5"])
def test_the_lab_starts_its_proxies_with_an_exit_declared_unless_it_is_told_not_to(kind, tmp_path):
    made, _ca = _the_lab_of(tmp_path)
    declared = lab._start_proxy(made, kind, "declared")
    bare = lab._start_proxy(made, kind, "bare", exit_ip=None)
    try:
        assert servers.declared_exit_of(declared.server) == servers.EXIT and servers.echo_source_of(declared.server) is not None
        assert servers.declared_exit_of(bare.server) is None and servers.echo_source_of(bare.server) is None
    finally:
        declared.stop()
        bare.stop()


def test_a_launch_through_an_https_proxy_of_the_lab_trusts_the_echo_and_the_proxy(tmp_path, monkeypatch):
    """The core verifies the certificate of an HTTPS proxy and the one of the echo against ONE bundle (``REQUESTS_CA_BUNDLE``): ``Lab.echo_trust`` holds both authorities, and the measurement through an HTTPS
    double of the lab sees the exit. With the bundle of the echo alone the proxy is not trusted and no address is seen."""
    (tmp_path / "lab").mkdir()
    made = lab.Lab(tmp_path / "lab")
    try:
        trust = made.echo_trust()
        assert made.echo_trust() == trust, "made once"
        text = trust.read_bytes()
        assert made.ca.ca_pem.read_bytes().strip() in text and _lab_echo.current().ca.ca_pem.read_bytes().strip() in text
        proxy = _start(dsp.HTTPS, tmp_path, cert=made.proxy_certificate)
        try:
            proxy.declare_exit(servers.EXIT)
            monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(_lab_echo.current().bundle))
            without = _measure(proxy)
            monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(trust))
            with_the_lab = _measure(proxy)
        finally:
            proxy.stop()
    finally:
        made.close()
    assert without.seen is None, "the bundle of the echo alone does not hold the authority of the proxy: %r" % (without,)
    assert with_the_lab.seen == servers.EXIT, with_the_lab


def test_a_doh_gateway_whose_exit_a_test_declared_carries_the_question_to_the_echo(tmp_path):
    """Known bad: ``DohGateway`` carries nothing past loopback and answered the question with a refusal (a name its zone does not know, an address past loopback) even when the test had declared its exit. A gateway the
    test declared an exit for has the question carried to the echo of the lab, which answers that exit (the IPv6 one too, when it has it); one nobody declared an exit for refuses it, as before."""
    from _doh_servers import DohGateway, FakeDoh

    with FakeDoh({}) as doh, DohGateway("declared", doh, udp="refuse") as gateway, DohGateway("bare", doh, udp="refuse") as bare:
        servers.declare_exit(gateway.server, servers.EXIT, V6_EXIT)
        source = servers.echo_source_of(gateway.server)
        measured = _measure_gateway(gateway)
        arrived = _lab_echo.current().requests_from(source)
        not_declared = _measure_gateway(bare)
    assert measured.v4 == servers.EXIT and measured.v6 == V6_EXIT and measured.seen == V6_EXIT, measured
    assert arrived and all(r.source == source for r in arrived), arrived
    assert not_declared.seen is None and servers.echo_source_of(bare.server) is None, not_declared
    assert servers.echo_source_of(gateway.server) is None and _lab_echo.exit_of(source) is None, "closing the gateway takes its declaration away"


def test_the_form_of_the_road_of_a_gateway_that_was_killed_is_the_one_the_core_measured_while_it_was_alive():
    """Known bad: ``kill`` closes the gateway and ``close`` takes its declaration away, so a test that asks the lab for the form of the road after the kill (``test_a_dead_proxy_does_not_fall_back`` does, to account for the connections)
    was told ``name`` for a road the core had measured as accepting addresses. The gateway keeps the exit it had when it was closed (``exit_when_closed``) and the form of its road is read from it; a gateway that declared none is ``name`` before and after."""
    from _doh_servers import DohGateway, FakeDoh, expected_form

    with FakeDoh({}) as doh:
        declared, bare = DohGateway("declared", doh, udp="refuse"), DohGateway("bare", doh, udp="refuse")
        try:
            servers.declare_exit(declared.server, servers.EXIT)
            before = expected_form(declared), expected_form(bare)
            declared.kill()
            bare.kill()
            after = expected_form(declared), expected_form(bare)
        finally:
            declared.close()
            bare.close()
    assert before == ("address", "name") and after == ("address", "name"), (before, after)
    assert declared.exit_when_closed == servers.EXIT and bare.exit_when_closed is None


def _measure_gateway(gateway):
    from invisible_core import _geo

    return _geo.measure_exit(gateway.proxy, (), timeout=3, budget=6)


def test_a_doh_gateway_still_carries_the_doh_and_refuses_the_world_once_its_exit_is_declared(tmp_path):
    """Declaring the exit adds one destination class and nothing else: a CONNECT to an address past loopback is still refused (reply 2) and recorded, a name the zone does not know still gets reply 4."""
    from _doh_servers import DohGateway, FakeDoh

    with FakeDoh({}) as doh, DohGateway("declared", doh, udp="refuse") as gateway:
        servers.declare_exit(gateway.server, servers.EXIT)
        sock, past = _socks5_connect(gateway.port, "8.8.8.8", 443)
        sock.close()
        sock, unknown = _socks5_connect(gateway.port, "nobody.example", 443)
        sock.close()
        sock, echo = _socks5_connect(gateway.port, _hosts()["name4"], 443)
        sock.close()
        refused = list(gateway.refused)
    assert (past, unknown, echo) == (2, 4, 0), (past, unknown, echo)
    assert refused == [("8.8.8.8", 443), ("nobody.example", 443)], refused


def test_the_cell_of_the_slow_doh_that_compares_with_the_stock_browser_behind_the_same_proxy_launches_ours_on_the_name_road():
    """``ours_page`` takes the exit to declare and its default is the exit of the lab (commit 681b2836): the road of ours is the ADDRESS road, where the name never reaches the DoH. The cell
    ``test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_behind_a_proxy_as_retail_does`` (its docstring: ``stock, behind the same proxy``, which sends the name and asks the DoH for nothing; ``ours`` cancels the DoH request of the A question
    at the timeout of mode 3) is about the name road, so it says so: ``exit_ip=None``. Without it ours reached the address, the FakeDoh never saw the question and the case was red (run 50643700903 of the gate-only round)."""
    import ast
    from pathlib import Path

    path = Path(__file__).resolve().parent / "test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_as_retail_in_trr_mode_3_e2e.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    cell = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_behind_a_proxy_as_retail_does")
    launches = [call for call in ast.walk(cell) if isinstance(call, ast.Call) and getattr(call.func, "id", None) == "ours_page"]
    assert len(launches) == 1, "the cell launches ours once"
    declared = {keyword.arg: keyword.value for keyword in launches[0].keywords}
    assert "exit_ip" in declared and isinstance(declared["exit_ip"], ast.Constant) and declared["exit_ip"].value is None, "the cell does not declare the name road of ours (exit_ip=None)"
