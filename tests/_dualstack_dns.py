"""The DNS server of the dual-stack lab: authoritative for the test zone, UDP and TCP, with a record of every query.

    python tests/_dualstack_dns.py serve --ns NAME --log FILE [--port 53] --bind ADDRESS [--bind ADDRESS ...] [--zone FILE] [--ports-file FILE] [--latency FILE] [--client LABEL]

The zone is ``build_zone(extra)``, the one table: ``_dualstack_lab.ZONE_RECORDS`` (dual.test with A and AAAA, v6only.test with AAAA only, v4only.test with A only) and the names of the services
(``_dualstack_services.zone_records()``: stun.test, h3hint.test with its HTTPS record, the DoH provider of the tests, the hosts the core asks where it leaves from), which the services hand in:
this module imports nothing of them. The server of ``ds-srv`` is given the complete zone as a JSON file (``--zone``, written by ``_dualstack_services.py zone``). A, AAAA and HTTPS (type 65,
RFC 9460, written as ``encode_https`` reads it) are answered from the table; any other name is NXDOMAIN, and any other type of a name of the zone (HTTPS of a name with no such record included)
is NODATA (an answer with no record). Nothing is forwarded and nothing is recursive: a name outside the zone is answered here, never asked elsewhere.

The record (``--log``, one JSON object per line) holds the name, the type (as its mnemonic, or ``TYPE<n>``), the family of the client (4 or 6, an IPv4-mapped
source counts as 4), the label of the client of the plan whose own address it is (``unknown`` for any other, including a source the plan does not name; with ``--client``, that label for every question), the source address as the socket gave it (``source``), the namespace given at
start-up (``--ns``), the source port of the question (``port``, UDP or TCP) and the identifier of the DNS message (``id``: two questions of one socket are told from two of two sockets by them), and when the packet was read and when its answer was sent (``arrived_mono``, ``arrived_wall``, ``sent_mono``, ``sent_wall``: ``time.monotonic()`` and ``time.time()``).
A network of the lab may hold an answer until an EVENT (``_dualstack_latency``): the answer of the held type of a listed name is sent when the site has accepted a connection of the same client over the other family, and with ``aaaa_first``
the A of a listed name is sent after an AAAA of the name was sent to the same client in the same run (the generation of the profile). The first lookup of a run is thereby ordered: its A waits for its AAAA. A later lookup of the
same run finds the AAAA already sent and its A does not wait. The A is never matched one for one with an AAAA, because one lookup does not always ask one A and one AAAA: on Linux glibc sends the A and the AAAA of a lookup in
parallel from ONE socket (the same source port, two identifiers) and returns only when it holds both answers, while the lookup of Firefox that asks the A alone comes from another socket; a count of tickets would make the second A
wait for an AAAA that no one sends, and glibc would keep the AAAA it was given. The record of such an answer says what released it: ``released_on`` (``accept``, ``guard`` or ``stop``) for a held answer, ``order`` (``after-aaaa``) and
``order_guard_expired`` for the A that waits for the AAAA. With ``aaaa_first`` the NEGATIVE answer to the HTTPS question of a listed name that has no HTTPS record in the zone (the bare name or ``_<port>._https.<name>``) is held until the site has accepted a connection of the same client over either family, and its record says ``released_on`` too. A time is only the guard that lets a hold nothing releases go (``RELEASE_GUARD_SECONDS``), and the record says it ran out.
The answer path has no disk and no shared lock: the packet is read, the answer built and sent, and only then the record goes to a queue that a thread of its own writes to the log, so that
the answer to a query never waits for the write of the record of another. The server prints ``READY`` alone on a line once every socket is bound and listening; it then reads its standard
input, and on the line ``flush`` it prints ``FLUSHED`` once every query it had answered, or was answering, is in the log (``ZoneServer.flush``): a reader of the file that must see what a client
was answered asks for that first. At the end of its standard input it goes on serving. With ``--ports-file`` the server writes the ports it got, ``{"ports": {ADDRESS: {"udp": N, "tcp": N}}}``,
before it prints ``READY`` (a ``--port`` of 0 is the system's pick).

Reusable by the pieces that follow (a fake proxy that resolves, DoH, STUN by name): :class:`ZoneServer` takes the zone and the log, and ``answer`` is the pure function from a query to
a response.
"""
from __future__ import annotations

import argparse
import functools
import json
import queue
import socket
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple, Union

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_lab as lab  # noqa: E402
from _dualstack_latency import (ACCEPT, ADDRESSES, AFTER_AAAA, ANSWERS, HELD_A, HELD_AAAA, RELEASED_BY_ACCEPT, RELEASED_BY_GUARD, RELEASED_BY_STOP, RELEASING_FAMILIES, Profile, Waiter)  # noqa: E402
from _dualstack_heorder import HTTPS_SENT, HTTPS_TYPE, https_owner  # noqa: E402

