"""The fake proxies of the dual-stack lab (``_dualstack_proxies``) do what their docstring says, on loopback only.

FamilyTargets on the IPv4 and the IPv6 loopback (TCP and UDP, the same port for both families) answer with the family of the socket they listen on, so the family a connection arrived by is
read from the SITE, and the record of the proxy is a second witness. A fake resolver gives a name with both families, one with IPv6 only and one with IPv4 only. What is held:

* HTTP and SOCKS5, under each exit policy, for each of the five targets of the lab (``lab.DESTINATIONS``): the family used is a function of the policy and of what the target offers,
  and a target the policy cannot reach is a failure with its own code (SOCKS5 0x03 for a literal, 0x04 for a name; HTTP 502), recorded;
* the ATYP of a SOCKS5 request is the one the client sent (1, 3, 4); credentials (RFC 1929 and Basic) are asked when configured;
* SOCKS5 UDP ``both`` / ``v4`` / ``none`` towards IPv4 and IPv6 sites, the relay living as long as the control connection;
* SOCKS4 (a literal) and SOCKS4a (a name), the absolute form of an HTTP request forwarded in origin form, HTTPS with a certificate made here;
* nothing outside the lab is dialled or written in the record; every thread of a proxy is gone after ``stop``;
* the command line prints its ports and READY, serves, and closes on SIGTERM (CTRL_BREAK on Windows);
* a double with a state is new for each run: the line ``reset`` on the standard input of the process puts every proxy back to what a new one has (``Proxy.begin_run``: the count of the CONNECTs, then ``reset_state``),
  is answered with ``RESET`` after the last one, any other line is ignored and the end of the input stops nothing; two legs in a row on the same instance see the same first answer; the lab's side of it
  (``ServerProcess.reset``) waits for that line and says what was stuck when it does not come; a CONNECT a class served after a wait carries ``delay_ms`` in its record, and one served at once does not.

Needs the IPv6 loopback: without it the tests FAIL and say so (a machine without it cannot run the lab).
"""
from __future__ import annotations

import collections
import contextlib
import errno
import json
import os
import queue
import select
import signal
import socket
import ssl
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

import h2.config
import h2.connection
import h2.events
import pytest

import _dualstack_dns as dns
import _dualstack_lab as lab
import _dualstack_proxies as px
from _doh_servers import make_certificate
from _servers import LISTEN_QUEUE

pytestmark = pytest.mark.unit

LOOP4 = lab.v4(127, 0, 0, 1)
LOOP6 = lab.v6(0, 0, 0, 0, 0, 0, 0, 1)
#: Outside the lab (the shared address space of RFC 6598): a proxy must refuse these without dialling.
OUTSIDE4 = lab.v4(100, 64, 0, 1)
OUTSIDE_NAMED = lab.v4(100, 64, 0, 2)
#: A socket or a wait that has not finished in this many seconds is stuck, not slow: a bound for a failure message, never a pace.
DEAD_MAN = 20.0
DUAL, V6ONLY, V4ONLY, FALLBACK, OUTSIDE_NAME = lab.NAMES["dual"], lab.NAMES["v6only"], lab.NAMES["v4only"], "fallback.test", "outside.test"


def resolve(name: str) -> List[Tuple[int, str]]:
    """The fake resolver: the IPv4 address is listed FIRST for the dual name, so a policy that puts IPv6 first has to reorder what it was given."""
    table = {DUAL: [(4, LOOP4), (6, LOOP6)], V6ONLY: [(6, LOOP6)], V4ONLY: [(4, LOOP4)], FALLBACK: [(6, LOOP6), (4, LOOP4)], OUTSIDE_NAME: [(4, OUTSIDE_NAMED)]}
    return list(table.get(name, []))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the sites

def _bind_pair(kind: int) -> Tuple[socket.socket, socket.socket]:
    """One IPv4 and one IPv6 loopback socket of ``kind`` on the SAME port (a name of two families has one port)."""
    last: Optional[OSError] = None
    for _ in range(50):
        first = socket.socket(socket.AF_INET, kind)
        second = socket.socket(socket.AF_INET6, kind)
        try:
            first.bind((LOOP4, 0))
            second.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            second.bind((LOOP6, first.getsockname()[1]))
        except OSError as failure:
            last = failure
            first.close()
            second.close()
            continue
        return first, second
    pytest.fail("no port was free on both the IPv4 and the IPv6 loopback in 50 tries (last error: %s)" % last)


#: How a connection of a TCP site ended. ``TIMED_OUT`` is the only one that is a leak of the PEER: no byte and no close from it within ``DEAD_MAN``.
ANSWERED, PEER_CLOSED, TIMED_OUT, RESET = "answered and closed", "closed by the peer", "ended by timeout", "reset by the peer"


class SiteEnd(NamedTuple):
    """The end of one connection a TCP site accepted: the thread that answered it, the site, the peer address, the test that was running and how it ended."""

    thread: threading.Thread
    site: str
    peer: Tuple[Any, ...]
    test: str
    how: str


class FamilyTargets:
    """TCP and UDP sites on both loopbacks. A TCP site reads one request head and answers ``HTTP 200`` whose body is its family (4 or 6); a UDP site answers the datagram with it.
    Each connection records how it ended (``SiteEnd``)."""

    def __init__(self) -> None:
        self.heads: List[str] = []
        self.udp_families: List[int] = []
        #: The source address of every datagram the UDP sites received, in order: the address the peer (a proxy's relay) really sent from.
        self.udp_sources: List[str] = []
        self._lock = threading.Lock()
        self._stop_r, self._stop_w = socket.socketpair()
        self._sockets: Dict[socket.socket, Tuple[str, int]] = {}
        self._threads: List[threading.Thread] = []
        self._ends: List[SiteEnd] = []
        #: (peer, listening address) of every TCP connection a site accepted, appended once the thread that answers it has begun.
        self._accepted: List[Tuple[Any, Any]] = []
        self._acceptance = threading.Condition(self._lock)

    def start(self) -> None:
        try:
            probe = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            probe.bind((LOOP6, 0))
            probe.close()
        except OSError as failure:
            pytest.fail("this machine has no IPv6 loopback address (%s): the dual-stack lab cannot be tested without it" % failure)
        tcp4, tcp6 = _bind_pair(socket.SOCK_STREAM)
        udp4, udp6 = _bind_pair(socket.SOCK_DGRAM)
        only4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        only4.bind((LOOP4, 0))
        for listener in (tcp4, tcp6, only4):
            listener.listen(LISTEN_QUEUE)
        self.tcp_port, self.udp_port, self.v4_only_port = tcp4.getsockname()[1], udp4.getsockname()[1], only4.getsockname()[1]
        for sock, what in ((tcp4, ("tcp", 4)), (tcp6, ("tcp", 6)), (only4, ("tcp", 4)), (udp4, ("udp", 4)), (udp6, ("udp", 6))):
            self._sockets[sock] = what
        self._loop_thread = self._spawn(self._loop)

    def _spawn(self, target: Callable[..., None], *args: Any) -> threading.Thread:
        thread = threading.Thread(target=target, args=args, daemon=True, name="site-%s" % target.__name__)
        with self._lock:
            self._threads.append(thread)
        thread.start()
        return thread

    def _loop(self) -> None:
        while True:
            ready, _, _ = select.select(list(self._sockets) + [self._stop_r], [], [])
            if self._stop_r in ready:
                return
            for sock in ready:
                transport, family = self._sockets[sock]
                if transport == "tcp":
                    conn, peer = sock.accept()
                    # The site of the connection is the family and the port it listens on; the test is the one pytest says is running when the connection arrives.
                    self._spawn(self._answer, conn, family, "tcp%d:%d" % (family, sock.getsockname()[1]), tuple(peer[:2]), os.environ.get("PYTEST_CURRENT_TEST", "(no test running)"))
                    with self._acceptance:
                        self._accepted.append((tuple(peer[:2]), tuple(sock.getsockname()[:2])))
                        self._acceptance.notify_all()
                    continue
                try:
                    data, source = sock.recvfrom(65535)
                except OSError:
                    continue
                with self._lock:
                    self.udp_families.append(family)
                    self.udp_sources.append(source[0])
                sock.sendto(str(family).encode(), source)

    def _answer(self, conn: socket.socket, family: int, site: str, peer: Tuple[Any, ...], test: str) -> None:
        how = ANSWERED
        try:
            with conn:
                conn.settimeout(DEAD_MAN)
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = conn.recv(65536)
                    if not chunk:
                        how = PEER_CLOSED
                        return
                    data += chunk
                with self._lock:
                    self.heads.append(data.split(b"\r\n\r\n", 1)[0].decode("latin-1"))
                body = str(family).encode()
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body)
        except socket.timeout:
            how = TIMED_OUT
        except OSError:
            how = RESET
        finally:
            with self._lock:
                self._ends.append(SiteEnd(threading.current_thread(), site, peer, test, how))

    def accepted_count(self) -> int:
        with self._lock:
            return len(self._accepted)

    def wait_accepted(self, links: List[Tuple[Any, Any]], since: int, timeout: float) -> List[Tuple[Any, Any]]:
        """Waits for the sites to have accepted, after the first ``since`` ones, every connection of ``links`` (own end, remote end) that went to a TCP site; returns those still not accepted."""
        here = {tuple(sock.getsockname()[:2]) for sock, what in self._sockets.items() if what[0] == "tcp"}
        wanted = collections.Counter(link for link in links if link[1] in here)

        def missing() -> Any:
            return wanted - collections.Counter(self._accepted[since:])

        with self._acceptance:
            self._acceptance.wait_for(lambda: not missing(), timeout)
            return sorted(missing().elements())

    def ends(self) -> List[SiteEnd]:
        """How every connection of this site that has ended did end."""
        with self._lock:
            return list(self._ends)

    def threads(self) -> List[threading.Thread]:
        """Every thread this site has begun, the loop and the one of each connection: read under the lock the threads are registered under."""
        with self._lock:
            return list(self._threads)

    def stop(self) -> List[str]:
        self._stop_w.close()
        for thread in list(self._threads):
            thread.join(DEAD_MAN)
        survivors = [t.name for t in self._threads if t.is_alive()]
        for sock in self._sockets:
            sock.close()
        self._stop_r.close()
        return survivors


@pytest.fixture(scope="module")
def sites():
    found = FamilyTargets()
    found.start()
    yield found
    survivors = found.stop()
    assert not survivors, "the test sites left threads alive after stop: %s" % survivors


# ---------------------------------------------------------------------------------------------------------------------------------------------- the proxies under test

class Records:
    """What the proxies of a test wrote: a list read after the fact, and ``wait_for`` that returns when a record that satisfies the predicate has arrived (no sleep)."""

    def __init__(self) -> None:
        self._items: List[Dict[str, Any]] = []
        self._arrived = threading.Condition()

    def __call__(self, record: Dict[str, Any]) -> None:
        with self._arrived:
            self._items.append(record)
            self._arrived.notify_all()

    def all(self) -> List[Dict[str, Any]]:
        with self._arrived:
            return list(self._items)

    def of(self, proxy: px.Proxy) -> List[Dict[str, Any]]:
        return [r for r in self.all() if r["proxy"] == proxy.config.name]

    def wait_for(self, proxy: px.Proxy, what: str, **fields: Any) -> Dict[str, Any]:
        def match() -> Optional[Dict[str, Any]]:
            for record in self._items:
                if record["proxy"] == proxy.config.name and all(record.get(k) == v for k, v in fields.items()):
                    return record
            return None

        with self._arrived:
            if not self._arrived.wait_for(lambda: match() is not None, DEAD_MAN):
                pytest.fail("no record of %s (%s) from %s in %.0f s; the records were: %s" % (what, fields, proxy.config.name, DEAD_MAN, json.dumps(self._items, sort_keys=True)))
            return match()  # type: ignore[return-value]


class Env:
    def __init__(self, resolver: px.Resolver) -> None:
        self.records = Records()
        self.resolver = resolver
        self.proxies: List[px.Proxy] = []

    def proxy(self, kind: str, host: str = LOOP4, allow: Tuple[Any, ...] = (), declared_exits: Optional[Dict[int, str]] = None, proxy_type: Any = px.Proxy, **options: Any) -> px.Proxy:
        config = px.ProxyConfig(name="%s-%d" % (kind, len(self.proxies)), kind=kind, host=host, port=0, **options)
        started = proxy_type(config, self.resolver, self.records, allow, declared_exits=declared_exits)
        started.start()
        self.proxies.append(started)
        return started


@pytest.fixture
def env(sites, request):
    """A factory of started proxies on the fake resolver; each is stopped after the test and must leave no thread (of its own or of the test) alive; the threads of the sites are left to ``sites``,
    except that a connection a site accepted during the test must have ended by then, and not by timeout: a peer that opens a connection to a site and never closes or uses it is the leak."""
    before = set(threading.enumerate())
    accepted = sites.accepted_count()
    made = Env(resolve)
    yield made
    survivors: List[str] = []
    for proxy in made.proxies:
        survivors += proxy.stop()
    assert not survivors, "proxies left threads alive after stop: %s" % survivors
    # A proxy's connect returns when the system has completed the connection, which can be before the site's loop has accepted it: until then the site has no thread and no record of it, and the
    # checks below would not see it. Wait for the acceptance of each one (the event), with the cap of the wait for the threads.
    unaccepted = sites.wait_accepted([link for proxy in made.proxies for link in proxy.upstream_links()], accepted, 2 * DEAD_MAN)
    assert not unaccepted, "connections a proxy opened to a site during %s that the site has not accepted %.0f s after the proxies stopped (from, to): %s" % (request.node.name, 2 * DEAD_MAN, unaccepted)
    # The threads of ``sites`` (a fixture of the module, joined by its own teardown, which comes after this one) are not the test's or the proxies': they are judged below. They are read AFTER
    # the enumeration: a thread is registered before it starts, so every one the enumeration saw is in the list.
    alive = [t for t in threading.enumerate() if t not in before and t.is_alive()]
    born = [t for t in sites.threads() if t not in before and t.ident is not None]
    left = sorted(t.name for t in alive if t not in set(born))
    assert not left, "threads started during the test are still alive after the proxies stopped: %s" % left
    # A site thread that is still finishing is not a leak: wait for ITS end (the event is the thread ending). A thread whose peer is silent ends by its own timeout, ``DEAD_MAN`` after its last
    # read began, which was before the proxies stopped; twice that only bounds a thread that never ends. It is a cap, not a pace.
    for thread in born:
        thread.join(2 * DEAD_MAN)
    stuck = [t.name for t in born if t.is_alive()]
    assert not stuck, "site threads begun during %s are still alive %.0f s after the proxies stopped: %s" % (request.node.name, 2 * DEAD_MAN, stuck)
    leaks = [end for end in sites.ends() if end.thread in born and end.how == TIMED_OUT]
    if leaks:
        def owner(end: SiteEnd) -> str:
            made_by = [p.config.name for p in made.proxies if end.peer in p.upstream_peers()]
            return "proxy %s" % made_by[0] if len(made_by) == 1 else "no single proxy of the test (case %s)" % request.node.name
        pytest.fail("a connection to a site was left open by its peer, and the site gave up on it by timeout: %s" % "; ".join(
            "site %s, peer %s:%d (%s), made by %s, in %s" % (end.site, end.peer[0], end.peer[1], end.how, owner(end), end.test) for end in leaks), pytrace=False)


