"""The doubles of the classes ``refuses-udp-associate`` and ``accepts-udp-associate-returns-no-datagram`` (``_proxy_class_udp_associate``), and the point of ``Proxy`` they need, ``decide_associate``.

* The point: by default it is None and the ``udp`` mode of the road answers the ASSOCIATE as it did before the point existed (reply 0x07 for ``none``, 0x02 for ``none`` with ``names_only``, a relay for ``both``); a class that
  returns a REP refuses with it whatever the mode is, and the record says ``udp_refused`` with ``code``. A value that is not a refusal closes the connection with no reply.
* The class that refuses answers the ASSOCIATE with reply 2 and serves the CONNECT; the class that accepts answers it with reply 0 and a relay address, takes every datagram (any port), records it as ``dropped_class``, and
  sends nothing to any destination and nothing back; the CONNECT is served too. The registry and the cells: the module is registered for both ids with no ``sometimes`` (neither class was seen to answer differently), each id has one
  cell through a SOCKS5 road with the exit policy ``v4first``, the readings against the home line of the road and the UDP against the home whose router drops every datagram.

Loopback only (the IPv4 one). No test sleeps and none asserts a number of seconds: a test that has to know that the proxy did something is told by an event, with a dead-man bound that is never a pace.
"""
from __future__ import annotations

import contextlib
import inspect
import select
import socket
import struct
import threading
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import pytest

import _dualstack_matrix as m
import _dualstack_proxies as px
import _proxy_class_udp_associate as udp
import _proxy_classes as pc
from _servers import LISTEN_QUEUE

pytestmark = pytest.mark.unit

LOOP4 = "127.0.0.1"
#: A socket or a wait that has not finished in this many seconds is stuck, not slow: a bound for a failure, never a pace.
DEAD_MAN = 20.0
#: The ports the catalogue sent a datagram to through the silent gateway: classes/accepts-udp-associate-returns-no-datagram.json, request.ports.
CATALOGUE_PORTS = (443, 3478, 19302)


@contextlib.contextmanager
def running(cls: type, on_record: Optional[Callable[[Dict[str, Any]], None]] = None, **options: Any) -> Iterator[Tuple[Any, List[Dict[str, Any]]]]:
    """A started SOCKS5 proxy of ``cls`` (the IPv4 loopback only, exit policy ``v4``) and the records it wrote; stopped when the block ends, with no thread left."""
    records: List[Dict[str, Any]] = []

    def log(record: Dict[str, Any]) -> None:
        records.append(record)
        if on_record is not None:
            on_record(record)

    config = px.ProxyConfig(name="unit-udp-associate", kind=px.SOCKS5, host=LOOP4, port=0, policy=px.V4, **options)
    proxy = cls(config, lambda name: [(4, LOOP4)], log)
    proxy.start()
    try:
        yield proxy, records
    finally:
        survivors = proxy.stop()
    assert survivors == [], "threads of the proxy outlived its close: %s" % survivors


def read_n(sock: socket.socket, count: int) -> bytes:
    data = b""
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk:
            break
        data += chunk
    return data


def greeted(proxy: Any) -> socket.socket:
    """A client connected to ``proxy`` and past the SOCKS5 greeting (no authentication)."""
    client = socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)
    client.sendall(b"\x05\x01\x00")
    assert read_n(client, 2) == b"\x05\x00"
    return client


def associate(proxy: Any) -> Tuple[socket.socket, bytes]:
    """The greeting and a UDP ASSOCIATE (ATYP 1, 0.0.0.0:0) through ``proxy``: the control socket and the 10 bytes of the reply (fewer when the proxy closes without one)."""
    client = greeted(proxy)
    client.sendall(b"\x05\x03\x00\x01" + bytes(4) + bytes(2))
    return client, read_n(client, 10)


def connect(proxy: Any, port: int) -> Tuple[socket.socket, bytes]:
    """The greeting and a CONNECT to ``LOOP4``:``port`` (ATYP 1) through ``proxy``: the client socket and the 10 bytes of the reply."""
    client = greeted(proxy)
    client.sendall(b"\x05\x01\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", port))
    return client, read_n(client, 10)