TYPES = {1: "A", 28: "AAAA", 65: "HTTPS", 2: "NS", 5: "CNAME", 6: "SOA", 15: "MX", 16: "TXT", 12: "PTR", 255: "ANY"}
CLASS_IN = 1
NOERROR, FORMERR, NXDOMAIN = 0, 1, 3
TTL = 1
#: The SvcParamKeys of RFC 9460 section 14.3.2 that a record of the zone can carry, by their presentation name. The wire form lists them in increasing order of the number.
SVC_PARAM_NAMES = {1: "alpn", 2: "no-default-alpn", 3: "port", 4: "ipv4hint", 6: "ipv6hint"}
#: A UDP answer longer than this is truncated (TC) and the client retries over TCP; the zone's answers are far shorter.
UDP_LIMIT = 512


class Query:
    def __init__(self, ident: int, flags: int, name: str, qtype: int, qclass: int, question: bytes) -> None:
        self.ident, self.flags, self.name, self.qtype, self.qclass, self.question = ident, flags, name, qtype, qclass, question

    @property
    def type_name(self) -> str:
        return TYPES.get(self.qtype, "TYPE%d" % self.qtype)


def parse(packet: bytes) -> Optional[Query]:
    """The first question of a query, or None when the packet is not a well-formed query (too short, a response, a compressed name in the question, no question)."""
    if len(packet) < 12:
        return None
    ident, flags, qdcount = struct.unpack(">HHH", packet[:6])
    if flags & 0x8000 or qdcount < 1:
        return None
    labels: List[str] = []
    at = 12
    while True:
        if at >= len(packet):
            return None
        size = packet[at]
        if size & 0xC0:
            return None
        at += 1
        if size == 0:
            break
        if at + size > len(packet):
            return None
        labels.append(packet[at:at + size].decode("ascii", "replace").lower())
        at += size
    if at + 4 > len(packet):
        return None
    qtype, qclass = struct.unpack(">HH", packet[at:at + 4])
    return Query(ident, flags, ".".join(labels), qtype, qclass, packet[12:at + 4])


def _wire_name(name: str) -> bytes:
    """A domain name in wire form (no compression); the root, ``.``, is the one zero byte."""
    out = b""
    for label in name.rstrip(".").split("."):
        if label:
            out += bytes([len(label)]) + label.encode("ascii")
    return out + b"\x00"


def encode_https(text: str) -> bytes:
    """The RDATA of an HTTPS record (RFC 9460) from its presentation form ``PRIORITY TARGET [key=value ...]``: the priority, the target name (``.`` for the owner itself) and the parameters
    in INCREASING order of their key whatever the order they are written in (a client may refuse a record whose keys are not ascending). Keys: ``alpn=h3,h2`` (each id with its length byte),
    ``no-default-alpn``, ``port=N``, ``ipv4hint=A,B`` and ``ipv6hint=A,B`` (the addresses, 4 and 16 bytes each). Raises ValueError, naming the word, on anything else."""
    words = text.split()
    if len(words) < 2 or not words[0].isdigit():
        raise ValueError("an HTTPS record is 'PRIORITY TARGET [key=value ...]', got %r" % text)
    params: Dict[int, bytes] = {}
    for word in words[2:]:
        key, _, value = word.partition("=")
        numbers = [n for n, name in SVC_PARAM_NAMES.items() if name == key]
        if not numbers:
            raise ValueError("HTTPS record %r: %r is not one of %s" % (text, key, ", ".join(sorted(SVC_PARAM_NAMES.values()))))
        number = numbers[0]
        if number in params:
            raise ValueError("HTTPS record %r: %s is given twice" % (text, key))
        if key == "alpn":
            params[number] = b"".join(bytes([len(i)]) + i.encode("ascii") for i in value.split(","))
        elif key == "no-default-alpn":
            params[number] = b""
        elif key == "port":
            params[number] = struct.pack(">H", int(value))
        else:
            family = socket.AF_INET if key == "ipv4hint" else socket.AF_INET6
            params[number] = b"".join(socket.inet_pton(family, a) for a in value.split(","))
    out = struct.pack(">H", int(words[0])) + _wire_name(words[1])
    for number in sorted(params):
        out += struct.pack(">HH", number, len(params[number])) + params[number]
    return out


def _rdata(kind: str, value: str) -> bytes:
    if kind == "HTTPS":
        return encode_https(value)
    return socket.inet_pton(socket.AF_INET if kind == "A" else socket.AF_INET6, value)


def answer(query: Query, zone: Dict[str, Dict[str, List[str]]]) -> bytes:
    """The response to ``query``: NXDOMAIN for a name not in the zone, NODATA for a type the name has no record of, the records otherwise (the name of the question echoed, the RD bit kept, AA set)."""
    records = zone.get(query.name)
    rcode = NXDOMAIN if records is None else NOERROR
    kind = TYPES.get(query.qtype, "")
    rdatas = [_rdata(kind, a) for a in (records or {}).get(kind, [])] if query.qclass == CLASS_IN and kind in ("A", "AAAA", "HTTPS") else []
    flags = 0x8000 | 0x0400 | (query.flags & 0x0100) | rcode
    out = struct.pack(">HHHHHH", query.ident, flags, 1, len(rdatas), 0, 0) + query.question
    for data in rdatas:
        out += struct.pack(">HHHIH", 0xC00C, query.qtype, CLASS_IN, TTL, len(data)) + data
    return out