# ---------------------------------------------------------------------------------------------------------------------------------------------- clients

def read_head(sock: socket.socket) -> bytes:
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(65536)
        if not chunk:
            break
        data += chunk
    return data


def read_to_end(sock: socket.socket) -> bytes:
    data = b""
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            return data
        data += chunk


def recv_exact(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise AssertionError("the proxy closed after %d of %d bytes" % (len(data), size))
        data += chunk
    return data


def body_of(response: bytes) -> str:
    return response.split(b"\r\n\r\n", 1)[1].decode("latin-1") if b"\r\n\r\n" in response else ""


def status_of(head: bytes) -> int:
    return int(head.split(b" ", 2)[1])


GET = b"GET /family HTTP/1.1\r\nHost: site\r\nConnection: close\r\n\r\n"


def connect_to_proxy(port: int, via: str = LOOP4, cafile: Optional[Path] = None) -> socket.socket:
    raw = socket.create_connection((via, port), timeout=DEAD_MAN)
    if cafile is None:
        return raw
    return ssl.create_default_context(cafile=str(cafile)).wrap_socket(raw, server_hostname="proxy.test")


def http_connect(proxy: px.Proxy, target: str, extra: str = "", via: str = LOOP4, cafile: Optional[Path] = None) -> Tuple[int, Optional[str]]:
    """``CONNECT target``, then ``GET`` through the tunnel: (status of the CONNECT, the body the site answered or None when there was no tunnel)."""
    with connect_to_proxy(proxy.port, via, cafile) as sock:
        sock.sendall(("CONNECT %s HTTP/1.1\r\nHost: %s\r\n%s\r\n" % (target, target, extra)).encode())
        status = status_of(read_head(sock))
        if status != 200:
            return status, None
        sock.sendall(GET)
        return status, body_of(read_to_end(sock))


def http_absolute(proxy: px.Proxy, url: str, extra: str = "", via: str = LOOP4, cafile: Optional[Path] = None) -> Tuple[int, str]:
    """An absolute-form request (what a browser sends an HTTP proxy for an http page): (status, body)."""
    host = url.split("/")[2]
    with connect_to_proxy(proxy.port, via, cafile) as sock:
        sock.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nProxy-Connection: keep-alive\r\n%s\r\n" % (url, host, extra)).encode())
        response = read_to_end(sock)
    return status_of(response), body_of(response)


class Socks5Reply(NamedTuple):
    sock: socket.socket
    rep: int
    atyp: int
    host: str
    port: int


def address_bytes(atyp: int, host: str) -> bytes:
    if atyp == 1:
        return socket.inet_pton(socket.AF_INET, host)
    if atyp == 4:
        return socket.inet_pton(socket.AF_INET6, host)
    return bytes((len(host),)) + host.encode()


def socks5_request(proxy: px.Proxy, command: int, atyp: int, host: str, port: int, via: str = LOOP4, user: Optional[str] = None, password: Optional[str] = None) -> Socks5Reply:
    sock = connect_to_proxy(proxy.port, via)
    sock.sendall(b"\x05\x01\x02" if user is not None else b"\x05\x01\x00")
    chosen = recv_exact(sock, 2)
    assert chosen == (b"\x05\x02" if user is not None else b"\x05\x00"), "the greeting was answered %r" % chosen
    if user is not None:
        sock.sendall(b"\x01" + bytes((len(user),)) + user.encode() + bytes((len(password or ""),)) + (password or "").encode())
        assert recv_exact(sock, 2) == b"\x01\x00", "the credentials were refused"
    sock.sendall(bytes((5, command, 0, atyp)) + address_bytes(atyp, host) + struct.pack(">H", port))
    head = recv_exact(sock, 4)
    bound_atyp = head[3]
    if bound_atyp == 1:
        bound = socket.inet_ntop(socket.AF_INET, recv_exact(sock, 4))
    elif bound_atyp == 4:
        bound = socket.inet_ntop(socket.AF_INET6, recv_exact(sock, 16))
    else:
        raise AssertionError("the reply carries ATYP %d" % bound_atyp)
    (bound_port,) = struct.unpack(">H", recv_exact(sock, 2))
    return Socks5Reply(sock, head[1], bound_atyp, bound, bound_port)


def socks5_get(proxy: px.Proxy, atyp: int, host: str, port: int, via: str = LOOP4) -> Tuple[int, Optional[str]]:
    """CONNECT then GET: (reply code, the body the site answered or None)."""
    reply = socks5_request(proxy, 1, atyp, host, port, via)
    with reply.sock:
        if reply.rep != 0:
            return reply.rep, None
        reply.sock.sendall(GET)
        return reply.rep, body_of(read_to_end(reply.sock))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the five targets

def host_of(key: str) -> str:
    return {"dual": DUAL, "v6only": V6ONLY, "v4only": V4ONLY, "lit4": LOOP4, "lit6": LOOP6}[key]


def target_of(key: str, sites: FamilyTargets) -> Tuple[int, str, str]:
    """(SOCKS5 ATYP, host, the text of the CONNECT target) of one destination of the lab, standing at the TCP port of the sites."""
    host = host_of(key)
    atyp = {"lit4": 1, "lit6": 4}.get(key, 3)
    text = "[%s]" % host if key == "lit6" else host
    return atyp, host, "%s:%d" % (text, sites.tcp_port)


def offered(key: str) -> Tuple[int, ...]:
    """The families a target is reachable by: what the fake resolver lists for a name, the family of a literal."""
    literal = px.address_of(host_of(key))
    if literal is None:
        return tuple(sorted({family for family, _address in resolve(host_of(key))}))
    return (literal[0],)


def expected_family(policy: str, families: Tuple[int, ...]) -> Optional[int]:
    """The family an exit of ``policy`` leaves by when the target is reachable by ``families``: the first of its wishes that the target offers (4 + 6 = 10), None when none is."""
    first = 6 if policy.startswith("v6") else 4
    wishes = [first] + ([10 - first] if policy.endswith("first") else [])
    return next((family for family in wishes if family in families), None)


# ---------------------------------------------------------------------------------------------------------------------------------------------- HTTP and SOCKS5 under every policy

@pytest.mark.parametrize("key", lab.DESTINATIONS)
@pytest.mark.parametrize("policy", px.POLICIES)
@pytest.mark.parametrize("kind", [px.HTTP, px.SOCKS5])
def test_the_family_a_proxy_leaves_by_is_a_function_of_its_policy_and_of_the_target(env, sites, kind, policy, key):
    atyp, host, connect_target = target_of(key, sites)
    families = offered(key)
    want = expected_family(policy, families)
    proxy = env.proxy(kind, policy=policy)
    if kind == px.HTTP:
        status, body = http_connect(proxy, connect_target)
        worked, code = status == 200, status
    else:
        code, body = socks5_get(proxy, atyp, host, sites.tcp_port)
        worked = code == 0
    records = env.records.of(proxy)
    seen = "%s proxy, policy %s, target %s (offers %s): reply %s, site saw %r, records %s" % (kind, policy, key, families, code, body, json.dumps(records, sort_keys=True))
    assert len(records) == 1, "one request must leave one record: " + seen
    record = records[0]
    assert record["target_kind"] == {"lit4": "lit4", "lit6": "lit6"}.get(key, "name"), "the target was recorded as the wrong kind: " + seen
    if want is not None:
        assert worked and body == str(want), "the exit must be IPv%d: %s" % (want, seen)
        assert record["family"] == want and record["outcome"] == px.OK, "the record must say IPv%d: %s" % (want, seen)
        return
    literal = atyp != 3
    assert not worked and body is None, "no family of the policy is offered, the request must fail: " + seen
    assert code == (502 if kind == px.HTTP else (0x03 if literal else 0x04)), "the failure code is wrong: " + seen
    assert record["family"] is None and record["outcome"] == (px.FAMILY_NOT_ALLOWED if literal else px.NO_ADDRESS), "the failure must be recorded: " + seen


def test_a_first_family_that_cannot_connect_falls_back_to_the_other(env, sites):
    with pytest.raises(OSError):
        socket.create_connection((LOOP6, sites.v4_only_port), timeout=DEAD_MAN).close()
    proxy = env.proxy(px.HTTP, policy=px.V6FIRST)
    status, body = http_connect(proxy, "%s:%d" % (FALLBACK, sites.v4_only_port))
    records = env.records.of(proxy)
    assert (status, body) == (200, "4"), "the IPv6 address is first and refused, the IPv4 one must serve: status %s, body %r, records %s" % (status, body, records)
    assert records[0]["family"] == 4 and records[0]["outcome"] == px.OK, "the record must say IPv4: %s" % records


@pytest.mark.parametrize("kind", [px.HTTP, px.SOCKS5])
def test_the_relay_of_a_proxy_has_tcp_nodelay_on_the_socket_it_accepted_and_on_the_one_it_opened(env, sites, monkeypatch, kind):
    """The relay of the lab is traversed by our browser only (retail runs without it), so its two sockets must not keep Nagle's algorithm: Squid, nginx and a Go proxy set TCP_NODELAY on both (see
    ``_tcp_nodelay``). Read by value, on the sockets the proxy hands to ``relay``: the one it accepted from the client and the one it opened to the site."""
    seen: List[Tuple[int, int]] = []
    real = px.relay

    def spy(a: socket.socket, b: socket.socket, stop: socket.socket) -> None:
        seen.append((a.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY), b.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)))
        real(a, b, stop)

    monkeypatch.setattr(px, "relay", spy)
    proxy = env.proxy(kind)
    if kind == px.HTTP:
        status, body = http_connect(proxy, "%s:%d" % (LOOP4, sites.tcp_port))
        worked = (status, body) == (200, "4")
    else:
        code, body = socks5_get(proxy, 1, LOOP4, sites.tcp_port)
        worked = (code, body) == (0, "4")
    assert worked and len(seen) == 1, "the tunnel through the %s proxy did not carry the request through one relay: %d relays, body %r" % (kind, len(seen), body)
    accepted, opened = seen[0]
    kept = ["the socket it %s with TCP_NODELAY %d" % (what, value) for what, value in (("ACCEPTED from the client", accepted), ("OPENED to the site", opened)) if value == 0]
    assert not kept, "the %s proxy relays on %s (0 is Nagle's algorithm on)" % (kind, " and on ".join(kept))


@pytest.mark.parametrize("atyp, host", [(1, LOOP4), (3, DUAL), (4, LOOP6)])
def test_the_atyp_of_a_socks5_request_is_recorded_as_the_client_sent_it(env, sites, atyp, host):
    proxy = env.proxy(px.SOCKS5)
    code, body = socks5_get(proxy, atyp, host, sites.tcp_port)
    records = env.records.of(proxy)
    assert code == 0 and body in ("4", "6"), "CONNECT with ATYP %d to %s: reply %s, body %r" % (atyp, host, code, body)
    assert [r["atyp"] for r in records] == [atyp], "the client sent ATYP %d, the record says %s" % (atyp, records)


def test_a_socks5_proxy_listening_on_ipv6_serves_a_name_of_both_families(env, sites):
    proxy = env.proxy(px.SOCKS5, host=LOOP6)
    code, body = socks5_get(proxy, 3, DUAL, sites.tcp_port, via=LOOP6)
    assert (code, body) == (0, "6"), "reached over the IPv6 loopback: reply %s, body %r, records %s" % (code, body, env.records.of(proxy))


# ---------------------------------------------------------------------------------------------------------------------------------------------- credentials

def test_socks5_asks_for_the_credentials_it_is_configured_with(env, sites):
    proxy = env.proxy(px.SOCKS5, user="u", password="p")
    with socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN) as bare:
        bare.sendall(b"\x05\x01\x00")
        assert recv_exact(bare, 2) == b"\x05\xff", "a client that offers only 'no authentication' must be told there is no acceptable method"
    env.records.wait_for(proxy, "a greeting with no acceptable method", command="AUTH", outcome=px.NO_METHOD)
    with socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN) as wrong:
        wrong.sendall(b"\x05\x01\x02")
        assert recv_exact(wrong, 2) == b"\x05\x02"
        wrong.sendall(b"\x01\x01u\x01x")
        assert recv_exact(wrong, 2) == b"\x01\x01", "a wrong password must be answered with a failure status"
    env.records.wait_for(proxy, "a refused login", command="AUTH", outcome=px.AUTH_FAILED)
    reply = socks5_request(proxy, 1, 1, LOOP4, sites.tcp_port, user="u", password="p")
    with reply.sock:
        reply.sock.sendall(GET)
        body = body_of(read_to_end(reply.sock))
    assert reply.rep == 0 and body == "4", "the right credentials must serve: reply %s, body %r" % (reply.rep, body)