@contextlib.contextmanager
def tcp_site() -> Iterator[socket.socket]:
    """A TCP site: a listening socket (the kernel completes the connections; ``accept`` hands them over)."""
    site = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    site.bind((LOOP4, 0))
    site.listen(LISTEN_QUEUE)
    site.settimeout(DEAD_MAN)
    try:
        yield site
    finally:
        site.close()


def serves_a_connect(proxy: Any) -> None:
    """A CONNECT through ``proxy`` to a site of the test is answered with success and reaches the site."""
    with tcp_site() as site:
        client, answer = connect(proxy, site.getsockname()[1])
        with contextlib.closing(client):
            assert answer[:2] == b"\x05\x00", "the CONNECT is served"
            peer, _ = site.accept()
            peer.close()


def records_of(records: List[Dict[str, Any]], command: str) -> List[Dict[str, Any]]:
    return [r for r in records if r["command"] == command]


def refusing_with(code: int) -> type:
    """A class of proxy that refuses every UDP ASSOCIATE with ``code``."""
    class Refusing(px.Proxy):
        def decide_associate(self) -> Optional[int]:
            return code

    return Refusing


# ---------------------------------------------------------------------------------------------------------------------------------------------- the point, and what it does by default

@pytest.mark.parametrize("mode, names_only, reply", [(px.UDP_NONE, False, 0x07), (px.UDP_NONE, True, 0x02), (px.UDP_BOTH, False, 0x00)], ids=["none", "none-names-only", "both"])
def test_by_default_the_udp_mode_of_the_road_answers_the_associate_as_it_did_before_the_point_existed(mode, names_only, reply):
    opened = threading.Event()
    with running(px.Proxy, on_record=lambda r: opened.set() if r.get("outcome") == px.OK and r["command"] == "UDP_ASSOCIATE" else None, udp=mode, names_only=names_only) as (proxy, records):
        assert proxy.decide_associate() is None
        client, answer = associate(proxy)
        with contextlib.closing(client):
            assert len(answer) == 10 and answer[0] == 5 and answer[1] == reply
            if reply:
                assert answer == px.socks5_reply(reply), "a refusal is the plain failure form: all-zero IPv4 address and port"
            else:
                assert opened.wait(DEAD_MAN), "the proxy never recorded the association it accepted"
                assert struct.unpack(">H", answer[8:10])[0] != 0, "the reply of an accepted association names the port of the relay"
    asked = records_of(records, "UDP_ASSOCIATE")
    if reply:
        assert [(r["outcome"], "code" in r) for r in asked] == [(px.UDP_REFUSED, False)], "the record of a refusal by the mode has no code of a class"
    else:
        assert asked[0]["outcome"] == px.OK


def test_the_point_that_decides_an_associate_takes_nothing_and_has_a_docstring():
    point = px.Proxy.decide_associate
    assert list(inspect.signature(point).parameters) == ["self"]
    assert point.__doc__ and len(point.__doc__) > 40, "decide_associate has no docstring"


@pytest.mark.parametrize("mode", [px.UDP_BOTH, px.UDP_NONE])
def test_a_class_that_refuses_an_associate_sends_its_reply_whatever_the_mode_is_and_makes_no_relay(mode):
    with running(refusing_with(5), udp=mode) as (proxy, records):
        client, answer = associate(proxy)
        with contextlib.closing(client):
            assert answer == px.socks5_reply(5)
            assert read_n(client, 1) == b"", "the proxy closes the control connection after the refusal"
    asked = records_of(records, "UDP_ASSOCIATE")
    assert [(r["outcome"], r["code"], r["udp"]) for r in asked] == [(px.UDP_REFUSED, 5, mode)], "one record, the refusal with its code: no association was opened or closed"


