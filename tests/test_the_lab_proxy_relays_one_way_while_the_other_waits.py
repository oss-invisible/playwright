"""A fake proxy of the lab carries the bytes of one direction while the other direction waits (no browser, loopback only).

THE DEFECT. ``relay`` of ``_dualstack_proxies`` selected on both ends, then called ``recv`` on a BLOCKING ``ssl.SSLSocket``. When the TLS record of the client was incomplete, or was one that carries no application
data (a key update, a session ticket), ``recv`` blocked and the other direction stopped with it: the bytes of the site did not reach the client. A blocking ``sendall`` towards a peer that does not read stopped
the direction that could have gone on the same way. The HTTP/2 connection (``_serve_h2``) read its TLS socket the same way, so one client record that was not complete stopped every stream of the connection.

THE ORDER. The lab is a witness of what a browser does: a proxy that stalls on a half record changes what the browser sees (a stuck tunnel, a late answer), and a test of the matrix reads that as the browser's own
behaviour. Each case below waits for an EVENT with a deadline (what the client received, what the site received, the end of a thread), never for a time, and fails by an assertion that says what arrived:

* half a client record is on the wire: the bytes of the site keep arriving at the client (over TLS, and over HTTP/2 with two streams); the rest of the record arrives: the site gets the whole payload, unchanged;
* a client that does not read (and a site that floods it): what the client sends still reaches the site;
* several MB both ways at once arrive equal at the other end;
* the half-close of a plain pair is passed on and the other way goes on; the end of the site flushes what is owed to a TLS client before the relay ends;
* ``stop`` ends the relay at once, and a send that fails ends it.
"""
from __future__ import annotations

import select
import socket
import ssl
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import h2.config
import h2.connection
import h2.events
import pytest

import _dualstack_proxies as px
from _doh_servers import make_certificate
from _waits import wait_until
from _servers import LISTEN_QUEUE

pytestmark = pytest.mark.unit

LOOP = "127.0.0.1"
#: How long an event may be awaited before a case is red: a bound for a failure message, never a pace (a healthy case ends in a fraction of it).
DEADLINE = 10.0
PAYLOAD = bytes(range(256)) * 16 * 1024            # 4 MiB


def pause() -> None:
    time.sleep(0.01)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the ends

class Site:
    """A TCP server of one connection: it records what it receives, and sends on command (``send``), in a flood (``flood``) or as a payload followed by the end of the connection (``send_and_close``)."""

    def __init__(self, reads: bool = True) -> None:
        """``reads`` False: a site that takes the connection and never reads it (its receive buffer is made small, so it fills at once)."""
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if not reads:
            self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)      # a connection it accepts has this buffer
        self.listener.bind((LOOP, 0))
        self.listener.listen(LISTEN_QUEUE)
        self.reads = reads
        self.port = self.listener.getsockname()[1]
        self.conn: Optional[socket.socket] = None
        self.received = bytearray()
        self.lock = threading.Lock()
        self.accepted = threading.Event()
        self.ended = threading.Event()         # the other end said it would send no more (the half-close arrived)
        self.sent_all = threading.Event()
        self.threads: List[threading.Thread] = []
        self._start(self._accept)

    def _start(self, target: Callable[..., None], *args: Any) -> None:
        thread = threading.Thread(target=target, args=args, daemon=True)
        self.threads.append(thread)
        thread.start()

    def _accept(self) -> None:
        try:
            self.conn, _ = self.listener.accept()
        except OSError:
            return
        self.accepted.set()
        while self.reads:
            try:
                data = self.conn.recv(65536)
            except OSError:
                break
            if not data:
                break
            with self.lock:
                self.received += data
        self.ended.set()

    def got(self) -> bytes:
        with self.lock:
            return bytes(self.received)

    def wait_connected(self) -> None:
        assert self.accepted.wait(DEADLINE), "the proxy never connected to the site"

    def send(self, data: bytes) -> None:
        assert self.conn is not None
        self.conn.sendall(data)

    def _send_all(self, data: bytes, close: bool) -> None:
        assert self.conn is not None
        try:
            self.conn.sendall(data)
            self.sent_all.set()
            if close:
                self.conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def flood(self, size: int) -> None:
        self._start(self._send_all, b"F" * size, False)

    def send_and_close(self, data: bytes) -> None:
        self._start(self._send_all, data, True)

    def close(self) -> None:
        for sock in (self.conn, self.listener):
            if sock is not None:
                for action in (lambda s=sock: s.shutdown(socket.SHUT_RDWR), lambda s=sock: s.close()):      # a shutdown wakes a thread blocked in a send; a close alone may not
                    try:
                        action()
                    except OSError:
                        pass
        for thread in self.threads:
            thread.join(DEADLINE)


