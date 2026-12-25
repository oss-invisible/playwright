"""The fake proxies of the dual-stack lab: HTTP, HTTPS, SOCKS5 and SOCKS4, each with an exit policy and a record of what it received.

    python tests/_dualstack_proxies.py serve --config FILE --dns ADDRESS --dns-port PORT --log FILE [--allow FILE] [--ports-file FILE]

``FILE`` (``--config``) is a JSON list with one object per proxy: ``name``, ``type`` (``http`` | ``https`` | ``socks5`` | ``socks4``), ``host`` and ``port`` to listen on (port 0: an
ephemeral one), and optionally ``policy`` (default ``v6first``), ``udp`` (SOCKS5 only, default ``both``), ``user`` and ``password`` (HTTP Basic, SOCKS5 RFC 1929), ``cert`` and ``key``
(PEM paths, required by ``https``), ``h2`` (``https`` only: offer HTTP/2 by ALPN and accept CONNECT inside a stream), ``names_only`` (``http`` and ``socks5`` only: a proxy that takes a destination by name and never by address, see THE NAMES ONLY below), ``connect_ports`` (``http`` and ``https`` only: the list of destination ports the proxy accepts in a CONNECT,
HTTP/1.1 or h2; absent or null: every port. A CONNECT to another port gets 403 and the outcome ``connect_port_not_allowed``; an absolute-form request is not limited by it. Its source is the default rule of Squid,
``http_access deny CONNECT !SSL_ports``, which many real proxies keep: the CONNECT is served to 443 only, and refused to 80. A SOCKS proxy has no such rule and a config that gives it the key is refused). The server prints one JSON line with the ports it got (``{"ports": {name: {"host": ..., "port": ...}}}``), then ``READY`` alone on a line once every
socket listens. SIGTERM, SIGINT and CTRL_BREAK close everything: the listeners, the connections, the UDP relays and every thread (the exit code is 1 if a thread outlived the close).

A CLASS (``klass``: the id of a class of the catalogue of proxies, ``_proxy_classes.CLASSES``). The proxy is then an instance of the subclass of ``Proxy`` that the module of the class gives (``proxy_type``), which
overrides the points of ``Proxy`` listed in ``_proxy_classes``: the SOCKS5 greeting (``socks5_negotiate``), the decision on a CONNECT (``decide_connect``: serve, serve late, answer with a code after a time, or hold),
the socket towards the site (``open_upstream``, ``exit_source``), the answer to a UDP ASSOCIATE (``decide_associate``), the UDP relay (``udp_forwards``) and the request and the answer of the absolute form (``request_headers``, ``relay_response``). A proxy without a class
is the plain ``Proxy``: the points do what the proxy did before they existed. A class that keeps a state between connections (a first CONNECT that waits, a greeting held once, an exit that changes) gives it back
in ``reset_state``: the process reads its standard input, and the line ``reset`` (``_dualstack_lab.RESET_COMMAND``) puts every proxy of the process back to what a new one has (``Proxy.begin_run``: the count of the CONNECTs
to 0, then ``reset_state``) and is answered with ``RESET`` alone on a line once that is done for all of them; any other line is ignored, and the end of the input stops nothing. The lab asks before each run, so the run of
retail and the run of ours are given the same first answer.

SEVERAL ADDRESSES (``also_listen``: a list of IP literals, optional). The proxy listens at ``host`` and at each of those addresses, ALL at the one port ``host`` got (the system's pick when ``port`` is 0; when that port is taken at
another of the addresses the whole set is bound again, at most ``PORT_ATTEMPTS`` times, a count and no wait): the host name of a gateway that has several addresses, each of which reaches the same proxy. The announced port is that port,
and a request is served the same whichever address it arrived at. It is recorded the same too, with one field more: ``dialled``, the local address of the connection the request arrived on, that is, the address of the
name the client connected to (the record of a proxy that listens at one address has no such field).

THE EXIT POLICY (``policy``): which family the proxy uses towards the sites.

* ``v4`` / ``v6``: only that family. A literal of the other family fails (SOCKS5 reply 0x03, SOCKS4 0x5B, HTTP 502); a name with no address of the family fails (SOCKS5 0x04, HTTP 502).
* ``v6first`` / ``v4first``: both; for a name with an A and an AAAA record the first family is tried first and the other one when the connection fails (what getaddrinfo does with
  RFC 6724 and a client that has both). ``v6first`` is the default, as it is for a proxy that resolves with the system resolver of a dual-stack host.

THE NAMES. The proxy never uses the resolver of the system: a name goes to the function given to the constructor (``name -> [(family, address)]``, family 4 or 6), and :class:`DnsResolver`
is the one that asks the lab's DNS server (A and AAAA, ``_dualstack_dns`` codec) at the address and port it is given. A name that is an IP literal (a SOCKS5 DOMAINNAME carrying digits,
as getaddrinfo takes it) is its own address and is not asked.

THE NAMES ONLY (``names_only``: true). A proxy that resolves every name itself, with its own resolver, and refuses an address a client has resolved: SOCKS5 answers a CONNECT to an address in every form (ATYP 1, ATYP 4, and ATYP 3 that carries an IP literal, which is what retail Firefox with remote DNS sends for a literal destination) with reply 0x02 (connection not
allowed by ruleset) and a CONNECT to a name (ATYP 3 that is not a literal) is served, the name resolved by the lab's DNS and never by the system; an HTTP proxy answers a CONNECT to an IPv4 literal or to ``[IPv6]`` with 403 and serves a CONNECT to a name.
Everything else is as it is without the option (an absolute-form request, the exit policy, UDP), except one answer: a SOCKS5 proxy with ``udp`` ``none`` refuses UDP ASSOCIATE with reply 0x02 (connection not allowed by ruleset) and
not with 0x07, the answer a residential provider that takes names only gives on its endpoint that carries no UDP (census of 18/12/2026, the catalogue of the classes). The record of a refused request has the outcome ``literal_refused`` (``target_kind`` ``lit4`` or ``lit6``, ``atyp`` for SOCKS5,
``status`` 403 for HTTP), and the same record fields as every other request: what the proxy saw is what a test reads.

THE LAB ONLY. A literal, or an address the resolver gives, that is not loopback or in the documentation ranges (the ranges of ``_dualstack_lab``) is refused (SOCKS5 0x02, SOCKS4 0x5B,
HTTP 403) and never dialled, unless a network of ``allow`` (the constructor parameter, ``--allow FILE``: a JSON list of CIDR networks the lab owns, such as its public exits and the addresses its
services stand for) holds it: those are added to the two defaults, never instead of them; its text is never written in the record. A UDP datagram to such an address is dropped and recorded the same way.

SOCKS5 UDP (``udp``): ``both`` relays datagrams to the families the exit policy allows (``preference(policy)``, the rule of the connections: ``v4`` IPv4 only, ``v6`` IPv6 only, ``v4first`` and
``v6first`` both) from the proxy's own exit sockets (one per family), and drops (and records, ``dropped_family``) a datagram to a family the policy does not allow, so the relay carries exactly the
families the exit has; ``v4`` relays only IPv4 ones and drops (and records) the datagrams to IPv6 ones; ``extra`` relays IPv4 and IPv6 whatever the policy is (the incoherent relay: it carries
a family the exit lacks); ``none`` refuses UDP ASSOCIATE with reply 0x07 (0x02 where ``names_only`` is set, see THE NAMES ONLY). BND.ADDR is the local address of the control connection; the replies come back with the SOCKS5 header and the
ATYP of their source; the relay lives as long as the control connection. ``strict`` relays like ``both``
and applies RFC 1928 section 7: the association is bound to the address and the SOURCE PORT of the client's first datagram, a datagram from another source port (or address) is dropped and
recorded (``dropped_source``, with ``source_port`` and ``reason``), and a DST.ADDR / DST.PORT that is not zero in the UDP ASSOCIATE limits the association to that source from the first datagram. A class of the catalogue
may refuse a UDP ASSOCIATE with the REP of its own whatever the mode is (``Proxy.decide_associate``, None by default: the mode decides); the record is ``udp_refused`` with ``code`` that REP.

HTTP/2 (``h2: true`` on an ``https`` proxy): ALPN offers ``h2`` and ``http/1.1``; a client that picks ``http/1.1`` or sends no ALPN is served as before. In h2 a request is CONNECT with ``:authority``
(RFC 9113 section 8.5) and the stream is the tunnel, with the exit policy of every other request. The record has ``form`` ``h2``, ``authority`` (the RAW value of ``:authority``, as it arrived, null only
when the target is outside the lab), ``status`` (what the proxy answered) and the outcome: ``ok`` (tunnel opened), ``bad_authority`` (400: the value is not ``host:port`` with an IPv6 literal in
brackets, RFC 3986; the proxy never corrects it), ``no_address`` (502: a name that does not resolve) and the other outcomes above.

THE RECORD (``--log``, one JSON object per line, flushed at every request): ``proxy``, ``type``, ``policy``, ``udp`` (SOCKS5, else null), ``command`` (``CONNECT``, a method such as ``GET``,
``UDP_ASSOCIATE``, ``UDP``, ``AUTH``, ``BIND``...), ``target_kind`` (``name`` | ``lit4`` | ``lit6``), ``target`` (the name, or a literal that is in the lab), ``port``, ``atyp`` (SOCKS5), ``family``
(the family used towards the site, 4, 6 or null), ``outcome`` (``ok``, ``family_not_allowed``, ``no_address``, ``connect_failed``, ``refused_outside_lab``, ``connect_port_not_allowed``, ``auth_failed``, ...). A datagram
adds ``direction`` (``out`` towards the site, ``in`` back to the client) and ``size``; an HTTP request adds ``form`` (``connect``, ``absolute`` or ``h2``). The record of a CONNECT that a class served after a wait adds ``delay_ms`` (the wait, in ms); one served at once has no such field.
The record of a request to the proxy (a CONNECT of any form, a request of the absolute form, a UDP ASSOCIATE) carries ``seq``: the count of the requests that had arrived at the proxy when this one arrived (1 for the first), taken when
the target is parsed and before any decision or wait, so a CONNECT that waited, and is written late, still says where in the order of arrival it stood; ``begin_run`` zeroes it. A CONNECT that waited (``serve_after``, ``reply_after``) and
whose client went away before the wait ended is not dialled and not answered: its outcome is ``client_gone``. The line ``mark`` (``lab.MARK_COMMAND``) on the standard input makes every proxy write ``{"command": "MARK", "seq": <its count>}``
(outcome ``marked``, with the fields every record has) and is answered with ``MARK`` after the last: the requests with a ``seq`` up to the mark arrived before it.

Reusable by the pieces that follow: :class:`Proxy` (one proxy: ``start``, ``stop``, ``port``), :class:`ProxyConfig`, :class:`DnsResolver`, and the pure helpers ``preference``,
``order``, ``inside_lab``, ``parse_udp``. The wire code is written here, from the RFCs (1928, 1929, SOCKS4 and 4a, 9110), because the proxies of ``_socks_servers`` and ``_http_proxy`` are
loopback-only and carry the guard of those suites.
"""
from __future__ import annotations

import argparse
import http.server
import ipaddress
import json
import os
import select
import signal
import socket
import ssl
import struct
import sys
import threading
import time
from base64 import b64decode, b64encode
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Deque, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_dns as dns  # noqa: E402
import _dualstack_lab as lab  # noqa: E402
from _tcp_nodelay import no_delay  # noqa: E402

# Probe F370 (this branch only): the distance between the proxy and what it dials, in user space. Each connect and each name resolution waits it, and each byte towards the site is delivered that long after it arrived.
F370_DELAY = float(os.environ.get("F370_PROXY_DELAY_MS") or 0) / 1000.0
if F370_DELAY and sys.platform == "win32":
    import ctypes
    ctypes.WinDLL("winmm").timeBeginPeriod(1)

try:      # HTTP/2 needs the h2 package, a development dependency of the wrapper: a proxy without ``h2`` does not need it
    import h2.config as h2_config
    import h2.connection as h2_connection
    import h2.events as h2_events
    import h2.exceptions as h2_exceptions
except ImportError:      # pragma: no cover - depends on the environment
    h2_config = h2_connection = h2_events = h2_exceptions = None

HTTP, HTTPS, SOCKS5, SOCKS4 = "http", "https", "socks5", "socks4"
KINDS = (HTTP, HTTPS, SOCKS5, SOCKS4)
V4, V6, V6FIRST, V4FIRST = "v4", "v6", "v6first", "v4first"
POLICIES = (V4, V6, V6FIRST, V4FIRST)
UDP_BOTH, UDP_V4, UDP_NONE, UDP_STRICT, UDP_EXTRA = "both", "v4", "none", "strict", "extra"
UDP_MODES = (UDP_BOTH, UDP_V4, UDP_NONE, UDP_STRICT, UDP_EXTRA)

ATYP_V4, ATYP_NAME, ATYP_V6 = 1, 3, 4
KIND_NAME, KIND_LIT4, KIND_LIT6 = "name", "lit4", "lit6"

OK = "ok"
FAMILY_NOT_ALLOWED = "family_not_allowed"
NO_ADDRESS = "no_address"
CONNECT_FAILED = "connect_failed"
OUTSIDE_LAB = "refused_outside_lab"
PORT_NOT_ALLOWED = "connect_port_not_allowed"
LITERAL_REFUSED = "literal_refused"
AUTH_FAILED = "auth_failed"


def demands_never_answered(records) -> list:
    """The ``seq`` of every request without credentials (:data:`AUTH_FAILED`) that leaves its demand unanswered, over ``records`` of a proxy in the order they were written: the destination (target
    and port) was asked AGAIN after it, and no request after it carried the credentials. A request that carried them later answers it, and so does nothing more for that destination (the browser gave it
    up, or closed). Not a count and not "nothing without them once one had them": a channel gets the credentials when it is born, so those born before the first 407 leave without them even when they
    arrive after one that has them (the first start of retail Firefox 159 sends three of them, run 51567212330 of e2e-cells; ours, whose CONNECT waits for the DoH, more, run 51565629619)."""
    destinations: dict = {}
    for index, record in enumerate(records):
        target = record.get("target")      # None for an address outside the lab, which the proxy does not write: one destination for each port
        destinations.setdefault((target.lower() if isinstance(target, str) else None, record.get("port")), []).append(record)
    never = []
    for asked in destinations.values():
        for index, record in enumerate(asked):
            later = asked[index + 1:]
            if record.get("outcome") == AUTH_FAILED and later and all(r.get("outcome") == AUTH_FAILED for r in later):
                never.append(record.get("seq"))
    return never