def test_an_http_proxy_asks_for_basic_credentials_when_configured(env, sites):
    proxy = env.proxy(px.HTTP, user="u", password="p")
    target = "%s:%d" % (LOOP4, sites.tcp_port)
    status, _ = http_connect(proxy, target)
    assert status == 407, "a request with no credentials must get 407, got %s" % status
    env.records.wait_for(proxy, "a refused request", outcome=px.AUTH_FAILED)
    status, body = http_connect(proxy, target, "Proxy-Authorization: Basic dTpw\r\n")
    assert (status, body) == (200, "4"), "the Basic credentials u:p must serve: status %s, body %r" % (status, body)


# ---------------------------------------------------------------------------------------------------------------------------------------------- SOCKS5 UDP

def udp_request(atyp: int, host: str, port: int, payload: bytes = b"ping") -> bytes:
    return b"\x00\x00\x00" + bytes((atyp,)) + address_bytes(atyp, host) + struct.pack(">H", port) + payload


def udp_answer(data: bytes) -> Tuple[int, str, bytes]:
    """(ATYP, source address, payload) of a datagram of the relay."""
    assert data[:3] == b"\x00\x00\x00", "the relay's datagram has the header %r" % data[:3]
    atyp = data[3]
    size = 4 if atyp == 1 else 16
    host = socket.inet_ntop(socket.AF_INET if atyp == 1 else socket.AF_INET6, data[4:4 + size])
    return atyp, host, data[4 + size + 2:]


def udp_client(via: str) -> socket.socket:
    sock = socket.socket(socket.AF_INET6 if ":" in via else socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((via, 0))
    sock.settimeout(DEAD_MAN)
    return sock


def associate(proxy: px.Proxy, via: str) -> Socks5Reply:
    return socks5_request(proxy, 3, 4 if ":" in via else 1, via, 0, via=via)


@pytest.mark.parametrize("via", [LOOP4, LOOP6])
def test_socks5_udp_both_relays_to_ipv4_and_ipv6_sites_and_lives_as_long_as_its_control_connection(env, sites, via):
    proxy = env.proxy(px.SOCKS5, host=via, udp=px.UDP_BOTH)
    control = associate(proxy, via)
    assert control.rep == 0 and control.host == via, "BND.ADDR must be the local address of the control connection (%s): reply %s, bound %s" % (via, control.rep, control.host)
    assert control.atyp == (4 if ":" in via else 1), "BND.ADDR carries ATYP %d for a control connection over %s" % (control.atyp, via)
    client = udp_client(via)
    try:
        for atyp, host, family in ((1, LOOP4, 4), (4, LOOP6, 6)):
            client.sendto(udp_request(atyp, host, sites.udp_port), (control.host, control.port))
            answer_atyp, source, payload = udp_answer(client.recvfrom(65535)[0])
            assert (answer_atyp, source, payload) == (atyp, host, str(family).encode()), "datagram to the IPv%d site: ATYP %d, source %s, payload %r" % (family, answer_atyp, source, payload)
            out = env.records.wait_for(proxy, "the datagram out", command="UDP", direction="out", family=family, outcome=px.FORWARDED)
            assert out["atyp"] == atyp, "the datagram was sent with ATYP %d: %s" % (atyp, out)
            env.records.wait_for(proxy, "the datagram back", command="UDP", direction="in", family=family, outcome=px.DELIVERED, atyp=atyp)
        client.sendto(udp_request(3, DUAL, sites.udp_port), (control.host, control.port))
        answer_atyp, source, payload = udp_answer(client.recvfrom(65535)[0])
        assert (answer_atyp, payload) == (4, b"6"), "a datagram to a dual name under v6first must leave by IPv6: ATYP %d, payload %r" % (answer_atyp, payload)
    finally:
        client.close()
    control.sock.close()
    env.records.wait_for(proxy, "the end of the association", command="UDP_ASSOCIATE", outcome=px.CLOSED)


def test_socks5_udp_v4_relays_only_ipv4_and_drops_and_records_ipv6(env, sites):
    proxy = env.proxy(px.SOCKS5, udp=px.UDP_V4)
    control = associate(proxy, LOOP4)
    client = udp_client(LOOP4)
    mark = len(sites.udp_families)
    try:
        client.sendto(udp_request(4, LOOP6, sites.udp_port), (control.host, control.port))
        dropped = env.records.wait_for(proxy, "the dropped datagram", command="UDP", direction="out", outcome=px.DROPPED_FAMILY)
        assert dropped["family"] == 6 and dropped["atyp"] == 4, "the IPv6 datagram must be recorded as dropped with its family: %s" % dropped
        client.sendto(udp_request(1, LOOP4, sites.udp_port), (control.host, control.port))
        _atyp, _source, payload = udp_answer(client.recvfrom(65535)[0])
        assert payload == b"4", "an IPv4 datagram must still be relayed: payload %r" % payload
        client.sendto(udp_request(3, DUAL, sites.udp_port), (control.host, control.port))
        _atyp, _source, payload = udp_answer(client.recvfrom(65535)[0])
        assert payload == b"4", "a dual name must go out by IPv4 when the relay carries IPv4 only: payload %r" % payload
    finally:
        client.close()
        control.sock.close()
    reached = sites.udp_families[mark:]
    assert reached == [4, 4], "the IPv6 site must not receive anything; the sites saw families %s" % reached
    forwarded = [r for r in env.records.of(proxy) if r.get("outcome") == px.FORWARDED]
    assert all(r["family"] == 4 for r in forwarded), "no datagram may be recorded as forwarded over IPv6: %s" % forwarded


SITES_OF = {4: (1, LOOP4), 6: (4, LOOP6)}


def _udp_round(env, sites, proxy, sent: Tuple[int, ...]) -> Tuple[List[int], List[Dict[str, Any]]]:
    """Send one datagram to the loopback site of each family of ``sent``; (the families the sites saw, the records of the datagrams going out). The datagrams are sent one after the other:
    a relayed one is answered, a dropped one is awaited by its record, so no clock decides."""
    control = associate(proxy, LOOP4)
    client = udp_client(LOOP4)
    mark = len(sites.udp_families)
    try:
        for family in sent:
            atyp, host = SITES_OF[family]
            client.sendto(udp_request(atyp, host, sites.udp_port), (control.host, control.port))
            env.records.wait_for(proxy, "the datagram to the IPv%d site" % family, command="UDP", direction="out", family=family)
            if [r for r in env.records.of(proxy) if r.get("direction") == "out" and r.get("family") == family and r.get("outcome") == px.FORWARDED]:
                udp_answer(client.recvfrom(65535)[0])
    finally:
        client.close()
        control.sock.close()
    out = [r for r in env.records.of(proxy) if r.get("command") == "UDP" and r.get("direction") == "out"]
    return sites.udp_families[mark:], out


@pytest.mark.parametrize("udp", [px.UDP_BOTH, px.UDP_STRICT])
@pytest.mark.parametrize("policy,carried,refused", [(px.V4, 4, 6), (px.V6, 6, 4)])
def test_socks5_udp_both_and_strict_carry_only_the_families_of_the_exit_policy(env, sites, udp, policy, carried, refused):
    """The relay is coherent with the exit (the core's rule: it carries every family the exit has and none the exit lacks): the families of ``preference(policy)``, as for the connections."""
    proxy = env.proxy(px.SOCKS5, udp=udp, policy=policy)
    reached, out = _udp_round(env, sites, proxy, (refused, carried))
    assert reached == [carried], "under policy %s only the IPv%d site may receive a datagram; the sites saw families %s" % (policy, carried, reached)
    dropped = [r for r in out if r["outcome"] == px.DROPPED_FAMILY]
    assert [r["family"] for r in dropped] == [refused], "the datagram to the IPv%d site must be dropped and recorded with its family: %s" % (refused, out)
    assert [r["family"] for r in out if r["outcome"] == px.FORWARDED] == [carried], "only the IPv%d datagram may be forwarded: %s" % (carried, out)


@pytest.mark.parametrize("udp", [px.UDP_BOTH, px.UDP_STRICT])
@pytest.mark.parametrize("policy", [px.V6FIRST, px.V4FIRST])
def test_socks5_udp_both_and_strict_carry_both_families_when_the_policy_has_both(env, sites, udp, policy):
    proxy = env.proxy(px.SOCKS5, udp=udp, policy=policy)
    reached, out = _udp_round(env, sites, proxy, (4, 6))
    assert sorted(reached) == [4, 6], "under policy %s both sites must receive a datagram; the sites saw families %s" % (policy, reached)
    assert not [r for r in out if r["outcome"] == px.DROPPED_FAMILY], "no datagram may be dropped for its family under %s: %s" % (policy, out)


@pytest.mark.parametrize("policy", [px.V4, px.V6])
def test_socks5_udp_extra_carries_both_families_whatever_the_policy_is(env, sites, policy):
    """``extra`` is the incoherent relay: it carries the family the exit lacks."""
    assert px.UDP_EXTRA in px.UDP_MODES, "the mode extra must be in the vocabulary of the udp modes"
    proxy = env.proxy(px.SOCKS5, udp=px.UDP_EXTRA, policy=policy)
    reached, out = _udp_round(env, sites, proxy, (4, 6))
    assert sorted(reached) == [4, 6], "extra under policy %s must relay to both sites; the sites saw families %s" % (policy, reached)
    assert not [r for r in out if r["outcome"] == px.DROPPED_FAMILY], "extra must not drop a family: %s" % out


def test_socks5_udp_extra_is_read_from_a_configuration():
    config = px.ProxyConfig.from_dict({"name": "x", "type": "socks5", "host": LOOP4, "port": 0, "policy": "v4", "udp": "extra"})
    assert config.udp == px.UDP_EXTRA, "a configuration with udp extra must be accepted: %s" % config


def test_socks5_udp_none_refuses_the_association_with_reply_7(env):
    proxy = env.proxy(px.SOCKS5, udp=px.UDP_NONE)
    control = associate(proxy, LOOP4)
    control.sock.close()
    assert control.rep == 0x07, "UDP ASSOCIATE must be refused with reply 0x07, got 0x%02x" % control.rep
    refused = env.records.wait_for(proxy, "the refused association", command="UDP_ASSOCIATE", outcome=px.UDP_REFUSED)
    assert refused["udp"] == px.UDP_NONE, "the record must carry the udp mode: %s" % refused


# ---------------------------------------------------------------------------------------------------------------------------------------------- SOCKS4

def socks4_request(ip: bytes, name: Optional[str], dst: int) -> bytes:
    request = b"\x04\x01" + struct.pack(">H", dst) + ip + b"user\x00"
    return request + (name.encode() + b"\x00" if name is not None else b"")


def socks4_get(proxy: px.Proxy, ip: bytes, name: Optional[str], sites: FamilyTargets) -> Tuple[int, Optional[str]]:
    with socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN) as sock:
        sock.sendall(socks4_request(ip, name, sites.tcp_port))
        reply = recv_exact(sock, 8)
        assert reply[0] == 0, "a SOCKS4 reply starts with version byte 0, got %d" % reply[0]
        if reply[1] != 0x5A:
            return reply[1], None
        sock.sendall(GET)
        return reply[1], body_of(read_to_end(sock))


def test_socks4_connects_to_an_ipv4_literal(env, sites):
    proxy = env.proxy(px.SOCKS4)
    code, body = socks4_get(proxy, socket.inet_aton(LOOP4), None, sites)
    record = env.records.of(proxy)[0]
    assert (code, body) == (0x5A, "4"), "SOCKS4 CONNECT to an IPv4 literal: reply 0x%02x, body %r" % (code, body)
    assert (record["target_kind"], record["family"], record["atyp"]) == ("lit4", 4, None), "the record of a SOCKS4 literal: %s" % record


def test_socks4_refuses_an_ipv4_literal_when_the_policy_is_ipv6_only(env, sites):
    proxy = env.proxy(px.SOCKS4, policy=px.V6)
    code, body = socks4_get(proxy, socket.inet_aton(LOOP4), None, sites)
    record = env.records.of(proxy)[0]
    assert (code, body) == (0x5B, None), "SOCKS4 to an IPv4 literal under policy v6 must be rejected (0x5B): 0x%02x" % code
    assert record["outcome"] == px.FAMILY_NOT_ALLOWED and record["family"] is None, "the rejection must be recorded: %s" % record


def test_socks4_has_no_field_for_a_literal_that_is_not_ipv4(env):
    proxy = env.proxy(px.SOCKS4)
    with pytest.raises(OSError):
        socket.inet_aton(LOOP6)        # the request has four bytes for the address: no client can send an IPv6 literal
    assert env.records.of(proxy) == [], "nothing was sent, so nothing may be recorded: %s" % env.records.of(proxy)


@pytest.mark.parametrize("kind,opening", [(px.SOCKS4, b"\x05\x01\x00"), (px.SOCKS5, b"\x04")])
def test_a_socks_proxy_refuses_the_other_version_at_its_first_byte(env, kind, opening):
    """Firefox sends a SOCKS5 greeting (3 bytes) to a SOCKS4 proxy when the destination is an IPv6 address (nsSOCKSSocketInfo::ConnectToProxy). A real proxy reads the version and closes; one that waits for the
    8 bytes of a SOCKS4 request holds the browser for ``HANDSHAKE_SECONDS`` at each attempt. The record is the event: it is written when the version is refused, while the client still has its side open."""
    proxy = env.proxy(kind)
    with socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN) as sock:
        sock.sendall(opening)
        refused = env.records.wait_for(proxy, "the refused version", outcome=px.BAD_REQUEST)
        assert read_to_end(sock) == b"", "a refused version is answered with nothing but the end of the connection"
    assert refused["error"].endswith("version byte %d" % opening[0]), "the record must say the version it was sent: %s" % refused


