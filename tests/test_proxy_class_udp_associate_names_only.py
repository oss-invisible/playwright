"""The variant on the road of the gateway that takes names only of the two classes about the SOCKS5 UDP ASSOCIATE (``_proxy_class_udp_associate``): ``refuses-udp-associate`` on the entry ``p5-socks5-a`` and
``accepts-udp-associate-returns-no-datagram`` on the entry ``p5-socks5-b``, two entries that also refuse every CONNECT to an address and accept the name (``classes/refuses-connect-to-address-accepts-name.json``).

* The module has the two cells of the variant after the two of the plain road, each judged on the outcome against retail through the same double (``Cell.ref_outcome``), read against the home of its road (cli4: the exit has
  IPv4 only) and, for the UDP, against the home whose router drops every datagram (cli46u), the declared exception of an exit with one family.
* The road of the variant takes names only, has the exit policy ``v4`` and the UDP mode of its class; the road without the option is the road the plain cells have, unchanged.
* The double on that road answers the ASSOCIATE as its class does (reply 2 and no relay, or reply 0 and every datagram dropped), refuses a CONNECT to an address with reply 2 before the class is asked and tunnels a CONNECT to a name.

Loopback only (the IPv4 one). No test sleeps and none asserts a number of seconds: a test that has to know that the proxy did something is told by an event, with a dead-man bound that is never a pace.
"""
from __future__ import annotations

import contextlib
import socket
import struct
import threading
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import pytest

import _dualstack_matrix as m
import _dualstack_proxies as px
import _proxy_class_udp_associate as udp
from _servers import LISTEN_QUEUE

pytestmark = pytest.mark.unit

LOOP4 = "127.0.0.1"
#: A name the double resolves (to the loopback) and tunnels: the lab's name of a site.
NAME = "dual.test"
#: A socket or a wait that has not finished in this many seconds is stuck, not slow: a bound for a failure, never a pace.
DEAD_MAN = 20.0
KLASSES = (udp.REFUSES, udp.SILENT)
MODE_OF = {udp.REFUSES: px.UDP_NONE, udp.SILENT: px.UDP_BOTH}


@contextlib.contextmanager
def running(cls: type, on_record: Optional[Callable[[Dict[str, Any]], None]] = None, **options: Any) -> Iterator[Tuple[Any, List[Dict[str, Any]]]]:
    """A started SOCKS5 proxy of ``cls`` that takes names only (the IPv4 loopback only, exit policy ``v4``) and the records it wrote; stopped when the block ends, with no thread left."""
    records: List[Dict[str, Any]] = []

    def log(record: Dict[str, Any]) -> None:
        records.append(record)
        if on_record is not None:
            on_record(record)

    config = px.ProxyConfig(name="unit-udp-associate-names-only", kind=px.SOCKS5, host=LOOP4, port=0, policy=px.V4, names_only=True, **options)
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
    """The greeting and a UDP ASSOCIATE (ATYP 1, 0.0.0.0:0) through ``proxy``: the control socket and the 10 bytes of the reply."""
    client = greeted(proxy)
    client.sendall(b"\x05\x03\x00\x01" + bytes(4) + bytes(2))
    return client, read_n(client, 10)


def connect_by_address(proxy: Any, port: int) -> Tuple[socket.socket, bytes]:
    """The greeting and a CONNECT to ``LOOP4``:``port`` by its address (ATYP 1): the client socket and the 10 bytes of the reply."""
    client = greeted(proxy)
    client.sendall(b"\x05\x01\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", port))
    return client, read_n(client, 10)


def connect_by_name(proxy: Any, port: int) -> Tuple[socket.socket, bytes]:
    """The greeting and a CONNECT to ``NAME``:``port`` by its name (ATYP 3): the client socket and the 10 bytes of the reply."""
    client = greeted(proxy)
    client.sendall(b"\x05\x01\x00\x03" + bytes((len(NAME),)) + NAME.encode("ascii") + struct.pack(">H", port))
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


def records_of(records: List[Dict[str, Any]], command: str) -> List[Dict[str, Any]]:
    return [r for r in records if r["command"] == command]


