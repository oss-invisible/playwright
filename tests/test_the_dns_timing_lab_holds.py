"""The two holds of the DNS-time lab do what the e2e relies on (no browser, loopback only).

The e2e of ``test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py`` reads where a browser puts the time of resolving a new name, and its lab makes two connections wait on purpose:

* the SOCKS5 lab proxy holds the connection it accepted FIRST of the two that ask for the site, until the second one has asked (``LabProxy.hold_first_accepted``);
* the h2 site holds every connection accepted after the first of a pair, before its TLS handshake, until the first has answered its first request (``H2SiteServer.arm_pair``).

The e2e of ``test_connections_are_split_by_top_level_site_behind_a_proxy_e2e.py`` adds three more: the names of the top-level sites (``Lab.new_top_level_url``) and the page the h2 site serves there, the hold of the TLS
handshake of every new connection (``H2SiteServer.hold_handshakes``, off by default), and the round (``top_level_round``) that says on which connection of the site each fetch came.

The e2e of ``test_a_new_name_costs_dns_time_with_no_proxy_linux_e2e.py`` is the fifth arm, ours with no proxy, and holds the answers of a resolver instead: the resolver trap (``ResolverTrap``, with ``zones`` and ``delay_names``) holds every
answer for a name under the zone of the lab, each on a thread of its own, and nothing by default; the tripwire (``DohTripwire``) says what a browser that must not ask a DoH provider asked of one; and the check that the type 65 question is required
of an arm exactly when its retail control asked it (``_missing``, ``https_required``) and that the report names the reference arm.

The e2e of ``test_a_fetch_on_a_connection_already_used_reads_no_dns_time_behind_a_proxy`` (in the first file) makes its pairs in sequence (``sequential_pair``: the second fetch starts when the first has ended) and measures, in one round per arm of two fetches started
together (``pair``), on how many connections of the site they came (``_read_round``, ``_judge_round``).

A hold that held the wrong connection, or none, or for ever, would turn that e2e red or green for no reason, and nobody would know which. Every case below waits for an EVENT with a deadline
(what a client received, what the server recorded) and judges the ORDER of events, never a time: the one sleep of the proxy's hold is replaced by a gate the case opens.
"""
from __future__ import annotations

import ipaddress
import json
import select
import socket
import ssl
import struct
import threading
import time
import urllib.parse
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List, Tuple

import h2.config
import h2.connection
import h2.events
import pytest

import _doh_servers as doh
import _dualstack_proxies as px
import _lab_pki
import _leaks
import _proxy_lab as lab
import test_a_new_name_costs_dns_time_behind_a_proxy_e2e as dns_timing
from _waits import wait_until
from _servers import LISTEN_QUEUE

pytestmark = pytest.mark.unit

LOOP = "127.0.0.1"
#: How long an event may be awaited before a case is red: a bound for a failure message, never a pace (a healthy case ends in a fraction of it).
DEADLINE = 10.0


def pause() -> None:
    time.sleep(0.01)


# ------------------------------------------------------------------------------------------------------------------------------------ the SOCKS5 proxy
class Target:
    """A TCP server the proxy dials: it accepts and keeps what it accepted open."""

    def __init__(self) -> None:
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.bind((LOOP, 0))
        self.listener.listen(LISTEN_QUEUE)
        self.port = self.listener.getsockname()[1]
        self.accepted: List[socket.socket] = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                connection, _peer = self.listener.accept()
            except OSError:
                return
            self.accepted.append(connection)

    def close(self) -> None:
        self.listener.close()
        for connection in self.accepted:
            connection.close()


class Socks5Client:
    """A raw SOCKS5 client: the greeting at once, the CONNECT when told, and the reply read in a thread that says (``replied``) when it arrived."""

    def __init__(self, proxy: lab.LabProxy, order: List[str], name: str) -> None:
        self.sock = socket.create_connection((LOOP, proxy.port), timeout=DEADLINE)
        self.sock.sendall(b"\x05\x01\x00")
        assert px.recv_exact(self.sock, 2) == b"\x05\x00", "the proxy did not take the no-auth method"
        self.replied = threading.Event()
        self.reply = b""
        self._order, self._name = order, name

    def connect(self, port: int) -> None:
        self.sock.sendall(b"\x05\x01\x00\x01" + socket.inet_aton(LOOP) + struct.pack(">H", port))
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            self.reply = px.recv_exact(self.sock, 10)
        except OSError:
            return
        self._order.append(self._name)
        self.replied.set()

    def close(self) -> None:
        self.sock.close()


@pytest.fixture
def proxy():
    config = px.ProxyConfig(name="holds", kind=px.SOCKS5, host=LOOP, udp=px.UDP_NONE)
    started = lab.LabProxy(config, lambda _name: [], None)
    started.start()
    yield started
    started.stop()


@pytest.fixture
def target():
    server = Target()
    yield server
    server.close()


def make_gate(proxy: lab.LabProxy, admitted: bool):
    """The hold of the proxy is a gate the case opens: ``entered`` says a CONNECT is held, ``open`` lets it go (the real hold is one ``time.sleep`` and nothing else).

    ``admit`` lets the hold begin: set from the start, the held thread enters as soon as it is on its way; a case that holds it back sets it when it wants the hold to begin.
    """
    entered, opened, admit = threading.Event(), threading.Event(), threading.Event()
    if admitted:
        admit.set()

    def held(_seconds: float) -> None:
        assert admit.wait(DEADLINE), "the hold was never admitted"
        entered.set()
        assert opened.wait(DEADLINE), "the gate of the hold was never opened"

    proxy._hold_for = held
    return type("Gate", (), {"entered": entered, "open": opened, "admit": admit})


@pytest.fixture
def gate(proxy):
    yield make_gate(proxy, admitted=True)


@pytest.fixture
def late_gate(proxy):
    """A gate whose hold begins only when the case admits it, so the thread that holds the connection accepted first enters after the one accepted second has been answered."""
    made = make_gate(proxy, admitted=False)
    yield made
    made.admit.set()
    made.open.set()


def connects(proxy: lab.LabProxy, port: int) -> List[dict]:
    return [r for r in proxy.records if r.get("command") == "CONNECT" and r.get("port") == port]


def registered(proxy: lab.LabProxy) -> List[Any]:
    with proxy._hold_cv:
        return list(proxy._hold.registered) if proxy._hold is not None else []


def test_the_connection_accepted_first_is_held_until_the_second_connect_arrives(proxy, target, gate):
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04)
    first = Socks5Client(proxy, order, "accepted first")
    second = Socks5Client(proxy, order, "accepted second")
    try:
        second.connect(target.port)                       # the one accepted second asks first, and finds no partner yet
        assert wait_until(lambda: len(registered(proxy)) == 1, DEADLINE, pause), "the first CONNECT did not register"
        assert not second.replied.is_set(), "a CONNECT with no partner must wait for it"
        first.connect(target.port)
        assert gate.entered.wait(DEADLINE), "the connection accepted first was not held"
        assert second.replied.wait(DEADLINE), "the connection accepted second was held as well"
        assert not first.replied.is_set(), "the connection accepted first answered while it was held"
        gate.open.set()
        assert first.replied.wait(DEADLINE), "the connection accepted first never answered"
        assert order == ["accepted second", "accepted first"]
        by_number = {r["accept_no"]: r for r in connects(proxy, target.port)}
        assert sorted(by_number) == [1, 2], "the two connections are numbered in the order they were accepted"
        assert "held_ms" in by_number[1] and "held_ms" not in by_number[2], "the record of the connection accepted first, and only it, carries held_ms: %s" % by_number
    finally:
        first.close()
        second.close()


def the_hold_does_not_depend_on_which_connect_comes_first(proxy, target, gate):
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04)
    first = Socks5Client(proxy, order, "accepted first")
    second = Socks5Client(proxy, order, "accepted second")
    try:
        first.connect(target.port)
        assert wait_until(lambda: len(registered(proxy)) == 1, DEADLINE, pause), "the first CONNECT did not register"
        second.connect(target.port)
        assert second.replied.wait(DEADLINE), "the connection accepted second was held"
        gate.admit.set()                                  # the thread that holds the first may enter before or after the answer to the second: the case waits for it
        assert gate.entered.wait(DEADLINE), "the connection accepted first was not held"
        assert not first.replied.is_set(), "the connection accepted first answered while it was held"
        gate.open.set()
        assert first.replied.wait(DEADLINE)
        assert order == ["accepted second", "accepted first"]
    finally:
        first.close()
        second.close()


def test_the_hold_does_not_depend_on_which_connect_comes_first(proxy, target, gate):
    the_hold_does_not_depend_on_which_connect_comes_first(proxy, target, gate)


def test_the_hold_of_the_connection_accepted_first_may_begin_after_the_second_has_been_answered(proxy, target, late_gate):
    the_hold_does_not_depend_on_which_connect_comes_first(proxy, target, late_gate)


def test_a_hold_of_one_takes_the_first_connect_at_once_and_a_second_one_passes_untouched(proxy, target, gate):
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04, of=1)
    first = Socks5Client(proxy, order, "first")
    second = Socks5Client(proxy, order, "second")
    try:
        first.connect(target.port)
        assert gate.entered.wait(DEADLINE), "the only CONNECT of the hold waited for a partner"
        assert proxy.wait_for_both_connects_recorded(), "the record of the held CONNECT was never reported as written"
        second.connect(target.port)
        assert second.replied.wait(DEADLINE), "a second CONNECT of the arming was held"
        assert not first.replied.is_set(), "the held CONNECT answered while it was held"
        gate.open.set()
        assert first.replied.wait(DEADLINE), "the held CONNECT never answered"
        assert order == ["second", "first"]
        records = connects(proxy, target.port)
        assert [r.get("hold_ms") for r in records].count(40) == 1 and len(records) == 2, records
    finally:
        first.close()
        second.close()


def test_a_proxy_that_is_not_armed_holds_nothing(proxy, target, gate):
    order: List[str] = []
    first = Socks5Client(proxy, order, "accepted first")
    second = Socks5Client(proxy, order, "accepted second")
    try:
        first.connect(target.port)
        second.connect(target.port)
        assert first.replied.wait(DEADLINE) and second.replied.wait(DEADLINE)
        assert not gate.entered.is_set(), "a connection was held with no arming"
        records = connects(proxy, target.port)
        assert len(records) == 2 and not [r for r in records if "held_ms" in r or "accept_no" in r], records
    finally:
        first.close()
        second.close()


def test_a_connect_to_another_port_is_not_held_or_counted(proxy, target, gate):
    other = Target()
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04)
    client = Socks5Client(proxy, order, "other port")
    try:
        client.connect(other.port)
        assert client.replied.wait(DEADLINE), "a CONNECT to a port that is not the armed one waited"
        assert registered(proxy) == [] and not gate.entered.is_set()
    finally:
        client.close()
        other.close()


def test_a_third_connect_of_the_arming_passes_untouched(proxy, target, gate):
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04)
    clients = [Socks5Client(proxy, order, name) for name in ("one", "two", "three")]
    try:
        clients[0].connect(target.port)
        clients[1].connect(target.port)
        assert gate.entered.wait(DEADLINE) and clients[1].replied.wait(DEADLINE)
        gate.open.set()
        assert clients[0].replied.wait(DEADLINE)
        clients[2].connect(target.port)
        assert clients[2].replied.wait(DEADLINE), "a CONNECT after the pair was held"
        third = [r for r in connects(proxy, target.port) if r.get("accept_no") not in (1, 2)]
        assert len(third) == 1 and "held_ms" not in third[0] and "accept_no" not in third[0], third
    finally:
        for client in clients:
            client.close()