def test_socks4a_serves_a_name_and_records_it_as_a_name(env, sites):
    proxy = env.proxy(px.SOCKS4)
    code, body = socks4_get(proxy, b"\x00\x00\x00\x01", DUAL, sites)
    record = env.records.of(proxy)[0]
    assert (code, body) == (0x5A, "6"), "SOCKS4a CONNECT to a dual name under v6first: reply 0x%02x, body %r" % (code, body)
    assert (record["target_kind"], record["target"], record["family"]) == ("name", DUAL, 6), "the record of a SOCKS4a name: %s" % record


# ---------------------------------------------------------------------------------------------------------------------------------------------- HTTP forms and HTTPS

def url_of(key: str, sites: FamilyTargets) -> str:
    _atyp, _host, target = target_of(key, sites)
    return "http://%s/family" % target


@pytest.mark.parametrize("key", ["dual", "lit4", "lit6"])
def test_an_absolute_form_request_is_forwarded_in_origin_form(env, sites, key):
    proxy = env.proxy(px.HTTP)
    mark = len(sites.heads)
    status, body = http_absolute(proxy, url_of(key, sites))
    want = expected_family(px.V6FIRST, offered(key))
    record = env.records.of(proxy)[0]
    assert (status, body) == (200, str(want)), "absolute-form GET to %s: status %s, body %r (wanted IPv%s)" % (key, status, body, want)
    assert (record["command"], record["form"], record["family"]) == ("GET", "absolute", want), "the record of an absolute-form request: %s" % record
    head = sites.heads[mark:]
    assert len(head) == 1 and head[0].startswith("GET /family HTTP/1.1\r\n"), "the site must get the request line in origin form, it got %r" % head
    assert "proxy-connection" not in head[0].lower(), "hop-by-hop proxy headers must not reach the site: %r" % head


@pytest.fixture
def certificate(tmp_path):
    return make_certificate(tmp_path, dns_names=("proxy.test",), ip_addresses=(LOOP4,))[:2]


def test_an_https_proxy_serves_connect_and_absolute_form_behind_tls(env, sites, certificate):
    cert, key = certificate
    proxy = env.proxy(px.HTTPS, cert=str(cert), key=str(key))
    status, body = http_connect(proxy, "%s:%d" % (DUAL, sites.tcp_port), cafile=cert)
    assert (status, body) == (200, "6"), "CONNECT through TLS to a dual name under v6first: status %s, body %r" % (status, body)
    status, body = http_absolute(proxy, url_of("lit4", sites), cafile=cert)
    assert (status, body) == (200, "4"), "absolute form through TLS to an IPv4 literal: status %s, body %r" % (status, body)
    forms = [(r["command"], r["form"], r["type"]) for r in env.records.of(proxy)]
    assert forms == [("CONNECT", "connect", "https"), ("GET", "absolute", "https")], "the records of an https proxy: %s" % forms


# ---------------------------------------------------------------------------------------------------------------------------------------------- the lab only

def test_a_target_outside_the_lab_is_refused_without_being_dialled_or_written(env):
    http = env.proxy(px.HTTP)
    socks5 = env.proxy(px.SOCKS5)
    socks4 = env.proxy(px.SOCKS4)
    status, _ = http_connect(http, "%s:80" % OUTSIDE4)
    reply = socks5_request(socks5, 1, 1, OUTSIDE4, 80)
    reply.sock.close()
    with socket.create_connection((LOOP4, socks4.port), timeout=DEAD_MAN) as sock:
        sock.sendall(socks4_request(socket.inet_aton(OUTSIDE4), None, 80))
        reply4 = recv_exact(sock, 8)[1]
    assert (status, reply.rep, reply4) == (403, 0x02, 0x5B), "an address outside the lab must be refused (HTTP 403, SOCKS5 0x02, SOCKS4 0x5B); got %s, 0x%02x, 0x%02x" % (status, reply.rep, reply4)
    records = env.records.all()
    assert len(records) == 3 and all(r["outcome"] == px.OUTSIDE_LAB and r["target"] is None and r["family"] is None for r in records), "the refusals must be recorded without the address: %s" % records
    assert OUTSIDE4 not in json.dumps(records), "an address outside the lab must never be written in the record: %s" % records


def test_an_address_the_resolver_gives_outside_the_lab_is_refused_too(env):
    proxy = env.proxy(px.SOCKS5)
    reply = socks5_request(proxy, 1, 3, OUTSIDE_NAME, 80)
    reply.sock.close()
    records = env.records.of(proxy)
    assert reply.rep == 0x02, "a name that resolves outside the lab must be refused (0x02), got 0x%02x" % reply.rep
    assert records[0]["outcome"] == px.OUTSIDE_LAB and OUTSIDE_NAMED not in json.dumps(records), "the refusal must be recorded without the address: %s" % records


def test_an_address_the_allow_file_names_passes_the_guard(env, tmp_path):
    # The decision is read without sending anything: a test that is not e2e never leaves the machine, and nothing here could answer at a public address.
    allowed = tmp_path / "allow.json"
    allowed.write_text(json.dumps(["%s/32" % OUTSIDE4]), encoding="utf-8")
    networks = px.load_networks(allowed)
    assert [str(n) for n in networks] == ["%s/32" % OUTSIDE4], "the allow file must load as the networks it lists: %s" % list(networks)
    with_file = env.proxy(px.SOCKS5, allow=networks)
    dial, candidates = with_file._candidates(OUTSIDE4, False)
    assert (dial.outcome, dial.target, candidates) == (px.OK, OUTSIDE4, [(4, OUTSIDE4)]), "an address of the allow file must pass the guard and be tried: %s, %s" % (dial, candidates)
    assert px.inside_lab(LOOP4, with_file.networks), "the allow file adds to loopback and the documentation ranges, it does not replace them"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(["not-a-network"]), encoding="utf-8")
    with pytest.raises(ValueError):
        px.load_networks(bad)


def test_the_same_address_without_the_allow_file_is_refused_and_not_written(env):
    proxy = env.proxy(px.SOCKS5)
    dial, candidates = proxy._candidates(OUTSIDE4, False)
    assert (dial.outcome, dial.target, candidates) == (px.OUTSIDE_LAB, None, []), "without the allow file the address is outside the lab and is not tried: %s, %s" % (dial, candidates)
    reply = socks5_request(proxy, 1, 1, OUTSIDE4, 80)
    reply.sock.close()
    assert reply.rep == 0x02, "a CONNECT to it must be refused (0x02), got 0x%02x" % reply.rep
    assert OUTSIDE4 not in json.dumps(env.records.all()), "an address outside the lab must never be written in the record: %s" % env.records.all()


# ---------------------------------------------------------------------------------------------------------------------------------------------- the lab's DNS

class DnsFixture(NamedTuple):
    port: int
    queries: List[Dict[str, object]]
    server: "dns.ZoneServer"

    def asked(self) -> List[Dict[str, object]]:
        """The records of the questions the server was asked, once it has written every one it answered (its log is written by a thread of its own)."""
        self.server.flush()
        return self.queries


def _serve_zone(zone: Dict[str, Dict[str, List[str]]]):
    queries: List[Dict[str, object]] = []
    server = dns.ZoneServer([LOOP4], 0, zone, queries.append, "unit")
    server.start()
    return server, DnsFixture(server._sockets[0].getsockname()[1], queries, server)   # the UDP socket is the first one made


def test_the_lab_resolver_asks_a_and_aaaa_and_gives_what_the_zone_has():
    server, found = _serve_zone(lab.ZONE_RECORDS)
    try:
        resolver = px.DnsResolver(LOOP4, found.port)
        for name, records in lab.ZONE_RECORDS.items():
            want = [(4, a) for a in records.get("A", [])] + [(6, a) for a in records.get("AAAA", [])]
            assert resolver(name) == want, "%s: the zone has %s, the resolver gave %s" % (name, want, resolver(name))
        assert resolver("missing.test") == [], "a name the zone does not have must give an empty list"
    finally:
        server.stop()
    asked = {(q["name"], q["type"]) for q in found.asked()}
    assert {("dual.test", "A"), ("dual.test", "AAAA"), ("missing.test", "A"), ("missing.test", "AAAA")} <= asked, "the lab DNS must have been asked for A and AAAA of each name: %s" % sorted(asked)


def test_a_proxy_that_resolves_with_the_lab_dns_reaches_the_site_the_zone_names(env, sites):
    server, found = _serve_zone({DUAL: {"A": [LOOP4], "AAAA": [LOOP6]}})
    try:
        env.resolver = px.DnsResolver(LOOP4, found.port)
        proxy = env.proxy(px.HTTP)
        status, body = http_connect(proxy, "%s:%d" % (DUAL, sites.tcp_port))
    finally:
        server.stop()
    assert (status, body) == (200, "6"), "a name of both families through the proxy and the lab DNS: status %s, body %r, records %s" % (status, body, env.records.of(proxy))
    asked = sorted(str(q["type"]) for q in found.asked())
    assert asked == ["A", "AAAA"], "the proxy must ask the lab DNS once for each family, it asked %s" % asked


# ---------------------------------------------------------------------------------------------------------------------------------------------- SOCKS5 UDP, strict (RFC 1928 section 7)

def test_strict_udp_accepts_the_first_datagram_and_binds_the_association_to_its_source_port(env, sites):
    proxy = env.proxy(px.SOCKS5, udp=px.UDP_STRICT)
    control = associate(proxy, LOOP4)
    first, other = udp_client(LOOP4), udp_client(LOOP4)
    mark = len(sites.udp_families)
    try:
        first.sendto(udp_request(1, LOOP4, sites.udp_port), (control.host, control.port))
        assert udp_answer(first.recvfrom(65535)[0])[2] == b"4", "the first datagram must be relayed and answered"
        other_port = other.getsockname()[1]
        other.sendto(udp_request(1, LOOP4, sites.udp_port), (control.host, control.port))
        dropped = env.records.wait_for(proxy, "the datagram of another source port", command="UDP", direction="out", outcome=px.DROPPED_SOURCE)
        assert dropped["source_port"] == other_port and dropped["reason"] == "bound", "the drop must name the source port and say the association was bound: %s" % dropped
        first.sendto(udp_request(1, LOOP4, sites.udp_port), (control.host, control.port))
        assert udp_answer(first.recvfrom(65535)[0])[2] == b"4", "the bound source must still be served after a foreign datagram"
    finally:
        first.close()
        other.close()
        control.sock.close()
    reached = sites.udp_families[mark:]
    assert reached == [4, 4], "only the two datagrams of the bound source may reach the site; the sites saw families %s" % reached


def test_strict_udp_holds_the_association_to_the_source_the_client_declared(env, sites):
    proxy = env.proxy(px.SOCKS5, udp=px.UDP_STRICT)
    declared, stranger = udp_client(LOOP4), udp_client(LOOP4)
    control = socks5_request(proxy, 3, 1, LOOP4, declared.getsockname()[1])
    mark = len(sites.udp_families)
    try:
        assert control.rep == 0, "UDP ASSOCIATE with a declared source must be granted: reply %s" % control.rep
        stranger.sendto(udp_request(1, LOOP4, sites.udp_port), (control.host, control.port))
        dropped = env.records.wait_for(proxy, "the datagram of an undeclared source", command="UDP", direction="out", outcome=px.DROPPED_SOURCE)
        assert dropped["source_port"] == stranger.getsockname()[1] and dropped["reason"] == "declared", "the drop must say the source is not the declared one: %s" % dropped
        declared.sendto(udp_request(1, LOOP4, sites.udp_port), (control.host, control.port))
        assert udp_answer(declared.recvfrom(65535)[0])[2] == b"4", "the declared source must be served, even after a stranger came first"
    finally:
        declared.close()
        stranger.close()
        control.sock.close()
    assert sites.udp_families[mark:] == [4], "only the declared source's datagram may reach the site; the sites saw %s" % sites.udp_families[mark:]


def test_strict_udp_relays_to_both_families_like_both(env, sites):
    proxy = env.proxy(px.SOCKS5, udp=px.UDP_STRICT)
    control = associate(proxy, LOOP4)
    client = udp_client(LOOP4)
    try:
        for atyp, host, family in ((1, LOOP4, 4), (4, LOOP6, 6)):
            client.sendto(udp_request(atyp, host, sites.udp_port), (control.host, control.port))
            answered = udp_answer(client.recvfrom(65535)[0])
            assert (answered[0], answered[2]) == (atyp, str(family).encode()), "strict must relay to the IPv%d site: %s" % (family, answered)
    finally:
        client.close()
        control.sock.close()


# ---------------------------------------------------------------------------------------------------------------------------------------------- HTTP/2 CONNECT (RFC 9113 section 8.5)

def h2_connect(proxy: px.Proxy, authority: str, cafile: Path) -> Tuple[Optional[int], str]:
    """CONNECT in an h2 stream with the ``:authority`` EXACTLY as given, then GET through the stream: (status, what the site answered: its body, or empty)."""
    context = ssl.create_default_context(cafile=str(cafile))
    context.set_alpn_protocols(["h2"])
    sock = context.wrap_socket(socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN), server_hostname="proxy.test")
    try:
        assert sock.selected_alpn_protocol() == "h2", "the proxy must pick h2 when it is offered: it picked %r" % sock.selected_alpn_protocol()
        conn = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True, header_encoding="utf-8"))
        conn.initiate_connection()
        conn.send_headers(1, [(":method", "CONNECT"), (":authority", authority)])
        sock.sendall(conn.data_to_send())
        status: Optional[int] = None
        received = b""
        done = False
        while not done:
            data = sock.recv(65536)
            if not data:
                break
            for event in conn.receive_data(data):
                if isinstance(event, h2.events.ResponseReceived):
                    status = int(dict(event.headers)[":status"])
                    if status == 200:
                        conn.send_data(1, GET)
                elif isinstance(event, h2.events.DataReceived):
                    received += event.data
                    conn.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                elif isinstance(event, (h2.events.StreamEnded, h2.events.StreamReset)):
                    done = True
            out = conn.data_to_send()
            if out:
                sock.sendall(out)
        return status, body_of(received)
    finally:
        sock.close()