class _Exchange:
    """One packet being served: when it was read, when its answer was sent, and the record its query made (None until ``ZoneServer._handle`` makes it, and for a packet that gets no answer)."""

    def __init__(self, tracked: bool) -> None:
        self.arrived_mono, self.arrived_wall = time.monotonic(), time.time()
        #: The same instant on the clock of finest grain: a held answer is due ``held`` after it (``time.monotonic`` ticks every 16 ms on Windows, which is not the precision of a hold of 100 ms).
        self.arrived_fine = time.perf_counter()
        self.sent_fine: Optional[float] = None
        self.sent_mono: Optional[float] = None
        self.sent_wall: Optional[float] = None
        self.seq, self.tracked = 0, tracked
        self.record: Optional[Dict[str, object]] = None
        #: What the server does once this answer has been sent (the AAAA of a name that sends it first tells the A of the name that it may go); None for any other.
        self.after_send: Optional[Callable[[], None]] = None


class _Hold:
    """An answer the network holds until an event: what it waits for (``kind``: ``ACCEPT``, ``AFTER_AAAA``, ``ADDRESSES`` or ``ANSWERS``), the guard in seconds that lets it go when nothing releases it, and ``ready`` (whether the event came: for the A
    that waits for an AAAA, whether an AAAA of its name was sent to its client in its run)."""

    def __init__(self, kind: str, guard: float, ready: Callable[[], bool]) -> None:
        self.kind, self.guard, self.ready = kind, guard, ready


#: What the writer thread takes off its queue besides records: the end of the queue, and a marker (an ``Event``) that ``flush`` waits on.
_END = object()