def test_a_connect_with_no_partner_in_the_guard_goes_on_unheld_and_says_alone(proxy, target, gate, monkeypatch):
    monkeypatch.setattr(lab, "HOLD_GUARD_S", 0.05)       # the guard is the deadline of the failure path: a short one makes the path run
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04)
    client = Socks5Client(proxy, order, "alone")
    try:
        client.connect(target.port)
        assert client.replied.wait(DEADLINE), "a CONNECT with no partner never went on"
        (record,) = connects(proxy, target.port)
        assert record["hold"] == "alone" and "held_ms" not in record and not gate.entered.is_set(), record
    finally:
        client.close()


def test_disarming_lets_a_waiting_connect_go_on(proxy, target, gate):
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04)
    client = Socks5Client(proxy, order, "waiting")
    try:
        client.connect(target.port)
        assert wait_until(lambda: len(registered(proxy)) == 1, DEADLINE, pause), "the CONNECT did not register"
        proxy.disarm_hold()
        assert client.replied.wait(DEADLINE), "a CONNECT that waited for a partner was not released by the disarming"
        (record,) = connects(proxy, target.port)
        assert record["hold"] == "disarmed" and "held_ms" not in record, record
    finally:
        client.close()


def test_the_record_of_the_held_connect_is_written_before_its_hold_and_carries_its_mark(proxy, target, gate):
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04)
    first = Socks5Client(proxy, order, "accepted first")
    second = Socks5Client(proxy, order, "accepted second")
    try:
        first.connect(target.port)
        assert wait_until(lambda: len(registered(proxy)) == 1, DEADLINE, pause), "the first CONNECT did not register"
        second.connect(target.port)
        assert gate.entered.wait(DEADLINE), "the connection accepted first was not held"
        assert not first.replied.is_set(), "the connection accepted first answered while it was held"
        held = [r for r in connects(proxy, target.port) if r.get("accept_no") == 1]
        assert len(held) == 1, "the record of the held CONNECT is not in the proxy's records while the hold runs: %s" % proxy.records
        assert held[0].get("hold_ms") == 40 and "held_ms" not in held[0], "the record of the held CONNECT, while it is held, carries the planned hold and not the measured one: %s" % held[0]
        assert "hold_ms" not in [r for r in connects(proxy, target.port) if r.get("accept_no") == 2][0], "only the held CONNECT carries the mark"
        gate.open.set()
        assert first.replied.wait(DEADLINE), "the connection accepted first never answered"
        assert wait_until(lambda: "held_ms" in held[0], DEADLINE, pause), "the measured hold was not added to the record of the held CONNECT: %s" % held[0]
        assert held[0] is [r for r in proxy.records if r.get("accept_no") == 1][0], "the measured hold is in another record than the one the proxy kept"
    finally:
        first.close()
        second.close()


def test_the_records_of_both_connects_of_the_hold_are_waited_for_and_found_after_the_disarming(proxy, target, gate):
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04)
    first = Socks5Client(proxy, order, "accepted first")
    second = Socks5Client(proxy, order, "accepted second")
    try:
        first.connect(target.port)
        assert wait_until(lambda: len(registered(proxy)) == 1, DEADLINE, pause), "the first CONNECT did not register"
        second.connect(target.port)
        assert wait_until(lambda: len(registered(proxy)) == 2, DEADLINE, pause), "the second CONNECT did not register"
        proxy.disarm_hold()                                            # the arming ends, and the event of the arming must outlive it: the count of a visit may come after
        assert proxy.wait_for_both_connects_recorded(), "the two records were never reported as written"
        assert sorted(r["accept_no"] for r in connects(proxy, target.port)) == [1, 2], "the wait ended before both records were written: %s" % proxy.records
        gate.open.set()
    finally:
        first.close()
        second.close()


def test_the_wait_for_the_records_says_false_when_only_one_connect_came(proxy, target, gate, monkeypatch):
    monkeypatch.setattr(lab, "HOLD_GUARD_S", 0.05)       # the guard is the deadline of the failure path: a short one makes the path run
    order: List[str] = []
    proxy.hold_first_accepted(target.port, 0.04)
    client = Socks5Client(proxy, order, "alone")
    try:
        client.connect(target.port)
        assert client.replied.wait(DEADLINE), "a CONNECT with no partner never went on"
        assert proxy.wait_for_both_connects_recorded() is False, "one CONNECT made the pair complete"
    finally:
        client.close()


def test_the_wait_for_the_records_says_false_when_nothing_was_armed(proxy, monkeypatch):
    monkeypatch.setattr(lab, "HOLD_GUARD_S", 0.05)
    assert proxy.wait_for_both_connects_recorded() is False


# ------------------------------------------------------------------------------------------------------------------------------------ the h2 site
@pytest.fixture
def ca(tmp_path: Path):
    return _lab_pki.LabCa(tmp_path, "holds CA")


@pytest.fixture
def site(ca):
    server = lab.H2SiteServer(ca)
    yield server
    server.close()


def tls_client_context(ca: _lab_pki.LabCa) -> ssl.SSLContext:
    context = ssl.create_default_context(cafile=str(ca.ca_pem))
    context.set_alpn_protocols(["h2"])
    return context


class H2Client:
    """A TLS client of the site that speaks HTTP/2: ``connect`` makes the handshake (it returns when the server completed it), ``get`` sends a request and returns what the server answered."""

    def __init__(self, ca: _lab_pki.LabCa, site: lab.H2SiteServer, name: str) -> None:
        self.context, self.site, self.name = tls_client_context(ca), site, name
        self.tls: Any = None
        self.connected = threading.Event()
        self.connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True, header_encoding="utf-8"))

    def connect(self) -> None:
        raw = socket.create_connection((LOOP, self.site.port), timeout=DEADLINE)
        self.tls = self.context.wrap_socket(raw, server_hostname=self.name)
        assert self.tls.selected_alpn_protocol() == "h2"
        self.connection.initiate_connection()
        self.tls.sendall(self.connection.data_to_send())
        self.connected.set()

    def connect_in_a_thread(self) -> None:
        threading.Thread(target=self.connect, daemon=True).start()

    def get(self, path: str) -> Tuple[str, bytes, dict]:
        stream = self.connection.get_next_available_stream_id()
        self.connection.send_headers(stream, [(":method", "GET"), (":path", path), (":authority", "%s:%d" % (self.name, self.site.port)), (":scheme", "https")], end_stream=True)
        self.tls.sendall(self.connection.data_to_send())
        headers: dict = {}
        body = b""
        while True:
            data = self.tls.recv(65536)
            assert data, "the site closed before it answered"
            for event in self.connection.receive_data(data):
                if isinstance(event, h2.events.ResponseReceived):
                    headers = dict(event.headers)
                elif isinstance(event, h2.events.DataReceived):
                    body += event.data
                    self.connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                elif isinstance(event, h2.events.StreamEnded):
                    self.tls.sendall(self.connection.data_to_send())
                    return headers[":status"], body, headers
            self.tls.sendall(self.connection.data_to_send())

    def close(self) -> None:
        if self.tls is not None:
            self.tls.close()


def new_name(site: lab.H2SiteServer, label: str) -> str:
    name = "%s.%s" % (label, lab.ZONE)
    site.add_name(name)
    return name


def connection_records(site: lab.H2SiteServer) -> dict:
    return {r["conn"]: r for r in site.connections}


def wait_for_connection(site: lab.H2SiteServer, number: int) -> None:
    assert wait_until(lambda: number in connection_records(site), DEADLINE, pause), "the site never took connection %d: %s" % (number, site.connections)


def test_a_connection_after_the_first_waits_for_its_answer_before_the_handshake(ca, site):
    name = new_name(site, "pair")
    site.arm_pair()
    first, second = H2Client(ca, site, name), H2Client(ca, site, name)
    try:
        first.connect()
        second.connect_in_a_thread()
        wait_for_connection(site, 2)
        assert wait_until(lambda: connection_records(site)[2]["waited"], DEADLINE, pause), "the second connection did not wait: %s" % site.connections
        assert not second.connected.is_set() and ("handshake", 2) not in site.events, "the handshake of the second connection ran before the first had answered: %s" % site.events
        status, body, _headers = first.get("/x?1")
        assert (status, body) == ("200", b"x")
        assert second.connected.wait(DEADLINE), "the second connection never completed its handshake: %s" % site.events
        assert wait_until(lambda: ("handshake", 2) in site.events, DEADLINE, pause), "the site never recorded the handshake of the second connection: %s" % site.events
        assert site.events.index(("answered", 1)) < site.events.index(("handshake", 2)), site.events
        assert connection_records(site)[1]["waited"] is False and connection_records(site)[2]["waited"] is True
    finally:
        first.close()
        second.close()


def test_a_connection_accepted_after_the_first_has_answered_is_not_held(ca, site):
    name = new_name(site, "late")
    site.arm_pair()
    first, second = H2Client(ca, site, name), H2Client(ca, site, name)
    try:
        first.connect()
        assert first.get("/x?1")[0] == "200"
        assert wait_until(lambda: ("answered", 1) in site.events, DEADLINE, pause), site.events
        second.connect()
        assert second.connected.is_set(), "a connection accepted after the first had answered was held"
        wait_for_connection(site, 2)
        assert connection_records(site)[2]["waited"] is False, site.connections
    finally:
        first.close()
        second.close()


def test_a_site_that_is_not_armed_holds_nothing(ca, site):
    name = new_name(site, "free")
    clients = [H2Client(ca, site, name) for _ in range(2)]
    try:
        for client in clients:
            client.connect()
        assert all(not r["waited"] for r in site.connections), site.connections
    finally:
        for client in clients:
            client.close()


def test_the_streams_are_recorded_with_their_connection_and_their_order(ca, site):
    name = new_name(site, "streams")
    client = H2Client(ca, site, name)
    try:
        client.connect()
        client.get("/x?1")
        client.get("/x?2")
        assert [(s["conn"], s["host"], s["path"], s["order"]) for s in site.streams_of(name)] == [(1, name, "/x?1", 0), (1, name, "/x?2", 1)]
        assert site.streams_of("another." + lab.ZONE) == []
    finally:
        client.close()


def test_the_answer_has_the_body_and_the_headers_of_the_h1_site(ca, site):
    name = new_name(site, "answer")
    client = H2Client(ca, site, name)
    try:
        client.connect()
        status, body, headers = client.get("/x")
        assert (status, body) == ("200", b"x")
        for key, value in (("access-control-allow-origin", "*"), ("timing-allow-origin", "*"), ("cache-control", "no-store"), ("content-type", "text/plain"), ("content-length", "1")):
            assert headers.get(key) == value, headers
    finally:
        client.close()


def test_a_name_gets_the_certificate_of_that_name_only(ca, site):
    one, other = new_name(site, "one"), new_name(site, "other")
    for name, not_name in ((one, other), (other, one)):
        client = H2Client(ca, site, name)
        try:
            client.connect()
            names = [value for kind, value in client.tls.getpeercert()["subjectAltName"] if kind == "DNS"]
            assert names == [name] and not_name not in names, names
        finally:
            client.close()