@pytest.mark.parametrize("code", [0, 9])
def test_a_class_whose_code_is_not_a_refusal_gets_the_connection_closed_with_no_reply_and_no_record(code):
    with running(refusing_with(code)) as (proxy, records):
        client, answer = associate(proxy)
        with contextlib.closing(client):
            assert answer == b"", "a REP that is not 1 to 8 is never written"
    assert records_of(records, "UDP_ASSOCIATE") == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- the double of each class

@pytest.mark.parametrize("klass, associate_code, forwards", [(udp.REFUSES, udp.REFUSED_REPLY, True), (udp.SILENT, None, False)], ids=["refuses", "silent"])
def test_the_proxy_of_the_module_decides_by_the_class_of_its_configuration(klass, associate_code, forwards):
    with running(udp.PROXY, klass=klass) as (proxy, _records):
        assert proxy.decide_associate() == associate_code
        for host, port, family in (("a.test", 443, None), (LOOP4, 3478, 4), ("::1", 19302, 6)):
            assert proxy.udp_forwards(host, port, family) is forwards, (host, port)


def test_the_proxy_of_the_module_refuses_a_class_that_is_not_one_of_its_two():
    for klass in ("", "exit-changes-inside-session"):
        config = px.ProxyConfig(name="unit-udp-associate", kind=px.SOCKS5, host=LOOP4, port=0, klass=klass)
        with pytest.raises(ValueError, match="no class"):
            udp.PROXY(config, lambda name: [(4, LOOP4)], None)
    with pytest.raises(ValueError, match="no class"):
        udp.road("exit-changes-inside-session")


def test_the_proxy_of_the_module_overrides_the_associate_and_the_datagrams_and_nothing_else_and_has_no_state():
    assert udp.PROXY.__mro__[1] is px.Proxy
    assert [name for name in vars(udp.PROXY) if not name.startswith("__")] == ["decide_associate", "udp_forwards"], "no other point, and no reset_state: the double keeps nothing between its connections"
    assert udp.PROXY.reset_state is px.Proxy.reset_state


def test_the_gateway_that_refuses_the_associate_answers_reply_2_records_it_and_serves_the_connect():
    assert udp.REFUSED_REPLY == 2
    with running(udp.PROXY, udp=px.UDP_NONE, klass=udp.REFUSES) as (proxy, records):
        client, answer = associate(proxy)
        with contextlib.closing(client):
            assert answer == px.socks5_reply(2) == b"\x05\x02\x00\x01" + bytes(6), "REP 2, not allowed by ruleset, and not the 7 that the mode none answers"
        serves_a_connect(proxy)
    asked = records_of(records, "UDP_ASSOCIATE")
    assert [(r["outcome"], r["code"], r["udp"]) for r in asked] == [(px.UDP_REFUSED, 2, px.UDP_NONE)], "the refusal is recorded once, with its code"
    assert [r["outcome"] for r in records_of(records, "CONNECT")] == [px.OK], "the CONNECT is served and recorded as the plain proxy does"


def test_the_gateway_that_accepts_the_associate_takes_every_datagram_on_any_port_and_sends_nothing_anywhere_or_back():
    assert udp.ACCEPTED_REPLY == 0 and udp.DATAGRAMS_RELAYED == 0
    dropped = threading.Semaphore(0)
    with running(udp.PROXY, on_record=lambda r: dropped.release() if r.get("outcome") == px.DROPPED_CLASS else None, udp=px.UDP_BOTH, klass=udp.SILENT) as (proxy, records):
        site = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        site.bind((LOOP4, 0))
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client.bind((LOOP4, 0))
        control, answer = associate(proxy)
        with contextlib.closing(control), contextlib.closing(site), contextlib.closing(client):
            assert answer[:2] == bytes((5, udp.ACCEPTED_REPLY)) and answer[3] == 1, "REP 0 and a relay address"
            relay = (socket.inet_ntoa(answer[4:8]), struct.unpack(">H", answer[8:10])[0])
            ports = CATALOGUE_PORTS + (site.getsockname()[1],)
            for port in ports:
                client.sendto(b"\x00\x00\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", port) + b"ping", relay)
            for _ in ports:
                assert dropped.acquire(timeout=DEAD_MAN), "the proxy never dropped a datagram it was sent"
            for sock in (site, client):
                sock.setblocking(False)
                with pytest.raises(BlockingIOError):
                    sock.recvfrom(65535)
            serves_a_connect(proxy)
    datagrams = records_of(records, "UDP")
    assert sorted((r["outcome"], r["port"]) for r in datagrams) == sorted((px.DROPPED_CLASS, port) for port in ports), "every datagram, on every port, was taken and none was forwarded or delivered"
    assert [r["outcome"] for r in records_of(records, "UDP_ASSOCIATE")][0] == px.OK