def second_requests_without_credentials(records) -> list:
    """The ``seq`` of the requests without credentials among ``records`` (those of ONE destination of the lab, one context) when there is more than one of them, else ``[]``: a site's proxy is asked
    once without them, the one that learns the demand."""
    unsigned = [r.get("seq") for r in records if r.get("outcome") == AUTH_FAILED]
    return unsigned if len(unsigned) > 1 else []
NO_METHOD = "no_method"
BAD_REQUEST = "bad_request"
NOT_SUPPORTED = "command_not_supported"
#: The body of every answer the HTTP/1.1 proxy gives with no tunnel (``Proxy._status``: the 403 of a CONNECT to a port it does not serve, 400, 407, 502), sent after its ``Content-Length``: none. What a page
#: shows of the refusal depends on it (``_dualstack_matrix.refused_connect_outcomes``): Firefox turns an error status with no body into an empty response.
REFUSAL_BODY = b""
BAD_AUTHORITY = "bad_authority"
DROPPED_SOURCE = "dropped_source"
UDP_REFUSED = "udp_refused"
DROPPED_FAMILY = "dropped_family"
DROPPED_FRAGMENT = "dropped_fragment"
FORWARDED = "forwarded"
DELIVERED = "delivered"
SEND_FAILED = "send_failed"
CLOSED = "closed"
#: The outcome of a CONNECT that a class of the catalogue of proxies answered with its own code or held (``Proxy.decide_connect``), and of a UDP datagram it dropped (``Proxy.udp_forwards``): they exist only on a road that has a class.
SCRIPTED_REPLY = "scripted_reply"
HELD = "held"
DROPPED_CLASS = "dropped_class"
#: The outcome of a CONNECT that waited (``serve_after``, ``reply_after``) and whose client went away (EOF or reset on its socket) before the wait ran its course: the proxy neither dialled nor answered.
CLIENT_GONE = "client_gone"
#: The command and the outcome of the record a proxy writes when the process is asked for a mark (``Proxy.mark``, ``lab.MARK_COMMAND``): its ``seq`` is the count of the requests that had arrived at that moment.
MARK = lab.MARK_LINE
MARKED = "marked"
#: What a proxy does with a CONNECT (``ConnectDecision.action``).
SERVE, REPLY, HOLD = "serve", "reply", "hold"
#: How the wait of a decision ended (``Proxy._wait_for_client``): it ran its course, the proxy was closing, or the client went away.
WAITED, PROXY_CLOSING, CLIENT_LEFT = "waited", "proxy_closing", "client_left"

#: Bounds on a peer that goes silent (a dead-man, never a wait for an event): a handshake, a dial, a DNS answer.
HANDSHAKE_SECONDS = 30.0
CONNECT_SECONDS = 30.0
DNS_SECONDS = 5.0
JOIN_SECONDS = 30.0
HEAD_LIMIT = 65536
#: How many times ``Proxy.start`` binds a proxy that listens at several addresses (``ProxyConfig.also_listen``) when the port the system gave the first one is taken at another address: a COUNT, never a time (the
#: system's pick of a port is free at every address but a few ones, and one more pick settles it).
PORT_ATTEMPTS = 16

Resolver = Callable[[str], Sequence[Tuple[int, str]]]
Log = Callable[[Dict[str, Any]], None]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the lab's addresses

def _network(address: str, prefix: int) -> "ipaddress.IPv4Network | ipaddress.IPv6Network":
    return ipaddress.ip_network((address, prefix))


#: What a proxy of the lab may reach: loopback (the unit tests), the three IPv4 documentation ranges and the IPv6 documentation range (the lab's own addresses are in them).
LAB_NETWORKS = (
    _network(lab.v4(127, 0, 0, 0), 8),
    _network(lab.v6(0, 0, 0, 0, 0, 0, 0, 1), 128),
    _network(lab.v4(192, 0, 2, 0), 24),
    _network(lab.v4(198, 51, 100, 0), 24),
    _network(lab.v4(203, 0, 113, 0), 24),
    _network(lab.v6(0x2001, 0xDB8, 0, 0, 0, 0, 0, 0), 32),
)
ANY4 = lab.v4(0, 0, 0, 0)


def _unmapped(host: str) -> str:
    """``host`` without its zone id, and an IPv4-mapped IPv6 address (what a dual-stack socket shows of an IPv4 peer) as the IPv4 address."""
    text = host.split("%", 1)[0]
    try:
        parsed = ipaddress.ip_address(text)
    except ValueError:
        return text
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        return str(parsed.ipv4_mapped)
    return str(parsed)


def address_of(host: str) -> Optional[Tuple[int, str]]:
    """``(family, canonical text)`` when ``host`` is an IP literal (brackets allowed), else None."""
    try:
        parsed = ipaddress.ip_address(host.strip("[]").split("%", 1)[0])
    except ValueError:
        return None
    return parsed.version, str(parsed)


def inside_lab(address: str, networks: Sequence["ipaddress.IPv4Network | ipaddress.IPv6Network"] = LAB_NETWORKS) -> bool:
    """True when ``address`` is in ``networks`` (the default: loopback and the documentation ranges). Anything that is not an address is not in the lab."""
    try:
        parsed = ipaddress.ip_address(_unmapped(address))
    except ValueError:
        return False
    return any(parsed.version == net.version and parsed in net for net in networks)


def load_networks(path: Path) -> Tuple["ipaddress.IPv4Network | ipaddress.IPv6Network", ...]:
    """The networks of an ``--allow`` file: a JSON list of CIDR strings (what the lab owns besides loopback and the documentation ranges: public exits, the prefixes it hands out, the
    addresses its services stand for). ValueError names the entry that is not a network."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("%s must hold a JSON list of CIDR networks, it holds %s" % (path, type(raw).__name__))
    return tuple(ipaddress.ip_network(str(entry), strict=False) for entry in raw)


def kind_of(family: int) -> str:
    return KIND_LIT4 if family == 4 else KIND_LIT6


# ---------------------------------------------------------------------------------------------------------------------------------------------- the exit policy

def preference(policy: str) -> Tuple[int, ...]:
    """The families the exit of ``policy`` may use, the one tried first first."""
    if policy == V4:
        return (4,)
    if policy == V6:
        return (6,)
    if policy == V6FIRST:
        return (6, 4)
    if policy == V4FIRST:
        return (4, 6)
    raise ValueError("no exit policy %r (%s)" % (policy, ", ".join(POLICIES)))


def order(policy: str, addresses: Sequence[Tuple[int, str]]) -> List[Tuple[int, str]]:
    """The addresses a connection may be tried to, in the order it is tried: the families of the policy only, the preferred family first, the resolver's order inside a family."""
    rank = {family: place for place, family in enumerate(preference(policy))}
    return sorted(((f, a) for f, a in addresses if f in rank), key=lambda pair: rank[pair[0]])


# ---------------------------------------------------------------------------------------------------------------------------------------------- configuration

@dataclass(frozen=True)
class ProxyConfig:
    name: str
    kind: str
    host: str
    port: int = 0
    policy: str = V6FIRST
    udp: str = UDP_BOTH
    user: Optional[str] = None
    password: Optional[str] = None
    cert: Optional[str] = None
    key: Optional[str] = None
    h2: bool = False
    connect_ports: Optional[Tuple[int, ...]] = None
    names_only: bool = False
    #: The id of a class of the catalogue of proxies (``_proxy_classes.CLASSES``): the proxy is an instance of the subclass of ``Proxy`` that the module of the class gives (``proxy_type``); empty: the plain ``Proxy``.
    klass: str = ""
    #: The addresses, besides ``host``, that the proxy also listens at, ALL at the one port ``host`` got (``Proxy.start``): the host name of a gateway that has several addresses, each of which reaches the same proxy. Each is an IP
    #: literal, none is ``host`` and none is repeated.
    also_listen: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("a proxy needs a name")
        if len(set(self.also_listen)) != len(self.also_listen) or self.host in self.also_listen:
            raise ValueError("proxy %r: also_listen holds an address twice or the host of the proxy: %r" % (self.name, list(self.also_listen)))
        for address in self.also_listen:
            if address_of(address) is None:
                raise ValueError("proxy %r: also_listen holds %r, which is not an IP literal" % (self.name, address))
        if self.kind not in KINDS:
            raise ValueError("proxy %r: type %r is not one of %s" % (self.name, self.kind, ", ".join(KINDS)))
        if self.policy not in POLICIES:
            raise ValueError("proxy %r: policy %r is not one of %s" % (self.name, self.policy, ", ".join(POLICIES)))
        if self.udp not in UDP_MODES:
            raise ValueError("proxy %r: udp %r is not one of %s" % (self.name, self.udp, ", ".join(UDP_MODES)))
        if self.kind == HTTPS and not (self.cert and self.key):
            raise ValueError("proxy %r: an https proxy needs cert and key" % self.name)
        if self.h2 and self.kind != HTTPS:
            raise ValueError("proxy %r: h2 is an option of an https proxy, not of %s" % (self.name, self.kind))
        if self.connect_ports is not None:
            if self.kind not in (HTTP, HTTPS):
                raise ValueError("proxy %r: connect_ports is an option of an http or https proxy, not of %s" % (self.name, self.kind))
            if not all(isinstance(p, int) and not isinstance(p, bool) and 0 < p < 65536 for p in self.connect_ports):
                raise ValueError("proxy %r: connect_ports must be port numbers (1-65535), got %r" % (self.name, list(self.connect_ports)))
        if self.names_only and self.kind not in (HTTP, SOCKS5):
            raise ValueError("proxy %r: names_only is an option of an http or socks5 proxy, not of %s" % (self.name, self.kind))
        if (self.user is None) != (self.password is None):
            raise ValueError("proxy %r: user and password go together" % self.name)

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "ProxyConfig":
        known = {"name", "type", "host", "port", "policy", "udp", "user", "password", "cert", "key", "h2", "connect_ports", "names_only", "klass", "also_listen"}
        extra = sorted(set(raw) - known)
        if extra:
            raise ValueError("proxy %r: unknown keys %s (known: %s)" % (raw.get("name"), ", ".join(extra), ", ".join(sorted(known))))
        if "host" not in raw or "type" not in raw:
            raise ValueError("proxy %r: host and type are required" % raw.get("name"))
        also = raw.get("also_listen") or []
        if not isinstance(also, (list, tuple)) or not all(isinstance(item, str) for item in also):
            raise ValueError("proxy %r: also_listen must be a list of addresses or null, got %r" % (raw.get("name"), also))
        ports = raw.get("connect_ports")
        if ports is not None and not isinstance(ports, (list, tuple)):
            raise ValueError("proxy %r: connect_ports must be a list of ports or null, got %r" % (raw.get("name"), ports))
        return cls(name=str(raw.get("name", "")), kind=raw["type"], host=raw["host"], port=int(raw.get("port", 0)), policy=raw.get("policy", V6FIRST),
                   udp=raw.get("udp", UDP_BOTH), user=raw.get("user"), password=raw.get("password"), cert=raw.get("cert"), key=raw.get("key"), h2=bool(raw.get("h2", False)),
                   connect_ports=None if ports is None else tuple(ports), names_only=bool(raw.get("names_only", False)), klass=str(raw.get("klass") or ""), also_listen=tuple(also))