# ------------------------------------------------------------------------------------------------------------------------------------ the top-level names, the page and the hold of the handshake
@pytest.fixture
def the_lab(tmp_path: Path):
    made = lab.Lab(tmp_path)
    yield made
    made.close()


def answer_of(made: lab.Lab, name: str, qtype: int) -> Tuple[int, List[bytes]]:
    """What the FakeDoh of the lab answers to a question: the rcode and the number of answers (read by a parser of the test's own)."""
    reply = doh.answer_for(made.doh.names, doh.parse_query(doh.encode_query(name, qtype)))
    _ident, flags, _qd, answers, _ns, _ar = struct.unpack("!6H", reply[:12])
    return flags & 0xF, [b""] * answers


def test_a_top_level_name_is_outside_the_zone_and_resolves_at_the_doh_and_at_the_lab_proxies(the_lab):
    urls = [the_lab.new_top_level_url() for _ in range(2)]
    assert urls[0] != urls[1], "two top-level URLs are the same site"
    for url in urls:
        name = lab.host_of(url)
        assert url == "https://%s:%d/" % (name, the_lab.h2_site.port), url
        assert name.endswith("." + lab.TOP_LEVEL_SUFFIX) and name.count(".") == 1, "a top-level name is one label under the suffix, a site of its own: %s" % name
        assert not name.endswith("." + lab.ZONE), "a top-level name is outside the zone: %s" % name
        assert answer_of(the_lab, name, doh.QTYPE_A) == (0, [b""]), "the FakeDoh does not answer the A question of %s" % name
        assert answer_of(the_lab, "_%d._https.%s" % (the_lab.h2_site.port, name), doh.QTYPE_HTTPS)[0] == 0, "the FakeDoh gives the HTTPS question of %s no NOERROR" % name
        assert the_lab.resolve(name) == [(4, "127.0.0.1")], "the lab proxies do not resolve %s" % name
    assert the_lab.resolve("never-made." + lab.TOP_LEVEL_SUFFIX) == [], "the lab proxies resolve a top-level name nobody made"
    assert answer_of(the_lab, "never-made." + lab.TOP_LEVEL_SUFFIX, doh.QTYPE_A)[0] != 0


def test_the_h2_site_serves_the_page_at_the_root_of_a_top_level_name_with_its_certificate_and_x_elsewhere(the_lab):
    name = lab.host_of(the_lab.new_top_level_url())
    client = H2Client(the_lab.ca, the_lab.h2_site, name)
    try:
        client.connect()                 # the handshake is checked against the lab CA and the name: the site must hold the certificate of this name
        names = [value for kind, value in client.tls.getpeercert()["subjectAltName"] if kind == "DNS"]
        assert names == [name], names
        status, body, headers = client.get("/")
        assert (status, body) == ("200", lab.PAGE.encode()), "the root of a top-level name is not the page of the lab"
        assert headers["content-type"] == "text/html; charset=utf-8" and headers["content-length"] == str(len(body)), headers
        for path in ("/x", "/x?1", "/?1", "/index.html"):
            status, body, headers = client.get(path)
            assert (status, body, headers["content-type"], headers["content-length"]) == ("200", b"x", "text/plain", "1"), (path, body, headers)
        assert [s["path"] for s in the_lab.h2_site.streams_of(name)] == ["/", "/x", "/x?1", "/?1", "/index.html"]
    finally:
        client.close()


def test_a_new_connection_waits_for_the_gate_before_its_handshake_while_the_hold_is_on(ca, site):
    entered, opened = threading.Event(), threading.Event()

    def held(_seconds: float) -> None:
        entered.set()
        assert opened.wait(DEADLINE), "the gate of the hold was never opened"

    site._hold_handshake = held          # the hold itself is one time.sleep and nothing else; the case holds on an event instead
    site.hold_handshakes(0.04)
    client = H2Client(ca, site, new_name(site, "slow"))
    try:
        client.connect_in_a_thread()
        assert entered.wait(DEADLINE), "the new connection was not held"
        wait_for_connection(site, 1)
        assert not client.connected.is_set() and ("handshake", 1) not in site.events, "the handshake ran while the connection was held: %s" % site.events
        assert connection_records(site)[1]["hold_ms"] == 40, site.connections
        opened.set()
        assert client.connected.wait(DEADLINE), "the connection never completed its handshake after the gate was opened: %s" % site.events
        assert wait_until(lambda: ("handshake", 1) in site.events, DEADLINE, pause), site.events
    finally:
        opened.set()
        client.close()


def test_the_handshake_is_held_only_while_the_hold_is_on_and_not_by_default(ca, site):
    seconds: List[float] = []
    site._hold_handshake = seconds.append
    name = new_name(site, "off")
    clients = [H2Client(ca, site, name) for _ in range(3)]
    try:
        clients[0].connect()
        assert seconds == [], "a connection was held with no hold armed"
        site.hold_handshakes(0.04)
        clients[1].connect()
        assert seconds == [0.04], "a connection was not held while the hold was on"
        site.hold_handshakes(0)
        clients[2].connect()
        assert seconds == [0.04], "a connection was held after the hold ended"
        records = connection_records(site)
        assert ["hold_ms" in records[n] for n in (1, 2, 3)] == [False, True, False], site.connections
    finally:
        for client in clients:
            client.close()


def test_handshakes_held_holds_while_its_block_runs_and_no_longer_after_it(site):
    seconds: List[float] = []
    site._hold_handshake = seconds.append
    with lab.handshakes_held(SimpleNamespace(h2_site=site), 0.04):
        assert site._handshake_hold_s == 0.04
    assert site._handshake_hold_s == 0
    with pytest.raises(RuntimeError):
        with lab.handshakes_held(SimpleNamespace(h2_site=site), 0.04):
            raise RuntimeError("the block failed")
    assert site._handshake_hold_s == 0, "the hold was left on by a block that failed"


class FakeBrowser:
    """The page of a browser that fetches through the h2 site over HTTP/2 itself: ``goto`` takes it to a top-level page, ``evaluate`` answers the two calls of the page of the lab (``__visit``, ``__read``).
    With ``split`` it keeps a connection per top-level page (a browser that partitions its connections by site), without it one connection for all (a browser that does not); ``fail`` makes every fetch fail."""

    def __init__(self, made: lab.Lab, split: bool, fail: bool = False) -> None:
        self.made, self.split, self.fail = made, split, fail
        self.visited: List[str] = []
        self.clients: dict = {}
        self.reads: dict = {}

    def goto(self, url: str) -> None:
        self.visited.append(url)
        self.reads = {}

    def evaluate(self, expression: str) -> Any:
        call, argument = expression.split("(", 1)
        url = json.loads(argument[:-1])
        if call == "window.__read":
            return self.reads.get(url)
        assert call == "window.__visit", expression
        if self.fail:
            self.reads[url] = {"error": "TypeError: NetworkError when attempting to fetch resource.", "timing": None}
            return True
        parts = urllib.parse.urlsplit(url)
        key = self.visited[-1] if self.split else "all"
        if key not in self.clients:
            self.clients[key] = H2Client(self.made.ca, self.made.h2_site, parts.hostname)
            self.clients[key].connect()
        self.clients[key].get(parts.path + "?" + parts.query)
        self.reads[url] = {"timing": {"gap": 0.0, "dns": 0.0, "connect": 0.0}}
        return True

    def close(self) -> None:
        for client in self.clients.values():
            client.close()


@pytest.mark.parametrize("split, same_connection", ((False, True), (True, False)))
def test_a_round_says_on_which_connection_of_the_site_each_fetch_came(the_lab, split, same_connection):
    browser = FakeBrowser(the_lab, split)
    tops = (the_lab.new_top_level_url(), the_lab.new_top_level_url())
    try:
        round_ = lab.top_level_round(the_lab, browser.evaluate, pause, browser.goto, tops)
    finally:
        browser.close()
    assert browser.visited == list(tops), "the round did not load the two top-level pages, in order: %s" % browser.visited
    assert round_["problems"] == [], round_
    first, second = round_["fetches"]
    assert (first["path"], second["path"]) == ("/x?1", "/x?2") and first["streams"] == second["streams"] == 1, round_
    assert (first["conn"] == second["conn"]) is same_connection and None not in (first["conn"], second["conn"]), "the connections the site recorded: %s" % round_
    assert (first["gap"], first["dns"], first["connect"]) == (0.0, 0.0, 0.0), "the numbers the page read are in the fetch: %s" % round_
    assert round_["name"].endswith("." + lab.ZONE) and round_["name"] not in [lab.host_of(top) for top in tops], "the fetched name is a third-party name of the zone, not a top-level site: %s" % round_


def test_a_round_says_whether_the_connection_of_each_fetch_was_open_before_the_request(the_lab):
    """``accepted_ms`` is the accept of the connection against the moment of the request (negative: accepted before it), ``earlier_streams`` the streams on the connection before the stream of the fetch, ``proxy`` the CONNECTs to the site since the round began."""
    browser = FakeBrowser(the_lab, split=False)
    tops = (the_lab.new_top_level_url(), the_lab.new_top_level_url())
    before = len(the_lab.proxy_log)
    the_lab.proxy_log.append({"command": "CONNECT", "port": the_lab.h2_site.port, "target": "before-the-round.test", "outcome": "ok", "at": time.perf_counter()})
    visits = []

    def evaluate(script):
        if script.startswith("window.__visit(") and not visits:       # a lab proxy records a CONNECT to the site, and one to another port, while the first fetch is asked for
            visits.append(script)
            the_lab.proxy_log.append({"command": "CONNECT", "port": the_lab.h2_site.port, "target": "in-the-round.test", "outcome": "ok", "at": time.perf_counter()})
            the_lab.proxy_log.append({"command": "CONNECT", "port": the_lab.h2_site.port + 1, "target": "elsewhere.test", "outcome": "ok", "at": time.perf_counter()})
        return browser.evaluate(script)

    try:
        round_ = lab.top_level_round(the_lab, evaluate, pause, browser.goto, tops)
    finally:
        browser.close()
        del the_lab.proxy_log[before:]
    first, second = round_["fetches"]
    assert round_["problems"] == [] and first["conn"] == second["conn"], "the fake browser keeps one connection: %s" % round_
    assert first["accepted_ms"] is not None and first["accepted_ms"] > 0, "the connection of the first fetch was accepted after its request: %s" % first
    assert second["accepted_ms"] is not None and second["accepted_ms"] < 0, "the second fetch came on a connection accepted before its request: %s" % second
    assert first["earlier_streams"] == [] and second["earlier_streams"] == ["%s /x?1" % round_["name"]], round_["fetches"]
    for fetch in (first, second):
        assert [(r["target"], r["outcome"]) for r in fetch["proxy"]] == [("in-the-round.test", "ok")], "only the CONNECT to the site made since the round began is the round's: %s" % fetch
    assert first["proxy"][0]["ms"] > 0 > second["proxy"][0]["ms"], "against the request of each fetch: after the first one, before the second: %s" % round_["fetches"]


