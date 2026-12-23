"""The services of the dual-stack lab (``_dualstack_services``, the zone of ``_dualstack_dns``) do what their docstrings say, on loopback only (127.0.0.1 and ::1).

What is held:

* the record of type HTTPS (RFC 9460) is encoded with its parameters in ascending key order, and an independent reader of the wire form (here, not the encoder's own) finds the alpn, the
  ipv4hint and the ipv6hint in it; the DNS answers A, AAAA and HTTPS of the new names over UDP, NODATA for the HTTPS of a name with no such record and NXDOMAIN for an unknown name;
* the sites answer ``GET /family`` over h2, h1.1 and HTTP/3 (QUIC) with the family the client arrived by and the protocol, CORS and Alt-Svc, on the port of the site and on the port of the hint
  site, and record each request;
* the DoH answers GET and POST over h2 from the zone and records the name, the type and the family of the client, and it listens at both families (the name of the provider has an A and an AAAA); the STUN answers a Binding request over IPv4 and IPv6 with the address and the
  port the request came from; the echoes answer the source address for every host the installed core asks, and ``/cdn-cgi/trace`` as ``ip=`` lines;
* the CA of the lab verifies its leaves (and a client that does not have it refuses them, as does one that asks for another name);
* the families of the echo hosts are the facts of the table, a host the core names and the table lacks stops the services before anything is bound, and no address is written as text;
* the servers of the core's UDP measurement are read from the core, held and served (a literal at its port, a name by its line in the table of facts), with a core of the test;
* with ``--declared-exits`` the echoes and the STUN answer the exit declared for the family of the client, and without it the address the request came from;
* the record of the sites holds the host and the whole query of each request, every connection accepted (a bare TCP one, and a TLS one for ``pre.test`` that sends no request) with the address it came from
  and the order of the events (``seq``); ``/preconnect`` answers a page that only names ``pre.test`` in a preconnect link, and ``/preconnect-plain`` of the plain site ``plain-page`` one that names it over ``http`` at
  the port of the plain site ``plain``: both answer ``/family`` over plain HTTP/1.1 and record their accepts and requests with their own name as ``service``;
* the DNS imports nothing of the services and reads the complete zone from a JSON file;
* the zone answers the names of Firefox's connectivity service as the internet does (example.org A and AAAA, cloudflare-dns.com A, AAAA and a valid HTTPS record, firefox-portal-detection.com A and AAAA at the
  portal server, ipv4only.arpa the two A records of RFC 7050 and no AAAA), and the portal server answers ``/success.txt`` with 200 and ``success\\n``, ``/generate_204`` with 204 and anything else with 404;
* every thread of the services is gone after ``stop``, and the command line prints its ports, serves and closes on the signal.

Needs the IPv6 loopback: without it the tests FAIL and say so (a machine without it cannot run the lab).
"""
from __future__ import annotations

import ast
import asyncio
import base64
import http.client
import inspect
import ipaddress
import json
import os
import signal
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import dataclasses
import types
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

import pytest

import _dualstack_dns as dns
import _dualstack_lab as lab
import _dualstack_services as services
from _doh_servers import DOH_HOST, FakeDoh, DOH_BOOTSTRAP, DOH_PATH, QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS, encode_query
from _waits import wait_until

pytestmark = pytest.mark.unit

LOOP4, LOOP6 = services.LOOPBACK4, services.LOOPBACK6
#: A wait that has not finished in this many seconds is stuck, not slow: a bound for a failure message, never a pace.
DEAD_MAN = 30.0
FAMILY_OF = {LOOP4: 4, LOOP6: 6}


# ---------------------------------------------------------------------------------------------------------------------------------------------- readers of the wire forms (not the encoders')

def _skip_name(packet: bytes, at: int) -> int:
    while True:
        size = packet[at]
        if size & 0xC0 == 0xC0:
            return at + 2
        at += 1
        if size == 0:
            return at
        at += size


def read_message(packet: bytes) -> Tuple[int, List[Tuple[int, bytes]]]:
    """(rcode, [(type, rdata)]) of a DNS response."""
    _ident, flags, questions, answers = struct.unpack(">HHHH", packet[:8])
    at = 12
    for _ in range(questions):
        at = _skip_name(packet, at) + 4
    out: List[Tuple[int, bytes]] = []
    for _ in range(answers):
        at = _skip_name(packet, at)
        rtype, _rclass, _ttl, length = struct.unpack(">HHIH", packet[at:at + 10])
        at += 10
        out.append((rtype, packet[at:at + length]))
        at += length
    return flags & 0xF, out


def read_https(rdata: bytes) -> Tuple[int, str, List[Tuple[int, bytes]]]:
    """(priority, target, [(key, value)] in wire order) of an HTTPS record's RDATA."""
    priority = struct.unpack(">H", rdata[:2])[0]
    at, labels = 2, []
    while rdata[at]:
        labels.append(rdata[at + 1:at + 1 + rdata[at]].decode("ascii"))
        at += 1 + rdata[at]
    at += 1
    params: List[Tuple[int, bytes]] = []
    while at < len(rdata):
        key, length = struct.unpack(">HH", rdata[at:at + 4])
        params.append((key, rdata[at + 4:at + 4 + length]))
        at += 4 + length
    return priority, ".".join(labels) or ".", params


def alpn_ids(value: bytes) -> List[str]:
    out, at = [], 0
    while at < len(value):
        out.append(value[at + 1:at + 1 + value[at]].decode("ascii"))
        at += 1 + value[at]
    return out


def addresses_of(value: bytes, family: int) -> List[str]:
    size = 4 if family == socket.AF_INET else 16
    return [socket.inet_ntop(family, value[i:i + size]) for i in range(0, len(value), size)]


# ---------------------------------------------------------------------------------------------------------------------------------------------- clients

def _context(bundle: Path, alpn: Tuple[str, ...] = ()) -> ssl.SSLContext:
    context = ssl.create_default_context(cafile=str(bundle))
    if alpn:
        context.set_alpn_protocols(list(alpn))
    return context


def h2_request(host: str, port: int, bundle: Path, method: str, path: str, body: bytes = b"", headers: Tuple[Tuple[str, str], ...] = (), server_name: Optional[str] = None) -> Tuple[int, Dict[str, str], bytes]:
    """One request over h2 to ``host``:``port`` with the certificate verified against ``bundle`` for ``server_name`` (the host by default): (status, headers, body)."""
    import h2.config
    import h2.connection
    import h2.events

    with socket.create_connection((host, port), timeout=DEAD_MAN) as raw:
        with _context(bundle, ("h2",)).wrap_socket(raw, server_hostname=server_name or host) as tls:
            assert tls.selected_alpn_protocol() == "h2", "asked for h2 and the server selected %r" % tls.selected_alpn_protocol()
            connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True, header_encoding="utf-8"))
            connection.initiate_connection()
            request = [(":method", method), (":path", path), (":scheme", "https"), (":authority", server_name or host)] + list(headers)
            connection.send_headers(1, request, end_stream=not body)
            if body:
                connection.send_data(1, body, end_stream=True)
            tls.sendall(connection.data_to_send())
            status, response_headers, data = 0, {}, b""
            while True:
                chunk = tls.recv(65536)
                assert chunk, "the server closed the h2 connection before the end of the response to %s %s (status %s, %d bytes so far)" % (method, path, status, len(data))
                for event in connection.receive_data(chunk):
                    if isinstance(event, h2.events.ResponseReceived):
                        response_headers = dict(event.headers)
                        status = int(response_headers[":status"])
                    elif isinstance(event, h2.events.DataReceived):
                        data += event.data
                        connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                    elif isinstance(event, h2.events.StreamEnded):
                        return status, response_headers, data
                tls.sendall(connection.data_to_send())


def h1_get(host: str, port: int, bundle: Path, path: str) -> Tuple[int, Dict[str, str], bytes]:
    connection = http.client.HTTPSConnection(host, port, context=_context(bundle), timeout=DEAD_MAN)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
    finally:
        connection.close()


async def _h3_get(host: str, port: int, bundle: Path, path: Optional[str], server_name: Optional[str] = None) -> Tuple[int, Dict[bytes, bytes], bytes]:
    """One GET over HTTP/3 (``server_name`` is the SNI, the host by default); with ``path`` None the connection is made and closed with no request: (0, {}, b"")."""
    from aioquic.asyncio import connect
    from aioquic.asyncio.protocol import QuicConnectionProtocol
    from aioquic.h3.connection import H3_ALPN, H3Connection
    from aioquic.h3.events import DataReceived, HeadersReceived
    from aioquic.quic.configuration import QuicConfiguration

    class Client(QuicConnectionProtocol):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self.http = H3Connection(self._quic)
            self.headers: Dict[bytes, bytes] = {}
            self.body = b""
            self.ended: "asyncio.Future[None]" = asyncio.get_running_loop().create_future()

        def quic_event_received(self, event: Any) -> None:
            for http_event in self.http.handle_event(event):
                if isinstance(http_event, HeadersReceived):
                    self.headers = dict(http_event.headers)
                elif isinstance(http_event, DataReceived):
                    self.body += http_event.data
                if getattr(http_event, "stream_ended", False) and not self.ended.done():
                    self.ended.set_result(None)

    configuration = QuicConfiguration(is_client=True, alpn_protocols=H3_ALPN, cafile=str(bundle), server_name=server_name)
    async with connect(host, port, configuration=configuration, create_protocol=Client) as client:
        if path is None:
            return 0, {}, b""
        stream = client._quic.get_next_available_stream_id()
        client.http.send_headers(stream, [(b":method", b"GET"), (b":scheme", b"https"), (b":authority", host.encode()), (b":path", path.encode())], end_stream=True)
        client.transmit()
        await asyncio.wait_for(client.ended, DEAD_MAN)
        return int(client.headers[b":status"]), client.headers, client.body


def binding_request(transaction: bytes) -> bytes:
    return b"\x00\x01\x00\x00" + b"\x21\x12\xa4\x42" + transaction


def stun_request(address: str, port: int, times: int = 1) -> Tuple[bytes, bytes, Tuple[str, int]]:
    """One Binding request sent from ``address`` to the server, ``times`` times as one transaction (the second is its retransmission): (the transaction id, the response, the source address and port the client really had)."""
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    transaction = os.urandom(12)
    with socket.socket(family, socket.SOCK_DGRAM) as client:
        client.settimeout(DEAD_MAN)
        client.bind((address, 0))
        for _ in range(times):
            client.sendto(binding_request(transaction), (address, port))
        response, _peer = client.recvfrom(2048)
        return transaction, response, client.getsockname()[:2]


def read_xor_mapped(response: bytes, transaction: bytes) -> Tuple[str, int]:
    """The address and port of the XOR-MAPPED-ADDRESS of a Binding success response, undone by the rule of RFC 5389 section 15.2."""
    assert response[0:2] == b"\x01\x01" and response[4:8] == b"\x21\x12\xa4\x42" and response[8:20] == transaction, "not a Binding success response to this request: %r" % response[:20]
    length = struct.unpack(">H", response[2:4])[0]
    assert length == len(response) - 20, "the length of the message says %d, there are %d bytes after the header" % (length, len(response) - 20)
    at = 20
    while at < len(response):
        kind, size = struct.unpack(">HH", response[at:at + 4])
        if kind == 0x0020:
            value = response[at + 4:at + 4 + size]
            family = value[1]
            port = struct.unpack(">H", value[2:4])[0] ^ 0x2112
            mask = b"\x21\x12\xa4\x42" + (transaction if family == 2 else b"")
            raw = bytes(a ^ b for a, b in zip(value[4:], mask))
            return socket.inet_ntop(socket.AF_INET6 if family == 2 else socket.AF_INET, raw), port
        at += 4 + size + (-size % 4)
    pytest.fail("no XOR-MAPPED-ADDRESS in the response: %r" % response)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the running services

class Running(NamedTuple):
    services: services.Services
    ports: Dict[str, int]
    bundle: Path

    def records(self) -> List[Dict[str, Any]]:
        return lab.read_jsonl(self.services.out / services.LOG_NAME)


def _need_ipv6_loopback() -> None:
    try:
        probe = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        probe.bind((LOOP6, 0))
        probe.close()
    except OSError as failure:
        pytest.fail("this machine has no IPv6 loopback address (%s): the dual-stack lab cannot be tested without it" % failure)


@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory):
    _need_ipv6_loopback()
    group = services.Services(services.loopback_plan(), tmp_path_factory.mktemp("services"), namespace="unit")
    ports = group.start()
    try:
        yield Running(group, ports, group.ca_bundle)
    finally:
        leftovers = group.stop()
        assert leftovers == [], "threads of the services outlived their close: %s" % leftovers


def new_records(running: Running, before: int) -> List[Dict[str, Any]]:
    return running.records()[before:]