def load_configs(path: Path) -> List[ProxyConfig]:
    """The proxies of a config file: a JSON list of objects (or ``{"proxies": [...]}``); names must be unique."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = raw.get("proxies", [])
    configs = [ProxyConfig.from_dict(item) for item in raw]
    names = [c.name for c in configs]
    if len(set(names)) != len(names):
        raise ValueError("two proxies have the same name in %s: %s" % (path, ", ".join(sorted(n for n in names if names.count(n) > 1))))
    return configs


# ---------------------------------------------------------------------------------------------------------------------------------------------- the lab's DNS, asked directly

QTYPE = {4: 1, 6: 28}
RCODE_NXDOMAIN = dns.NXDOMAIN


def build_query(name: str, qtype: int, ident: int) -> bytes:
    """A recursion-desired query for ``name`` of ``qtype`` (the wire form ``_dualstack_dns.parse`` reads)."""
    labels = name.rstrip(".").split(".")
    if any(not 0 < len(label) < 64 for label in labels):
        raise ValueError("%r is not a DNS name" % name)
    qname = b"".join(bytes((len(label),)) + label.encode("ascii") for label in labels) + b"\x00"
    return struct.pack(">HHHHHH", ident, 0x0100, 1, 0, 0, 0) + qname + struct.pack(">HH", qtype, dns.CLASS_IN)


def _skip_name(packet: bytes, at: int) -> int:
    while True:
        size = packet[at]
        if size & 0xC0 == 0xC0:
            return at + 2
        if size == 0:
            return at + 1
        at += 1 + size


def parse_response(packet: bytes) -> Tuple[int, int, bool, List[Tuple[int, bytes]]]:
    """``(ident, rcode, truncated, [(type, rdata)])`` of a response; ValueError when it is not one."""
    if len(packet) < 12:
        raise ValueError("a DNS response of %d bytes" % len(packet))
    ident, flags, qdcount, ancount = struct.unpack(">HHHH", packet[:8])
    if not flags & 0x8000:
        raise ValueError("a DNS packet that is not a response")
    at = 12
    try:
        for _ in range(qdcount):
            at = _skip_name(packet, at) + 4
        answers = []
        for _ in range(ancount):
            at = _skip_name(packet, at)
            rtype, _rclass, _ttl, rdlength = struct.unpack(">HHIH", packet[at:at + 10])
            at += 10
            answers.append((rtype, packet[at:at + rdlength]))
            at += rdlength
    except (IndexError, struct.error) as failure:
        raise ValueError("a truncated DNS response") from failure
    return ident, flags & 0x000F, bool(flags & 0x0200), answers


class DnsResolver:
    """``name -> [(family, address)]`` by asking the lab's DNS server at ``server``:``port`` for A and AAAA (UDP, one socket per question, nothing from the system resolver).
    A name the zone does not have gives an empty list; an answer that does not come, or is truncated, raises OSError."""

    def __init__(self, server: str, port: int, seconds: float = DNS_SECONDS) -> None:
        self.server, self.port, self.seconds = server, port, seconds

    def __call__(self, name: str) -> List[Tuple[int, str]]:
        found: List[Tuple[int, str]] = []
        for family in (4, 6):
            found += [(family, address) for address in self._ask(name, QTYPE[family], family)]
        return found

    def _ask(self, name: str, qtype: int, family: int) -> List[str]:
        ident = int.from_bytes(os.urandom(2), "big")
        query = build_query(name, qtype, ident)
        sock = socket.socket(socket.AF_INET6 if ":" in self.server else socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(self.seconds)
            sock.sendto(query, (self.server, self.port))
            while True:
                packet, _source = sock.recvfrom(4096)
                try:
                    got, rcode, truncated, answers = parse_response(packet)
                except ValueError:
                    continue
                if got != ident:
                    continue
                if truncated:
                    raise OSError("the DNS answer for %s type %d was truncated" % (name, qtype))
                if rcode == RCODE_NXDOMAIN:
                    return []
                if rcode != dns.NOERROR:
                    raise OSError("the DNS server answered rcode %d for %s type %d" % (rcode, name, qtype))
                wanted = socket.AF_INET if family == 4 else socket.AF_INET6
                return [socket.inet_ntop(wanted, data) for rtype, data in answers if rtype == qtype and len(data) == (4 if family == 4 else 16)]
        finally:
            sock.close()


# ---------------------------------------------------------------------------------------------------------------------------------------------- wire helpers

class ProtocolError(Exception):
    """The peer sent something that is not the protocol of this proxy."""


def recv_exact(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("the peer closed after %d of %d bytes" % (len(data), size))
        data += chunk
    return data


def recv_opening(sock: socket.socket, size: int, version: int, kind: str) -> bytes:
    """The first ``size`` bytes of a SOCKS request, refused at its first byte when that is not ``version``, as a real proxy refuses it: the message of the other version can be shorter than ``size`` (a SOCKS5
    greeting is 3 bytes, a SOCKS4 request starts with 8), and a proxy that waited for the rest would hold the client until ``HANDSHAKE_SECONDS``. What has arrived is read, so the close is an end of stream."""
    data = sock.recv(size)
    if not data:
        raise ConnectionError("the peer closed before the first byte")
    if data[0] != version:
        raise ProtocolError("a %s proxy was sent version byte %d" % (kind, data[0]))
    return data + recv_exact(sock, size - len(data))


def encode_address(host: str) -> bytes:
    """ATYP and address of an IP literal, SOCKS5 form (no port)."""
    literal = address_of(host)
    if literal is None:
        raise ValueError("%r is not an IP literal" % host)
    family, text = literal
    if family == 4:
        return bytes((ATYP_V4,)) + socket.inet_pton(socket.AF_INET, text)
    return bytes((ATYP_V6,)) + socket.inet_pton(socket.AF_INET6, text)


def socks5_reply(code: int, host: Optional[str] = None, port: int = 0) -> bytes:
    """A SOCKS5 reply: with the bound address when ``host`` is given, else the all-zero IPv4 form of a failure."""
    bound = encode_address(host) if host is not None else bytes((ATYP_V4,)) + bytes(4)
    return bytes((5, code, 0)) + bound + struct.pack(">H", port)


def parse_udp(packet: bytes) -> Optional[Tuple[int, int, str, int, bytes]]:
    """``(frag, atyp, host, port, payload)`` of a SOCKS5 UDP request header, or None when it is malformed (short, RSV not zero, unknown ATYP)."""
    if len(packet) < 4 or packet[:2] != b"\x00\x00":
        return None
    frag, atyp, at = packet[2], packet[3], 4
    if atyp == ATYP_V4:
        size, text = 4, lambda raw: socket.inet_ntop(socket.AF_INET, raw)
    elif atyp == ATYP_V6:
        size, text = 16, lambda raw: socket.inet_ntop(socket.AF_INET6, raw)
    elif atyp == ATYP_NAME and len(packet) > 4:
        size, at, text = packet[4], 5, lambda raw: raw.decode("utf-8", "replace")
    else:
        return None
    if len(packet) < at + size + 2:
        return None
    host = text(packet[at:at + size])
    (port,) = struct.unpack(">H", packet[at + size:at + size + 2])
    return frag, atyp, host, port, packet[at + size + 2:]


def parse_authority(raw: str) -> Optional[Tuple[str, int]]:
    """``(host, port)`` of the ``:authority`` of a CONNECT as RFC 3986 writes it: ``host:port``, an IPv6 literal inside brackets (returned without them). None when it cannot be read that way,
    an IPv6 literal written without brackets included (its colons cannot be told from the port's): nothing here guesses what the sender meant."""
    if raw.startswith("["):
        inner, closed, rest = raw[1:].partition("]")
        literal = address_of(inner) if closed else None
        if literal is None or literal[0] != 6 or not rest.startswith(":") or not rest[1:].isdigit() or int(rest[1:]) > 65535:
            return None
        return inner, int(rest[1:])
    host, colon, port = raw.rpartition(":")
    if not colon or not host or ":" in host or not port.isdigit() or int(port) > 65535:
        return None
    return host, int(port)


def _abort(sock: socket.socket) -> None:
    """End a connection another thread is blocked on: shutdown wakes a reader on Linux, and only closing does on Windows (SD_RECEIVE leaves a pending recv alone)."""
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except (OSError, ValueError):
        pass
    try:
        sock.close()
    except OSError:
        pass


#: Bytes a direction of a relay may owe its sink before its source is no longer read: a peer that does not read stops its own direction and no other.
RELAY_BOUND = 262144
RELAY_CHUNK = 65536


def _recv(sock: socket.socket, size: int) -> Tuple[Optional[bytes], str]:
    """``(data, "")``; ``(b"", "")`` at the end of the source (an error of the read is the end too); ``(None, "r")`` or ``(None, "w")`` when the read would block until the socket is readable or
    writable (a TLS read may want a write). The socket is not blocking."""
    try:
        return sock.recv(size), ""
    except ssl.SSLWantReadError:
        return None, "r"
    except ssl.SSLWantWriteError:
        return None, "w"
    except BlockingIOError:
        return None, "r"
    except OSError:
        return b"", ""


class _Outbox:
    """The bytes owed to one non-blocking socket, and the one send that must be tried again as it was (a TLS send that wanted to read or to write is retried with the same bytes)."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.buffer = bytearray()
        self.attempt: Optional[bytes] = None
        #: What the socket must be before the next send can go on: ``w`` writable (a plain socket, a TLS write) or ``r`` readable (a TLS write that wants to read).
        self.wants = "w"

    def __len__(self) -> int:
        return len(self.buffer)

    def put(self, data: bytes) -> None:
        self.buffer += data

    def pump(self) -> None:
        """Send what the socket takes now; an error of the send is raised (the connection is over)."""
        while self.buffer:
            if self.attempt is None:
                self.attempt = bytes(self.buffer[:RELAY_CHUNK])
            try:
                sent = self.sock.send(self.attempt)
            except ssl.SSLWantReadError:
                self.wants = "r"
                return
            except (ssl.SSLWantWriteError, BlockingIOError):
                self.wants = "w"
                return
            self.wants = "w"
            del self.buffer[:sent]
            self.attempt = None


class _Pipe:
    """One direction of a relay: what ``source`` says is read into the outbox of ``sink`` while that holds less than ``RELAY_BOUND`` bytes."""

    def __init__(self, source: socket.socket, sink: socket.socket, delay: float = 0.0, trace=None) -> None:
        self.trace = trace
        self.source, self.sink = source, sink
        self.out = _Outbox(sink)
        self.open = True
        self.done = False
        self.read_wants = "r"
        self.delay = delay
        self.held: Deque[Tuple[float, bytes]] = deque()      # (when it is due, the bytes; b"" is the end of the source)
        self.ended = False

    def reading(self) -> bool:
        return self.open and not self.ended and len(self.out) + sum(len(d) for _, d in self.held) < RELAY_BOUND

    def release(self) -> None:
        while self.held and self.held[0][0] <= time.perf_counter():
            _, data = self.held.popleft()
            if data:
                self.out.put(data)
                if self.trace:
                    self.trace("out", len(data))
            else:
                self.open = False

    def pump_in(self) -> None:
        self.release()
        if not self.reading():
            return
        data, wants = _recv(self.source, RELAY_CHUNK)
        if data is None:
            self.read_wants = wants
            return
        self.read_wants = "r"
        if not data:
            if self.delay:
                self.ended = True
                self.held.append((time.perf_counter() + self.delay, b""))
            else:
                self.open = False
            return
        while isinstance(self.source, ssl.SSLSocket) and self.source.pending():
            more, _ = _recv(self.source, self.source.pending())
            if not more:
                break
            data += more
        if self.trace:
            self.trace("in", len(data))
        if self.delay:
            self.held.append((time.perf_counter() + self.delay, data))
        else:
            self.out.put(data)


def relay(a: socket.socket, b: socket.socket, stop: socket.socket, delay: Optional[float] = None, trace=None) -> None:
    """Carry bytes both ways between two connected sockets until both ends are done, or ``stop`` (the read end of a pair whose write end is closed to stop) is readable. An end that
    closes first is passed on as a half-close once the bytes owed to the other end are sent (a TLS end as the end of the relay: closing the sending side of a TLS socket would drop the TLS state).

    Both sockets are not blocking and each direction has its own outbox, bounded (``RELAY_BOUND``): a client record that is not complete, a record that carries no data, a peer that does not read,
    each stops its own direction and never the other. The wait is one ``select`` on what each direction needs (readable or writable: a TLS read may want a write, a TLS write may want a read)."""
    a.setblocking(False)
    b.setblocking(False)
    pipes = (_Pipe(a, b, F370_DELAY if delay is None else delay, trace and (lambda how, n: trace("up", how, n))), _Pipe(b, a, trace=trace and (lambda how, n: trace("down", how, n))))
    while True:
        for pipe in pipes:
            pipe.pump_in()
            try:
                pipe.out.pump()
            except OSError:
                return
            if not pipe.open and not pipe.out and not pipe.done:
                pipe.done = True
                if isinstance(pipe.sink, ssl.SSLSocket):
                    return
                try:
                    pipe.sink.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
        if all(pipe.done for pipe in pipes):
            return
        readers: List[socket.socket] = [stop]
        writers: List[socket.socket] = []
        buffered = False
        for pipe in pipes:
            if pipe.reading():
                buffered = buffered or (isinstance(pipe.source, ssl.SSLSocket) and bool(pipe.source.pending()))
                (writers if pipe.read_wants == "w" else readers).append(pipe.source)
            if pipe.out:
                (readers if pipe.out.wants == "r" else writers).append(pipe.sink)
        if buffered:
            continue
        due = [max(0.0, pipe.held[0][0] - time.perf_counter()) for pipe in pipes if pipe.held]
        ready, _, _ = select.select(readers, writers, [], min(due) if due else None)
        if stop in ready:
            return


@dataclass
class Dial:
    """What the exit made of one target: how it was named, what may be written down of it, the outcome, and the connected socket when it worked."""
    kind: str
    target: Optional[str]
    outcome: str
    family: Optional[int] = None
    upstream: Optional[socket.socket] = None
    detail: str = ""


@dataclass(frozen=True)
class ConnectDecision:
    """What a proxy does with a CONNECT before it answers (``Proxy.decide_connect``): ``SERVE`` it (dial the destination and tunnel it), ``REPLY`` with ``code`` (the REP byte of SOCKS5, the status of HTTP) and close, or ``HOLD``
    (answer nothing until the client closes or the proxy stops). ``delay_ms`` is how long the proxy waits BEFORE it serves or answers (0: no wait at all); a ``HOLD`` has no end of its own. The wait is in the thread that serves
    the connection, tied to the closing of the proxy and to the going away of the client (``Proxy._wait_for_client``: a CONNECT whose client left is recorded ``client_gone``, never dialled and never answered): it never keeps a proxy from stopping."""
    action: str = SERVE
    code: int = 0
    delay_ms: int = 0

    def __post_init__(self) -> None:
        if self.action not in (SERVE, REPLY, HOLD):
            raise ValueError("a decision is one of %s, got %r" % (", ".join((SERVE, REPLY, HOLD)), self.action))
        if self.delay_ms < 0:
            raise ValueError("a delay is not negative, got %r" % self.delay_ms)
        if self.action == REPLY and not 0 < self.code < 600:
            raise ValueError("a reply decision carries the code to answer with (a SOCKS5 REP or an HTTP status), got %r" % self.code)
        if self.action == HOLD and self.delay_ms:
            raise ValueError("a hold has no delay: it lasts until the client closes or the proxy stops")


#: The decision of a proxy that has no class: serve at once.
SERVE_NOW = ConnectDecision()


def serve_after(delay_ms: int) -> ConnectDecision:
    """Serve the CONNECT, ``delay_ms`` milliseconds after it arrived."""
    return ConnectDecision(SERVE, 0, delay_ms)


def reply_after(code: int, delay_ms: int = 0) -> ConnectDecision:
    """Answer the CONNECT with ``code`` (a SOCKS5 REP or an HTTP status), ``delay_ms`` milliseconds after it arrived, and do not tunnel."""
    return ConnectDecision(REPLY, code, delay_ms)


def hold_until_closed() -> ConnectDecision:
    """Answer nothing: wait until the client closes the connection or the proxy stops."""
    return ConnectDecision(HOLD)


#: The reason phrase of the statuses a class may answer a CONNECT with; any other status says ``Error``.
STATUS_REASONS = {400: "Bad Request", 403: "Forbidden", 407: "Proxy Authentication Required", 502: "Bad Gateway", 503: "Service Unavailable", 504: "Gateway Timeout", 522: "Connection Timed Out", 454: "status code 454"}


class _Tunnel:
    """One CONNECT stream of an HTTP/2 connection: the socket to the site (not blocking), the bytes of the client the socket has not taken yet (``to_site``), the flow control the client is owed for them
    (``acks``: where in the bytes handed to ``to_site`` each data frame ends, and its flow-controlled length: it is acknowledged when the socket has taken them), and which of the two directions is still open."""

    def __init__(self, upstream: socket.socket) -> None:
        upstream.setblocking(False)
        self.upstream = upstream
        self.up_open = True
        self.client_open = True
        self.write_closed = False
        self.to_site = _Outbox(upstream)
        self.queued = 0
        self.acks: Deque[Tuple[int, int]] = deque()


class _H2Link:
    """The TLS socket of an HTTP/2 connection (not blocking): its outbox, and what its next read must wait for."""

    def __init__(self, tls: socket.socket) -> None:
        self.tls = tls
        self.out = _Outbox(tls)
        self.read_wants = "r"


class _Association:
    """The state of one UDP ASSOCIATE: the client's address once it sent a datagram, and the exit sockets made so far (by family)."""

    def __init__(self, client_ip: str, relay_socket: socket.socket, declared_ip: Optional[str] = None, declared_port: Optional[int] = None) -> None:
        self.client_ip = client_ip
        #: ``strict`` only: what the client declared in UDP ASSOCIATE (None: zero), and the (address, port) the first datagram bound the association to.
        self.declared_ip, self.declared_port = declared_ip, declared_port
        self.bound: Optional[Tuple[str, int]] = None
        self.client: Optional[Tuple[Any, ...]] = None
        self.relay = relay_socket
        self.exits: Dict[int, socket.socket] = {}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the proxy
#: The classes of the catalogue whose double writes down every connection that arrives (``Proxy._note_connection``): the laboratory then tells which process of the run reached the proxy.
CLASSES_THAT_NOTE_CONNECTIONS = ("proxy-given-by-name",)


class Proxy:
    """One proxy of the lab. ``start`` binds, listens and returns; ``stop`` closes everything it opened and returns the names of the threads that outlived it (an empty list is the
    clean close). ``resolve`` is the function of the names; ``log`` receives one dict per request. The accept loop is a thread of the proxy; each connection it accepts is handed to an idle worker of ``workers``
    (``lab.Workers``, the pool of the process, started and stopped by its owner), never to a thread born for it. Without ``workers`` the proxy has a pool of its own, started before its listener accepts and stopped by ``stop``.
    ``declared_exits`` (``{family: address}``, ``--declared-exits``) is the exit of the host the proxy runs on where every address of the lab is local to one adapter (Windows): the sockets it opens towards the sites leave
    from the declared exit of their family (``declared_exit``), so that the site sees that address as the peer of the connection; None (Linux, where the namespace of the proxies has its own exits) leaves the source to the system."""

    def __init__(self, config: ProxyConfig, resolve: Resolver, log: Optional[Log] = None, allow: Sequence["ipaddress.IPv4Network | ipaddress.IPv6Network"] = (),
                 workers: Optional[lab.Workers] = None, declared_exits: Optional[Dict[int, str]] = None) -> None:
        self.config, self.resolve, self.log = config, resolve, log
        self.declared_exits = declared_exits
        self._owns_workers = workers is None
        self._workers = workers if workers is not None else lab.Workers("proxy-%s" % config.name, workers_note(log))
        #: What this proxy may reach: loopback and the documentation ranges always, and the networks of ``allow`` besides (the lab's public addresses).
        self.networks = LAB_NETWORKS + tuple(allow)
        self._lock = threading.Lock()
        self._threads: List[Any] = []      # the accept thread and the jobs (``lab.Job``) of the connections
        self._live: set = set()
        #: The (address, port) every upstream connection of this proxy was bound to on its own side: what the site sees as the peer of that connection.
        self._upstream_peers: set = set()
        #: The two ends, (own, remote), of every upstream connection this proxy opened, one entry per connection.
        self._upstream_links: List[Tuple[Any, Any]] = []
        #: The connection the worker thread is serving (``_serve``): ``dialled`` is the local address of that connection, which ``_record`` puts in the record of a proxy that listens at several addresses.
        self._serving = threading.local()
        self._closing = threading.Event()
        #: How many CONNECTs reached ``decide_connect`` on this proxy (the number a class is given as ``order``).
        self._connects = 0
        #: How many requests (a CONNECT of any form, a request of the absolute form, a UDP ASSOCIATE) have ARRIVED at this proxy since the last ``begin_run``: ``_arrived`` counts one when the target is parsed, and the
        #: record of the request carries the number as ``seq``, so the order of arrival is read even where a request waited and was written late. One proxy is one road.
        self._seq = 0
        self._stop_r, self._stop_w = socket.socketpair()
        self._listener: Optional[socket.socket] = None
        #: Every socket the proxy listens on: ``_listener`` (the one at ``config.host``) first, then one for each address of ``config.also_listen``, all at the same port.
        self._listeners: List[socket.socket] = []
        self._accepting: Optional[threading.Thread] = None
        self._context: Optional[ssl.SSLContext] = None

    @property
    def port(self) -> int:
        if self._listener is None:
            raise RuntimeError("the proxy %r is not started" % self.config.name)
        return self._listener.getsockname()[1]

    def upstream_peers(self) -> set:
        """The (address, port) a site sees as the peer of each connection this proxy opened to it: how a connection a site records is traced back to the proxy that made it."""
        with self._lock:
            return set(self._upstream_peers)

    def upstream_links(self) -> List[Tuple[Any, Any]]:
        """(the (address, port) the connection left from, the (address, port) it went to) of each connection this proxy opened."""
        with self._lock:
            return list(self._upstream_links)

    # ---- life ------------------------------------------------------------------------------------------------------------------------------------
    def start(self) -> None:
        cfg = self.config
        if cfg.kind == HTTPS:
            self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self._context.load_cert_chain(cfg.cert, cfg.key)
            if cfg.h2:
                if h2_connection is None:
                    raise RuntimeError("proxy %r: h2 needs the h2 package (a development dependency of the wrapper)" % cfg.name)
                self._context.set_alpn_protocols(["h2", "http/1.1"])
        self._listeners = self._bind_all()
        self._listener = self._listeners[0]
        if self._owns_workers:
            self._workers.start()      # every worker runs before the first connection is accepted
        self._accepting = self._spawn(self._accept_loop)

    @staticmethod
    def _bind_one(host: str, port: int) -> socket.socket:
        """A listening socket at ``host``:``port`` (the port 0 is the system's pick)."""
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        listener = socket.socket(family, socket.SOCK_STREAM)
        try:
            if sys.platform != "win32":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if family == socket.AF_INET6:
                listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0 if host == lab.ANY6 else 1)
            listener.bind((host, port))
            listener.listen(128)
        except OSError:
            listener.close()
            raise
        return listener

    def _bind_all(self) -> List[socket.socket]:
        """The listening sockets of the proxy: one at ``config.host`` and one at each address of ``config.also_listen``, all at the port the first got. With a port of the configuration that is not 0 a failed bind is the error of
        that bind. With the system's pick, a port that is taken at another address of the proxy is not a failure: every socket is closed and the whole set is bound again, at most ``PORT_ATTEMPTS`` times (a count, no wait)."""
        cfg = self.config
        for attempt in range(1, PORT_ATTEMPTS + 1):
            bound = [self._bind_one(cfg.host, cfg.port)]
            try:
                for address in cfg.also_listen:
                    bound.append(self._bind_one(address, bound[0].getsockname()[1]))
            except OSError:
                for listener in bound:
                    listener.close()
                if cfg.port != 0 or attempt == PORT_ATTEMPTS:
                    raise
                continue
            return bound
        raise AssertionError("unreachable: the last attempt returns or raises")

    def stop(self) -> List[str]:
        self._closing.set()
        self._stop_w.close()
        if self._accepting is not None:
            self._accepting.join(JOIN_SECONDS)
        for listener in self._listeners:
            listener.close()
        with self._lock:
            live = list(self._live)
        for sock in live:
            _abort(sock)
        with self._lock:
            threads = list(self._threads)
        survivors = []
        for thread in threads:
            thread.join(JOIN_SECONDS)
            if thread.is_alive():
                survivors.append(thread.name)
        self._stop_r.close()
        if self._owns_workers:
            survivors += self._workers.stop(JOIN_SECONDS)
        return survivors

    def _inside(self, address: str) -> bool:
        return inside_lab(address, self.networks)

    def _spawn(self, target: Callable[..., None], *args: Any) -> threading.Thread:
        thread = threading.Thread(target=target, args=args, daemon=True, name="proxy-%s-%s" % (self.config.name, target.__name__))
        with self._lock:
            self._threads = [t for t in self._threads if t.is_alive()]
            self._threads.append(thread)
        thread.start()
        return thread

    def _hand_over(self, target: Callable[..., None], *args: Any) -> None:
        """A connection goes to an idle worker of the pool: no thread is born for it (a worker born because every one is busy is noted by the pool)."""
        with self._lock:
            job = self._workers.run(target, "proxy-%s-%s" % (self.config.name, target.__name__), *args)
            self._threads = [t for t in self._threads if t.is_alive()] + [job]

    def _track(self, sock: socket.socket) -> None:
        with self._lock:
            self._live.add(sock)
        if self._closing.is_set():
            _abort(sock)

    def _untrack(self, sock: socket.socket) -> None:
        with self._lock:
            self._live.discard(sock)

    def _accept_loop(self) -> None:
        assert self._listeners
        while not self._closing.is_set():
            try:
                ready, _, _ = select.select(self._listeners + [self._stop_r], [], [])
            except (OSError, ValueError):
                return
            if self._stop_r in ready:
                return
            for listener in ready:
                try:
                    conn, _peer = listener.accept()
                except OSError:
                    return
                self._hand_over(self._serve, conn)

    # ---- the record ------------------------------------------------------------------------------------------------------------------------------
    def _record(self, command: str, outcome: str, *, kind: Optional[str] = None, target: Optional[str] = None, port: Optional[int] = None,
                atyp: Optional[int] = None, family: Optional[int] = None, **extra: Any) -> None:
        if self.log is None:
            return
        cfg = self.config
        record = {"proxy": cfg.name, "type": cfg.kind, "policy": cfg.policy, "udp": cfg.udp if cfg.kind == SOCKS5 else None, "command": command, "target_kind": kind,
                  "target": target, "port": port, "atyp": atyp, "family": family, "outcome": outcome}
        dialled = getattr(getattr(self, "_serving", None), "dialled", None)      # a test that writes a record with a stand-in for the proxy has no connection
        if dialled is not None:
            record["dialled"] = dialled
        record.update(extra)
        self.log(record)

    def _record_dial(self, command: str, dial: Dial, port: int, atyp: Optional[int] = None, **extra: Any) -> None:
        if dial.detail:
            extra["error"] = dial.detail
        self._record(command, dial.outcome, kind=dial.kind, target=dial.target, port=port, atyp=atyp, family=dial.family, **extra)

    def _connect_port_refused(self, command: str, host: str, port: int, **extra: Any) -> bool:
        """True (and the refusal recorded, with the address only when it is in the lab) when this proxy limits the ports of a CONNECT and ``port`` is not one of them."""
        if self.config.connect_ports is None or port in self.config.connect_ports:
            return False
        literal = address_of(host)
        hidden = literal is not None and not self._inside(host)
        if hidden and "authority" in extra:
            extra["authority"] = None
        self._record(command, PORT_NOT_ALLOWED, kind=kind_of(literal[0]) if literal else KIND_NAME, target=None if hidden else host, port=port, status=403, **extra)
        return True

    def _literal_refused(self, command: str, host: str, port: int, atyp: Optional[int] = None, **extra: Any) -> bool:
        """True (and the refusal recorded, with the address only when it is in the lab) when this proxy takes names only and the request names ``host`` by an address, in every form: an ATYP 1 or 4 of SOCKS5, an ATYP 3
        that carries an IP literal (what retail Firefox with remote DNS sends for a literal destination: nsSOCKSIOLayer.cpp, ``nsSOCKSSocketInfo::WriteV5ConnectRequest``, writes address type 3 with the destination host
        whatever it is), a CONNECT to a literal of HTTP. A name (ATYP 3 that is not a literal) is not refused here. ``atyp`` is recorded as received."""
        literal = address_of(host)
        if not self.config.names_only or literal is None:
            return False
        self._record(command, LITERAL_REFUSED, kind=kind_of(literal[0]), target=host if self._inside(host) else None, port=port, atyp=atyp, **extra)
        return True

    # ---- the points a class of the catalogue overrides ------------------------------------------------------------------------------------------------
    # ``_proxy_classes`` gives a subclass of this proxy to a road that has a class (``ProxyConfig.klass``). Each method below does, as it is written here, what the proxy did before the points existed: a proxy
    # without a class takes none of them differently, in what it answers or in when. A subclass overrides the point of its class and nothing else.
    def socks5_negotiate(self, conn: socket.socket) -> bool:
        """The SOCKS5 phase before the request: the greeting (version and methods) and the authentication (RFC 1929 where the proxy has credentials). True: the request follows. False: the connection is over (the refusal of
        the method or of the credentials is already answered and recorded). A class that answers the greeting late or never, or that refuses a method, overrides this and calls ``super().socks5_negotiate(conn)`` for the rest."""
        _version, count = recv_opening(conn, 2, 5, "SOCKS5")
        methods = recv_exact(conn, count)
        wanted = 2 if self.config.user is not None else 0
        if wanted not in methods:
            self._record("AUTH", NO_METHOD)
            conn.sendall(b"\x05\xff")
            return False
        conn.sendall(bytes((5, wanted)))
        return not (wanted == 2 and not self._socks5_login(conn))

    def decide_connect(self, host: str, port: int, family: Optional[int], order: int) -> ConnectDecision:
        """What the proxy does with a CONNECT before it answers (SOCKS5 CONNECT and HTTP/1.1 CONNECT, after the refusals of the port, of the literal of a proxy that takes names only and of the credentials).
        ``host`` is the name or the address the client wrote, ``port`` its port, ``family`` 4 or 6 when ``host`` is an address and None when it is a name, ``order`` the number of this CONNECT on this proxy (1 for the
        first; the proxy counts every CONNECT that reaches this point, whatever the answer). The answer is a ``ConnectDecision``: ``serve_after(ms)`` (``SERVE_NOW`` is the default), ``reply_after(code, ms)`` or
        ``hold_until_closed()``. Any wait is in the thread of the connection and ends when the proxy closes (``_hold``)."""
        return SERVE_NOW

    def reset_state(self) -> None:
        """Put what the class keeps between connections (a first CONNECT that waits, a greeting held once, the exit that changes after a connection) back to what a new instance has. Does nothing by default: a class that
        keeps a state overrides it, so that the run that follows another on the same process is given the stimulus a new process gives. ``begin_run`` calls it, after it has zeroed the count of the CONNECTs."""

    def begin_run(self) -> None:
        """The proxy as a new instance has it, for the run that begins: the count of the CONNECTs (``order``) back to 0, then ``reset_state``. Called by the process of the proxies on the line ``lab.RESET_COMMAND``
        (``serve``), between two runs, when no connection of the run before is still being served."""
        with self._lock:
            self._connects = 0
            self._seq = 0
        self.reset_state()

    def _arrived(self) -> int:
        """A request has arrived (its target is parsed, nothing is decided or waited for yet): its number on this proxy, 1 for the first since ``begin_run``. The record of the request carries it as ``seq``."""
        with self._lock:
            self._seq += 1
            return self._seq

    def mark(self) -> None:
        """Write a record ``{"command": "MARK", "seq": <the count of the requests that have arrived>}`` (with the fields every record has): a request with a ``seq`` up to it arrived before the mark, one after it arrived
        after. Called by the process of the proxies on the line ``lab.MARK_COMMAND`` (``read_commands``), on the request of a run that wants its own requests told from the ones of the leg before."""
        with self._lock:
            seq = self._seq
        self._record(MARK, MARKED, seq=seq)

    def declared_exit(self, family: int) -> Optional[str]:
        """The address the proxy leaves from towards a site of ``family`` where the host declares its exits (``declared_exits``): the one of that family, None when the proxy has none declared or none of that family
        (a home with IPv4 only has no IPv6 exit, and the lab binds no IPv6 address there). It is what the system would answer on a host whose addresses are all remote, and on a host whose addresses are all local to
        one adapter it is the only way for the site to see an address other than its own as the peer: a connection from the adapter to an address of the adapter has that address as its source."""
        return None if self.declared_exits is None else self.declared_exits.get(family)

    def exit_source(self, family: int, address: str, port: int) -> Optional[str]:
        """The local address a connection to ``address`` (of ``family``) leaves from: None lets the system choose, a text address binds the socket to it before it connects (``open_upstream``). The exit a class
        wants to rotate or to fix is chosen here, from the addresses of the lab, never from the host. The default is ``declared_exit`` of the family (None without declared exits: the system chooses, as on Linux); a
        class that overrides this keeps its own exit."""
        return self.declared_exit(family)

    def open_upstream(self, family: int, address: str, port: int) -> socket.socket:
        """Open the connected socket from the proxy to ``address``:``port`` (one try of ``_dial``): no delay on the socket, the connect bounded by ``CONNECT_SECONDS``, the socket back in blocking mode. It raises ``OSError``
        when the connection fails (``_dial`` goes on with the next address). A class that changes the source address overrides ``exit_source``; one that has to change the socket itself overrides this."""
        sock = socket.socket(socket.AF_INET6 if family == 6 else socket.AF_INET, socket.SOCK_STREAM)
        try:
            no_delay(sock)      # every socket the relay opens, before the connect
            sock.settimeout(CONNECT_SECONDS)
            source = self.exit_source(family, address, port)
            if source is not None:
                sock.bind((source, 0))
            time.sleep(F370_DELAY)
            sock.connect((address, port))
            sock.settimeout(None)
        except BaseException:
            sock.close()
            raise
        return sock

    def decide_associate(self) -> Optional[int]:
        """What a SOCKS5 proxy does with a UDP ASSOCIATE before its ``udp`` mode acts on it: None does what the mode does (``both``, ``v4``, ``strict`` and ``extra`` accept it and relay, ``none`` refuses it with reply 0x07, or
        0x02 where ``names_only`` is set); an int is the REP of a refusal that the class makes whatever the mode is (1 to 8: the reply is sent, no relay is made, and the record of the request is ``udp_refused`` with
        ``code`` that REP). The default is None: a proxy without a class answers as it did before this point existed."""
        return None

    def udp_forwards(self, host: str, port: int, family: Optional[int]) -> bool:
        """Whether the UDP relay forwards a datagram addressed to ``host``:``port`` (``family``: 4 or 6 for an address, None for a name): False drops it, recorded as ``dropped_class``. It is asked for each datagram of
        a whole, unfragmented request, before the destination is resolved."""
        return True

    def request_headers(self, method: str, target: str, headers: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
        """The header lines of a request of the absolute form (``GET http://host/path``) that the proxy writes to the site, in the order it writes them. ``headers`` are the lines of the client as they were split at the first
        colon (the value keeps its leading space), in the order they arrived; the proxy writes the request line in the form of the origin and ``Connection: close`` after what this returns. By default the lines
        ``Connection``, ``Keep-Alive`` and ``Proxy-*`` are left out and every other line is passed unchanged."""
        return [(k, v) for k, v in headers if k.strip().lower() not in ("connection", "keep-alive") and not k.strip().lower().startswith("proxy-")]

    def relay_response(self, conn: socket.socket, upstream: socket.socket) -> None:
        """Carry the answer of the site to the client after a request of the absolute form was written to ``upstream``, until either side closes or the proxy stops. By default the bytes pass as they are
        (``relay``: the head and the body, chunked or with a length, untouched). A class that reorders or rewrites the headers of the answer, or turns a chunked body into one with ``Content-Length``, overrides this: it
        reads the head from ``upstream`` (``_read_head``), writes its own to ``conn`` and passes the rest of the body (``relay`` passes whatever remains)."""
        relay(conn, upstream, self._stop_r)

    # ---- how a decision of ``decide_connect`` is carried out ----------------------------------------------------------------------------------------------
    def _hold(self, delay_ms: int) -> bool:
        """Wait ``delay_ms`` milliseconds, or until the proxy closes: True when the wait ran its course, False when the proxy is closing. No wait (``delay_ms`` 0) returns True at once."""
        if delay_ms <= 0:
            return True
        return not self._closing.wait(delay_ms / 1000.0)

    def _wait_for_client(self, conn: socket.socket, delay_ms: int) -> str:
        """The wait of a decision, tied to events: ``delay_ms`` milliseconds (the wait the class declares, its stimulus), but it ends at once when the proxy closes or when the client of ``conn`` goes away (EOF or reset on its
        socket: ``select`` on the socket together with the closing event, no poll). ``WAITED``: the wait ran its course. ``PROXY_CLOSING``: the proxy is closing. ``CLIENT_LEFT``: the client went away, so the caller neither dials
        nor answers. No wait (``delay_ms`` 0) returns ``WAITED`` at once. Bytes that a client sends before it was answered are left unread on a plain socket (the relay takes them; the client is then watched no more, only the
        closing is) and read and dropped on a TLS one, as ``_hold_until_closed`` drops them."""
        if delay_ms <= 0:
            return WAITED
        end = time.monotonic() + delay_ms / 1000.0
        watching = True
        while True:
            remaining = end - time.monotonic()
            if self._closing.is_set():
                return PROXY_CLOSING
            if remaining <= 0:
                return WAITED
            try:
                ready, _, _ = select.select([self._stop_r] + ([conn] if watching else []), [], [], remaining)
            except (OSError, ValueError):
                return PROXY_CLOSING if self._closing.is_set() else CLIENT_LEFT
            if self._stop_r in ready or self._closing.is_set():
                return PROXY_CLOSING
            if conn in ready:
                try:
                    if isinstance(conn, ssl.SSLSocket):
                        if not conn.recv(65536):
                            return CLIENT_LEFT
                    elif conn.recv(1, socket.MSG_PEEK):
                        watching = False
                    else:
                        return CLIENT_LEFT
                except (ssl.SSLWantReadError, ssl.SSLWantWriteError, socket.timeout):
                    pass
                except (OSError, ssl.SSLError, ValueError):
                    return CLIENT_LEFT

    def _hold_until_closed(self, conn: socket.socket) -> None:
        """Answer nothing and read what the client sends until it closes, or until the proxy stops."""
        while not self._closing.is_set():
            try:
                ready, _, _ = select.select([conn, self._stop_r], [], [])
            except (OSError, ValueError):
                return
            if self._stop_r in ready:
                return
            try:
                if not conn.recv(4096):
                    return
            except OSError:
                return

    def _connect_settled(self, conn: socket.socket, command: str, host: str, port: int, answer: Callable[[int], None], atyp: Optional[int] = None, served: Optional[Dict[str, Any]] = None, **extra: Any) -> bool:
        """Ask ``decide_connect`` and carry it out. False: serve the CONNECT (the wait of a late ``SERVE`` is over): the caller dials, and records the CONNECT with what ``served`` was given: ``delay_ms``, the wait the class made before
        it served (only when it waited, so the record of a CONNECT served at once does not change). True: the connection is settled (answered with the code of the class and recorded, held until the client closed, the client
        went away during the wait, recorded ``client_gone`` and neither dialled nor answered, or the proxy is closing): the caller returns. ``answer(code)`` writes the answer of the protocol of the caller."""
        literal = address_of(host)
        with self._lock:
            self._connects += 1
            order = self._connects
        decision = self.decide_connect(host, port, literal[0] if literal else None, order)
        shown = dict(kind=kind_of(literal[0]) if literal else KIND_NAME, target=host if literal is None or self._inside(host) else None, port=port, atyp=atyp, order=order, **extra)
        if decision.action == SERVE:
            if decision.delay_ms > 0 and served is not None:
                served["delay_ms"] = decision.delay_ms
            waited = self._wait_for_client(conn, decision.delay_ms)
            if waited == CLIENT_LEFT:
                self._record(command, CLIENT_GONE, **shown)
            return waited != WAITED
        if decision.action == HOLD:
            self._record(command, HELD, **shown)
            self._hold_until_closed(conn)
            return True
        waited = self._wait_for_client(conn, decision.delay_ms)
        if waited == WAITED:
            self._record(command, SCRIPTED_REPLY, code=decision.code, delay_ms=decision.delay_ms, **shown)
            answer(decision.code)
        elif waited == CLIENT_LEFT:
            self._record(command, CLIENT_GONE, **shown)
        return True

    # ---- one connection --------------------------------------------------------------------------------------------------------------------------
    def _note_connection(self, conn: socket.socket) -> None:
        """The records ``service`` ``accept`` (the time, the port of the peer, the process that has it) and ``first-bytes`` (the request line, or the first bytes) of a connection that arrived, with no ``proxy``, so no slice of a run holds them."""
        try:
            peer = conn.getpeername()[1]
        except OSError:
            return
        self._note_process(time.time(), peer)      # before any answer: the client still waits with its socket open, so the table of the system still holds the connection
        first = b""
        try:
            if select.select([conn], [], [], HANDSHAKE_SECONDS)[0]:
                first = conn.recv(200, socket.MSG_PEEK)
        except (OSError, ValueError):
            pass
        line = first.split(b"\r\n")[0]      # the request line only: never a header
        text = line.decode("latin-1")[:120] if b" HTTP/" in line else first[:4].hex()
        self.log({"proxy": None, "command": None, "service": "first-bytes", "road": self.config.name, "peer_port": peer, "first": text})

    def _note_process(self, arrived: float, peer: int) -> None:
        pid = None
        try:
            import psutil

            pid = next((c.pid for c in psutil.net_connections(kind="tcp") if c.laddr and c.raddr and c.laddr.port == peer and c.raddr.port == self.port), None)
        except Exception:      # a table that cannot be read leaves the process unknown, and the judgement says how many are
            pid = None
        self.log({"proxy": None, "command": None, "service": "accept", "road": self.config.name, "peer_port": peer, "time": arrived, "pid": pid})

    def _serve(self, conn: socket.socket) -> None:
        self._track(conn)
        current = conn
        self._serving.dialled = self._dialled_address(conn)
        try:
            if self.log is not None and self.config.klass in CLASSES_THAT_NOTE_CONNECTIONS:
                self._note_connection(conn)
            no_delay(conn)      # every connection the relay accepts, as Squid, nginx and a Go proxy do (see _tcp_nodelay)
            conn.settimeout(HANDSHAKE_SECONDS)
            if self.config.kind == HTTPS:
                assert self._context is not None
                current = self._context.wrap_socket(conn, server_side=True)
                self._untrack(conn)
                self._track(current)
            handler = {HTTP: self._serve_http, HTTPS: self._serve_http, SOCKS5: self._serve_socks5, SOCKS4: self._serve_socks4}[self.config.kind]
            if self.config.h2 and isinstance(current, ssl.SSLSocket) and current.selected_alpn_protocol() == "h2":
                handler = self._serve_h2
            handler(current)
        except ProtocolError as failure:
            self._record("?", BAD_REQUEST, error=str(failure))
        except (OSError, ssl.SSLError, ValueError, struct.error):
            pass       # a peer that went away or sent a short or broken stream is not a request of the proxy
        finally:
            self._serving.dialled = None
            self._untrack(current)
            try:
                current.close()
            except OSError:
                pass

    def _dialled_address(self, conn: socket.socket) -> Optional[str]:
        """The address of the name of this proxy the client connected to (the local address of ``conn``) when the proxy listens at several (``ProxyConfig.also_listen``), else None: the record of a proxy at one address has no such field."""
        if not self.config.also_listen:
            return None
        try:
            return _unmapped(conn.getsockname()[0])
        except OSError:
            return None

    # ---- the exit --------------------------------------------------------------------------------------------------------------------------------
    def _resolve_name(self, name: str) -> List[Tuple[int, str]]:
        numeric = address_of(name)
        if numeric is not None:
            return [numeric]
        time.sleep(F370_DELAY)
        return list(self.resolve(name))

    def _candidates(self, host: str, declared_name: bool) -> Tuple[Dial, List[Tuple[int, str]]]:
        """The Dial that names the target (outcome ``ok`` while nothing has failed) and the addresses to try, in order."""
        literal = None if declared_name else address_of(host)
        if literal is not None:
            family, text = literal
            kind = kind_of(family)
            if not self._inside(text):
                return Dial(kind, None, OUTSIDE_LAB), []
            if family not in preference(self.config.policy):
                return Dial(kind, text, FAMILY_NOT_ALLOWED), []
            return Dial(kind, text, OK), [(family, text)]
        try:
            found = self._resolve_name(host)
        except (OSError, ValueError) as failure:
            return Dial(KIND_NAME, host, NO_ADDRESS, detail=type(failure).__name__), []
        usable = [(f, a) for f, a in found if self._inside(a)]
        chosen = order(self.config.policy, usable)
        if not chosen:
            return Dial(KIND_NAME, host, OUTSIDE_LAB if found and not usable else NO_ADDRESS), []
        return Dial(KIND_NAME, host, OK), chosen

    def _dial(self, host: str, port: int, declared_name: bool = False) -> Dial:
        dial, candidates = self._candidates(host, declared_name)
        if dial.outcome != OK:
            return dial
        failures = []
        for family, text in candidates:
            try:
                sock = self.open_upstream(family, text, port)
                try:
                    with self._lock:
                        self._upstream_peers.add(tuple(sock.getsockname()[:2]))
                        self._upstream_links.append((tuple(sock.getsockname()[:2]), tuple(sock.getpeername()[:2])))
                except OSError:
                    sock.close()
                    raise
            except OSError as failure:
                failures.append("%s" % type(failure).__name__)
                continue
            dial.family, dial.upstream = family, sock
            return dial
        dial.outcome, dial.detail = CONNECT_FAILED, ",".join(failures)
        return dial

    # ---- HTTP and HTTPS ----------------------------------------------------------------------------------------------------------------------------
    @staticmethod
    def _read_head(conn: socket.socket) -> Tuple[bytes, bytes]:
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(65536)
            if not chunk:
                raise ConnectionError("the client closed before the end of the request head")
            data += chunk
            if len(data) > HEAD_LIMIT:
                raise ProtocolError("a request head of more than %d bytes" % HEAD_LIMIT)
        head, _, rest = data.partition(b"\r\n\r\n")
        return head, rest

    @staticmethod
    def _status(conn: socket.socket, status: int, reason: str, extra: str = "") -> None:
        conn.sendall(("HTTP/1.1 %d %s\r\n%sContent-Length: %d\r\nConnection: close\r\n\r\n" % (status, reason, extra, len(REFUSAL_BODY))).encode("latin-1") + REFUSAL_BODY)

    def _serve_http(self, conn: socket.socket) -> None:
        head, rest = self._read_head(conn)
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) != 3 or not parts[2].startswith("HTTP/"):
            raise ProtocolError("a request line that is not HTTP: %r" % lines[0][:60])
        method, target, _version = parts
        headers = [tuple(line.split(":", 1)) for line in lines[1:] if ":" in line]
        by_name = {key.strip().lower(): value.strip() for key, value in headers}
        split = None
        if method == "CONNECT":
            host, _, port_text = target.rpartition(":")
            if not host or not port_text.isdigit():
                self._status(conn, 400, "Bad Request")
                raise ProtocolError("a CONNECT target that is not host:port")
            host, port, form = host.strip("[]"), int(port_text), "connect"
        else:
            split = urlsplit(target)
            if split.scheme != "http" or not split.hostname:
                self._status(conn, 400, "Bad Request")
                raise ProtocolError("a request target that is neither CONNECT host:port nor an absolute http URL")
            host, port, form = split.hostname, split.port or 80, "absolute"
        seq = self._arrived()      # the request has arrived: its target is parsed, nothing is decided or waited for yet
        if method == "CONNECT" and self._connect_port_refused(method, host, port, form=form, seq=seq):       # Squid checks the port before the credentials
            self._status(conn, 403, "Forbidden")
            return
        if method == "CONNECT" and self._literal_refused(method, host, port, form=form, status=403, seq=seq):
            self._status(conn, 403, "Forbidden")
            return
        if self.config.user is not None:
            expected = "Basic " + b64encode(("%s:%s" % (self.config.user, self.config.password)).encode("utf-8")).decode("ascii")
            if by_name.get("proxy-authorization") != expected:
                literal = address_of(host)
                self._record(method, AUTH_FAILED, kind=kind_of(literal[0]) if literal else KIND_NAME, target=host if literal is None or self._inside(host) else None, port=port, form=form, seq=seq)
                self._status(conn, 407, "Proxy Authentication Required", 'Proxy-Authenticate: Basic realm="lab"\r\n')
                return
        served: Dict[str, Any] = {"seq": seq}
        if method == "CONNECT" and self._connect_settled(conn, method, host, port, lambda code: self._status(conn, code, STATUS_REASONS.get(code, "Error")), served=served, form=form, seq=seq):
            return
        dial = self._dial(host, port)
        self._record_dial(method, dial, port, form=form, **served)
        if dial.outcome != OK:
            code = 403 if dial.outcome == OUTSIDE_LAB else 502
            self._status(conn, code, "Forbidden" if code == 403 else "Bad Gateway")
            return
        upstream = dial.upstream
        assert upstream is not None
        try:
            conn.settimeout(None)
            if method == "CONNECT":
                conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                outgoing = rest
            else:
                assert split is not None
                path = (split.path or "/") + ("?" + split.query if split.query else "")
                passed = "".join("%s:%s\r\n" % (k, v) for k, v in self.request_headers(method, target, headers))
                outgoing = ("%s %s HTTP/1.1\r\n%sConnection: close\r\n\r\n" % (method, path, passed)).encode("latin-1") + rest
            if outgoing:
                upstream.sendall(outgoing)
            if method == "CONNECT":
                relay(conn, upstream, self._stop_r)
            else:
                self.relay_response(conn, upstream)
        finally:
            upstream.close()

    # ---- HTTP/2: CONNECT in a stream (RFC 9113 section 8.5) ------------------------------------------------------------------------------------------
    @staticmethod
    def _h2_flush(conn: Any, link: _H2Link) -> None:
        """What the connection has to say goes to the outbox of the TLS socket, and what the socket takes now is sent; an error of the send is raised."""
        out = conn.data_to_send()
        if out:
            link.out.put(out)
        link.out.pump()

    @staticmethod
    def _h2_window(conn: Any, stream_id: int) -> int:
        try:
            return int(conn.local_flow_control_window(stream_id))
        except h2_exceptions.ProtocolError:
            return 0

    @staticmethod
    def _h2_ack(conn: Any, stream_id: int, length: int) -> None:
        try:
            conn.acknowledge_received_data(length, stream_id)
        except h2_exceptions.ProtocolError:
            pass       # a stream that is already closed: the window of the connection is given back all the same

    def _serve_h2(self, tls: socket.socket) -> None:
        """One worker (the job of the connection) for each h2 connection: the TLS socket and the socket to the site of each tunnel stream, until the client ends the connection or the proxy stops. Every socket is not blocking and has
        its outbox: an incomplete record of the client, a site that does not read, a client that does not read each stop the one direction that cannot move, and no other stream."""
        tls.setblocking(False)
        link = _H2Link(tls)
        conn = h2_connection.H2Connection(config=h2_config.H2Configuration(client_side=False, header_encoding=None))
        conn.initiate_connection()
        tunnels: Dict[int, _Tunnel] = {}
        try:
            while True:
                if self._h2_receive(conn, link, tunnels):
                    return
                self._h2_hand_over(conn, tunnels)
                self._h2_flush(conn, link)
                readers: List[socket.socket] = [self._stop_r]
                writers: List[socket.socket] = []
                (writers if link.read_wants == "w" else readers).append(tls)
                if link.out:
                    (readers if link.out.wants == "r" else writers).append(tls)
                reading = {t.upstream: sid for sid, t in tunnels.items() if t.up_open and self._h2_window(conn, sid) > 0} if len(link.out) < RELAY_BOUND else {}
                readers += list(reading)
                writers += [t.upstream for t in tunnels.values() if t.to_site]
                ready, _, _ = select.select(readers, writers, [])
                if self._stop_r in ready:
                    return
                for upstream in [u for u in ready if u in reading]:
                    if reading[upstream] in tunnels:
                        self._h2_from_site(conn, tunnels, reading[upstream])
        finally:
            for tunnel in tunnels.values():
                tunnel.upstream.close()

    def _h2_receive(self, conn: Any, link: _H2Link, tunnels: Dict[int, _Tunnel]) -> bool:
        """Read and handle what the client sent, if it sent something complete; True when the connection is over."""
        data, wants = _recv(link.tls, 65536)
        if data is None:
            link.read_wants = wants
            return False
        link.read_wants = "r"
        if not data:
            return True
        while isinstance(link.tls, ssl.SSLSocket) and link.tls.pending():
            more, _ = _recv(link.tls, link.tls.pending())
            if not more:
                break
            data += more
        try:
            events = conn.receive_data(data)
        except h2_exceptions.ProtocolError:
            self._h2_flush(conn, link)
            return True
        over = False
        for event in events:
            try:
                if isinstance(event, h2_events.RequestReceived):
                    self._h2_request(conn, tunnels, event)
                elif isinstance(event, h2_events.DataReceived):
                    self._h2_from_client(conn, tunnels, event)
                elif isinstance(event, h2_events.StreamEnded):
                    tunnel = tunnels.get(event.stream_id)
                    if tunnel is not None:
                        tunnel.client_open = False       # the end is passed to the site by ``_h2_hand_over`` when the bytes before it are sent
                elif isinstance(event, h2_events.StreamReset):
                    self._h2_drop(conn, tunnels, event.stream_id, reset=False)
                elif isinstance(event, h2_events.ConnectionTerminated):
                    over = True
            except h2_exceptions.ProtocolError:
                pass       # a stream that is already closed: nothing left to answer
        self._h2_flush(conn, link)
        return over

    def _h2_hand_over(self, conn: Any, tunnels: Dict[int, _Tunnel]) -> None:
        """Give each site the bytes its tunnel owes it, as far as the socket takes them; acknowledge to the client the data the site has taken (and no earlier: the buffer of a tunnel is bounded by its
        window); pass on the end of the client once its bytes are sent."""
        for stream_id, tunnel in list(tunnels.items()):
            try:
                tunnel.to_site.pump()
            except OSError:
                self._h2_drop(conn, tunnels, stream_id, reset=True)
                continue
            taken = tunnel.queued - len(tunnel.to_site)
            while tunnel.acks and tunnel.acks[0][0] <= taken:
                self._h2_ack(conn, stream_id, tunnel.acks.popleft()[1])
            if not tunnel.client_open and not tunnel.to_site and not tunnel.write_closed:
                tunnel.write_closed = True
                try:
                    tunnel.upstream.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                if not tunnel.up_open:
                    self._h2_drop(conn, tunnels, stream_id, reset=False)

    def _h2_drop(self, conn: Any, tunnels: Dict[int, _Tunnel], stream_id: int, reset: bool) -> None:
        tunnel = tunnels.pop(stream_id, None)
        if tunnel is not None:
            tunnel.upstream.close()
            while tunnel.acks:       # the data the site never took is given back to the window of the connection
                self._h2_ack(conn, stream_id, tunnel.acks.popleft()[1])
        if reset:
            try:
                conn.reset_stream(stream_id)
            except h2_exceptions.ProtocolError:
                pass

    def _h2_from_client(self, conn: Any, tunnels: Dict[int, _Tunnel], event: Any) -> None:
        tunnel = tunnels.get(event.stream_id)
        if tunnel is None:
            self._h2_ack(conn, event.stream_id, event.flow_controlled_length)
            return
        tunnel.to_site.put(event.data)
        tunnel.queued += len(event.data)
        tunnel.acks.append((tunnel.queued, event.flow_controlled_length))

    def _h2_from_site(self, conn: Any, tunnels: Dict[int, _Tunnel], stream_id: int) -> None:
        tunnel = tunnels[stream_id]
        try:
            data = tunnel.upstream.recv(max(1, min(65536, self._h2_window(conn, stream_id), conn.max_outbound_frame_size)))
        except BlockingIOError:
            return
        except OSError:
            data = b""
        try:
            if data:
                conn.send_data(stream_id, data)
                return
            tunnel.up_open = False
            conn.end_stream(stream_id)
        except h2_exceptions.ProtocolError:
            self._h2_drop(conn, tunnels, stream_id, reset=False)
            return
        if not tunnel.client_open and not tunnel.to_site:
            self._h2_drop(conn, tunnels, stream_id, reset=False)

    def _h2_request(self, conn: Any, tunnels: Dict[int, _Tunnel], event: Any) -> None:
        stream_id = event.stream_id
        first: Dict[str, str] = {}
        for name, value in event.headers:
            first.setdefault(name.decode("latin-1"), value.decode("utf-8", "replace"))
        method, authority = first.get(":method"), first.get(":authority")

        def refuse(status: int) -> None:
            conn.send_headers(stream_id, [(":status", str(status))], end_stream=True)

        if method != "CONNECT":
            self._record(method or "?", BAD_REQUEST, form="h2", authority=authority, status=405)
            refuse(405)
            return
        seq = self._arrived()      # the CONNECT has arrived, before anything is decided
        parsed = parse_authority(authority or "")
        if parsed is not None and self._connect_port_refused("CONNECT", parsed[0], parsed[1], form="h2", authority=authority, seq=seq):        # before the credentials, as in HTTP/1.1
            refuse(403)
            return
        if self.config.user is not None:
            expected = "Basic " + b64encode(("%s:%s" % (self.config.user, self.config.password)).encode("utf-8")).decode("ascii")
            if first.get("proxy-authorization") != expected:
                self._record("CONNECT", AUTH_FAILED, form="h2", authority=authority, status=407, seq=seq)
                conn.send_headers(stream_id, [(":status", "407"), ("proxy-authenticate", 'Basic realm="lab"')], end_stream=True)
                return
        if parsed is None:
            self._record("CONNECT", BAD_AUTHORITY, form="h2", authority=authority, status=400, seq=seq)
            refuse(400)
            return
        host, port = parsed
        dial = self._dial(host, port)
        status = 200 if dial.outcome == OK else 403 if dial.outcome == OUTSIDE_LAB else 502
        self._record_dial("CONNECT", dial, port, form="h2", authority=None if dial.outcome == OUTSIDE_LAB else authority, status=status, seq=seq)
        if dial.outcome != OK or dial.upstream is None:
            refuse(status)
            return
        conn.send_headers(stream_id, [(":status", "200")])
        tunnels[stream_id] = _Tunnel(dial.upstream)

    # ---- SOCKS4 and SOCKS4a --------------------------------------------------------------------------------------------------------------------------
    def _serve_socks4(self, conn: socket.socket) -> None:
        _version, command, port, packed = struct.unpack(">BBH4s", recv_opening(conn, 8, 4, "SOCKS4"))
        self._read_until_nul(conn)         # the user id: no proxy of the lab asks for it
        name = None
        if packed[:3] == b"\x00\x00\x00" and packed[3] != 0:
            name = self._read_until_nul(conn).decode("utf-8", "replace")
        if command != 1:
            self._record("CMD%d" % command, NOT_SUPPORTED, port=port)
            conn.sendall(struct.pack(">BBH4s", 0, 0x5B, 0, bytes(4)))
            return
        seq = self._arrived()
        dial = self._dial(name, port, declared_name=True) if name is not None else self._dial(socket.inet_ntop(socket.AF_INET, packed), port)
        self._record_dial("CONNECT", dial, port, seq=seq)
        if dial.outcome != OK:
            conn.sendall(struct.pack(">BBH4s", 0, 0x5B, 0, bytes(4)))
            return
        upstream = dial.upstream
        assert upstream is not None
        try:
            conn.sendall(struct.pack(">BBH4s", 0, 0x5A, 0, bytes(4)))
            conn.settimeout(None)
            relay(conn, upstream, self._stop_r)
        finally:
            upstream.close()

    @staticmethod
    def _read_until_nul(conn: socket.socket, limit: int = 512) -> bytes:
        data = b""
        while True:
            byte = recv_exact(conn, 1)
            if byte == b"\x00":
                return data
            data += byte
            if len(data) > limit:
                raise ProtocolError("a SOCKS4 string of more than %d bytes" % limit)

    # ---- SOCKS5 ----------------------------------------------------------------------------------------------------------------------------------
    def _serve_socks5(self, conn: socket.socket) -> None:
        if not self.socks5_negotiate(conn):
            return
        version, command, _reserved, atyp = recv_exact(conn, 4)
        if version != 5:
            raise ProtocolError("a SOCKS5 request with version byte %d" % version)
        if atyp == ATYP_V4:
            host = socket.inet_ntop(socket.AF_INET, recv_exact(conn, 4))
        elif atyp == ATYP_V6:
            host = socket.inet_ntop(socket.AF_INET6, recv_exact(conn, 16))
        elif atyp == ATYP_NAME:
            host = recv_exact(conn, recv_exact(conn, 1)[0]).decode("utf-8", "replace")
        else:
            self._record("?", BAD_REQUEST, atyp=atyp)
            conn.sendall(socks5_reply(0x08))
            return
        (port,) = struct.unpack(">H", recv_exact(conn, 2))
        if command == 1:
            self._socks5_connect(conn, atyp, host, port)
        elif command == 3:
            self._socks5_associate(conn, atyp, host, port)
        else:
            self._record("BIND" if command == 2 else "CMD%d" % command, NOT_SUPPORTED, atyp=atyp, port=port)
            conn.sendall(socks5_reply(0x07))

    def _socks5_login(self, conn: socket.socket) -> bool:
        recv_exact(conn, 1)
        user = recv_exact(conn, recv_exact(conn, 1)[0]).decode("utf-8", "replace")
        password = recv_exact(conn, recv_exact(conn, 1)[0]).decode("utf-8", "replace")
        if (user, password) == (self.config.user, self.config.password):
            conn.sendall(b"\x01\x00")
            return True
        self._record("AUTH", AUTH_FAILED)
        conn.sendall(b"\x01\x01")
        return False

    #: The SOCKS5 reply code of each outcome of a failed dial (RFC 1928 section 6).
    _REPLY = {OUTSIDE_LAB: 0x02, FAMILY_NOT_ALLOWED: 0x03, NO_ADDRESS: 0x04, CONNECT_FAILED: 0x05}

    def _socks5_connect(self, conn: socket.socket, atyp: int, host: str, port: int) -> None:
        seq = self._arrived()      # the CONNECT has arrived: its target is parsed, nothing is decided or waited for yet
        if self._literal_refused("CONNECT", host, port, atyp, seq=seq):
            conn.sendall(socks5_reply(0x02))
            return
        served: Dict[str, Any] = {"seq": seq}
        if self._connect_settled(conn, "CONNECT", host, port, lambda code: conn.sendall(socks5_reply(code)), atyp, served, seq=seq):
            return
        dial = self._dial(host, port, declared_name=atyp == ATYP_NAME)
        self._record_dial("CONNECT", dial, port, atyp, **served)
        if dial.outcome != OK:
            conn.sendall(socks5_reply(self._REPLY[dial.outcome]))
            return
        upstream = dial.upstream
        assert upstream is not None
        try:
            local = upstream.getsockname()
            conn.sendall(socks5_reply(0x00, _unmapped(local[0]), local[1]))
            conn.settimeout(None)
            relay(conn, upstream, self._stop_r)
        finally:
            upstream.close()

    # ---- SOCKS5 UDP ----------------------------------------------------------------------------------------------------------------------------------
    def _socks5_associate(self, conn: socket.socket, atyp: int, host: str, port: int) -> None:
        seq = self._arrived()
        literal = address_of(host) if atyp != ATYP_NAME else None
        requested = kind_of(literal[0]) if literal else KIND_NAME
        refused = self.decide_associate()
        if refused is not None:
            if not 1 <= refused <= 8:
                raise ValueError("a refusal of UDP ASSOCIATE is a SOCKS5 REP from 1 to 8, got %r" % (refused,))
            self._record("UDP_ASSOCIATE", UDP_REFUSED, kind=requested, atyp=atyp, code=refused, seq=seq)
            conn.sendall(socks5_reply(refused))
            return
        if self.config.udp == UDP_NONE:
            self._record("UDP_ASSOCIATE", UDP_REFUSED, kind=requested, atyp=atyp, seq=seq)
            conn.sendall(socks5_reply(0x02 if self.config.names_only else 0x07))      # the answer of a provider that takes names only on its endpoint without UDP (THE NAMES ONLY)
            return
        local = _unmapped(conn.getsockname()[0])
        relay_socket = socket.socket(socket.AF_INET6 if ":" in local else socket.AF_INET, socket.SOCK_DGRAM)
        declared_ip: Optional[str] = None
        declared_port: Optional[int] = None
        if self.config.udp == UDP_STRICT:
            if literal is not None and not ipaddress.ip_address(literal[1]).is_unspecified:
                declared_ip = literal[1]
            declared_port = port or None
        association = _Association(_unmapped(conn.getpeername()[0]), relay_socket, declared_ip, declared_port)
        try:
            relay_socket.bind((local, 0))
            conn.sendall(socks5_reply(0x00, local, relay_socket.getsockname()[1]))
            conn.settimeout(None)
            self._record("UDP_ASSOCIATE", OK, kind=requested, atyp=atyp, port=port, seq=seq)
            self._udp_loop(conn, association)
        finally:
            for sock in list(association.exits.values()) + [relay_socket]:
                sock.close()
            self._record("UDP_ASSOCIATE", CLOSED, kind=requested, atyp=atyp, seq=seq)

    def _udp_loop(self, control: socket.socket, association: _Association) -> None:
        """One worker (the job of the control connection) for each association: the client's datagrams, the replies of the exit sockets, and the control connection, until the control connection ends or the proxy stops. When the control connection ends by its EOF the datagrams the relay already
        received belong to the association (RFC 1928 section 7: it lasts as long as the control connection, and a datagram that arrived while it was alive was sent to it), so they are read before the loop returns (``_udp_drain``): the order in which the EOF and the datagrams become
        readable is the order of the kernel, and a relay that guarded the control first lost the datagrams that were already there. A stop of the proxy returns at once."""
        while True:
            watched = [control, association.relay, self._stop_r] + list(association.exits.values())
            ready, _, _ = select.select(watched, [], [])
            if self._stop_r in ready:
                return
            if control in ready:
                try:
                    if not control.recv(4096):
                        self._udp_drain(association)
                        return
                except OSError:
                    return
            if association.relay in ready:
                self._udp_out(association)
            for sock in [s for s in association.exits.values() if s in ready]:
                self._udp_in(association, sock)

    def _udp_drain(self, association: _Association) -> None:
        """Every datagram the relay already holds goes through ``_udp_out`` as the ones of the loop do (the same records), each read once ``select`` says it is there (a look with no wait, so the socket keeps its mode), until the relay holds none; an error of the socket ends it."""
        try:
            while select.select([association.relay], [], [], 0)[0]:
                self._udp_out(association)
        except (OSError, ValueError):
            return

    def _udp_record(self, direction: str, outcome: str, *, atyp: Optional[int] = None, host: Optional[str] = None, kind: Optional[str] = None, port: Optional[int] = None,
                    family: Optional[int] = None, size: int = 0, **extra: Any) -> None:
        shown = host if host is not None and (kind == KIND_NAME or self._inside(host)) else None
        self._record("UDP", outcome, kind=kind, target=shown, port=port, atyp=atyp, family=family, direction=direction, size=size, **extra)

    def _udp_out(self, association: _Association) -> None:
        try:
            packet, source = association.relay.recvfrom(65535)
        except OSError:
            return       # Windows reports an ICMP "port unreachable" of an earlier datagram as a reset on the next read
        ip = _unmapped(source[0])
        strict = self.config.udp == UDP_STRICT
        if ip != association.client_ip:
            if strict:
                self._udp_record("out", DROPPED_SOURCE, size=len(packet), source_port=source[1], reason="address")
            return
        if strict:
            reason = None
            if association.declared_ip is not None and ip != association.declared_ip:
                reason = "declared"
            elif association.declared_port is not None and source[1] != association.declared_port:
                reason = "declared"
            elif association.bound is not None and (ip, source[1]) != association.bound:
                reason = "bound"
            if reason is not None:
                self._udp_record("out", DROPPED_SOURCE, size=len(packet), source_port=source[1], reason=reason)
                return
            association.bound = (ip, source[1])
        association.client = source
        parsed = parse_udp(packet)
        if parsed is None:
            self._udp_record("out", BAD_REQUEST, size=len(packet))
            return
        frag, atyp, host, port, payload = parsed
        literal = None if atyp == ATYP_NAME else address_of(host)
        kind = kind_of(literal[0]) if literal else KIND_NAME
        if frag != 0:
            self._udp_record("out", DROPPED_FRAGMENT, atyp=atyp, host=host, kind=kind, port=port, size=len(payload))
            return
        if not self.udp_forwards(host, port, literal[0] if literal else None):
            self._udp_record("out", DROPPED_CLASS, atyp=atyp, host=host, kind=kind, port=port, size=len(payload))
            return
        if self.config.udp in (UDP_BOTH, UDP_STRICT):
            allowed = preference(self.config.policy)
        elif self.config.udp == UDP_EXTRA:
            allowed = (4, 6)
        else:
            allowed = (4,)
        try:
            found = [literal] if literal else self._resolve_name(host)
        except (OSError, ValueError):
            self._udp_record("out", NO_ADDRESS, atyp=atyp, host=host, kind=kind, port=port, size=len(payload))
            return
        usable = [(f, a) for f, a in found if self._inside(a)]
        if found and not usable:
            self._udp_record("out", OUTSIDE_LAB, atyp=atyp, host=host, kind=kind, port=port, size=len(payload))
            return
        if kind == KIND_NAME:
            candidates = [(f, a) for f, a in order(self.config.policy, usable) if f in allowed]
        else:
            candidates = [(f, a) for f, a in usable if f in allowed]
        if not candidates:
            self._udp_record("out", DROPPED_FAMILY if usable else NO_ADDRESS, atyp=atyp, host=host, kind=kind, port=port,
                             family=usable[0][0] if usable else None, size=len(payload))
            return
        family, text = candidates[0]
        sock = association.exits.get(family)
        if sock is None:
            sock = socket.socket(socket.AF_INET6 if family == 6 else socket.AF_INET, socket.SOCK_DGRAM)
            if family == 6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.bind((self.declared_exit(family) or (lab.ANY6 if family == 6 else ANY4), 0))      # the datagram leaves from the exit the TCP leaves from: the STUN behind the relay reads the same address
            association.exits[family] = sock
        try:
            sock.sendto(payload, (text, port))
        except OSError:
            self._udp_record("out", SEND_FAILED, atyp=atyp, host=host, kind=kind, port=port, family=family, size=len(payload))
            return
        self._udp_record("out", FORWARDED, atyp=atyp, host=host, kind=kind, port=port, family=family, size=len(payload))

    def _udp_in(self, association: _Association, sock: socket.socket) -> None:
        try:
            data, source = sock.recvfrom(65535)
        except OSError:
            return
        host = _unmapped(source[0])
        literal = address_of(host)
        if literal is None:
            return
        family, text = literal
        atyp = ATYP_V4 if family == 4 else ATYP_V6
        if not self._inside(text):
            self._udp_record("in", OUTSIDE_LAB, atyp=atyp, kind=kind_of(family), port=source[1], family=family, size=len(data))
            return
        if association.client is None:
            self._udp_record("in", "dropped_no_client", atyp=atyp, host=text, kind=kind_of(family), port=source[1], family=family, size=len(data))
            return
        header = b"\x00\x00\x00" + encode_address(text) + struct.pack(">H", source[1])
        try:
            association.relay.sendto(header + data, association.client)
        except OSError:
            self._udp_record("in", SEND_FAILED, atyp=atyp, host=text, kind=kind_of(family), port=source[1], family=family, size=len(data))
            return
        self._udp_record("in", DELIVERED, atyp=atyp, host=text, kind=kind_of(family), port=source[1], family=family, size=len(data))