def test_a_record_of_a_lab_proxy_with_no_time_is_a_problem_of_the_lab(the_lab):
    browser = FakeBrowser(the_lab, split=False)
    tops = (the_lab.new_top_level_url(), the_lab.new_top_level_url())
    before = len(the_lab.proxy_log)

    def evaluate(script):
        if script.startswith("window.__visit("):
            the_lab.proxy_log.append({"command": "CONNECT", "port": the_lab.h2_site.port, "target": "no-time.test", "outcome": "ok"})
        return browser.evaluate(script)

    try:
        round_ = lab.top_level_round(the_lab, evaluate, pause, browser.goto, tops)
    finally:
        browser.close()
        del the_lab.proxy_log[before:]
    assert any("no time" in p for p in round_["problems"]) and all(f["proxy"] == [] for f in round_["fetches"]), round_


def test_a_round_in_which_a_fetch_fails_names_the_lab_problem_and_does_not_raise(the_lab):
    browser = FakeBrowser(the_lab, split=True, fail=True)
    tops = (the_lab.new_top_level_url(), the_lab.new_top_level_url())
    round_ = lab.top_level_round(the_lab, browser.evaluate, pause, browser.goto, tops)
    assert len(round_["problems"]) == 4 and sum("failed" in p for p in round_["problems"]) == 2, "a failed fetch and the stream the site never recorded for it are each said: %s" % round_["problems"]
    assert all("error" in fetch and fetch["conn"] is None and fetch["streams"] == 0 for fetch in round_["fetches"]), round_


# ------------------------------------------------------------------------------------------------------------------------------------ the resolver trap of the arm with no proxy
ZONE = lab.ZONE


class Held:
    """The hold of a trap is a gate the case opens: ``seconds`` lists the holds that have begun (one per answer), ``open`` lets them all go (the real hold is one ``time.sleep`` and nothing else)."""

    def __init__(self, trap: _leaks.ResolverTrap) -> None:
        self.seconds: List[float] = []
        self.open = threading.Event()
        self._lock = threading.Lock()
        trap._hold_for = self._held

    def _held(self, seconds: float) -> None:
        with self._lock:
            self.seconds.append(seconds)
        assert self.open.wait(DEADLINE), "the gate of the hold was never opened"

    def begun(self, count: int) -> bool:
        with self._lock:
            return len(self.seconds) >= count


def make_trap(answers: Any = None, **kwargs: Any) -> _leaks.ResolverTrap:
    return _leaks.ResolverTrap(answers, port=0, rewrite_resolv_conf=False, owner_of=lambda protocol, peer: None, **kwargs)


class Asker:
    """One UDP question from this process to the trap: ``read(wait)`` is what came back, or None."""

    def __init__(self, trap: _leaks.ResolverTrap, name: str, qtype: int = doh.QTYPE_A) -> None:
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.sendto(doh.encode_query(name, qtype), (LOOP, trap.port))

    def arrived(self) -> bool:
        """Whether an answer is there now (no wait)."""
        return bool(select.select([self.socket], [], [], 0)[0])

    def read(self) -> Tuple[int, List[str]]:
        """``(rcode, the IPv4 addresses of the answer)``, waiting for it up to the deadline."""
        self.socket.settimeout(DEADLINE)
        reply = self.socket.recv(4096)
        self.socket.close()
        _ident, flags, _qd, count, _ns, _ar = struct.unpack("!6H", reply[:12])
        addresses = [socket.inet_ntoa(reply[len(reply) - 4 * (count - n):][:4]) for n in range(count)] if count else []
        return flags & 0xF, addresses


def test_an_answer_for_a_name_under_a_delayed_zone_is_held_until_the_hold_ends_and_then_sent():
    with make_trap(zones={ZONE: LOOP}, delay_names={ZONE: 0.06}) as trap:
        held = Held(trap)
        asker = Asker(trap, "n1234." + ZONE)
        assert wait_until(lambda: held.begun(1), DEADLINE, pause), "the answer was not held"
        assert held.seconds == [0.06], "the hold is the delay of the zone: %s" % held.seconds
        assert not asker.arrived(), "the answer was sent while it was held"
        held.open.set()
        assert asker.read() == (doh.RCODE_OK, [LOOP])


def test_the_a_the_aaaa_and_the_https_answers_of_one_lookup_are_held_together_not_one_after_the_other():
    with make_trap(zones={ZONE: LOOP}, delay_names={ZONE: 0.06}) as trap:
        held = Held(trap)
        name = "n5678." + ZONE
        askers = [Asker(trap, name, doh.QTYPE_A), Asker(trap, name, doh.QTYPE_AAAA), Asker(trap, "_443._https." + name, doh.QTYPE_HTTPS)]
        assert wait_until(lambda: held.begun(3), DEADLINE, pause), "the three answers are not held at once: %s" % held.seconds
        assert [a.arrived() for a in askers] == [False] * 3
        held.open.set()
        replies = [a.read() for a in askers]
        assert replies == [(doh.RCODE_OK, [LOOP]), (doh.RCODE_OK, []), (doh.RCODE_OK, [])], "A answers, AAAA and HTTPS are known names with no data of that type: %s" % replies


def test_a_name_outside_the_delayed_zone_is_answered_at_once_and_the_boundary_is_a_label():
    with make_trap({"outside.test": "127.0.0.2"}, zones={ZONE: LOOP}, delay_names={ZONE: 0.06}) as trap:
        held = Held(trap)
        assert Asker(trap, "outside.test").read() == (doh.RCODE_OK, ["127.0.0.2"])
        assert Asker(trap, "x" + ZONE).read() == (doh.RCODE_REFUSED, []), "a name that only ends with the text of the zone is not under it"
        assert held.seconds == [], "a name outside the zone was held: %s" % held.seconds
        held.open.set()


def test_nothing_is_held_when_no_delay_is_given_and_a_zone_alone_only_answers():
    with make_trap({"known.test": "127.0.0.3"}, zones={ZONE: LOOP}) as trap:
        held = Held(trap)
        assert Asker(trap, "n9." + ZONE).read() == (doh.RCODE_OK, [LOOP])
        assert Asker(trap, "known.test").read() == (doh.RCODE_OK, ["127.0.0.3"])
        assert Asker(trap, "unknown.test").read() == (doh.RCODE_REFUSED, [])
        assert held.seconds == [], "an answer was held with no delay given: %s" % held.seconds
        held.open.set()


def test_a_trap_with_neither_option_answers_and_refuses_as_it_did():
    with make_trap({"known.test": "127.0.0.3"}) as trap:
        held = Held(trap)
        assert Asker(trap, "known.test").read() == (doh.RCODE_OK, ["127.0.0.3"])
        assert Asker(trap, "n9." + ZONE).read() == (doh.RCODE_REFUSED, []), "no zone is answered unless it is given"
        assert trap.zones == {} and trap.delay_names == {} and held.seconds == []
        held.open.set()


def test_the_zone_answers_every_name_under_it_the_zone_itself_and_nothing_else():
    with make_trap(zones={ZONE: LOOP}) as trap:
        assert Asker(trap, ZONE).read() == (doh.RCODE_OK, [LOOP])
        assert Asker(trap, "a.b." + ZONE).read() == (doh.RCODE_OK, [LOOP])
        assert Asker(trap, "_9._https.n1." + ZONE, doh.QTYPE_HTTPS).read() == (doh.RCODE_OK, []), "the HTTPS question of a name is NOERROR with no data, as the FakeDoh answers it"
        assert Asker(trap, "other.test").read() == (doh.RCODE_REFUSED, [])
        assert trap.names() == sorted({ZONE, "a.b." + ZONE, "_9._https.n1." + ZONE, "other.test"}), "every question is counted, held or not, answered or refused"


def test_an_answer_over_tcp_is_held_as_well():
    with make_trap(zones={ZONE: LOOP}, delay_names={ZONE: 0.06}) as trap:
        held = Held(trap)
        with socket.create_connection((LOOP, trap.port), timeout=DEADLINE) as connection:
            query = doh.encode_query("n42." + ZONE)
            connection.sendall(struct.pack("!H", len(query)) + query)
            assert wait_until(lambda: held.begun(1), DEADLINE, pause), "the answer over TCP was not held"
            assert not select.select([connection], [], [], 0)[0], "the answer over TCP was sent while it was held"
            held.open.set()
            size = struct.unpack("!H", connection.recv(2))[0]
            reply = connection.recv(size)
        assert struct.unpack("!6H", reply[:12])[3] == 1 and reply[-4:] == socket.inet_aton(LOOP)



def https_rdata_of(reply: bytes) -> bytes:
    """The rdata of the one answer record of a response to a question whose name is a pointer to the question (``build_response``)."""
    _ident, _flags, _qd, count, _ns, _ar = struct.unpack("!6H", reply[:12])
    assert count == 1, "one answer record expected, got %d" % count
    end = 12
    while reply[end]:
        end += 1 + reply[end]
    end += 1 + 4
    _pointer, _rtype, _rclass, _ttl, length = struct.unpack("!HHHIH", reply[end:end + 12])
    return reply[end + 12:end + 12 + length]


def ask_over_udp(trap: _leaks.ResolverTrap, name: str, qtype: int) -> bytes:
    asker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        asker.settimeout(DEADLINE)
        asker.sendto(doh.encode_query(name, qtype), (LOOP, trap.port))
        return asker.recv(4096)
    finally:
        asker.close()


def test_the_resolver_trap_answers_the_names_of_the_connectivity_service_as_a_real_network_does():
    """The HTTPS record of the check name is answered with the record of the lab's DoH, and the A and the AAAA of the address name with an address; each question is counted. A REFUSED for the first turns DNS_HTTPS off
    (``NetworkConnectivityService::OnLookupComplete``) and with it the HTTPS question of every channel (``canUseHTTPSRRonNetwork``)."""
    check, address = lab.CONNECTIVITY_CHECK_NAME, "example.org"
    expected_https = lab.CONNECTIVITY_CHECK_RDATA
    with make_trap() as trap:
        https = ask_over_udp(trap, check, doh.QTYPE_HTTPS)
        a = ask_over_udp(trap, address, doh.QTYPE_A)
        aaaa = ask_over_udp(trap, address, doh.QTYPE_AAAA)
        assert https[3] & 0xF == doh.RCODE_OK and https_rdata_of(https) == expected_https, "the HTTPS record of the check name is the one of the lab's DoH: %r" % https
        assert a[3] & 0xF == doh.RCODE_OK and ipaddress.ip_address(https_rdata_of(a)).version == 4 and ipaddress.ip_address(https_rdata_of(a)).is_private, "the A of the address name is a documentation address: %r" % a
        assert aaaa[3] & 0xF == doh.RCODE_OK and ipaddress.ip_address(https_rdata_of(aaaa)).version == 6, "the AAAA of the address name is a documentation address: %r" % aaaa
        assert [(q.name, q.qtype, q.via) for q in trap.queries] == [(check, doh.QTYPE_HTTPS, "udp"), (address, doh.QTYPE_A, "udp"), (address, doh.QTYPE_AAAA, "udp")], "each question is counted as any other: %s" % trap.describe()


def test_the_resolver_trap_answers_the_connectivity_questions_with_the_table_of_the_lab_over_tcp_too():
    with make_trap() as trap:
        with socket.create_connection((LOOP, trap.port), timeout=DEADLINE) as connection:
            query = doh.encode_query(lab.CONNECTIVITY_CHECK_NAME, doh.QTYPE_HTTPS)
            connection.sendall(struct.pack("!H", len(query)) + query)
            size = struct.unpack("!H", connection.recv(2))[0]
            reply = connection.recv(size)
        assert reply[3] & 0xF == doh.RCODE_OK and https_rdata_of(reply) == lab.CONNECTIVITY_CHECK_RDATA


