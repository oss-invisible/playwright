"""A DNS-over-HTTPS server and a SOCKS5 gateway that carries the DoH road, for tests that need a real wire.

Hermetic: loopback only, no DNS, no internet. Nothing here knows about the product.

What the core declares (core-19), for every session, is the DoH of Firefox at
``https://mozilla.cloudflare-dns.com/dns-query``, found with no DNS at the address ``network.trr.bootstrapAddr``
(162.159.61.4). A test does NOT impersonate that host: Firefox refuses a certificate override for an HSTS-preloaded or
pinned host (``mozilla.cloudflare-dns.com`` is one), so a self-signed certificate for it can never be accepted, whatever
``ignore_https_errors`` says. The test declares its own provider instead, through the core's ``extra_prefs`` overlay:
``network.trr.uri`` = ``https://doh.gateway.test/dns-query`` (a ``.test`` name, never preloaded) and
``network.trr.bootstrapAddr`` = ``192.0.2.53`` (TEST-NET-1, so nothing real is addressed). With a proxy the engine turns it on (``network.trr.mode`` 3, derived from the proxies it receives, never
written by the core), so every name the browser resolves goes to it; the DoH request is a channel like any other, so it
leaves THROUGH the proxy of the context of the lookup. A test of that needs three things this file builds:

* :class:`FakeDoh` - the DoH server. RFC 8484 (POST ``application/dns-message`` and GET ``?dns=base64url``) over TLS
  with a certificate for ``doh.gateway.test`` and ``127.0.0.1``, written by hand: the question is parsed from
  its labels and the answer is built byte by byte (header, the question copied, one A record, TTL 30). It answers
  HTTP/2 when the ``h2`` package is importable and ALPN selects it (Firefox's TRR speaks h2), HTTP/1.1 otherwise.
  Every query is recorded as ``(name, qtype, via)``.
* :class:`DohGateway` - a SOCKS5 gateway (the ``Gateway`` of ``_socks_servers``) whose CONNECT to the DoH address
  (``192.0.2.53:443``, or ``doh.gateway.test:443`` by name) is handed to the FakeDoh of the test, with the
  gateway's name as ``via``: it serves the DoH at both targets, and which of the two the engine uses is what
  :func:`doh_server_target` says; every other CONNECT to a loopback address is relayed for real. A NAME it receives is
  resolved the way a real proxy resolves it, with its resolver, which here is the zone of the FakeDoh and nothing else
  (:meth:`FakeDoh.address_of`, never the system resolver): a name that maps to a loopback address is relayed like that
  address, a name the zone does not know is refused (reply 4). It never reaches a non-loopback address: a CONNECT that
  asks for one is refused and recorded, so a test run cannot leak anything and cannot be mistaken for leaking.
* the DNS codec (:func:`parse_query`, :func:`build_response`), which the resolver trap of ``_leaks`` reuses.

``via`` answers "by which road did this query arrive": the name of the gateway that carried the CONNECT, or
``"direct"`` for a client that connected to the FakeDoh's own port.

The lab orders what happened by :func:`lab_event`, a counter, never by a clock: every answer of the FakeDoh and every CONNECT
a proxy of the lab receives takes the next number when it happens (an answer: before its bytes are written), so "the engine
named the destination only after the DoH had answered it" is a comparison of two integers (:func:`zone_name_problems`).
What the lab expects of the form of the road (:func:`expected_form`) and what the core put on the wire for it
(:func:`declared_forms_problems`) are read in this file, for every proxy double of the tests, and so is the form in which the engine reaches the DoH
server through it (:func:`doh_server_target`, :func:`doh_server_problems`).
"""
from __future__ import annotations

import base64
import datetime
import ipaddress
import itertools
import select
import socket
import ssl
import struct
import tempfile
import threading
import time
import weakref
from pathlib import Path
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple, Union
from urllib.parse import parse_qs, urlsplit

from _lab_echo import NoRoute, connect, is_destination, route
from _lab_pki import LAUNCH_EVENTS, LAUNCH_ROADS, LabCa
from _servers import LISTEN_QUEUE, taken_or_reset
from _socks_servers import EXIT, UNKNOWN_NAME_REASON, Gateway, WEB_NAME, WHOAMI4, WHOAMI6, _REQUEST, echo_source_of
from _tcp_nodelay import no_delay

try:  # the HTTP/2 side needs it; a test that wants h2 says pytest.importorskip("h2")
    import h2.config
    import h2.connection
    import h2.errors
    import h2.events
    import h2.exceptions
    H2_AVAILABLE = True
except ImportError:  # pragma: no cover - depends on the environment
    H2_AVAILABLE = False

#: The host name of the DoH the TEST declares (``network.trr.uri``) and the address it is found at without DNS
#: (``network.trr.bootstrapAddr``). Not the core's default provider: that host is HSTS-preloaded/pinned, so Firefox
#: refuses any certificate override for it and a fake could never be accepted. A ``.test`` name is on no preload list;
#: 192.0.2.0/24 is TEST-NET-1 (RFC 5737), reserved for documentation, so the address cannot reach anything real.
DOH_HOST = "doh.gateway.test"
DOH_BOOTSTRAP = "192.0.2.53"
DOH_PORT = 443
DOH_PATH = "/dns-query"
#: The two prefs that make a session use the FakeDoh as its provider (applied with ``extra_prefs``).
DOH_PROVIDER_PREFS = {"network.trr.uri": "https://%s%s" % (DOH_HOST, DOH_PATH),
                      "network.trr.bootstrapAddr": DOH_BOOTSTRAP}
#: The one time the engine gives the confirmation of the DoH of a road (read by ``StealthTRRWarm.cpp``; the product keeps Firefox's 6000 ms, the time Mozilla gives its own).
CONFIRMATION_TIMEOUT_PREF = "network.trr.confirmation_timeout_ms"
#: A confirmation that runs out leaves the road without DoH, and the first load goes to the proxy by NAME while the next attempt is in flight: the designed behaviour
#: (from engine 78 a navigation asks the DoH again, and its test comes with that engine). On a loaded runner 6000 ms can run out with a DoH that answers.
CONFIRMATION_TIMEOUT_UNDER_ANY_LOAD_MS = 20000


def provider_prefs_confirmed_under_any_load() -> Dict[str, object]:
    """``DOH_PROVIDER_PREFS`` with a confirmation the load of the runner cannot run out: for every session whose test asks for the form of the road by ADDRESS, so that
    its outcome answers for the product and not for the runner. A test that judges a slow or absent DoH keeps the value of the product."""
    return dict(DOH_PROVIDER_PREFS, **{CONFIRMATION_TIMEOUT_PREF: CONFIRMATION_TIMEOUT_UNDER_ANY_LOAD_MS})


#: Every CONNECT target the gateways hand to the FakeDoh.
DOH_TARGETS = frozenset({(DOH_BOOTSTRAP, DOH_PORT), (DOH_HOST, DOH_PORT)})

QTYPE_A, QTYPE_NS, QTYPE_AAAA, QTYPE_HTTPS = 1, 2, 28, 65
#: The pref that names the question a DoH is confirmed with, and the value Firefox gives it when nothing sets it (``pref("network.trr.confirmationNS", "example.com")``, modules/libpref/init/all.js:3274 of the
#: engine's source; read by ``TRRService::OnTRRPrefChange``, TRRService.cpp:395-398). A test that sets the pref says so with the ``prefs`` it launches with, and the name is read from there.
CONFIRMATION_NS_PREF, FIREFOX_CONFIRMATION_NS = "network.trr.confirmationNS", "example.com"
#: How many confirmations a context may put to its DoH: the question and its second attempt (TRRService.cpp:875, the confirmation of Mozilla, which asks an NS question and tries again once; ordine-doh-confirm-2.md, decision 6).
CONFIRMATION_ATTEMPTS = 2
RCODE_OK, RCODE_SERVFAIL, RCODE_NXDOMAIN, RCODE_REFUSED = 0, 2, 3, 5
DOH_TTL = 30
#: How long the answer of a held name (``FakeDoh.held_names``) is kept: a day, the longest a test outlives. The hold ends with the connection, never with this time (the client resets the stream, or closes the connection, and ``cancelled`` says so).
HELD_FOR = 24 * 3600.0
#: How long an h2 connection with no answer held and no activity is kept before the SERVER ends it (the default of ``FakeDoh.idle_s``).
SERVER_IDLE_S = 60.0

_LAB_EVENTS = itertools.count(1)


def lab_event() -> int:
    """The next number of the events of the lab. It orders what happened (an answer of the FakeDoh, a CONNECT at a proxy) by the
    order it happened in, never by a clock; ``next`` of an ``itertools.count`` is atomic."""
    return next(_LAB_EVENTS)

#: The name the connectivity check of Firefox asks the HTTPS record of. Firefox's pref ``network.connectivity-service.DNS_HTTPS.domain`` defaults to ``cloudflare-dns.com`` (``modules/libpref/init/all.js:3264``);
#: the connectivity service asks that name's HTTPS record (``NetworkConnectivityService::RecheckDNS``, ``netwerk/base/NetworkConnectivityService.cpp:355-398``, the HTTPS lookup at :390-395), and ``OnLookupComplete`` (same file, :328-352) sets ``DNS_HTTPS``
#: to NOT_AVAILABLE when the lookup fails. ``canUseHTTPSRRonNetwork`` (``netwerk/protocol/http/nsHttpChannel.cpp:1027``, the NOT_AVAILABLE test at :1062-1068) then stops the HTTPS-record lookup of every channel when the global TRR
#: mode is not 2 or 3 (ours: global mode 0, the engine applies mode 3 per proxy), so the speculative connection of the channel that waits for that record never opens. An NXDOMAIN or a REFUSED for that name is the lab's artifact:
#: a real network answers it with a record, so DNS_HTTPS is OK on a real network. Retail in this lab runs with global mode 3 and asks the record anyway.
CONNECTIVITY_CHECK_NAME = "cloudflare-dns.com"
#: The rdata of the HTTPS record ``1 . alpn=h3,h2``: SvcPriority 1, TargetName the root, one SvcParam, key 1 (alpn) with the value ``\x02h3\x02h2``.
CONNECTIVITY_CHECK_RDATA = struct.pack("!HB", 1, 0) + struct.pack("!HH", 1, 6) + b"\x02h3\x02h2"
#: The name the connectivity check asks the A and the AAAA of: ``network.connectivity-service.DNSv4.domain`` and ``DNSv6.domain`` (``modules/libpref/init/all.js:3262-3263``), looked up by ``RecheckDNS`` (``netwerk/base/NetworkConnectivityService.cpp``, the first two lookups of :355-398).
CONNECTIVITY_ADDRESS_NAME = "example.org"
#: What a resolver that stands for a real network answers to the questions of the connectivity check, by ``(name, type)``: the HTTPS record of the check name, and the A and the AAAA of the address name, as addresses of the
#: documentation ranges (RFC 5737 198.51.100.0/24, RFC 3849 2001:db8::/32): the check only asks them, nothing connects to them.
CONNECTIVITY_ANSWERS: Dict[Tuple[str, int], bytes] = {
    (CONNECTIVITY_CHECK_NAME, QTYPE_HTTPS): CONNECTIVITY_CHECK_RDATA,
    (CONNECTIVITY_ADDRESS_NAME, QTYPE_A): ipaddress.ip_address("198.51.100.81").packed,
    (CONNECTIVITY_ADDRESS_NAME, QTYPE_AAAA): ipaddress.ip_address("2001:db8::81").packed,
}