def requests_since(running: Running, before: int) -> List[Dict[str, Any]]:
    """The records of the requests the sites answered since ``before`` (not the accepts and handshakes of the connections), each without its ``seq``."""
    return [{k: v for k, v in r.items() if k != "seq"} for r in new_records(running, before) if r["service"] == "site" and r.get("event") == "request"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the HTTPS record

def test_an_https_record_is_encoded_with_its_parameters_in_ascending_key_order():
    assert dns.encode_https("1 . alpn=h3") == bytes.fromhex("0001" "00" "0001" "0003" "02" "6833"), "priority 1, target the root, alpn with the id h3 and its length byte"
    written = "1 . ipv6hint=%s alpn=h3,h2 ipv4hint=%s,%s" % (lab.SITE6, lab.SITE4, LOOP4)
    priority, target, params = read_https(dns.encode_https(written))
    assert (priority, target) == (1, "."), "the priority and the target of %r read back as %r and %r" % (written, priority, target)
    keys = [key for key, _value in params]
    assert keys == sorted(keys) == [1, 4, 6], "the SvcParamKeys must be in ascending order (alpn 1, ipv4hint 4, ipv6hint 6), the record has %s" % keys
    by_key = dict(params)
    assert alpn_ids(by_key[1]) == ["h3", "h2"]
    assert addresses_of(by_key[4], socket.AF_INET) == [lab.SITE4, LOOP4]
    assert addresses_of(by_key[6], socket.AF_INET6) == [lab.SITE6]


def test_an_https_record_with_a_parameter_it_does_not_know_is_refused_with_the_word():
    for text, word in (("1 . ech=AAAA", "ech"), ("x .", "x ."), ("1 . alpn=h3 alpn=h2", "alpn")):
        with pytest.raises(ValueError) as caught:
            dns.encode_https(text)
        assert word in str(caught.value), "the refusal of %r must name %r: %s" % (text, word, caught.value)


def _the_ipv6_of_the_doh() -> str:
    """The IPv6 address the zone gives the name of the DoH of the tests: exactly one, of the documentation range of the lab (RFC 3849), read from the zone and written nowhere else."""
    answers = services.build_zone().get(DOH_HOST, {}).get("AAAA", [])
    assert len(answers) == 1 and ipaddress.ip_address(answers[0]).version == 6 and ipaddress.ip_address(answers[0]) in ipaddress.ip_network(lab.v6(0x2001, 0xDB8, 0, 0, 0, 0, 0, 0) + "/32"), \
        "the name of the DoH (%s) has no IPv6 address of the documentation range in the zone of the lab: its AAAA records are %s" % (DOH_HOST, answers)
    return answers[0]


def test_the_zone_names_of_the_services_carry_the_records_the_matrix_needs():
    zone = services.build_zone()
    assert set(zone[services.STUN_HOST]) == {"A", "AAAA"} and zone[services.STUN_HOST]["A"] == [services.STUN_NAME4] and zone[services.STUN_HOST]["AAAA"] == [services.STUN_NAME6]
    hint = zone[services.HINT_HOST]
    assert hint["A"] == [lab.SITE4] and hint["AAAA"] == [lab.SITE6]
    priority, target, params = read_https(dns.encode_https(hint["HTTPS"][0]))
    by_key = dict(params)
    assert (priority, target, alpn_ids(by_key[1])) == (1, ".", ["h3", "h2"]), "the HTTPS record of h3hint.test must say priority 1, target the owner, alpn h3 and h2"
    assert 3 not in by_key, "the record names no port: a client uses 443, which is where the hint site is served"
    assert addresses_of(by_key[4], socket.AF_INET) == [lab.SITE4] and addresses_of(by_key[6], socket.AF_INET6) == [lab.SITE6]
    assert zone[DOH_HOST]["A"] == [DOH_BOOTSTRAP] and set(zone[DOH_HOST]) == {"A", "AAAA"}, "the provider of the tests is found by its name at both families: its address of bootstrap (A) and an IPv6 address (AAAA): %s" % zone[DOH_HOST]
    assert _the_ipv6_of_the_doh() in zone[DOH_HOST]["AAAA"]
    assert set(lab.ZONE_RECORDS) <= set(zone) and all(zone[name] == lab.ZONE_RECORDS[name] for name in lab.ZONE_RECORDS), "the names of the lab stay as they are"


def test_the_dns_answers_a_aaaa_and_https_over_udp_and_the_rest_as_it_did():
    _need_ipv6_loopback()
    zone = services.build_zone()
    server = dns.ZoneServer([LOOP4], 0, zone, None, "unit")
    server.start()
    try:
        port = server.ports[(LOOP4, "udp")]

        def ask(name: str, qtype: int) -> Tuple[int, List[Tuple[int, bytes]]]:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                client.settimeout(DEAD_MAN)
                client.sendto(encode_query(name, qtype), (LOOP4, port))
                return read_message(client.recvfrom(4096)[0])

        assert ask(services.HINT_HOST, QTYPE_A) == (0, [(QTYPE_A, socket.inet_pton(socket.AF_INET, lab.SITE4))])
        assert ask(services.HINT_HOST, QTYPE_AAAA) == (0, [(QTYPE_AAAA, socket.inet_pton(socket.AF_INET6, lab.SITE6))])
        rcode, answers = ask(services.HINT_HOST, QTYPE_HTTPS)
        assert rcode == 0 and [t for t, _r in answers] == [QTYPE_HTTPS], "the HTTPS query of h3hint.test must be answered with one type 65 record: %s %s" % (rcode, answers)
        assert answers[0][1] == dns.encode_https(zone[services.HINT_HOST]["HTTPS"][0])
        assert ask(lab.NAMES["dual"], QTYPE_HTTPS) == (0, []), "the HTTPS query of a name with no such record is NODATA"
        assert ask("unknown.test", QTYPE_A)[0] == dns.NXDOMAIN
    finally:
        server.stop()


def test_the_dns_leaves_no_thread_alive_the_moment_stop_returns():
    """On Linux ``close`` leaves a thread blocked in ``recvfrom`` or ``accept`` where it is: ``stop`` must wake the loops and the connections, and wait for them."""
    before = set(threading.enumerate())
    server = dns.ZoneServer([LOOP4], 0, services.build_zone(), None, "unit")
    server.start()
    started = [t for t in threading.enumerate() if t not in before]
    workers = [t for t in started if t.name.startswith("lab-dns-worker-")]
    loops = [t for t in started if t not in workers]
    assert len(workers) == lab.WORKERS, "the %d workers of the pool were expected, named lab-dns-worker-N: %s" % (lab.WORKERS, [t.name for t in started])
    assert len(loops) == 2, "one loop for UDP and one for TCP were expected besides the workers: %s" % [t.name for t in loops]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(DEAD_MAN)
        client.sendto(encode_query(lab.NAMES["dual"], QTYPE_A), (LOOP4, server.ports[(LOOP4, "udp")]))
        assert read_message(client.recvfrom(4096)[0])[0] == 0
    with socket.create_connection((LOOP4, server.ports[(LOOP4, "tcp")]), timeout=DEAD_MAN) as stream:     # left open: its thread is waiting for the next question
        query = encode_query(lab.NAMES["dual"], QTYPE_A)
        stream.sendall(struct.pack(">H", len(query)) + query)
        size = struct.unpack(">H", _read_stream(stream, 2))[0]
        assert read_message(_read_stream(stream, size))[0] == 0
        assert len([t for t in threading.enumerate() if t not in before]) == len(started), "the connection must be served by a worker that was there: it adds no thread"
        server.stop()
        alive = sorted(t.name for t in threading.enumerate() if t not in before)
    assert alive == [], "threads of the DNS still alive the moment stop returned: %s" % alive


def test_the_dns_keeps_answering_over_udp_after_a_client_that_left_before_the_answer():
    """On Windows the ICMP "port unreachable" of an answer sent to a client that had closed its socket made the next ``recvfrom`` raise, and the loop of UDP ended: the DNS answered nothing over UDP
    again (run 49061443448, windows.3: the DNS did not answer the proxies or the retail any more)."""
    server = dns.ZoneServer([LOOP4], 0, services.build_zone(), None, "unit")
    server.start()
    try:
        address = (LOOP4, server.ports[(LOOP4, "udp")])
        query = encode_query(lab.NAMES["dual"], QTYPE_A)

        def ask() -> int:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                client.settimeout(DEAD_MAN)
                client.sendto(query, address)
                return read_message(client.recvfrom(4096)[0])[0]

        assert ask() == 0, "the first question must be answered"
        gone = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        gone.sendto(query, address)
        gone.close()      # the answer goes to a port nobody listens on any more
        assert ask() == 0, "a question asked after a client left before its answer must be answered"
        assert ask() == 0, "and the next one too"
        alive = [t.name for t in server._threads if t.is_alive()]
        assert len(alive) == 2, "the loops of UDP and TCP must both be alive: %s" % alive
    finally:
        server.stop()


def _read_stream(stream: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = stream.recv(size - len(data))
        assert chunk, "the DNS closed the connection before the answer was complete"
        data += chunk
    return data


# ---------------------------------------------------------------------------------------------------------------------------------------------- the sites

@pytest.mark.parametrize("address", [LOOP4, LOOP6])
def test_the_site_answers_family_over_h2_with_cors_and_alt_svc(running, address):
    before = len(running.records())
    port = running.ports["site"]
    status, headers, body = h2_request(address, port, running.bundle, "GET", "/family", server_name=lab.NAMES["dual"])
    assert status == 200, "GET /family over h2 at %s: status %s" % (address, status)
    assert json.loads(body) == {"family": FAMILY_OF[address], "protocol": "h2"}, "the body at %s was %r" % (address, body)
    assert headers["access-control-allow-origin"] == "*" and headers["alt-svc"] == 'h3=":%d"' % port, "the headers at %s were %s" % (address, headers)
    seen = requests_since(running, before)
    assert [{k: v for k, v in r.items() if k != "conn"} for r in seen] == [
        {"service": "site", "event": "request", "transport": "tcp", "family": FAMILY_OF[address], "alpn": "h2", "host": lab.NAMES["dual"], "path": "/family", "query": "", "port": port,
         "client": "unknown", "ns": "unit", "accept_encoding": None, "available_dictionary": None}], \
        "the record of the site must hold the family, the ALPN, the host and the path of the request: %s" % new_records(running, before)
    assert h2_request(address, port, running.bundle, "GET", "/other")[0] == 404, "any other path is a 404"


@pytest.mark.parametrize("address", [LOOP4, LOOP6])
def test_the_site_answers_family_over_h1(running, address):
    before = len(running.records())
    status, headers, body = h1_get(address, running.ports["site"], running.bundle, "/family")
    assert status == 200 and json.loads(body) == {"family": FAMILY_OF[address], "protocol": "h1"}, "h1.1 at %s: status %s, body %r" % (address, status, body)
    assert headers["access-control-allow-origin"] == "*" and headers["alt-svc"] == 'h3=":%d"' % running.ports["site"]
    assert [(r["transport"], r["alpn"], r["family"]) for r in requests_since(running, before)] == [("tcp", "http/1.1", FAMILY_OF[address])]


@pytest.mark.parametrize("address", [LOOP4, LOOP6])
def test_the_site_answers_family_over_http3_on_the_same_port(running, address):
    before = len(running.records())
    port = running.ports["site"]
    status, headers, body = asyncio.run(_h3_get(address, port, running.bundle, "/family"))
    assert status == 200 and json.loads(body) == {"family": FAMILY_OF[address], "protocol": "h3"}, "HTTP/3 at %s:%d: status %s, body %r" % (address, port, status, body)
    assert headers[b"access-control-allow-origin"] == b"*" and headers[b"alt-svc"] == b'h3=":%d"' % port
    assert [(r["transport"], r["alpn"], r["family"], r["path"]) for r in requests_since(running, before)] == [("quic", "h3", FAMILY_OF[address], "/family")], \
        "the record of the QUIC connection: %s" % new_records(running, before)


def test_the_hint_site_serves_the_same_site_on_its_own_port(running):
    assert running.ports["hint"] != running.ports["site"], "the hint site is its own port (443 in the lab), the site's is the system's pick"
    for address in (LOOP4, LOOP6):
        status, headers, body = h2_request(address, running.ports["hint"], running.bundle, "GET", "/family", server_name=services.HINT_HOST)
        assert status == 200 and json.loads(body) == {"family": FAMILY_OF[address], "protocol": "h2"}
        assert headers["alt-svc"] == 'h3=":%d"' % running.ports["hint"], "the Alt-Svc of the hint site names its own port: %s" % headers
    status, _headers, body = asyncio.run(_h3_get(LOOP6, running.ports["hint"], running.bundle, "/family"))
    assert status == 200 and json.loads(body)["protocol"] == "h3", "the hint site speaks HTTP/3 on its port: %s %r" % (status, body)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the authority

def test_the_ca_verifies_its_leaves_and_a_client_without_it_refuses_them(running):
    from cryptography import x509

    ca = x509.load_pem_x509_certificate(running.bundle.read_bytes())
    leaves = sorted((running.services.out / services.LEAVES).glob("*.pem"))
    assert [p.stem for p in leaves] == ["doh", "echo", "mozilla", "site"], "one leaf per service: %s" % [p.name for p in leaves]
    for path in leaves:
        leaf = x509.load_pem_x509_certificate(path.read_bytes())
        leaf.verify_directly_issued_by(ca)
        assert leaf.issuer == ca.subject and leaf.issuer != leaf.subject, "%s must be signed by the CA of the lab, not by itself" % path.name
    site = x509.load_pem_x509_certificate((running.services.out / services.LEAVES / "site.pem").read_bytes())
    san = site.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert set(san.get_values_for_type(x509.DNSName)) == set(lab.NAMES.values()) | {services.HINT_HOST, services.PRE_HOST}
    assert {str(a) for a in san.get_values_for_type(x509.IPAddress)} == {LOOP4, LOOP6}
    with socket.create_connection((LOOP4, running.ports["site"]), timeout=DEAD_MAN) as raw:
        with pytest.raises(ssl.SSLCertVerificationError):
            ssl.create_default_context().wrap_socket(raw, server_hostname=LOOP4)      # the system's own authorities: the lab's is not among them
    with socket.create_connection((LOOP4, running.ports["site"]), timeout=DEAD_MAN) as raw:
        with pytest.raises(ssl.SSLCertVerificationError):
            _context(running.bundle).wrap_socket(raw, server_hostname="not-in-the-certificate.test")      # the CA is trusted, the name is not the leaf's


# ---------------------------------------------------------------------------------------------------------------------------------------------- the DoH

def _dns_wire(name: str, qtype: int) -> bytes:
    return encode_query(name, qtype)


def test_the_doh_answers_post_and_get_from_the_zone_and_records_the_query(running):
    zone = services.build_zone()
    port = running.ports["doh"]
    before = len(running.records())
    status, headers, body = h2_request(LOOP4, port, running.bundle, "POST", DOH_PATH, _dns_wire(services.HINT_HOST, QTYPE_HTTPS),
                                       headers=(("content-type", "application/dns-message"),), server_name=LOOP4)
    assert status == 200 and headers["content-type"] == "application/dns-message", "DoH POST over h2 at the address of the provider: status %s, headers %s" % (status, headers)
    rcode, answers = read_message(body)
    assert rcode == 0 and answers == [(QTYPE_HTTPS, dns.encode_https(zone[services.HINT_HOST]["HTTPS"][0]))], "the HTTPS answer of the zone: %s %s" % (rcode, answers)
    query = base64.urlsafe_b64encode(_dns_wire(lab.NAMES["dual"], QTYPE_AAAA)).rstrip(b"=").decode("ascii")
    status, _headers, body = h2_request(LOOP4, port, running.bundle, "GET", "%s?dns=%s" % (DOH_PATH, query), server_name=DOH_HOST)
    assert status == 200 and read_message(body) == (0, [(QTYPE_AAAA, socket.inet_pton(socket.AF_INET6, lab.SITE6))]), "DoH GET for the name of the provider: status %s, %r" % (status, body)
    status, _headers, body = h2_request(LOOP4, port, running.bundle, "GET", "%s?dns=%s" % (DOH_PATH, base64.urlsafe_b64encode(_dns_wire(lab.NAMES["dual"], QTYPE_A)).rstrip(b"=").decode()),
                                        server_name=DOH_HOST)
    assert read_message(body) == (0, [(QTYPE_A, socket.inet_pton(socket.AF_INET, lab.SITE4))])
    assert read_message(h2_request(LOOP4, port, running.bundle, "POST", DOH_PATH, _dns_wire("unknown.test", QTYPE_A), headers=(("content-type", "application/dns-message"),),
                                   server_name=DOH_HOST)[2])[0] == dns.NXDOMAIN
    assert [(r["name"], r["type"], r["family"], r["method"]) for r in new_records(running, before) if r["service"] == "doh"] == [
        (services.HINT_HOST, "HTTPS", 4, "POST"), (lab.NAMES["dual"], "AAAA", 4, "GET"), (lab.NAMES["dual"], "A", 4, "GET"), ("unknown.test", "A", 4, "POST")], \
        "the record of the DoH must hold the name, the type and the family of each query: %s" % new_records(running, before)


def test_the_dns_of_the_exit_answers_the_a_and_the_aaaa_of_the_name_of_the_doh():
    """An exit with only IPv6 reaches the DoH of the tests by its name: the lab's DNS, which the fake proxies ask to resolve a name (``DnsResolver``: SOCKS5 DOMAINNAME, CONNECT by name), gives
    both the IPv4 address of bootstrap and the IPv6 address of the provider."""
    from _dualstack_proxies import DnsResolver

    doh6 = _the_ipv6_of_the_doh()
    server = dns.ZoneServer([LOOP4], 0, services.build_zone(), None, "unit")
    server.start()
    try:
        port = server.ports[(LOOP4, "udp")]

        def ask(qtype: int) -> Tuple[int, List[Tuple[int, bytes]]]:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                client.settimeout(DEAD_MAN)
                client.sendto(encode_query(DOH_HOST, qtype), (LOOP4, port))
                return read_message(client.recvfrom(4096)[0])

        assert ask(QTYPE_A) == (0, [(QTYPE_A, socket.inet_pton(socket.AF_INET, DOH_BOOTSTRAP))]), "the A of the name of the DoH"
        assert ask(QTYPE_AAAA) == (0, [(QTYPE_AAAA, socket.inet_pton(socket.AF_INET6, doh6))]), "the AAAA of the name of the DoH"
        assert DnsResolver(LOOP4, port)(DOH_HOST) == [(4, DOH_BOOTSTRAP), (6, doh6)], "the resolver of a fake proxy finds both families of the name of the DoH"
    finally:
        server.stop()


def test_the_doh_of_the_lab_listens_at_both_families_with_one_certificate(running):
    """The plan of the lab holds and serves the DoH at its IPv4 address of bootstrap and at its IPv6 address (each family only for a home that has it), and one service answers at both with the
    same certificate; a query that arrives by IPv6 is recorded with family 6."""
    assert [ipaddress.ip_address(a).version for a in services.default_plan().doh] == [4, 6] and [ipaddress.ip_address(a).version for a in services.loopback_plan().doh] == [4, 6], \
        "the DoH listens at the families %s of the lab (%s of the unit tests)" % (services.default_plan().doh, services.loopback_plan().doh)
    doh6 = _the_ipv6_of_the_doh()
    assert services.default_plan().doh == (DOH_BOOTSTRAP, doh6) and services.default_plan(families=(4,)).doh == (DOH_BOOTSTRAP,) and services.default_plan(families=(6,)).doh == (doh6,), \
        "the DoH listens at %s, at %s for a home with IPv4 only and at %s for one with IPv6 only" % (services.default_plan().doh, services.default_plan(families=(4,)).doh, services.default_plan(families=(6,)).doh)
    assert {(4, DOH_BOOTSTRAP), (6, doh6)} <= set(services.addresses_to_hold()), "the lab holds both addresses of the DoH"
    assert services.loopback_plan().doh == (LOOP4, LOOP6)
    before = len(running.records())
    port = running.ports["doh"]
    certificates = []
    for address in (LOOP4, LOOP6):
        client = _held_tls(address, port, DOH_HOST, _context(running.bundle))
        try:
            certificates.append(client.getpeercert(binary_form=True))
        finally:
            client.close()
    _wait_until_ended(lambda: _open_ends_of(running.services.doh), "the connections the test held to the DoH")
    assert certificates[0] == certificates[1], "the DoH presents one certificate at both of its addresses"
    status, _headers, body = h2_request(LOOP6, port, running.bundle, "POST", DOH_PATH, _dns_wire(DOH_HOST, QTYPE_AAAA), headers=(("content-type", "application/dns-message"),), server_name=DOH_HOST)
    assert status == 200 and read_message(body) == (0, [(QTYPE_AAAA, socket.inet_pton(socket.AF_INET6, doh6))]), "the DoH answers the AAAA of its own name at its IPv6 address: %s %r" % (status, body)
    assert [(r["name"], r["type"], r["family"]) for r in new_records(running, before) if r["service"] == "doh"] == [(DOH_HOST, "AAAA", 6)], "the query by IPv6 is recorded with family 6"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the STUN

@pytest.mark.parametrize("address", [LOOP4, LOOP6])
def test_the_stun_answers_with_the_address_the_request_came_from(running, address):
    before = len(running.records())
    transaction, response, source = stun_request(address, running.ports["stun"])
    mapped = read_xor_mapped(response, transaction)
    assert mapped == (address, source[1]), "XOR-MAPPED-ADDRESS must be the address and port the request came from, %s:%d; the server said %s:%d" % (address, source[1], mapped[0], mapped[1])
    assert [{k: v for k, v in r.items() if k != "seq"} for r in new_records(running, before) if r["service"] == "stun"] == [
        {"service": "stun", "family": FAMILY_OF[address], "client": "unknown", "ns": "unit", "via": "lit%d" % FAMILY_OF[address], "port": source[1], "mapped": "other"}]


def test_the_stun_does_not_answer_what_is_not_a_binding_request():
    assert services.binding_response(b"\x00\x01" + b"\x00" * 6, (LOOP4, 1)) is None, "a datagram shorter than a STUN header"
    assert services.binding_response(b"\x00\x02\x00\x00" + b"\x21\x12\xa4\x42" + b"\x00" * 12, (LOOP4, 1)) is None, "another method"
    assert services.binding_response(b"\x00\x01\x00\x00" + b"\x00" * 16, (LOOP4, 1)) is None, "no magic cookie"


def test_stun_test_has_addresses_of_its_own_that_the_lab_holds_and_the_stun_listens_on_at_the_port_of_the_literals():
    named = (services.STUN_NAME4, services.STUN_NAME6)
    others = {services.STUN4, services.STUN6, services.ECHO4, services.ECHO6, services.EXAMPLE4, services.EXAMPLE6, services.HTTPS_CHECK4, services.HTTPS_CHECK6, services.PORTAL4, services.PORTAL6,
              lab.SITE4, lab.SITE6, lab.DNS4, lab.DNS6, DOH_BOOTSTRAP, _the_ipv6_of_the_doh()}
    assert not set(named) & others and len(set(named)) == 2, "the addresses of the name are the name's alone"
    assert [ipaddress.ip_address(a).version for a in named] == [4, 6]
    zone = services.build_zone()
    assert zone[services.STUN_HOST] == {"A": [services.STUN_NAME4], "AAAA": [services.STUN_NAME6]}
    assert services.STUN_NAME4 not in (services.STUN4, services.STUN6) and services.STUN_NAME6 not in (services.STUN4, services.STUN6)
    assert services.default_plan().stun == (services.STUN4, services.STUN6) + named, "the STUN listens at the literals and at the addresses of the name, one port for all"
    assert {(4, services.STUN_NAME4), (6, services.STUN_NAME6)} <= set(services.addresses_to_hold()), "the lab holds them (the server namespace on Linux, the adapter on Windows)"
    assert zone[services.STUN_HOST]["A"] != [services.STUN4] and zone[services.STUN_HOST]["AAAA"] != [services.STUN6], "the name no longer leads to the literals"


def test_the_services_open_the_stun_at_the_literals_and_at_the_addresses_of_the_name_at_one_port(tmp_path, monkeypatch):
    _need_ipv6_loopback()
    asked: List[Tuple[Tuple[str, ...], Tuple[str, ...], int]] = []
    real = services.open_sockets

    def spy(addresses, kinds, port):
        if services.STUN_NAME4 in addresses:
            asked.append((tuple(addresses), tuple(kinds), port))
            addresses = list(dict.fromkeys(LOOP6 if ":" in a else LOOP4 for a in addresses))      # the lab's addresses are not the machine's: the spy binds the loopbacks instead
        return real(addresses, kinds, port)

    monkeypatch.setattr(services, "open_sockets", spy)
    plan = dataclasses.replace(services.loopback_plan(), stun=services.default_plan().stun, stun_port=0)
    group = services.Services(plan, tmp_path / "services", namespace="unit")
    group.start()
    try:
        assert asked == [((services.STUN4, services.STUN6, services.STUN_NAME4, services.STUN_NAME6), ("udp",), 0)], "one open of the four addresses at one port: %s" % asked
    finally:
        assert group.stop() == []


def _is_address(value: Any) -> bool:
    try:
        ipaddress.ip_address(str(value))
        return True
    except ValueError:
        return False


def test_the_record_of_the_stun_carries_the_server_of_the_page_the_source_port_and_the_class_of_the_answer_and_no_address(tmp_path, monkeypatch):
    monkeypatch.setattr(services, "STUN_NAME4", LOOP4)
    records: List[Dict[str, Any]] = []
    on_name, on_literal = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
    on_name.bind((LOOP4, 0))
    on_literal.bind(("127.0.0.2", 0))
    server = services.StunServer([on_name, on_literal], records.append)
    server.start()
    try:
        for target, via in ((on_name, "name"), (on_literal, "lit4")):
            transaction, response, source = stun_request(LOOP4 if via == "name" else "127.0.0.2", target.getsockname()[1], times=2 if via == "name" else 1)
            assert read_xor_mapped(response, transaction) == (source[0], source[1])
            record = records[-1]
            assert record["via"] == via and record["port"] == source[1] and record["mapped"] == "other", "via %s: %s" % (via, record)
            assert not any(ipaddress.ip_address(str(v)) for v in record.values() if _is_address(v)) and "127.0.0" not in json.dumps(record), "no address in a record: %s" % record
    finally:
        assert server.stop() == []
    assert [r["via"] for r in records] == ["name", "lit4"]
    # the class is the one the cells give a candidate's address: a private address of the plan reads as the plan names it
    client = lab.CLIENTS[0].v4.client
    assert services._classifier()(client) == "%s.lan4" % lab.CLIENTS[0].label
    assert services.via_of(services.STUN_NAME6) == "name" and services.via_of(services.STUN6) == "lit6" and services.via_of(services.STUN4) == "lit4"


def test_the_name_of_the_stun_answers_a_client_after_the_literal_did_whatever_order_its_requests_arrive_in():
    """Two addresses of the server report the same candidate back, and nICEr keeps one or two of them by which answer comes first (nr_ice_component_maybe_prune_candidate): the server fixes the order, the literal
    first. Three clients at once, of two families, each asking the name BEFORE the literal: the literal of one client releases only that client's name."""
    records: List[Dict[str, Any]] = []
    sockets = {}
    for which, address in (("name4", LOOP4), ("lit4", "127.0.0.2"), ("name6", LOOP6), ("lit6", LOOP6)):
        sockets[which] = socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_DGRAM)
        sockets[which].bind((address, 0))
    server = services.StunServer(list(sockets.values()), records.append)
    server._via = {sockets[which]: which[:-1] for which in sockets}      # the loopbacks are not the lab's addresses: the test says which socket stands for which server
    server.start()
    clients = []
    try:
        for address, family in ((LOOP4, "4"), (LOOP4, "4"), (LOOP6, "6")):
            client = socket.socket(socket.AF_INET6 if family == "6" else socket.AF_INET, socket.SOCK_DGRAM)
            client.settimeout(DEAD_MAN)
            client.bind((address, 0))
            clients.append((client, family))
        for turn in ("its first request", "the same port again, as a later client that reuses it"):
            asked = [(client, family, os.urandom(12), os.urandom(12)) for client, family in clients]
            for client, family, by_name, _by_literal in asked:
                client.sendto(binding_request(by_name), sockets["name" + family].getsockname()[:2])
            for client, family, by_name, by_literal in reversed(asked):
                client.sendto(binding_request(by_literal), sockets["lit" + family].getsockname()[:2])
                answered = [client.recvfrom(2048)[0][8:20] for _ in range(2)]
                assert answered == [by_literal, by_name], "%s, the client of family %s was answered %s: the literal first, then the name" % (turn, family, ["literal" if t == by_literal else "name" if t == by_name else "another" for t in answered])
    finally:
        for client, _family in clients:
            client.close()
        assert server.stop() == []
    assert [r["via"] for r in records] == ["lit", "name"] * 6, "one record for each answer, in the order the answers left: %s" % [r["via"] for r in records]


def test_the_name_of_the_stun_answers_a_client_with_no_literal_server_at_the_retransmission():
    records: List[Dict[str, Any]] = []
    on_name = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    on_name.bind((LOOP4, 0))
    server = services.StunServer([on_name], records.append)
    server._via = {on_name: services.VIA_NAME}
    server.start()
    try:
        transaction, response, source = stun_request(LOOP4, on_name.getsockname()[1], times=2)
        assert read_xor_mapped(response, transaction) == (source[0], source[1])
    finally:
        assert server.stop() == []
    assert [r["via"] for r in records] == ["name"], "the request the server held has no record, its retransmission is answered once: %s" % records


# ---------------------------------------------------------------------------------------------------------------------------------------------- the echoes

def _echo_ask(running: Running, address: str, host: str, path: str) -> Tuple[str, str]:
    """(the body of the answer, the address the client really had) of a request for ``host`` made to the echo at ``address``, the certificate verified for ``host``."""
    with socket.create_connection((address, running.ports["echo"]), timeout=DEAD_MAN) as raw:
        with _context(running.bundle).wrap_socket(raw, server_hostname=host) as tls:
            tls.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % (path, host)).encode("ascii"))
            data = b""
            while True:
                chunk = tls.recv(65536)
                if not chunk:
                    break
                data += chunk
            head, _, body = data.partition(b"\r\n\r\n")
            assert head.startswith(b"HTTP/1.1 200"), "the echo for %s answered %r" % (host, head[:60])
            return body.decode("utf-8"), tls.getsockname()[0]