def test_the_connectivity_answers_are_held_by_no_zone_and_other_questions_of_those_names_are_answered_as_before():
    with make_trap(delay_names={"example.org": 0.06, "cloudflare-dns.com": 0.06}) as trap:
        held = Held(trap)
        held.open.set()    # a hold that begins is let go at once, so that a trap that holds the answer is red on the assertion below and does not wait
        assert ask_over_udp(trap, "example.org", doh.QTYPE_A)[3] & 0xF == doh.RCODE_OK, "the A of the address name is answered with an address"
        assert held.seconds == [], "the answer of the connectivity service was held: %s" % held.seconds
    with make_trap() as trap:
        refused = [ask_over_udp(trap, "cloudflare-dns.com", doh.QTYPE_A), ask_over_udp(trap, "cloudflare-dns.com", doh.QTYPE_AAAA), ask_over_udp(trap, "example.org", doh.QTYPE_HTTPS),
                   ask_over_udp(trap, "www.example.org", doh.QTYPE_A), ask_over_udp(trap, "other.test", doh.QTYPE_HTTPS)]
        assert [r[3] & 0xF for r in refused] == [doh.RCODE_REFUSED] * 5, "another type of those names, or another name, is refused as it always was: %s" % trap.describe()


def test_a_name_the_test_gave_in_answers_wins_over_the_table_of_the_connectivity_service():
    with make_trap({"example.org": "127.0.0.9"}) as trap:
        assert Asker(trap, "example.org").read() == (doh.RCODE_OK, ["127.0.0.9"]), "the address the test gave"
        assert Asker(trap, "example.org", doh.QTYPE_AAAA).read() == (doh.RCODE_OK, []), "the test's name has no AAAA: answered as a known name, not from the table"

# ------------------------------------------------------------------------------------------------------------------------------------ what the lab says of a DoH request
def fake_lab(queries=(), connections=(), failures=(), bad=()) -> SimpleNamespace:
    return SimpleNamespace(doh=SimpleNamespace(queries=list(queries), connections=list(connections), tls_failures=list(failures), bad_requests=list(bad)))


def a_query(name: str, qtype: int = doh.QTYPE_A) -> doh.DohQuery:
    return doh.DohQuery(name, qtype, "udp")


def test_the_tripwire_is_silent_when_nothing_asked_a_provider():
    made = fake_lab(queries=[a_query("before.test")])
    trap = SimpleNamespace(queries=[a_query(lab.DOH_PROVIDER_HOSTS[0])])
    wire = lab.DohTripwire(made, trap)           # what was there before it was made is not its business
    trap.queries.append(a_query("n1." + ZONE))
    watcher = SimpleNamespace(direct=[SimpleNamespace(remote="203.0.113.7:443", protocol="tcp", status="ESTABLISHED", process="firefox")])
    assert wire.seen(watcher) == [] and wire.seen() == []


def test_the_tripwire_lists_every_sign_of_a_doh_request_since_it_was_made():
    made = fake_lab()
    trap = SimpleNamespace(queries=[])
    wire = lab.DohTripwire(made, trap)
    made.doh.queries.append(a_query("n1." + ZONE))
    made.doh.connections.append(("direct", "h2"))
    made.doh.tls_failures.append(("direct", "certificate unknown"))
    made.doh.bad_requests.append(("direct", "GET", "/", 404))
    trap.queries += [a_query(lab.DOH_PROVIDER_HOSTS[1]), a_query("n1." + ZONE)]
    watcher = SimpleNamespace(direct=[SimpleNamespace(remote="%s:443" % lab.DOH_OUTSIDE_ADDRESSES[1], protocol="tcp", status="SYN_SENT", process="firefox"),
                                      SimpleNamespace(remote="203.0.113.7:53", protocol="udp", status="", process="firefox"),
                                      SimpleNamespace(remote="203.0.113.7:443", protocol="tcp", status="ESTABLISHED", process="firefox")])
    found = wire.seen(watcher)
    assert len(found) == 7, found
    assert sum("FakeDoh" in f for f in found) == 4 and sum("resolver of the machine" in f for f in found) == 1 and sum("browser connected" in f for f in found) == 2, found
    assert len(wire.seen()) == 5, "with no watcher only the FakeDoh and the trap are read"


# ------------------------------------------------------------------------------------------------------------------------------------ the verdict of the arm with no proxy
def a_visit(asked: bool, connections=None, hold: bool = False) -> dict:
    return {"gap": 1.0, "dns": 61.0, "connect": 2.0, "url": "https://n1.%s:1/x" % ZONE, "tunnels": 0, "connections": connections, "hold": hold, "question": "_1._https.n1." + ZONE,
            "asked": asked, "held": [], "alone": []}


def test_the_https_question_is_required_where_the_arm_asked_for_it_and_the_fakedoh_rule_is_kept_for_the_others():
    assert dns_timing._missing(a_visit(False)) == ["the FakeDoh never received the type 65 question _1._https.n1." + ZONE], "retail, behind no proxy, asked through the FakeDoh"
    assert dns_timing._missing(a_visit(True)) == []
    assert dns_timing._missing(a_visit(False, connections=1)) == [], "behind an HTTP(S) proxy the channel asks no HTTPS record for a tunnel"
    assert dns_timing._missing(a_visit(False, connections=1, hold=True)) == ["the FakeDoh never received the type 65 question _1._https.n1." + ZONE, "the proxy served 0 tunnel(s) to the site, the hold needs exactly 1",
                                                                              "0 CONNECT(s) of the visit carry hold_ms (the mark of the held one, written before its hold), exactly 1 is needed"]
    assert dns_timing._missing(a_visit(False), https_required=True) == ["the resolver of the machine never received the type 65 question _1._https.n1." + ZONE]
    assert dns_timing._missing(a_visit(True), https_required=True) == [] and dns_timing._missing(a_visit(False), https_required=False) == []


def test_an_arm_is_required_the_question_visit_by_visit_as_its_control_asked_it():
    visits = [a_visit(True), a_visit(False), a_visit(False)]
    arm = dns_timing._arm(visits, "direct", https_required=[True, True, False])
    assert [bool(m) for m in arm["missing"]] == [False, True, False] and arm["lab_ok"] is False
    assert dns_timing._arm(visits, "retail_direct", https_required=[False] * 3)["lab_ok"] is True
    assert dns_timing._arm([a_visit(True)] * 3, "retail")["lab_ok"] is True and dns_timing._arm([a_visit(False)] * 3, "retail")["lab_ok"] is False, "the arms behind the FakeDoh keep their rule"


def test_the_report_puts_each_arm_next_to_the_reference_it_names():
    made = SimpleNamespace(arms={name: dns_timing._arm([a_visit(True)] * 3, name) for name in ("retail", "retail_direct", "direct", "http")})
    direct = dns_timing._report(made, "direct", reference="retail_direct")
    assert "retail_direct" in direct and "| retail_direct visit 1: gap 1.0 dns 61.0 connect 2.0" in direct and "| retail visit" not in direct, direct
    behind = dns_timing._report(made, "http")
    assert "| retail visit 3: gap 1.0 dns 61.0 connect 2.0" in behind and "retail_direct" not in behind, behind


# ------------------------------------------------------------------------------------------------------------------------------------ the outcomes of the fetch that opened the connection
LATE_TEXT = "the lookup started late and ran whole"      # the third outcome of retail and of the arms with no proxy (dns_timing.LATE_TIMES), written as text so that a tree without it is red by assertion


@pytest.mark.parametrize("gap, dns, outcome", [
    (83.0, 15.0, dns_timing.CONNECTION_TIMES),     # the connection asked for the name when 15 ms of the lookup were left: they are the DNS phase, the rest is in the gap
    (96.0, 4.0, dns_timing.CONNECTION_TIMES),
    (60.0, 0.0, dns_timing.CONNECTION_TIMES),      # none of the lookup was left: all of it is in the gap
    (1.0, 61.0, dns_timing.PREFETCH_TIMES),        # the prefetch's times: the whole lookup is the DNS phase
    (70.0, 70.0, LATE_TEXT),                       # the lookup started late and ran whole: the DNS phase is as long as the lookup and the gap is as long as it too (behind a proxy of the session the serialized times, below)
    (30.0, 15.0, None),                            # the held time is nowhere: gap + dns is shorter than the delay
])
def test_the_times_of_a_fetch_that_opened_the_connection_are_one_of_the_two_outcomes_or_a_third(gap, dns, outcome):
    fetch = {"gap": gap, "dns": dns, "connect": 5.0}
    for kind in ("retail", "retail_direct", "direct") + (("http", "https", "socks5") if (gap, dns) != (70.0, 70.0) else ()):
        assert dns_timing._other_outcome(fetch, kind) == outcome, "%s: gap %.1f dns %.1f with a delay of %d ms" % (kind, gap, dns, dns_timing.DELAY_MS)     # behind a proxy of the session time lost before the phase is the serialized times: see below


def test_the_message_of_a_third_outcome_prints_the_new_conditions():
    text = dns_timing._outcome_conditions({"gap": 30.0, "dns": 15.0}, "retail")
    assert "the connection's times need gap + dns >= %d and dns < %d" % (dns_timing.DELAY_MS - 1, dns_timing.DELAY_MS - 1) in text and "dns < 1" not in text and "serialized" not in text, text
    assert "the serialized times need dns >= %d and gap >= %d" % (dns_timing.DELAY_MS - 1, dns_timing.DELAY_MS) in dns_timing._outcome_conditions({"gap": 30.0, "dns": 15.0}, "https")
    assert "the times of a lookup that started late need dns >= %d and gap >= %d" % (dns_timing.DELAY_MS - 1, dns_timing.DELAY_MS) in text, text


# ------------------------------------------------------------------------------------------------------------------------------------ the serialized times behind a proxy of the session
SERIAL = {"gap": 90.0, "dns": 139.0}        # the first visit of the arm [https] of republish 49398944206: a delay before the lookup, then the whole lookup
PREFETCH = {"gap": 1.0, "dns": 61.0}
NOWHERE = {"gap": 10.0, "dns": 20.0}        # gap + dns shorter than the delay: the held time is nowhere
BEHIND = ("http", "https", "socks5")
RETAIL_AND_NO_PROXY = ("retail", "retail_direct", "direct")
SERIAL_TEXT = "the serialized times (open defect, closes in 76)"


def a_timed_visit(timing: dict) -> dict:
    """A visit of an arm behind a proxy (a tunnel of its own, so the only thing in question is its timing) with the given ``gap`` and ``dns``."""
    return dict(a_visit(True, connections=1), tunnels=1, **timing)