# --------------------------------------------------------------------------------------------------------- DNS codec
class Query(NamedTuple):
    ident: int
    flags: int
    name: str            # lower case, no trailing dot
    qtype: int
    qclass: int
    question: bytes      # the question section as it came, to be copied into the answer


def parse_query(msg: bytes) -> Query:
    """The first (and only) question of a DNS message. Raises ``ValueError`` on anything that is not one."""
    try:
        ident, flags, qdcount, _an, _ns, _ar = struct.unpack("!6H", msg[:12])
        if qdcount != 1:
            raise ValueError("expected one question, got %d" % qdcount)
        i, labels = 12, []
        while True:
            length = msg[i]
            i += 1
            if length == 0:
                break
            if length & 0xC0:
                raise ValueError("a compressed name in the question")
            labels.append(msg[i:i + length].decode("ascii"))
            i += length
        qtype, qclass = struct.unpack("!HH", msg[i:i + 4])  # struct.error when truncated
        i += 4
    except (IndexError, struct.error, UnicodeDecodeError) as exc:
        raise ValueError("not a DNS query: %s" % exc) from None
    return Query(ident, flags, ".".join(labels).lower(), qtype, qclass, msg[12:i])


def build_response(query: Query, rcode: int = RCODE_OK, answers: Tuple[Tuple[int, bytes], ...] = ()) -> bytes:
    """A response to ``query``: QR+RA, the RD bit copied, ``rcode``, the question copied, one record per
    ``(type, rdata)`` with the name as a pointer to the question and TTL 30."""
    flags = 0x8000 | (query.flags & 0x0100) | 0x0080 | (rcode & 0xF)
    out = struct.pack("!6H", query.ident, flags, 1, len(answers), 0, 0) + query.question
    for rtype, rdata in answers:
        out += struct.pack("!HHHIH", 0xC00C, rtype, 1, DOH_TTL, len(rdata)) + rdata
    return out


def encode_query(name: str, qtype: int = QTYPE_A, ident: int = 0) -> bytes:
    """A query message (RD set), the way a client builds it."""
    labels = b"".join(bytes([len(p)]) + p.encode("ascii") for p in name.rstrip(".").split(".") if p)
    return struct.pack("!6H", ident, 0x0100, 1, 0, 0, 0) + labels + b"\x00" + struct.pack("!HH", qtype, 1)


def addresses_of(value: Union[str, Sequence[str]]) -> Tuple[str, ...]:
    """The addresses a name of the zone has: the one of a value that is an address (the form every caller has always used), or all of a sequence of addresses (a name with an IPv4 and an IPv6 address: both stacks)."""
    return (value,) if isinstance(value, str) else tuple(value)


def answer_for(names: Dict[str, Union[str, Sequence[str]]], query: Query) -> bytes:
    """The response a zone made of ``names`` (name -> address, or name -> several addresses) gives: A for an IPv4 value, AAAA for an IPv6 one (every address of that family, in the order of the value),
    NOERROR with no answer for any other type of a known name, NXDOMAIN for an unknown name."""
    value = names.get(query.name)
    if value is None:
        return build_response(query, RCODE_NXDOMAIN)
    addresses = [ipaddress.ip_address(item) for item in addresses_of(value)]
    if query.qtype == QTYPE_A:
        return build_response(query, RCODE_OK, tuple((QTYPE_A, a.packed) for a in addresses if a.version == 4))
    if query.qtype == QTYPE_AAAA:
        return build_response(query, RCODE_OK, tuple((QTYPE_AAAA, a.packed) for a in addresses if a.version == 6))
    return build_response(query, RCODE_OK)


def confirmation_ns(prefs: Optional[Dict[str, object]] = None) -> str:
    """The name of the confirmation question: the value of ``network.trr.confirmationNS`` in ``prefs`` (the prefs the session was launched with), else the value Firefox gives the pref (``FIREFOX_CONFIRMATION_NS``)."""
    return str((prefs or {}).get(CONFIRMATION_NS_PREF, FIREFOX_CONFIRMATION_NS)).lower().rstrip(".")


def asked_outside(queries: Iterable[DohQuery], zone_names: Sequence[str], gateways: Sequence[str] = (), prefs: Optional[Dict[str, object]] = None) -> List[DohQuery]:
    """The ``queries`` whose name is none of ``zone_names`` nor a name under one of them (the question of the HTTPS record of a name is ``_<port>._https.<name>``, which ends with it): the questions of a context that is not the
    test's own. The ONE question admitted besides is the confirmation of the DoH that a context behind a proxy puts to it when it is made (the same question as Mozilla's, TRRService.cpp:875): type NS, the name of
    ``confirmation_ns(prefs)``, by a gateway of ``gateways`` (the gateways of the contexts of the test), at most ``CONFIRMATION_ATTEMPTS`` times for each gateway. Any other question, the confirmation by another road (``direct``,
    a gateway that is not the test's) and the third confirmation of a gateway are listed."""
    names = tuple(n.lower() for n in zone_names)
    confirmation, admitted, outside = confirmation_ns(prefs), {}, []
    for q in queries:
        if any(q.name == n or q.name.endswith("." + n) for n in names):
            continue
        if q.qtype == QTYPE_NS and q.name == confirmation and q.via in gateways and admitted.get(q.via, 0) < CONFIRMATION_ATTEMPTS:
            admitted[q.via] = admitted.get(q.via, 0) + 1
            continue
        outside.append(q)
    return outside


def wait_until(predicate: Callable[[], object], timeout: float, step: float = 0.05) -> bool:
    """True as soon as ``predicate()`` is truthy, False after ``timeout`` seconds."""
    deadline = time.monotonic() + timeout
    while True:
        if predicate():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(step)


# ------------------------------------------------------------------------------------------------------ certificate
#: The CA that signs the certificate of every ``FakeDoh``, one for the process (:func:`session_ca`), and the servers that still serve a leaf of it.
_SESSION_CA: Optional[LabCa] = None
_SESSION_CA_DIRECTORY: Optional[tempfile.TemporaryDirectory] = None
_SERVING_THE_SESSION_CA: "weakref.WeakSet" = weakref.WeakSet()
_LEAVES = itertools.count()


def session_ca() -> LabCa:
    """A real DoH provider has a certificate the browser trusts: the lab's is signed by this CA, which a launch behind a proxy finds in its
    profile (``_lab_pki.trust_on_proxied_launches``)."""
    global _SESSION_CA, _SESSION_CA_DIRECTORY
    if _SESSION_CA is None:
        _SESSION_CA_DIRECTORY = tempfile.TemporaryDirectory()
        _SESSION_CA = LabCa(Path(_SESSION_CA_DIRECTORY.name), "lab DoH CA")
    return _SESSION_CA


def session_ca_in_use() -> Optional[LabCa]:
    """The CA of the session while a ``FakeDoh`` that is open serves a leaf of it, else None."""
    return _SESSION_CA if len(_SERVING_THE_SESSION_CA) else None


