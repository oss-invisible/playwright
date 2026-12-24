"""Three local SOCKS5 gateways on 127.0.0.1, for tests that need a real wire.

Reusable: nothing here knows about the core. A test (or the wrapper's system
test) starts one with ``with coherent() as gw:`` and points the product at
``gw.server`` (``socks5://127.0.0.1:<port>``), with ``gw.credentials`` when the
gateway asks for a user and password.

The gateways are the things a real one can be:

* :func:`coherent` - TCP CONNECT works, UDP ASSOCIATE is granted, and the relay
  carries a STUN binding request to a fake STUN server that answers with the
  SAME address the TCP side reports as the exit. This is the gateway whose UDP
  can be trusted.
* :func:`tcp_only` - TCP CONNECT works, UDP ASSOCIATE is refused with reply code
  7 ("command not supported"), the way a residential gateway does.
* :func:`mismatched` - UDP ASSOCIATE is granted and STUN answers, but with an
  address DIFFERENT from the TCP exit: the disagreement a detector looks for.
* :func:`silent_udp` - UDP ASSOCIATE is granted and the relay carries datagrams, but
  no STUN server ever answers (a router that drops UDP behind a working handshake): the core's
  measurement ends in ``unmeasured``.

THE CORE MEASURES THE UDP EXIT of a SOCKS5 proxy before it declares it to the browser (``invisible_core._udp_exit``: a STUN
Binding through the proxy's ASSOCIATE, compared with the TCP exit). A test that wants the relay to be used hands the core
this gateway's measurement server, ``udp_stun_servers=gw.measure_servers`` (``MEASURE_NUMBER``: the fake STUN server by a
documentation NUMBER of its own, so the datagrams of the measurement are told apart from those of the page, which asks
``STUN_NUMBER``). The measurement is a UDP ASSOCIATE of its own: :attr:`Gateway.associates` and :attr:`Gateway.datagrams` count it.

Everything is on loopback, so the "exit address" is made observable and
controllable instead of real: the TCP exit is what the gateway declares
(``declare_exit``) and the echo of the lab (``tests/_lab_echo.py``) answers when the product asks "what is my address"
THROUGH the gateway: the gateway carries the CONNECT to the echo, after its own rules, from a source address of its own (``127.0.0.N``), and the echo reads the exit
of that source in the table of the NAT of the lab (the plain-HTTP endpoint ``api.ipify.org:80`` is still answered by the gateway itself for the tests that ask it),
and the UDP exit is what the fake STUN server puts in its XOR-MAPPED-ADDRESS.
Both are chosen by the test (``tcp_exit`` and ``udp_exit`` arguments).

HERMETIC: a gateway of this module carries a CONNECT or a datagram only to the LAB (:func:`is_lab_destination`: loopback, the
documentation ranges of RFC 5737 and RFC 3849 the tests use as lab exits and servers, the addresses of this host's own interfaces, where a server
of a test may stand, and the name ``localhost``). These tests run in the gate of the candidate, where no test may depend on a real service, and the
browser behind a gateway makes background requests of its own (a name of the vendor, a captive-portal check, a telemetry endpoint): such a
destination is REFUSED, never forwarded (a CONNECT is answered with reply 2, "not allowed"; a datagram is dropped), and RECORDED
(:class:`LabGuard`: the time since the gateway started, the SOCKS5 address type, the destination as it was received - the NAME for type 3 -, the
port, the protocol, ``tcp`` or ``udp``, and the REASON: which rule refused it, the lab's or the narrower one of a subclass). The interfaces of this
host are read ONCE, when the guard is made (``psutil.net_if_addrs``, written once in the record with how they were read), and every decision of that
guard is taken against that reading: a browser that retries a refused destination hundreds of times costs a list append each, not a reading of the
host; a reading that fails RAISES (``_witness.HostInterfacesUnreadable``), it is never an empty list. The record is always written, when the gateway is closed, under
``$RUNNER_TEMP/invpw-evidence/<gateway>/<pid>-<ms>/refused-destinations.json`` (the folder the e2e jobs upload; off a runner nothing is
written), so that a reader sees what the browser asked for besides what the test drives. There is no option that reopens it. A subclass can only
narrow it (:meth:`Gateway._admits`); the destinations it serves itself (the fake STUN server, the page of ``WEB_NAME``, the exit questions) are
answered before it, and a name mapped to a local server by :meth:`Gateway._target` is judged by the server it maps to. What a test sees of the
road is :attr:`Gateway.connects`, :attr:`Gateway.datagrams` (every datagram the relay read, carried or dropped) and
:attr:`Gateway.guard`. :class:`Socks5TcpOnly` and the SOCKS5 server of ``test_proxy_socks_auth_e2e.py`` are hermetic the same way (same rule,
same record).

This is the ONE SOCKS5 gateway of the test suite. A road that needs more than the three above (a TURN server, a resolver,
a page, by NAME: ``tests/_turn_chain.py``) subclasses :class:`Gateway` and overrides the small hooks (:meth:`Gateway._route`,
:meth:`Gateway._target`, :attr:`Gateway.whoami_names`) instead of re-implementing the greeting, the authentication, the
ASSOCIATE, the relay or the round trip.
"""
from __future__ import annotations

import ipaddress
import json
import os
import pathlib
import select
import socket
import struct
import threading
import time
import weakref
from typing import Callable, Dict, List, Optional, Set, Tuple

from _lab_echo import NoRoute, connect, route
from _servers import LISTEN_QUEUE, taken_or_reset
from _udp_sockets import ignore_port_unreachable

#: The name the product's STUN probe sends through the relay. The relay maps it
#: to the fake STUN server; every other destination is the lab's to carry or is refused (``LabGuard``).
STUN_NAME = "stun.l.google.com"
STUN_PORT = 19302
#: The same STUN server by NUMBER. A page cannot resolve a name behind the session (the engine forbids local
#: resolution), so the wrapper's system test hands the page this address; like the name it is a documentation
#: address (RFC 5737, TEST-NET-2), unroutable: the only road to it is the relay, which maps it to the fake STUN
#: server. (A copy of invisible_core's tests/_socks_servers.py with this one addition.)
STUN_NUMBER = "198.51.100.5"
#: The same fake STUN server by ANOTHER number: where the core's own measurement of the UDP exit asks (``udp_stun_servers``),
#: so that what the measurement sent through the relay is never mistaken for what the page sent. Documentation address too.
MEASURE_NUMBER = "198.51.100.6"
#: The fake STUN server of a gateway with an IPv6 exit, by an IPv6 literal (3fff::/20, ``_ipv6_documentation``: the range the engine accepts as the network of
#: a home): the only road to it is the relay, which maps it. Where the core measures the IPv6 side of the exit and where the engine observes the IPv6 address of it.
V6_STUN_NUMBER = "3fff:0:2::1"
#: A page the gateway serves itself, for a test that loads one through the proxy (a name nothing else resolves).
WEB_NAME = "page.test"
#: The same page by an address (RFC 5737 TEST-NET-3): since the browser resolves names itself and connects by address, a
#: test that loads the gateway's page through a SOCKS gateway names it by this one.
WEB_ADDRESS = "203.0.113.80"
#: The echo endpoints the product asks for its TCP exit.
WHOAMI4 = ("api.ipify.org", 80)
WHOAMI6 = ("api6.ipify.org", 80)

_MAGIC = b"\x21\x12\xa4\x42"


# ----------------------------------------------------------------------------------------------------------------
#  The exit of a proxy that relays CONNECTs. The question "where do I leave from" is HTTPS (the echoes of the core, by name and by address, and the twin
#  of each on port 80), and no gateway of the tests can answer a TLS request as the service. A gateway of this module is hermetic (a CONNECT outside the lab
#  is refused, see ``LabGuard``), so the question could not reach the internet through it. So such a proxy DECLARES its exit (``declare_exit``: a row of the
#  NAT of the lab, with a source address of its own), and the CONNECT of the question is judged by the rules the proxy applies to any destination and then carried
#  to the ONE echo of the lab (``tests/_lab_echo.py``) from that source, which tells the echo whose exit to answer. A proxy that declared nothing has no row and
#  no route to the echo: it refuses the question itself (``asks_the_world``), which records it and makes the test fail (``nobody_asked_the_world``), so that a
#  proxy that forgot to declare is a red with its name and not a flaky green.
# ----------------------------------------------------------------------------------------------------------------
#: The NAMES of the services of the core that tell a caller its address (``invisible_core._geo._NAME_ECHOES``), written here:
#: ``tests/test_a_launch_asks_nobody_on_the_internet_where_it_leaves_from.py`` checks that :func:`exit_services` covers every host the core asks.
EXIT_SERVICE_NAMES = ("api64.ipify.org", "api.ipify.org", "api6.ipify.org", "icanhazip.com", "ipv4.icanhazip.com", "ipv6.icanhazip.com",
                      "checkip.amazonaws.com", "ifconfig.me")