def refuses_an_address_and_tunnels_a_name(proxy: Any, records: List[Dict[str, Any]]) -> None:
    """A CONNECT by address is refused with reply 2 (and recorded as a literal refused, with no dial), and a CONNECT by name reaches the site."""
    with tcp_site() as site:
        port = site.getsockname()[1]
        client, answer = connect_by_address(proxy, port)
        with contextlib.closing(client):
            assert answer == px.socks5_reply(2), "a proxy that takes names only refuses an address with reply 2"
        client, answer = connect_by_name(proxy, port)
        with contextlib.closing(client):
            assert answer[:2] == b"\x05\x00", "the name is tunnelled"
            peer, _ = site.accept()
            peer.close()
    assert [r["outcome"] for r in records_of(records, "CONNECT")] == [px.LITERAL_REFUSED, px.OK], "the address is refused before the class is asked and the name is served, in this order"


def cell_of_the_variant(klass: str):
    return next(c for c in udp.cells() if c.id == udp.NAMES_ONLY_CELL_IDS[klass])


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cells and the roads

def test_the_variant_has_one_cell_for_each_class_after_the_two_cells_of_the_plain_road_and_each_is_in_the_catalogue():
    found = udp.cells()
    assert [c.id for c in found] == [udp.CELL_IDS[udp.REFUSES], udp.CELL_IDS[udp.SILENT], udp.NAMES_ONLY_CELL_IDS[udp.REFUSES], udp.NAMES_ONLY_CELL_IDS[udp.SILENT]]
    assert [c.road.klass for c in found] == [udp.REFUSES, udp.SILENT, udp.REFUSES, udp.SILENT]
    assert udp.NAMES_ONLY_CELL_IDS == {"refuses-udp-associate": "udp-associate-refused-names-only", "accepts-udp-associate-returns-no-datagram": "udp-associate-silent-names-only"}
    assert udp.NAMES_ONLY_ENTRIES == {"refuses-udp-associate": "p5-socks5-a", "accepts-udp-associate-returns-no-datagram": "p5-socks5-b"}
    catalogue = [c.id for c in m.cells_catalogue()]
    assert all(c.id in catalogue for c in found) and len(set(catalogue)) == len(catalogue)


@pytest.mark.parametrize("klass", KLASSES)
def test_the_road_of_the_variant_takes_names_only_with_an_exit_of_one_family_and_the_udp_mode_of_its_class(klass):
    r = udp.road(klass, names_only=True)
    assert udp.NAMES_ONLY_POLICY == px.V4
    assert (r.kind, r.policy, r.udp, r.names_only, r.by_name, r.klass, r.where) == ("socks5", "v4", MODE_OF[klass], True, False, klass, m.WHERE_PX)
    assert r.name == "socks5-%s-v4-names-only-%s" % (MODE_OF[klass], klass) and r != udp.road(klass), "the class and the option are part of the name: it is a proxy of its own"


def test_the_road_without_the_option_is_the_one_of_the_plain_cells_and_a_class_of_another_module_has_no_road():
    for klass in KLASSES:
        plain = udp.road(klass)
        assert plain == udp.road(klass, names_only=False) and (plain.policy, plain.names_only) == ("v4first", False)
    for names_only in (False, True):
        with pytest.raises(ValueError, match="no class"):
            udp.road("exit-changes-inside-session", names_only=names_only)


@pytest.mark.parametrize("klass", KLASSES)
def test_the_cell_of_the_variant_is_judged_against_retail_through_the_same_double_and_read_against_the_home_of_an_exit_with_ipv4_only(klass):
    cell = cell_of_the_variant(klass)
    r = cell.road
    assert r == udp.road(klass, names_only=True) and cell.workload == "dual-only" and cell.checks == ("exit-asked",) and not cell.refusal and cell.unreachable == ()
    assert cell.ref_outcome == m.Reference("clipx", "dual-only", road=r), "retail goes through the same double"
    family, udp_ref = m.road_references(r)
    assert cell.ref_family == m.Reference("cli4", "dual-only") == m.Reference(family.net, "dual-only") and cell.ref_family.road is None
    assert (udp_ref is None) is (klass == udp.SILENT), "road_references gives the relay that accepts no reference of the UDP of its own and the road with no UDP the home that has none"
    assert cell.ref_udp == m.Reference("cli46u", "dual-only") and cell.ref_udp.road is None, "the UDP is read against the home whose router drops every datagram, as the double does"
    assert cell.expect_v6 is m.road_expects_v6(r, family) is False and not m.quic_road(cell.udp_reference)
    assert [slot for slot, _ in m.reference_deviations(cell)] == ["ref_udp"] and m.uncovered_reference_deviations([cell])[0] == [], "the declared exception of an exit with one family"
    windows = m.perimeter(cell, "windows")
    assert cell.windows_home == m.WINDOWS_IPV4_ONLY_HOME and windows.runs and windows.lab_home == "cli4" and windows.skip_slots == (m.UDP,)