class ZoneServer:
    """UDP and TCP sockets on every address of ``binds`` (port ``port``); ``log`` receives one record per query, from a thread of its own (the answer path never calls it).
    A record is handed over after its answer was sent, by the thread that sent it: the questions answered at once come in the order they were read, and the record of a HELD answer, which a worker of its own sends, can come after
    that of an answer sent later. A reader finds the record of a held answer by what it says (name, type, ``arrived_mono``), never by its place.
    ``start`` returns once every socket listens; ``flush`` returns once every query read before it is in the log; ``stop`` closes the sockets, then drains the log.

    The loops (one for UDP and one for TCP at each address) and the writer of the log are threads of the server, born when it starts. A TCP connection and a held answer are each a job handed to an idle worker of
    the pool of the server (``lab.Workers``, started before a socket is served, stopped after the loops, the connections and the held answers have ended): no thread is born for them. The pool reports a worker it had to
    create to the standard error of the process, never to the log, which is read as queries."""

    def __init__(self, binds: Sequence[str], port: int, zone: Dict[str, Dict[str, List[str]]], log: Optional[Callable[[Dict[str, object]], None]], namespace: str,
                 latency: Optional[Profile] = None, client: Optional[str] = None) -> None:
        self.binds, self.port, self.zone, self.log, self.namespace = list(binds), port, zone, log, namespace
        #: The label every question is recorded with when the server is the one resolver of a machine whose own addresses are all the sources a question can have (the lab of Windows: the adapter holds every address of the lab, so the
        #: system picks the destination itself as the source, and no source tells one home from another); None: the label is that of the client whose address the question came from (``lab.client_of_source``).
        self.client = client
        #: The network of the lab (``_dualstack_latency``): the answers it says to hold are sent that long after their question was read. None: nothing is held.
        self.latency = latency
        self._deliveries: List[lab.Job] = []
        self._sockets: List[socket.socket] = []
        self._threads: List[threading.Thread] = []
        self._connections: List[Tuple[lab.Job, socket.socket]] = []
        #: The workers a connection and a held answer are handed to; its ``note`` goes to the standard error, which no reader of the log reads as a query (the trap counts any record of its log that is not marked as a leak).
        self._workers = lab.Workers("dns", lab.note_to_stderr)
        self._lock = threading.Lock()
        self._closing = threading.Event()
        #: The waiters of the answers held now (``_hold``): what an AAAA that was sent, or ``stop``, wakes. The accept of a site reaches them by the channel of the profile (``Accepts.record``).
        self._waiters: Set[Waiter] = set()
        self._local = threading.local()
        #: The (generation of the profile, client, name) of the names that send the AAAA first whose AAAA answer was sent: the A of such a name is ready once its key is here. The server lives for many runs and the profile
        #: is written before each of them (``_dualstack_latency.Profile.generation``), so an AAAA of a run that was left behind never releases the A of the next one.
        self._order_lock = threading.Lock()
        self._aaaa_sent: Set[Tuple[Any, str, str]] = set()
        #: The address questions that arrived for a name whose HTTPS answer waits for them: (generation of the profile, client, name, type).
        self._asked_addresses: Set[Tuple[Any, str, str, str]] = set()
        #: The address answers that were sent for a name whose HTTPS answer waits for them: (generation of the profile, client, name, type).
        self._sent_addresses: Set[Tuple[Any, str, str, str]] = set()
        #: The HTTPS records that were sent for a name whose address answers wait for them (``https_first``): (generation of the profile, client, name).
        self._https_sent: Set[Tuple[Any, str, str]] = set()
        #: The records of the answers sent, in the order they were handed over, and the thread that passes them to ``log``; no thread and no queue work when ``log`` is None.
        self._records: "queue.Queue[Union[Dict[str, object], threading.Event, object]]" = queue.Queue()
        self._writer: Optional[threading.Thread] = None
        self._log_failure: Optional[BaseException] = None
        #: The packets read and not yet completed (their record is on the queue, or they have none): ``flush`` waits for those that were read before it.
        self._settled = threading.Condition()
        self._inflight: Set[int] = set()
        self._seq = 0
        #: The port each socket got (a ``port`` of 0 is the system's pick): ``(address, "udp" | "tcp")`` -> port, filled by ``start``.
        self.ports: Dict[Tuple[str, str], int] = {}

    def _family(self, address: str) -> int:
        return socket.AF_INET6 if ":" in address else socket.AF_INET

    def start(self) -> None:
        self._workers.start()      # every worker runs before a socket is served
        if self.log is not None:
            self._writer = threading.Thread(target=self._write_records, name="the log writer of the lab DNS", daemon=True)
            self._writer.start()
        for address in self.binds:
            family = self._family(address)
            udp = socket.socket(family, socket.SOCK_DGRAM)
            tcp = socket.socket(family, socket.SOCK_STREAM)
            for sock in (udp, tcp):
                if family == socket.AF_INET6:
                    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                self._sockets.append(sock)
            tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            udp.bind((address, self.port))
            tcp.bind((address, self.port))
            tcp.listen(16)
            self.ports[(address, "udp")] = udp.getsockname()[1]
            self.ports[(address, "tcp")] = tcp.getsockname()[1]
            self._spawn(self._udp_loop, udp)
            self._spawn(self._tcp_loop, tcp)

    def _spawn(self, target: Callable[..., None], *args: object) -> None:
        thread = threading.Thread(target=target, args=args, daemon=True)
        thread.start()
        self._threads.append(thread)

    def stop(self) -> None:
        """Closes every socket and returns when no thread of the server is alive. On Linux ``close`` does not wake a thread blocked in ``recvfrom`` or ``accept`` on that socket, ``shutdown`` does: it comes first.
        The loops end, then the connections they accepted; a thread or a connection that does not end within ``STOP_DEADLINE`` is an error naming it."""
        self._closing.set()
        self._wake_the_waiters()
        for sock in self._sockets:
            _release(sock)
        _join_all(self._threads, "the loop")
        with self._lock:
            deliveries = list(self._deliveries)
        _join_all(deliveries, "the delayed answer")
        with self._lock:
            connections = list(self._connections)
        for _thread, connection in connections:
            _release(connection)
        _join_all([thread for thread, _connection in connections], "the connection")
        stuck = self._workers.stop(STOP_DEADLINE)
        writer = self._writer
        if writer is not None and writer.is_alive():
            self._records.put(_END)      # nothing enqueues any more: the writer logs what is left and ends
            _join_all([writer], "the log writer")
        self._raise_log_failure()
        if stuck:
            raise RuntimeError("workers of the lab DNS did not end after stop: %s" % stuck)

    def flush(self) -> None:
        """Returns once every record of a query read before the call has been passed to ``log``. A query is in the log when its client has its answer and then asks for this. No-op when there is no log or the server is stopped
        (``stop`` drained it). A thread that does not answer within ``STOP_DEADLINE`` is an error naming it."""
        writer = self._writer
        if writer is None or not writer.is_alive():
            self._raise_log_failure()
            return
        with self._settled:
            before = set(self._inflight)
            if not self._settled.wait_for(lambda: not (before & self._inflight), STOP_DEADLINE):
                raise RuntimeError("%d queries of the lab DNS were read before flush and are not complete after %.0f s" % (len(before & self._inflight), STOP_DEADLINE))
        marker = threading.Event()
        self._records.put(marker)      # the queue is in order: when the writer reaches the marker, every record before it is logged
        if not marker.wait(STOP_DEADLINE):
            raise RuntimeError("%s did not reach the end of its queue in %.0f s" % (writer.name, STOP_DEADLINE))
        self._raise_log_failure()

    def _raise_log_failure(self) -> None:
        if self._log_failure is not None:
            raise RuntimeError("the log of the lab DNS failed: %s: %s" % (type(self._log_failure).__name__, self._log_failure)) from self._log_failure

    def _write_records(self) -> None:
        assert self.log is not None
        while True:
            item = self._records.get()
            if item is _END:
                return
            if isinstance(item, threading.Event):
                item.set()
                continue
            try:
                self.log(item)      # type: ignore[arg-type]
            except Exception as failure:      # noqa: BLE001  the first failure is kept and named by flush and stop; the queue goes on, so no flush waits for ever
                if self._log_failure is None:
                    self._log_failure = failure

    def _begin(self) -> _Exchange:
        """A packet was read: the time it arrived is taken first, then it is counted as being served (when there is a log to keep in step)."""
        exchange = _Exchange(self.log is not None)
        if exchange.tracked:
            with self._settled:
                self._seq += 1
                exchange.seq = self._seq
                self._inflight.add(exchange.seq)
        return exchange

    def _serve(self, exchange: _Exchange, packet: bytes, source: str, over_tcp: bool, send: Callable[[bytes], None], port: int = 0) -> bool:
        """Builds the answer to ``packet`` with ``_handle`` and sends it with ``send``; the record (with the four times) goes to the queue of the writer whatever ``send`` does. False when there is no answer.
        An answer the network of the lab holds (``self.latency``) is sent when its event came (or its guard ran out): over UDP by a worker of the pool, so that the loop goes on reading (the other questions are not held up by
        it), over TCP by the thread of the connection, which asks nothing else until it has answered. The record is made when the answer has been sent, so its ``sent_*`` times say how long it was held, and what released it."""
        self._local.exchange = exchange
        self._local.hold = None
        deferred = False
        try:
            response = self._handle(packet, source, over_tcp, port)
            if response is None:
                return False
            hold = self._local.hold
            if hold is not None and not over_tcp:
                deferred = True
                self._deliver_later(exchange, response, send, hold)
                return True
            if hold is not None:
                self._hold(exchange, hold)
            self._send(exchange, response, send)
            return True
        finally:
            self._local.exchange = None
            if not deferred:
                self._complete(exchange)

    def _hold(self, exchange: _Exchange, hold: _Hold) -> None:
        """Returns when the event of the hold came, when its guard ran out (``arrived_fine`` plus the guard, on the clock of fine grain) or when the server is stopped, and writes in the record which of them it was. The event is read first:
        an answer whose event came is never called a guard. The release is by EVENT: the wait blocks on a ``Waiter`` that the event wakes (the accept of a site by the channel of the profile, the AAAA that was sent and ``stop`` by this
        server), and the only time in it is the guard, the limit of the block; there is no read at a pace, which on Windows is rounded up to the tick of the clock and made the A of a name reach Happy Eyeballs inside its timer."""
        reason = RELEASED_BY_STOP
        with (self.latency.accepts.waiter() if hold.kind == ACCEPT and self.latency is not None else Waiter(None)) as waiter:
            with self._order_lock:
                self._waiters.add(waiter)
            try:
                while True:      # the waiter is listed before the event is read, so an event that comes between the two wakes it
                    if hold.ready():
                        reason = RELEASED_BY_ACCEPT
                        break
                    if self._closing.is_set():
                        break
                    remaining = exchange.arrived_fine + hold.guard - time.perf_counter()
                    if remaining <= 0:
                        reason = RELEASED_BY_GUARD
                        break
                    waiter.wait(remaining)
            finally:
                with self._order_lock:
                    self._waiters.discard(waiter)
        record = exchange.record
        if record is not None:
            if hold.kind in (ADDRESSES, ANSWERS, HTTPS_SENT):
                record["held_for"], record["released_on"] = hold.kind, hold.kind if reason == RELEASED_BY_ACCEPT else reason
            elif hold.kind == ACCEPT:
                record["released_on"] = reason
            else:
                record["order"] = "after-aaaa" if reason != RELEASED_BY_STOP else "stopped"
                record["order_guard_expired"] = reason == RELEASED_BY_GUARD

    def _send(self, exchange: _Exchange, response: bytes, send: Callable[[bytes], None]) -> None:
        try:
            send(response)
        finally:
            exchange.sent_mono, exchange.sent_wall, exchange.sent_fine = time.monotonic(), time.time(), time.perf_counter()
            if exchange.after_send is not None:
                exchange.after_send()

    def _complete(self, exchange: _Exchange) -> None:
        record = exchange.record
        if record is not None and self.log is not None:
            record.update(arrived_mono=exchange.arrived_mono, arrived_wall=exchange.arrived_wall, sent_mono=exchange.sent_mono, sent_wall=exchange.sent_wall)
            if exchange.sent_fine is not None:
                record["answered_after"] = exchange.sent_fine - exchange.arrived_fine      # on the clock of fine grain: how long the answer was held, for a reader that is not content with a tick of 16 ms
            self._records.put(record)
        if exchange.tracked:
            with self._settled:
                self._inflight.discard(exchange.seq)
                self._settled.notify_all()

    def _deliver_later(self, exchange: _Exchange, response: bytes, send: Callable[[bytes], None], hold: _Hold) -> None:
        """Sends ``response`` when its hold is over (``_hold``), from a worker of the pool; ends early, the answer sent all the same, when the server is stopped."""
        def deliver() -> None:
            try:
                self._hold(exchange, hold)
                self._send(exchange, response, send)
            finally:
                self._complete(exchange)

        with self._lock:
            job = self._workers.run(deliver, "a held answer of the lab DNS")
            self._deliveries = [d for d in self._deliveries if d.is_alive()] + [job]

    def _tag(self, query: "Query") -> Dict[str, object]:
        """Fields a subclass adds to the record of a query (none here)."""
        return {}

    def _handle(self, packet: bytes, source: str, over_tcp: bool, port: int = 0) -> Optional[bytes]:
        query = parse(packet)
        if query is None:
            return None
        exchange: Optional[_Exchange] = getattr(self._local, "exchange", None)
        if self.log is not None and exchange is not None:
            mapped = source.split("%", 1)[0].lower().startswith("::ffff:")
            exchange.record = {"name": query.name, "type": query.type_name, "family": 6 if ":" in source and not mapped else 4,
                               "client": self.client if self.client is not None else lab.client_of_source(source), "source": source, "ns": self.namespace, "transport": "tcp" if over_tcp else "udp", "port": port, "id": query.ident, **self._tag(query)}
            if self.latency is not None:
                exchange.record["held"] = self.latency.delay_of(query.name, query.type_name, self._has_https(query))
        if self.latency is not None:
            self._local.hold = self._hold_of(query, source, exchange)
        response = answer(query, self.zone)
        if not over_tcp and len(response) > UDP_LIMIT:
            response = struct.pack(">HHHHHH", query.ident, 0x8200 | 0x0400 | (query.flags & 0x0100), 1, 0, 0, 0) + query.question
        return response

    def _has_https(self, query: "Query") -> bool:
        """Whether the zone has an HTTPS record for the name the question is about, in either form (``https_owner``: ``dual.test`` or ``_<port>._https.dual.test``): the one fact of the zone the profile cannot know."""
        return bool(self.zone.get(https_owner(query.name), {}).get("HTTPS"))

    def _hold_of(self, query: "Query", source: str, exchange: Optional[_Exchange]) -> Optional[_Hold]:
        """What the network of the lab makes this question's answer wait for (None: it is sent at once). The held type waits for the next connection the site accepts from the same client over the other family: the count of those
        is read NOW, when the question arrives, and the answer goes when it has grown. The NEGATIVE answer to the HTTPS question of a name that sends the AAAA first and has no HTTPS record in the zone (either form of the name) waits for
        the next accept of the same client over EITHER family: the count is the sum over family 4 and 6, read now, and the guard may only end in the record saying ``released_on`` ``guard``, which the control reads as a lab blocked.
        WHY: Happy Eyeballs of Firefox 159 starts its 25 ms resolution delay from the FIRST completed answer of any type, the HTTPS one included (``third_party/rust/happy-eyeballs/src/lib.rs`` ``process_output_inner`` :1227-1252), and
        moves on without the timer only with the addresses, the preferred family and the HTTPS answer (:1962-1999); on Windows the system resolver hands A and AAAA to it together and only after the A is answered, so while this answer is
        held the timer starts from that pair and, when it fires, Happy Eyeballs has both families and tries IPv6 first, with no race against the latency of the resolver or of the lab. THE LIMIT that remains: Windows hands A and AAAA to Happy
        Eyeballs together (in 20 of 20 lookups of the retail runs of artifact dualstack-windows-3-50559852258-1, run 50559852258, the gap between OnARecord and OnAAAARecord was within 1 ms, the resolution of the log), so which of the two
        the host completes first is not ordered by the lab. The A of a name that sends the AAAA first is ready as soon as AT LEAST ONE AAAA of the name was sent to the same client in the network of ONE run
        (the generation of the profile is part of the key), and the AAAA of such a name marks itself when it has been sent. No ticket is given and no count kept: glibc sends the A and the AAAA of one lookup in parallel from one
        socket and returns when it has both, while the A alone of Firefox comes from another socket, so the A questions of a run are more than its AAAA questions and a k-th A cannot wait for a k-th AAAA. The first lookup of a run is
        ordered; a later one finds the AAAA already sent. The client is the one of the plan whose address the question came from (``lab.client_of_source``), as the site's accept reads it."""
        assert self.latency is not None
        client = lab.client_of_source(source)
        generation = self.latency.generation()
        notes: List[Callable[[], None]] = []      # what the server does once this answer has been sent
        if query.type_name == "AAAA" and self.latency.aaaa_first(query.name):
            notes.append(functools.partial(self._note_aaaa_sent, (generation, client, query.name)))
        if query.type_name in self.latency.answers_before_https(query.name):
            notes.append(functools.partial(self._note_address_sent, (generation, client, query.name, query.type_name)))
        if query.type_name == HTTPS_TYPE and self.latency.https_first(https_owner(query.name)):
            notes.append(functools.partial(self._note_https_sent, (generation, client, https_owner(query.name))))
        if notes and exchange is not None:
            def sent() -> None:
                for note in notes:
                    note()
            exchange.after_send = sent
        if query.type_name in (HELD_A, HELD_AAAA) and self.latency.https_after_addresses(query.name):
            with self._order_lock:
                self._asked_addresses.add((generation, client, query.name, query.type_name))
            self._wake_the_waiters()
        has_https = self._has_https(query)
        kind = self.latency.release_of(query.name, query.type_name, has_https)
        if kind is None:
            return None
        guard = self.latency.guard_of(query.name, query.type_name, has_https)
        if kind == ACCEPT:
            families, accepts = RELEASING_FAMILIES[query.type_name], self.latency.accepts
            mark = sum(accepts.count(client, family) for family in families)
            return _Hold(kind, guard, lambda: sum(accepts.count(client, family) for family in families) > mark)
        if kind == ADDRESSES:
            asked = {(generation, client, https_owner(query.name), family) for family in (HELD_A, HELD_AAAA)}
            return _Hold(kind, guard, lambda: asked <= self._asked_addresses)
        if kind == ANSWERS:
            answered = {(generation, client, https_owner(query.name), family) for family in self.latency.answers_before_https(query.name)}
            return _Hold(kind, guard, lambda: answered <= self._sent_addresses)
        key = (generation, client, query.name)
        if kind == HTTPS_SENT:
            return _Hold(kind, guard, lambda: key in self._https_sent)
        return _Hold(kind, guard, lambda: key in self._aaaa_sent)

    def _note_aaaa_sent(self, key: Tuple[Any, str, str]) -> None:
        """An AAAA answer of ``key`` was sent: every A of it, asked before or after, may go."""
        with self._order_lock:
            self._aaaa_sent.add(key)
        self._wake_the_waiters()      # after the AAAA was sent (``_send`` calls this from ``after_send``): the A that waits goes out behind it

    def _note_address_sent(self, key: Tuple[Any, str, str, str]) -> None:
        """An address answer of ``key`` was sent: the HTTPS record of the name that waits for it may go behind it."""
        with self._order_lock:
            self._sent_addresses.add(key)
        self._wake_the_waiters()

    def _note_https_sent(self, key: Tuple[Any, str, str]) -> None:
        """An HTTPS answer of ``key`` was sent: the address answers of the name that wait for it may go behind it."""
        with self._order_lock:
            self._https_sent.add(key)
        self._wake_the_waiters()

    def _wake_the_waiters(self) -> None:
        with self._order_lock:
            waiting = list(self._waiters)
        for waiter in waiting:
            waiter.wake()

    def _udp_loop(self, sock: socket.socket) -> None:
        while not self._closing.is_set():
            try:
                packet, peer = sock.recvfrom(4096)
            except ConnectionResetError:      # Windows: the ICMP "port unreachable" of an answer to a client that had left, raised by the next read; the loop goes on
                continue
            except OSError:
                return
            exchange = self._begin()
            if self._closing.is_set() or peer is None:      # ``shutdown`` woke the read with nothing in it
                self._serve_nothing(exchange)
                return
            # the destination is bound now: a held answer is sent by another thread after the loop has read other questions, and ``peer`` is then the source of the last one
            self._serve(exchange, packet, peer[0], False, lambda response, *, peer=peer: self._send_datagram(sock, response, peer), peer[1])

    @staticmethod
    def _send_datagram(sock: socket.socket, response: bytes, peer: Tuple[str, ...]) -> None:
        try:
            sock.sendto(response, peer)
        except OSError:
            pass

    def _serve_nothing(self, exchange: _Exchange) -> None:
        """A read that woke with no packet: it is not a query, so it is not waited for."""
        if exchange.tracked:
            with self._settled:
                self._inflight.discard(exchange.seq)
                self._settled.notify_all()

    def _tcp_loop(self, listener: socket.socket) -> None:
        while not self._closing.is_set():
            try:
                connection, peer = listener.accept()
            except OSError:
                return
            with self._lock:
                if self._closing.is_set():
                    connection.close()
                    return
                job = self._workers.run(self._tcp_connection, "a connection of the lab DNS", connection, peer[0], peer[1])
                self._connections.append((job, connection))

    def _tcp_connection(self, connection: socket.socket, source: str, port: int = 0) -> None:
        with connection:
            connection.settimeout(30)
            try:
                while True:
                    head = _read_exactly(connection, 2)
                    if head is None:
                        return
                    packet = _read_exactly(connection, struct.unpack(">H", head)[0])
                    if packet is None:
                        return
                    exchange = self._begin()
                    if not self._serve(exchange, packet, source, True, lambda response: connection.sendall(struct.pack(">H", len(response)) + response), port):
                        return
            except OSError:
                return