H2_CASES = {
    "name": (lambda port: "%s:%d" % (DUAL, port), 200, "6", px.OK, "name"),
    "ipv4": (lambda port: "%s:%d" % (LOOP4, port), 200, "4", px.OK, "lit4"),
    "ipv6-in-brackets": (lambda port: "[%s]:%d" % (LOOP6, port), 200, "6", px.OK, "lit6"),
    "ipv6-without-brackets": (lambda port: "%s:%d" % (LOOP6, port), 400, "", px.BAD_AUTHORITY, None),
    "name-that-does-not-resolve": (lambda port: "nowhere.test:%d" % port, 502, "", px.NO_ADDRESS, "name"),
}


@pytest.mark.parametrize("case", sorted(H2_CASES))
def test_an_h2_connect_is_served_by_its_authority_and_the_raw_authority_is_recorded(env, sites, certificate, case):
    cert, key = certificate
    build, status_wanted, body_wanted, outcome, kind = H2_CASES[case]
    authority = build(sites.tcp_port)
    proxy = env.proxy(px.HTTPS, cert=str(cert), key=str(key), h2=True)
    mark = len(sites.heads)
    status, body = h2_connect(proxy, authority, cert)
    records = env.records.of(proxy)
    seen = "case %s, :authority %r: status %s, body %r, records %s" % (case, authority, status, body, json.dumps(records, sort_keys=True))
    assert (status, body) == (status_wanted, body_wanted), "the answer to the CONNECT is wrong: " + seen
    assert len(records) == 1, "one CONNECT must leave one record: " + seen
    record = records[0]
    assert (record["form"], record["command"], record["outcome"], record["status"], record["target_kind"]) == ("h2", "CONNECT", outcome, status_wanted, kind), "the record is wrong: " + seen
    assert record["authority"] == authority, "the proxy must record :authority exactly as it arrived: " + seen
    if status_wanted != 200:
        assert len(sites.heads) == mark, "a CONNECT the proxy refused must not have reached a site (the proxy does not correct the authority): " + seen


def test_an_https_proxy_with_h2_still_serves_a_client_that_does_not_ask_for_it(env, sites, certificate):
    cert, key = certificate
    proxy = env.proxy(px.HTTPS, cert=str(cert), key=str(key), h2=True)
    status, body = http_connect(proxy, "%s:%d" % (DUAL, sites.tcp_port), cafile=cert)
    records = env.records.of(proxy)
    assert (status, body) == (200, "6"), "an HTTP/1.1 CONNECT over TLS without ALPN: status %s, body %r, records %s" % (status, body, records)
    assert records[0]["form"] == "connect", "the request was not h2 and must not be recorded as one: %s" % records


def test_h2_is_an_option_of_an_https_proxy_only():
    with pytest.raises(ValueError, match="https proxy"):
        px.ProxyConfig.from_dict({"name": "a", "type": "http", "host": LOOP4, "h2": True})
    assert px.ProxyConfig.from_dict({"name": "a", "type": "https", "host": LOOP4, "cert": "c", "key": "k", "h2": True}).h2 is True


# ---------------------------------------------------------------------------------------------------------------------------------------------- connect_ports (the default rule of Squid)

def _port_refusals(env, proxy):
    return [r for r in env.records.of(proxy) if r["outcome"] == px.PORT_NOT_ALLOWED]


def test_a_proxy_with_connect_ports_serves_the_port_it_lists_and_refuses_the_others_with_403(env, sites):
    proxy = env.proxy(px.HTTP, connect_ports=(sites.tcp_port,))
    refusing = env.proxy(px.HTTP, connect_ports=(443,))
    status, body = http_connect(proxy, "%s:%d" % (LOOP4, sites.tcp_port))
    assert (status, body) == (200, "4"), "the port the list holds must be served: status %s, body %r" % (status, body)
    mark = len(sites.heads)
    status, body = http_connect(refusing, "%s:%d" % (LOOP4, sites.tcp_port))
    status80, _ = http_connect(refusing, "%s:80" % LOOP4)
    assert (status, body, status80) == (403, None, 403), "a port outside the list must get 403, got %s and %s for :80" % (status, status80)
    assert len(sites.heads) == mark, "a refused CONNECT must not reach a site"
    records = _port_refusals(env, refusing)
    assert [(r["command"], r["form"], r["port"], r["status"], r["target"], r["family"]) for r in records] == [
        ("CONNECT", "connect", sites.tcp_port, 403, LOOP4, None), ("CONNECT", "connect", 80, 403, LOOP4, None)], "the refusals are recorded: %s" % env.records.of(refusing)
    assert not _port_refusals(env, proxy), "the proxy that lists the port refused nothing: %s" % env.records.of(proxy)


def test_the_port_of_a_connect_is_checked_before_the_credentials_as_squid_does(env, sites):
    proxy = env.proxy(px.HTTP, user="u", password="p", connect_ports=(443,))
    status, _ = http_connect(proxy, "%s:80" % LOOP4)
    assert status == 403 and len(_port_refusals(env, proxy)) == 1, "a refused port must be 403 even without credentials, got %s" % status
    status, _ = http_connect(proxy, "%s:%d" % (LOOP4, sites.tcp_port))
    assert status == 403, "the credentials do not open a port outside the list, got %s" % status


def test_the_name_in_a_refused_connect_is_recorded_as_a_name_and_an_address_outside_the_lab_is_not_written(env):
    proxy = env.proxy(px.HTTP, connect_ports=(443,))
    http_connect(proxy, "%s:80" % DUAL)
    http_connect(proxy, "%s:80" % OUTSIDE4)
    named, hidden = _port_refusals(env, proxy)
    assert (named["target_kind"], named["target"], hidden["target"]) == ("name", DUAL, None), "the records of the refusals: %s" % env.records.of(proxy)
    assert OUTSIDE4 not in json.dumps(env.records.of(proxy)), "an address outside the lab must never be written in the record"