def exit_services() -> Tuple[str, ...]:
    """The hosts of the services of the core that tell a caller its address: :data:`EXIT_SERVICE_NAMES` and the addresses of the echoes the core asks BY
    ADDRESS (``invisible_core._geo._LITERAL_ECHOES``), read from the core when a host is compared, so the tests keep no copy of an address of a service and
    this module imports nothing of the core when it is loaded (the e2e of the post-publication files run where the runner has no invisible package)."""
    from urllib.parse import urlsplit

    from _lab_egress import echo_tables

    return EXIT_SERVICE_NAMES + tuple(urlsplit(url).hostname for urls in echo_tables()[1].values() for url in urls)

#: ``host:port`` of a proxy of the tests that relays CONNECTs -> the exit it declares. Filled by the proxies themselves.
_DECLARED_EXITS: Dict[str, str] = {}
#: The IPv6 exit of such a proxy, for the one that has both families (``declare_exit(server, exit_ip, exit_ip6)``): the echoes of IPv6 and the address a
#: site sees answer it, as the exit of a dual-stack network does.
_DECLARED_EXITS6: Dict[str, str] = {}
#: ``host:port`` of such a proxy -> the source address of the NAT of the lab it connects to the echo from (``tests/_lab_echo.py``).
_ECHO_SOURCES: Dict[str, str] = {}
#: The questions of the exit that reached a forwarding proxy and were refused there: one sentence each, until a test reads them.
_WORLD_QUESTIONS: List[str] = []


def _endpoint(server: str) -> str:
    """``host:port`` of a proxy given as ``scheme://host:port`` (or as ``host:port``)."""
    return server.split("://", 1)[-1].rsplit("@", 1)[-1].rstrip("/")


def declare_exit(server: str, exit_ip: str, exit_ip6: Optional[str] = None) -> None:
    """The proxy at ``server`` relays CONNECTs and says its exit is ``exit_ip`` (and ``exit_ip6`` over IPv6, when it has that family too).

    The exit is a row of the NAT of the lab (``tests/_lab_echo.py``): the proxy is given a source address of its own (``127.0.0.N``, :func:`echo_source_of`), and the echo
    the question of the exit goes to answers a connection that came from that address with this exit. The proxy carries the question there when it is asked
    (:meth:`Gateway._connect`, :class:`Socks5TcpOnly`, ``_http_proxy.HttpProxy``); nothing answers it for the proxy."""
    from _lab_echo import allocate, declare

    key = _endpoint(server)
    _DECLARED_EXITS[key] = exit_ip
    if exit_ip6 is not None:
        _DECLARED_EXITS6[key] = exit_ip6
    else:
        _DECLARED_EXITS6.pop(key, None)
    source = _ECHO_SOURCES.get(key)
    if source is None:
        source = _ECHO_SOURCES[key] = allocate()
    declare(source, exit_ip, exit_ip6)


def forget_exit(server: str) -> None:
    from _lab_echo import release

    key = _endpoint(server)
    _DECLARED_EXITS.pop(key, None)
    _DECLARED_EXITS6.pop(key, None)
    source = _ECHO_SOURCES.pop(key, None)
    if source is not None:
        release(source)


def echo_source_of(server: Optional[str]) -> Optional[str]:
    """The source address (``127.0.0.N``) the proxy at ``server`` connects to the echo of the lab from, or None when it declared no exit."""
    return _ECHO_SOURCES.get(_endpoint(server)) if server else None


def declared_exit6_of(server: Optional[str]) -> Optional[str]:
    """The IPv6 exit a forwarding proxy of the tests declared besides its IPv4 one, or None (an exit with no IPv6)."""
    return _DECLARED_EXITS6.get(_endpoint(server)) if server else None


def declared_exit_of(server: Optional[str]) -> Optional[str]:
    """The exit a forwarding proxy of the tests declared, or None for any other proxy (one that refuses the world, or not a proxy of ours)."""
    return _DECLARED_EXITS.get(_endpoint(server)) if server else None


def asks_the_world(server: str, host: str, port: int) -> bool:
    """True, and the question is recorded, when a CONNECT to ``host:port`` is the question of the exit: the proxy must refuse it (the lab answers it with the declared exit)."""
    if host.lower() not in exit_services():
        return False
    _WORLD_QUESTIONS.append("%s was asked %s:%d: the question of the exit reached a proxy of the lab, which refuses it (its exit is declared, not asked of the internet)" % (
        server, host, port))
    return True


def nobody_asked_the_world() -> List[str]:
    """The questions of the exit refused since the last call (and forgets them): empty when every one was answered by the lab."""
    asked = list(_WORLD_QUESTIONS)
    del _WORLD_QUESTIONS[:]
    return asked


def _lab_exit() -> str:
    """The exit of the lab (``tests/_lab_egress.LAB_EGRESS_IP``), imported when asked."""
    from _lab_egress import LAB_EGRESS_IP

    return LAB_EGRESS_IP