def make_certificate(directory: Path, dns_names: Tuple[str, ...] = (DOH_HOST,),
                     ip_addresses: Tuple[str, ...] = ("127.0.0.1",)) -> Tuple[Path, Path]:
    """A self-signed certificate (EC P-256, 30 days) whose SAN covers ``dns_names`` and ``ip_addresses``.
    Returns (certificate path, key path), both PEM."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, dns_names[0] if dns_names else ip_addresses[0])])
    now = datetime.datetime.now(datetime.timezone.utc)
    san = [x509.DNSName(n) for n in dns_names] + [x509.IPAddress(ipaddress.ip_address(a)) for a in ip_addresses]
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = directory / "doh-cert.pem", directory / "doh-key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_path, key_path


_REASONS = {200: "OK", 400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed",
            415: "Unsupported Media Type", 503: "Service Unavailable"}


class DohQuery(NamedTuple):
    name: str
    qtype: int
    via: str


#: The ways :class:`FakeDoh` can refuse a query (``fail_first``). All three are failures of the lookup for Firefox's TRR:
#: ``close`` ends the exchange with no answer (an h2 stream reset, or a closed connection over HTTP/1.1): a failure of
#: the CHANNEL, the kind ``TRRService::ConfirmationContext::RecordTRRStatus`` counts (``NS_FAILED(channelStatus)``);
#: ``http503`` answers an HTTP error (``TRR_SERVER_RESPONSE_ERR``); ``servfail`` answers a well-formed DNS message with
#: rcode 2 (``TRR_RCODE_FAIL``).
FAILURE_KINDS = ("close", "http503", "servfail")
#: The ``outcome`` of a held answer that the client gave up before it was sent (``FakeDoh.cancelled``): an h2 stream the client reset, or a connection it closed, while the answer was held.
CANCELLED = "reset by the client before the answer"
#: The ``outcome`` of a held answer that was never sent because the SERVER ended the connection (``FakeDoh.drop`` or ``FakeDoh.close``) while it was held (``FakeDoh.server_closed``): not the client's doing, so never :data:`CANCELLED`.
SERVER_CLOSED = "closed by the server before the answer"


class DohAnswer(NamedTuple):
    """What the FakeDoh did with one query: ``outcome`` is ``"answered"`` or a failure kind, ``delay`` the seconds
    between the arrival of the query and the moment its answer (or its refusal) was sent."""
    name: str
    qtype: int
    via: str
    outcome: str
    delay: float


class _Reply(NamedTuple):
    status: int
    body: bytes
    content_type: str
    delay: float = 0.0
    close: bool = False      # no answer at all: reset the stream / close the connection
    record: Optional[Tuple[str, int, str, str]] = None   # (name, qtype, via, outcome), logged when it is sent


class FakeDoh:
    """A DoH server on 127.0.0.1 (its own port, ``via`` ``"direct"``) that also serves any socket a gateway hands it.

    ``names`` maps a name to the address it resolves to, or to a sequence of addresses (an IPv4 and an IPv6 one answer the A and the AAAA of the name); it can be changed while the server runs. ``h2=False`` makes
    it offer HTTP/1.1 only (the way to test that a client falls back), ``h2=True`` is the default when the ``h2``
    package is importable.
    """

    def __init__(self, names: Optional[Dict[str, str]] = None, *, h2: Optional[bool] = None,
                 delay_s: float = 0.0, delay_names: Optional[Dict[str, float]] = None,
                 delay_types: Optional[Dict[int, float]] = None,
                 fail_first: Optional[Dict[str, str]] = None, held_names: Optional[Set[str]] = None):
        self.names: Dict[str, Union[str, Sequence[str]]] = {k.lower(): v for k, v in (names or {}).items()}
        self.offers_h2 = H2_AVAILABLE if h2 is None else (h2 and H2_AVAILABLE)
        #: Latency of EVERY answer, in seconds (each response is held that long after its query arrived, not only the
        #: connection set-up); ``delay_names`` overrides it per name (a name or any name under it). Both can be changed
        #: while the server runs. Over h2 the answers are held independently, so the A and the AAAA of one lookup come
        #: back together after the delay, not one after the other.
        self.delay_s = delay_s
        self.delay_names: Dict[str, float] = {k.lower().rstrip("."): v for k, v in (delay_names or {}).items()}
        #: ``{type: seconds}``: the latency of every answer of that DNS type (65 is the HTTPS record), for every name, instead of the latency ``delay_names`` or ``delay_s`` gives it. A type not in
        #: it is held as before; empty by default. Can be changed while the server runs. The answers of the other types of the same lookup are not held by it (a record that comes late and an A that does not).
        self.delay_types: Dict[int, float] = dict(delay_types or {})
        #: The names (or any name under one) whose answers are NEVER sent: each query for them is held until its connection ends, and then it is in ``cancelled`` (the client gave it up) or in ``server_closed`` (the server ended the
        #: connection). A hold with no end of its own, for a test whose verdict is what the client does with a lookup it has been waiting for (a context closed under it), not how long it waited. Can be changed while the server runs.
        self.held_names: Set[str] = {k.lower().rstrip(".") for k in (held_names or ())}
        #: Seconds an h2 connection with no answer held and no activity is kept before the SERVER ends it (:data:`SERVER_IDLE_S`). A test whose verdict is who ends a connection, the client or the server, puts it out of
        #: reach: a connection the server ended after this time is a connection nobody asked to end. Read at every turn of the connection, so it can be changed while the server runs.
        self.idle_s: float = SERVER_IDLE_S
        #: ``{name: kind}`` (kind in :data:`FAILURE_KINDS`): the FIRST query of each type (A, AAAA...) for ``name`` is
        #: refused in that way; every later one is served as usual. Can be changed while the server runs.
        self.fail_first: Dict[str, str] = {k.lower().rstrip("."): v for k, v in (fail_first or {}).items()}
        #: A kind of FAILURE_KINDS that refuses EVERY query from now on, or None: a DoH that was well and is not any more.
        self.fail_all: Optional[str] = None
        for kind in self.fail_first.values():
            if kind not in FAILURE_KINDS:
                raise ValueError("unknown failure kind %r, expected one of %s" % (kind, FAILURE_KINDS))
        #: What was done with every query, in the order it was SENT (see :class:`DohAnswer`).
        self.answers: List[DohAnswer] = []
        #: Every held answer the client gave up before it was sent, in the order the server saw it (see :class:`DohAnswer`, ``outcome`` :data:`CANCELLED`, ``delay`` the seconds the answer had been held): over h2 a stream the
        #: client reset, or a connection it closed with answers still held. None is in ``answers``, ``sent`` or ``answer_events``: an answer that was never sent. Only the h2 hold is read (the HTTP/1.1 hold is one sleep).
        self.cancelled: List[DohAnswer] = []
        #: Every held answer that was never sent because the server ended the connection while it was held (:meth:`drop`, :meth:`close`), in the order the server saw it (see :class:`DohAnswer`, ``outcome`` :data:`SERVER_CLOSED`, ``delay`` the
        #: seconds the answer had been held). Apart from ``cancelled``: the client did not give these up. Like it, none is in ``answers``, ``sent`` or ``answer_events``, and only the h2 hold is read.
        self.server_closed: List[DohAnswer] = []
        #: A hook for a test that has to stop the h2 serving thread at a known point: called as ``h2_turn_hook(tls)`` in the serving thread at the start of every turn of the loop of an h2 connection, before it reads or sends anything. None by default (nothing is called).
        #: A hook that blocks keeps that connection still, with what the client sends piling up unread on the socket, until it returns.
        self.h2_turn_hook: Optional[Callable[[ssl.SSLSocket], None]] = None
        #: ``(name, type, outcome, time)`` of every answer, in the order it was SENT: ``time`` is ``time.perf_counter()`` at the moment the answer (or its refusal) was sent, the one clock the lab proxies and the h2
        #: site read (``sent_at`` finds one). ``answers`` keeps only the seconds an answer waited.
        self.sent: List[Tuple[str, int, str, float]] = []
        self._failed: Set[Tuple[str, int]] = set()
        #: ``(event, name, type, via, outcome)`` of every answer (or refusal), in the order it was SENT: ``event`` is :func:`lab_event` taken
        #: BEFORE its bytes are written, so a CONNECT that has a higher event came after the answer was on its way.
        self.answer_events: List[Tuple[int, str, int, str, str]] = []
        #: Every query, in order.
        self.queries: List[DohQuery] = []
        #: ``(name, type, time)`` of every query, in the order it arrived: ``time`` is ``time.perf_counter()`` when the query was read, before it is held or answered, on the clock of ``sent`` and of the lab proxies (:meth:`arrived_at`).
        self.arrivals: List[Tuple[str, int, float]] = []
        #: ``(name, type, time)`` of every question the client cancelled, on the same clock (``cancelled`` says how long it was held).
        self.cancelled_at: List[Tuple[str, int, float]] = []
        #: The same questions, in the same order, as (name, type, connection): ``connection`` is what the one that handed the
        #: socket to :meth:`serve` called it (the index of the control connection of the gateway that carried the CONNECT to this
        #: DoH; None for a socket nobody named). It says WHICH connection carried each question, exactly, with no guess from ports.
        self.question_connections: List[Tuple[str, int, Optional[int]]] = []
        #: ``(name, type, peer port)`` of every query that arrived at this server's own listener (via ``"direct"``), where nobody names the connection: the port is the one the other end of the connection left from, so a proxy that
        #: dialled it can say which of its tunnels carried the question (``_proxy_lab.LabProxy`` records it as ``upstream_port``). Questions that came through a gateway are not in it.
        self.direct_questions: List[Tuple[str, int, int]] = []
        #: ``(event, name, type, via, opened)`` of every query, in the order it arrived: ``event`` is :func:`lab_event` taken when the query was read, before it is held or answered, so it orders a query against an answer
        #: (``answer_events``), a CONNECT at a gateway (``DohGateway.connect_events``) and a moment of the test (a ``lab_event()`` it takes itself) by integers, never by a clock; ``opened`` is the :func:`lab_event` taken as
        #: the TLS connection that carried the query entered ``open_connections``. It is a field of the query and not a list of its own, so a query is judged against the connection it arrived on with no join.
        self.query_events: List[Tuple[int, str, int, str, int]] = []
        #: ``(event, via)`` of every TLS connection that ended (whoever ended it), in the order it ended: ``event`` is :func:`lab_event` taken as the connection leaves ``open_connections``, after the answers it still held
        #: were recorded as ``cancelled`` or ``server_closed``.
        self.closed_connections: List[Tuple[int, str]] = []
        self._local = threading.local()
        #: ``{name: rdata}``: the one HTTPS record (type 65) this server answers for a name, NOERROR, whether or not the name is in
        #: ``names``; every other query is answered as ``answer_for`` does. Can be changed while the server runs.
        self.https_records: Dict[str, bytes] = {}
        #: ``{(name, type): rdata}``: the one record this server answers for that name and that type, NOERROR, before ``https_records`` and before ``names``; every other query is
        #: answered as before. Empty by default. Can be changed while the server runs. A type 65 answered from here with data is in ``https_served`` as any other.
        self.records: Dict[Tuple[str, int], bytes] = {}
        #: The names for which this server answered a type 65 (HTTPS) query WITH DATA. It does so only for a name in
        #: ``https_records`` (empty by default): the retail Firefox reads h3 at its first visit when the DNS answer carries that
        #: record, so a test that expects h2 first (the h3 e2e) asserts that this stays empty, which holds as long as its
        #: FakeDoh has no ``https_records``, and says so if the server learns to serve one by another way.
        self.https_served: List[str] = []
        #: Every TLS connection served: (via, negotiated protocol).
        self.connections: List[Tuple[str, str]] = []
        #: The TLS handshakes that did not complete (a client that refused the certificate): (via, error).
        self.tls_failures: List[Tuple[str, str]] = []
        #: The handshakes refused because the client does not know the CA of the lab (the alert ``unknown_ca``): (:func:`lab_event`, via). It orders them against the CONNECTs a proxy recorded.
        self.unknown_ca: List[Tuple[int, str]] = []
        #: Every HTTP request that was not a well-formed DoH query: (via, method, target, status).
        self.bad_requests: List[Tuple[str, str, str, int]] = []
        self._lock = threading.Lock()
        #: Notified, with the lock held, at every change a test waits on: a query read, a connection opened or ended, a held answer given up (:meth:`wait_for_names`, :meth:`wait_until_closed`).
        self._changed = threading.Condition(self._lock)
        #: The connections the listener of this server accepted and that are still in service (counted from the accept, before the thread that serves one starts, to the end of its service): see :meth:`wait_closed`.
        self._in_service = 0
        self._service_ended = threading.Condition()
        self._open: List[Tuple[str, ssl.SSLSocket]] = []
        #: The connections the server itself is ending (:meth:`drop`), marked BEFORE the socket is shut: what ends a connection of this set is the server, never the client.
        self._dropped: Set[ssl.SSLSocket] = set()
        self._dir = tempfile.TemporaryDirectory()
        authority = session_ca()
        leaf, key = authority.leaf("doh-%d" % next(_LEAVES), [DOH_HOST], ["127.0.0.1"], None)
        self.certificate_path, self._key_path = Path(self._dir.name) / "doh-cert.pem", key
        #: The leaf, then the CA: a client that reads this file as its roots verifies the server.
        self.certificate_path.write_bytes(leaf.read_bytes() + authority.ca_pem.read_bytes())
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._context.load_cert_chain(str(self.certificate_path), str(self._key_path))
        self._context.set_alpn_protocols(["h2", "http/1.1"] if self.offers_h2 else ["http/1.1"])
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(LISTEN_QUEUE)
        self.port: int = self._listener.getsockname()[1]
        self._closed = False
        threading.Thread(target=self._accept, daemon=True).start()
        _SERVING_THE_SESSION_CA.add(self)

    def use_certificate(self, certificate: Path, key: Path) -> None:
        """Serve this certificate from now on (new connections): a test whose session must TRUST the DoH by its profile, not through
        ``ignore_https_errors`` (which would also switch off the check the test is about), has a CA of its own sign it."""
        self._context.load_cert_chain(str(certificate), str(key))
        self.certificate_path, self._key_path = Path(certificate), Path(key)
        _SERVING_THE_SESSION_CA.discard(self)

    # --- what a test reads ------------------------------------------------------------------------------------
    def queries_for(self, name: str, qtype: Optional[int] = None) -> List[DohQuery]:
        name = name.lower().rstrip(".")
        with self._lock:
            return [q for q in self.queries if q.name == name and (qtype is None or q.qtype == qtype)]

    def arrived_at(self, name: str, qtype: Optional[int] = None) -> List[float]:
        """The ``time.perf_counter()`` at which each query for ``name`` (of ``qtype`` when given) arrived, in the order it arrived, whether it was answered, cancelled or is still held: the instants of the questions of a lookup, which
        ``sent_at`` (the instant of an answer, only once it was sent) cannot say."""
        name = name.lower().rstrip(".")
        with self._lock:
            return [at for asked, kind, at in self.arrivals if asked == name and (qtype is None or kind == qtype)]

    def vias_of(self, name: str, qtype: Optional[int] = None) -> Set[str]:
        """The set of roads (gateway names) a name was asked by."""
        return {q.via for q in self.queries_for(name, qtype)}

    def sent_at(self, name: str, qtype: int) -> Optional[float]:
        """The ``time.perf_counter()`` at which the first answer of ``qtype`` for ``name`` was sent (an answer, not a refusal), None when none was sent yet."""
        name = name.lower().rstrip(".")
        with self._lock:
            for asked, kind, outcome, at in self.sent:
                if asked == name and kind == qtype and outcome == "answered":
                    return at
        return None

    def address_of(self, name: str) -> Optional[str]:
        """The address ``name`` has in the zone (``names``), or None. The ONE table of names of the lab: the proxies that resolve a name
        they receive resolve it with this and with nothing else (never a second table, never the system resolver)."""
        with self._lock:
            value = self.names.get(name.lower().rstrip("."))
        return None if value is None else addresses_of(value)[0]

    def answered_before(self, name: str, via: str, event: int) -> bool:
        """True when an A answer for ``name`` was sent by way of ``via`` with an event lower than ``event``."""
        return self.first_answer_event(name, via, event) is not None

    def first_answer_event(self, name: str, via: str, before: Optional[int] = None) -> Optional[int]:
        """The lowest event of an A answer (outcome ``answered``) for ``name`` by way of ``via``, only below ``before`` when given; None when none."""
        name = name.lower().rstrip(".")
        with self._lock:
            found = [e for e, n, t, v, o in self.answer_events
                     if n == name and t == QTYPE_A and v == via and o == "answered" and (before is None or e < before)]
        return min(found) if found else None

    def cancelled_for(self, name: str, qtype: Optional[int] = None) -> List[DohAnswer]:
        """The answers for ``name`` (of ``qtype`` when given) that the client gave up while they were held (:data:`CANCELLED`), in the order the server saw it.

        What it says stays true when a later attempt for the same name is answered: the entry is the history of that held answer (the client reset it, or closed the connection with it held), not the state of the name, so a retry that gets its answer
        leaves it there and is in ``answers_for`` besides. A connection the server ended (:meth:`drop`, :meth:`close`) is not counted here: it is in :meth:`closed_by_server_for`."""
        name = name.lower().rstrip(".")
        with self._lock:
            return [a for a in self.cancelled if a.name == name and (qtype is None or a.qtype == qtype)]

    def closed_by_server_for(self, name: str, qtype: Optional[int] = None) -> List[DohAnswer]:
        """The answers for ``name`` (of ``qtype`` when given) that were held when the server ended the connection (:data:`SERVER_CLOSED`: :meth:`drop` or :meth:`close`), in the order the server saw it. Never in :meth:`cancelled_for`."""
        name = name.lower().rstrip(".")
        with self._lock:
            return [a for a in self.server_closed if a.name == name and (qtype is None or a.qtype == qtype)]

    def answers_for(self, name: str, qtype: Optional[int] = None) -> List[DohAnswer]:
        name = name.lower().rstrip(".")
        with self._lock:
            return [a for a in self.answers if a.name == name and (qtype is None or a.qtype == qtype)]

    def certificate_refusals(self) -> List[Tuple[str, str]]:
        """The failed handshakes in which the client REFUSED the certificate: a TLS alert (unknown CA, bad certificate...).

        Not every failed handshake is one. A client that drops a connection before the handshake ends (a speculative or a
        duplicate DoH connection the browser abandons) fails it too, and says nothing about the certificate: on Windows as
        ConnectionAbortedError [WinError 10053], elsewhere as a reset or an end of file. Only a refusal means that a lookup
        of a context without the certificate exception reached the DoH. Windows census of 12/11 (run 43333574229): a
        ConnectionAbortedError through the gateway of a context that HAS the exception was read as such a lookup.
        """
        with self._lock:
            return [(via, error) for via, error in self.tls_failures
                    if "ALERT" in error.upper() or "CERTIFICATE" in error.upper()]

    def queries_after(self, index: int) -> List[DohQuery]:
        """The queries from the ``index``-th on (``len(queries)`` read before a browser starts is the ``index`` of the questions it asks), in the order they came."""
        with self._lock:
            return list(self.queries[index:])

    def wait_closed(self, guard_s: float) -> bool:
        """True when no connection the listener of this server accepted is in service any more; it waits for the end of the last one, at most ``guard_s`` seconds (the deadline of a failure, never a measure: a healthy
        wait ends at the event, the end of the service of the last connection). False when the guard ended it first: a connection is still served and the questions it carries are not all in ``queries`` yet, so a
        caller that counts the questions of a browser that ended says ``blocked`` and reads no count. A socket a gateway hands to :meth:`serve` is not counted (the gateway has it); the connections the listener accepts are, and a
        proxy of the lab that ends a CONNECT at this server (``LabProxy.serve_hosts``) dials the listener."""
        with self._service_ended:
            return self._service_ended.wait_for(lambda: self._in_service == 0, timeout=guard_s)

    def seen_names(self) -> List[str]:
        with self._lock:
            return sorted({q.name for q in self.queries})

    def alpn_of(self, via: str) -> Set[str]:
        with self._lock:
            return {proto for v, proto in self.connections if v == via}

    def open_connections(self, via: str) -> List[str]:
        """The roads of the TLS connections that arrived by ``via`` and are still open (one entry each, ``via`` repeated): empty when every one of them has ended."""
        with self._lock:
            return [v for v, _s in self._open if v == via]

    def _queries_under(self, via: str, name: str) -> List[Tuple[int, str, int, str, int]]:
        """The entries of :attr:`query_events` that arrived by ``via`` for ``name`` or a name under it (the record of its HTTPS service is asked under ``_port._https.name``). The caller holds the lock."""
        name = name.lower().rstrip(".")
        return [q for q in self.query_events if q[3] == via and (q[1] == name or q[1].endswith("." + name))]

    def queries_under(self, via: str, name: str) -> List[Tuple[int, str, int, str, int]]:
        """What :meth:`_queries_under` lists, a copy taken under the lock."""
        with self._lock:
            return self._queries_under(via, name)

    def wait_for_names(self, via: str, names: List[str], seconds: float) -> bool:
        """Until a query has arrived by ``via`` for EACH of ``names`` (for the name or a name under it), notified by the arrival of each query; False when ``seconds`` pass first (a guard against a lookup that never comes, not a measure)."""
        with self._changed:
            return self._changed.wait_for(lambda: all(self._queries_under(via, name) for name in names), seconds)

    def wait_until_closed(self, via: str, seconds: float) -> bool:
        """Until no TLS connection that arrived by ``via`` is open, notified by the end of each one (and at once when none is open); False when ``seconds`` pass first (a guard against a connection that is never closed, not a measure)."""
        with self._changed:
            return self._changed.wait_for(lambda: not any(v == via for v, _s in self._open), seconds)

    def last_closed_event(self, via: str) -> Optional[int]:
        """The :func:`lab_event` of the end of the last TLS connection that arrived by ``via`` and ended (:attr:`closed_connections`); None when none has ended. After :meth:`wait_until_closed` returned True it is the end of
        the last connection of the road."""
        with self._lock:
            return max((e for e, v in self.closed_connections if v == via), default=None)

    # --- serving ----------------------------------------------------------------------------------------------
    def _accept(self) -> None:
        while not self._closed:
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            with self._service_ended:       # counted before the thread starts, so that a wait that begins between the accept and the thread finds it
                self._in_service += 1
            try:
                threading.Thread(target=self._serve_counted, args=(conn,), daemon=True).start()
            except BaseException:
                self._service_over()
                raise

    def _serve_counted(self, conn: socket.socket) -> None:
        try:
            self.serve(conn, "direct")
        finally:
            self._service_over()

    def _service_over(self) -> None:
        with self._service_ended:
            self._in_service -= 1
            self._service_ended.notify_all()

    def serve(self, sock: socket.socket, via: str, connection: Optional[int] = None) -> None:
        """Serve one connection (TLS first) that arrived by ``via``, named ``connection`` by whoever hands it over (see
        :attr:`question_connections`). Blocks until it ends, and closes ``sock``."""
        self._local.connection = connection
        self._local.peer = None
        try:
            if via == "direct":
                self._local.peer = sock.getpeername()[1]
            no_delay(sock)      # a DoH server answers small records back to back: no Nagle stall (see _tcp_nodelay)
            sock.settimeout(60)
            tls = self._context.wrap_socket(sock, server_side=True)
        except (ssl.SSLError, OSError) as exc:
            with self._lock:
                self.tls_failures.append((via, "%s: %s" % (type(exc).__name__, exc)))
                if "UNKNOWN_CA" in str(exc).upper():
                    self.unknown_ca.append((lab_event(), via))
            try:
                sock.close()
            except OSError:
                pass
            return
        protocol = tls.selected_alpn_protocol() or "http/1.1"
        with self._lock:
            self._local.opened = lab_event()      # the event of this connection entering `_open`: every query it carries records it (`query_events`)
            self.connections.append((via, protocol))
            self._open.append((via, tls))
            self._changed.notify_all()
        try:
            if protocol == "h2":
                self._serve_h2(tls, via)
            else:
                self._serve_h1(tls, via)
        except (OSError, ssl.SSLError, ValueError, KeyError):
            pass
        except Exception as exc:  # noqa: BLE001 - an h2 protocol error ends the connection like a reset
            if not (H2_AVAILABLE and isinstance(exc, h2.exceptions.H2Error)):
                raise
        finally:
            with self._lock:
                self._open = [(v, s) for v, s in self._open if s is not tls]
                self._dropped.discard(tls)
                self.closed_connections.append((lab_event(), via))
                self._changed.notify_all()
            try:
                tls.close()
            except OSError:
                pass

    def drop(self, via: Optional[str] = None) -> int:
        """Close every open connection that arrived by ``via`` (all of them when None). Returns how many."""
        with self._lock:
            victims = [s for v, s in self._open if via is None or v == via]
            self._dropped.update(victims)
        for s in victims:
            for action in (lambda *, s=s: s.shutdown(socket.SHUT_RDWR), s.close):
                try:
                    action()
                except OSError:
                    pass
        return len(victims)

    def _delay_of(self, name: str, qtype: Optional[int] = None) -> float:
        if any(name == key or name.endswith("." + key) for key in self.held_names):
            return HELD_FOR
        if qtype is not None and qtype in self.delay_types:
            return self.delay_types[qtype]
        for key, seconds in self.delay_names.items():
            if name == key or name.endswith("." + key):
                return seconds
        return self.delay_s

    def _record(self, record: Optional[Tuple[str, int, str, str]], received: float) -> None:
        """Log that an answer is being sent now (``received`` is the time its query arrived on ``time.perf_counter``). Both servers
        call it BEFORE the bytes are written, and the event of the answer is taken here, so it is lower than that of anything the
        client does with the answer."""
        if record is not None:
            now = time.perf_counter()
            with self._lock:
                self.answer_events.append((lab_event(), record[0], record[1], record[2], record[3]))
                self.answers.append(DohAnswer(*record, now - received))
                self.sent.append((record[0], record[1], record[3], now))

    def _record_cancelled(self, reply: _Reply, received: float) -> None:
        """Log that the answer ``reply`` was given up by the client while it was held (``received`` is the time its query arrived on ``time.perf_counter``)."""
        if reply.record is not None:
            name, qtype, via, _outcome = reply.record
            with self._lock:
                self.cancelled.append(DohAnswer(name, qtype, via, CANCELLED, time.perf_counter() - received))
                self.cancelled_at.append((name, qtype, time.perf_counter()))
                self._changed.notify_all()

    def _record_server_closed(self, reply: _Reply, received: float) -> None:
        """Log that the answer ``reply`` was held when the server ended the connection (``received`` is the time its query arrived on ``time.perf_counter``)."""
        if reply.record is not None:
            name, qtype, via, _outcome = reply.record
            with self._lock:
                self.server_closed.append(DohAnswer(name, qtype, via, SERVER_CLOSED, time.perf_counter() - received))
                self._changed.notify_all()

    def _answer(self, via: str, method: str, target: str, content_type: str, body: bytes) -> _Reply:
        """What to send for one HTTP request, recording the DNS query it carries."""
        def bad(status: int) -> _Reply:
            with self._lock:
                self.bad_requests.append((via, method, target, status))
            return _Reply(status, b"", "text/plain")

        split = urlsplit(target)
        if split.path != DOH_PATH:
            return bad(404)
        if method == "POST":
            if content_type.split(";")[0].strip().lower() != "application/dns-message":
                return bad(415)
            message = body
        elif method == "GET":
            values = parse_qs(split.query).get("dns")
            if not values:
                return bad(400)
            try:
                message = base64.urlsafe_b64decode(values[0] + "=" * (-len(values[0]) % 4))
            except ValueError:
                return bad(400)
        else:
            return bad(405)
        try:
            query = parse_query(message)
        except ValueError:
            return bad(400)
        with self._lock:
            self.queries.append(DohQuery(query.name, query.qtype, via))
            self.arrivals.append((query.name, query.qtype, time.perf_counter()))
            self.query_events.append((lab_event(), query.name, query.qtype, via, getattr(self._local, "opened", 0)))
            self._changed.notify_all()
            self.question_connections.append((query.name, query.qtype, getattr(self._local, "connection", None)))
            if getattr(self._local, "peer", None) is not None:
                self.direct_questions.append((query.name, query.qtype, self._local.peer))
            names = dict(self.names)
            record_rdata = self.records.get((query.name, query.qtype))
            https_rdata = self.https_records.get(query.name) if query.qtype == QTYPE_HTTPS else None
            kind = self.fail_first.get(query.name)
            if kind is not None and (query.name, query.qtype) in self._failed:
                kind = None
            elif kind is not None:
                self._failed.add((query.name, query.qtype))
            kind = self.fail_all or kind
        delay = self._delay_of(query.name, query.qtype)
        record = (query.name, query.qtype, via, kind or "answered")
        if kind == "close":
            return _Reply(0, b"", "", delay, True, record)
        if kind == "http503":
            return _Reply(503, b"", "text/plain", delay, False, record)
        if kind == "servfail":
            return _Reply(200, build_response(query, RCODE_SERVFAIL), "application/dns-message", delay, False, record)
        if record_rdata is not None:
            message = build_response(query, RCODE_OK, ((query.qtype, record_rdata),))
        elif https_rdata is not None:
            message = build_response(query, RCODE_OK, ((QTYPE_HTTPS, https_rdata),))
        else:
            message = answer_for(names, query)
        if query.qtype == QTYPE_HTTPS and struct.unpack("!H", message[6:8])[0] > 0:
            with self._lock:
                self.https_served.append(query.name)
        return _Reply(200, message, "application/dns-message", delay, False, record)

    def _serve_h1(self, tls: ssl.SSLSocket, via: str) -> None:
        buffer = b""
        while True:
            while b"\r\n\r\n" not in buffer:
                chunk = tls.recv(65536)
                if not chunk:
                    return
                buffer += chunk
            head, _, buffer = buffer.partition(b"\r\n\r\n")
            lines = head.decode("latin-1").split("\r\n")
            method, target, _version = lines[0].split(" ", 2)
            headers = {}
            for line in lines[1:]:
                key, _, value = line.partition(":")
                headers[key.strip().lower()] = value.strip()
            length = int(headers.get("content-length", "0"))
            while len(buffer) < length:
                chunk = tls.recv(65536)
                if not chunk:
                    return
                buffer += chunk
            body, buffer = buffer[:length], buffer[length:]
            received = time.perf_counter()
            reply = self._answer(via, method, target, headers.get("content-type", ""), body)
            if reply.delay:
                time.sleep(reply.delay)
            self._record(reply.record, received)
            if reply.close:
                return
            status, payload, content_type = reply.status, reply.body, reply.content_type
            close = headers.get("connection", "").lower() == "close"
            tls.sendall(("HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nCache-Control: max-age=%d\r\n"
                         "%s\r\n" % (status, _REASONS.get(status, "Status"), content_type, len(payload), DOH_TTL,
                                     "Connection: close\r\n" if close else "")).encode("latin-1") + payload)
            if close:
                return

    def _serve_h2(self, tls: ssl.SSLSocket, via: str) -> None:
        connection = h2.connection.H2Connection(
            config=h2.config.H2Configuration(client_side=False, header_encoding="utf-8"))
        connection.initiate_connection()
        tls.sendall(connection.data_to_send())
        streams: Dict[int, dict] = {}
        #: Answers being held back: (due time, stream id, reply, time the query arrived, all on ``time.perf_counter``). One thread
        #: reads, holds and writes, so the TLS socket never has a reader and a writer at once, and the answers of one
        #: connection are held independently of each other (the A and the AAAA of a lookup both wait ``delay``).
        held: List[Tuple[float, int, _Reply, float]] = []
        tls.settimeout(0.05)
        last_activity = time.perf_counter()

        def send(stream_id: int, reply: _Reply, received: float) -> None:
            self._record(reply.record, received)
            try:
                if reply.close:
                    connection.reset_stream(stream_id, error_code=h2.errors.ErrorCodes.INTERNAL_ERROR)
                else:
                    connection.send_headers(stream_id, [
                        (":status", str(reply.status)), ("content-type", reply.content_type),
                        ("content-length", str(len(reply.body))), ("cache-control", "max-age=%d" % DOH_TTL)])
                    connection.send_data(stream_id, reply.body, end_stream=True)
            except h2.exceptions.H2Error:  # the client reset the stream while its answer was held
                pass

        def take(data: bytes) -> bool:
            """Treat what the client sent. False when the connection is over (the client ended it)."""
            for event in connection.receive_data(data):
                if isinstance(event, h2.events.RequestReceived):
                    streams[event.stream_id] = {"headers": dict(event.headers), "body": b""}
                elif isinstance(event, h2.events.DataReceived):
                    streams[event.stream_id]["body"] += event.data
                    connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                elif isinstance(event, h2.events.StreamEnded):
                    request = streams.pop(event.stream_id)
                    headers = request["headers"]
                    received = time.perf_counter()
                    reply = self._answer(
                        via, headers.get(":method", ""), headers.get(":path", ""),
                        headers.get("content-type", ""), request["body"])
                    if reply.delay:
                        held.append((received + reply.delay, event.stream_id, reply, received))
                    else:
                        send(event.stream_id, reply, received)
                elif isinstance(event, h2.events.StreamReset):
                    streams.pop(event.stream_id, None)
                    for item in [h for h in held if h[1] == event.stream_id]:
                        held.remove(item)
                        self._record_cancelled(item[2], item[3])
                elif isinstance(event, h2.events.ConnectionTerminated):
                    return False
            return True

        try:
            while True:
                hook = self.h2_turn_hook
                if hook is not None:
                    hook(tls)
                # What the client already sent is read and treated FIRST (a reset of a held stream included), and only then is a due answer sent: the
                # thread may have been kept off the CPU past the due time of an answer while the client reset its stream, and that answer was never
                # sent to a client that still waited for it. The wait for more is the same 0.05 s as ever, so a held answer leaves at its due time
                # at the latest one turn later, as it did when the due answers were sent before the read.
                try:
                    data = tls.recv(65536)
                except (socket.timeout, ssl.SSLWantReadError):
                    data = None
                    if not held and time.perf_counter() - last_activity > self.idle_s:
                        return
                if data is not None:
                    if not data:
                        return
                    last_activity = time.perf_counter()
                    if not take(data):
                        return
                    while tls.pending() or select.select([tls], [], [], 0)[0]:      # everything that is already on the socket, not one read of it
                        try:
                            data = tls.recv(65536)
                        except (socket.timeout, ssl.SSLWantReadError):
                            break
                        if not data:
                            return
                        if not take(data):
                            return
                now = time.perf_counter()
                for item in [h for h in held if h[0] <= now]:
                    held.remove(item)
                    send(item[1], item[2], item[3])
                pending = connection.data_to_send()
                if pending:
                    tls.sendall(pending)
        finally:      # the connection ended with answers still held: the client gave them up, or the server ended the connection
            with self._lock:
                by_server = tls in self._dropped
            for item in held:
                (self._record_server_closed if by_server else self._record_cancelled)(item[2], item[3])

    def close(self) -> None:
        self._closed = True
        _SERVING_THE_SESSION_CA.discard(self)
        try:
            self._listener.close()
        except OSError:
            pass
        self.drop()
        try:
            self._dir.cleanup()
        except OSError:
            pass

    def __enter__(self) -> "FakeDoh":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def refused_handshake(address: Tuple[str, int], context: ssl.SSLContext, server_hostname: str, timeout: float = 30) -> ssl.SSLError:
    """A client of ``context`` that refuses the certificate of the server at ``address``, and ends the connection in
    order; returns the refusal. The certificate is refused with the rest of the server's flight still unread, and a socket
    closed with unread bytes sends a reset, not a FIN: on Windows the reset discards the alert waiting at the server, which
    then records a reset connection and no refusal of its CA. So after the alert the client closes its writing side,
    reads to the end and only then closes."""
    raw = socket.create_connection(address, timeout=timeout)
    tls = context.wrap_socket(raw, server_hostname=server_hostname, do_handshake_on_connect=False)
    try:
        try:
            tls.do_handshake()
        except ssl.SSLError as refusal:
            tls.shutdown(socket.SHUT_WR)      # drops the TLS object: what follows is read off the socket as it is
            while tls.recv(65536):
                pass
            return refusal
        raise AssertionError("the client accepted the certificate of %s:%d" % address)
    finally:
        tls.close()


# --------------------------------------------------------------------------------------------------------- relaying
def pump(source: socket.socket, sink: socket.socket, delay: float = 0.0) -> None:
    """Copy bytes from ``source`` to ``sink`` until either ends, then shut both. ``delay`` seconds wait before each
    chunk is forwarded (a gateway that is far away)."""
    try:
        while True:
            data = source.recv(65536)
            if not data:
                break
            if delay:
                time.sleep(delay)
            sink.sendall(data)
    except OSError:
        pass
    finally:
        for s in (source, sink):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def relay(a: socket.socket, b: socket.socket, delay: float = 0.0) -> None:
    """Carry bytes both ways between two connected sockets until one ends. Blocks."""
    a.settimeout(None)
    b.settimeout(None)
    thread = threading.Thread(target=pump, args=(b, a, delay), daemon=True)
    thread.start()
    pump(a, b, delay)
    thread.join(timeout=2)


def is_loopback(host: str) -> bool:
    """True for a loopback ADDRESS. A name is never loopback by itself: a proxy of the lab resolves it with ``FakeDoh.address_of`` first."""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class DohGateway(Gateway):
    """A SOCKS5 gateway of ``_socks_servers`` that carries the DoH road to a :class:`FakeDoh`.

    * CONNECT to ``DOH_TARGETS`` is served by ``doh`` with ``via=name``;
    * CONNECT to a loopback address is relayed for real (the pages and the echo servers of a test);
    * CONNECT to a NAME is resolved with the zone of the FakeDoh, as a real proxy resolves with its resolver: a name that maps to a
      loopback address is relayed like that address (:attr:`connects` keeps the name as it was received), a name the zone does not know is
      refused with reply 4 "host unreachable" (what a real proxy answers when its resolver has no answer), a name that maps past
      loopback is refused with reply 2 "not allowed";
    * the egress endpoints of the base class (``api.ipify.org:80``) keep working;
    * any other CONNECT (an address past loopback) is refused (reply 2) and listed in :attr:`refused` (and in ``guard``, the record every
      gateway of ``_socks_servers`` writes under ``$RUNNER_TEMP/invpw-evidence/``): the gateway never reaches past the loopback and
      never asks any resolver but the zone. Its UDP relay is the base one: only the lab's, the rest dropped and recorded.

    :attr:`connects` (inherited) lists EVERY CONNECT target in order, and :attr:`connect_events` the same with the :func:`lab_event` of each, taken
    as soon as the request is read. ``("page-a.test", 80)`` in :attr:`connects` is not a fault by itself: the engine names the destination to a
    proxy whose road is not measured, as a retail Firefox does, and only after the DoH answered it (:func:`zone_name_problems`). :attr:`credentials_seen` lists every
    username/password offered, ``first_connection_delay`` holds the first accepted connection that many seconds
    before it is answered (a gateway that is slow to say hello), ``doh_connect_delay`` holds the reply to every CONNECT to the DoH that many seconds (a road that is slow only to open a connection to the DoH), and :meth:`kill` makes the gateway dead: the port
    refuses, and every open tunnel is closed.

    It carries nothing past loopback, so the question of the exit cannot leave through it (``forwards_for_real`` is False: it declares
    no exit of its own, and a gateway nobody declared one for refuses that question). A test that declares the exit of this gateway
    (``_socks_servers.declare_exit(gateway.server, exit_ip)``, and ``forget_exit`` after, which ``close`` does too) has the question of the exit
    carried to the echo of the lab (``_lab_echo``) from the source address of the declaration, which answers that exit: the CONNECT of the question
    is judged as any destination (the guard of the lab, on the echo it would go to) and is not refused as a destination past loopback.
    """

    forwards_for_real = False

    def __init__(self, name: str, doh: FakeDoh, *, user: Optional[str] = None, password: Optional[str] = None,
                 first_connection_delay: float = 0.0, doh_connect_delay: float = 0.0, **gateway: object):
        # ``gateway`` goes to the base Gateway as it is (``udp="relay"``, ``relay_host``, ``rtt_ms``, ``exit_host``,
        # ``tcp_exit``, ``udp_exit``, ``tcp_data_delay``): a road with UDP is this same class, not another gateway.
        # State first: the base constructor starts the accept thread.
        self.name = name
        self.doh = doh
        self.first_connection_delay = first_connection_delay
        self.doh_connect_delay = doh_connect_delay
        #: Every (username, password) a client offered.
        self.credentials_seen: List[Tuple[str, str]] = []
        #: Every CONNECT that was refused: (host, port).
        self.refused: List[Tuple[str, int]] = []
        #: ``(event, host, port)`` of every CONNECT, in the order the requests were read; the event is :func:`lab_event`, taken before any reply.
        self.connect_events: List[Tuple[int, str, int]] = []
        #: ``(time.perf_counter(), host, port)`` of every CONNECT, on the clock of ``FakeDoh.sent`` (for the message of a red test).
        self.connect_times: List[Tuple[float, str, int]] = []
        #: How many connections were accepted, and the monotonic time of each.
        self.accepted_at: List[float] = []
        self.killed = False
        self._live: List[socket.socket] = []
        self._live_lock = threading.Lock()
        options = dict(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT, resolver=doh.address_of)
        options.update(gateway)
        super().__init__(user=user, password=password, **options)

    # --- accepting, and the slow first hello ---------------------------------------------------------------------
    def _handle(self, c: socket.socket) -> None:
        with self._live_lock:
            self.accepted_at.append(time.monotonic())
            first = len(self.accepted_at) == 1
            self._live.append(c)
        if first and self.first_connection_delay:
            time.sleep(self.first_connection_delay)
        super()._handle(c)

    def _greet(self, c: socket.socket) -> bool:
        """The base negotiation, recording the credentials a client sent."""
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
            offered = (_recv_exact(c, _recv_exact(c, 1)[0]).decode("utf-8", "replace"),
                       _recv_exact(c, _recv_exact(c, 1)[0]).decode("utf-8", "replace"))
            self.credentials_seen.append(offered)
            ok = offered == (self.user, self.password)
            self._send(c, b"\x01" + (b"\x00" if ok else b"\x01"))
            return ok
        self._send(c, b"\x05\x00" if 0 in methods else b"\x05\x02")
        if 0 not in methods:  # a client that only offers user/password: accept any
            _recv_exact(c, 1)
            offered = (_recv_exact(c, _recv_exact(c, 1)[0]).decode("utf-8", "replace"),
                       _recv_exact(c, _recv_exact(c, 1)[0]).decode("utf-8", "replace"))
            self.credentials_seen.append(offered)
            self._send(c, b"\x01\x00")
        return True

    # --- CONNECT ---------------------------------------------------------------------------------------------------
    def _connect(self, c: socket.socket, host: str, port: int) -> None:
        self.connect_events.append((lab_event(), host, port))
        self.connect_times.append((time.perf_counter(), host, port))
        if (host, port) in DOH_TARGETS:
            self.connects.append((host, port))
            if self.doh_connect_delay:
                time.sleep(self.doh_connect_delay)
            self._send(c, self._reply(0))
            connection = getattr(self._local, "index", None)     # the control connection that carries this tunnel: said to the DoH
            if self.tcp_data_delay and self.rtt:   # a far gateway: every chunk of the tunnel waits half the round trip
                near, far = socket.socketpair()
                threading.Thread(target=self.doh.serve, args=(far, self.name, connection), daemon=True).start()
                try:
                    relay(c, near, self.rtt / 2)
                finally:
                    near.close()
                return
            self.doh.serve(c, self.name, connection)
            return
        if (host, port) in (WHOAMI4, WHOAMI6, (WEB_NAME, 80)):
            super()._connect(c, host, port)
            return
        try:
            echo = self._echo_route(host, port)
        except NoRoute:
            self.connects.append((host, port))
            self._send(c, self._reply(4))      # host unreachable: an echo of IPv6 and the exit declared for this gateway has no IPv6
            return
        if echo is not None:
            self._carry_the_question(c, host, port, echo)
            return
        target = host
        if not _is_address(host):      # a name: resolved as a real proxy resolves it, with the zone of the FakeDoh and nothing else
            target = self.doh.address_of(host)
            if target is None:
                self.connects.append((host, port))
                self.refused.append((host, port))
                self.guard.refuse(host, port, getattr(_REQUEST, "atyp", 3), "tcp", reason=UNKNOWN_NAME_REASON)
                self._send(c, self._reply(4))
                return
        if not is_loopback(target):
            self.connects.append((host, port))
            self.refused.append((host, port))
            reason = ("past loopback: the DoH gateway carries only loopback (besides the DoH, the exit questions and the web name it answers)"
                      if target == host else
                      "past loopback: the name %s resolves to %s, and the DoH gateway carries only loopback (besides the DoH, the exit questions and the web name it answers)"
                      % (host, target))
            self.guard.refuse(host, port, getattr(_REQUEST, "atyp", 3), "tcp", reason=reason)
            self._send(c, self._reply(2))
            return
        self.connects.append((host, port))
        try:
            upstream = taken_or_reset(socket.create_connection, (target, port), timeout=30)
        except OSError:
            self._send(c, self._reply(5))
            return
        if upstream is None:
            self._send(c, self._reply(0))
            return
        with self._live_lock:
            self._live.append(upstream)
        self._opened(upstream)
        self._send(c, self._reply(0))
        try:
            relay(c, upstream, self.rtt / 2 if self.tcp_data_delay else 0.0)
        finally:
            upstream.close()

    def _opened(self, upstream: socket.socket) -> None:
        """A connection to a loopback server opened for a CONNECT by name, before the CONNECT is answered. ``ExitGateway`` notes it; here nobody does."""

    def _echo_route(self, host: str, port: int) -> Optional[Tuple[str, int]]:
        """Where the question of the exit goes when ``host``:``port`` is a destination of the echo of the lab and a test declared the exit of this gateway; else None. Raises ``NoRoute`` for an echo of a family the exit lacks."""
        source = echo_source_of(self.server)
        return route(source, host, port) if source is not None else None

    def _carry_the_question(self, c: socket.socket, host: str, port: int, echo: Tuple[str, int]) -> None:
        """The CONNECT of the question of the exit, to ``echo`` (loopback, the lab's): judged by the guard on where it goes, then carried from the source address of the declared exit."""
        self.connects.append((host, port))
        if not self._admits(host, port, getattr(_REQUEST, "atyp", 3), "tcp", echo):
            self._send(c, self._reply(2))
            return
        try:
            upstream = connect(echo_source_of(self.server), echo)
        except OSError:
            self._send(c, self._reply(5))
            return
        with self._live_lock:
            self._live.append(upstream)
        self._send(c, self._reply(0))
        try:
            relay(c, upstream, self.rtt / 2 if self.tcp_data_delay else 0.0)
        finally:
            upstream.close()

    # --- the DoH road, by CONNECT target --------------------------------------------------------------------------
    def doh_connects(self) -> List[Tuple[str, int]]:
        return [t for t in self.connects if t in DOH_TARGETS]

    def kill(self) -> None:
        """Dead proxy: the port refuses new connections and every tunnel that was open is closed."""
        self.killed = True
        # shutdown() first: on Linux, close() alone leaves a listening socket open (and accepting) while another
        # thread is blocked in accept() on it, so the "dead" proxy would still take connections.
        try:
            self._listener.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.close()
        self.doh.drop(self.name)
        with self._live_lock:
            sockets, self._live = self._live, []
        for s in sockets:
            for action in (lambda *, s=s: s.shutdown(socket.SHUT_RDWR), s.close):
                try:
                    action()
                except OSError:
                    pass


def _is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _recv_exact(s: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = s.recv(n - len(data))
        if not chunk:
            raise ConnectionError("closed")
        data += chunk
    return data


# ------------------------------------------------------------------------------------- the form of the road, in one place
def _declared_exit(double: object) -> Optional[str]:
    """The exit the lab declared for ``double``: the one it declares now, or, for a double that was closed (a gateway killed by the test: ``close`` takes the declaration away), the one it had declared when it was closed (``exit_when_closed``),
    which is the exit the core measured through it while it was alive."""
    from _socks_servers import declared_exit_of

    return declared_exit_of(double.server) or getattr(double, "exit_when_closed", None)


def expected_form(double: object) -> str:
    """The form in which the engine names the destination of a page to ``double`` (a :class:`DohGateway` or an ``HttpProxy``): the ONE
    expectation of the lab, read by every assertion about it.

    ``"address"`` when the lab answered the exit echoes of that proxy (``declared_exit_of(double.server)`` is not None): the core then
    measures that the road accepts addresses and the engine sends the address the DoH answered. ``"name"`` otherwise: the double answered no
    echo, so the road is unmeasured and the engine names the destination, as a retail Firefox does, and only after its own DoH lookup of
    that name through the proxy has finished."""
    return "address" if _declared_exit(double) is not None else "name"


def declared_port_80(double: object) -> Optional[str]:
    """``forms.port_80`` of the road the core put on the wire for ``double.proxy`` (``accepted``, ``refused`` or ``unmeasured``), or None when it declared no road
    for it or the road carries no such form: what the engine reads to choose the road of a plain-text ``http://`` request (:func:`plain_http_road`)."""
    from _udp_line import declared_road_or_absent

    road = declared_road_or_absent(double.proxy)
    return None if road is None else road.get("forms", {}).get("port_80")


def plain_http_road(double: object) -> str:
    """The road of a plain-text ``http://`` request through ``double`` (an ``HttpProxy``), read from what the core put on the wire for that proxy
    (:func:`declared_port_80`), the way the engine chooses it (``juggler/SessionRoute.js`` ``tunnelFlagFor``): ``"tunnel"`` when ``forms.port_80`` is
    ``accepted`` (the proxy accepts the CONNECT to port 80, so the request is a CONNECT, named in the form of the road, :func:`expected_form`), ``"absolute"``
    anywhere else (refused, not measured, no ``forms``, no road): the GET goes in the absolute form of Mozilla (``netwerk/protocol/http/nsHttpConnectionInfo.cpp``),
    which names ``host:port`` to the proxy and leaves the name to it, as a retail Firefox does. A request to an ``https://`` URL is a tunnel on both."""
    return "tunnel" if declared_port_80(double) == "accepted" else "absolute"


def page_target(double: object, doh: FakeDoh, host: str, port: int) -> Tuple[str, int]:
    """The CONNECT target a page ``host:port`` of the zone has at ``double``, in the form of its road (:func:`expected_form`): the address the zone
    gives ``host`` on a road that accepts addresses, ``host`` itself where the road is not measured; an IP literal is itself on both, there is no other form for it.
    ``AssertionError`` for a name the zone lacks."""
    if expected_form(double) == "name" or _is_address(host):
        return (host, port)
    address = doh.address_of(host)
    assert address is not None, "the zone of the FakeDoh has no address for %s" % host
    return (address, port)


def _lab_has_ipv4(double: object) -> bool:
    """True when the exit the lab declared for ``double.server`` (``declared_exit_of``) is an IPv4 address; False for no declared exit or an IPv6 one."""
    exit_ip = _declared_exit(double)
    if exit_ip is None:
        return False
    try:
        return ipaddress.ip_address(exit_ip).version == 4
    except ValueError:
        return False


def doh_server_target(double: object) -> Tuple[str, int]:
    """The CONNECT target at which the engine reaches the DoH server of the session through ``double``, as a fact of the lab: the ONE expectation
    of every assertion about the DoH road.

    The address of the bootstrap (``DOH_BOOTSTRAP``, one IPv4 literal, port 443) when the road accepts addresses (the lab answered the exit echoes
    of that proxy, :func:`expected_form` ``"address"``) AND its exit has IPv4 (the exit the lab declared is an IPv4 address), and always over SOCKS4,
    which never carries a name. The name of the server (``DOH_HOST``, port 443) otherwise: the road is unmeasured, or its exit has no IPv4."""
    scheme = str(double.server).partition("://")[0].lower()
    if scheme == "socks4" or (expected_form(double) == "address" and _lab_has_ipv4(double)):
        return (DOH_BOOTSTRAP, DOH_PORT)
    return (DOH_HOST, DOH_PORT)


def doh_server_problems(double: object) -> List[str]:
    """One sentence per way in which the DoH did not reach the server through ``double`` in the form of its road (:func:`doh_server_target`); ``[]`` when it did.

    The DoH CONNECTs are the ones to a target of ``DOH_TARGETS`` (the bootstrap address and the name of the server). There must be one to the
    expected target, and none to the other one."""
    expected = doh_server_target(double)
    seen = [t for t in list(double.connects) if t in DOH_TARGETS]
    problems: List[str] = []
    if expected not in seen:
        why = ("the road of %s accepts addresses and its exit has IPv4" if expected[0] == DOH_BOOTSTRAP
               else "the road of %s is not measured or its exit has no IPv4") % double.server
        problems.append("no DoH CONNECT to %s:%d reached %s (%s); the DoH CONNECTs it saw: %s" % (expected[0], expected[1], double.server, why, seen))
    other = [t for t in seen if t != expected]
    if other:
        problems.append("%s was sent the DoH in the other form than that of its road, to %s instead of %s:%d" % (double.server, other, expected[0], expected[1]))
    return problems


def declared_forms_problems(double: object) -> List[str]:
    """The cross-check of what the lab knows against what the core put on the wire: one sentence per disagreement, ``[]`` when none.

    The road the core declared for ``double.proxy`` (``_udp_line.declared_road_or_absent``) says ``forms.address`` ``accepted`` exactly
    when the lab answered the echoes of that proxy (:func:`expected_form` ``"address"``). With no road declared at all the double must have
    carried nothing but the DoH (and the question of the exit, to an echo of the core): a CONNECT of a page to a proxy the core declared nothing for would be a road nobody measured. When the forms agree
    and the road accepts addresses, the exit of the road must say IPv4 exactly when the exit the lab declared is IPv4: the form in which the engine
    reaches the DoH server depends on it (:func:`doh_server_target`)."""
    from _udp_line import declared_road_or_absent

    form = expected_form(double)
    road = declared_road_or_absent(double.proxy)
    if road is None:
        carried = [t for t in list(double.connects) if t not in DOH_TARGETS and not is_destination(*t)    # the question of the exit is not a road of a page
                   and not parent_telemetry(*t, road=double.server)]
        if carried:
            return ["the core declared no road for %s, which carried CONNECTs besides the DoH: %s" % (double.server, carried[:6])]
        return []
    forms = road["forms"]
    if (forms["address"] == "accepted") != (form == "address"):
        return ["the lab says the form of the road of %s is by %s (%s) but the road the core put on the wire says forms %s"
                % (double.server, form,
                   "it answered the exit echoes of that proxy" if form == "address" else "it answered no exit echo of that proxy: the road is unmeasured",
                   dict(forms))]
    if form == "address" and bool(road["exit"]["v4"]) != _lab_has_ipv4(double):
        return ["the lab says the exit of %s is %s (IPv4: %s) but the road the core put on the wire says exit %s; the form in which the engine reaches the DoH server depends on it"
                % (double.server, _declared_exit(double), _lab_has_ipv4(double), dict(road["exit"]))]
    return []


def zone_name_problems(double: object, doh: FakeDoh, zone: object) -> List[str]:
    """One sentence per CONNECT to a name of ``zone`` that does not fit the form of the road of ``double`` (:func:`expected_form`); ``[]`` when all fit.

    ``"address"``: no CONNECT may name a zone name, the engine connects to the address the DoH answered. ``"name"``: a CONNECT to a zone
    name must come after the FakeDoh's A answer for that name by way of this double (``double.connect_events`` against ``doh.answer_events``),
    as a retail Firefox names the destination only after its own lookup of it."""
    form = expected_form(double)
    problems: List[str] = []
    for event, host, port in list(double.connect_events):
        if host.lower() not in zone:
            continue
        if form == "address":
            problems.append("%s was sent the NAME %s:%d (event %d) on a road that accepts addresses: the engine must connect to the address the DoH answered"
                            % (double.name, host, port, event))
        elif not doh.answered_before(host, double.name, event):
            answer = doh.first_answer_event(host, double.name)
            problems.append("%s was sent the NAME %s:%d at event %d before the DoH answered it through this proxy (%s)"
                            % (double.name, host, port, event, "no answer" if answer is None else "its first answer is event %d" % answer))
    return problems


#: The host of :func:`parent_telemetry`.
TELEMETRY_HOST = "incoming.telemetry.mozilla.org"


def parent_telemetry(host: str, port: int, *, road: Optional[str] = None, opener: Optional[str] = None) -> bool:
    """True for a CONNECT that is the telemetry of Firefox sent by its main process: the ONE rule of the lab for it, asked by every reader of CONNECTs.

    **Who sends it.** The parent process, outside every context: ``toolkit/components/telemetry/app/TelemetrySend.sys.mjs:1333`` (a ``ServiceRequest``) and Glean's ``ViaductUploader``
    (``toolkit/components/glean/src/init/mod.rs:47``), to ``toolkit.telemetry.server`` (``modules/libpref/init/all.js:521``). Its pingsender processes reach the same host.

    **Why by name, and why in a number that depends on the moment.** A ping leaves when it is due (at the close of the browser among others), one connection or more. The zone of the lab does
    not hold the name, so the FakeDoh answers NXDOMAIN; in run 51566562148 of e2e-cells the parent then opened its sockets to ``incoming.telemetry.mozilla.org:443`` through the proxy, so the
    CONNECT carried the name on a road that accepts addresses. The cause is known (F377, the same as F369 of :func:`background_at_close`): at the close of the browser the road is written ``doh-none``. In run
    51875068008 (953 launches) 409 of the 409 CONNECTs that named this host after their launch came after the close of the browser began.

    **What stays judged.** It leaves only by the road of the launch: a double (``road``, its ``server``) that a launch of this process was given as its proxy (``_lab_pki.LAUNCH_ROADS``),
    never the proxy of a context, and never around the proxy (the watchers and the direct reports of the tests). Where the lab attributes the connections to processes (``opener``, no ``road``)
    the opener is the parent of the browser. Another name, port, opener or road is judged as any CONNECT."""
    if host != TELEMETRY_HOST or port != 443:
        return False
    return road in LAUNCH_ROADS if road is not None else opener == "browser:parent"


#: The hosts of the background services of each binary, read from its jars once (``_background_hosts``).
_BACKGROUND_HOSTS: Dict[str, Set[str]] = {}


def _background_hosts(binary: str) -> Set[str]:
    hosts = _BACKGROUND_HOSTS.get(binary)
    if hosts is None:
        import _firefox_background_hosts as read

        hosts = _BACKGROUND_HOSTS[binary] = set(read.measured_background_hosts(binary)) | set(read.codec_and_settings_hosts(binary))
    return hosts


def background_at_close(host: str, port: int, *, road: Optional[str], event: int) -> bool:
    """True for a CONNECT to a background host of the binary under test, on port 443, that the road of a launch received after the close of that launch began: the ONE rule of the lab for it.

    **The cause (F369).** At the close of the browser the DoH questions in flight are dropped, the new confirmation is cancelled and the road is written ``doh-none``: what a background service of Firefox starts then leaves
    by NAME (the new tab page preloaded for the idle tasks that ``Browser.close`` waits for asks ``ads.mozilla.org``). REMOVE this rule when F369 is corrected.

    **Measured** (run 51875068008, 953 launches on 12 jobs, none failed). After the close the profile held ``doh-none`` in 500 of 693 launches on Linux and 114 of 260 on Windows. 411 CONNECTs named a host after
    their launch (409 the telemetry, 2 ``ads.mozilla.org`` on Windows): every one 147 to 642 ms after the close of the browser began, none with the browser alive, none during ``context.close``, and every launch
    with one had ``doh-none``.

    **What stays judged.** The road is a proxy that a launch of this process was given, never the proxy of a context; the CONNECT comes after the close of that launch began (``_lab_pki.LAUNCH_EVENTS``, ordered by
    :func:`lab_event`) with no other launch on that proxy alive at that moment; the port is 443 and the host is one the binary names itself (``_firefox_background_hosts``, read from its jars). The name of a page, another
    port, a browser alive, a second launch on the same proxy: judged as any CONNECT."""
    if port != 443 or road is None:
        return False
    before = [(what, binary) for at, what, binary in list(LAUNCH_EVENTS.get(road, [])) if at < event]
    launched = [binary for what, binary in before if what == "launch"]
    closed = len(before) - len(launched)
    if not closed or closed != len(launched):
        return False
    return any(host.lower() in _background_hosts(binary) for binary in launched if binary)


def road_form_problems(double: object, doh: FakeDoh, zone: Optional[object] = None) -> List[str]:
    """What a test of the e2e files asks of the form of the road in one call: :func:`zone_name_problems` (``zone`` defaults to the zone of ``doh``,
    names added by the test included) and :func:`declared_forms_problems`, and, on a road that accepts addresses, that no CONNECT carried a name
    at all (the engine connects to what the DoH answered), but the name of the DoH server where :func:`doh_server_target` is that name (the road
    accepts addresses and its exit has no IPv4) and the CONNECTs of the question of the exit (to an echo of the core, :func:`_lab_echo.is_destination`: the lab's, not the site's). On a road that is not measured a name is the form, and the order is the rule."""
    problems = zone_name_problems(double, doh, doh.names if zone is None else zone) + declared_forms_problems(double)
    if expected_form(double) == "address":
        doh_may_be_named = doh_server_target(double)[0] == DOH_HOST
        named = [host for event, host, port in list(double.connect_events)
                 if not _is_address(host) and not (doh_may_be_named and host == DOH_HOST) and not is_destination(host, port)   # the question of the exit is not a form of the road of the site
                 and not parent_telemetry(host, port, road=double.server)
                 and not background_at_close(host, port, road=double.server, event=event)]
        if named:
            problems.append("%s was sent a NAME in a CONNECT on a road that accepts addresses: %s" % (double.name, named))
    return problems


__all__ = [
    "DOH_BOOTSTRAP", "DOH_HOST", "DOH_PATH", "DOH_PORT", "DOH_PROVIDER_PREFS", "CONFIRMATION_TIMEOUT_PREF", "CONFIRMATION_TIMEOUT_UNDER_ANY_LOAD_MS", "provider_prefs_confirmed_under_any_load", "DOH_TARGETS", "DOH_TTL", "H2_AVAILABLE", "QTYPE_A", "QTYPE_NS", "CONFIRMATION_NS_PREF", "FIREFOX_CONFIRMATION_NS", "CONFIRMATION_ATTEMPTS", "confirmation_ns", "asked_outside",
    "QTYPE_AAAA", "QTYPE_HTTPS", "RCODE_NXDOMAIN", "RCODE_OK", "RCODE_REFUSED", "RCODE_SERVFAIL", "DohAnswer", "DohGateway", "DohQuery",
    "FAILURE_KINDS", "FakeDoh", "Query",
    "answer_for", "build_response", "encode_query", "is_loopback", "make_certificate", "parse_query", "pump",
    "relay", "wait_until", "declared_forms_problems", "declared_port_80", "doh_server_problems", "doh_server_target", "expected_form", "lab_event", "page_target", "plain_http_road", "road_form_problems", "parent_telemetry", "background_at_close", "zone_name_problems",
]