# ---------------------------------------------------------------------------------------------------------------------------------------------- the registry, the roads and the cells

def test_the_registry_has_one_module_for_the_two_ids_and_neither_entry_is_pending_or_has_a_sometimes():
    for klass in (udp.REFUSES, udp.SILENT):
        entry = pc.CLASSES[klass]
        assert entry.module == "_proxy_class_udp_associate" and not entry.pending and not entry.note and not entry.sometimes, klass
        assert pc.proxy_class(klass) is udp.PROXY
    assert pc.modules()["_proxy_class_udp_associate"] == (udp.SILENT, udp.REFUSES), "the ids of the module, in the order of the registry"
    assert "_proxy_class_udp_associate" in m.CELL_MODULES


def cell_of(klass: str):
    return next(c for c in udp.cells() if c.road.klass == klass)


def test_the_cell_of_the_gateway_that_refuses_goes_through_a_socks5_road_without_udp_and_is_read_against_the_home_line_of_its_road():
    cell = cell_of(udp.REFUSES)
    r = cell.road
    assert cell.id == "udp-associate-refused" and cell.workload == "dual-only" and cell.checks == ("exit-asked",)
    assert (r.kind, r.policy, r.udp, r.names_only, r.by_name, r.klass, r.where) == ("socks5", "v4first", "none", False, False, udp.REFUSES, m.WHERE_PX)
    assert r.name == "socks5-none-v4first-refuses-udp-associate" and cell.ref_outcome == m.Reference("clipx", "dual-only", road=r), "retail through the same gateway sends the name: nothing to hold"
    assert cell.tls_after_ipv6 and cell.held is None, "the two literals race through the gateway: the site completes the TLS of IPv6 first"
    family, udp_ref = m.road_references(r)
    assert cell.ref_family == m.Reference(family.net, "dual-only") == m.Reference("cli46", "dual-only")
    assert cell.ref_udp == m.Reference(udp_ref.net, "dual-only") == m.Reference("cli46u", "dual-only"), "udp none carries no UDP: the reference of the UDP is the road's own (road_references)"
    assert not m.quic_road(cell.udp_reference) and m.reference_deviations(cell) == [] and m.uncovered_reference_deviations([cell])[0] == []


def test_the_cell_of_the_gateway_that_returns_nothing_is_read_against_the_home_that_has_no_udp_though_its_road_accepts_the_association():
    cell = cell_of(udp.SILENT)
    r = cell.road
    assert cell.id == "udp-associate-silent" and cell.workload == "dual-only" and cell.checks == ("exit-asked",)
    assert (r.kind, r.policy, r.udp, r.names_only, r.by_name, r.klass, r.where) == ("socks5", "v4first", "both", False, False, udp.SILENT, m.WHERE_PX)
    assert r.name == "socks5-both-v4first-accepts-udp-associate-returns-no-datagram" and cell.ref_outcome == m.Reference("clipx", "dual-only", road=r), "retail through the same gateway sends the name: nothing to hold"
    assert cell.tls_after_ipv6 and cell.held is None, "the two literals race through the gateway: the site completes the TLS of IPv6 first"
    family, udp_ref = m.road_references(r)
    assert udp_ref is None, "road_references gives a road with udp both no reference of the UDP of its own: the home line carries UDP, which this relay does not"
    assert cell.ref_family == m.Reference(family.net, "dual-only") == m.Reference("cli46", "dual-only")
    assert cell.ref_udp == m.Reference("cli46u", "dual-only"), "the cell reads the UDP against the home whose router drops every datagram, as the relay does"
    assert not m.quic_road(cell.udp_reference) and m.reference_deviations(cell) == [] and m.uncovered_reference_deviations([cell])[0] == []