@pytest.mark.parametrize("kind", BEHIND)
def test_a_visit_in_series_behind_a_proxy_of_the_session_is_the_declared_third_outcome_and_the_report_says_so(kind):
    visits = [a_timed_visit(SERIAL)] + [a_timed_visit(PREFETCH)] * 7
    arm = dns_timing._arm(visits, kind)
    assert arm["outcomes"] == [SERIAL_TEXT] + [dns_timing.PREFETCH_TIMES] * 7 and arm["whys"] == [[]] * 8 and arm["ok"] is True, arm["outcomes"]
    assert (arm["prefetch"], arm["connection"]) == (7, 0), "the serialized times are counted by neither of the two outcomes"
    made = SimpleNamespace(arms={"retail": dns_timing._arm([a_timed_visit(PREFETCH)] * 8, "retail"), kind: arm})
    report = dns_timing._report(made, kind)
    lines = [line.strip() for line in report.splitlines() if "the serialized times" in line]
    assert len(lines) == 1 and lines[0].startswith("visit 1:") and "ok, %s" % SERIAL_TEXT in lines[0] and "RED" not in lines[0], "only the visit that gives them says it: %s" % report
    assert dns_timing.SERIAL_DIFFERENCE.startswith("open defect, not a declared" + " " + "difference: no stimulus in the lab makes ResolveProxy slow without changing the product path; the test of 76 closes it, red on the old code. What happens: behind a proxy of the session the lookup of the origin starts in BeginConnect, after the proxy of the request is resolved (ResolveProxy, OnProxyAvailable), for http, https and socks5")
    assert dns_timing.SERIAL_KINDS == BEHIND


@pytest.mark.parametrize("kind", RETAIL_AND_NO_PROXY)
def test_the_same_visit_in_series_is_the_lookup_that_started_late_for_retail_and_the_arms_with_no_proxy(kind):
    visits = [a_timed_visit(SERIAL)] + [a_timed_visit(PREFETCH)] * 7
    arm = dns_timing._arm(visits, kind)
    assert arm["outcomes"] == [LATE_TEXT] + [dns_timing.PREFETCH_TIMES] * 7 and arm["whys"] == [[]] * 8 and arm["ok"] is True, arm["outcomes"]
    assert (arm["prefetch"], arm["connection"]) == (7, 0) and dns_timing._problems(arm) == [], "the lookup that started late is counted by neither of the two outcomes"


CANDIDATE_49438008736 = {"gap": 133.0, "dns": 62.0, "connect": 9.0}     # visit 1 of 8 of [socks5], job 152206751852 of candidate 49438008736 (wrapper.e2e.doh-win); visits 2-8 gave the prefetch's times as retail


@pytest.mark.parametrize("kind, outcome", [("socks5", SERIAL_TEXT), ("http", SERIAL_TEXT), ("https", SERIAL_TEXT), ("retail", LATE_TEXT), ("retail_direct", LATE_TEXT), ("direct", LATE_TEXT)])
def test_the_visit_of_candidate_49438008736_gap_133_dns_62_is_the_serialized_times_behind_a_proxy_and_the_lookup_that_started_late_elsewhere(kind, outcome):
    # nsHttpChannel.cpp:8059-8068 and :8488 (74): a proxy of the session resolves the proxy of the request before the prefetch starts, retail connected directly takes the fast path at :8066
    visits = [a_timed_visit(CANDIDATE_49438008736)] + [a_timed_visit(PREFETCH)] * 7
    arm = dns_timing._arm(visits, kind)
    assert dns_timing._other_outcome(CANDIDATE_49438008736, kind) == outcome
    assert arm["outcomes"][0] == outcome and arm["ok"] is True and arm["whys"][0] == [], arm["outcomes"]
    assert arm["whys"][1:] == [[]] * 7 and arm["prefetch"] == 7 and dns_timing._problems(arm) == []


#: The eight visits (gap, dns, connect) of retail connected directly in job 155205635419 of published-gate 50315334890 (wrapper.e2e.doh_native-linux-x86_64): visit 5 started its lookup late and ran it whole.
PUBLISHED_GATE_50315334890 = [(4.0, 130.0, 8.0), (0.0, 120.0, 4.0), (1.0, 90.0, 4.0), (1.0, 100.0, 2.0), (74.0, 60.0, 5.0), (1.0, 97.0, 3.0), (0.0, 146.0, 3.0), (1.0, 100.0, 5.0)]


@pytest.mark.parametrize("kind", RETAIL_AND_NO_PROXY)
def test_the_visit_of_published_gate_50315334890_gap_74_dns_60_is_the_lookup_that_started_late_and_the_control_holds(kind):
    # retail connected directly gave it in visit 5 of 8, the other seven the prefetch's times: the control raised BrokenControl on a visit that retail gives
    visits = [dict(a_visit(True), gap=gap, dns=dns, connect=connect) for gap, dns, connect in PUBLISHED_GATE_50315334890]
    assert dns_timing._other_outcome(visits[4], kind) == LATE_TEXT, "gap 74 dns 60 with a delay of %d ms is the lookup that started late and ran whole, as retail gave it" % dns_timing.DELAY_MS
    arm = dns_timing._arm(visits, kind, https_required=None if kind == "retail" else [False] * len(visits))
    assert arm["outcomes"] == [dns_timing.PREFETCH_TIMES] * 4 + [LATE_TEXT] + [dns_timing.PREFETCH_TIMES] * 3 and arm["whys"] == [[]] * 8, arm["whys"]
    assert arm["ok"] is True and arm["lab_ok"] is True and dns_timing._problems(arm) == [], "the control of the run is not broken: %s" % dns_timing._problems(arm)
    assert (arm["prefetch"], arm["connection"]) == (7, 0), "the lookup that started late is counted by neither of the two outcomes"
    report = dns_timing._report(SimpleNamespace(arms={kind: arm}), reference=kind)
    line = [text.strip() for text in report.splitlines() if text.strip().startswith("visit 5:")]
    assert len(line) == 1 and "ok, %s" % LATE_TEXT in line[0] and "RED" not in line[0], report
    assert dns_timing.LATE_TIMES == LATE_TEXT


@pytest.mark.parametrize("kind", BEHIND + RETAIL_AND_NO_PROXY)
def test_the_time_the_lab_held_that_is_nowhere_is_red_for_every_arm(kind):
    arm = dns_timing._arm([a_timed_visit(NOWHERE)] + [a_timed_visit(PREFETCH)] * 7, kind)
    assert arm["outcomes"][0] is None and arm["ok"] is False and len(arm["whys"][0]) == 1, arm["outcomes"]
    assert all(o is None for o in dns_timing._arm([a_timed_visit({"gap": 0.0, "dns": 0.0})] * 8, kind)["outcomes"]), "no time at all is nowhere too"


@pytest.mark.parametrize("kind", BEHIND)
def test_the_serialized_times_begin_at_the_delay_and_a_millisecond_before_it_for_the_dns(kind):
    delay = dns_timing.DELAY_MS
    assert dns_timing._other_outcome({"gap": delay, "dns": delay - 1}, kind) == SERIAL_TEXT == dns_timing.SERIAL_TIMES
    assert dns_timing._other_outcome({"gap": delay, "dns": delay - 1}, "retail") == LATE_TEXT, "retail gives the same numbers as the lookup that started late"
    assert dns_timing._other_outcome({"gap": delay - 1, "dns": delay - 1}, kind) == dns_timing.PREFETCH_TIMES, "a gap under the delay is the prefetch's times"
    assert dns_timing._other_outcome({"gap": delay + 40, "dns": delay - 2}, kind) == dns_timing.CONNECTION_TIMES, "a dns under the delay less one is the connection's times"


@pytest.mark.parametrize("kind", BEHIND + RETAIL_AND_NO_PROXY)
def test_an_arm_with_no_visit_that_gives_the_prefetch_times_is_red_by_the_rule_of_the_arm_whatever_its_kind(kind):
    arm = dns_timing._arm([a_timed_visit(SERIAL)] * 8, kind)
    assert arm["prefetch"] == 0 and arm["ok"] is False and len(arm["arm_why"]) == 1 and "no visit gave the prefetch's times (0 of 8)" in arm["arm_why"][0], arm["arm_why"]
    assert arm["whys"] == [[]] * 8, "every visit in series is an outcome of its arm (the serialized times or the lookup that started late), and the rule of the arm is red: neither counts as the prefetch's times"
    assert dns_timing._problems(arm)[-1] == arm["arm_why"][0]


def a_pair_of(opening: dict) -> dict:
    raw = a_raw_pair([3, 3], orders=(0, 1))
    raw["readings"][raw["urls"][0]]["timing"] = dict(opening, connect=5.0)
    return dns_timing._read_pair(raw)


@pytest.mark.parametrize("kind, outcome", [("http", SERIAL_TEXT), ("https", SERIAL_TEXT), ("socks5", SERIAL_TEXT), ("retail", LATE_TEXT), ("retail_direct", LATE_TEXT), ("direct", LATE_TEXT)])
def test_the_report_of_a_pair_names_the_outcome_of_the_fetch_that_opened_the_connection_by_kind(kind, outcome):
    report = dns_timing._pairs_report(kind, [a_pair_of(SERIAL)])
    assert "outcome: %s" % outcome in report and "NEITHER the prefetch's times" not in report, report
    assert "NEITHER the prefetch's times" in dns_timing._pairs_report(kind, [a_pair_of(NOWHERE)]), "the held time that is nowhere is a finding in the report of every kind"


@pytest.mark.parametrize("kind", BEHIND + RETAIL_AND_NO_PROXY)
def test_the_fetch_that_opens_the_connection_of_a_pair_follows_the_same_rules_by_kind(kind):
    pair = a_pair_of(SERIAL)
    assert pair["problems"] == [] and pair["other"]["path"] == "/x?1"
    assert dns_timing._opening_finding(0, pair["other"], kind) is None, "the numbers in series are an outcome of every arm"
    third = "the serialized times" if kind in BEHIND else "the times of a lookup that started late"
    message = dns_timing._opening_finding(1, a_pair_of(NOWHERE)["other"], kind)
    assert message.startswith("pair 2: the fetch that opened the connection gives neither the prefetch's times nor the connection's times nor %s (gap 10.0 dns 20.0;" % third), message
    for kept in (PREFETCH, {"gap": 83.0, "dns": 15.0}):
        assert dns_timing._opening_finding(0, a_pair_of(kept)["other"], kind) is None


# ------------------------------------------------------------------------------------------------------------------------------------ the pairs of fetches of the used connection
class LoggedBrowser(FakeBrowser):
    """A browser that keeps one connection and logs, in order, the start of each fetch and the first read that finds it ended; a fetch is read as running for its first ``polls`` reads, so a pair that did not wait for the end is seen."""

    def __init__(self, made: lab.Lab, polls: int = 2) -> None:
        super().__init__(made, split=False)
        self.events: List[Tuple[str, str]] = []
        self.polls, self.polled = polls, {}

    def evaluate(self, expression: str) -> Any:
        call, argument = expression.split("(", 1)
        url = json.loads(argument[:-1])
        query = urllib.parse.urlsplit(url).query
        if call == "window.__read":
            self.polled[url] = self.polled.get(url, 0) + 1
            reading = None if self.polled[url] <= self.polls else super().evaluate(expression)
            if reading is not None and ("ended", query) not in self.events:
                self.events.append(("ended", query))
            return reading
        self.events.append(("start", query))
        return super().evaluate(expression)