@contextlib.contextmanager
def _a_second_port_of_the_test():
    """A port of the system's pick that this test listens on, beside the one of the sites: what is accepted there is closed. A test never dials a port it does not own (who listens on it is the machine's choice)."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind((LOOP4, 0))
    listener.listen(LISTEN_QUEUE)
    port = listener.getsockname()[1]
    stop = threading.Event()

    def accept() -> None:
        while not stop.is_set():
            conn, _ = listener.accept()
            conn.close()

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield port
    finally:
        stop.set()
        socket.create_connection((LOOP4, port), timeout=DEAD_MAN).close()     # wakes the accept, on both systems
        thread.join()
        listener.close()


def test_without_connect_ports_a_connect_to_any_port_is_dialled_as_before(env, sites):
    proxy = env.proxy(px.HTTP)
    explicit_null = env.proxy(px.HTTP, connect_ports=None)
    with _a_second_port_of_the_test() as other:
        for each in (proxy, explicit_null):
            status, body = http_connect(each, "%s:%d" % (LOOP4, sites.tcp_port))
            assert (status, body) == (200, "4"), "no limit of ports: status %s, body %r" % (status, body)
            with connect_to_proxy(each.port) as sock:
                sock.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n\r\n" % (LOOP4, other, LOOP4, other)).encode())
                assert status_of(read_head(sock)) == 200, "a second port, with no list, is served: %s" % env.records.of(each)
            assert not _port_refusals(env, each), "a proxy with no list must not refuse a port: %s" % env.records.of(each)
            assert [r["port"] for r in env.records.of(each)] == [sites.tcp_port, other], "the CONNECT to the second port was dialled (and is recorded as the dial says): %s" % env.records.of(each)


def test_an_absolute_form_request_is_not_limited_by_connect_ports(env, sites):
    proxy = env.proxy(px.HTTP, connect_ports=(443,))
    status, body = http_absolute(proxy, url_of("lit4", sites))
    record = env.records.of(proxy)[0]
    assert (status, body) == (200, "4"), "an absolute-form GET to a port outside the list: status %s, body %r" % (status, body)
    assert (record["command"], record["form"], record["outcome"]) == ("GET", "absolute", px.OK), "the record of the GET: %s" % record


def test_an_https_proxy_limits_the_ports_of_a_connect_in_http_1_1_and_in_h2(env, sites, certificate):
    cert, key = certificate
    proxy = env.proxy(px.HTTPS, cert=str(cert), key=str(key), h2=True, connect_ports=(sites.tcp_port,))
    refusing = env.proxy(px.HTTPS, cert=str(cert), key=str(key), h2=True, connect_ports=(443,))
    target = "%s:%d" % (LOOP4, sites.tcp_port)
    assert http_connect(proxy, target, cafile=cert) == (200, "4"), "HTTP/1.1 over TLS, a listed port"
    assert h2_connect(proxy, target, cert) == (200, "4"), "h2, a listed port"
    mark = len(sites.heads)
    assert http_connect(refusing, target, cafile=cert) == (403, None), "HTTP/1.1 over TLS, a port outside the list"
    assert h2_connect(refusing, target, cert) == (403, ""), "h2, a port outside the list"
    assert h2_connect(refusing, "%s:80" % LOOP4, cert) == (403, ""), "h2, :80"
    assert len(sites.heads) == mark, "a refused CONNECT must not reach a site"
    seen = [(r["form"], r["command"], r["port"], r["status"], r.get("authority")) for r in _port_refusals(env, refusing)]
    assert seen == [("connect", "CONNECT", sites.tcp_port, 403, None), ("h2", "CONNECT", sites.tcp_port, 403, target), ("h2", "CONNECT", 80, 403, "%s:80" % LOOP4)], "the refusals of the https proxy: %s" % env.records.of(refusing)
    assert not _port_refusals(env, proxy), "the proxy that lists the port refused nothing: %s" % env.records.of(proxy)


def test_connect_ports_is_an_option_of_http_and_https_proxies_only_and_must_be_ports():
    for kind in ("socks5", "socks4"):
        with pytest.raises(ValueError, match="connect_ports"):
            px.ProxyConfig.from_dict({"name": "a", "type": kind, "host": LOOP4, "connect_ports": [443]})
    for bad in ([0], [70000], ["443"], [True], 443):
        with pytest.raises(ValueError, match="connect_ports"):
            px.ProxyConfig.from_dict({"name": "a", "type": "http", "host": LOOP4, "connect_ports": bad})
    assert px.ProxyConfig.from_dict({"name": "a", "type": "http", "host": LOOP4, "connect_ports": [443, 8443]}).connect_ports == (443, 8443)
    assert px.ProxyConfig.from_dict({"name": "a", "type": "http", "host": LOOP4, "connect_ports": None}).connect_ports is None
    assert px.ProxyConfig.from_dict({"name": "a", "type": "socks5", "host": LOOP4}).connect_ports is None


# ---------------------------------------------------------------------------------------------------------------------------------------------- names_only (a proxy that resolves every name itself and refuses an address)

def _literal_refusals(env, proxy):
    return [r for r in env.records.of(proxy) if r["outcome"] == px.LITERAL_REFUSED]


def test_a_names_only_socks5_proxy_refuses_an_address_with_reply_2_and_serves_a_name_the_lab_resolves(env, sites):
    proxy = env.proxy(px.SOCKS5, policy=px.V4, udp=px.UDP_NONE, names_only=True)
    mark = len(sites.heads)
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (2, None), "an IPv4 address (ATYP 1) must get reply 2 (connection not allowed by ruleset)"
    assert socks5_get(proxy, 4, LOOP6, sites.tcp_port) == (2, None), "an IPv6 address (ATYP 4) must get reply 2"
    assert len(sites.heads) == mark, "a refused CONNECT must not reach a site"
    assert socks5_get(proxy, 3, DUAL, sites.tcp_port) == (0, "4"), "a name (ATYP 3) is resolved by the resolver of the lab and served, over the family of the policy"
    assert [(r["command"], r["atyp"], r["target_kind"], r["target"], r["outcome"]) for r in env.records.of(proxy)] == [
        ("CONNECT", 1, "lit4", LOOP4, px.LITERAL_REFUSED), ("CONNECT", 4, "lit6", LOOP6, px.LITERAL_REFUSED), ("CONNECT", 3, "name", DUAL, px.OK)], env.records.of(proxy)


def test_a_names_only_socks5_proxy_refuses_an_address_written_as_a_name_with_reply_2(env, sites):
    """Retail Firefox with remote DNS sends a literal destination as a name: nsSOCKSIOLayer.cpp, ``nsSOCKSSocketInfo::WriteV5ConnectRequest``, writes address type 3 (ATYP 3) with the destination host whatever it is, an IP
    literal too. A proxy that takes names only refuses an address in every form, so an ATYP 3 that carries a literal gets reply 2 and no site is reached (the cell ``names-only-literal`` found retail loading the IPv4 literal
    through the proxy of the lab: the proxy tunnelled an address). A real name in ATYP 3 is still served."""
    proxy = env.proxy(px.SOCKS5, policy=px.V4, udp=px.UDP_NONE, names_only=True)
    mark = len(sites.heads)
    assert socks5_get(proxy, 3, LOOP4, sites.tcp_port) == (2, None), "an IPv4 literal written as a name (ATYP 3) must get reply 2 (connection not allowed by ruleset)"
    assert socks5_get(proxy, 3, LOOP6, sites.tcp_port) == (2, None), "an IPv6 literal written as a name (ATYP 3) must get reply 2"
    assert len(sites.heads) == mark, "a refused CONNECT must not reach a site"
    assert socks5_get(proxy, 3, DUAL, sites.tcp_port) == (0, "4"), "a real name (ATYP 3) is still resolved by the resolver of the lab and served"
    assert [(r["command"], r["atyp"], r["target_kind"], r["target"], r["outcome"]) for r in env.records.of(proxy)] == [
        ("CONNECT", 3, "lit4", LOOP4, px.LITERAL_REFUSED), ("CONNECT", 3, "lit6", LOOP6, px.LITERAL_REFUSED), ("CONNECT", 3, "name", DUAL, px.OK)], env.records.of(proxy)


def test_a_names_only_socks5_proxy_carries_no_udp_and_refuses_it_with_reply_2_where_one_that_does_not_take_names_only_says_7_and_an_address_outside_the_lab_is_not_written(env):
    proxy = env.proxy(px.SOCKS5, udp=px.UDP_NONE, names_only=True)
    reply = socks5_request(proxy, 3, 1, LOOP4, 0)
    reply.sock.close()
    assert reply.rep == 2, "UDP ASSOCIATE is refused with reply 2 (connection not allowed by ruleset), the answer of a provider that takes names only on its endpoint without UDP: reply %s" % reply.rep
    plain = env.proxy(px.SOCKS5, udp=px.UDP_NONE)
    reply = socks5_request(plain, 3, 1, LOOP4, 0)
    reply.sock.close()
    assert reply.rep == 7, "a proxy with udp none that does not take names only still refuses UDP ASSOCIATE with reply 7: reply %s" % reply.rep
    refused = env.records.wait_for(proxy, "the refused association", command="UDP_ASSOCIATE", outcome=px.UDP_REFUSED)
    assert refused["udp"] == px.UDP_NONE, "the record is the one of every refused association: %s" % refused
    socks5_get(proxy, 1, OUTSIDE4, 443)
    assert OUTSIDE4 not in json.dumps(env.records.of(proxy)), "an address outside the lab must never be written in the record"
    assert [r["target"] for r in _literal_refusals(env, proxy)] == [None]


def test_a_names_only_http_proxy_refuses_a_connect_to_an_address_with_403_and_serves_a_connect_to_a_name(env, sites):
    proxy = env.proxy(px.HTTP, policy=px.V4, names_only=True)
    mark = len(sites.heads)
    assert http_connect(proxy, "%s:%d" % (LOOP4, sites.tcp_port)) == (403, None), "a CONNECT to an IPv4 literal must get 403"
    assert http_connect(proxy, "[%s]:%d" % (LOOP6, sites.tcp_port)) == (403, None), "a CONNECT to an IPv6 literal must get 403"
    assert len(sites.heads) == mark, "a refused CONNECT must not reach a site"
    assert http_connect(proxy, "%s:%d" % (DUAL, sites.tcp_port)) == (200, "4"), "a CONNECT to a name is resolved by the resolver of the lab and served"
    assert [(r["command"], r["form"], r["target_kind"], r["target"], r["status"] if r["outcome"] == px.LITERAL_REFUSED else None, r["outcome"]) for r in env.records.of(proxy)] == [
        ("CONNECT", "connect", "lit4", LOOP4, 403, px.LITERAL_REFUSED), ("CONNECT", "connect", "lit6", LOOP6, 403, px.LITERAL_REFUSED), ("CONNECT", "connect", "name", DUAL, None, px.OK)], env.records.of(proxy)


def test_a_names_only_http_proxy_serves_an_absolute_form_request_as_every_http_proxy_of_the_lab_does(env, sites):
    proxy = env.proxy(px.HTTP, names_only=True)
    status, body = http_absolute(proxy, url_of("lit4", sites))
    assert (status, body) == (200, "4") and not _literal_refusals(env, proxy), "only a CONNECT to an address is refused: %s" % env.records.of(proxy)


def test_without_names_only_an_address_is_served_by_every_kind_of_proxy_as_before(env, sites):
    assert socks5_get(env.proxy(px.SOCKS5), 1, LOOP4, sites.tcp_port) == (0, "4")
    plain = env.proxy(px.HTTP)
    assert http_connect(plain, "%s:%d" % (LOOP4, sites.tcp_port)) == (200, "4")
    assert not _literal_refusals(env, plain)


def test_names_only_is_an_option_of_http_and_socks5_proxies_only_and_is_read_from_a_configuration():
    for kind, extra in (("https", {"cert": "c", "key": "k"}), ("socks4", {})):
        with pytest.raises(ValueError, match="names_only"):
            px.ProxyConfig.from_dict({"name": "a", "type": kind, "host": LOOP4, "names_only": True, **extra})
    assert px.ProxyConfig.from_dict({"name": "a", "type": "socks5", "host": LOOP4, "names_only": True}).names_only is True
    assert px.ProxyConfig.from_dict({"name": "a", "type": "http", "host": LOOP4, "names_only": True}).names_only is True
    assert px.ProxyConfig.from_dict({"name": "a", "type": "socks5", "host": LOOP4}).names_only is False


# ---------------------------------------------------------------------------------------------------------------------------------------------- configuration, closing, command line

def test_a_config_with_a_mistake_is_refused_with_the_mistake_named(tmp_path):
    for raw, words in (({"name": "a", "type": "gopher", "host": LOOP4}, "gopher"), ({"name": "a", "type": "http", "host": LOOP4, "policy": "v5"}, "v5"),
                       ({"name": "a", "type": "https", "host": LOOP4}, "cert and key"), ({"name": "a", "type": "socks5", "host": LOOP4, "user": "u"}, "go together"),
                       ({"name": "a", "type": "http", "host": LOOP4, "colour": 1}, "colour")):
        with pytest.raises(ValueError, match=words):
            px.ProxyConfig.from_dict(raw)
    twin = tmp_path / "twin.json"
    twin.write_text(json.dumps([{"name": "a", "type": "http", "host": LOOP4}, {"name": "a", "type": "socks5", "host": LOOP4}]), encoding="utf-8")
    with pytest.raises(ValueError, match="same name"):
        px.load_configs(twin)


def test_stopping_a_proxy_closes_its_connections_relays_and_threads(env, sites):
    proxy = env.proxy(px.SOCKS5)
    control = associate(proxy, LOOP4)
    tunnel = socks5_request(proxy, 1, 1, LOOP4, sites.tcp_port)
    idle = socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)
    try:
        survivors = proxy.stop()
        assert survivors == [], "threads outlived stop(): %s" % survivors
        assert control.sock.recv(1) == b"" and tunnel.sock.recv(1) == b"", "stop() must close the control connection of the relay and the tunnel"
    finally:
        for sock in (control.sock, tunnel.sock, idle):
            sock.close()


def test_the_serve_command_prints_its_ports_and_closes_on_the_signal(tmp_path, sites):
    server, found = _serve_zone({DUAL: {"A": [LOOP4], "AAAA": [LOOP6]}})
    config, ports, log, errors = tmp_path / "config.json", tmp_path / "ports.json", tmp_path / "log.jsonl", tmp_path / "stderr.txt"
    config.write_text(json.dumps([{"name": "web", "type": "http", "host": LOOP4, "port": 0}, {"name": "tunnel", "type": "socks5", "host": LOOP6, "port": 0, "udp": "v4"}]), encoding="utf-8")
    argv = [sys.executable, str(Path(px.__file__)), "serve", "--config", str(config), "--dns", LOOP4, "--dns-port", str(found.port), "--log", str(log), "--ports-file", str(ports)]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    with open(errors, "w", encoding="utf-8") as stderr:
        process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=stderr, text=True, creationflags=flags)
    try:
        assert lab.wait_for_line(process, lab.READY_LINE, DEAD_MAN * 3), "the command did not print %s (exit %r): %s" % (lab.READY_LINE, process.poll(), errors.read_text(encoding="utf-8")[-800:])
        given = json.loads(ports.read_text(encoding="utf-8"))["ports"]
        assert sorted(given) == ["tunnel", "web"] and all(v["port"] > 0 for v in given.values()), "the ports line must name each proxy with its real port: %s" % given
        with socket.create_connection((LOOP4, given["web"]["port"]), timeout=DEAD_MAN) as sock:
            sock.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: x\r\n\r\n" % (DUAL, sites.tcp_port)).encode())
            assert status_of(read_head(sock)) == 200, "CONNECT through the command's http proxy by name"
            sock.sendall(GET)
            assert body_of(read_to_end(sock)) == "6", "the command's proxy must use the lab DNS and leave by IPv6"
        code, body = socks5_get(_Remote(given["tunnel"]["port"]), 3, DUAL, sites.tcp_port, via=LOOP6)
        assert (code, body) == (0, "6"), "the command's SOCKS5 proxy on IPv6: reply %s, body %r" % (code, body)
        process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGTERM)
        try:
            exit_code = process.wait(DEAD_MAN * 3)
        except subprocess.TimeoutExpired:
            pytest.fail("the command did not close on the signal in %.0f s: %s" % (DEAD_MAN * 3, errors.read_text(encoding="utf-8")[-800:]))
        assert exit_code == 0, "the command must close cleanly on the signal (exit 0), exit %r: %s" % (exit_code, errors.read_text(encoding="utf-8")[-800:])
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        server.stop()
    written = lab.read_jsonl(log)
    assert sorted({r["proxy"] for r in written}) == ["tunnel", "web"], "the log file must hold the records of both proxies: %s" % written


class _Remote:
    """Just the port of a proxy that runs in another process, for the client helpers."""

    def __init__(self, port: int) -> None:
        self.port = port


# ---------------------------------------------------------------------------------------------------------------------------------------------- a double with a state is new for each run

class FirstConnectRefused(px.Proxy):
    """A double with a state, as the classes of the catalogue have: the first CONNECT of the instance is answered with REP 5 (``reply_after``), the ones after it are served. ``reset_state`` gives back what a new
    instance has, so the first CONNECT of the next run is refused again."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._first_done = False

    def decide_connect(self, host: str, port: int, family: Optional[int], order: int) -> px.ConnectDecision:
        first, self._first_done = not self._first_done, True
        return px.reply_after(0x05) if first else px.SERVE_NOW

    def reset_state(self) -> None:
        self._first_done = False


class AlwaysRefuses(px.Proxy):
    """Every CONNECT is answered with REP 5 and recorded with its ``order``: what the record says of the count of the CONNECTs of the proxy."""

    def decide_connect(self, host: str, port: int, family: Optional[int], order: int) -> px.ConnectDecision:
        return px.reply_after(0x05)


class ServesAfterAWait(px.Proxy):
    """Every CONNECT is served after a wait of 1 ms: the class declares the wait, the test reads it from the record."""

    def decide_connect(self, host: str, port: int, family: Optional[int], order: int) -> px.ConnectDecision:
        return px.serve_after(1)


class Doubles:
    """Started proxies of any class on the fake resolver, one record for all; each is stopped after the test and must leave no thread."""

    def __init__(self) -> None:
        self.records = Records()
        self.proxies: List[px.Proxy] = []

    def make(self, klass: type, kind: str = px.SOCKS5) -> px.Proxy:
        proxy = klass(px.ProxyConfig(name="%s-%d" % (kind, len(self.proxies)), kind=kind, host=LOOP4, port=0), resolve, self.records)
        proxy.start()
        self.proxies.append(proxy)
        return proxy


@pytest.fixture
def doubles(sites):
    made = Doubles()
    yield made
    survivors: List[str] = []
    for proxy in made.proxies:
        survivors += proxy.stop()
    assert not survivors, "proxies left threads alive after stop: %s" % survivors


def connects_of(records: Records) -> List[Tuple[str, Optional[int]]]:
    """(outcome, order) of each CONNECT the proxies recorded, in the order they were recorded; the order is None where the record has none (a CONNECT that was served)."""
    return [(r["outcome"], r.get("order")) for r in records.all() if r["command"] == "CONNECT"]