def _nodelay_of_the_server_end(client: socket.socket, ends: Callable[[], List[socket.socket]]) -> Tuple[int, str]:
    """(the TCP_NODELAY the SERVER end of ``client`` has, the name of that end): the end is found by its peer, the address the client is bound to, among ``ends()`` as the server holds them. The wait is on the
    condition that the server has taken the connection (``DEAD_MAN`` only bounds a server that never does)."""
    wanted = tuple(client.getsockname()[:2])

    def found() -> Optional[socket.socket]:
        for end in ends():
            try:
                if tuple(end.getpeername()[:2]) == wanted:
                    return end
            except OSError:
                continue                  # a socket the server closed, or one a TLS socket detached
        return None

    assert wait_until(lambda: found() is not None, DEAD_MAN, lambda: time.sleep(0.05)), "the server did not take the connection from %s in %.0f s" % (wanted, DEAD_MAN)
    end = found()
    assert end is not None
    return end.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY), "the server end %s of the connection from %s" % (end.getsockname()[:2], wanted)


def _held_tls(address: str, port: int, server_name: str, context: ssl.SSLContext) -> socket.socket:
    """A TLS client connected to ``address``:``port`` whose handshake is done and that sends nothing, so the server keeps the connection open while it is read."""
    raw = socket.create_connection((address, port), timeout=DEAD_MAN)
    try:
        return context.wrap_socket(raw, server_hostname=server_name)
    except BaseException:
        raw.close()
        raise