# ---------------------------------------------------------------------------------------------------------------------------------------------- a proxy that carries a name and nothing else

#: A one-pixel PNG: the image a page of ``PageSite`` has.
_PIXEL_PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
#: How long ``PageSite.close`` waits for the accept loop and the idle workers to end, in seconds: a bound for a hang, never a pace.
_PAGE_SITE_STOP_SECONDS = 30.0


class PageSite:
    """A small site of the lab: ``GET /`` answers an HTML page that holds ``marker``, a style sheet, a script and an image, and ``GET /style.css``, ``/app.js`` and ``/pixel.png`` answer them; every other path is a 404. Served over plain HTTP,
    or over TLS when ``context`` is given (the certificate the context holds is the one a client is shown). ``requests`` lists, in the order they were made, ``{"host": the Host header, "path": the target}`` of every request it answered
    or refused; a connection that is not an HTTP request (the first bytes of a TLS handshake sent to a site that is not TLS) is no request and is in no list. ``port`` is where it listens, on 127.0.0.1."""

    def __init__(self, marker: str, context: Optional[ssl.SSLContext] = None) -> None:
        from _servers import LocalServer

        site = self
        self.marker = marker
        self.requests: List[Dict[str, str]] = []
        files = {"/": ("text/html; charset=utf-8", ("<!doctype html><meta charset=utf-8><title>a page</title><link rel=stylesheet href=/style.css><script src=/app.js></script>"
                                                   "<body><p>%s</p><img src=/pixel.png alt=pixel width=1 height=1></body>" % marker).encode("utf-8")),
                 "/style.css": ("text/css", b"p { color: #123456 }"),
                 "/app.js": ("text/javascript", b"document.documentElement.setAttribute('data-ran', '1');"),
                 "/pixel.png": ("image/png", _PIXEL_PNG)}

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self) -> None:
                if context is not None:
                    self.request = context.wrap_socket(self.request, server_side=True)      # the handshake is made in the thread of the connection
                super().setup()

            def do_GET(self) -> None:  # noqa: N802
                site.requests.append({"host": self.headers.get("Host", ""), "path": self.path})
                found = files.get(self.path)
                if found is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", found[0])
                self.send_header("Content-Length", str(len(found[1])))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(found[1])

            def log_message(self, *args: Any) -> None:
                pass

        workers = lab.Workers("page-site", lab.note_to_stderr)
        workers.start()      # every worker runs before the first connection is accepted

        class Server(LocalServer):
            def handle_error(self, request: Any, client_address: Any) -> None:
                pass

            def process_request(self, request: Any, client_address: Any) -> None:
                """Each connection is handed to an idle worker of the pool: no thread is born for it (what ``socketserver.ThreadingMixIn.process_request`` would do)."""
                workers.run(self._process_request_in_worker, "page-site-connection", request, client_address)

            def _process_request_in_worker(self, request: Any, client_address: Any) -> None:
                """What ``socketserver.ThreadingMixIn.process_request_thread`` does."""
                try:
                    self.finish_request(request, client_address)
                except Exception:  # noqa: BLE001 - as the mixin: reported by ``handle_error``, never the end of the worker
                    self.handle_error(request, client_address)
                finally:
                    self.shutdown_request(request)

        self._workers = workers
        try:
            self._server = Server(("127.0.0.1", 0), Handler)
        except BaseException:
            workers.stop(_PAGE_SITE_STOP_SECONDS)
            raise
        self.port: int = self._server.server_address[1]
        self._loop = workers.run(self._server.serve_forever, "page-site-loop")      # the accept loop is a job of the pool, not a thread of its own

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._loop.join(_PAGE_SITE_STOP_SECONDS)
        self._workers.stop(_PAGE_SITE_STOP_SECONDS)