class Served:
    """``px.serve`` as the command line runs it, in a thread of the test: its commands are the lines the test gives (what the standard input of the process is), its answers the lines it would print. Every wait is on a
    line or on the announcement; ``DEAD_MAN`` only turns a process that is stuck into a failure."""

    def __init__(self, klass: type, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(px, "proxy_type", lambda name: klass)
        self.records = Records()
        self.answers: "queue.Queue[str]" = queue.Queue()
        self.port = 0
        self.exit_code: Optional[int] = None
        self._lines: "queue.Queue[Optional[str]]" = queue.Queue()
        self._stopped = threading.Event()
        self._announced = threading.Event()
        config = px.ProxyConfig(name="double", kind=px.SOCKS5, host=LOOP4, port=0)
        self._thread = threading.Thread(target=self._run, args=([config],), name="served-proxies", daemon=True)

    def _announce(self, ports: Dict[str, Any]) -> None:
        self.port = ports["ports"]["double"]["port"]
        self._announced.set()

    def _commands(self):
        while True:
            line = self._lines.get()
            if line is None:
                return
            yield line

    def _run(self, configs: List[px.ProxyConfig]) -> None:
        self.exit_code = px.serve(configs, resolve, self.records, self._stopped, self._announce, (), self._commands(), self.answers.put)

    def start(self) -> None:
        self._thread.start()
        if not self._announced.wait(DEAD_MAN):
            pytest.fail("serve did not announce its proxies in %.0f s" % DEAD_MAN)

    def send(self, line: str) -> None:
        self._lines.put(line)

    def next_answer(self) -> str:
        try:
            return self.answers.get(timeout=DEAD_MAN)
        except queue.Empty:
            pytest.fail("the process printed no answer in %.0f s" % DEAD_MAN)

    def reset(self) -> str:
        self.send(lab.RESET_COMMAND)
        return self.next_answer()

    def end_input(self) -> None:
        self._lines.put(None)

    def stop(self) -> None:
        self._stopped.set()
        self.end_input()
        self._thread.join(DEAD_MAN * 3)


@pytest.fixture
def served(sites, monkeypatch):
    made: List[Served] = []

    def make(klass: type) -> Served:
        process = Served(klass, monkeypatch)
        process.start()
        made.append(process)
        return process

    yield make
    for process in made:
        process.stop()
        assert not process._thread.is_alive() and process.exit_code == 0, "serve did not close cleanly after the signal (exit %r)" % process.exit_code


def test_two_legs_in_a_row_on_the_same_instance_see_the_same_first_answer(sites, served):
    """The retail run and the run of ours are made on the same instance of a double: without a reset the first CONNECT of the second run would be served, and the two would not be given the same stimulus."""
    process = served(FirstConnectRefused)
    proxy = _Remote(process.port)
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (5, None), "leg 1: the first CONNECT of the instance gets the answer of the class"
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (0, "4"), "leg 1: the second is served"
    assert process.reset() == lab.RESET_LINE, "the lab's command is answered with its line"
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (5, None), "leg 2: the first CONNECT gets the same answer as the first of leg 1"
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (0, "4"), "leg 2: the second is served"
    assert connects_of(process.records) == [(px.SCRIPTED_REPLY, 1), (px.OK, None), (px.SCRIPTED_REPLY, 1), (px.OK, None)], "the record of the first CONNECT of each leg has order 1, as the record of a new instance has"


def test_begin_run_puts_the_count_of_the_connects_back_to_zero(doubles):
    proxy = doubles.make(AlwaysRefuses)

    def refused() -> int:
        reply = socks5_request(proxy, 1, 1, LOOP4, 9)
        reply.sock.close()
        return reply.rep

    assert [refused(), refused()] == [5, 5]
    proxy.begin_run()
    assert refused() == 5
    assert [order for _outcome, order in connects_of(doubles.records)] == [1, 2, 1], "the first CONNECT after begin_run is the first one again"


def test_the_reset_command_resets_every_proxy_and_is_answered_after_the_last_one():
    class Stub:
        def __init__(self) -> None:
            self.begun = 0

        def begin_run(self) -> None:
            self.begun += 1

    stubs = [Stub(), Stub(), Stub()]
    said: List[Tuple[str, List[int]]] = []
    px.read_commands(stubs, ["noise", lab.RESET_COMMAND, lab.RESET_LINE, "", lab.RESET_COMMAND + "\r"], lambda line: said.append((line, [stub.begun for stub in stubs])))
    assert said == [(lab.RESET_LINE, [1, 1, 1]), (lab.RESET_LINE, [2, 2, 2])], "each command is answered once, when every proxy has been reset; the other lines (the answer line too) are ignored"


def test_an_unknown_line_is_ignored_and_the_end_of_the_input_stops_nothing(sites, served):
    process = served(FirstConnectRefused)
    process.send("hello")
    process.send("")
    assert process.reset() == lab.RESET_LINE, "the first answer is the one of the reset: the other lines were not answered"
    process.end_input()
    assert process.answers.empty(), "nothing else was printed"
    assert socks5_get(_Remote(process.port), 1, LOOP4, sites.tcp_port) == (5, None), "the proxies serve after the end of the input"


def test_the_serve_command_reads_reset_on_its_standard_input_answers_it_and_goes_on_when_the_input_ends(tmp_path, sites):
    config, ports, log, errors = tmp_path / "config.json", tmp_path / "ports.json", tmp_path / "log.jsonl", tmp_path / "stderr.txt"
    config.write_text(json.dumps([{"name": "web", "type": "http", "host": LOOP4, "port": 0}]), encoding="utf-8")
    argv = [sys.executable, str(Path(px.__file__)), "serve", "--config", str(config), "--dns", LOOP4, "--dns-port", "9", "--log", str(log), "--ports-file", str(ports)]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    with open(errors, "w", encoding="utf-8") as stderr:
        process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr, text=True, creationflags=flags)
    try:
        lines = lab.LineReader(process)
        assert lines.wait(lab.READY_LINE, DEAD_MAN * 3), "the command did not print %s (exit %r): %s" % (lab.READY_LINE, process.poll(), errors.read_text(encoding="utf-8")[-800:])
        process.stdin.write("noise\n" + lab.RESET_COMMAND + "\n")
        process.stdin.flush()
        assert lines.wait(lab.RESET_LINE, DEAD_MAN * 3), "the command did not print %s after %s (exit %r): %s" % (lab.RESET_LINE, lab.RESET_COMMAND, process.poll(), errors.read_text(encoding="utf-8")[-800:])
        process.stdin.close()
        port = json.loads(ports.read_text(encoding="utf-8"))["ports"]["web"]["port"]
        assert http_connect(_Remote(port), "%s:%d" % (LOOP4, sites.tcp_port)) == (200, "4"), "the proxy serves after the end of its standard input"
        process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGTERM)
        try:
            exit_code = process.wait(DEAD_MAN * 3)
        except subprocess.TimeoutExpired:
            pytest.fail("the command did not close on the signal in %.0f s: %s" % (DEAD_MAN * 3, errors.read_text(encoding="utf-8")[-800:]))
        assert exit_code == 0, "the command must close cleanly on the signal (exit 0), exit %r: %s" % (exit_code, errors.read_text(encoding="utf-8")[-800:])
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


@pytest.mark.parametrize("kind", [px.SOCKS5, px.HTTP])
def test_a_connect_served_after_a_wait_records_the_wait_and_one_served_at_once_does_not(doubles, sites, kind):
    late, plain = doubles.make(ServesAfterAWait, kind), doubles.make(px.Proxy, kind)
    target = "%s:%d" % (LOOP4, sites.tcp_port)
    for proxy in (late, plain):
        got = http_connect(proxy, target) if kind == px.HTTP else socks5_get(proxy, 1, LOOP4, sites.tcp_port)
        assert got == (200 if kind == px.HTTP else 0, "4"), "the CONNECT is served through the double"
    served_late, served_plain = doubles.records.of(late), doubles.records.of(plain)
    assert [(r["outcome"], r.get("delay_ms")) for r in served_late if r["command"] == "CONNECT"] == [(px.OK, 1)], "the CONNECT the class served after a wait says how long it waited"
    assert [r for r in served_plain if r["command"] == "CONNECT" and "delay_ms" in r] == [], "the record of a CONNECT served at once has no delay_ms"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the lab asks a process of proxies to reset

#: A stand-in for the process of the proxies: READY, then ``RESET`` for each line ``reset``; with ``quiet`` it reads and says nothing.
RESETTER = "import sys\nprint('READY', flush=True)\nfor line in sys.stdin:\n    if line.strip() == 'reset' and not %s:\n        print('RESET', flush=True)\n"


def test_a_server_started_to_reset_answers_each_command_and_is_closed_without_being_asked_to_flush(tmp_path):
    server = lab.ServerProcess("resetter", [sys.executable, "-c", RESETTER % "False"], tmp_path, resettable=True)
    server.start(DEAD_MAN)
    try:
        server.reset(DEAD_MAN)
        server.reset(DEAD_MAN)
        with pytest.raises(lab.LabError, match="was not started to flush its log"):
            server.flush(DEAD_MAN)
    finally:
        server.stop()      # it is not asked to flush: this process does not know the command, and the wait for FLUSHED would be the whole of FLUSH_DEADLINE
    assert server.process is None


def test_a_reset_that_is_not_answered_is_a_lab_error_that_names_the_server_and_the_line(tmp_path):
    server = lab.ServerProcess("quiet-proxies", [sys.executable, "-c", RESETTER % "True"], tmp_path, resettable=True)
    server.start(DEAD_MAN)
    try:
        with pytest.raises(lab.LabError) as raised:
            server.reset(1.0)      # the guard of a server that is stuck, here made short on purpose
    finally:
        server.stop()
    assert "the quiet-proxies server did not print %s after %s" % (lab.RESET_LINE, lab.RESET_COMMAND) in str(raised.value), str(raised.value)


def test_a_server_that_was_not_started_to_reset_refuses_the_command(tmp_path):
    server = lab.ServerProcess("echo", [sys.executable, "-c", "print('READY', flush=True)"], tmp_path)
    with pytest.raises(lab.LabError, match="was not started to reset its proxies"):
        server.reset(1.0)


# ---------------------------------------------------------------------------------------------------------------------------------------------- one proxy at several addresses

LOOP4_B, LOOP4_C = lab.v4(127, 0, 0, 2), lab.v4(127, 0, 0, 3)


def test_a_proxy_listens_at_every_address_of_also_listen_at_the_one_port_and_serves_and_records_the_same_at_each(env, sites):
    """The host name of a gateway that has several addresses: each reaches the same proxy, at the port it announced."""
    proxy = env.proxy(px.SOCKS5, policy=px.V4, also_listen=(LOOP4_B, LOOP4_C))
    assert proxy.port > 0
    for via in (LOOP4, LOOP4_B, LOOP4_C):
        assert socks5_get(proxy, 3, V4ONLY, sites.tcp_port, via=via) == (0, "4"), "the CONNECT that arrived at %s was served" % via
    connects = [r for r in env.records.of(proxy) if r["command"] == "CONNECT"]
    assert [r["outcome"] for r in connects] == [px.OK] * 3 and {r["target"] for r in connects} == {V4ONLY} and {r["port"] for r in connects} == {sites.tcp_port}


PORT_PROBE_ATTEMPTS = 20


def _a_port_free_at_the_first_address_and_held_at_the_second() -> Tuple[socket.socket, socket.socket, int]:
    """Return (probe, holder, port): the port is held at LOOP4_B by the listening holder and kept free at LOOP4 by the probe.

    The port must be free at the first address and taken at the second one when the proxy starts, or the first bind fails
    for another reason than the one the test is about. The system picks the port at LOOP4 and the probe holds it there;
    if another socket already has that port at LOOP4_B (the bind there fails with EADDRINUSE) the probe is closed and a
    new one is tried, a counted number of times. Any other error, and a failure to bind the probe, is raised at once.
    The caller closes the probe right before it starts the proxy, and the holder when it is done. A minimal window remains between that close and the bind of the proxy: a port given by the system can in principle be taken
    by another process in it, and the test then fails with the bind error and not silently.
    """
    last: Optional[OSError] = None
    for _attempt in range(PORT_PROBE_ATTEMPTS):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind((LOOP4, 0))
        except OSError:
            probe.close()
            holder.close()
            raise
        port = probe.getsockname()[1]
        try:
            holder.bind((LOOP4_B, port))
            holder.listen(LISTEN_QUEUE)
        except OSError as error:
            probe.close()
            holder.close()
            if error.errno != errno.EADDRINUSE:
                raise
            last = error
            continue
        return probe, holder, port
    pytest.fail("no port was free at %s and free to take at %s in %d tries, the last error was [%s] %s" % (LOOP4, LOOP4_B, PORT_PROBE_ATTEMPTS, last.errno if last else None, last))


def test_a_port_taken_at_another_address_binds_the_whole_set_again_and_a_port_that_was_given_is_never_chosen_again(monkeypatch):
    real = px.Proxy._bind_one
    calls: List[Tuple[str, int]] = []

    def taken_once(host: str, port: int) -> socket.socket:
        calls.append((host, port))
        if len(calls) == 2:
            raise OSError(98, "the port the first socket got is taken at the second address")
        if len(calls) == 3:
            return real(host, second_pick)      # the pick of the system, a port known to be free at both addresses: the call is recorded with the port 0 it asked for
        return real(host, port)

    # The port the second pick gets is chosen here, free at both addresses (a pick of the system can be a port another socket holds at the second one, and the bind of the whole set would then be repeated a third time).
    probe_pick, holder_pick, second_pick = _a_port_free_at_the_first_address_and_held_at_the_second()
    probe_pick.close()
    holder_pick.close()
    monkeypatch.setattr(px.Proxy, "_bind_one", staticmethod(taken_once))
    proxy = px.Proxy(px.ProxyConfig(name="n", kind=px.SOCKS5, host=LOOP4, port=0, also_listen=(LOOP4_B,)), resolve, None)
    proxy.start()
    try:
        assert [host for host, _port in calls] == [LOOP4, LOOP4_B, LOOP4, LOOP4_B], "the whole set was bound again, from the first address"
        assert calls[0][1] == calls[2][1] == 0 and calls[1][1] > 0 and calls[3][1] == proxy.port, "the system picked again, and the second address got the port of the new pick"
        socket.create_connection((LOOP4_B, proxy.port), timeout=DEAD_MAN).close()
    finally:
        assert proxy.stop() == []
    probe, holder, taken = _a_port_free_at_the_first_address_and_held_at_the_second()
    try:
        calls.clear()
        monkeypatch.setattr(px.Proxy, "_bind_one", staticmethod(lambda host, port: (calls.append((host, port)), real(host, port))[1]))
        probe.close()
        with pytest.raises(OSError):
            px.Proxy(px.ProxyConfig(name="n", kind=px.SOCKS5, host=LOOP4, port=taken, also_listen=(LOOP4_B,)), resolve, None).start()
        assert calls == [(LOOP4, taken), (LOOP4_B, taken)], "a port the configuration gave is bound once and its failure is the error"
        real(LOOP4, taken).close()      # the socket the first bind made is closed: the port is free at the first address again
    finally:
        probe.close()
        holder.close()


def test_the_addresses_a_proxy_also_listens_at_are_ip_literals_that_are_not_its_host_and_come_once():
    base = {"name": "n", "type": "socks5", "host": LOOP4}
    assert px.ProxyConfig.from_dict(base).also_listen == () and px.ProxyConfig.from_dict(dict(base, also_listen=None)).also_listen == ()
    assert px.ProxyConfig.from_dict(dict(base, also_listen=[LOOP4_B, LOOP6])).also_listen == (LOOP4_B, LOOP6)
    for bad in ([LOOP4], [LOOP4_B, LOOP4_B], ["not-an-address.test"], "127.0.0.2", [2]):
        with pytest.raises(ValueError, match="also_listen"):
            px.ProxyConfig.from_dict(dict(base, also_listen=bad))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the order of arrival (seq), the mark, and a wait whose client went away

#: A wait that nothing but an event ends (the client going away, the proxy closing): 10 minutes is the size of a wait no test lets run its course, never a pace.
LONG_WAIT_MS = 600000


def socks5_open(proxy: px.Proxy, atyp: int, host: str, port: int) -> socket.socket:
    """A SOCKS5 CONNECT written and not answered: the socket, with the request sent, for a client that goes away before the proxy answers."""
    sock = connect_to_proxy(proxy.port)
    sock.sendall(b"\x05\x01\x00")
    assert recv_exact(sock, 2) == b"\x05\x00", "the greeting was not answered with no authentication"
    sock.sendall(bytes((5, 1, 0, atyp)) + address_bytes(atyp, host) + struct.pack(">H", port))
    return sock