#: How long ``ZoneServer.stop`` waits for a thread to end after its socket was shut down: a bound for a thread that is stuck, never the condition of a wait that works.
STOP_DEADLINE = 30.0


def _release(sock: socket.socket) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)      # wakes the thread blocked on it (Linux); an unconnected datagram socket answers ENOTCONN and wakes it all the same
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass


def _join_all(threads: Sequence[Union[threading.Thread, lab.Job]], what: str) -> None:
    for thread in threads:
        thread.join(STOP_DEADLINE)
    alive = [thread.name for thread in threads if thread.is_alive()]
    if alive:
        raise RuntimeError("%s of the lab DNS did not end after stop: %s" % (what, alive))


def _read_exactly(connection: socket.socket, size: int) -> Optional[bytes]:
    data = b""
    while len(data) < size:
        chunk = connection.recv(size - len(data))
        if not chunk:
            return None
        data += chunk
    return data


def build_zone(extra: Optional[Dict[str, Dict[str, List[str]]]] = None) -> Dict[str, Dict[str, List[str]]]:
    """THE table of the zone: the names of ``_dualstack_lab.ZONE_RECORDS`` and the names ``extra`` adds (the services of the lab hand theirs in, ``_dualstack_services.zone_records()``), a name
    in both being an error. Record type -> values: A and AAAA hold addresses, HTTPS holds the presentation form ``encode_https`` reads."""
    zone: Dict[str, Dict[str, List[str]]] = {name: {kind: list(values) for kind, values in records.items()} for name, records in lab.ZONE_RECORDS.items()}
    for name, records in (extra or {}).items():
        if name in zone:
            raise ValueError("the name %s is in the zone of the lab and in the names added to it: one table, one owner" % name)
        zone[name] = {kind: list(values) for kind, values in records.items()}
    return zone