def test_the_configuration_of_each_road_carries_its_class_and_its_udp_mode_and_no_other_option():
    configs = {c["name"]: c for c in m.proxy_configs(m.WHERE_PX, LOOP4, ("cert.pem", "key.pem"), 1)}
    for klass, mode in ((udp.REFUSES, "none"), (udp.SILENT, "both")):
        config = configs[udp.road(klass).name]
        parsed = px.ProxyConfig.from_dict(config)
        assert (parsed.kind, parsed.policy, parsed.udp, parsed.klass, parsed.names_only, parsed.also_listen) == ("socks5", "v4first", mode, klass, False, ()), klass
        assert px.proxy_type(klass) is udp.PROXY


class HoldsTheFirstDatagram(px.Proxy):
    """A relay that drops every datagram (each is one record, ``dropped_class``) and holds the first one, before it reads it, until the control connection of its client has ended and the EOF is readable on the side of the double. The wait is for that event, with a dead-man bound that is
    never a pace (``blocked`` keeps what it saw when the bound ran out)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.control: Optional[socket.socket] = None
        self.held = False
        self.blocked: Optional[str] = None

    def _udp_loop(self, control: socket.socket, association: Any) -> None:
        self.control = control
        super()._udp_loop(control, association)

    def udp_forwards(self, host: str, port: int, family: Any) -> bool:
        return False

    def _udp_out(self, association: Any) -> None:
        if not self.held:
            self.held = True
            if not select.select([self.control], [], [], DEAD_MAN)[0]:
                self.blocked = "the control connection of the client did not end in %s s" % DEAD_MAN
        super()._udp_out(association)


def test_the_datagrams_the_relay_already_holds_when_the_control_connection_ends_are_read_and_recorded_before_the_association_closes():
    """RFC 1928 section 7: a datagram that arrived while the association was alive belongs to it. The client sends 4 datagrams and closes the control connection at once; the double is made to be reading the first when the EOF arrives, so that the next turn of its loop finds the EOF and
    the 3 others readable together. A loop that looks at the control connection first and returns at its EOF closes the relay with the 3 unread (it records 1 of the 4); the loop that reads what the relay holds before it returns records all 4. The hold is an event (the EOF readable on the side of
    the double), not a time, so the old loop loses the 3 every run."""
    ports = [1001, 1002, 1003, 1004]
    closed = threading.Event()
    on_record = lambda r: closed.set() if r["command"] == "UDP_ASSOCIATE" and r["outcome"] == px.CLOSED else None
    with running(HoldsTheFirstDatagram, on_record=on_record, udp=px.UDP_BOTH) as (proxy, records):
        client, answer = associate(proxy)
        assert len(answer) == 10 and answer[1] == 0, answer.hex()
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        with contextlib.closing(sender):
            sender.bind((LOOP4, 0))
            for port in ports:
                sender.sendto(b"\x00\x00\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", port) + b"datagram", (socket.inet_ntoa(answer[4:8]), struct.unpack(">H", answer[8:10])[0]))
            client.close()
            assert closed.wait(DEAD_MAN), "blocked: the association was not closed in %s s; the double saw %s" % (DEAD_MAN, proxy.blocked)
    assert proxy.blocked is None, proxy.blocked
    seen = sorted(r["port"] for r in records if r["command"] == "UDP" and r["direction"] == "out" and r["outcome"] == px.DROPPED_CLASS)
    assert seen == ports, "the double recorded the datagrams to %s of the 4 sent to %s before it closed the association" % (seen, ports)