class NameTunnelProxy(Proxy):
    """A proxy that takes a CONNECT by NAME and refuses everything else, and ends every tunnel at the server ``route(name, port)`` says, whatever name and port were asked. It never resolves a name and never connects to
    an address a client names, so a name that no resolver knows loads through it, and the name of a provider's own host (the one a DNS-over-HTTPS client asks for) ends at whatever server ``route`` gives it, which may not speak
    what the client says: that lookup gets no answer. The class models an endpoint that carries names only, and that is closed to the rest of the protocol.

    SOCKS5 (``config.kind``): the greeting is answered with the method 2 (username and password, RFC 1929) when ``demand_credentials``, with the method 0 otherwise, and a client that offers no such method gets 0xFF; any username and
    password is accepted with status 0, and is kept in ``credentials``. A CONNECT whose address type is DOMAINNAME and whose text is not an IP literal is answered 0 with the bound address 0.0.0.0:0 and tunnelled. A CONNECT with an IPv4
    or IPv6 address (or a DOMAINNAME that is a literal), UDP ASSOCIATE, BIND and any other command are answered 7 (command not supported) with address type 1 and 0.0.0.0:0, and the connection is closed.

    HTTP (``config.kind``): a request that is not a CONNECT is answered 405. With ``demand_credentials`` a CONNECT without Basic credentials is answered 407 with ``Proxy-Authenticate: Basic``, and any Basic credentials are accepted
    and kept in ``credentials``. A CONNECT to a literal address is answered 403; a CONNECT by name is answered 200 and tunnelled.

    ``records`` holds one dict per request (``command``, ``target_kind``, ``target``, ``port``, ``atyp`` and ``outcome``: the record of :class:`Proxy`), and the notes of the pool of workers (which have no ``command``)."""

    def __init__(self, config: ProxyConfig, route: Callable[[str, int], Tuple[str, int]], demand_credentials: bool = True) -> None:
        if config.kind not in (HTTP, SOCKS5):
            raise ValueError("proxy %r: a proxy that carries a name is http or socks5, not %s" % (config.name, config.kind))
        self.records: List[Dict[str, Any]] = []
        super().__init__(config, lambda name: [], self.records.append)
        self.route = route
        self.demand_credentials = demand_credentials
        #: The ``(username, password)`` of every login the proxy accepted, in the order they arrived.
        self.credentials: List[Tuple[str, str]] = []

    def names_carried(self) -> List[str]:
        """The names of the CONNECTs the proxy tunnelled, in the order they arrived."""
        return [r["target"] for r in list(self.records) if r.get("command") == "CONNECT" and r.get("outcome") == OK and r.get("target_kind") == KIND_NAME]

    def _tunnel(self, conn: socket.socket, name: str, port: int, opened: bytes, failed: bytes, rest: bytes = b"", **record: Any) -> None:
        """Connect to the server ``route`` gives for ``name`` and ``port``, write the record, send ``opened`` (``failed`` when the server cannot be reached) and carry the bytes both ways."""
        host, to_port = self.route(name, port)
        try:
            upstream = socket.create_connection((host, to_port), CONNECT_SECONDS)
        except OSError as failure:
            self._record("CONNECT", CONNECT_FAILED, kind=KIND_NAME, target=name, port=port, error=type(failure).__name__, **record)
            conn.sendall(failed)
            return
        try:
            no_delay(upstream)
            self._record("CONNECT", OK, kind=KIND_NAME, target=name, port=port, **record)
            conn.sendall(opened)
            conn.settimeout(None)
            if rest:
                upstream.sendall(rest)
            relay(conn, upstream, self._stop_r)
        finally:
            upstream.close()

    def _serve_socks5(self, conn: socket.socket) -> None:
        _version, count = recv_opening(conn, 2, 5, "SOCKS5")
        methods = recv_exact(conn, count)
        wanted = 2 if self.demand_credentials else 0
        if wanted not in methods:
            self._record("AUTH", NO_METHOD)
            conn.sendall(b"\x05\xff")
            return
        conn.sendall(bytes((5, wanted)))
        if wanted == 2:
            recv_exact(conn, 1)
            user = recv_exact(conn, recv_exact(conn, 1)[0]).decode("utf-8", "replace")
            password = recv_exact(conn, recv_exact(conn, 1)[0]).decode("utf-8", "replace")
            self.credentials.append((user, password))
            conn.sendall(b"\x01\x00")
        version, command, _reserved, atyp = recv_exact(conn, 4)
        if version != 5:
            raise ProtocolError("a SOCKS5 request with version byte %d" % version)
        if atyp == ATYP_V4:
            host = socket.inet_ntop(socket.AF_INET, recv_exact(conn, 4))
        elif atyp == ATYP_V6:
            host = socket.inet_ntop(socket.AF_INET6, recv_exact(conn, 16))
        elif atyp == ATYP_NAME:
            host = recv_exact(conn, recv_exact(conn, 1)[0]).decode("utf-8", "replace")
        else:
            self._record("?", BAD_REQUEST, atyp=atyp)
            conn.sendall(socks5_reply(0x07))
            return
        (port,) = struct.unpack(">H", recv_exact(conn, 2))
        literal = address_of(host)
        if command == 1 and atyp == ATYP_NAME and literal is None:
            self._tunnel(conn, host, port, socks5_reply(0x00, "0.0.0.0", 0), socks5_reply(0x05), atyp=atyp)
            return
        shown = {1: "CONNECT", 2: "BIND", 3: "UDP_ASSOCIATE"}.get(command, "CMD%d" % command)
        self._record(shown, LITERAL_REFUSED if command == 1 else NOT_SUPPORTED, kind=kind_of(literal[0]) if literal else KIND_NAME, target=host if literal and self._inside(host) else None, port=port, atyp=atyp)
        conn.sendall(socks5_reply(0x07))

    def _serve_http(self, conn: socket.socket) -> None:
        head, rest = self._read_head(conn)
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) != 3 or not parts[2].startswith("HTTP/"):
            raise ProtocolError("a request line that is not HTTP: %r" % lines[0][:60])
        method, target, _version = parts
        by_name = {key.strip().lower(): value.strip() for key, _sep, value in (line.partition(":") for line in lines[1:] if ":" in line)}
        host, _sep, port_text = target.rpartition(":")
        if method != "CONNECT" or not host or not port_text.isdigit():
            self._record(method, NOT_SUPPORTED, form="connect" if method == "CONNECT" else "absolute")
            self._status(conn, 405, "Method Not Allowed")
            return
        host, port = host.strip("[]"), int(port_text)
        if self.demand_credentials:
            given = by_name.get("proxy-authorization", "")
            login = None
            if given[:6].lower() == "basic ":
                try:
                    user, _colon, password = b64decode(given[6:]).decode("utf-8").partition(":")
                    login = (user, password)
                except (ValueError, UnicodeDecodeError):
                    login = None
            if login is None:
                self._record("CONNECT", AUTH_FAILED, kind=KIND_NAME, target=host if address_of(host) is None else None, port=port, form="connect")
                self._status(conn, 407, "Proxy Authentication Required", 'Proxy-Authenticate: Basic realm="lab"\r\n')
                return
            self.credentials.append(login)
        literal = address_of(host)
        if literal is not None:
            self._record("CONNECT", LITERAL_REFUSED, kind=kind_of(literal[0]), target=host if self._inside(host) else None, port=port, form="connect")
            self._status(conn, 403, "Forbidden")
            return
        self._tunnel(conn, host, port, b"HTTP/1.1 200 Connection Established\r\n\r\n", b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n", rest, form="connect")


# ---------------------------------------------------------------------------------------------------------------------------------------------- the command line

def workers_note(log: Optional[Log]) -> Callable[[Dict[str, Any]], None]:
    """Where a pool reports that it had to create a worker: the proxy log when there is one (the record says ``proxy`` None, so a reader that keeps the records of a proxy by name leaves it out), else the standard error."""
    if log is None:
        return lab.note_to_stderr
    return lambda record: log(dict(record, proxy=None))


def proxy_type(klass: str) -> type:
    """The class that serves a proxy of the class ``klass`` of the catalogue (``_proxy_classes.proxy_class``: the subclass of ``Proxy`` of its module), and ``Proxy`` itself when ``klass`` is empty. ``_proxy_classes`` is
    imported here and not at the top: it imports this module."""
    if not klass:
        return Proxy
    import _proxy_classes
    return _proxy_classes.proxy_class(klass)


def stdin_lines() -> Iterator[str]:
    """The lines of the standard input of the process, read from its descriptor (``os.read``) and not through ``sys.stdin``: a thread that is blocked in a buffered read when the interpreter finishes makes it abort
    ("could not acquire lock for <stdin>"), and the process of the proxies ends by the signal while that thread waits for its next line. Nothing when there is no standard input; an input that cannot be read raises
    ``OSError``, which ``read_commands`` takes for an input that ended."""
    try:
        descriptor = sys.stdin.fileno()
    except (AttributeError, OSError, ValueError):
        return
    pending = b""
    while True:
        chunk = os.read(descriptor, 4096)
        if not chunk:
            return
        *lines, pending = (pending + chunk).split(b"\n")
        for line in lines:
            yield line.decode("utf-8", "replace")


def read_commands(proxies: Sequence[Proxy], lines: Iterable[str], answer: Callable[[str], None]) -> None:
    """Read ``lines`` (the standard input of the process) until they end: the line ``lab.RESET_COMMAND`` puts every proxy of ``proxies`` back to what a new one has (``Proxy.begin_run``) and is then answered with
    ``answer(lab.RESET_LINE)``, so the answer says that ALL of them were reset; the line ``lab.MARK_COMMAND`` makes every proxy write its mark record (``Proxy.mark``) and is then answered with ``answer(lab.MARK_LINE)``,
    after the last one; any other line is ignored. The end of the lines, or lines that cannot be read (a standard input that is closed or not there), end this function and nothing else: the proxies go on until they are stopped."""
    try:
        for line in lines:
            if line.strip() == lab.RESET_COMMAND:
                for proxy in proxies:
                    proxy.begin_run()
                answer(lab.RESET_LINE)
            elif line.strip() == lab.MARK_COMMAND:
                for proxy in proxies:
                    proxy.mark()
                answer(lab.MARK_LINE)
    except (OSError, ValueError):
        pass


def serve(configs: Sequence[ProxyConfig], resolve: Resolver, log: Optional[Log], stopped: threading.Event, announce: Callable[[Dict[str, Any]], None],
          allow: Sequence["ipaddress.IPv4Network | ipaddress.IPv6Network"] = (), commands: Optional[Iterable[str]] = None,
          answer: Callable[[str], None] = lambda line: print(line, flush=True), declared_exits: Optional[Dict[int, str]] = None) -> int:
    """Start every proxy, ``announce`` their ports and READY, wait for ``stopped``, close everything. 0 when every thread ended, 1 when one outlived the close. The proxies of the process share one pool of workers
    (``lab.Workers``), started before the first proxy accepts and stopped after the last has stopped. ``commands``: the lines a thread of the process reads from the moment the proxies are announced (``read_commands``:
    ``lab.RESET_COMMAND`` answered with ``lab.RESET_LINE`` and ``lab.MARK_COMMAND`` answered with ``lab.MARK_LINE``, through ``answer``); None reads nothing. ``declared_exits``: the exits of the host, given to every proxy (``Proxy``)."""
    workers = lab.Workers("proxies", workers_note(log))
    proxies = [proxy_type(config.klass)(config, resolve, log, allow, workers, declared_exits=declared_exits) for config in configs]
    started: List[Proxy] = []
    workers.start()
    try:
        for proxy in proxies:
            proxy.start()
            started.append(proxy)
    except BaseException:
        for proxy in started:
            proxy.stop()
        workers.stop(JOIN_SECONDS)
        raise
    announce({"ports": {p.config.name: {"host": p.config.host, "port": p.port} for p in proxies}})
    if commands is not None:
        threading.Thread(target=read_commands, args=(proxies, commands, answer), name="proxies-commands", daemon=True).start()
    while not stopped.wait(1.0):      # a wait on the event, brought back to the interpreter once a second so that Windows delivers CTRL_BREAK to the handler
        pass
    survivors: List[str] = []
    for proxy in proxies:
        survivors += proxy.stop()
    survivors += workers.stop(JOIN_SECONDS)
    if survivors:
        print("threads still alive after the close: %s" % ", ".join(survivors), file=sys.stderr, flush=True)
    return 1 if survivors else 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("serve")
    command.add_argument("--config", type=Path, required=True)
    command.add_argument("--dns", required=True, help="the address of the lab's DNS server")
    command.add_argument("--dns-port", type=int, required=True)
    command.add_argument("--log", type=Path, required=True)
    command.add_argument("--allow", type=Path, help="a JSON list of CIDR networks the proxies may reach besides loopback and the documentation ranges")
    command.add_argument("--ports-file", type=Path, help="also write the line with the ports to this file")
    command.add_argument("--declared-exits", nargs="+", metavar="ADDRESS", help="the exits of the host (one address for each family of the home the lab stands for, IPv4 first, as the services' own option): the sockets of the proxies "
                         "towards the sites leave from the one of their family, instead of the address the system chooses (Windows, where every address of the lab is local to one adapter)")
    args = parser.parse_args(argv)
    configs = load_configs(args.config)
    exits = None
    if args.declared_exits:
        import _dualstack_services as services      # the one parser of the option, imported where it is used: the proxies of a run without it do not load the services

        exits = services.parse_declared_exits(*args.declared_exits)
    allow = load_networks(args.allow) if args.allow is not None else ()
    stopped = threading.Event()

    def on_signal(_number: int, _frame: Any) -> None:
        stopped.set()

    for name in ("SIGTERM", "SIGINT", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), on_signal)

    def announce(ports: Dict[str, Any]) -> None:
        line = json.dumps(ports, sort_keys=True)
        if args.ports_file is not None:
            args.ports_file.write_text(line + "\n", encoding="utf-8")
        print(line, flush=True)
        lab.say_ready()

    return serve(configs, DnsResolver(args.dns, args.dns_port), lab.JsonLog(args.log), stopped, announce, allow, stdin_lines(), declared_exits=exits)


if __name__ == "__main__":
    raise SystemExit(main())