def load_zone(path: Path) -> Dict[str, Dict[str, List[str]]]:
    """The complete zone written as JSON (``{name: {type: [values]}}``) by whoever assembled it: what the server of ``ds-srv`` is given with ``--zone``."""
    zone = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(zone, dict) or not all(isinstance(r, dict) for r in zone.values()):
        raise ValueError("%s is not a zone: expected {name: {type: [values]}}" % path)
    return {str(name).lower(): {str(kind): [str(v) for v in values] for kind, values in records.items()} for name, records in zone.items()}


def tally(records: Sequence[Dict[str, object]]) -> Dict[Tuple[str, str, str], int]:
    """(client, name, type) -> how many times it was asked: the form the summary of the probe prints."""
    out: Dict[Tuple[str, str, str], int] = {}
    for record in records:
        key = (str(record.get("client")), str(record.get("name")), str(record.get("type")))
        out[key] = out.get(key, 0) + 1
    return out


def serve_until_stopped(server: ZoneServer) -> int:
    """Prints ``READY`` (the sockets listen), then reads the standard input: the line ``flush`` is answered with ``FLUSHED`` once ``server.flush()`` returns, any other line is ignored, and at the end of the input
    (or when it cannot be read) the server goes on serving until it is interrupted. Closes the server on the way out. The trap of the proxies' namespace serves with this too."""
    lab.say_ready()
    try:
        try:
            if sys.stdin is not None:
                for line in sys.stdin:
                    if line.strip() == lab.FLUSH_COMMAND:
                        server.flush()
                        print(lab.FLUSHED_LINE, flush=True)
        except (OSError, ValueError):      # a standard input that is closed or not there is an input that ended
            pass
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--ns", required=True, help="the namespace this server runs in, written in every record")
    serve.add_argument("--log", type=Path, required=True)
    serve.add_argument("--port", type=int, default=lab.DNS_PORT)
    serve.add_argument("--bind", action="append", required=True)
    serve.add_argument("--ports-file", type=Path, help="write the ports the sockets got ({\"ports\": {ADDRESS: {\"udp\": N, \"tcp\": N}}}) here before READY")
    serve.add_argument("--zone", type=Path, help="the complete zone as JSON ({name: {type: [values]}}); without it the zone is that of the lab alone (_dualstack_lab.ZONE_RECORDS)")
    serve.add_argument("--latency", type=Path, help="the file of the network's latency (``_dualstack_latency.write_profile``): the answers it names are held; without it nothing is held")
    serve.add_argument("--client", help="the label of the client every question is recorded with (the lab of Windows, where the sources of the questions are the lab's own addresses); without it the label is the client of the plan whose address the question came from")
    args = parser.parse_args(argv)
    server = ZoneServer(args.bind, args.port, load_zone(args.zone) if args.zone is not None else build_zone(), lab.JsonLog(args.log), args.ns, Profile(args.latency), args.client)
    server.start()
    if args.ports_file is not None:
        ports: Dict[str, Dict[str, int]] = {}
        for (address, kind), port in server.ports.items():
            ports.setdefault(address, {})[kind] = port
        args.ports_file.write_text(json.dumps({"ports": ports}, sort_keys=True) + "\n", encoding="utf-8")
    return serve_until_stopped(server)


if __name__ == "__main__":
    raise SystemExit(main())