def _pump() -> None:
    """What a wait on a service does between two looks (the waits that end a test; a test of those waits puts its own in its place)."""
    time.sleep(0.05)


def _live_ends(group: services.Services) -> List[socket.socket]:
    """Every socket a TCP service of ``group`` still holds for a connection it has not finished with (a connection leaves this set after its record of an error, if it has one, is written)."""
    found: List[socket.socket] = []
    for service in [s for part in group._parts for s in getattr(part, "_services", [])] + list(group._doh_services):
        with service._lock:
            found += list(service._live)
    return found


def _open_ends_of(server: Any) -> List[ssl.SSLSocket]:
    """The TLS sockets of the connections a DoH server (``FakeDoh``, ``LabDoh``) has not finished with."""
    with server._lock:
        return [tls for _via, tls in server._open]


def _wait_until_ended(ends: Callable[[], List[Any]], what: str) -> None:
    """The wait that closes a test which left a connection to a service of the lab: until ``ends()`` is empty, that is until the service has finished with the connection (and written its record, an error with no host or
    name when the client closed it before the request; the record stays in the log). The condition is the end, ``DEAD_MAN`` only bounds a service that never ends it, as a red that names ``what`` has to be ended."""
    assert wait_until(lambda: not ends(), DEAD_MAN, lambda: _pump()), "blocked: %s still held by the services %.0f s after the test closed its end; the test must not return before the service has ended it" % (what, DEAD_MAN)


@pytest.mark.parametrize("road", ["lab-service", "its-own-listener"])
def test_a_connection_the_doh_accepts_has_tcp_nodelay_on_the_socket_that_serves_it(running, road):
    """The DoH is ours only (retail in the matrix resolves by the system resolver, the lab's DNS, never by a DoH): its server end must not keep Nagle's algorithm, as the Go and nginx servers it imitates do not (see ``_tcp_nodelay``).
    The lab's DoH takes the connections its service hands over (``_serve_doh``), a ``FakeDoh`` also those of its own listener; both go through ``serve``."""
    own = FakeDoh() if road == "its-own-listener" else None
    server = own if own is not None else running.services.doh
    assert server is not None
    if own is not None:
        context = ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        address, port = LOOP4, own.port
    else:
        context = _context(running.bundle)
        address, port = LOOP4, running.ports["doh"]

    def ends() -> List[socket.socket]:
        return _open_ends_of(server)

    try:
        client = _held_tls(address, port, DOH_HOST, context)
        try:
            value, what = _nodelay_of_the_server_end(client, ends)
        finally:
            client.close()
        _wait_until_ended(ends, "the connection the test held to the DoH (%s)" % road)
    finally:
        if own is not None:
            own.close()
    assert value != 0, "the DoH (%s) serves on %s with TCP_NODELAY %d (0 is Nagle's algorithm on)" % (road, what, value)


@pytest.mark.parametrize("address", [LOOP4, LOOP6])
def test_a_connection_the_echo_accepts_has_tcp_nodelay_on_the_socket_that_serves_it(running, address):
    """The echo the core asks for its exit is ours only: its server end must not keep Nagle's algorithm (see ``_tcp_nodelay``). The client has done the handshake and sent nothing, so the server holds the connection."""
    echoes = [part for part in running.services._parts if isinstance(part, services.EchoServer)]
    assert len(echoes) == 1, "the services run %d echoes" % len(echoes)

    def ends() -> List[socket.socket]:
        live: List[socket.socket] = []
        for service in echoes[0]._services:
            with service._lock:
                live += list(service._live)
        return live

    client = _held_tls(address, running.ports["echo"], sorted(services.echo_hosts()[0])[0], _context(running.bundle))
    try:
        value, what = _nodelay_of_the_server_end(client, ends)
    finally:
        client.close()
    _wait_until_ended(ends, "the connection the test held to the echo")      # the echo records the end of a connection closed before its request, and the test that runs next reads the records
    assert value != 0, "the echo serves on %s with TCP_NODELAY %d (0 is Nagle's algorithm on)" % (what, value)


def test_every_host_the_core_asks_is_answered_with_the_address_of_the_asker(running):
    named, _literals = services.echo_hosts()
    assert named, "the installed core names no echo host: the lab would serve nothing"
    before = len(running.records())
    asked = []
    for host in sorted(named):
        for address in (LOOP4, LOOP6):
            body, source = _echo_ask(running, address, host, "/")
            assert body == source + "\n", "the echo for %s at %s must answer the address of the asker %s, not %r" % (host, address, source, body)
            asked.append((host, FAMILY_OF[address]))
    body, source = _echo_ask(running, LOOP6, sorted(named)[0], services.TRACE_PATH)
    assert body == "ip=%s\n" % source, "the path of a trace answers ip= lines: %r" % body
    window = [r for r in new_records(running, before) if r["service"] == "echo"]
    ended = [r for r in window if "error" in r]
    assert not ended, "%d record(s) of the echo in the window of this test are the end of a connection with an error, not a request (%s): a connection that a test run before this one left open ended while this one asked; " \
        "that test must wait, before it returns, until the services hold none (_wait_until_ended)" % (len(ended), ", ".join(str(r["error"]) for r in ended))
    seen = [(r["host"], r["family"], r["path"]) for r in window]
    assert seen[:-1] == [(h, f, "/") for h, f in asked] and seen[-1] == (sorted(named)[0], 6, services.TRACE_PATH), "the record of the echoes: %s" % seen


def test_the_families_of_the_echo_hosts_in_the_zone_are_the_measured_facts():
    # The measurement of 10/12/2026 (the coordinator of the correction): the families each real host has in DNS.
    measured = {"icanhazip.com": (4, 6), "api64.ipify.org": (4, 6), "api.ipify.org": (4,), "checkip.amazonaws.com": (4,), "ipv4.icanhazip.com": (4,), "api6.ipify.org": (6,), "ipv6.icanhazip.com": (6,)}
    assert services.ECHO_DNS_FAMILIES == measured, "the table of facts is not the measurement it quotes"
    named, _literals = services.echo_hosts()
    zone = services.build_zone()
    for host, families in named.items():
        assert families == measured[host], "%s: the table says %s, the measurement %s" % (host, families, measured[host])
        assert ("A" in zone[host], "AAAA" in zone[host]) == (4 in families, 6 in families), "the zone must copy the families of %s (%s): %s" % (host, families, zone[host])
        assert zone[host].get("A", [services.ECHO4]) == [services.ECHO4] and zone[host].get("AAAA", [services.ECHO6]) == [services.ECHO6]


def test_a_host_the_core_names_and_the_table_lacks_stops_the_services_and_says_which(tmp_path):
    unlisted = "unlisted.example"
    core = types.SimpleNamespace(_IP_ECHO_ENDPOINTS=("https://%s" % unlisted,), _IPV6_ECHO_ENDPOINTS=())
    with pytest.raises(services.UnknownEchoHost) as caught:
        services.echo_hosts(core)
    assert unlisted in str(caught.value) and "ECHO_DNS_FAMILIES" in str(caught.value), "the message must name the host and the table to add it to: %s" % caught.value
    with pytest.raises(services.UnknownEchoHost):
        services.zone_records(core)
    _need_ipv6_loopback()
    out = tmp_path / "out"
    with pytest.raises(services.UnknownEchoHost):
        services.Services(services.loopback_plan(), out, core=core).start()
    assert not out.exists(), "nothing may be created or bound before the echo hosts are known: %s" % list(out.glob("*"))


def test_the_literals_of_the_echoes_of_the_core_are_held_and_served_not_resolved(tmp_path):
    core = types.SimpleNamespace(_IP_ECHO_ENDPOINTS=("https://%s" % next(iter(services.ECHO_DNS_FAMILIES)),), _IPV6_ECHO_ENDPOINTS=(),
                                 _IPV6_LITERAL_ECHO_ENDPOINTS=("https://[%s]/" % lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x99),))
    literal = lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x99)
    named, literals = services.echo_hosts(core)
    assert literals == [(6, literal)] and list(named) == [next(iter(services.ECHO_DNS_FAMILIES))]
    assert (6, literal) in services.addresses_to_hold(core), "a literal of the core is an address the lab must hold"
    assert services.default_plan(core).echo[-1] == literal, "the echoes listen at the literal too"
    assert literal not in services.zone_records(core), "an address is no name of the zone"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the addresses

def test_the_addresses_to_hold_are_documentation_addresses_apart_from_those_of_the_lab():
    held = services.addresses_to_hold()
    assert held, "the services need addresses of their own"
    mine = {address for _family, address in held}
    for family, address in held:
        assert ipaddress.ip_address(address).version == family, "%s is listed as IPv%d" % (address, family)
    assert {services.STUN4, services.STUN6, services.ECHO4, services.ECHO6, DOH_BOOTSTRAP, _the_ipv6_of_the_doh()} <= mine
    core_owned = {a for _f, a in services.echo_hosts()[1]} | {a for _f, a, _p in services.core_stun()[1]}      # the core's own literals are not ours to place in a range
    mine -= core_owned
    documentation = [ipaddress.ip_network(n) for n in (lab.v4(198, 51, 100, 0) + "/24", lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0) + "/48", lab.v4(192, 0, 2, 0) + "/24")]
    for address in mine:
        assert any(ipaddress.ip_address(address) in network for network in documentation), "%s is not in a documentation range" % address
    assert core_owned <= {address for _family, address in held}, "the addresses the core names (its STUN servers) must be held: %s" % sorted(core_owned)
    used = {lab.SITE4, lab.SITE6, lab.DNS4, lab.DNS6}
    for client in lab.CLIENTS:
        for leg in (client.v4, client.v6):
            if leg is not None:
                used |= {leg.client, leg.gateway}
    assert not mine & used, "the services must not take an address the lab's plan already uses: %s" % sorted(mine & used)
    assert len(held) == len(mine | core_owned), "an address listed twice: %s" % held