class TogetherBrowser(FakeBrowser):
    """A browser that takes the two fetches of ``__pair`` at once: on one connection, or, with ``two``, the first on a connection and the second on another one made after the first has answered."""

    def __init__(self, made: lab.Lab, two: bool) -> None:
        super().__init__(made, split=False)
        self.two = two

    def evaluate(self, expression: str) -> Any:
        call, argument = expression.split("(", 1)
        if call != "window.__pair":
            return super().evaluate(expression)
        urls = json.loads("[" + argument[:-1] + "]")
        for index, url in enumerate(urls):
            parts = urllib.parse.urlsplit(url)
            key = index if self.two else 0
            if key not in self.clients:
                self.clients[key] = H2Client(self.made.ca, self.made.h2_site, parts.hostname)
                self.clients[key].connect()
            self.clients[key].get(parts.path + "?" + parts.query)
            self.reads[url] = {"timing": {"gap": 0.0, "dns": 0.0, "connect": 0.0}}
        return True


def test_a_sequential_pair_starts_the_second_fetch_only_after_the_first_has_ended_and_the_second_is_on_the_used_connection(the_lab):
    browser = LoggedBrowser(the_lab)
    try:
        raw = lab.sequential_pair(the_lab, browser.evaluate, pause)
    finally:
        browser.close()
    assert browser.events == [("start", "1"), ("ended", "1"), ("start", "2"), ("ended", "2")], "the second fetch was started before the first had ended: %s" % browser.events
    assert the_lab.h2_site._pair is None, "a sequential pair arms no hold of the site"
    assert [s["path"] for s in raw["streams"]] == ["/x?1", "/x?2"] and raw["urls"][0].endswith("?1") and raw["urls"][1].endswith("?2") and raw["name"].endswith("." + lab.ZONE), raw
    read = dns_timing._read_pair(raw)
    assert read["problems"] == [] and read["used"]["path"] == "/x?2" and read["other"]["path"] == "/x?1" and read["used"]["conn"] == read["other"]["conn"], "the second fetch came on the connection of the first: %s" % read


def test_a_sequential_pair_gives_the_same_shape_as_the_pair_started_together(the_lab):
    browser = TogetherBrowser(the_lab, two=False)
    try:
        together = lab.pair(the_lab, browser.evaluate, pause)
    finally:
        browser.close()
    sequential_browser = LoggedBrowser(the_lab, polls=0)
    try:
        sequential = lab.sequential_pair(the_lab, sequential_browser.evaluate, pause)
    finally:
        sequential_browser.close()
    assert sorted(sequential) == sorted(together) == ["connections", "name", "readings", "streams", "urls"]


@pytest.mark.parametrize("two, count", ((False, 1), (True, 2)))
def test_a_round_of_two_fetches_started_together_says_on_how_many_connections_of_the_site_they_came(the_lab, two, count):
    browser = TogetherBrowser(the_lab, two)
    try:
        raw = lab.pair(the_lab, browser.evaluate, pause)
    finally:
        browser.close()
    round_ = dns_timing._read_round(raw)
    assert round_["problems"] == [] and round_["count"] == count and len(round_["conns"]) == 2 and None not in round_["conns"], round_
    assert (round_["conns"][0] == round_["conns"][1]) is (count == 1), "the connections the site recorded: %s" % round_
    assert [f["path"] for f in round_["fetches"]] == ["/x?1", "/x?2"]


def a_raw_pair(conns: Any, orders: Any = (0, 0)) -> dict:
    """What ``_proxy_lab.pair`` returns for two fetches whose streams the site recorded on ``conns`` (None: no stream for that fetch)."""
    urls = ["https://n.%s:1/x?1" % lab.ZONE, "https://n.%s:1/x?2" % lab.ZONE]
    streams = [{"path": "/x?%d" % (n + 1), "conn": conn, "order": orders[n], "host": "n." + lab.ZONE} for n, conn in enumerate(conns) if conn is not None]
    return {"name": "n." + lab.ZONE, "urls": urls, "readings": {u: {"timing": {"gap": 1.0, "dns": 61.0, "connect": 5.0}} for u in urls}, "streams": streams, "connections": []}


def test_a_round_in_which_the_site_did_not_record_a_stream_for_each_fetch_is_a_lab_problem_and_is_not_judged():
    round_ = dns_timing._read_round(a_raw_pair([3, None]))
    assert len(round_["problems"]) == 1 and "[1, 0]" in round_["problems"][0], round_
    assert dns_timing._judge_round("retail", round_) is None and dns_timing._judge_round("https", round_) is None


def test_the_judgement_of_a_round_asks_one_connection_of_retail_and_two_of_ours():
    """Two of ours behind HTTPS only: behind HTTP ours is as retail, one."""
    one, two = (dns_timing._read_round(a_raw_pair(conns)) for conns in ([3, 3], [3, 4]))
    assert (one["count"], two["count"]) == (1, 2)
    assert dns_timing._judge_round("retail", one) is None, "retail on one connection is the control"
    assert dns_timing._judge_round("https", two) is None, "ours on two connections behind HTTPS is what is declared"
    assert dns_timing._judge_round("http", one) is None, "ours behind HTTP is one connection, as retail"
    split = dns_timing._judge_round("http", two)
    assert split is not None and "HTTP" in split and "[3, 4]" in split, "two connections behind HTTP are red: %s" % split
    broken = dns_timing._judge_round("retail", two)
    assert broken is not None and "retail" in broken and "2 connections" in broken and "[3, 4]" in broken, "retail on two connections is a broken control: %s" % broken
    closed = dns_timing._judge_round("https", one)
    assert closed is not None and "ONE connection" in closed and "[3, 3]" in closed and "is closed" in closed and "taken out of this test" in closed and dns_timing.PARALLEL_DIFFERENCE in closed, \
        "ours on one connection behind HTTPS says the point is closed and names what to take out: %s" % closed


def test_the_judgement_of_a_round_says_which_connections_ours_used_when_it_is_neither_one_nor_two():
    many = {"problems": [], "count": 3, "conns": [3, 4, 5], "fetches": [{"path": "/x?1"}, {"path": "/x?2"}]}
    text = dns_timing._judge_round("https", many)
    assert text is not None and "3 connections" in text and "[3, 4, 5]" in text and dns_timing.PARALLEL_DIFFERENCE in text, text
    assert dns_timing.PARALLEL_CONNECTIONS == {"retail": 1, "http": 1, "https": 2}


def test_the_report_prints_the_sequential_pairs_and_the_round_of_started_together_of_an_arm():
    pair = dns_timing._read_pair(a_raw_pair([3, 3], orders=(0, 1)))
    round_ = dns_timing._read_round(a_raw_pair([3, 4]))
    report = dns_timing._pairs_report("https", [pair, pair], round_)
    assert report.count("in sequence, on the used connection") == 2 and "https   two fetches started together: on 2 connection(s) of the site ([3, 4] for ['/x?1', '/x?2'])" in report, report
    assert "two fetches started together" not in dns_timing._pairs_report("https", [pair]), "no round, no line"


# ------------------------------------------------------------------------------------------------------------------------------------ the retail browser of the lab starts on a profile that trusts the CA
class RecordingRetailSession:
    """A ``CellRetailSession`` that starts nothing: it keeps the arguments the lab gave it."""

    made: List[dict] = []

    def __init__(self, executable: str, prefs: dict, capabilities: dict, trusted_ca: Any = None, trust_model: Any = None, marionette_recommended: bool = False) -> None:
        self.made.append({"executable": executable, "prefs": prefs, "capabilities": capabilities, "trusted_ca": trusted_ca, "trust_model": trust_model, "marionette_recommended": marionette_recommended})

    def __enter__(self) -> "RecordingRetailSession":
        return self

    def __exit__(self, *exc: Any) -> None:
        return None


@pytest.fixture
def model_made(monkeypatch, tmp_path):
    """``cells.prepare_trust_model`` replaced by a recorder (it starts a retail browser): the calls it got, and no browser anywhere."""
    calls: List[Tuple[str, str, Path]] = []

    def prepare(executable: str, bundle: str, model: Path) -> Path:
        calls.append((executable, bundle, model))
        return model

    RecordingRetailSession.made = []
    monkeypatch.setattr(lab.cells, "prepare_trust_model", prepare)
    monkeypatch.setattr(lab.cells, "CellRetailSession", RecordingRetailSession)
    monkeypatch.setattr(lab.retail, "retail_executable", lambda: "firefox")
    return calls


@pytest.mark.parametrize("native", [False, True])
def test_the_retail_browser_of_the_lab_starts_on_the_model_of_a_profile_that_trusts_the_ca_and_never_imports_it(the_lab, model_made, native):
    """RED on a lab that gives the retail browser ``trusted_ca``: with DoH the browser connects to the FakeDoh at start, and the import of the CA made after the start races the trust cache
    (``NSSCertDBTrustDomain::GetCertTrust`` inserts into it after ``ChangeCertTrustWithPossibleAuthentication`` called ``ClearTrustCache``), so the CA stays refused for the whole session in some starts. This is
    the check that keeps ``trusted_ca`` from coming back there."""
    with lab._retail_driver(the_lab, native):
        pass
    (made,) = RecordingRetailSession.made
    assert made["trust_model"] == the_lab.trust_model() == the_lab.directory / "trust-model", "the retail browser was not given the model of the lab"
    assert made["trusted_ca"] is None, "the retail browser of the lab imports the CA after its start"
    assert made["executable"] == "firefox" and made["capabilities"] == {}
    if native:
        assert "network.trr.mode" not in made["prefs"] and "network.trr.uri" not in made["prefs"], "the arm with the resolver of the machine was given DoH prefs"
    else:
        assert made["prefs"]["network.trr.mode"] == 3 and made["prefs"]["network.trr.uri"] == the_lab.provider_prefs()["network.trr.uri"], "the DoH arm was not given the provider of the lab"


def test_the_model_of_a_profile_that_trusts_the_ca_is_made_once_for_a_lab(the_lab, model_made):
    first = the_lab.trust_model()
    for _ in range(2):
        with lab._retail_driver(the_lab):
            pass
    with lab._retail_driver(the_lab, native=True):
        pass
    assert the_lab.trust_model() == first
    assert model_made == [("firefox", str(the_lab.ca.ca_pem), the_lab.directory / "trust-model")], "the model was made more than once, or from something else than the CA of this lab"
    assert [made["trust_model"] for made in RecordingRetailSession.made] == [first] * 3


# ------------------------------------------------------------------------------------------------------------------------------------ the lab of the three TRR-mode-3 columns
def test_the_h2_site_says_when_it_accepted_each_connection_and_records_nothing_more_in_its_connections(ca, site):
    name = new_name(site, "accepted")
    assert site.accepted_at == {} and site.first_accepted_after(0) is None
    clients = [H2Client(ca, site, name) for _ in range(2)]
    try:
        before = time.perf_counter()
        clients[0].connect()
        wait_for_connection(site, 1)
        middle = time.perf_counter()
        clients[1].connect()
        wait_for_connection(site, 2)
        after = time.perf_counter()
        assert sorted(site.accepted_at) == [1, 2], site.accepted_at
        assert before <= site.accepted_at[1] <= middle <= site.accepted_at[2] <= after, "the times are the perf_counter of the accepts, in the order of the connections: %s" % site.accepted_at
        assert site.first_accepted_after(0) == site.accepted_at[1] and site.first_accepted_after(1) == site.accepted_at[2]
        assert site.first_accepted_after(2) is None, "no connection above the mark: nothing"
        assert all(set(r) == {"conn", "waited"} for r in site.connections), "the records of the connections are what they were: %s" % site.connections
    finally:
        for client in clients:
            client.close()