class MemoryTls:
    """A TLS client over memory: the bytes on the wire are the test's own, so a record can be put on it in two halves. ``plain`` is what the proxy said, decrypted."""

    def __init__(self, port: int, cafile: Path, alpn: Optional[List[str]] = None) -> None:
        context = ssl.create_default_context(cafile=str(cafile))
        if alpn:
            context.set_alpn_protocols(alpn)
        self.incoming, self.outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        self.tls = context.wrap_bio(self.incoming, self.outgoing, server_hostname="proxy.test")
        self.sock = socket.create_connection((LOOP, port), timeout=DEADLINE)
        self.plain = bytearray()
        self.closed = False
        while True:
            try:
                self.tls.do_handshake()
                break
            except ssl.SSLWantReadError:
                self.flush()
                self.feed(DEADLINE)
        self.flush()

    def flush(self) -> None:
        data = self.outgoing.read()
        if data:
            self.sock.sendall(data)

    def feed(self, wait: float) -> None:
        """What the proxy sent, if anything arrives within ``wait``: into the TLS engine, and what it decrypts into ``plain``."""
        ready, _, _ = select.select([self.sock], [], [], wait)
        if ready:
            data = self.sock.recv(65536)
            if data:
                self.incoming.write(data)
            else:
                self.incoming.write_eof()
        while not self.closed:
            try:
                data = self.tls.read(65536)
            except ssl.SSLWantReadError:
                break
            except (ssl.SSLError, OSError):
                self.closed = True
                break
            if not data:
                self.closed = True
                break
            self.plain += data

    def pump(self) -> None:
        self.feed(0.05)

    def record(self, data: bytes) -> bytes:
        """The TLS record(s) that carry ``data``, not sent."""
        self.tls.write(data)
        return self.outgoing.read()

    def wire(self, raw: bytes) -> None:
        self.sock.sendall(raw)

    def send(self, data: bytes) -> None:
        self.wire(self.record(data))

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


@pytest.fixture
def certificate(tmp_path):
    return make_certificate(tmp_path, dns_names=("proxy.test",), ip_addresses=(LOOP,))[:2]


@pytest.fixture
def site():
    made: List[Site] = []

    def make(reads: bool = True) -> Site:
        made.append(Site(reads))
        return made[-1]

    yield make
    for each in made:
        each.close()


@pytest.fixture
def proxy():
    made: List[px.Proxy] = []

    def make(kind: str, **options: Any) -> px.Proxy:
        started = px.Proxy(px.ProxyConfig(name="%s-%d" % (kind, len(made)), kind=kind, host=LOOP, port=0, **options), lambda name: [], None)
        started.start()
        made.append(started)
        return started

    yield make
    survivors: List[str] = []
    for each in made:
        survivors += each.stop()
    assert not survivors, "the proxies left threads alive after stop: %s" % survivors


def https_tunnel(proxy: px.Proxy, cafile: Path, target: Site) -> MemoryTls:
    """A client behind a CONNECT of an https proxy to ``target``: the tunnel is open when this returns."""
    client = MemoryTls(proxy.port, cafile)
    client.send(("CONNECT %s:%d HTTP/1.1\r\nHost: x\r\n\r\n" % (LOOP, target.port)).encode("ascii"))
    assert wait_until(lambda: b"\r\n\r\n" in client.plain, DEADLINE, client.pump), "no answer to the CONNECT: %r" % bytes(client.plain)
    assert bytes(client.plain).startswith(b"HTTP/1.1 200"), bytes(client.plain)
    client.plain.clear()
    target.wait_connected()
    return client


# ---------------------------------------------------------------------------------------------------------------------------------------------- over TLS