def test_no_address_is_written_as_text_in_the_services():
    for module in (services, dns):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        written = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                try:
                    ipaddress.ip_address(node.value)
                except ValueError:
                    continue
                written.append(node.value)
        assert written == [], "%s writes addresses as text (build them from numbers, lab.v4 and lab.v6): %s" % (Path(module.__file__).name, written)


# ---------------------------------------------------------------------------------------------------------------------------------------------- closing

def test_every_thread_and_socket_of_the_services_is_closed_after_stop(tmp_path):
    _need_ipv6_loopback()
    before = set(threading.enumerate())
    group = services.Services(services.loopback_plan(), tmp_path / "services", namespace="closing")
    ports = group.start()
    started = {t.name for t in threading.enumerate() if t not in before}
    assert any(name.startswith("dsrv-site-quic") for name in started) and any(name.startswith("dsrv-stun") for name in started), "the services started no threads of their own: %s" % sorted(started)
    h2_request(LOOP4, ports["site"], group.ca_bundle, "GET", "/family")
    idle = socket.create_connection((LOOP6, ports["site"]), timeout=DEAD_MAN)        # a connection that sends nothing, as a browser's speculative one
    asyncio.run(_h3_get(LOOP4, ports["site"], group.ca_bundle, "/family"))
    stun_request(LOOP4, ports["stun"])
    try:
        survivors = group.stop()
    finally:
        idle.close()
    assert survivors == [], "threads that outlived the close: %s" % survivors
    assert wait_until(lambda: not [t for t in threading.enumerate() if t not in before], DEAD_MAN, lambda: time.sleep(0.05)), \
        "threads of the services still alive after stop: %s" % [t.name for t in threading.enumerate() if t not in before]
    for service in ("site", "hint", "doh", "echo"):
        with pytest.raises(OSError):
            socket.create_connection((LOOP4, ports[service]), timeout=DEAD_MAN).close()


def test_the_serve_command_prints_its_ports_and_closes_on_the_signal(tmp_path):
    _need_ipv6_loopback()
    ports_file, errors, out = tmp_path / "ports.json", tmp_path / "stderr.txt", tmp_path / "out"
    argv = [sys.executable, str(Path(services.__file__)), "serve", "--out", str(out), "--ports-file", str(ports_file), "--namespace", "command", "--plan", "loopback"]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    with open(errors, "w", encoding="utf-8") as stderr:
        process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=stderr, text=True, creationflags=flags)
    try:
        assert lab.wait_for_line(process, lab.READY_LINE, DEAD_MAN * 3), "the command did not print %s (exit %r): %s" % (lab.READY_LINE, process.poll(), errors.read_text(encoding="utf-8")[-800:])
        ports = json.loads(ports_file.read_text(encoding="utf-8"))
        assert sorted(ports) == ["doh", "echo", "hint", "mozilla", "plain", "plain-page", "portal", "site", "stun"] and all(p > 0 for p in ports.values()), "the ports file must name each service with its real port: %s" % ports
        bundle = out / services.CA_BUNDLE_NAME
        assert bundle.is_file(), "the bundle of the CA must exist when READY is printed: %s" % list(out.glob("*"))
        assert json.loads(h1_get(LOOP6, ports["site"], bundle, "/family")[2]) == {"family": 6, "protocol": "h1"}
        transaction, response, source = stun_request(LOOP4, ports["stun"])
        assert read_xor_mapped(response, transaction) == (LOOP4, source[1])
        process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGTERM)
        try:
            code = process.wait(DEAD_MAN * 3)
        except subprocess.TimeoutExpired:
            pytest.fail("the command did not close on the signal in %.0f s: %s" % (DEAD_MAN * 3, errors.read_text(encoding="utf-8")[-800:]))
        assert code == 0, "the command must close cleanly on the signal (exit 0), exit %r: %s" % (code, errors.read_text(encoding="utf-8")[-800:])
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    written = lab.read_jsonl(out / services.LOG_NAME)
    assert {r["service"] for r in written} >= {"site", "stun"} and {r["ns"] for r in written} == {"command"}, "the log of the command holds the records of the services it served: %s" % written


# ---------------------------------------------------------------------------------------------------------------------------------------------- the servers of the core's UDP measurement

def _free_udp_port(address: str) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind((address, 0))
        return probe.getsockname()[1]


def test_the_stun_servers_of_the_core_are_read_from_it_held_and_served(tmp_path):
    import invisible_core._udp_exit as udp_exit

    named, literals = services.core_stun()
    assert named == {} or all(host in services.STUN_DNS_FAMILIES for host in named), "a name among the core's STUN servers needs its line in STUN_DNS_FAMILIES: %s" % named
    expected = {(h.strip("[]"), int(n)) for h, _, n in (e.rpartition(":") for e in udp_exit.DEFAULT_STUN_SERVERS)}
    assert {(a, p) for _f, a, p in literals} | {(h, c[1]) for h, c in named.items()} == expected, "the lab must serve the core's STUN servers as the core has them: %s" % expected
    assert {(a, p) for a, p in services.default_plan().core_stun} >= {(a, p) for _f, a, p in literals}
    # a core of the test: one literal (held and served at its port) and the plan of the loopback with that port
    port = _free_udp_port(LOOP4)
    core = types.SimpleNamespace(_IP_ECHO_ENDPOINTS=(), _IPV6_ECHO_ENDPOINTS=(), DEFAULT_STUN_SERVERS=("%s:%d" % (LOOP4, port),))
    assert services.core_stun(core) == ({}, [(4, LOOP4, port)])
    assert (4, LOOP4) in services.addresses_to_hold(core), "the literal address of a STUN server of the core must be held by the lab"
    assert services.default_plan(core).core_stun == ((LOOP4, port),)
    _need_ipv6_loopback()
    plan = dataclasses.replace(services.loopback_plan(), core_stun=((LOOP4, port),))
    group = services.Services(plan, tmp_path / "services", namespace="core", core=core)
    ports = group.start()
    try:
        assert ports["stun_core_0"] == port, "the STUN of the core's measurement must listen at the port the core names: %s" % ports
        transaction, response, source = stun_request(LOOP4, port)
        assert read_xor_mapped(response, transaction) == (LOOP4, source[1])
    finally:
        assert group.stop() == []


def test_a_stun_name_the_core_asks_and_the_table_lacks_stops_the_services(tmp_path):
    unlisted = "unlisted-stun.example"
    core = types.SimpleNamespace(_IP_ECHO_ENDPOINTS=(), _IPV6_ECHO_ENDPOINTS=(), DEFAULT_STUN_SERVERS=("%s:3478" % unlisted,))
    with pytest.raises(services.UnknownStunHost) as caught:
        services.core_stun(core)
    assert unlisted in str(caught.value) and "STUN_DNS_FAMILIES" in str(caught.value), "the message must name the host and the table: %s" % caught.value
    out = tmp_path / "out"
    with pytest.raises(services.UnknownCoreHost):
        services.Services(services.loopback_plan(), out, core=core).start()
    assert not out.exists(), "nothing may be created or bound before the core's hosts are known"
    # a name that the table has is answered by the zone with the lab's STUN addresses and served at the core's port
    listed = types.SimpleNamespace(_IP_ECHO_ENDPOINTS=(), _IPV6_ECHO_ENDPOINTS=(), DEFAULT_STUN_SERVERS=("%s:3478" % unlisted,))
    original = dict(services.STUN_DNS_FAMILIES)
    services.STUN_DNS_FAMILIES[unlisted] = (4,)
    try:
        assert services.zone_records(listed)[unlisted] == {"A": [services.STUN4]}
        assert services.default_plan(listed).core_stun == ((services.STUN4, 3478),)
    finally:
        services.STUN_DNS_FAMILIES.clear()
        services.STUN_DNS_FAMILIES.update(original)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the exits of a host whose addresses are all local

EXIT4 = lab.v4(203, 0, 113, 50)
EXIT6 = lab.v6(0x2001, 0xDB8, 0x651, 0x99, 0, 0, 0, 0x50)


@pytest.fixture(scope="module")
def declared(tmp_path_factory: pytest.TempPathFactory):
    _need_ipv6_loopback()
    group = services.Services(services.loopback_plan(), tmp_path_factory.mktemp("declared"), namespace="declared", declared_exits=services.parse_declared_exits(EXIT4, EXIT6))
    ports = group.start()
    try:
        yield Running(group, ports, group.ca_bundle)
    finally:
        assert group.stop() == []


def test_with_declared_exits_the_echoes_and_the_stun_answer_the_exit_of_the_family_the_client_arrived_by(declared):
    host = sorted(services.echo_hosts()[0])[0]
    for address, exit_address in ((LOOP4, EXIT4), (LOOP6, EXIT6)):
        body, source = _echo_ask(declared, address, host, "/")
        assert source == address and body == exit_address + "\n", "the echo at %s must answer the declared exit %s, not the source: %r" % (address, exit_address, body)
        assert _echo_ask(declared, address, host, services.TRACE_PATH)[0] == "ip=%s\n" % exit_address
        transaction, response, own = stun_request(address, declared.ports["stun"])
        assert read_xor_mapped(response, transaction) == (exit_address, own[1]), "the STUN at %s must map the declared exit with the real port %d" % (address, own[1])
    assert [(r["service"], r["family"]) for r in declared.records() if r["service"] in ("echo", "stun")] == [
        ("echo", 4), ("echo", 4), ("stun", 4), ("echo", 6), ("echo", 6), ("stun", 6)], "the records hold the family of the client in both modes: %s" % declared.records()


#: Another address of the IPv4 loopback (all of 127/8 is the host's own, on Linux and on Windows): a client that has an address of its own, other than the one it reached.
OWN4 = lab.v4(127, 0, 0, 2)


def test_reported_address_is_the_declared_exit_when_the_client_came_from_the_address_it_reached_and_the_source_when_it_came_from_another():
    exits = services.parse_declared_exits(EXIT4, EXIT6)
    assert services.reported_address(LOOP4, exits, LOOP4) == EXIT4 and services.reported_address(LOOP6, exits, LOOP6) == EXIT6, "source and destination are the same address: the declared exit"
    assert services.reported_address("::ffff:" + LOOP4, exits, LOOP4) == EXIT4 and services.reported_address(LOOP6 + "%1", exits, LOOP6) == EXIT6, "the forms of the same address are the same address"
    assert services.reported_address(OWN4, exits, LOOP4) == OWN4 and services.reported_address(lab.v4(127, 0, 0, 9), exits, LOOP4) == lab.v4(127, 0, 0, 9), "a source that is not the address reached is real: it is reported"
    assert services.reported_address(EXIT6, exits, LOOP6) == EXIT6 and services.reported_address(EXIT4, exits, LOOP4) == EXIT4
    assert services.reported_address(LOOP4, exits) == EXIT4, "without the address reached, the exit is declared, as before"
    assert services.reported_address(OWN4, None, LOOP4) == OWN4 and services.reported_address(LOOP4, None, LOOP4) == LOOP4, "without declared exits the source is always the answer"