def _recv_exact(s: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = s.recv(n - len(data))
        if not chunk:
            raise ConnectionError("closed")
        data += chunk
    return data


# ----------------------------------------------------------------------------------------------------------------
#  The lab. A gateway of the tests forwards nothing that is not the lab's: the destination is refused and recorded.
# ----------------------------------------------------------------------------------------------------------------
#: The networks that are the lab's whatever the host: loopback, and the documentation ranges (RFC 5737 TEST-NET-1/2/3, RFC 3849) that the tests use
#: for their exits and their servers (nothing routes them: a test holds the ones a server stands at on ``lo``).
LAB_NETWORKS = tuple(ipaddress.ip_network(net) for net in (
    "127.0.0.0/8", "::1/128", "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32"))
#: The folder under ``$RUNNER_TEMP`` the e2e workflows upload (``invpw-evidence-*``).
EVIDENCE_FOLDER = "invpw-evidence"


def _own_interfaces() -> Dict[str, List[str]]:
    """The addresses assigned to each interface of this host (a server of a test stands at one of them), by interface name. It RAISES when they
    cannot be listed (``_witness.HostInterfacesUnreadable``, or the ImportError of ``_witness``): never an empty list in place of an unreadable one."""
    from _witness import read_host_interfaces

    return read_host_interfaces()


def _own_addresses() -> Set[str]:
    """Every address of :func:`_own_interfaces` (raises as it does)."""
    return {address for addresses in _own_interfaces().values() for address in addresses}


def _how_own_interfaces_are_read() -> str:
    from _witness import how_host_interfaces_are_read

    return how_host_interfaces_are_read()


def lab_refusal(host: str, own: Optional[Set[str]] = None) -> Optional[str]:
    """None when ``host`` (an address, or a name as a SOCKS5 client sent it) is the lab's: loopback, a documentation range, an address of one of this host's
    own interfaces, or ``localhost``; otherwise WHY it is not, one sentence. Any other NAME is not the lab's: nothing here resolves a name for the internet's
    sake, and the question would leave the machine. ``own`` is the addresses of this host's interfaces as a guard read them when it was made; None: they
    are read now (:func:`_own_addresses`), only for an address outside loopback and the documentation ranges, and a reading that fails raises."""
    text = host.strip().strip("[]").split("%", 1)[0].rstrip(".").lower()
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        if text == "localhost" or text.endswith(".localhost"):
            return None
        return "a name that is not localhost: a gateway of the tests resolves no name, the question would leave the machine"
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    if any(address in network for network in LAB_NETWORKS):
        return None
    read_at = "read at the decision" if own is None else "read when the gateway was made"
    own = _own_addresses() if own is None else own
    if address.compressed in own:
        return None
    return ("%s is not loopback, not in a documentation range and not one of the %d addresses of this host's interfaces %s"
            % (address.compressed, len(own), read_at))


#: What the guard writes for a name the resolver of the lab does not know (a real proxy answers "host unreachable", SOCKS5 reply 4, when its resolver has no answer).
UNKNOWN_NAME_REASON = "a name the resolver of the lab does not know"


def is_name(host: str) -> bool:
    """True when ``host`` (as a SOCKS5 client sent it) is a NAME a proxy has to resolve: not an IP literal and not ``localhost`` (the system's own name, which
    the lab carries as it is)."""
    text = host.strip().strip("[]").split("%", 1)[0].rstrip(".").lower()
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return not (text == "localhost" or text.endswith(".localhost"))
    return False


def is_lab_destination(host: str) -> bool:
    """Whether ``host`` is the lab's (:func:`lab_refusal` has no reason to refuse it)."""
    return lab_refusal(host) is None


#: The address type of the SOCKS request the current thread last read (:meth:`Gateway._read_address`).
_REQUEST = threading.local()


class LabGuard:
    """What refuses a destination that is not the lab's and writes it down: one per gateway.

    :meth:`admits` is asked with the destination as RECEIVED (``atyp`` is the SOCKS5 address type: 1 IPv4, 3 a name, 4 IPv6; ``protocol`` is ``"tcp"`` or
    ``"udp"``); ``target`` is where it would really go, as (host, port), when that is not the destination itself (a name a gateway maps to a local server): the lab's
    decision is about the target. A refusal is recorded in :attr:`records` as a dict with ``t`` (seconds since ``t0``, the start of the gateway), ``atyp``,
    ``destination`` (as received), ``port``, ``protocol`` and ``reason`` (the rule that refused it). :meth:`write_evidence` leaves them, always, under
    ``$RUNNER_TEMP/invpw-evidence/<name>/``, with the interfaces of this host as the guard read them when it was made (:attr:`host_interfaces`) and how.

    The interfaces are read ONCE, when the guard is made (a reading that fails raises there: the gateway is not made), and every decision is taken against
    that reading: a refusal is a list append, synchronous, with no reading of the host."""

    def __init__(self, name: str, t0: Optional[float] = None):
        self.name = name
        self.t0 = time.monotonic() if t0 is None else t0
        #: Every refusal, in order.
        self.records: List[dict] = []
        #: The addresses of each interface of this host, read when the guard was made (raises if they cannot be read), and how they were read.
        self.host_interfaces: Dict[str, List[str]] = _own_interfaces()
        self.host_interfaces_read_by = _how_own_interfaces_are_read()
        #: The same addresses as one set: what every decision of this guard is judged against.
        self._own = {address for addresses in self.host_interfaces.values() for address in addresses}
        self._lock = threading.Lock()
        self._written = False

    def admits(self, host: str, port: int, atyp: int, protocol: str, target: Optional[Tuple[str, int]] = None) -> bool:
        reason = lab_refusal(host if target is None else target[0], self._own)
        if reason is None:
            return True
        if target is not None and (target[0], target[1]) != (host, port):
            reason = "mapped to %s:%d, and %s" % (target[0], target[1], reason)
        self.refuse(host, port, atyp, protocol, reason=reason)
        return False

    def refuse(self, host: str, port: int, atyp: int, protocol: str, *, reason: str) -> None:
        """Write down a destination that was refused (by this guard's rule, or by the narrower rule of a subclass), with the ``reason``: which rule, one sentence."""
        record = {"t": round(time.monotonic() - self.t0, 3), "atyp": atyp, "destination": host, "port": port, "protocol": protocol,
                  "reason": reason}
        with self._lock:
            self.records.append(record)

    def refused(self, protocol: Optional[str] = None) -> List[Tuple[str, int]]:
        """Every refused destination as (destination as received, port), in order; of one protocol when asked."""
        with self._lock:
            return [(r["destination"], r["port"]) for r in self.records if protocol is None or r["protocol"] == protocol]

    def evidence(self, extra: Optional[dict] = None) -> dict:
        """The record as it is written: the refusals, the interfaces of this host as read when the guard was made and how."""
        with self._lock:
            records = list(self.records)
        return dict({"gateway": self.name, "refused": records,
                     "host_interfaces": {"read_by": self.host_interfaces_read_by, "read_at": "when the gateway was made",
                                         "interfaces": self.host_interfaces}}, **(extra or {}))

    def write_evidence(self, extra: Optional[dict] = None, files: Optional[Dict[str, object]] = None) -> Optional[pathlib.Path]:
        """Write the record, once (a gateway may be closed twice): the file written, or None off a runner (no ``$RUNNER_TEMP``) or when already written.
        ``files`` are other records of the same gateway (file name -> JSON value), written next to it, in the same folder and under the same rule."""
        runner_temp = os.environ.get("RUNNER_TEMP")
        with self._lock:
            if self._written:
                return None
            self._written = True
        path = None
        if runner_temp:
            folder = pathlib.Path(runner_temp) / EVIDENCE_FOLDER / self.name / ("%d-%d" % (os.getpid(), int(time.time() * 1000)))
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / "refused-destinations.json"
            path.write_text(json.dumps(self.evidence(extra), indent=2), encoding="utf-8")
            for name, value in (files or {}).items():
                (folder / name).write_text(json.dumps(value, indent=2), encoding="utf-8")
        return path


def _is_binding(payload: bytes) -> bool:
    """Whether a datagram is a STUN Binding request (what :class:`FakeStun` answers)."""
    return len(payload) >= 20 and payload[0:2] == b"\x00\x01"


class FakeStun:
    """A UDP STUN server that answers every binding request with ``mapped_ip``: an IPv4 or an IPv6 address (the answer then carries family 2 and 16 bytes, XORed
    with the cookie and the transaction id). ``bind_host`` is where it listens: an IPv4 address, or an IPv6 one (``::1``) for a client that sends direct over IPv6."""

    def __init__(self, mapped_ip: str, mapped_port: int = 40000, bind_host: str = "127.0.0.1",
                 on_binding: Optional[Callable[[bytes, Tuple, Optional[Tuple[str, int]]], None]] = None):
        self.mapped_ip = mapped_ip
        self.mapped_port = mapped_port
        #: Told of every Binding request this server reads, as ``(transaction id, peer, (mapped ip, mapped port))``, before the answer is sent (a client that
        #: has the answer finds it recorded); and again with ``None`` in place of the mapped address if the answer could not be sent. Only a record: it
        #: changes neither the answer nor when it goes.
        self.on_binding = on_binding
        self.requests = 0
        self._family = socket.AF_INET6 if ":" in bind_host else socket.AF_INET
        self._sock = socket.socket(self._family, socket.SOCK_DGRAM)
        # On the address the relay sends from: Windows sends neither from an address of the host to loopback (WinError 10049) nor
        # from loopback to an address of the host (10051), so a relay that leaves from the host's address needs its STUN there too.
        self._sock.bind((bind_host, 0))
        self._closing = False
        # Windows: an ICMP "port unreachable" to an answer (a client that already closed its socket) makes the NEXT recvfrom raise
        # WinError 10054; left on, the server that reads would end there and answer nobody afterwards. Off, as a real server has it.
        ignore_port_unreachable(self._sock)
        self.address: Tuple[str, int] = self._sock.getsockname()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while True:
            try:
                data, peer = self._sock.recvfrom(2048)
            except ConnectionResetError:
                continue                # an earlier answer found nobody: that is that client's business, not the server's end
            except OSError:
                return
            if self._closing:
                return                  # the datagram `close` sent to wake this thread, or one that came after it
            if len(data) < 20 or data[0:2] != b"\x00\x01":
                continue
            self.requests += 1
            txid = data[8:20]
            xport = struct.pack("!H", self.mapped_port ^ 0x2112)
            v6 = ":" in self.mapped_ip
            raw = socket.inet_pton(socket.AF_INET6 if v6 else socket.AF_INET, self.mapped_ip)
            xaddr = bytes(a ^ b for a, b in zip(raw, _MAGIC + txid if v6 else _MAGIC))
            attr = struct.pack("!HH", 0x0020, 4 + len(raw)) + (b"\x00\x02" if v6 else b"\x00\x01") + xport + xaddr
            resp = b"\x01\x01" + struct.pack("!H", len(attr)) + _MAGIC + txid + attr
            if self.on_binding is not None:
                self.on_binding(txid, peer, (self.mapped_ip, self.mapped_port))
            try:
                self._sock.sendto(resp, peer)
            except OSError:
                if self.on_binding is not None:
                    self.on_binding(txid, peer, None)
                if self._closing:
                    return
                continue                # a send that failed (the peer is gone) does not end the server for the next client

    def close(self) -> None:
        """Ends the server and its thread. Closing the socket wakes a `recvfrom` blocked in another thread on Windows, not on Linux,
        where the thread would stay blocked for the rest of the process: so the server first sends itself one datagram, which wakes the
        thread to see `_closing`, waits for the thread, and only then closes the socket."""
        self._closing = True
        try:
            waker = socket.socket(self._family, socket.SOCK_DGRAM)
            try:
                waker.sendto(b"", self.address[:2])
            finally:
                waker.close()
        except OSError:
            pass
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._sock.close()


#: What :meth:`Gateway.udp_from_now` takes, and what each does to the UDP ASSOCIATEs that arrive from then on.
UDP_MODES = ("relay", "refuse", "hold", "drop")


class AssociateAfterSwitch:
    """One UDP ASSOCIATE the gateway received after :meth:`Gateway.udp_from_now`, and what happened to it. The events are set by the gateway, so a test
    waits for what it needs to have happened instead of for a time: ``arrived`` (the request was read and recorded), ``discarded`` (``drop``: a datagram
    of the client was read and thrown away; ``datagrams_discarded`` counts them), ``released`` (the control connection of this association ended on the
    gateway's side, whatever the mode)."""

    def __init__(self, mode: str):
        self.mode = mode
        self.arrived = threading.Event()
        self.discarded = threading.Event()
        self.released = threading.Event()
        self.datagrams_discarded = 0


class _Association:
    """What a UDP association knows about its own end: ``lock`` is taken by every send through its sockets and by the close of them, and ``finished`` is set
    (under it) by the end of the control connection before the sockets are closed."""

    def __init__(self, index: int):
        self.index = index
        self.lock = threading.Lock()
        self.finished = False


class Gateway:
    """A SOCKS5 server. ``udp`` is ``"relay"`` or ``"refuse"`` (reply code 7); :meth:`udp_from_now` changes it for the associations that come later."""

    #: Whether this gateway relays the CONNECTs that are not special (to the lab: it is hermetic): such a gateway declares ``tcp_exit`` as its exit
    #: (``declare_exit``) and carries the question of the exit to the echo of the lab. A subclass that refuses everything but loopback
    #: (``tests/_doh_servers.DohGateway``) sets False: it declares no exit, has no route to the echo and refuses the question.
    forwards_for_real = True
    #: The name of the folder of the record of what this gateway refused under ``$RUNNER_TEMP/invpw-evidence/`` (a subclass may name its own).
    evidence_name = "socks5-gateway"

    def __init__(self, *, udp: str, tcp_exit: str, udp_exit: str,
                 user: Optional[str] = None, password: Optional[str] = None,
                 relay_host: str = "127.0.0.1", rtt_ms: int = 0,
                 exit_host: str = "127.0.0.1", tcp_data_delay: bool = False, stun_answers: bool = True,
                 tcp_from_exit: bool = False, exit_ip6: Optional[str] = None,
                 resolver: Optional[Callable[[str], Optional[str]]] = None):
        assert udp in ("relay", "refuse")
        self.udp = udp
        #: What the UDP ASSOCIATEs received after :meth:`udp_from_now` met, in order (see :class:`AssociateAfterSwitch`); empty until the policy is changed.
        self.associates_after_switch: List[AssociateAfterSwitch] = []
        self._switched = False
        self._switch_lock = threading.Lock()
        #: How this gateway resolves a NAME it is asked to reach, as a real proxy does with its resolver: ``resolver(name)`` is the address of the name, or None
        #: when it does not know it. The lab has ONE table of names, the zone of the FakeDoh (``FakeDoh.address_of``): a test gives that, never another table
        #: and never the system's resolver. None, the default: a resolver that knows no name (every name but ``localhost`` is host unreachable).
        self.resolver = resolver
        #: False: the relay carries the datagrams but the fake STUN server is mute (its requests are dropped).
        self.stun_answers = stun_answers
        #: The round trip to this gateway, in seconds: every answer on the control connection waits for it, and each
        #: datagram the relay carries waits half of it each way. A real gateway is not on loopback.
        self.rtt = rtt_ms / 1000.0
        #: The address of the UDP relay, the BND.ADDR of the association. A real gateway's is a routable address; the
        #: loopback default only suits a client whose UDP socket is not bound to an interface (an engine's ICE
        #: sockets are, and Windows does not send from an interface address to loopback).
        self.relay_host = relay_host
        #: The local address the relay's datagrams leave from (the source a server behind the gateway sees). Another
        #: loopback address makes a client that sent direct (from 127.0.0.1) tell apart from one that used the relay.
        self.exit_host = exit_host
        #: Whether the TCP connections the gateway opens for a CONNECT also leave from ``exit_host`` (as its datagrams do): a server that
        #: is reachable DIRECT then tells a connection of the proxy from a connection of the browser by the source.
        self.tcp_from_exit = tcp_from_exit
        #: While this Event is set to a cleared state, every answer of the gateway on a control connection waits for it (a
        #: handshake the test holds, whatever the speed of the machine): None, the default, holds nothing. A test sets it after
        #: the launch (the core's own probe goes through the gateway before the browser exists) and opens it when it chooses.
        self.gate: Optional[threading.Event] = None
        #: The same hold, one control connection at a time: ``hold(index, kind)`` is asked before each answer of the gateway on a
        #: control connection, with the ``index`` of that connection in ``accepted`` and what it asked for (``kind``: None while only the
        #: greeting is known, then ``"connect"``, ``"associate"`` or ``"other"``), and returns the Event the answer waits for (or None: no
        #: hold). A test holds the handshakes it chooses (the ASSOCIATEs begun from an instant on, one connection by its index) and
        #: lets every other one run, whatever the speed of the machine; None, the default, holds nothing.
        self.hold: Optional[Callable[[int, Optional[str]], Optional[threading.Event]]] = None
        #: Every request the gateway read on a control connection, in order, as (seconds from t0, index of the connection in
        #: ``accepted``, kind, detail): ``"greeting"`` when the connection was accepted (the first bytes of the client), then
        #: ``"connect"`` (detail ``host:port``), ``"associate"`` (detail ``association #n`` of ``associations``, ``refused`` when
        #: UDP is refused) or ``"other"``. The EXCHANGES of a road, counted by what the gateway saw and not by how long they took.
        self.requests: List[Tuple[float, int, str, str]] = []
        self._local = threading.local()
        #: Whether each chunk of a forwarded TCP stream also waits half the round trip (a far gateway), as the datagrams do.
        self.tcp_data_delay = tcp_data_delay
        self.tcp_exit = tcp_exit
        self.user, self.password = user, password
        #: Every Binding request the fake STUN servers received, in order, as the dicts of :meth:`stun_bindings` (written at the close to ``stun-bindings.json``).
        self._stun_bindings: List[dict] = []
        #: The records still waiting for the server's word on them, by transaction id (a retransmission has the same id: first in, first answered).
        self._stun_pending: Dict[bytes, List[dict]] = {}
        #: The record each transaction id was answered on last (to say so if that answer did not leave).
        self._stun_last: Dict[bytes, dict] = {}
        self._stun_lock = threading.Lock()
        self.stun = FakeStun(udp_exit, bind_host="127.0.0.1" if exit_host.startswith("127.") else exit_host,
                             on_binding=lambda txid, peer, mapped: self._stun_answered(4, txid, peer, mapped))
        #: The IPv6 exit of this gateway, when it has that family too (a dual-stack network): the echoes of IPv6 answer it, and the fake STUN server a client
        #: names by the IPv6 literal :data:`V6_STUN_NUMBER` (ATYP 4) answers with it, as an IPv6 mapped address. A datagram to any other IPv6 destination goes nowhere.
        self.exit_ip6 = exit_ip6
        self.stun6 = (FakeStun(exit_ip6, bind_host="127.0.0.1" if exit_host.startswith("127.") else exit_host,
                               on_binding=lambda txid, peer, mapped: self._stun_answered(6, txid, peer, mapped))
                      if exit_ip6 is not None else None)
        #: Every CONNECT, as (host, port), in order.
        self.connects: List[Tuple[str, int]] = []
        #: Every UDP ASSOCIATE request, answered or refused.
        self.associates = 0
        #: When the gateway started: the origin of the times below.
        self.t0 = time.monotonic()
        #: What refuses (and records, and writes under ``$RUNNER_TEMP/invpw-evidence/<evidence_name>/`` when the gateway is closed) every destination that is
        #: not the lab's, CONNECT or datagram: ``guard.records``, ``guard.refused()``.
        self.guard = LabGuard(self.evidence_name, self.t0)
        #: The same instant on the wall clock (seconds since the epoch), to compare with what a page reads from Date.now().
        self.wall0 = time.time()
        #: Every TCP connection the gateway accepted (a SOCKS handshake starts with one), as seconds from t0.
        self.accepted: List[float] = []
        #: Every UDP ASSOCIATE that was granted, as [start, end] seconds from t0; end is None until it was answered.
        self.associations: List[List[Optional[float]]] = []
        #: Every datagram the relay carried out, as (host as sent, port, address type, seconds from t0).
        self.datagram_log: List[Tuple[str, int, int, float]] = []
        #: Every datagram the relay carried out, as (host as sent, port, index in ``associations`` of the association it came
        #: on, seconds from t0): which association carried a datagram, not only when it left.
        self.datagram_via: List[Tuple[str, int, int, float]] = []
        #: The association of the datagram that ``_route`` is routing, for the thread that routes it (``_route`` is called by the thread of the association).
        self._dgram = threading.local()
        #: Every datagram the relay carried out, as (host, port, payload).
        self.datagrams: List[Tuple[str, int, bytes]] = []
        #: The local port of the socket each granted association sends from: what a server behind the gateway sees as the port
        #: of the relay, and what tells a datagram that went by the relay from one that came direct from this host.
        self.exit_ports: List[int] = []
        #: A datagram the relay could not send while its association was alive (a socket that raised): said here and in the report of a test, never mute.
        self.send_errors: List[str] = []
        #: A datagram that was to leave through the sockets of an association after that association ended, as (index in ``associations``, what it was):
        #: dropped as a real relay drops it (RFC 1928 section 7: the association ends with its TCP control connection), and said here, never in ``send_errors``.
        self.dropped_after_end: List[Tuple[int, str]] = []
        #: The state of each association by its relay socket (a send finds the association it belongs to by the socket it sends from).
        self._ends: "weakref.WeakKeyDictionary[socket.socket, _Association]" = weakref.WeakKeyDictionary()
        #: The hosts the relay forwards a datagram to (the fake STUN server aside), among the lab's; None: any host of the lab. It only narrows: a host
        #: that is not the lab's is never forwarded (``guard``).
        self.forward_only_to: Optional[Set[str]] = None
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(LISTEN_QUEUE)
        self.port: int = self._listener.getsockname()[1]
        self._closed = False
        if self.forwards_for_real:
            declare_exit(self.server, tcp_exit, exit_ip6)
        threading.Thread(target=self._accept, daemon=True).start()

    # --- what the test hands to the product ---------------------------------
    @property
    def server(self) -> str:
        return "socks5://127.0.0.1:%d" % self.port

    @property
    def measure_servers(self) -> List[str]:
        """The ``udp_stun_servers`` of a launch behind this gateway: where the core measures its UDP exit, in the
        form the parameter takes (``"ip:port"``, an IPv4 literal; and ``"[ipv6]:port"`` besides when the gateway has an IPv6 exit)."""
        servers = ["%s:%d" % (MEASURE_NUMBER, STUN_PORT)]
        if self.exit_ip6 is not None:
            servers.append("[%s]:%d" % (V6_STUN_NUMBER, STUN_PORT))
        return servers

    @property
    def credentials(self) -> dict:
        return ({"username": self.user, "password": self.password}
                if self.user is not None else {})

    @property
    def proxy(self) -> dict:
        """The endpoint dict the core takes: ``{"server": ..., [credentials]}``."""
        return dict({"server": self.server}, **self.credentials)

    #: The exit this gateway had declared when it was closed (None: it declared none, or it is not closed). ``close`` takes the declaration away (the row of the NAT and its source go back to the lab), and what a test asks of the lab after a gateway
    #: was killed (``_doh_servers.expected_form``: the form of the road the core measured while it was alive) is read from here.
    exit_when_closed: Optional[str] = None

    def close(self) -> None:
        self._closed = True
        self.exit_when_closed = declared_exit_of(self.server) or self.exit_when_closed       # a second close finds nothing declared any more
        forget_exit(self.server)
        for s in (self._listener,):
            try:
                s.close()
            except OSError:
                pass
        self.stun.close()
        if self.stun6 is not None:
            self.stun6.close()
        self.guard.write_evidence(self._evidence(), {"stun-bindings.json": {"gateway": self.evidence_name, "bindings": self.stun_bindings()}})

    def stun_bindings(self) -> List[dict]:
        """Every Binding request the fake STUN servers of this gateway received (a copy), in order, one dict each: ``t`` (seconds since the gateway started),
        ``server_family`` (4: the IPv4 server, 6: the IPv6 one), ``destination`` and ``port`` (what the client named through the relay: :data:`STUN_NAME`,
        :data:`STUN_NUMBER`, :data:`MEASURE_NUMBER` or :data:`V6_STUN_NUMBER`; None for a request that came to the server direct), ``origin`` (``association``: the
        index in ``associations`` of the UDP ASSOCIATE it came on, and ``client``: ``host:port`` of the peer that sent it; or ``direct`` and the peer) and
        ``response``: ``{"mapped_ip", "mapped_port"}``, or ``"mute"`` when the server does not answer (``stun_answers`` False) or the answer did not leave."""
        with self._stun_lock:
            return [dict(r) for r in self._stun_bindings]

    def _stun_received(self, family: int, host: str, port: int, payload: bytes, client) -> None:
        """The relay read a Binding request for a fake STUN server (answered or mute): one record, ``mute`` until the server says it answered."""
        record = {"t": round(time.monotonic() - self.t0, 3), "server_family": family, "destination": host, "port": port,
                  "origin": {"association": getattr(self._dgram, "index", None), "client": "%s:%d" % tuple(client[:2]) if client else None},
                  "response": "mute"}
        with self._stun_lock:
            self._stun_bindings.append(record)
            if self.stun_answers:
                self._stun_pending.setdefault(payload[8:20], []).append(record)

    def _stun_answered(self, family: int, txid: bytes, peer, mapped: Optional[Tuple[str, int]]) -> None:
        """A fake STUN server read a Binding request and answered it (``mapped``), or says the answer did not leave (None: the record it answered is muted again).
        A request it was not carried to by the relay is a record of its own."""
        with self._stun_lock:
            if mapped is None:
                record = self._stun_last.get(txid)
                if record is not None:
                    record["response"] = "mute"
                return
            response = {"mapped_ip": mapped[0], "mapped_port": mapped[1]}
            waiting = self._stun_pending.get(txid)
            if waiting:
                record = waiting.pop(0)
                if not waiting:
                    del self._stun_pending[txid]
                record["response"] = response
            else:
                record = {"t": round(time.monotonic() - self.t0, 3), "server_family": family, "destination": None, "port": None,
                          "origin": {"association": None, "client": "direct %s:%d" % tuple(peer[:2])}, "response": response}
                self._stun_bindings.append(record)
            self._stun_last[txid] = record

    def _evidence(self) -> dict:
        """What a subclass adds to the record of the refusals written at the close (a dict of JSON values)."""
        return {}

    def __enter__(self) -> "Gateway":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # --- the policy of the UDP ASSOCIATE, from an instant on ------------------
    def udp_from_now(self, mode: str) -> None:
        """Change what the UDP ASSOCIATEs that arrive FROM NOW do; an association that is already open stays as it is (its relay lives, its datagrams
        come back). ``mode`` is one of the classes seen on real proxies:

        * ``"refuse"``: the ASSOCIATE is answered with reply 7 ("command not supported"), as a proxy does that refuses it on one entry
          point while another entry point of the same service accepts it;
        * ``"hold"``: the ASSOCIATE is read and never answered, and the control connection stays open until the CLIENT closes it (no time is
          kept by the gateway), as a proxy does that keeps the request waiting instead of refusing it;
        * ``"drop"``: the ASSOCIATE is accepted with a valid BND address, but no datagram ever comes back to the client (the gateway reads the
          datagrams and throws them away), as a proxy does that accepts the association and carries nothing;
        * ``"relay"``: the ASSOCIATE is granted and the relay carries the datagrams (back to what the gateway was made with).

        Every ASSOCIATE received after this call, whatever the mode, is counted in :attr:`udp_associates_after_switch` and recorded in
        :attr:`associates_after_switch` with the events of what happened to it. Any other value is a ``ValueError``."""
        if mode not in UDP_MODES:
            raise ValueError("udp_from_now: %r is not a mode of the UDP ASSOCIATE; the modes are %s" % (mode, ", ".join(repr(m) for m in UDP_MODES)))
        with self._switch_lock:
            self.udp = mode
            self._switched = True

    @property
    def udp_associates_after_switch(self) -> int:
        """The UDP ASSOCIATEs received since the first call of :meth:`udp_from_now`, whatever the mode (refused and held ones count too); 0 before it."""
        with self._switch_lock:
            return len(self.associates_after_switch)

    def _policy_of_this_associate(self) -> Tuple[str, Optional[AssociateAfterSwitch]]:
        """The mode this ASSOCIATE meets and, when the policy has been changed, its record (taken together, so the count and the mode agree)."""
        with self._switch_lock:
            mode = self.udp
            if not self._switched:
                return mode, None
            record = AssociateAfterSwitch(mode)
            self.associates_after_switch.append(record)
            return mode, record

    # --- the TCP side --------------------------------------------------------
    def _request(self, kind: str, detail: str = "") -> None:
        """Record a request of the client on the control connection of this thread, and what it asked for (``hold`` is told)."""
        self._local.kind = None if kind == "greeting" else kind
        self.requests.append((time.monotonic() - self.t0, getattr(self._local, "index", -1), kind, detail))

    def _send(self, c: socket.socket, data: bytes) -> None:
        gate = self.gate
        if gate is not None:
            gate.wait(120)
        hold = self.hold
        if hold is not None:
            held = hold(getattr(self._local, "index", -1), getattr(self._local, "kind", None))
            if held is not None:
                held.wait(120)
        if self.rtt:
            time.sleep(self.rtt)
        c.sendall(data)

    def _accept(self) -> None:
        while not self._closed:
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            index = len(self.accepted)
            self.accepted.append(time.monotonic() - self.t0)
            threading.Thread(target=self._run, args=(conn, index), daemon=True).start()

    def _run(self, conn: socket.socket, index: int) -> None:
        """One control connection: remembers its index (for ``hold`` and ``requests``), then serves it."""
        self._local.index = index
        self._local.kind = None
        self.requests.append((self.accepted[index], index, "greeting", ""))
        self._handle(conn)

    def _greet(self, c: socket.socket) -> bool:
        ver, n = _recv_exact(c, 2)
        methods = _recv_exact(c, n)
        if ver != 5:
            return False
        if self.user is not None:
            if 2 not in methods:
                self._send(c, b"\x05\xff")
                return False
            self._send(c, b"\x05\x02")
            _recv_exact(c, 1)
            u = _recv_exact(c, _recv_exact(c, 1)[0]).decode()
            p = _recv_exact(c, _recv_exact(c, 1)[0]).decode()
            ok = (u, p) == (self.user, self.password)
            self._send(c, b"\x01" + (b"\x00" if ok else b"\x01"))
            return ok
        self._send(c, b"\x05\x00" if 0 in methods else b"\x05\x02")
        if 0 not in methods:  # a client that only offers user/password: accept any
            _recv_exact(c, 1)
            _recv_exact(c, _recv_exact(c, 1)[0])
            _recv_exact(c, _recv_exact(c, 1)[0])
            self._send(c, b"\x01\x00")
        return True

    @staticmethod
    def _read_address(c: socket.socket) -> Tuple[str, int]:
        """The destination of a request, as received (the NAME for address type 3); its address type is left in :data:`_REQUEST` ``.atyp`` of the
        thread that read it. A static method, as on main: a test that wraps it calls ``type(gateway)._read_address(c)``."""
        atyp = _recv_exact(c, 1)[0]
        _REQUEST.atyp = atyp
        if atyp == 1:
            host = socket.inet_ntoa(_recv_exact(c, 4))
        elif atyp == 3:
            host = _recv_exact(c, _recv_exact(c, 1)[0]).decode()
        else:
            host = socket.inet_ntop(socket.AF_INET6, _recv_exact(c, 16))
        return host, struct.unpack("!H", _recv_exact(c, 2))[0]

    @staticmethod
    def _reply(rep: int, host: str = "0.0.0.0", port: int = 0) -> bytes:
        return b"\x05" + bytes([rep]) + b"\x00\x01" + socket.inet_aton(host) + struct.pack("!H", port)

    def _handle(self, c: socket.socket) -> None:
        try:
            c.settimeout(30)
            if not self._greet(c):
                return
            ver, cmd, _rsv = _recv_exact(c, 3)
            host, port = self._read_address(c)
            if cmd == 1:
                self._request("connect", "%s:%d" % (host, port))
                self._connect(c, host, port)
            elif cmd == 3:
                self._associate(c)
            else:
                self._request("other", "command %d" % cmd)
                self._send(c, self._reply(7))
        except (OSError, ConnectionError):
            pass
        finally:
            try:
                c.close()
            except OSError:
                pass

    #: The names the product asks "what is my address" of (on port 80); each is answered with ``tcp_exit``.
    whoami_names: Tuple[str, ...] = (WHOAMI4[0],)

    def _target(self, host: str, port: int) -> Tuple[str, int]:
        """Where a CONNECT that is not a special one really goes. A subclass maps a name to a local server."""
        return host, port

    def _resolve(self, name: str) -> Optional[str]:
        """The address ``name`` has for this gateway (its ``resolver``), or None."""
        return self.resolver(name) if self.resolver is not None else None

    def _admits(self, host: str, port: int, atyp: int, protocol: str, target: Optional[Tuple[str, int]] = None) -> bool:
        """Whether the gateway carries a CONNECT (``protocol`` ``"tcp"``) or a datagram (``"udp"``) to ``host``:``port`` (as received; ``atyp`` is its SOCKS5
        address type), or to ``target`` (host, port) when it is mapped elsewhere: only the lab's, and the rest is refused and recorded (``guard``). A subclass may narrow
        it (never widen it: call this one first)."""
        return self.guard.admits(host, port, atyp, protocol, target)

    def _echo_route(self, host: str, port: int) -> Optional[Tuple[str, int]]:
        """Where the question of the exit goes (the echo of the lab, ``tests/_lab_echo.py``) when ``host``:``port`` is one of its destinations and this gateway declared an
        exit, else None (the question is then refused, :func:`asks_the_world`). Raises :class:`NoRoute` for an echo of a family the exit does not have."""
        source = echo_source_of(self.server) if self.forwards_for_real else None
        return route(source, host, port) if source is not None else None

    def _open_upstream(self, target: Tuple[str, int]) -> socket.socket:
        """The TCP connection of a CONNECT: from ``exit_host`` when ``tcp_from_exit``, else from wherever the system chooses."""
        if not self.tcp_from_exit:
            return socket.create_connection(target, timeout=30)
        up = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            up.settimeout(30)
            up.bind((self.exit_host, 0))
            up.connect(target)
        except OSError:
            up.close()
            raise
        return up

    def _connect(self, c: socket.socket, host: str, port: int) -> None:
        self.connects.append((host, port))
        if host.lower() in self.whoami_names and port == WHOAMI4[1]:
            self._send(c, self._reply(0))
            _ = c.recv(4096)
            body = self.tcp_exit.encode()
            self._send(c, b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: %d\r\n"
                      b"Connection: close\r\n\r\n%s" % (len(body), body))
            return
        if (host, port) == WHOAMI6:
            self._send(c, self._reply(4))  # no IPv6 exit
            return
        if (host, port) in ((WEB_NAME, 80), (WEB_ADDRESS, 80)):  # a page that only the gateway can reach
            self._send(c, self._reply(0))
            _ = c.recv(4096)
            body = b"<html><body>behind the gateway</body></html>"
            self._send(c, b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\n"
                      b"Connection: close\r\n\r\n%s" % (len(body), body))
            return
        try:
            echo = self._echo_route(host, port)
        except NoRoute:
            self._send(c, self._reply(4))      # host unreachable: an echo of IPv6 and the exit of this gateway has no IPv6
            return
        if echo is None and self.forwards_for_real and asks_the_world(self.server, host, port):
            self._send(c, self._reply(2))      # not allowed: the question reached a gateway with no exit declared, it is not asked of the internet
            return
        atyp = getattr(_REQUEST, "atyp", 3)
        target = self._target(host, port)
        if target == (host, port) and echo is not None:
            target = echo                      # the question of the exit: carried to the echo of the lab, and judged as the echo
        elif target == (host, port) and is_name(host):
            address = self._resolve(host)      # a name is resolved as a real proxy does, with the one table of the lab, and judged as its address
            if address is None:
                self.guard.refuse(host, port, atyp, "tcp", reason=UNKNOWN_NAME_REASON)
                self._send(c, self._reply(4))  # host unreachable: the resolver of the lab has no answer
                return
            target = (address, port)
        if not self._admits(host, port, atyp, "tcp", target):
            self._send(c, self._reply(2))      # not allowed: the gateway carries nothing outside the lab
            return
        try:
            up = (taken_or_reset(connect, echo_source_of(self.server), target) if target == echo
                  else taken_or_reset(self._open_upstream, target))
        except OSError:
            self._send(c, self._reply(5))
            return
        self._send(c, self._reply(0))
        if up is None:
            return
        c.settimeout(None)
        up.settimeout(None)

        def pump(a: socket.socket, b: socket.socket) -> None:
            try:
                while True:
                    d = a.recv(65536)
                    if not d:
                        break
                    if self.tcp_data_delay and self.rtt:
                        time.sleep(self.rtt / 2)
                    b.sendall(d)
            except OSError:
                pass
            finally:
                for s in (a, b):
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

        t = threading.Thread(target=pump, args=(up, c), daemon=True)
        t.start()
        pump(c, up)
        t.join(timeout=2)
        up.close()

    # --- the UDP side --------------------------------------------------------
    def _later(self, fn, what: str = "a datagram") -> None:
        """Run ``fn`` after half the round trip (at once on loopback). A send that fails is RECORDED in ``send_errors`` (a
        silent one hid that Windows cannot send from 127.0.0.1 to an address of its own host: WinError 10051), except on a gateway
        that is already closed. A send through the sockets of an association goes by ``_through``, which keeps it from meeting their close."""
        def run() -> None:
            try:
                fn()
            except OSError as e:
                if not self._closed:
                    self.send_errors.append("%s: %s %s" % (what, type(e).__name__, e))
        threading.Timer(self.rtt / 2, run).start() if self.rtt else run()

    def _through(self, association: Optional["_Association"], fn, what: str) -> None:
        """``_later`` for a send through the sockets of ``association`` (None: one that belongs to none, which is ``_later`` as it is). ``fn`` runs under the
        lock of the association and only while it is alive: when its control connection has ended (``_associate`` marks it finished before it closes the
        sockets) the datagram is dropped, as a real relay drops it (RFC 1928 section 7), and recorded in ``dropped_after_end``, never in ``send_errors``.
        An OSError of a send of a live association is still recorded in ``send_errors``."""
        if association is None:
            self._later(fn, what)
            return

        def guarded() -> None:
            with association.lock:
                if association.finished:
                    self.dropped_after_end.append((association.index, what))
                    return
                fn()
        self._later(guarded, what)

    def _deliver(self, relay: socket.socket, to: Tuple[str, int], host: str, port: int, payload: bytes) -> None:
        """Wrap ``payload`` as coming from ``host``:``port`` (an IPv4 literal, or an IPv6 one: ATYP 4) and send it back to the client from ``relay``.
        The association of ``relay`` decides whether it leaves: one that has ended (its control connection closed) drops it, recorded in ``dropped_after_end``."""
        header = (b"\x00\x00\x00\x04" + socket.inet_pton(socket.AF_INET6, host)) if ":" in host else (b"\x00\x00\x00\x01" + socket.inet_aton(host))
        data = header + struct.pack("!H", port) + payload
        self._through(self._ends.get(relay), lambda: relay.sendto(data, to), "the answer to the client")

    def _route(self, host: str, dport: int, atyp: int, payload: bytes, out_port: int,
               answer) -> Optional[Tuple[Tuple[str, int], Optional[Tuple[str, int]]]]:
        """Where one datagram of the client goes: ``(target, reported_as)``, or None when it is dropped.

        ``target`` is the real address the datagram is sent to from the exit socket (``out_port`` is that socket's port);
        ``reported_as`` is the address the client is told the reply came from (None: the real source). A subclass may also
        answer by itself with ``answer(host, port, data)``. By default the fake STUN server, by name or by number, is
        mapped and everything else is forwarded when it is the lab's (``_admits``); a datagram to any other destination is dropped and recorded."""
        if atyp == 4 and self.stun6 is not None and (host, dport) == (V6_STUN_NUMBER, STUN_PORT):
            # The IPv6 STUN server: an IPv6 literal the relay carries to the fake STUN server of the exit's IPv6 address, answered as from the asked literal.
            if _is_binding(payload):
                self._stun_received(6, host, dport, payload, getattr(self._dgram, "client", None))
            return (self.stun6.address, (host, dport)) if self.stun_answers else None
        if (host, dport) in ((STUN_NAME, STUN_PORT), (STUN_NUMBER, STUN_PORT), (MEASURE_NUMBER, STUN_PORT)):
            if _is_binding(payload):
                self._stun_received(4, host, dport, payload, getattr(self._dgram, "client", None))
            if not self.stun_answers:
                return None
            # A real server answers from the address it was asked at; the fake STUN server is mapped, so its reply is
            # reported as from the asked address (only when that was a literal: a name has no address to report).
            return self.stun.address, ((host, dport) if atyp == 1 else None)
        target = (host, dport)
        if atyp == 3 and is_name(host):
            address = self._resolve(host)      # a name is resolved with the one table of the lab, and judged as its address
            if address is None:
                self.guard.refuse(host, dport, atyp, "udp", reason=UNKNOWN_NAME_REASON)
                return None                    # no answer of the resolver: dropped, and recorded
            target = (address, dport)
        if not self._admits(host, dport, atyp, "udp", target if target != (host, dport) else None):
            return None                        # not the lab's: dropped, and recorded
        if self.forward_only_to is not None and host not in self.forward_only_to and target[0] not in self.forward_only_to:
            return None
        return target, None

    def _associate(self, c: socket.socket) -> None:
        """One UDP ASSOCIATE: the relay socket the client sends to, the exit socket the datagrams leave from, and the two threads that carry them. The
        association lives as long as the control connection ``c`` (RFC 1928 section 7). When it ends the association is marked finished under its lock and only
        then are the two sockets closed: a send that was already on its way (an answer the exit socket had just received, a datagram that waited the half
        round trip) meets the mark, is dropped and is recorded in ``dropped_after_end``, not in ``send_errors``."""
        self.associates += 1
        mode, after = self._policy_of_this_associate()
        try:
            self._associate_in(c, mode, after)
        finally:
            if after is not None:
                after.released.set()

    def _associate_in(self, c: socket.socket, mode: str, after: Optional[AssociateAfterSwitch]) -> None:
        if mode == "refuse":
            self._request("associate", "refused")
            if after is not None:
                after.arrived.set()
            self._send(c, self._reply(7))
            return
        if mode == "hold":
            self._request("associate", "held")
            if after is not None:
                after.arrived.set()
            try:  # no answer: the connection is kept until the client closes it
                c.settimeout(None)
                while c.recv(1024):
                    pass
            except OSError:
                pass
            return
        dropping = mode == "drop"
        record: List[Optional[float]] = [time.monotonic() - self.t0, None]
        self.associations.append(record)
        index = next(i for i, r in enumerate(self.associations) if r is record)
        self._request("associate", "association #%d" % index)
        if after is not None:
            after.arrived.set()
        relay = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        relay.bind((self.relay_host, 0))
        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        out.bind((self.exit_host, 0))
        self.exit_ports.append(out.getsockname()[1])
        # The state of the association: a send through ``relay`` or ``out`` takes ``lock`` and looks at ``finished``; the end of the control connection sets
        # ``finished`` under the same lock BEFORE it closes the two sockets, so that no send meets a closed one.
        end = _Association(index)
        self._ends[relay] = end
        # Windows: an ICMP "port unreachable" to a send makes the NEXT recvfrom raise WinError 10054 and, uncaught, ends the
        # thread that reads: a relay that stops carrying answers because one datagram found nobody. Off, as a real relay has it.
        for sock in (relay, out):
            ignore_port_unreachable(sock)
        client: List[Optional[Tuple[str, int]]] = [None]
        #: Where a mapped destination really is -> the address the client is told it answered from.
        asked_at: dict = {}
        self._send(c, self._reply(0, self.relay_host, relay.getsockname()[1]))
        record[1] = time.monotonic() - self.t0

        def answer(host: str, port: int, data: bytes) -> None:
            self._deliver(relay, client[0], host, port, data)

        def inbound() -> None:  # client -> world
            # The port of the exit socket is read ONCE: asked at every datagram it fell on a socket the teardown had already closed
            # (OSError WinError 10038 in a thread nobody joins). An OSError of the body is the association ending, not a failure.
            try:
                out_port = out.getsockname()[1]
            except OSError:
                return
            while True:
                try:
                    d, peer = relay.recvfrom(65536)
                except ConnectionResetError:
                    continue
                except OSError:
                    return
                try:
                    if len(d) < 10 or d[2] != 0:
                        continue
                    client[0] = peer
                    atyp, i = d[3], 4
                    if atyp == 1:
                        host, i = socket.inet_ntoa(d[i:i + 4]), i + 4
                    elif atyp == 3:
                        n = d[i]
                        host, i = d[i + 1:i + 1 + n].decode(), i + 1 + n
                    else:
                        host, i = socket.inet_ntop(socket.AF_INET6, d[i:i + 16]), i + 16
                    dport = struct.unpack("!H", d[i:i + 2])[0]
                    payload = d[i + 2:]
                    self.datagrams.append((host, dport, payload))
                    self.datagram_log.append((host, dport, atyp, time.monotonic() - self.t0))
                    self.datagram_via.append((host, dport, index, time.monotonic() - self.t0))
                    if dropping:  # accepted, read, never carried and never answered
                        after.datagrams_discarded += 1
                        after.discarded.set()
                        continue
                    self._dgram.index = index
                    self._dgram.client = peer
                    routed = self._route(host, dport, atyp, payload, out_port, answer)
                    if routed is None:
                        continue
                    target, reported = routed
                    if reported is not None:
                        asked_at[target] = reported
                    self._through(end, lambda p=payload, t=target: out.sendto(p, t), "the datagram to %s:%d" % target)
                except OSError:
                    return

        def outbound() -> None:  # world -> client
            while True:
                try:
                    d, src = out.recvfrom(65536)
                except ConnectionResetError:
                    continue
                except OSError:
                    return
                if client[0] is None or dropping:
                    continue
                host, port = asked_at.get(src, src)
                self._deliver(relay, client[0], host, port, d)

        threading.Thread(target=inbound, daemon=True).start()
        threading.Thread(target=outbound, daemon=True).start()
        try:  # the association lives as long as the control connection
            c.settimeout(None)
            while c.recv(1024):
                pass
        except OSError:
            pass
        finally:
            with end.lock:
                end.finished = True
                relay.close()
                out.close()


#: Documentation addresses (RFC 5737): never a real host, so nothing in a test
#: can be mistaken for the machine's own address. EXIT, the exit of the fake proxy, is the one address of the lab GeoIP database that is a record inside a
#: documentation range (``FAKE_PROXY_EXITS`` of scripts/ci_lab_geoip.py): the core looks the exit of a proxy up there and refuses one that is absent.
#: SECOND_EXIT is the exit of the second fake proxy of a test (a context whose proxy is not the proxy of the session): the second record of that table, in
#: another country and another zone, so that the two contexts stay distinguishable.
EXIT = "192.0.2.7"
SECOND_EXIT = "192.0.2.8"
OTHER_EXIT = "198.51.100.4"


def coherent(*, exit_ip: str = EXIT, user: Optional[str] = None,
             password: Optional[str] = None, relay_host: str = "127.0.0.1", rtt_ms: int = 0,
             exit_host: str = "127.0.0.1", exit_ip6: Optional[str] = None) -> Gateway:
    """TCP and UDP both work, and both leave from ``exit_ip``; with ``exit_ip6`` the exit has IPv6 too (a dual-stack network), over TCP and over the relay."""
    return Gateway(udp="relay", tcp_exit=exit_ip, udp_exit=exit_ip,
                   user=user, password=password, relay_host=relay_host, rtt_ms=rtt_ms, exit_host=exit_host, exit_ip6=exit_ip6)


def tcp_only(*, exit_ip: str = EXIT, user: Optional[str] = None,
             password: Optional[str] = None, relay_host: str = "127.0.0.1", exit_host: str = "127.0.0.1") -> Gateway:
    """TCP works; UDP ASSOCIATE is refused with reply code 7."""
    return Gateway(udp="refuse", tcp_exit=exit_ip, udp_exit=exit_ip,
                   user=user, password=password, relay_host=relay_host, exit_host=exit_host)


def mismatched(*, tcp_exit: str = EXIT, udp_exit: str = OTHER_EXIT,
               user: Optional[str] = None, password: Optional[str] = None, relay_host: str = "127.0.0.1",
               exit_host: str = "127.0.0.1") -> Gateway:
    """UDP is granted and STUN answers, with an address that is not the TCP exit."""
    assert udp_exit != tcp_exit
    return Gateway(udp="relay", tcp_exit=tcp_exit, udp_exit=udp_exit,
                   user=user, password=password, relay_host=relay_host, exit_host=exit_host)


def silent_udp(*, exit_ip: str = EXIT, user: Optional[str] = None, password: Optional[str] = None,
               relay_host: str = "127.0.0.1", exit_host: str = "127.0.0.1") -> Gateway:
    """TCP works and UDP ASSOCIATE is granted, but no STUN request is ever answered: the core's measurement is
    ``unmeasured``."""
    return Gateway(udp="relay", tcp_exit=exit_ip, udp_exit=exit_ip, user=user, password=password,
                   relay_host=relay_host, exit_host=exit_host, stun_answers=False)


# ----------------------------------------------------------------------------------------------------------------
#  A tiny TCP-only SOCKS5 server for the e2e tests (the fixture `socks5_tcp_only` of conftest.py makes one).
# ----------------------------------------------------------------------------------------------------------------
class Socks5TcpOnly:
    """Minimal SOCKS5: no-auth, CONNECT (TCP) relayed to the lab, UDP ASSOCIATE refused.

    Reproduces a residential TCP-only proxy: pages load over TCP, but WebRTC's
    UDP path is dead - which (for a no-camera page in default_address_only mode)
    is exactly what made the default-route probe fail and ICE return zero
    candidates before Fix C.

    Hermetic like :class:`Gateway`: a CONNECT to a destination that is not the lab's (:func:`is_lab_destination`) is refused with reply 2 and
    recorded in :attr:`guard` (written under ``$RUNNER_TEMP/invpw-evidence/socks5-tcp-only/`` when the server is closed, with every connection it
    accepted: :attr:`accepted`, as ``accepted`` and ``wall0`` of that record, on the clock of the refusals).
    """

    def __init__(self, exit_ip: Optional[str] = None, resolver: Optional[Callable[[str], Optional[str]]] = None):
        #: How it resolves a NAME it is asked to reach (see :attr:`Gateway.resolver`): the zone of the FakeDoh, the one table of names of the lab. None: it knows no name.
        self.resolver = resolver
        #: When the server started (monotonic): the origin of the times of :attr:`accepted` and of the refusals of :attr:`guard`.
        self.t0 = time.monotonic()
        #: The same instant on the wall clock (seconds since the epoch).
        self.wall0 = time.time()
        #: Every TCP connection accepted, in order, as (seconds from ``t0``, ``host:port`` of the peer).
        self.accepted: List[Tuple[float, str]] = []
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(LISTEN_QUEUE)
        self.port = self._srv.getsockname()[1]
        #: It relays a CONNECT (to the lab), so it declares its exit (what a launch behind it is told: the lab's, unless a test gives another).
        self.exit_ip = exit_ip or _lab_exit()
        declare_exit(self.server, self.exit_ip)
        self.udp_associate_attempts = 0
        #: What refuses (and records) every CONNECT that is not the lab's.
        self.guard = LabGuard("socks5-tcp-only", self.t0)
        self._stop = False
        self._t = threading.Thread(target=self._serve, daemon=True)
        self._t.start()

    @property
    def server(self) -> str:
        return "socks5://127.0.0.1:%d" % self.port

    def _serve(self):
        while not self._stop:
            try:
                conn, peer = self._srv.accept()
            except OSError:
                break
            self.accepted.append((time.monotonic() - self.t0, "%s:%d" % tuple(peer[:2])))
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _recv_exact(self, sock, n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                return None
            buf += chunk
        return buf

    def _handle(self, conn):
        try:
            head = self._recv_exact(conn, 2)
            if not head or head[0] != 0x05:
                conn.close()
                return
            nmethods = head[1]
            self._recv_exact(conn, nmethods)
            conn.sendall(b"\x05\x00")  # no-auth
            req = self._recv_exact(conn, 4)
            if not req:
                conn.close()
                return
            ver, cmd, _, atyp = req
            if atyp == 0x01:
                addr = socket.inet_ntoa(self._recv_exact(conn, 4))
            elif atyp == 0x03:
                ln = self._recv_exact(conn, 1)[0]
                addr = self._recv_exact(conn, ln).decode("ascii", "ignore")
            elif atyp == 0x04:
                addr = socket.inet_ntop(socket.AF_INET6, self._recv_exact(conn, 16))
            else:
                conn.close()
                return
            port = struct.unpack("!H", self._recv_exact(conn, 2))[0]
            if cmd != 0x01:  # not CONNECT (e.g. UDP ASSOCIATE) → refuse
                self.udp_associate_attempts += 1
                conn.sendall(b"\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00")  # cmd not supported
                conn.close()
                return
            try:
                echo = route(echo_source_of(self.server), addr, port) if echo_source_of(self.server) is not None else None
            except NoRoute:
                conn.sendall(b"\x05\x04\x00\x01\x00\x00\x00\x00\x00\x00")  # host unreachable: an echo of IPv6 and its exit has no IPv6
                conn.close()
                return
            if echo is None and asks_the_world(self.server, addr, port):
                conn.sendall(b"\x05\x02\x00\x01\x00\x00\x00\x00\x00\x00")  # not allowed: no exit declared, the question is not asked of the internet
                conn.close()
                return
            target = (addr, port) if echo is None else echo           # the question of the exit goes to the echo of the lab, and is judged as the echo
            if echo is None and is_name(addr):
                address = self.resolver(addr) if self.resolver is not None else None
                if address is None:
                    self.guard.refuse(addr, port, atyp, "tcp", reason=UNKNOWN_NAME_REASON)
                    conn.sendall(b"\x05\x04\x00\x01\x00\x00\x00\x00\x00\x00")  # host unreachable: the resolver of the lab has no answer
                    conn.close()
                    return
                target = (address, port)
            if not self.guard.admits(addr, port, atyp, "tcp", target if target != (addr, port) else None):
                conn.sendall(b"\x05\x02\x00\x01\x00\x00\x00\x00\x00\x00")  # not allowed: nothing outside the lab is carried
                conn.close()
                return
            try:
                upstream = (taken_or_reset(connect, echo_source_of(self.server), target) if echo is not None
                            else taken_or_reset(socket.create_connection, target, timeout=30))
            except OSError:
                conn.sendall(b"\x05\x04\x00\x01\x00\x00\x00\x00\x00\x00")  # host unreachable
                conn.close()
                return
            conn.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")  # success
            if upstream is None:
                conn.close()
                return
            self._relay(conn, upstream)
        except Exception:
            try:
                conn.close()
            except Exception:
                pass

    def _relay(self, a, b):
        try:
            while True:
                r, _, _ = select.select([a, b], [], [], 30)
                if not r:
                    break
                for s in r:
                    data = s.recv(65536)
                    if not data:
                        return
                    (b if s is a else a).sendall(data)
        finally:
            for s in (a, b):
                try:
                    s.close()
                except Exception:
                    pass

    #: As ``Gateway.exit_when_closed``.
    exit_when_closed: Optional[str] = None

    def close(self):
        self._stop = True
        self.exit_when_closed = declared_exit_of(self.server) or self.exit_when_closed       # a second close finds nothing declared any more
        forget_exit(self.server)
        try:
            self._srv.close()
        except Exception:
            pass
        self.guard.write_evidence({"accepted": [{"t": round(t, 3), "peer": peer} for t, peer in list(self.accepted)], "wall0": self.wall0})