def test_the_lab_logs_every_request_its_plain_page_and_its_tls_site_answer(the_lab):
    import http.client

    assert the_lab.requests == []
    plain = http.client.HTTPConnection("127.0.0.1", the_lab.page_port, timeout=DEADLINE)
    plain.request("GET", "/", headers={"Host": "one.test:%d" % the_lab.page_port})
    assert plain.getresponse().status == 200
    plain.close()
    context = ssl.create_default_context(cafile=str(the_lab.ca.ca_pem))
    secure = http.client.HTTPSConnection("127.0.0.1", the_lab.site_port, timeout=DEADLINE, context=context)
    secure.request("GET", "/x")
    response = secure.getresponse()
    assert (response.status, response.read()) == (200, b"x")
    secure.close()
    assert the_lab.requests == [{"scheme": "http", "port": the_lab.page_port, "host": "one.test:%d" % the_lab.page_port, "path": "/"},
                                {"scheme": "https", "port": the_lab.site_port, "host": "127.0.0.1:%d" % the_lab.site_port, "path": "/x"}], the_lab.requests


def test_the_provider_prefs_are_the_lab_s_and_a_test_may_put_prefs_on_top(the_lab):
    base = the_lab.provider_prefs()
    assert base == {"network.trr.uri": "https://%s:%d/dns-query" % (doh.DOH_HOST, the_lab.doh.port), "network.trr.bootstrapAddr": "127.0.0.1", "network.trr.allow-rfc1918": True}
    given = {"network.trr.request_timeout_mode_trronly_ms": 1000, "network.trr.allow-rfc1918": False}
    assert the_lab.provider_prefs(given) == dict(base, **given) and the_lab.provider_prefs() == base and given == {"network.trr.request_timeout_mode_trronly_ms": 1000, "network.trr.allow-rfc1918": False}


def test_the_retail_browser_of_the_lab_is_given_the_prefs_of_the_test_on_top_of_its_own_and_none_by_default(the_lab, model_made):
    with lab._retail_driver(the_lab):
        pass
    with lab._retail_driver(the_lab, prefs={"network.trr.request_timeout_mode_trronly_ms": 1000, "dom.security.https_first": True}):
        pass
    with lab.retail_tab(the_lab, {"network.http.happy_eyeballs_enabled": True}):
        pass
    plain, given, tab = (made["prefs"] for made in RecordingRetailSession.made)
    assert "network.trr.request_timeout_mode_trronly_ms" not in plain and plain["dom.security.https_first"] is False and plain["network.trr.mode"] == 3
    assert given == dict(plain, **{"network.trr.request_timeout_mode_trronly_ms": 1000, "dom.security.https_first": True}), "the prefs of the test are put on top of every other"
    assert tab == dict(plain, **{"network.http.happy_eyeballs_enabled": True}), "retail_tab gives them too"


def test_ours_is_given_the_provider_of_the_lab_and_the_prefs_of_the_test_after_it_and_none_by_default(the_lab, tmp_path, monkeypatch):
    made: List[dict] = []

    class FakePage:
        def goto(self, *args: Any, **kwargs: Any) -> None:
            return None

        def evaluate(self, *args: Any, **kwargs: Any) -> None:
            return None

        def wait_for_timeout(self, *args: Any, **kwargs: Any) -> None:
            return None

    class FakeSession:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            made.append(kwargs)

        def __enter__(self) -> Any:
            return SimpleNamespace(browser=SimpleNamespace(new_page=lambda **kw: FakePage()))

        def __exit__(self, *exc: Any) -> None:
            return None

        def _patch_new_context_defaults(self, root: Any) -> None:
            return None

    monkeypatch.setattr(lab, "EndingPlaywright", FakeSession)
    monkeypatch.setattr(lab.cells, "copy_trust_model", lambda model, directory: directory)
    with lab.ours_page(the_lab, "socks5", tmp_path, tmp_path):
        pass
    with lab.ours_page(the_lab, "socks5", tmp_path, tmp_path, extra_prefs={"network.trr.request_timeout_mode_trronly_ms": 1000}):
        pass
    plain, given = (kwargs["extra_prefs"] for kwargs in made)
    assert plain == the_lab.provider_prefs(), "by default ours is given the provider of the lab and nothing else"
    assert given == the_lab.provider_prefs({"network.trr.request_timeout_mode_trronly_ms": 1000}), given


def test_the_name_of_a_new_host_of_the_zone_has_its_a_record_and_its_https_name_exists_with_no_record(the_lab):
    import _trr_columns as shared

    name = shared.new_name(the_lab)
    assert name.endswith("." + lab.ZONE) and shared.new_name(the_lab) != name
    assert answer_of(the_lab, name, doh.QTYPE_A) == (0, [b""]), "the A record answers"
    question = shared.https_question(the_lab.page_port, name)
    assert question == "_%d._https.%s" % (the_lab.page_port, name)
    assert answer_of(the_lab, question, doh.QTYPE_HTTPS)[0] != 0, "before the name exists in the zone it is NXDOMAIN"
    shared.name_without_https_record(the_lab, the_lab.page_port, name)
    assert answer_of(the_lab, question, doh.QTYPE_HTTPS) == (0, []), "the name exists and has no HTTPS record: NOERROR with no answer"


def test_the_certificate_of_the_tls_site_covers_the_names_of_the_zone_one_label_deep_and_no_other(the_lab):
    import _trr_columns as shared

    certificate = the_lab.site_certificate[0]
    assert shared.certificate_covers(certificate, "n0123.%s" % lab.ZONE)
    assert not shared.certificate_covers(certificate, "a.b.%s" % lab.ZONE), "a wildcard covers one label"
    assert not shared.certificate_covers(certificate, lab.ZONE), "a wildcard does not cover the zone itself"
    assert not shared.certificate_covers(certificate, "n0123.other.test")


@pytest.mark.parametrize("connected, answered, expected", [(1.0, 2.5, "before"), (3.0, 2.5, "after"), (1.0, None, "before"), (None, 2.5, "no connection"), (None, None, "no connection"), (2.5, 2.5, "after")])
def test_the_order_of_the_first_connection_and_the_answer_of_the_record_is_before_after_or_no_connection(connected, answered, expected):
    import _trr_columns as shared

    assert shared.order_of(connected, answered) == expected


def test_the_tls_site_selects_no_alpn_by_default_and_the_one_it_is_told_when_made_with_site_alpn(the_lab, tmp_path):
    def selected(made: lab.Lab) -> Any:
        context = ssl.create_default_context(cafile=str(made.ca.ca_pem))
        context.set_alpn_protocols(["h2", "http/1.1"])
        with socket.create_connection((LOOP, made.site_port), timeout=DEADLINE) as raw, context.wrap_socket(raw, server_hostname="127.0.0.1") as tls:
            return tls.selected_alpn_protocol()

    assert selected(the_lab) is None, "by default the site selects no protocol, as it always did"
    (tmp_path / "alpn").mkdir()
    with_alpn = lab.Lab(tmp_path / "alpn", site_alpn=["http/1.1"])
    try:
        assert selected(with_alpn) == "http/1.1"
    finally:
        with_alpn.close()


# ------------------------------------------------------------------------------------------------------------------------------------ the lab of the first visit to an h3 site
def _quic_handshake(server: Any, ca: Any, name: str) -> Tuple[bool, str]:
    """A QUIC client by hand that verifies the certificate of the server against the CA of the lab for ``name``: ``(handshake completed, why not)``."""
    from aioquic.h3.connection import H3_ALPN
    from aioquic.quic.configuration import QuicConfiguration
    from aioquic.quic.connection import QuicConnection
    from aioquic.quic.events import ConnectionTerminated, HandshakeCompleted

    quic = QuicConnection(configuration=QuicConfiguration(is_client=True, alpn_protocols=H3_ALPN, cafile=str(ca.ca_pem), server_name=name))
    address = (server.address, server.port)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(DEADLINE)
    try:
        quic.connect(address, now=time.monotonic())
        while True:
            for data, peer in quic.datagrams_to_send(now=time.monotonic()):
                sock.sendto(data, peer)
            try:
                quic.receive_datagram(sock.recv(65536), address, now=time.monotonic())
            except socket.timeout:
                return False, "no answer of the server within %s s" % DEADLINE
            while True:
                event = quic.next_event()
                if event is None:
                    break
                if isinstance(event, HandshakeCompleted):
                    return True, ""
                if isinstance(event, ConnectionTerminated):
                    return False, event.reason_phrase
    finally:
        sock.close()


def _tcp_handshake(server: Any, ca: Any, name: str) -> Tuple[bool, str]:
    """A TLS client that verifies the certificate of the server against the CA of the lab for ``name``: ``(handshake completed, why not)``."""
    context = ssl.create_default_context(cafile=str(ca.ca_pem))
    try:
        with socket.create_connection((server.address, server.port), timeout=DEADLINE) as raw, context.wrap_socket(raw, server_hostname=name):
            return True, ""
    except (ssl.SSLError, OSError) as exc:
        return False, str(exc)


def test_the_h3_server_is_given_the_certificate_of_a_name_for_tcp_and_for_quic_and_keeps_its_self_signed_one_by_default(the_lab):
    import _h3_server

    name = "n0123.%s" % lab.ZONE
    named = _h3_server.H3Server(LOOP, certificate=the_lab.site_certificate)
    default = _h3_server.H3Server(LOOP)
    try:
        assert _tcp_handshake(named, the_lab.ca, name) == (True, ""), "TCP: the certificate of the lab covers the name and its CA is the one the client trusts"
        assert _quic_handshake(named, the_lab.ca, name) == (True, ""), "QUIC: the same certificate"
        tcp, why = _tcp_handshake(default, the_lab.ca, name)
        assert not tcp and "certificate" in why.lower(), "by default the server has the self-signed certificate of its address, which names no zone name and no CA of the lab signed: %s" % why
        quic, why = _quic_handshake(default, the_lab.ca, name)
        assert not quic, "by default QUIC has the self-signed certificate too: %s" % why
    finally:
        named.close()
        default.close()


def test_ours_on_no_page_is_given_the_provider_of_the_lab_and_the_prefs_of_the_test_after_it_and_none_by_default(the_lab, tmp_path, monkeypatch):
    made: List[dict] = []

    class FakePage:
        def goto(self, *args: Any, **kwargs: Any) -> None:
            return None

    class FakeSession:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            made.append(kwargs)

        def __enter__(self) -> Any:
            return SimpleNamespace(browser=SimpleNamespace(new_page=lambda **kw: FakePage()))

        def __exit__(self, *exc: Any) -> None:
            return None

        def _patch_new_context_defaults(self, root: Any) -> None:
            return None

    monkeypatch.setattr(lab, "EndingPlaywright", FakeSession)
    monkeypatch.setattr(lab.cells, "copy_trust_model", lambda model, directory: directory)
    with lab.ours_tab(the_lab, "socks5", tmp_path, tmp_path):
        pass
    with lab.ours_tab(the_lab, "socks5", tmp_path, tmp_path, extra_prefs={"network.http.http3.disable_when_third_party_roots_found": False}):
        pass
    plain, given = (kwargs["extra_prefs"] for kwargs in made)
    assert plain == the_lab.provider_prefs(), "by default ours is given the provider of the lab and nothing else"
    assert given == the_lab.provider_prefs({"network.http.http3.disable_when_third_party_roots_found": False}), given