def test_with_declared_exits_the_echo_and_the_stun_answer_the_real_source_of_a_client_that_did_not_come_from_the_address_it_reached(declared):
    host = sorted(services.echo_hosts()[0])[0]
    before = len(declared.records())
    with socket.create_connection((LOOP4, declared.ports["echo"]), source_address=(OWN4, 0), timeout=DEAD_MAN) as raw:
        with _context(declared.bundle).wrap_socket(raw, server_hostname=host) as tls:
            tls.sendall(("GET / HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % host).encode("ascii"))
            data = b""
            while True:
                chunk = tls.recv(65536)
                if not chunk:
                    break
                data += chunk
    assert data.partition(b"\r\n\r\n")[2] == (OWN4 + "\n").encode(), "the echo must answer the address the client had, not the declared exit %s: %r" % (EXIT4, data)
    transaction = os.urandom(12)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(DEAD_MAN)
        client.bind((OWN4, 0))
        client.sendto(b"\x00\x01\x00\x00" + b"\x21\x12\xa4\x42" + transaction, (LOOP4, declared.ports["stun"]))
        response, _peer = client.recvfrom(2048)
        own_port = client.getsockname()[1]
    assert read_xor_mapped(response, transaction) == (OWN4, own_port), "the STUN must map the address the client had, with its real port"
    assert [(r["service"], r["family"]) for r in declared.records()[before:] if r["service"] in ("echo", "stun")] == [("echo", 4), ("stun", 4)]


@pytest.mark.parametrize("home", [lab.DUAL_STACK, "cli4"])
def test_the_exits_a_windows_home_declares_are_addresses_of_its_adapter(home):
    """The lab holds on the adapter the exit it declares (``--declared-exits``: ``Client.exit_address`` of each family of the home), so that a socket of the proxies can be bound to it."""
    held = {address for address, _prefix in lab.windows_addresses(home)}
    client = lab.client(home)
    assert client.families and all(client.exit_address(family) in held for family in client.families), "an exit of %s is not on the adapter: %s" % (home, [client.exit_address(f) for f in client.families])


@pytest.mark.parametrize("home", [lab.DUAL_STACK, "cli4"])
def test_the_proxies_of_each_namespace_leave_from_an_address_of_their_own_that_the_windows_adapter_holds(home):
    """On Windows the proxies of a namespace are given ``lab.proxy_exits`` as their declared exits: for each family of the home an address of their own, the one Linux gives the namespace (the WAN leg of its router),
    held on the adapter, other than the exit of the home that the direct client has and other than the exit of the other namespace of proxies."""
    held = {address for address, _prefix in lab.windows_addresses(home)}
    client = lab.client(home)
    exits = {label: lab.proxy_exits(label, home) for label in ("px", lab.CONTEXT_PROXY)}
    assert exits["px"] and exits[lab.CONTEXT_PROXY] == lab.context_proxy_exits()[:len(client.families)], exits
    for label, addresses in exits.items():
        assert [ipaddress.ip_address(a).version for a in addresses] == list(client.families), "one exit for each family of %s, IPv4 first: %s" % (home, addresses)
        assert set(addresses) <= held, "the exit of the proxies of %s is not on the adapter: %s" % (label, addresses)
        assert not set(addresses) & set(client.seen), "the proxies of %s would leave from the exit of the direct client %s: %s" % (label, client.seen, addresses)
        assert services.parse_declared_exits(*addresses) == dict(zip(client.families, addresses))
    assert not set(exits["px"]) & set(exits[lab.CONTEXT_PROXY]), "the two namespaces of proxies have an exit each: %s" % exits


def test_with_declared_exits_an_echo_answers_the_exit_of_a_connection_of_a_proxy_and_the_exit_of_the_home_to_a_direct_one(declared):
    """A site reads the exit of the road the connection came by: the socket a proxy opens (bound to its own exit, ``Proxy.open_upstream``) is answered with that exit, a client that connects direct with the declared one."""
    import _dualstack_proxies as px

    host = sorted(services.echo_hosts()[0])[0]
    proxy = px.Proxy(px.ProxyConfig(name="exit-of-the-proxy", kind=px.SOCKS5, host=LOOP4), lambda name: [], declared_exits={4: OWN4})
    raw = proxy.open_upstream(4, LOOP4, declared.ports["echo"])
    with raw:
        with _context(declared.bundle).wrap_socket(raw, server_hostname=host) as tls:
            tls.sendall(("GET / HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % host).encode("ascii"))
            data = b""
            while True:
                chunk = tls.recv(65536)
                if not chunk:
                    break
                data += chunk
    assert data.partition(b"\r\n\r\n")[2] == (OWN4 + "\n").encode(), "the echo must answer the exit of the proxy %s: %r" % (OWN4, data)
    direct, source = _echo_ask(declared, LOOP4, host, "/")
    assert direct == EXIT4 + "\n" and source == LOOP4 and OWN4 != EXIT4, "the direct client reads the declared exit of the home, not the one of the proxy: %r" % direct


def test_without_declared_exits_the_echo_and_the_stun_answer_the_source(running):
    host = sorted(services.echo_hosts()[0])[0]
    for address in (LOOP4, LOOP6):
        body, source = _echo_ask(running, address, host, "/")
        assert body == source + "\n" == address + "\n", "no exit declared: the echo answers the address the request came from, %s, not %r" % (address, body)
        transaction, response, own = stun_request(address, running.ports["stun"])
        assert read_xor_mapped(response, transaction) == (address, own[1])


def test_declared_exits_are_one_address_of_each_family_in_order():
    assert services.parse_declared_exits(EXIT4, EXIT6) == {4: EXIT4, 6: EXIT6}
    for v4, v6 in ((EXIT6, EXIT4), (EXIT4, EXIT4), ("not-an-address", EXIT6)):
        with pytest.raises(ValueError) as caught:
            services.parse_declared_exits(v4, v6)
        assert "--declared-exits" in str(caught.value), "the refusal must say which option: %s" % caught.value
    assert services.reported_address("::ffff:" + LOOP4, None) == LOOP4 and services.reported_address("::ffff:" + LOOP4, {4: EXIT4, 6: EXIT6}) == EXIT4, "an IPv4-mapped source is a family 4 client"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the DNS reads its zone from a file

def test_the_dns_imports_nothing_of_the_services_and_reads_the_complete_zone_from_a_file(tmp_path):
    tree = ast.parse(Path(dns.__file__).read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names} | {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert "_dualstack_services" not in imported, "the dependency goes one way, from the services to the DNS: %s" % sorted(m for m in imported if m)
    path = tmp_path / "zone.json"
    services.write_zone(path)
    assert dns.load_zone(path) == services.build_zone(), "the file must hold the complete zone, the names of the lab and of the services"
    assert dns.build_zone() == {name: dict(records) for name, records in lab.ZONE_RECORDS.items()}, "with nothing handed in the zone is the lab's alone"
    with pytest.raises(ValueError):
        dns.build_zone({lab.NAMES["dual"]: {"A": [LOOP4]}})
    command = subprocess.run([sys.executable, str(Path(services.__file__)), "zone", "--out", str(tmp_path / "from-command.json")], capture_output=True, text=True, timeout=DEAD_MAN * 3)
    assert command.returncode == 0 and dns.load_zone(tmp_path / "from-command.json") == services.build_zone(), "the zone command must write the same zone: %s" % command.stderr[-400:]


def test_the_echoes_of_a_core_that_asks_by_question_are_read_too(tmp_path):
    seen, v4, v6 = "api64.ipify.org", "api.ipify.org", "api6.ipify.org"
    literal4, literal6 = lab.v4(192, 0, 2, 201), lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x98)
    core = types.SimpleNamespace(_NAME_ECHOES={"seen": ("https://%s" % seen,), "v4": ("https://%s" % v4,), "v6": ("https://%s" % v6,)},
                                 _LITERAL_ECHOES={"v4": ("https://%s/cdn-cgi/trace" % literal4,), "v6": ("https://[%s]/cdn-cgi/trace" % literal6,)})
    named, literals = services.echo_hosts(core)
    assert named == {seen: (4, 6), v4: (4,), v6: (6,)}, "the hosts of the new form are read with the families of the table: %s" % named
    assert literals == [(4, literal4), (6, literal6)], "the literals of both families are read: %s" % literals
    held = services.addresses_to_hold(core)
    assert (4, literal4) in held and (6, literal6) in held, "a literal of either family is an address the lab must hold: %s" % held
    zone = services.zone_records(core)
    assert set(zone[seen]) == {"A", "AAAA"} and set(zone[v4]) == {"A"} and set(zone[v6]) == {"AAAA"} and literal4 not in zone
    unlisted = types.SimpleNamespace(_NAME_ECHOES={"seen": ("https://%s" % "unlisted.example",)}, _LITERAL_ECHOES={})
    with pytest.raises(services.UnknownEchoHost):
        services.echo_hosts(unlisted)
    with pytest.raises(AttributeError):
        services.echo_hosts(types.SimpleNamespace())


# ---------------------------------------------------------------------------------------------------------------------------------------------- the record of the visits and the connection ahead of a request

def test_the_record_of_a_request_holds_the_host_asked_for_and_the_whole_query(running):
    before = len(running.records())
    port = running.ports["site"]
    h2_request(LOOP4, port, running.bundle, "GET", "/family?v=7&w=x", server_name=lab.NAMES["v4only"])
    connection = http.client.HTTPSConnection(LOOP6, port, context=_context(running.bundle), timeout=DEAD_MAN)
    try:
        connection.request("GET", "/family?v=8", headers={"Host": "named.test"})       # the certificate is checked for the address; the Host header is what the record keeps
        connection.getresponse().read()
    finally:
        connection.close()
    asyncio.run(_h3_get(LOOP4, port, running.bundle, "/family?v=9"))
    seen = [(r["alpn"], r["host"], r["path"], r["query"]) for r in requests_since(running, before)]
    assert seen == [("h2", lab.NAMES["v4only"], "/family", "?v=7&w=x"), ("http/1.1", "named.test", "/family", "?v=8"), ("h3", LOOP4, "/family", "?v=9")], \
        "each request is recorded with the host it asked for (:authority or Host) and its whole query: %s" % seen


def test_the_preconnect_page_names_the_pre_name_and_asks_nothing_of_it(running):
    port = running.ports["site"]
    before = len(running.records())
    status, headers, body = h2_request(LOOP4, port, running.bundle, "GET", "/preconnect", server_name=lab.NAMES["dual"])
    page = body.decode("utf-8")
    assert status == 200 and headers["content-type"].startswith("text/html"), "GET /preconnect: status %s, headers %s" % (status, headers)
    assert '<link rel="preconnect" href="https://%s:%d">' % (services.PRE_HOST, port) in page, "the page must carry the preconnect link to pre.test at the port of the site: %s" % page
    assert page.count(services.PRE_HOST) == 1 and not any(word in page for word in ("src=", "<script", "<img", "<iframe", "url(", "fetch(")), "the page must make no request towards pre.test: %s" % page
    assert [r["path"] for r in requests_since(running, before)] == ["/preconnect"]
    zone = services.build_zone()
    assert zone[services.PRE_HOST] == {"A": [lab.SITE4], "AAAA": [lab.SITE6]}, "pre.test is a name of the site with both families: %s" % zone[services.PRE_HOST]


def _connection_records(running: Running, since: int, port: int) -> List[Dict[str, Any]]:
    """The accepts, handshakes and requests of the site on ``port`` since ``since``. The event comes first: the record of a connection that failed
    (``{"service": "site", "error": ...}``, written by the lab's ``_failed``) has no event and no port."""
    return [r for r in new_records(running, since) if r["service"] == "site" and r.get("event") in ("accept", "handshake", "request") and r["port"] == port]


def test_a_connection_to_pre_test_with_no_request_is_in_the_record_with_its_order(running):
    port = running.ports["site"]
    before = len(running.records())

    def handshaken() -> bool:
        return any(r.get("event") == "handshake" and r["host"] == services.PRE_HOST for r in new_records(running, before))

    with socket.create_connection((LOOP6, port), timeout=DEAD_MAN) as raw:
        with _context(running.bundle).wrap_socket(raw, server_hostname=services.PRE_HOST):
            # The client holds the connection and says nothing until the server has recorded the handshake (a client that closes at once can abort it, which is not what is measured here).
            assert wait_until(handshaken, DEAD_MAN, lambda: time.sleep(0.05)), "no handshake for %s in the record: %s" % (services.PRE_HOST, new_records(running, before))
    _wait_until_ended(lambda: _live_ends(running.services), "the connection the test held to pre.test")
    mine = _connection_records(running, before, port)
    assert [r["event"] for r in mine] == ["accept", "handshake"], "a connection that sends no request is an accept and a handshake and no request: %s" % mine
    accept, handshake = mine
    assert (accept["family"], accept["conn"], handshake["conn"], handshake["host"]) == (6, handshake["conn"], accept["conn"], services.PRE_HOST), \
        "the handshake names pre.test on the connection that was accepted over IPv6: %s" % mine
    assert accept["seq"] < handshake["seq"], "the order of the events is the order of seq: %s" % mine


def test_a_connection_the_client_closes_before_the_site_has_ended_the_handshake_is_a_record_with_its_name(running):
    """Retail closes the connection of its preconnect the moment its own side of the handshake ends, and the site may not have ended its own yet (run 50956850522, job 157309686194: accept, then
    ``ConnectionAbortedError``, and no record said that the connection was for ``pre.test``). Here the client sends its hello, sees the site answer and goes away, so the site never ends the handshake."""
    port = running.ports["site"]
    before = len(running.records())
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    client = _context(running.bundle).wrap_bio(incoming, outgoing, server_hostname=services.PRE_HOST)
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    with socket.create_connection((LOOP6, port), timeout=DEAD_MAN) as raw:
        raw.sendall(outgoing.read())
        assert raw.recv(1), "the site must have read the hello and answered it"
    _wait_until_ended(lambda: _live_ends(running.services), "the connection the client gave up")
    mine = [r for r in new_records(running, before) if r["service"] == "site" and r.get("event") and r.get("port") == port]
    assert [r["event"] for r in mine] == ["accept", "given-up"], "accepted, named by its hello, closed by the client: %s" % mine
    accept, given_up = mine
    assert (given_up["conn"], given_up["host"], given_up["family"], given_up["transport"]) == (accept["conn"], services.PRE_HOST, 6, "tcp"), "the record names the connection that was accepted: %s" % mine


def test_a_connection_that_closes_with_no_hello_has_no_name_and_is_an_accept_only(running):
    port = running.ports["site"]
    before = len(running.records())
    socket.create_connection((LOOP4, port), timeout=DEAD_MAN).close()
    assert wait_until(lambda: any(r.get("event") == "accept" for r in new_records(running, before)), DEAD_MAN, lambda: time.sleep(0.05)), new_records(running, before)
    _wait_until_ended(lambda: _live_ends(running.services), "the bare connection the test closed")
    mine = [r["event"] for r in new_records(running, before) if r["service"] == "site" and r.get("event")]
    assert mine == ["accept"], "a connection that never said a name is given up by nobody: %s" % mine


def test_a_bare_tcp_connection_is_recorded_when_it_is_accepted(running):
    port = running.ports["site"]
    before = len(running.records())
    bare = socket.create_connection((LOOP4, port), timeout=DEAD_MAN)      # as a browser's speculative one: connected, and not a byte
    try:
        assert wait_until(lambda: any(r.get("event") == "accept" for r in new_records(running, before)), DEAD_MAN, lambda: time.sleep(0.05)), \
            "a connection that sends nothing must be recorded when accepted: %s" % new_records(running, before)
    finally:
        bare.close()
    _wait_until_ended(lambda: _live_ends(running.services), "the bare connection the test held to the site")
    mine = _connection_records(running, before, port)
    assert [(r["event"], r["family"]) for r in mine] == [("accept", 4)], "accepted, no handshake, no request: %s" % mine


def test_a_quic_connection_is_recorded_when_its_handshake_completes_before_its_request(running):
    port = running.ports["site"]
    before = len(running.records())
    asyncio.run(_h3_get(LOOP4, port, running.bundle, None, server_name=services.PRE_HOST))      # the connection ahead of a request: no request is ever sent
    asyncio.run(_h3_get(LOOP6, port, running.bundle, "/family?v=3", server_name=lab.NAMES["dual"]))
    quic = [r for r in new_records(running, before) if r["service"] == "site" and "event" in r and r["transport"] == "quic"]      # an event first: the record of a failed connection has no transport
    handshakes, requests = [r for r in quic if r["event"] == "handshake"], [r for r in quic if r["event"] == "request"]
    assert len(handshakes) == 2 and len(requests) == 1, "one handshake for each QUIC connection and one request: %s" % quic
    ahead, second = handshakes
    assert (ahead["host"], ahead["family"], ahead["port"], ahead["alpn"]) == (services.PRE_HOST, 4, port, "h3"), "the handshake of a QUIC connection with no request must be recorded with the SNI: %s" % quic
    assert (second["host"], second["family"]) == (lab.NAMES["dual"], 6) and (requests[0]["path"], requests[0]["query"]) == ("/family", "?v=3")
    assert ahead["seq"] < second["seq"] < requests[0]["seq"], "the handshake is recorded before the request of its connection: %s" % quic


async def _quic_that_never_completes(host: str, port: int, server_name: str) -> None:
    """A QUIC connection whose handshake fails (the client does not trust the certificate of the site, so it abandons the handshake): the server sees the first datagram and the handshake never completes."""
    from aioquic.asyncio import connect
    from aioquic.h3.connection import H3_ALPN
    from aioquic.quic.configuration import QuicConfiguration

    configuration = QuicConfiguration(is_client=True, alpn_protocols=H3_ALPN, server_name=server_name, idle_timeout=2.0)
    try:
        async with connect(host, port, configuration=configuration, wait_connected=True):
            pass
    except Exception:      # noqa: BLE001 - the handshake is meant to fail
        pass


@pytest.mark.parametrize("address, family", [(LOOP4, 4), (LOOP6, 6)])
def test_a_quic_attempt_is_recorded_when_it_begins_even_if_its_handshake_never_completes(running, address, family):
    port = running.ports["site"]
    before = len(running.records())
    asyncio.run(_quic_that_never_completes(address, port, lab.NAMES["dual"]))
    quic = [r for r in new_records(running, before) if r["service"] == "site" and "event" in r and r["transport"] == "quic"]      # an event first: the record of a failed connection has no transport
    assert [r["event"] for r in quic] == ["attempt"], "a handshake that does not complete leaves its attempt and no handshake record: %s" % quic
    assert (quic[0]["family"], quic[0]["port"]) == (family, port) and quic[0]["host"] in ("", lab.NAMES["dual"]), "the name is the SNI when the first datagram holds the whole hello, empty when it does not: %s" % quic


# ---------------------------------------------------------------------------------------------------------------------------------------------- the plain site

def _plain_get(address: str, port: int, target: str, host: str = services.PRE_HOST) -> Tuple[int, Dict[str, str], bytes]:
    connection = http.client.HTTPConnection(address, port, timeout=DEAD_MAN)
    try:
        connection.request("GET", target, headers={"Host": "%s:%d" % (host, port)})
        response = connection.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
    finally:
        connection.close()


def _plain_records(running: Running, before: int) -> List[Dict[str, Any]]:
    return [r for r in new_records(running, before) if r["service"] == "plain"]


@pytest.mark.parametrize("address", [LOOP4, LOOP6])
def test_the_plain_site_answers_the_family_over_http_and_records_the_accept_and_the_request(running, address):
    port = running.ports["plain"]
    assert port not in (running.ports["site"], running.ports["hint"]), "the plain site has a port of its own"
    before = len(running.records())
    status, headers, body = _plain_get(address, port, "/family?v=98")
    assert (status, json.loads(body)) == (200, {"family": FAMILY_OF[address], "protocol": "h1"}) and headers["content-type"].startswith("text/plain") and headers["access-control-allow-origin"] == "*", (status, headers, body)
    assert _plain_get(address, port, "/other")[0] == 404
    seen = [{k: v for k, v in r.items() if k not in ("seq", "ns", "conn")} for r in _plain_records(running, before)]
    own = {"service": "plain", "transport": "tcp", "family": FAMILY_OF[address], "port": port, "client": lab.client_of_source(address), "source": address}
    host = "%s:%d" % (services.PRE_HOST, port)
    assert seen == [{**own, "event": "accept"}, {**own, "event": "request", "alpn": "http/1.1", "host": host, "path": "/family", "query": "?v=98"},
                    {**own, "event": "accept"}, {**own, "event": "request", "alpn": "http/1.1", "host": host, "path": "/other", "query": ""}], seen


def test_a_connection_to_the_plain_site_that_sends_no_request_is_an_accept_and_nothing_else(running):
    port = running.ports["plain"]
    before = len(running.records())
    bare = socket.create_connection((LOOP4, port), timeout=DEAD_MAN)      # as a browser's speculative one: connected, and not a byte
    try:
        assert wait_until(lambda: any(r.get("event") == "accept" for r in _plain_records(running, before)), DEAD_MAN, lambda: time.sleep(0.05)), \
            "a connection that sends nothing must be recorded when accepted: %s" % new_records(running, before)
    finally:
        bare.close()
    _wait_until_ended(lambda: _live_ends(running.services), "the bare connection the test held to the plain site")
    mine = _plain_records(running, before)
    assert [(r["event"], r["family"], r["source"]) for r in mine] == [("accept", 4, LOOP4)], "accepted, no request: %s" % mine
    assert not [r for r in new_records(running, before) if r["service"] in ("site", "hint", "echo", "doh")], "no other service records it"


def test_the_preconnect_page_of_the_plain_site_names_pre_test_over_http_at_the_port_of_the_plain_site(running):
    """The page is one of ``http``: from a page of ``https`` the request the preconnect is made for would be mixed content, refused."""
    port, plain = running.ports["plain-page"], running.ports["plain"]
    assert len({port, plain, running.ports["site"]}) == 3, "the page is not served by the origin it names"
    before = len(running.records())
    status, headers, body = _plain_get(LOOP4, port, services.PRECONNECT_PLAIN_PATH + "?v=1", lab.NAMES["dual"])
    page = body.decode("utf-8")
    assert status == 200 and headers["content-type"].startswith("text/html"), (status, headers)
    assert '<link rel="preconnect" href="http://%s:%d">' % (services.PRE_HOST, plain) in page and page.count(services.PRE_HOST) == 1, page
    assert not any(word in page for word in ("src=", "<script", "<img", "<iframe", "url(", "fetch(")), "the page must make no request towards pre.test: %s" % page
    seen = new_records(running, before)
    assert [(r["service"], r["event"], r.get("path")) for r in seen] == [("plain-page", "accept", None), ("plain-page", "request", services.PRECONNECT_PLAIN_PATH)], seen
    assert _plain_get(LOOP4, plain, services.PRECONNECT_PLAIN_PATH)[0] == 404 and h2_request(LOOP4, running.ports["site"], running.bundle, "GET", services.PRECONNECT_PLAIN_PATH, server_name=lab.NAMES["dual"])[0] == 404
    assert json.loads(_plain_get(LOOP4, port, "/family?v=99", lab.NAMES["dual"])[2]) == {"family": 4, "protocol": "h1"}, "the fence is asked of the page's own origin"


def test_an_accept_of_the_site_carries_the_address_the_connection_came_from(running):
    port = running.ports["site"]
    before = len(running.records())
    bare = socket.create_connection((LOOP6, port), timeout=DEAD_MAN)
    try:
        assert wait_until(lambda: any(r.get("event") == "accept" for r in new_records(running, before)), DEAD_MAN, lambda: time.sleep(0.05))
    finally:
        bare.close()
    _wait_until_ended(lambda: _live_ends(running.services), "the bare connection the test held to the site")
    accept = [r for r in _connection_records(running, before, port) if r["event"] == "accept"][0]
    assert (accept["family"], accept["source"], accept["client"]) == (6, LOOP6, lab.client_of_source(LOOP6)), accept


# ---------------------------------------------------------------------------------------------------------------------------------------------- the connectivity service of Firefox

def _ask_zone(name: str, qtype: int) -> Tuple[int, List[Tuple[int, bytes]]]:
    """The answer of the DNS server of the lab (the complete zone, UDP) to one question."""
    server = dns.ZoneServer([LOOP4], 0, services.build_zone(), None, "unit")
    server.start()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.settimeout(DEAD_MAN)
            client.sendto(encode_query(name, qtype), (LOOP4, server.ports[(LOOP4, "udp")]))
            return read_message(client.recvfrom(4096)[0])
    finally:
        server.stop()


def test_the_zone_answers_the_names_of_the_connectivity_service_as_the_internet_does():
    """example.org (A, AAAA), cloudflare-dns.com (a valid HTTPS record, A, AAAA), firefox-portal-detection.com (A, AAAA at the portal server) and ipv4only.arpa (the two well-known IPv4-only addresses of RFC 7050 section 2.2, no AAAA)."""
    assert set(services.CONNECTIVITY_HOSTS) == {"example.org", "cloudflare-dns.com", "firefox-portal-detection.com", "ipv4only.arpa"}
    a = lambda *addresses: (0, [(QTYPE_A, socket.inet_pton(socket.AF_INET, x)) for x in addresses])      # noqa: E731
    aaaa = lambda *addresses: (0, [(QTYPE_AAAA, socket.inet_pton(socket.AF_INET6, x)) for x in addresses])      # noqa: E731
    assert _ask_zone("example.org", QTYPE_A) == a(services.EXAMPLE4)
    assert _ask_zone("example.org", QTYPE_AAAA) == aaaa(services.EXAMPLE6)
    assert _ask_zone("cloudflare-dns.com", QTYPE_A) == a(services.HTTPS_CHECK4)
    assert _ask_zone("cloudflare-dns.com", QTYPE_AAAA) == aaaa(services.HTTPS_CHECK6)
    rcode, answers = _ask_zone("cloudflare-dns.com", QTYPE_HTTPS)
    assert rcode == 0 and [t for t, _r in answers] == [QTYPE_HTTPS], "the HTTPS query of cloudflare-dns.com must be answered with one type 65 record: %s %s" % (rcode, answers)
    priority, target, params = read_https(answers[0][1])
    by_key = dict(params)
    assert (priority, target, alpn_ids(by_key[1])) == (1, ".", ["h3", "h2"]), "a valid service record: priority 1 (not an alias), the owner as target, alpn h3 and h2"
    assert addresses_of(by_key[4], socket.AF_INET) == [services.HTTPS_CHECK4] and addresses_of(by_key[6], socket.AF_INET6) == [services.HTTPS_CHECK6]
    assert _ask_zone("firefox-portal-detection.com", QTYPE_A) == a(services.PORTAL4)
    assert _ask_zone("firefox-portal-detection.com", QTYPE_AAAA) == aaaa(services.PORTAL6)
    assert _ask_zone("ipv4only.arpa", QTYPE_A) == a(lab.v4(192, 0, 0, 170), lab.v4(192, 0, 0, 171)), "RFC 7050 section 2.2"
    assert _ask_zone("ipv4only.arpa", QTYPE_AAAA) == (0, []), "no AAAA: a network with no NAT64 (NODATA, not NXDOMAIN)"


def test_the_names_of_the_connectivity_service_lead_only_to_addresses_of_the_lab_and_the_two_of_rfc_7050():
    zone = services.build_zone()
    documentation = [ipaddress.ip_network(n) for n in (lab.v4(198, 51, 100, 0) + "/24", lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0) + "/48")]
    rfc7050 = {lab.v4(192, 0, 0, 170), lab.v4(192, 0, 0, 171)}
    for host in services.CONNECTIVITY_HOSTS:
        for kind in ("A", "AAAA"):
            for address in zone[host].get(kind, []):
                assert address in rfc7050 or any(ipaddress.ip_address(address) in network for network in documentation), "%s %s -> %s is neither an address of the lab nor one of RFC 7050" % (host, kind, address)
    assert zone[services.PORTAL_HOST] == {"A": [services.PORTAL4], "AAAA": [services.PORTAL6]}
    plan = services.default_plan()
    assert plan.portal == (services.PORTAL4, services.PORTAL6) and plan.portal_port == services.HTTP_PORT == 80, "the portal server listens where the zone says the portal host is, on port 80"
    held = {address for _family, address in services.addresses_to_hold()}
    assert {services.PORTAL4, services.PORTAL6} <= held, "the lab must hold the addresses of the portal server (the server namespace on Linux, the adapter on Windows)"


def _portal_get(address: str, port: int, target: str) -> Tuple[int, Dict[str, str], bytes]:
    connection = http.client.HTTPConnection(address, port, timeout=DEAD_MAN)
    try:
        connection.request("GET", target, headers={"Host": services.PORTAL_HOST})
        response = connection.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
    finally:
        connection.close()


@pytest.mark.parametrize("address", [LOOP4, LOOP6])
@pytest.mark.parametrize("query", ["", "?ipv4", "?ipv6"])
def test_the_portal_answers_success_txt_with_200_and_success_as_the_real_service_does(running, address, query):
    status, headers, body = _portal_get(address, running.ports["portal"], services.SUCCESS_PATH + query)
    assert (status, body) == (200, b"success\n"), "the connectivity check of Firefox asks %s%s and the real service answers 200 with 'success' and a newline: %s %r" % (services.SUCCESS_PATH, query, status, body)
    assert headers["content-type"] == "text/plain"


@pytest.mark.parametrize("address", [LOOP4, LOOP6])
def test_the_portal_answers_generate_204_with_no_content_and_anything_else_with_404(running, address):
    status, _headers, body = _portal_get(address, running.ports["portal"], services.NO_CONTENT_PATH)
    assert (status, body) == (204, b""), "the captive-portal check (captivedetect.canonicalURL) asks %s: %s %r" % (services.NO_CONTENT_PATH, status, body)
    assert _portal_get(address, running.ports["portal"], "/other")[0] == 404


def test_the_portal_records_the_family_the_host_the_path_and_the_whole_query(running):
    before = len(running.records())
    _portal_get(LOOP6, running.ports["portal"], services.SUCCESS_PATH + "?ipv6")
    seen = [{k: v for k, v in r.items() if k not in ("seq", "ns")} for r in new_records(running, before) if r["service"] == "portal"]
    assert seen == [{"service": "portal", "family": 6, "host": services.PORTAL_HOST, "path": services.SUCCESS_PATH, "query": "?ipv6", "client": lab.client_of_source(LOOP6)}]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the close of a server that ended by itself

class _GoneProcess:
    """Stands in for ``psutil.Process`` of a process that ended: it exists when it is asked for, and has ended when its children are read."""

    def __init__(self, pid: int) -> None:
        self.pid = pid

    def children(self, recursive: bool = False) -> List[Any]:
        import psutil

        raise psutil.NoSuchProcess(self.pid)


def test_a_process_that_ends_while_its_tree_is_collected_is_not_an_error(monkeypatch):
    import psutil

    monkeypatch.setattr(psutil, "Process", _GoneProcess)
    lab.kill_tree(1)      # NoSuchProcess raised by ``children`` is the end of the process, not a failure of the lab


def test_a_child_that_ends_during_the_collection_does_not_stop_the_kill_of_the_others(monkeypatch):
    import psutil

    killed: List[str] = []

    class Victim:
        def __init__(self, name: str, gone: bool) -> None:
            self.name, self.gone = name, gone

        def kill(self) -> None:
            if self.gone:
                raise psutil.NoSuchProcess(1)
            killed.append(self.name)

    class Tree(_GoneProcess):
        def children(self, recursive: bool = False) -> List[Any]:
            return [Victim("ended", True), Victim("child", False)]

        def kill(self) -> None:
            killed.append("root")

    monkeypatch.setattr(psutil, "Process", Tree)
    monkeypatch.setattr(psutil, "wait_procs", lambda procs, timeout=None: ([], []))
    lab.kill_tree(1)
    assert killed == ["child", "root"], "the child that ended raised NoSuchProcess and the next ones must still be killed: %s" % killed


def test_kill_tree_kills_a_process_and_the_process_it_started(tmp_path):
    import psutil

    child = "import subprocess, sys; c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']); print(c.pid, flush=True); c.wait()"
    process = subprocess.Popen([sys.executable, "-c", child], stdout=subprocess.PIPE, text=True)
    try:
        grandchild = int(process.stdout.readline())
        assert psutil.pid_exists(grandchild)
        lab.kill_tree(process.pid)
        process.wait(DEAD_MAN)
        assert not psutil.pid_exists(grandchild), "the process the server started must be gone with it"
    finally:
        lab.kill_tree(process.pid)


def test_a_server_that_exits_before_ready_is_reported_with_its_exit_code_and_the_end_of_its_stderr(tmp_path):
    script = "import sys; sys.stderr.write('Traceback\\nRuntimeError: cannot bind port 80 on the portal address: held by: System'); sys.exit(3)"
    server = lab.ServerProcess("portal-test", [sys.executable, "-c", script], tmp_path)
    with pytest.raises(lab.LabError) as raised:
        server.start(DEAD_MAN)
    text = str(raised.value)
    assert "the portal-test server did not report READY" in text and "(exit 3)" in text, text
    assert text.endswith("cannot bind port 80 on the portal address: held by: System"), "the message ends with the end of the stderr: %s" % text
    assert server.process is None and server._stderr is None, "the server is closed once it is reported"


def test_a_server_with_nothing_on_its_stderr_says_so(tmp_path):
    server = lab.ServerProcess("quiet", [sys.executable, "-c", "pass"], tmp_path)
    with pytest.raises(lab.LabError) as raised:
        server.start(DEAD_MAN)
    assert str(raised.value).endswith("its stderr ends: (nothing)"), str(raised.value)


def test_the_message_of_a_failed_server_keeps_the_end_of_a_long_stderr(tmp_path):
    server = lab.ServerProcess("long", [sys.executable, "-c", "import sys; sys.stderr.write('x' * 5000 + 'THE END'); sys.exit(1)"], tmp_path)
    with pytest.raises(lab.LabError) as raised:
        server.start(DEAD_MAN)
    said = str(raised.value).split("its stderr ends: ", 1)[1]
    assert said.endswith("THE END") and len(said) == lab.STDERR_TAIL, "the tail is the last %d characters: %d" % (lab.STDERR_TAIL, len(said))


def test_who_holds_on_windows_lists_the_sockets_of_the_port_and_names_each_process(monkeypatch):
    import _ports

    table = "  Proto  Local Address          Foreign Address        State           PID\n  TCP    0.0.0.0:80             0.0.0.0:0              LISTENING       4\n  TCP    0.0.0.0:8080           0.0.0.0:0              LISTENING       9\n"
    asked: List[Any] = []
    monkeypatch.setattr(_ports, "SOCKET_LISTS", (["netstat", "-ano"],))
    monkeypatch.setattr(_ports.sys, "platform", "win32")
    monkeypatch.setattr(_ports, "process_name", lambda pid: {"4": "System"}[pid])
    monkeypatch.setattr(_ports.subprocess, "run", lambda command, **kwargs: asked.append(command) or subprocess.CompletedProcess(command, 0, table, ""))
    said = _ports.who_holds(80)
    assert asked == [["netstat", "-ano"]] and said == "; held by: TCP    0.0.0.0:80             0.0.0.0:0              LISTENING       4 (System)", said


# ---------------------------------------------------------------------------------------------------------------------------------------------- the resolver trap and the connectivity service

def _ask_trap(names_and_types: List[Tuple[str, int]]) -> Tuple[List[Tuple[int, List[Tuple[int, bytes]]]], List[Dict[str, object]]]:
    """The answers of the DNS trap of the browser behind a proxy (``_dualstack_trap.RefusingServer``) to the questions, in order, and the records it wrote."""
    import _dualstack_trap as trap

    records: List[Dict[str, object]] = []
    server = trap.RefusingServer([LOOP4], 0, records.append, "unit")
    server.start()
    answers = []
    try:
        for name, qtype in names_and_types:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                client.settimeout(DEAD_MAN)
                client.sendto(encode_query(name, qtype), (LOOP4, server.ports[(LOOP4, "udp")]))
                answers.append(read_message(client.recvfrom(4096)[0]))
        server.flush()      # the records are written by a thread of the server: the answers are in hand, the records are read once it has written them
    finally:
        server.stop()
    return answers, records


def test_the_trap_answers_the_names_of_the_connectivity_service_as_the_zone_of_the_lab_does():
    """A retail Firefox behind a proxy at home asks them of the home's DNS and is answered; with no answer the service reports DNS_HTTPS as not available and the browser never asks the HTTPS record of a site."""
    questions = [(name, qtype) for name in services.CONNECTIVITY_HOSTS for qtype in (QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS)]
    answers, records = _ask_trap(questions)
    expected = [_ask_zone(name, qtype) for name, qtype in questions]
    assert answers == expected, "the trap answers the names of the connectivity service as the zone of the lab does"
    assert [a for a in answers if a[0] == 0 and a[1]], "and some of those answers carry records"
    assert any(t == QTYPE_HTTPS for a in answers for t, _r in a[1]), "the HTTPS record of cloudflare-dns.com is among them"
    assert [r["name"] for r in records] == [name for name, _t in questions] and all(r[lab.TRAP_CONNECTIVITY_FIELD] is True for r in records), "each question is recorded and marked as the service's"


@pytest.mark.parametrize("name", ["example.com", "www.example.org", "cloudflare-dns.com.evil.test", "ipv6only.arpa", "firefox-portal-detection.net", "dual.test", "leak.test"])
def test_every_other_name_gets_no_answer_from_the_trap_and_is_a_leak(name):
    answers, records = _ask_trap([(name, QTYPE_A), (name, QTYPE_HTTPS)])
    assert answers == [(5, []), (5, [])], "a name that is not one of the service's is refused with no record: %s" % answers
    assert len(records) == 2 and all(lab.TRAP_CONNECTIVITY_FIELD not in r for r in records), "and its record is not marked: %s" % records


def test_the_report_tells_the_questions_of_the_service_from_the_leaks():
    _answers, records = _ask_trap([("example.org", QTYPE_A), ("a-name-of-a-leak.test", QTYPE_A), ("ipv4only.arpa", QTYPE_A), ("a-name-of-a-leak.test", QTYPE_AAAA)])
    leaks, service = lab.trap_queries(records)
    assert [r["name"] for r in service] == ["example.org", "ipv4only.arpa"] and [(r["name"], r["type"]) for r in leaks] == [("a-name-of-a-leak.test", "A"), ("a-name-of-a-leak.test", "AAAA")]
    assert lab.trap_queries([]) == ([], []) and lab.trap_queries([{"name": "x"}])[0] == [{"name": "x"}], "a record with no mark is a leak"


def test_the_zone_and_the_trap_serve_the_same_table_of_the_connectivity_names():
    table = services.connectivity_zone()
    assert tuple(table) == services.CONNECTIVITY_HOSTS, "one entry for each name of the service, in the order of CONNECTIVITY_HOSTS"
    assert all(services.zone_records()[name] == records for name, records in table.items()) and set(table) <= set(services.build_zone())


# ---------------------------------------------------------------------------------------------------------------------------------------------- the name of a gateway that has several addresses

def test_the_zone_gives_the_name_of_a_gateway_exactly_the_addresses_of_the_lab_and_no_aaaa_on_each_system():
    """The name has ten A records (the most a SOCKS5 entry of the catalogue has: ``classes/gateway-name-has-several-addresses.json``, ``ingress.name_addresses.p5-socks5-a``) and no AAAA; the DNS server answers all of them, in
    the order of the table, and no record of the other type; the table does not read the system (the zone of Linux and that of Windows hold the same addresses, which the two labs hold: ``lab.GATEWAY_ADDRESSES``)."""
    from _proxy_class_several_addresses import ADDRESSES

    expected = {services.GATEWAY_HOST: {"A": list(lab.GATEWAY_ADDRESSES)}}
    assert services.gateway_zone() == expected and len(lab.GATEWAY_ADDRESSES) == len(set(lab.GATEWAY_ADDRESSES)) == ADDRESSES == 10
    assert services.GATEWAY_HOST.endswith(lab.ZONE_SUFFIX) and all(ipaddress.ip_address(a).version == 4 for a in lab.GATEWAY_ADDRESSES)
    assert services.zone_records()[services.GATEWAY_HOST] == expected[services.GATEWAY_HOST] == services.build_zone()[services.GATEWAY_HOST]
    assert list(inspect.signature(services.gateway_zone).parameters) == [], "the table takes no system: the zone of Linux and that of Windows are the same"
    assert _ask_zone(services.GATEWAY_HOST, QTYPE_A) == (0, [(QTYPE_A, socket.inet_pton(socket.AF_INET, address)) for address in lab.GATEWAY_ADDRESSES])
    assert _ask_zone(services.GATEWAY_HOST, QTYPE_AAAA) == (0, []), "the name has no IPv6 address"
    taken = {services.STUN4, services.STUN_NAME4, services.ECHO4, services.EXAMPLE4, services.HTTPS_CHECK4, services.PORTAL4, services.MOZILLA4, lab.SITE4, lab.DNS4}
    assert not taken & set(lab.GATEWAY_ADDRESSES), "no address of a service of the lab is one of the gateway's"


def test_the_trap_answers_the_name_of_a_gateway_as_the_zone_does_and_it_is_no_leak():
    """A browser given its proxy by name asks the resolver of its own machine for it, and is answered with the A records of the lab; the record is marked as the gateway's, not as a leak and not as the connectivity service's."""
    questions = [(services.GATEWAY_HOST, QTYPE_A), (services.GATEWAY_HOST, QTYPE_AAAA), ("a-name-of-a-leak.test", QTYPE_A), ("example.org", QTYPE_A)]
    answers, records = _ask_trap(questions)
    assert answers[:2] == [_ask_zone(services.GATEWAY_HOST, QTYPE_A), _ask_zone(services.GATEWAY_HOST, QTYPE_AAAA)] and answers[2] == (5, []), "the name is answered as the zone answers it, any other name is refused"
    leaks, service = lab.trap_queries(records)
    asked = lab.trap_gateway_queries(records)
    assert [r["name"] for r in asked] == [services.GATEWAY_HOST] * 2 and all(r[lab.TRAP_GATEWAY_FIELD] is True and lab.TRAP_CONNECTIVITY_FIELD not in r for r in asked)
    assert [r["name"] for r in leaks] == ["a-name-of-a-leak.test"] and [r["name"] for r in service] == ["example.org"], "the question of the gateway is neither a leak nor a question of the connectivity service"
    assert lab.trap_gateway_queries([]) == [] and lab.trap_gateway_queries([{"name": "x"}]) == []