def http_connect_open(proxy: px.Proxy, target: str) -> socket.socket:
    """An HTTP CONNECT written and not answered."""
    sock = connect_to_proxy(proxy.port)
    sock.sendall(("CONNECT %s HTTP/1.1\r\nHost: %s\r\n\r\n" % (target, target)).encode())
    return sock


class WaitsAtFirst(px.Proxy):
    """A double whose first CONNECT waits (``action`` ``serve`` or ``reply``, ``LONG_WAIT_MS``) and says, with ``first_arrived``, that it reached the decision: the wait is for the client or for the closing, and the others are served at once."""

    action = px.SERVE

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.first_arrived = threading.Event()

    def decide_connect(self, host: str, port: int, family: Optional[int], order: int) -> px.ConnectDecision:
        if order != 1:
            return px.SERVE_NOW
        self.first_arrived.set()
        return px.serve_after(LONG_WAIT_MS) if self.action == px.SERVE else px.reply_after(502 if self.config.kind == px.HTTP else 0x05, LONG_WAIT_MS)


class RepliesAtFirst(WaitsAtFirst):
    action = px.REPLY


def test_seq_is_the_order_of_arrival_even_when_the_records_are_written_in_another_order(doubles, sites):
    """The first CONNECT waits and its client closes after the second was served: its record is written last and says it arrived first."""
    proxy = doubles.make(WaitsAtFirst)
    first = socks5_open(proxy, 1, LOOP4, sites.tcp_port)
    try:
        assert proxy.first_arrived.wait(DEAD_MAN), "the first CONNECT did not reach the decision in %.0f s" % DEAD_MAN
        assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (0, "4"), "the second CONNECT is served at once"
    finally:
        first.close()
    doubles.records.wait_for(proxy, "the CONNECT whose client went away", outcome=px.CLIENT_GONE)
    connects = [r for r in doubles.records.of(proxy) if r["command"] == "CONNECT"]
    assert [(r["outcome"], r["seq"]) for r in connects] == [(px.OK, 2), (px.CLIENT_GONE, 1)], "written in this order, with the number of their arrival: %s" % connects
    assert [r["seq"] for r in sorted(connects, key=lambda r: r["seq"])] == [1, 2] and [r["outcome"] for r in sorted(connects, key=lambda r: r["seq"])] == [px.CLIENT_GONE, px.OK]


def test_a_mark_separates_the_requests_before_it_from_the_ones_after_it(doubles, sites):
    proxy = doubles.make(px.Proxy)
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (0, "4")
    proxy.mark()
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (0, "4")
    written = [(r["command"], r["seq"]) for r in doubles.records.of(proxy)]
    assert written == [("CONNECT", 1), (px.MARK, 1), ("CONNECT", 2)], "the mark says how many requests had arrived when it was written: %s" % written
    mark = doubles.records.of(proxy)[1]
    assert (mark["proxy"], mark["outcome"]) == (proxy.config.name, px.MARKED), "the mark has the fields every record has: %s" % mark


@pytest.mark.parametrize("action", [px.SERVE, px.REPLY])
@pytest.mark.parametrize("kind", [px.SOCKS5, px.HTTP])
def test_a_connect_that_waits_and_whose_client_goes_away_is_recorded_client_gone_and_never_dialled_or_answered(doubles, sites, kind, action):
    proxy = doubles.make(WaitsAtFirst if action == px.SERVE else RepliesAtFirst, kind)
    ends, heads = len(sites.ends()), len(sites.heads)
    client = socks5_open(proxy, 1, LOOP4, sites.tcp_port) if kind == px.SOCKS5 else http_connect_open(proxy, "%s:%d" % (LOOP4, sites.tcp_port))
    try:
        assert proxy.first_arrived.wait(DEAD_MAN), "the CONNECT did not reach the decision in %.0f s" % DEAD_MAN
    finally:
        client.close()
    record = doubles.records.wait_for(proxy, "the CONNECT whose client went away", outcome=px.CLIENT_GONE)
    assert (record["command"], record["seq"], record["order"]) == ("CONNECT", 1, 1), record
    assert [r["outcome"] for r in doubles.records.of(proxy)] == [px.CLIENT_GONE], "nothing else was recorded: no dial, no answer"
    assert proxy.upstream_peers() == set() and len(sites.ends()) == ends and len(sites.heads) == heads, "the site was given no connection"


def test_a_connect_that_waits_ends_when_the_proxy_stops_without_waiting_for_its_time(doubles, sites):
    proxy = doubles.make(WaitsAtFirst)
    client = socks5_open(proxy, 1, LOOP4, sites.tcp_port)
    try:
        assert proxy.first_arrived.wait(DEAD_MAN), "the CONNECT did not reach the decision in %.0f s" % DEAD_MAN
        doubles.proxies.remove(proxy)      # stopped here, not by the fixture
        assert proxy.stop() == [], "the thread of the waiting CONNECT ended with the proxy, long before its %d ms" % LONG_WAIT_MS
    finally:
        client.close()
    assert doubles.records.of(proxy) == [], "a proxy that closes neither dials, nor answers, nor records the CONNECT that waited"


def test_begin_run_puts_seq_back_to_zero(doubles, sites):
    proxy = doubles.make(px.Proxy)
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (0, "4")
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (0, "4")
    proxy.begin_run()
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (0, "4")
    proxy.mark()
    assert [r["seq"] for r in doubles.records.of(proxy)] == [1, 2, 1, 1], "the first request after begin_run is the first again, and the mark counts from it"


def test_every_kind_of_request_to_a_proxy_carries_its_seq(env, sites):
    web, tunnel = env.proxy(px.HTTP), env.proxy(px.SOCKS5)
    assert http_connect(web, "%s:%d" % (LOOP4, sites.tcp_port)) == (200, "4")
    assert http_absolute(web, url_of("lit4", sites)) == (200, "4")
    assert socks5_get(tunnel, 1, LOOP4, sites.tcp_port) == (0, "4")
    control = associate(tunnel, LOOP4)
    control.sock.close()
    env.records.wait_for(tunnel, "the end of the association", command="UDP_ASSOCIATE", outcome=px.CLOSED)
    assert [(r["command"], r["seq"]) for r in env.records.of(web)] == [("CONNECT", 1), ("GET", 2)], "an HTTP CONNECT and a request of the absolute form"
    assert [(r["command"], r["outcome"], r["seq"]) for r in env.records.of(tunnel)] == [("CONNECT", px.OK, 1), ("UDP_ASSOCIATE", px.OK, 2), ("UDP_ASSOCIATE", px.CLOSED, 2)], "a SOCKS5 CONNECT and a UDP ASSOCIATE (opened and closed: the one request)"


def test_the_mark_command_makes_every_proxy_write_its_mark_and_is_answered_after_the_last_one():
    class Stub:
        def __init__(self) -> None:
            self.marked = 0
            self.begun = 0

        def mark(self) -> None:
            self.marked += 1

        def begin_run(self) -> None:
            self.begun += 1

    stubs = [Stub(), Stub()]
    said: List[Tuple[str, List[int], List[int]]] = []
    px.read_commands(stubs, [lab.MARK_COMMAND, "noise", lab.MARK_LINE, lab.RESET_COMMAND, lab.MARK_COMMAND + "\r"], lambda line: said.append((line, [s.marked for s in stubs], [s.begun for s in stubs])))
    assert said == [(lab.MARK_LINE, [1, 1], [0, 0]), (lab.RESET_LINE, [1, 1], [1, 1]), (lab.MARK_LINE, [2, 2], [1, 1])], "each command is answered once, after every proxy did it; the answer line itself is ignored"


#: A stand-in for the process of the proxies: READY, then ``MARK`` for each line ``mark``.
MARKER = "import sys\nprint('READY', flush=True)\nfor line in sys.stdin:\n    if line.strip() == 'mark':\n        print('MARK', flush=True)\n"


def test_a_server_started_to_reset_answers_the_mark_command(tmp_path):
    server = lab.ServerProcess("marker", [sys.executable, "-c", MARKER], tmp_path, resettable=True)
    server.start(DEAD_MAN)
    try:
        server.mark(DEAD_MAN)
        server.mark(DEAD_MAN)
    finally:
        server.stop()


def test_a_server_that_was_not_started_to_reset_refuses_the_mark_command(tmp_path):
    server = lab.ServerProcess("echo", [sys.executable, "-c", "print('READY', flush=True)"], tmp_path)
    with pytest.raises(lab.LabError, match="was not started to mark its proxies"):
        server.mark(1.0)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the exit of a host whose addresses are all local

#: Two more addresses of the IPv4 loopback (all of 127/8 is the host's own, on Linux and on Windows): the exits the proxies are declared to have, other than the 127.0.0.1 the system would choose towards a site on 127.0.0.1.
EXIT_A, EXIT_B = lab.v4(127, 0, 0, 2), lab.v4(127, 0, 0, 3)


def _peers(proxy: px.Proxy) -> set:
    """The addresses the sockets of ``proxy`` towards the sites were bound to on their own side: what a site sees as the address of the peer."""
    return {address for address, _port in proxy.upstream_peers()}


@pytest.mark.parametrize("kind", [px.SOCKS5, px.HTTP])
def test_a_proxy_with_declared_exits_leaves_from_the_exit_of_the_family_it_dials_and_one_without_leaves_from_the_address_the_system_chooses(env, sites, kind):
    declared, plain = env.proxy(kind, declared_exits={4: EXIT_A}), env.proxy(kind)
    for proxy in (declared, plain):
        got = http_connect(proxy, "%s:%d" % (LOOP4, sites.tcp_port)) if kind == px.HTTP else socks5_get(proxy, 1, LOOP4, sites.tcp_port)
        assert got == (200 if kind == px.HTTP else 0, "4"), "the CONNECT is served through the proxy"
    assert _peers(declared) == {EXIT_A}, "the socket towards the site must be bound to the declared exit of IPv4: %s" % _peers(declared)
    assert _peers(plain) == {LOOP4}, "without declared exits the system chooses (Linux): %s" % _peers(plain)


def test_a_proxy_dialling_a_family_it_declares_no_exit_for_leaves_from_the_address_the_system_chooses(env, sites):
    proxy = env.proxy(px.SOCKS5, declared_exits={4: EXIT_A})
    assert socks5_get(proxy, 4, LOOP6, sites.tcp_port) == (0, "6")
    assert _peers(proxy) == {LOOP6}, "no exit is declared for IPv6: the system chooses, the lab does not invent one: %s" % _peers(proxy)


class _KeepsItsOwnExit(px.Proxy):
    """A class of the catalogue that overrides ``exit_source`` (the exit that rotates, the exit that is fixed): its own wins over the declared exit of the host."""

    def exit_source(self, family: int, address: str, port: int) -> Optional[str]:
        return EXIT_B


def test_a_class_that_overrides_exit_source_keeps_its_own_exit_whatever_the_host_declares(env, sites):
    proxy = env.proxy(px.SOCKS5, declared_exits={4: EXIT_A}, proxy_type=_KeepsItsOwnExit)
    assert socks5_get(proxy, 1, LOOP4, sites.tcp_port) == (0, "4")
    assert _peers(proxy) == {EXIT_B}, "the class chooses its exit, the declared one is only the default: %s" % _peers(proxy)


def test_the_udp_relay_of_a_proxy_with_declared_exits_sends_from_the_exit_of_the_family(env, sites):
    proxy = env.proxy(px.SOCKS5, udp=px.UDP_BOTH, declared_exits={4: EXIT_A})
    plain = env.proxy(px.SOCKS5, udp=px.UDP_BOTH)
    seen = []
    for each in (proxy, plain):
        control = associate(each, LOOP4)
        client = udp_client(LOOP4)
        try:
            client.sendto(udp_request(1, LOOP4, sites.udp_port), (control.host, control.port))
            assert udp_answer(client.recvfrom(65535)[0])[2] == b"4", "the datagram reached the IPv4 site and came back"
        finally:
            client.close()
            control.sock.close()
        seen.append(sites.udp_sources[-1])
    assert seen == [EXIT_A, LOOP4], "the site must read the declared exit as the source of the relay (and 127.0.0.1 where nothing is declared): %s" % seen


def test_the_serve_command_takes_the_declared_exits_of_the_host(tmp_path, sites):
    server, found = _serve_zone({DUAL: {"A": [LOOP4], "AAAA": [LOOP6]}})
    config, ports, log, errors = tmp_path / "config.json", tmp_path / "ports.json", tmp_path / "log.jsonl", tmp_path / "stderr.txt"
    config.write_text(json.dumps([{"name": "web", "type": "http", "host": LOOP4, "port": 0}]), encoding="utf-8")
    argv = [sys.executable, str(Path(px.__file__)), "serve", "--config", str(config), "--dns", LOOP4, "--dns-port", str(found.port), "--log", str(log), "--ports-file", str(ports), "--declared-exits", EXIT_A]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    with open(errors, "w", encoding="utf-8") as stderr:
        process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=stderr, text=True, creationflags=flags)
    try:
        assert lab.wait_for_line(process, lab.READY_LINE, DEAD_MAN * 3), "the command did not print %s (exit %r): %s" % (lab.READY_LINE, process.poll(), errors.read_text(encoding="utf-8")[-800:])
        known = set(sites.threads())
        port = json.loads(ports.read_text(encoding="utf-8"))["ports"]["web"]["port"]
        assert http_connect(_Remote(port), "%s:%d" % (LOOP4, sites.tcp_port)) == (200, "4")
        for thread in [t for t in sites.threads() if t not in known]:
            thread.join(DEAD_MAN)
        peers = [end.peer[0] for end in sites.ends() if end.thread not in known]
        assert peers == [EXIT_A], "the site must see the exit the command was given as the peer of the connection: %s" % peers
        process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGTERM)
        assert process.wait(DEAD_MAN * 3) == 0, "the command must close cleanly on the signal: %s" % errors.read_text(encoding="utf-8")[-800:]
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        server.stop()