def test_half_a_client_record_on_the_wire_does_not_stop_the_bytes_of_the_site(proxy, site, certificate):
    cert, key = certificate
    target = site()
    client = https_tunnel(proxy(px.HTTPS, cert=str(cert), key=str(key)), cert, target)
    raw = client.record(b"x" * 1000)
    client.wire(raw[:len(raw) // 2])                   # the client's record is half on the wire, and its other half is not sent yet
    target.send(b"S" * 100)
    arrived = wait_until(lambda: len(client.plain) >= 100, DEADLINE, client.pump)
    assert arrived, "the proxy carried %d of the 100 bytes of the site to the client while half of a client record was on the wire (a direction that waits stops the other)" % len(client.plain)
    assert bytes(client.plain) == b"S" * 100
    client.close()


def test_the_rest_of_the_record_arrives_and_the_site_gets_the_whole_payload_unchanged(proxy, site, certificate):
    cert, key = certificate
    target = site()
    client = https_tunnel(proxy(px.HTTPS, cert=str(cert), key=str(key)), cert, target)
    payload = bytes(range(250)) * 4
    raw = client.record(payload)
    client.wire(raw[:len(raw) // 2])
    target.send(b"S" * 100)
    wait_until(lambda: len(client.plain) >= 100, DEADLINE, client.pump)
    client.wire(raw[len(raw) // 2:])
    assert wait_until(lambda: len(target.got()) >= len(payload), DEADLINE, client.pump), "the site got %d of the %d bytes of the client" % (len(target.got()), len(payload))
    assert target.got() == payload
    client.close()


def test_the_end_of_the_site_flushes_what_is_owed_to_a_tls_client_before_the_relay_ends(proxy, site, certificate):
    cert, key = certificate
    target = site()
    client = https_tunnel(proxy(px.HTTPS, cert=str(cert), key=str(key)), cert, target)
    owed = bytes(range(256)) * 780                 # 199680 bytes: less than the bound of an outbox, so the proxy takes all of it before the site's end
    target.send_and_close(owed)
    assert target.sent_all.wait(DEADLINE), "the proxy did not take the %d bytes of the site" % len(owed)       # the client has not read a byte yet
    assert wait_until(lambda: client.closed, DEADLINE, client.pump), "the connection of the client never ended"
    assert bytes(client.plain) == owed, "the client got %d of the %d bytes the site sent before it ended" % (len(client.plain), len(owed))
    client.close()


# ---------------------------------------------------------------------------------------------------------------------------------------------- a peer that does not read

def test_a_client_that_does_not_read_does_not_stop_what_it_sends(proxy, site):
    target = site()
    sock = socket.create_connection((LOOP, proxy(px.HTTP).port), timeout=DEADLINE)
    sock.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: x\r\n\r\n" % (LOOP, target.port)).encode("ascii"))
    head = b""
    while b"\r\n\r\n" not in head:
        head += sock.recv(1024)
    target.wait_connected()
    target.flood(64 * 1024 * 1024)                # more than any socket buffer holds: the client never reads, so this direction is stuck for good
    sent = 48 * 1024 * 1024                        # more than the buffers of the way from the client hold, so only a proxy that goes on reading the client carries it all
    writer = threading.Thread(target=lambda: _quiet(lambda: sock.sendall(b"C" * sent)), daemon=True)
    writer.start()
    arrived = wait_until(lambda: len(target.got()) >= sent, DEADLINE * 3, pause)
    sock.close()
    target.close()
    writer.join(DEADLINE)
    assert arrived, "the site got %d of the %d bytes of a client that does not read: the direction of the site towards the client was stuck and stopped the other" % (len(target.got()), sent)


def _quiet(action: Callable[[], Any]) -> None:
    try:
        action()
    except OSError:
        pass


# ---------------------------------------------------------------------------------------------------------------------------------------------- the relay on plain pairs

class Relayed:
    """``relay`` between two plain TCP pairs: ``client`` and ``site`` are the test's ends, the relay runs in a thread between the two others."""

    def __init__(self) -> None:
        self.client, near = tcp_pair()
        far, self.site = tcp_pair()
        self.stop_r, self.stop_w = socket.socketpair()
        self.thread = threading.Thread(target=px.relay, args=(near, far, self.stop_r), daemon=True)
        self.thread.start()
        self.ends = [near, far]

    def over(self) -> bool:
        return not self.thread.is_alive()

    def close(self) -> None:
        self.stop_w.close()
        self.thread.join(DEADLINE)
        for sock in [self.client, self.site, self.stop_r] + self.ends:
            try:
                sock.close()
            except OSError:
                pass


def tcp_pair() -> Tuple[socket.socket, socket.socket]:
    listener = socket.create_server((LOOP, 0))
    first = socket.create_connection(listener.getsockname(), timeout=DEADLINE)
    second, _ = listener.accept()
    listener.close()
    first.settimeout(DEADLINE)
    second.settimeout(DEADLINE)
    return first, second


def read_until_end(sock: socket.socket, into: bytearray) -> None:
    while True:
        try:
            data = sock.recv(65536)
        except OSError:
            return
        if not data:
            return
        into += data


def test_several_mb_both_ways_at_once_arrive_equal_at_the_other_end():
    relayed = Relayed()
    at_site, at_client = bytearray(), bytearray()
    threads = [threading.Thread(target=read_until_end, args=(relayed.site, at_site), daemon=True), threading.Thread(target=read_until_end, args=(relayed.client, at_client), daemon=True),
               threading.Thread(target=lambda: _send_then_end(relayed.client, PAYLOAD), daemon=True), threading.Thread(target=lambda: _send_then_end(relayed.site, PAYLOAD[::-1]), daemon=True)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(DEADLINE * 3)
    alive = [t for t in threads if t.is_alive()]
    assert not alive, "%d of the 4 threads did not end: the site got %d and the client %d of the %d bytes each way" % (len(alive), len(at_site), len(at_client), len(PAYLOAD))
    assert bytes(at_site) == PAYLOAD, "the site got %d of the %d bytes, or bytes that are not the client's" % (len(at_site), len(PAYLOAD))
    assert bytes(at_client) == PAYLOAD[::-1], "the client got %d of the %d bytes, or bytes that are not the site's" % (len(at_client), len(PAYLOAD))
    assert wait_until(relayed.over, DEADLINE, pause), "the relay did not end when both ends were done"
    relayed.close()


def _send_then_end(sock: socket.socket, data: bytes) -> None:
    _quiet(lambda: sock.sendall(data))
    _quiet(lambda: sock.shutdown(socket.SHUT_WR))


def test_the_half_close_of_a_plain_pair_is_passed_on_and_the_other_way_goes_on():
    relayed = Relayed()
    relayed.client.sendall(b"request")
    relayed.client.shutdown(socket.SHUT_WR)
    at_site = bytearray()
    ended = threading.Thread(target=read_until_end, args=(relayed.site, at_site), daemon=True)
    ended.start()
    ended.join(DEADLINE)
    assert not ended.is_alive() and bytes(at_site) == b"request", "the site must read the request and then the end of it (the half-close): it read %r, over: %s" % (bytes(at_site), not ended.is_alive())
    assert not relayed.over(), "a half-close of the client is not the end of the relay: the site has not answered yet"
    relayed.site.sendall(b"answer")
    got = bytearray()
    assert wait_until(lambda: _take(relayed.client, got) or len(got) >= 6, DEADLINE, pause), "the answer of the site did not reach the client after its half-close: %r" % bytes(got)
    assert bytes(got) == b"answer"
    relayed.site.close()
    assert wait_until(relayed.over, DEADLINE, pause), "the relay did not end when the site ended too"
    relayed.close()


def _take(sock: socket.socket, into: bytearray) -> bool:
    """What is readable now, without waiting; True when the end came."""
    ready, _, _ = select.select([sock], [], [], 0)
    if not ready:
        return False
    data = sock.recv(65536)
    into += data
    return not data


def test_stop_ends_the_relay_at_once_whatever_the_two_ends_do():
    relayed = Relayed()
    relayed.client.sendall(b"hello")
    assert not relayed.over()
    relayed.stop_w.close()
    assert wait_until(relayed.over, DEADLINE, pause), "the relay went on after stop was readable"
    relayed.close()


def test_a_send_that_fails_ends_the_relay():
    relayed = Relayed()
    relayed.site.close()                        # the site goes away: what the client sends has nowhere to go
    chunk = b"x" * 65536

    def sent_and_over() -> bool:
        _quiet(lambda: relayed.client.send(chunk))
        return relayed.over()

    assert wait_until(sent_and_over, DEADLINE, pause), "the relay did not end when its send towards the site failed"
    relayed.close()


# ---------------------------------------------------------------------------------------------------------------------------------------------- HTTP/2: the same, with two streams

class H2Client:
    """An h2 client over memory TLS, one CONNECT stream (1, 3, ...) for each site: ``heard`` has the status of each stream and the data it got; ``hear`` is the pump of a wait."""

    def __init__(self, server: px.Proxy, cert: Path, sites: List[Site], quiet_pumps: int = 0) -> None:
        self.client = MemoryTls(server.port, cert, alpn=["h2"])
        assert self.client.tls.selected_alpn_protocol() == "h2", "the proxy must pick h2: it picked %r" % self.client.tls.selected_alpn_protocol()
        self.conn = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True, header_encoding="utf-8"))
        self.conn.initiate_connection()
        self.streams = [1 + 2 * n for n in range(len(sites))]
        self.heard: Dict[str, Any] = {"status": {}, "data": {stream: bytearray() for stream in self.streams}}
        self.sent: Dict[int, int] = {stream: 0 for stream in self.streams}
        self.pushing: Dict[int, bool] = {}
        self.quiet = 0
        self.client.send(self.conn.data_to_send())
        for stream_id, target in zip(self.streams, sites):
            self.conn.send_headers(stream_id, [(":method", "CONNECT"), (":authority", "%s:%d" % (LOOP, target.port))])
        self.client.send(self.conn.data_to_send())

    def hear(self) -> None:
        self.client.pump()
        arrived = bool(self.client.plain)
        if arrived:
            raw, self.client.plain = bytes(self.client.plain), bytearray()
            for event in self.conn.receive_data(raw):
                if isinstance(event, h2.events.ResponseReceived):
                    self.heard["status"][event.stream_id] = dict(event.headers)[":status"]
                elif isinstance(event, h2.events.DataReceived):
                    self.heard["data"][event.stream_id] += event.data
                    self.conn.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
        pushed = False
        for stream_id, on in self.pushing.items():
            while on and self.sent[stream_id] < PUSH_CAP and self.conn.local_flow_control_window(stream_id) > 0:
                size = min(self.conn.local_flow_control_window(stream_id), self.conn.max_outbound_frame_size, 65536)
                self.conn.send_data(stream_id, b"x" * size)
                self.sent[stream_id] += size
                pushed = True
        out = self.conn.data_to_send()
        if out:
            self.client.send(out)
        self.quiet = 0 if (arrived or pushed) else self.quiet + 1

    def answered(self) -> bool:
        return self.heard["status"] == {stream: "200" for stream in self.streams}


#: What the client pushes at a stream that nobody reads, at most: more than any buffer holds, so the stream stops by the flow control, and a case that reaches it is a machine with buffers bigger than the case.
PUSH_CAP = 256 * 1024 * 1024


def test_half_a_client_record_does_not_stop_another_stream_of_an_h2_connection(proxy, site, certificate):
    cert, key = certificate
    first, second = site(), site()
    session = H2Client(proxy(px.HTTPS, cert=str(cert), key=str(key), h2=True), cert, [first, second])
    client, conn, heard = session.client, session.conn, session.heard
    assert wait_until(session.answered, DEADLINE, session.hear), "the two CONNECT streams were not answered 200: %r" % heard["status"]
    first.wait_connected()
    second.wait_connected()
    conn.send_data(1, b"x" * 1000)
    raw = client.record(conn.data_to_send())
    client.wire(raw[:len(raw) // 2])             # the record that carries the data of stream 1 is half on the wire
    second.send(b"B" * 100)
    arrived = wait_until(lambda: len(heard["data"][3]) >= 100, DEADLINE, session.hear)
    assert arrived, "stream 3 got %d of the 100 bytes of its site while half of the record of stream 1 was on the wire: the one connection stopped all of its streams" % len(heard["data"][3])
    client.wire(raw[len(raw) // 2:])
    assert wait_until(lambda: len(first.got()) >= 1000, DEADLINE, session.hear), "the site of stream 1 got %d of the 1000 bytes once the record was complete" % len(first.got())
    assert first.got() == b"x" * 1000
    client.close()


def test_a_site_that_does_not_read_stops_its_own_stream_and_not_another_one_of_the_connection(proxy, site, certificate):
    cert, key = certificate
    stuck, other = site(reads=False), site()
    session = H2Client(proxy(px.HTTPS, cert=str(cert), key=str(key), h2=True), cert, [stuck, other])
    assert wait_until(session.answered, DEADLINE, session.hear), "the two CONNECT streams were not answered 200: %r" % session.heard["status"]
    stuck.wait_connected()
    other.wait_connected()
    session.pushing[1] = True                    # the client sends on stream 1 as fast as the flow control lets it, to a site that reads nothing
    assert wait_until(lambda: session.quiet >= 3 or session.sent[1] >= PUSH_CAP, DEADLINE * 3, session.hear), "stream 1 never stopped: the client has sent %d bytes" % session.sent[1]
    assert session.sent[1] < PUSH_CAP, "the site that reads nothing took %d bytes: the buffers of this machine are bigger than the case" % session.sent[1]
    other.send(b"B" * 100)                       # stream 1 has stopped by its flow control (nothing moved for three pumps): the other site speaks now
    arrived = wait_until(lambda: len(session.heard["data"][3]) >= 100, DEADLINE, session.hear)
    assert arrived, "stream 3 got %d of the 100 bytes of its site while the site of stream 1 (%d bytes sent to it) read nothing: the one stream that could not move stopped the others" % (len(session.heard["data"][3]), session.sent[1])
    assert bytes(session.heard["data"][3]) == b"B" * 100
    session.client.close()