@pytest.mark.parametrize("klass", KLASSES)
def test_the_configuration_of_the_road_of_the_variant_carries_the_option_and_the_class_and_builds_the_double_of_the_module(klass):
    r = udp.road(klass, names_only=True)
    configs = {c["name"]: c for c in m.proxy_configs(m.WHERE_PX, LOOP4, ("cert.pem", "key.pem"), 1)}
    parsed = px.ProxyConfig.from_dict(configs[r.name])
    assert (parsed.kind, parsed.policy, parsed.udp, parsed.klass, parsed.names_only, parsed.also_listen) == ("socks5", "v4", MODE_OF[klass], klass, True, ())
    assert px.proxy_type(klass) is udp.PROXY
    assert configs[udp.road(klass).name]["klass"] == klass and "names_only" not in configs[udp.road(klass).name], "the road of the plain cell is another proxy and takes addresses"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the double on the road that takes names only

@pytest.mark.parametrize("mode", [px.UDP_NONE, px.UDP_BOTH])
def test_the_gateway_that_refuses_the_associate_and_takes_names_only_answers_reply_2_as_its_class_with_the_code_recorded_whatever_the_mode_is(mode):
    with running(udp.PROXY, udp=mode, klass=udp.REFUSES) as (proxy, records):
        client, answer = associate(proxy)
        with contextlib.closing(client):
            assert answer == px.socks5_reply(udp.REFUSED_REPLY) == px.socks5_reply(2)
            assert read_n(client, 1) == b"", "no relay: the proxy closes the control connection after the refusal"
        refuses_an_address_and_tunnels_a_name(proxy, records)
    asked = records_of(records, "UDP_ASSOCIATE")
    assert [(r["outcome"], r["code"], r["udp"]) for r in asked] == [(px.UDP_REFUSED, 2, mode)], "the refusal is the class's: it has its code, which the mode none of a proxy that takes names only does not write"


def test_the_gateway_that_accepts_the_associate_and_takes_names_only_takes_every_datagram_and_sends_nothing_anywhere_or_back():
    dropped = threading.Semaphore(0)
    with running(udp.PROXY, on_record=lambda r: dropped.release() if r.get("outcome") == px.DROPPED_CLASS else None, udp=px.UDP_BOTH, klass=udp.SILENT) as (proxy, records):
        site = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        site.bind((LOOP4, 0))
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client.bind((LOOP4, 0))
        control, answer = associate(proxy)
        with contextlib.closing(control), contextlib.closing(site), contextlib.closing(client):
            assert answer[:2] == bytes((5, udp.ACCEPTED_REPLY)) and answer[3] == 1, "REP 0 and a relay address, though the proxy takes names only"
            relay = (socket.inet_ntoa(answer[4:8]), struct.unpack(">H", answer[8:10])[0])
            ports = (443, 3478, site.getsockname()[1])
            for port in ports:
                client.sendto(b"\x00\x00\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", port) + b"ping", relay)
            for _ in ports:
                assert dropped.acquire(timeout=DEAD_MAN), "the proxy never dropped a datagram it was sent"
            for sock in (site, client):
                sock.setblocking(False)
                with pytest.raises(BlockingIOError):
                    sock.recvfrom(65535)
            refuses_an_address_and_tunnels_a_name(proxy, records)
    assert sorted((r["outcome"], r["port"]) for r in records_of(records, "UDP")) == sorted((px.DROPPED_CLASS, port) for port in ports)
    assert [r["outcome"] for r in records_of(records, "UDP_ASSOCIATE")][0] == px.OK


@pytest.mark.parametrize("klass", KLASSES)
def test_the_double_of_either_class_that_takes_names_only_refuses_an_address_with_reply_2_and_tunnels_a_name_without_asking_its_class(klass):
    asked: List[Tuple[Any, ...]] = []

    class Watching(udp.PROXY):
        def decide_connect(self, host: str, port: int, family: Optional[int], order: int):
            asked.append((host, family, order))
            return super().decide_connect(host, port, family, order)

    with running(Watching, udp=MODE_OF[klass], klass=klass) as (proxy, records):
        refuses_an_address_and_tunnels_a_name(proxy, records)
    assert asked == [(NAME, None, 1)], "the CONNECT to the address was refused before the point of the class, and the name is the first CONNECT it was asked"
