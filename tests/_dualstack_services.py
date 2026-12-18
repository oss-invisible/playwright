"""The services of the "server" of the dual-stack lab: the sites with HTTP/3, a DoH, a STUN, the echoes the core asks where it leaves from, and the authority that signs them.

    python tests/_dualstack_services.py serve --out DIR --ports-file FILE [--namespace NAME] [--plan lab|loopback] [--declared-exits ADDRESS [ADDRESS]]
    python tests/_dualstack_services.py zone --out FILE

They run in the server namespace (``ds-srv``) on Linux and on the host on Windows, at the addresses the lab assigns (``addresses_to_hold()``: the lab adds them to its dummy interface or its
adapter), and none of them reaches the internet: every answer is made here, and a name the zone does not know is not asked elsewhere. The matrix they serve is "our browser against retail
Firefox 159": the family of the address (A, AAAA), HTTP/3 (the Alt-Svc of the TCP answer, the HTTPS record of ``h3hint.test``), DoH, WebRTC (STUN by name and by number) and the question of the
exit of the core.

* THE AUTHORITY (:class:`LabAuthority`): one CA of the lab, and a leaf for each service (SAN: the names and the addresses it answers at). ``DIR/lab-ca.pem`` is the bundle of the CA, the file
  a process of the core is given as ``REQUESTS_CA_BUNDLE``; it is written first, and every leaf is under ``DIR/leaves``.
* THE SITES (:class:`SiteServer`): at each address of the site (IPv4 and IPv6) one port number answers TCP (TLS, HTTP/2 or HTTP/1.1 by ALPN) and UDP (QUIC, HTTP/3). ``GET /family`` answers
  ``{"family": 4 | 6, "protocol": "h1" | "h2" | "h3"}`` (text/plain, as ``_dualstack_echo`` does) with ``Access-Control-Allow-Origin: *`` and ``Alt-Svc: h3=":<port>"``; any other path is a 404. The
  record of the sites holds, for each request, the transport (tcp, quic), the family, the ALPN (``h2``, ``http/1.1``, ``h3``), the host asked for (``:authority`` or ``Host``), the path and the whole
  query (``?v=3``, empty with none). Every TCP connection accepted is recorded too, before anything is read from it (``event`` ``accept``, with a ``conn`` number and the ``source`` address it came from), and again when its TLS handshake
  ends (``event`` ``handshake``, the server name the client sent as ``host``): a connection the browser opens ahead of any request is in the record with no request after it. A QUIC connection has the same ``handshake`` record
  (``transport`` ``quic``, ``alpn`` ``h3``, ``host`` the SNI) when aioquic says the handshake is completed, before any request of it, and a QUIC connection is recorded when it begins too (``event`` ``attempt``: the first datagram of a peer, with the family and the SNI if the hello is whole), so a handshake that never completes leaves a record. Every record of every
  service carries ``seq``, the number of the event in the order the log was written (no check reads a time). The record of a ``request`` also keeps ``accept_encoding`` and ``available_dictionary`` as the server saw them (None when absent), and ``GET /model/dictionary`` answers with ``Use-As-Dictionary`` for ``/model/use`` (the matrix reads what the browser offers that path, ``MODEL_DICTIONARY_PATH``). ``GET /preconnect`` answers a page whose only content is
  ``<link rel="preconnect" href="https://pre.test:<port>">``, and ``pre.test`` is a name of the site (A and AAAA) that nothing else names. The same site is also served on the port 443 (the
  ``hint`` site): the HTTPS record of ``h3hint.test`` carries no port, and a record with no port means 443.
* THE TWO PLAIN SITES (:class:`PlainSiteServer`): plain HTTP/1.1 at the addresses of the site, each at a port of its own. ``"plain"`` in the ports is the origin ``pre.test`` has over ``http``; ``"plain-page"`` is where the page
  that names it is served: its ``GET /preconnect-plain`` answers the page whose preconnect link names ``http://pre.test:<plain port>`` (a page of ``http``, because a page of ``https`` may not ask ``http`` for anything). Both answer
  ``GET /family`` like the site and record, in the same log, ``accept`` and ``request`` with ``service`` ``plain`` or ``plain-page``.
* THE DoH (:class:`LabDoh`): RFC 8484 over h2 (POST and GET) with a certificate for the name of the provider the tests declare (``_doh_servers.DOH_PROVIDER_PREFS``) and its addresses
  (the address of bootstrap, IPv4, and ``DOH6``, IPv6: one service at both, the same leaf); it answers from the zone of the lab (A, AAAA, HTTPS) and records the name, the type and the family of the client of each query.
* THE STUN (:class:`StunServer`): Binding requests (RFC 5389) over UDP on IPv4 and IPv6, ``XOR-MAPPED-ADDRESS`` = the address the request really came from; the record holds the family, ``via`` (``name``, ``lit4`` or ``lit6``: the ICE server of the page the socket stands for; ``stun.test`` has addresses of its own,
  ``STUN_NAME4`` and ``STUN_NAME6``, at the port of ``STUN4`` and ``STUN6``), ``port`` (the source port of the request) and ``mapped`` (the class of the address reported back, never the address). It also
  listens at the addresses and ports of the servers of the UDP measurement of the core (``_udp_exit.DEFAULT_STUN_SERVERS``, read when the services start, never written here: a literal is an
  address to hold, a name needs its line in ``STUN_DNS_FAMILIES`` like an echo host does).
* THE CONNECTIVITY SERVICE OF FIREFOX (``zone_records``, :class:`PortalServer`): Firefox's NetworkConnectivityService asks, once the browser has started, the A and AAAA of ``example.org``, the HTTPS record of
  ``cloudflare-dns.com`` (its answer decides whether the browser asks the HTTPS record of a site, netwerk/protocol/http/nsHttpChannel.cpp ``canUseHTTPSRRonNetwork``), the A and AAAA of ``ipv4only.arpa`` (the NAT64
  check) and ``http://firefox-portal-detection.com/success.txt`` (the IPv4 and IPv6 checks, ``?ipv4`` and ``?ipv6``); the captive-portal service of the desktop browser asks ``/generate_204`` of the same host. The zone
  answers each as the internet does, and the portal server answers HTTP on port 80 at the addresses of ``firefox-portal-detection.com`` (``success\\n`` for ``/success.txt``, 204 for ``/generate_204``).
* THE MOZILLA OF THE LAB (:class:`MozillaServer`, ``_dualstack_mozilla``): HTTPS on 443 for the two production names Nimbus needs (the server of Remote Settings and the host of the chain that signs its collections), at ``MOZILLA4`` and
  ``MOZILLA6``, with a leaf of the lab's CA. It answers the pinned record of Nimbus (``_nimbus_record``) at the production paths and 404 for any other path; every other name of Mozilla is NXDOMAIN in the zone.
* THE ECHOES (:class:`EchoServer`): HTTPS on 443 for each host the installed core asks (``_geo._IP_ECHO_ENDPOINTS``, ``_IPV6_ECHO_ENDPOINTS`` and, when it has it, ``_IPV6_LITERAL_ECHO_ENDPOINTS``,
  read when the services start, never written here), answering the address the request came from as plain text (``ip=`` lines for ``/cdn-cgi/trace``). Which families a host has in DNS is a fact
  of the world, in ``ECHO_DNS_FAMILIES``; a host the core names and the table lacks stops the services (:class:`UnknownEchoHost`) and says which one to add.

THE EXIT THE CLIENT IS TAKEN FOR (``--declared-exits ADDRESS...``, one address for each family of the home the lab stands for, IPv4 first: the dual-stack home has two, the home with IPv4 only has one). On Windows every address of the lab is local to the KM-TEST adapter, so a connection to one has the
destination itself as its source and the echoes and the STUN would answer their own address. With the option, the echoes and the STUN answer, for the family the client arrived by, the declared
exit of that family (the STUN keeps the real port), and the plan of the lab serves only the families of the declared exits (the home with IPv4 only: IPv4 addresses, no IPv6 address is bound); without it
(Linux, where the namespaces are real) the plan has both families and they answer the source address the request really came from. The records hold the family either way.

The port numbers are the system's (port 0, the same number on every address of a service, TCP and UDP together) and are published in ``--ports-file`` (``{"site": N, "hint": 443, "doh": 443,
"echo": 443, "mozilla": 443, "portal": 80, "plain": N, "plain-page": N, "stun": N, "stun_core_0": P, ...}``, one ``stun_core_<i>`` for each address and port of the core's measurement) before ``READY`` is printed. ``--plan loopback`` is the plan of the unit tests: the same services on 127.0.0.1 and ::1, every port the system's. SIGTERM, SIGINT and
CTRL_BREAK close everything; the exit code is 1 if a thread outlived the close. ``zone --out FILE`` writes the complete zone (the names of the lab and of the services) as JSON, the file the DNS
server of ``ds-srv`` is given with ``--zone``: this module imports ``_dualstack_dns``, never the other way round.

No address of this module is written as text: they are built from numbers (``lab.v4``, ``lab.v6``), as everywhere in the lab.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import datetime
import gzip
import heapq
import ipaddress
import itertools
import json
import os
import signal
import socket
import ssl
import struct
import sys
import threading
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_dns as dns  # noqa: E402
import _dualstack_lab as lab  # noqa: E402
import _dualstack_mozilla as mozilla  # noqa: E402
import _dualstack_mozlog as mozlog  # noqa: E402
from _dualstack_latency import Profile  # noqa: E402
from _doh_servers import CONNECTIVITY_ADDRESS_NAME, CONNECTIVITY_CHECK_NAME, DOH_BOOTSTRAP, DOH_HOST, DOH_PORT, FakeDoh  # noqa: E402
from _dualstack_echo import family_of  # noqa: E402
from _h3_server import _QuicFirst  # noqa: E402
from _ports import candidates, who_holds  # noqa: E402
from _tcp_nodelay import no_delay  # noqa: E402

# ---------------------------------------------------------------------------------------------------------------------------------------------- the plan

#: The names of the services in the zone (``zone_records``): the STUN of the lab, and the site that carries an HTTPS record (RFC 9460) with h3 in it.
STUN_HOST = "stun.test"
HINT_HOST = "h3hint.test"
#: A name of the site that no page asks for: the page of ``PRECONNECT_PATH`` names it in a ``<link rel="preconnect">`` only, so a connection to it is the browser's own anticipation.
PRE_HOST = "pre.test"
#: The port a client uses when the HTTPS record names none: the hint site and the echoes are served there (the DoH has its own, ``_doh_servers.DOH_PORT``).
HTTPS_PORT = 443
#: Where the echoes and the STUN listen: documentation addresses (RFC 5737, RFC 3849) of the lab's own range, far from those of the sites, the DNS and the clients of ``_dualstack_lab``.
STUN4 = lab.v4(198, 51, 100, 131)
STUN6 = lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x131)
#: Where the NAME of the STUN (``stun.test``) leads: addresses of its own, apart from the literals above, so that the server a candidate came from is told by the address the request reached (``StunServer``'s ``via``):
#: a page that gives the ICE server by name, by the IPv4 literal and by the IPv6 literal gets three servers the lab tells apart. The same port as ``STUN4`` and ``STUN6``.
STUN_NAME4 = lab.v4(198, 51, 100, 132)
STUN_NAME6 = lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x132)
#: The kinds of ICE server a request reaches, the words of ``_dualstack_cells.STUN_KINDS`` (the ``via`` of a record of the STUN).
VIA_NAME, VIA_LIT4, VIA_LIT6 = "name", "lit4", "lit6"
#: Where the DoH of the tests listens besides its address of bootstrap (``_doh_servers.DOH_BOOTSTRAP``, IPv4): an IPv6 address of the lab's own range, so that an exit with only IPv6 reaches the provider by its NAME (A and AAAA in the zone), the way a
#: provider of the internet is reached from a network that has both families. The same certificate and the same service answer at both addresses.
DOH6 = lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x54)
ECHO4 = lab.v4(198, 51, 100, 77)
ECHO6 = lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x77)
#: The names Firefox's connectivity service asks (``network.connectivity-service.*`` in modules/libpref/init/all.js:3261-3266, ``NetworkConnectivityService::RecheckDNS`` for ``ipv4only.arpa``), each answered by the zone:
#: ``example.org`` (DNSv4 and DNSv6 domain, A and AAAA), ``cloudflare-dns.com`` (DNS_HTTPS domain, an HTTPS record), ``ipv4only.arpa`` (the NAT64 check) and ``firefox-portal-detection.com`` (the IPv4 and IPv6 URLs).
EXAMPLE_HOST = CONNECTIVITY_ADDRESS_NAME
HTTPS_CHECK_HOST = CONNECTIVITY_CHECK_NAME
PORTAL_HOST = "firefox-portal-detection.com"
NAT64_HOST = "ipv4only.arpa"
CONNECTIVITY_HOSTS = (EXAMPLE_HOST, HTTPS_CHECK_HOST, PORTAL_HOST, NAT64_HOST)
#: Where those names lead, in the lab's own range: example.org and cloudflare-dns.com are only resolved by the check (nothing connects to them), the portal host is the server of ``PortalServer``.
EXAMPLE4 = lab.v4(198, 51, 100, 81)
EXAMPLE6 = lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x81)
HTTPS_CHECK4 = lab.v4(198, 51, 100, 82)
HTTPS_CHECK6 = lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x82)
PORTAL4 = lab.v4(198, 51, 100, 83)
PORTAL6 = lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x83)
#: The Mozilla of the lab (``_dualstack_mozilla``): the two production names Nimbus needs (the server of Remote Settings and the host of the chain that signs its collections) lead here, to one HTTPS server on 443.
MOZILLA4 = lab.v4(198, 51, 100, 84)
MOZILLA6 = lab.v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x84)
#: RFC 7050 section 2.2: ``ipv4only.arpa`` has two A records, the well-known IPv4-only addresses of that section (the .170 and .171 of the IETF protocol assignments block), and no AAAA on a network with no NAT64: the answer of the internet.
NAT64_ADDRESSES = (lab.v4(192, 0, 0, 170), lab.v4(192, 0, 0, 171))
#: The port of the portal server: the URLs of the service are ``http://`` with no port (RFC 9110 section 4.2.1).
HTTP_PORT = 80
#: What the portal host answers. ``/success.txt``: 200 and ``success\n`` as the real service does (the connectivity service reads no status and no body: ``NetworkConnectivityService::OnStopRequest``
#: takes the request as OK when its status code is not a failure, and ``OnDataAvailable`` discards the data); ``/generate_204``: 204 with no body, which the captive-portal detector (``captivedetect.canonicalURL`` and
#: the empty ``captivedetect.canonicalContent``, ``CaptiveDetect.sys.mjs`` ``validateContent``) takes as "no portal".
SUCCESS_PATH = "/success.txt"
SUCCESS_BODY = b"success\n"
NO_CONTENT_PATH = "/generate_204"
LOOPBACK4 = lab.v4(127, 0, 0, 1)
LOOPBACK6 = lab.v6(0, 0, 0, 0, 0, 0, 0, 1)

CA_BUNDLE_NAME = "lab-ca.pem"
LOG_NAME = "services.jsonl"
LEAVES = "leaves"

#: The path the echoes answer in the format of a trace (``ip=<address>`` among other lines) instead of the bare address.
TRACE_PATH = "/cdn-cgi/trace"
FAMILY_PATH = "/family"
PRECONNECT_PATH = "/preconnect"
#: The two paths of the reading of the Nimbus rollouts (``model.*`` of the matrix, ``cells.measure_model``). The first answers with ``Use-As-Dictionary`` for the second (nsHttpChannel.cpp:3812: Firefox saves a dictionary from an HTTPS response
#: that has it); the second is what the saved dictionary is offered to: with ``network.http.dictionaries.enable`` on, its request carries ``Available-Dictionary`` and an ``Accept-Encoding`` with ``dcb, dcz`` (nsHttpHandler.cpp:685-745), and
#: only then. Neither is ever answered with a ``Content-Encoding`` of ``dcb`` or ``dcz``: the lab reads what the browser offers, not what it does with a compressed answer.
MODEL_DICTIONARY_PATH = "/model/dictionary"
MODEL_USE_PATH = "/model/use"
#: The body of the dictionary: fixed, a few hundred bytes.
MODEL_DICTIONARY_BODY = ("dictionary of the lab, the same bytes in every answer. " * 8).encode("ascii")
#: The page of the plain-HTTP preconnect, served over ``http`` by the plain site ``plain-page``: the same page, whose link names ``pre.test`` over ``http`` at the port of the plain site ``plain`` (``PlainSiteServer``).
PRECONNECT_PLAIN_PATH = "/preconnect-plain"

#: Which record types each host the core asks has in the real DNS, as families (4 = A, 6 = AAAA). A FACT OF THE WORLD, one line per host, never a guess: the zone of the lab copies it so that a
#: client resolving the host reaches the lab over the families the real service has. Measured on 10/12/2026 by the coordinator of the correction: icanhazip.com has A and AAAA; api.ipify.org and
#: checkip.amazonaws.com have A only; ipv4.icanhazip.com has A only; api6.ipify.org and ipv6.icanhazip.com have AAAA only. api64.ipify.org has A and AAAA: the comment of the core
#: (``_geo._NAME_ECHOES``, branch fix/651-ipv6-follows-exit) says "verified 2026-12-10: api64.ipify.org and icanhazip.com have A and AAAA".
ECHO_DNS_FAMILIES: Dict[str, Tuple[int, ...]] = {
    "icanhazip.com": (4, 6),
    "api64.ipify.org": (4, 6),
    "api.ipify.org": (4,),
    "checkip.amazonaws.com": (4,),
    "ipv4.icanhazip.com": (4,),
    "api6.ipify.org": (6,),
    "ipv6.icanhazip.com": (6,),
}


#: Which families the NAMES among the STUN servers of the core have in the real DNS; the core's defaults are literals today, so there is none. A name the core names that is not here stops the
#: services (:class:`UnknownStunHost`), the same rule as the echo hosts: a family is a measured fact, never a guess.
STUN_DNS_FAMILIES: Dict[str, Tuple[int, ...]] = {}


class UnknownCoreHost(RuntimeError):
    """The core names a host the table of facts has no line for: the services do not start, because the family of its records would be invented."""


class UnknownEchoHost(UnknownCoreHost):
    """The core names an echo host that ``ECHO_DNS_FAMILIES`` has no line for."""


class UnknownStunHost(UnknownCoreHost):
    """The core names a STUN server by a name that ``STUN_DNS_FAMILIES`` has no line for."""


def _core_module() -> Any:
    import invisible_core._geo as geo

    return geo


def _endpoint_host(item: str) -> str:
    """The host of an endpoint of the core (a URL, or a bare host or address); the brackets of an IPv6 literal are taken off. Only HTTPS on 443 is served: another scheme or port raises."""
    if "://" not in item:
        return item.strip("[]")
    parts = urlsplit(item)
    if parts.scheme != "https" or parts.port not in (None, HTTPS_PORT):
        raise ValueError("the core names the echo %r: the lab serves HTTPS on port %d only (scheme %r, port %r)" % (item, HTTPS_PORT, parts.scheme, parts.port))
    return parts.hostname or ""


def echo_hosts(core: Any = None) -> Tuple[Dict[str, Tuple[int, ...]], List[Tuple[int, str]]]:
    """What the installed core (or ``core``, an object with the same attributes) asks where it leaves from: ``({host: families}, [(family, literal address)])``. The names come from the core as
    it is (``_NAME_ECHOES`` and ``_LITERAL_ECHOES`` when the core has them, else ``_IP_ECHO_ENDPOINTS``, ``_IPV6_ECHO_ENDPOINTS`` and ``_IPV6_LITERAL_ECHO_ENDPOINTS`` when it has one), the families of a name from ``ECHO_DNS_FAMILIES``. Raises
    :class:`UnknownEchoHost` for a name the table lacks."""
    source = core if core is not None else _core_module()
    items: List[str] = []
    if hasattr(source, "_NAME_ECHOES") or hasattr(source, "_LITERAL_ECHOES"):
        # The form of the core that asks by question: ``_NAME_ECHOES`` and ``_LITERAL_ECHOES`` are dicts of question (seen, v4, v6) -> URLs.
        for attribute in ("_NAME_ECHOES", "_LITERAL_ECHOES"):
            for urls in getattr(source, attribute, {}).values():
                items += list(urls)
    else:
        for attribute in ("_IP_ECHO_ENDPOINTS", "_IPV6_ECHO_ENDPOINTS"):
            if not hasattr(source, attribute):
                raise AttributeError("the core has neither _NAME_ECHOES and _LITERAL_ECHOES nor %s: the lab cannot tell which echo hosts it asks (the core changed; update tests/_dualstack_services.py)" % attribute)
            items += list(getattr(source, attribute))
        items += list(getattr(source, "_IPV6_LITERAL_ECHO_ENDPOINTS", ()))
    named: Dict[str, Tuple[int, ...]] = {}
    literals: List[Tuple[int, str]] = []
    for item in items:
        host = _endpoint_host(item)
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if host not in ECHO_DNS_FAMILIES:
                raise UnknownEchoHost("the core asks the echo host %r and ECHO_DNS_FAMILIES of tests/_dualstack_services.py has no line for it: measure which of A and AAAA the real "
                                      "host has in DNS, add the line with the date and the source, and start the services again (the lab never invents a family)" % host) from None
            named[host] = ECHO_DNS_FAMILIES[host]
            continue
        entry = (address.version, str(address))
        if entry not in literals:
            literals.append(entry)
    return named, literals


def core_stun(core: Any = None) -> Tuple[Dict[str, Tuple[Tuple[int, ...], int]], List[Tuple[int, str, int]]]:
    """The STUN servers of the UDP measurement of the core (``_udp_exit.DEFAULT_STUN_SERVERS``, ``host:port`` each; ``core``, when given, is an object with that attribute, and one without it names
    none): ``({name: (families, port)}, [(family, literal address, port)])``. The families of a name come from ``STUN_DNS_FAMILIES``; a name it lacks raises :class:`UnknownStunHost`."""
    if core is None:
        import invisible_core._udp_exit as udp_exit

        entries = list(udp_exit.DEFAULT_STUN_SERVERS)
    else:
        entries = list(getattr(core, "DEFAULT_STUN_SERVERS", ()))
    named: Dict[str, Tuple[Tuple[int, ...], int]] = {}
    literals: List[Tuple[int, str, int]] = []
    for entry in entries:
        host, _, number = str(entry).rpartition(":")
        host = host.strip("[]")
        if not host or not number.isdigit():
            raise ValueError("the core names the STUN server %r: expected host:port" % (entry,))
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if host not in STUN_DNS_FAMILIES:
                raise UnknownStunHost("the core asks the STUN host %r and STUN_DNS_FAMILIES of tests/_dualstack_services.py has no line for it: measure which of A and AAAA the real host has "
                                      "in DNS, add the line with the date and the source, and start the services again (the lab never invents a family)" % host) from None
            named[host] = (STUN_DNS_FAMILIES[host], int(number))
            continue
        item = (address.version, str(address), int(number))
        if item not in literals:
            literals.append(item)
    return named, literals


@dataclass(frozen=True)
class Plan:
    """Where each service listens: the addresses (both families for the ones that have two) and the port (0: the system's pick, the same number on every address of the service;
    ``hint_port`` None: no hint site)."""
    site: Tuple[str, ...]
    site_port: int
    hint_port: Optional[int]
    stun: Tuple[str, ...]
    stun_port: int
    doh: Tuple[str, ...]
    doh_port: int
    echo: Tuple[str, ...]
    echo_port: int
    #: The (address, port) of each server of the core's UDP measurement: STUN is also served there, at the port the core asks.
    core_stun: Tuple[Tuple[str, int], ...] = ()
    #: The addresses and the port of the portal server (the connectivity check of Firefox); no address, no portal.
    portal: Tuple[str, ...] = ()
    portal_port: int = 0
    #: The addresses and the port of the Mozilla of the lab (``MozillaServer``); no address, no Mozilla.
    mozilla: Tuple[str, ...] = ()
    mozilla_port: int = 0
    #: The ports of the two plain sites (``PlainSiteServer``) at the addresses of ``site``, the origin of ``pre.test`` and the one of the page: 0 the system's pick, None no plain sites.
    plain_port: Optional[int] = None
    plain_page_port: int = 0


def default_plan(core: Any = None, families: Sequence[int] = lab.ALL_FAMILIES) -> Plan:
    """The plan of the lab for ``families`` (the families of the lab: every one of them, or the ones of the home a Windows lab stands for): the sites at the addresses of the plan of ``_dualstack_lab``, the rest
    at the addresses declared here and the literals the core asks. Every address of the plan, the addresses of the core's STUN measurement included, is of one of ``families``. Raises ValueError for no family or one that is not IPv4 or IPv6."""
    if not families or any(family not in lab.ALL_FAMILIES for family in families):
        raise ValueError("the families of the plan are IPv4 (4), IPv6 (6) or both: %r" % (list(families),))

    def of_families(addresses: Sequence[str]) -> Tuple[str, ...]:
        return tuple(address for address in addresses if _family_of_address(address) in families)

    _named, literals = echo_hosts(core)
    names, stun_literals = core_stun(core)
    measured: List[Tuple[str, int]] = [(address, port) for family, address, port in stun_literals if family in families]
    for named_families, port in names.values():
        measured += [(address, port) for family, address in ((4, STUN4), (6, STUN6)) if family in named_families and family in families]
    return Plan(site=of_families((lab.SITE4, lab.SITE6)), site_port=0, hint_port=HTTPS_PORT, stun=of_families((STUN4, STUN6, STUN_NAME4, STUN_NAME6)), stun_port=0, doh=of_families((DOH_BOOTSTRAP, DOH6)), doh_port=DOH_PORT,
                echo=of_families((ECHO4, ECHO6) + tuple(a for _f, a in literals)), echo_port=HTTPS_PORT, core_stun=tuple(dict.fromkeys(measured)),
                portal=of_families((PORTAL4, PORTAL6)), portal_port=HTTP_PORT, plain_port=0, mozilla=of_families((MOZILLA4, MOZILLA6)), mozilla_port=HTTPS_PORT)


def loopback_plan() -> Plan:
    """The plan of the unit tests: every service on the two loopbacks and every port the system's."""
    both = (LOOPBACK4, LOOPBACK6)
    return Plan(site=both, site_port=0, hint_port=0, stun=both, stun_port=0, doh=both, doh_port=0, echo=both, echo_port=0, portal=both, portal_port=0, plain_port=0, mozilla=both, mozilla_port=0)


def parse_declared_exits(*addresses: str) -> Dict[int, str]:
    """``{family: address}`` from the addresses of ``--declared-exits``: one address for each family of the lab that has an exit, in the order of ``lab.ALL_FAMILIES`` (IPv4 first), at least one. Raises
    ValueError (naming ``--declared-exits`` and what it saw) when there is none, when a text is not an IP address, when a family comes twice, or when the families are not in that order."""
    if not addresses:
        raise ValueError("--declared-exits takes one address of each family of the lab, IPv4 first: it got none")
    exits: Dict[int, str] = {}
    for text in addresses:
        try:
            family = ipaddress.ip_address(text).version
        except ValueError:
            raise ValueError("--declared-exits takes IP addresses, one of each family, IPv4 first: %r is not an IP address" % (text,)) from None
        if family in exits:
            raise ValueError("--declared-exits takes one address of each family: %r is a second IPv%d address (after %r)" % (text, family, exits[family]))
        exits[family] = text
    if list(exits) != [family for family in lab.ALL_FAMILIES if family in exits]:
        raise ValueError("--declared-exits takes the addresses in the order IPv4, IPv6: it got %s" % ", ".join("%r (IPv%d)" % (text, family) for family, text in exits.items()))
    return exits


def reported_address(source: str, exits: Optional[Dict[int, str]]) -> str:
    """The address an echo or the STUN reports for a client that arrived from ``source``: the declared exit of its family, or, with no exits declared, the source itself."""
    clean = _unmapped(source)
    return clean if exits is None else exits[family_of(clean)]


def _family_of_address(address: str) -> int:
    return 6 if ":" in address else 4


def addresses_to_hold(core: Any = None, families: Sequence[int] = lab.ALL_FAMILIES) -> List[Tuple[int, str]]:
    """``(family, address)`` of every address the services listen on that the lab itself does not assign (the sites and the DNS are the lab's own): the lab adds them to the interface of the
    server namespace (``ds-srv``) on Linux and to its adapter on Windows. The literals of the echoes and the addresses of the STUN servers of the core's UDP measurement are the core's, read when
    this is called. Only the addresses of ``families`` are held."""
    plan = default_plan(core, families)
    own = {lab.SITE4, lab.SITE6, lab.DNS4, lab.DNS6}
    out: List[Tuple[int, str]] = []
    for address in plan.stun + plan.doh + plan.echo + plan.portal + plan.mozilla + tuple(a for a, _port in plan.core_stun):
        if address not in own and (_family_of_address(address), address) not in out:
            out.append((_family_of_address(address), address))
    return out


def connectivity_zone() -> Dict[str, Dict[str, List[str]]]:
    """The four names of Firefox's connectivity service (``CONNECTIVITY_HOSTS``), answered as the internet answers them: example.org (A, AAAA), cloudflare-dns.com (A, AAAA and an HTTPS record with h3 and h2),
    firefox-portal-detection.com (A, AAAA: the portal server) and ipv4only.arpa (the two A records of RFC 7050 and no AAAA: no NAT64). The one table of those answers: the zone of the lab and the resolver
    trap of the browser behind a proxy (``_dualstack_trap``) both serve it, because the service asks them of the system's resolver whatever the road of the pages is."""
    return {
        EXAMPLE_HOST: {"A": [EXAMPLE4], "AAAA": [EXAMPLE6]},
        HTTPS_CHECK_HOST: {"A": [HTTPS_CHECK4], "AAAA": [HTTPS_CHECK6], "HTTPS": ["1 . alpn=h3,h2 ipv4hint=%s ipv6hint=%s" % (HTTPS_CHECK4, HTTPS_CHECK6)]},
        PORTAL_HOST: {"A": [PORTAL4], "AAAA": [PORTAL6]},
        NAT64_HOST: {"A": list(NAT64_ADDRESSES)},
    }


def mozilla_zone() -> Dict[str, Dict[str, List[str]]]:
    """The two names of the Mozilla of the lab (``_dualstack_mozilla.hosts``), each with the two addresses of the server: the production names the browser asks for the record of Nimbus, answered with the lab's address."""
    return {host: {"A": [MOZILLA4], "AAAA": [MOZILLA6]} for host in mozilla.hosts()}


def page_zone_records() -> Dict[str, Dict[str, List[str]]]:
    """The names of the sites a page of the matrix is loaded from, besides those of ``lab.ZONE_RECORDS``: pre.test (A, AAAA: the name of the site that only a preconnect names) and h3hint.test (A, AAAA and the HTTPS record
    that says h3 and h2 with the hints of the site). Nothing here depends on the core: ``https_record_hosts`` reads which of the sites carry an HTTPS record from this table."""
    return {
        PRE_HOST: {"A": [lab.SITE4], "AAAA": [lab.SITE6]},
        HINT_HOST: {"A": [lab.SITE4], "AAAA": [lab.SITE6], "HTTPS": ["1 . alpn=h3,h2 ipv4hint=%s ipv6hint=%s" % (lab.SITE4, lab.SITE6)]},
    }


def https_record_hosts() -> frozenset:
    """The names of the sites of a page whose zone has an HTTPS record (``lab.ZONE_RECORDS`` and ``page_zone_records``): the zone the lab's DNS answers from is the one source of which destinations carry one."""
    return frozenset(host for host, records in {**lab.ZONE_RECORDS, **page_zone_records()}.items() if records.get("HTTPS"))


def zone_records(core: Any = None) -> Dict[str, Dict[str, List[str]]]:
    """The names of the services, for ``_dualstack_dns.build_zone``: stun.test (A, AAAA: its own addresses, ``STUN_NAME4`` and ``STUN_NAME6``, not those of the literals), h3hint.test (A, AAAA and the HTTPS record that says h3 and h2 with the hints of the site), pre.test (A, AAAA: the name of the site that only a preconnect names), the DoH
    provider of the tests (A: its address of bootstrap, AAAA: ``DOH6``), the echo hosts of the core, each with the families ``ECHO_DNS_FAMILIES`` says, and the names among the STUN servers of its UDP measurement
    (``STUN_DNS_FAMILIES``), which are answered with the STUN addresses of the lab. Also the four names of the connectivity service of Firefox, answered as the internet answers them: example.org (A, AAAA), cloudflare-dns.com (A,
    AAAA and an HTTPS record with h3 and h2), firefox-portal-detection.com (A, AAAA: the portal server) and ipv4only.arpa (the two A records of RFC 7050 and no AAAA: no NAT64)."""
    zone: Dict[str, Dict[str, List[str]]] = {
        STUN_HOST: {"A": [STUN_NAME4], "AAAA": [STUN_NAME6]},
        **page_zone_records(),
        DOH_HOST: {"A": [DOH_BOOTSTRAP], "AAAA": [DOH6]},
        **connectivity_zone(),
        **mozilla_zone(),
    }
    stun_names, _stun_literals = core_stun(core)
    for host, (families, _port) in stun_names.items():
        zone[host] = {}
        if 4 in families:
            zone[host]["A"] = [STUN4]
        if 6 in families:
            zone[host]["AAAA"] = [STUN6]
    named, _literals = echo_hosts(core)
    for host, families in named.items():
        zone[host] = {}
        if 4 in families:
            zone[host]["A"] = [ECHO4]
        if 6 in families:
            zone[host]["AAAA"] = [ECHO6]
    return zone


def build_zone(core: Any = None) -> Dict[str, Dict[str, List[str]]]:
    """The complete zone: the names of the lab and those of the services (``dns.build_zone`` with ``zone_records`` handed in)."""
    return dns.build_zone(zone_records(core))


def write_zone(path: Path, core: Any = None) -> None:
    """The complete zone as JSON at ``path``: what the DNS server of ``ds-srv`` reads with ``--zone``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(build_zone(core), indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------------------------------------------------------------------------- the authority

class LabAuthority:
    """One CA of the lab (EC P-256, 30 days) and the leaves it signs. The bundle is the CA alone: what a client is given to trust the lab and nothing else."""

    def __init__(self, folder: Path) -> None:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID

        self._x509, self._hashes, self._serialization, self._ec, self._oid = x509, hashes, serialization, ec, NameOID
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._key = ec.generate_private_key(ec.SECP256R1())
        self._name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "dual-stack lab CA")])
        now = datetime.datetime.now(datetime.timezone.utc)
        self._certificate = (x509.CertificateBuilder().subject_name(self._name).issuer_name(self._name).public_key(self._key.public_key())
                             .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
                             .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                             .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False,
                                                          key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
                             .add_extension(x509.SubjectKeyIdentifier.from_public_key(self._key.public_key()), critical=False)
                             .sign(self._key, hashes.SHA256()))
        #: The file a client trusts (``REQUESTS_CA_BUNDLE`` for the core): the CA alone, PEM.
        self.bundle = folder / CA_BUNDLE_NAME
        self.bundle.write_bytes(self._certificate.public_bytes(serialization.Encoding.PEM))
        self.leaves = folder / LEAVES
        self.leaves.mkdir(exist_ok=True)

    def issue(self, name: str, dns_names: Sequence[str], addresses: Sequence[str]) -> Tuple[Path, Path]:
        """A leaf signed by the CA, valid for ``dns_names`` and ``addresses`` (the SAN); ``name`` is its file name. Returns (certificate path, key path), PEM."""
        x509, hashes, serialization = self._x509, self._hashes, self._serialization
        key = self._ec.generate_private_key(self._ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(self._oid.COMMON_NAME, dns_names[0] if dns_names else addresses[0])])
        names: List[Any] = [x509.DNSName(n) for n in dns_names] + [x509.IPAddress(ipaddress.ip_address(a)) for a in addresses]
        now = datetime.datetime.now(datetime.timezone.utc)
        certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(self._name).public_key(key.public_key())
                       .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
                       .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                       .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False,
                                                    key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
                       .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                       .add_extension(x509.SubjectAlternativeName(names), critical=False)
                       .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                       .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(self._key.public_key()), critical=False)
                       .sign(self._key, hashes.SHA256()))
        cert_path, key_path = self.leaves / (name + ".pem"), self.leaves / (name + ".key")
        cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
        key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        return cert_path, key_path


# ---------------------------------------------------------------------------------------------------------------------------------------------- sockets and threads

class _Log(lab.JsonLog):
    """The JSON lines of the services (``lab.JsonLog``), closable: every record carries the namespace the services run in."""

    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self._seq = 0

    def __call__(self, record: Dict[str, object]) -> None:
        with self._lock:
            self._seq += 1
            self._file.write(json.dumps(dict(record, seq=self._seq), sort_keys=True) + "\n")
            self._file.flush()

    def close(self) -> None:
        with self._lock:
            self._file.close()


def _bind_all(addresses: Sequence[str], kinds: Sequence[str], number: int) -> Dict[Tuple[str, str], socket.socket]:
    """One socket for each address and kind (``tcp`` listening, ``udp``) at one port number: ``number`` 0 takes the system's pick for the first and the same number for the rest. Closes what it
    opened and raises OSError when one cannot be bound."""
    sockets: Dict[Tuple[str, str], socket.socket] = {}
    try:
        for address in addresses:
            for kind in kinds:
                family = socket.AF_INET6 if ":" in address else socket.AF_INET
                sock = socket.socket(family, socket.SOCK_STREAM if kind == "tcp" else socket.SOCK_DGRAM)
                sockets[(address, kind)] = sock
                if family == socket.AF_INET6:
                    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                if kind == "tcp" and sys.platform != "win32":      # on Windows SO_REUSEADDR is "share the port": it would bind over a listener that is there
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if kind == "udp" and hasattr(socket, "SIO_UDP_CONNRESET"):
                    sock.ioctl(socket.SIO_UDP_CONNRESET, False)      # an ICMP "port unreachable" to an answer must not make the next recvfrom raise
                sock.bind((address, number))
                number = sock.getsockname()[1]
                if kind == "tcp":
                    sock.listen(64)
        return sockets
    except BaseException:
        for sock in sockets.values():
            sock.close()
        raise


def open_sockets(addresses: Sequence[str], kinds: Sequence[str], port: int) -> Dict[Tuple[str, str], socket.socket]:
    """The sockets of a service at one port number on every address. ``port`` 0 is searched the way the harness searches (``_ports.candidates``: the system's pick, then numbers below the dynamic
    range) until the same number is free on every address, TCP and UDP; a number asked for is bound as it is, and a refusal says who holds it."""
    if port:
        try:
            return _bind_all(addresses, kinds, port)
        except OSError as failure:
            raise RuntimeError("cannot bind port %d on %s: %s%s" % (port, ", ".join(addresses), failure, who_holds(port))) from failure
    refusals: List[str] = []
    for wanted in candidates():
        try:
            return _bind_all(addresses, kinds, wanted)
        except OSError as failure:
            refusals.append("%s: %s" % (wanted or "system pick", failure))
    raise RuntimeError("no port number is free on every one of %s (%s) after %d tries; the last refusals: %s" % (", ".join(addresses), "+".join(kinds), len(refusals), "; ".join(refusals[-3:])))


def _unmapped(peer: str) -> str:
    """The address of a peer without its zone id and, for an IPv4-mapped one, as the IPv4 address."""
    text = peer.split("%", 1)[0]
    try:
        parsed = ipaddress.ip_address(text)
    except ValueError:
        return text
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        return str(parsed.ipv4_mapped)
    return str(parsed)


Track = Callable[[socket.socket], None]

#: Diagnostic run only (``main``): where the timing record of each connection goes (``Services._record``); None otherwise.
_TIMING: Optional[Callable[[Dict[str, Any]], None]] = None


class _TcpService:
    """A listening socket, an accept thread and a worker for each connection (``handle(connection, peer, track, token)``, ``token`` being what ``accepted(peer)`` returned when the connection was accepted): the connection is
    handed to an idle worker of a pool that was started before the accept thread (``lab.Workers``: a thread is never born for a connection, unless every worker is busy, and that is noted). ``workers`` is the pool of the process
    (its owner starts and stops it); without it the service has a pool of its own, started by ``start`` and stopped by ``stop``. ``stop`` closes the listener and every connection and joins the accept thread and every connection, and says
    which of them outlived the close.

    A connection is closed from ``stop`` by a shutdown (which wakes a blocked ``recv`` on Linux) and a close (which does on Windows, where the shutdown of a receive does not). The raw
    connection is closed that way while the thread waits for the first bytes of the client (a speculative connection of a browser sends none); ``wrap_socket`` detaches the socket it is
    given, so a handler that wraps it hands the TLS socket to ``track``, which is closed the same way."""

    def __init__(self, name: str, listener: socket.socket, handle: Callable[[socket.socket, Tuple[Any, ...], Track, Any], None], failed: Callable[[str, BaseException], None],
                 accepted: Optional[Callable[[Tuple[Any, ...]], Any]] = None, workers: Optional[lab.Workers] = None) -> None:
        self.name, self._listener, self._handle, self._failed, self._accepted = name, listener, handle, failed, accepted
        self._closing = threading.Event()
        self._lock = threading.Lock()
        self._live: Set[socket.socket] = set()
        self._threads: List[lab.Job] = []
        self._owns_workers = workers is None
        self._workers = workers if workers is not None else lab.Workers("tcp-%s" % name, lab.note_to_stderr)
        self._accepter = threading.Thread(target=self._accept, name="dsrv-%s-accept" % name, daemon=True)

    def start(self) -> None:
        if self._owns_workers:
            self._workers.start()      # every worker runs before the first connection is accepted
        self._accepter.start()

    def _accept(self) -> None:
        while True:
            try:
                connection, peer = self._listener.accept()
            except OSError:
                return
            if self._closing.is_set():
                connection.close()
                return
            returned_ns = time.time_ns()
            with self._lock:
                self._live.add(connection)
                handed_ns = time.time_ns()
                job = self._workers.run(self._run, "dsrv-%s-connection" % self.name, connection, peer, returned_ns, handed_ns)
                self._threads = [t for t in self._threads if t.is_alive()] + [job]

    @staticmethod
    def _close(sock: socket.socket) -> None:
        for action in (lambda: sock.shutdown(socket.SHUT_RDWR), sock.close):
            try:
                action()
            except OSError:
                pass

    def _run(self, connection: socket.socket, peer: Tuple[Any, ...], returned_ns: Optional[int] = None, handed_ns: Optional[int] = None) -> None:
        started_ns = time.time_ns()
        tracked: List[socket.socket] = [connection]

        def track(sock: socket.socket) -> None:
            with self._lock:
                self._live.add(sock)
                tracked.append(sock)
            if self._closing.is_set():
                self._close(sock)

        try:
            token = self._accepted(peer) if self._accepted is not None else None      # the connection is known before a byte of it is read
            connection.settimeout(60)
            if not connection.recv(1, socket.MSG_PEEK):
                return                  # the client closed without a word
            self._handle(connection, peer, track, token)
        except Exception as failure:  # noqa: BLE001 - a client that went away or refused the certificate ends its own connection and is recorded, never the service
            self._failed(self.name, failure)
        finally:
            with self._lock:
                self._live.difference_update(tracked)
            for sock in tracked:
                try:
                    sock.close()
                except OSError:
                    pass
            timing = _TIMING
            if timing is not None:
                timing({"service": "probe", "event": "connection", "of": self.name, "source": _unmapped(peer[0]), "accept_returned_wall_ns": returned_ns, "handed_wall_ns": handed_ns, "thread_started_wall_ns": started_ns,
                        "ended_wall_ns": time.time_ns()})

    def stop(self) -> List[str]:
        self._closing.set()
        self._close(self._listener)      # the shutdown wakes an accept in another thread on Linux, the close does on Windows
        with self._lock:
            live, threads = list(self._live), list(self._threads)
        for sock in live:
            self._close(sock)
        survivors: List[str] = []
        for thread in [self._accepter] + threads:
            if thread.is_alive() and not (thread.is_current() if isinstance(thread, lab.Job) else thread is threading.current_thread()):
                thread.join(30)
                if thread.is_alive():
                    survivors.append(thread.name)
        if self._owns_workers:
            survivors += self._workers.stop(30)
        return survivors


def _read_head(tls: ssl.SSLSocket) -> Optional[bytes]:
    """The request line and headers of an HTTP/1.1 request (up to the empty line), or None when the client closed first."""
    head = b""
    while b"\r\n\r\n" not in head:
        chunk = tls.recv(4096)
        if not chunk:
            return None
        head += chunk
        if len(head) > 65536:
            return None
    return head.split(b"\r\n\r\n", 1)[0]


def _request_of(head: bytes) -> Tuple[str, str, Dict[str, str]]:
    lines = head.decode("latin-1").split("\r\n")
    parts = lines[0].split(" ")
    headers: Dict[str, str] = {}
    for line in lines[1:]:
        key, _, value = line.partition(":")
        headers[key.strip().lower()] = value.strip()
    return parts[0], parts[1] if len(parts) > 1 else "/", headers


_REASONS = {200: "OK", 204: "No Content", 404: "Not Found", 405: "Method Not Allowed"}


def _tls_server(certificate: Path, key: Path, alpn: Sequence[str]) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(certificate), str(key))
    if alpn:
        context.set_alpn_protocols(list(alpn))
    return context


# ---------------------------------------------------------------------------------------------------------------------------------------------- the site

_HELLO = threading.local()


def _tap_client_hello() -> None:
    """Makes the server name of the ClientHello readable after aioquic has handled a datagram: aioquic keeps none on the server side (the TLS context of a server connection forgets the hello once it has
    answered), and the record of a QUIC handshake must say which name the client asked for. ``aioquic.tls.pull_client_hello`` is wrapped ONCE for the process by a function that returns exactly what
    it returned and leaves the ``server_name`` of the hello in a thread-local slot; the QUIC server handles a datagram synchronously on one thread, so the slot read right after it is that datagram's."""
    import aioquic.tls as tls

    if getattr(tls.pull_client_hello, "lab_tap", False):
        return
    original = tls.pull_client_hello

    def tapped(buf: Any) -> Any:
        hello = original(buf)
        _HELLO.server_name = hello.server_name
        return hello

    tapped.lab_tap = True       # type: ignore[attr-defined]
    tls.pull_client_hello = tapped


class SiteServer:
    """HTTPS (TCP: h2 or h1.1 by ALPN) and HTTP/3 (UDP: QUIC) at one port number on every address of the site. ``name`` is what its records say (``site`` or ``hint``)."""

    def __init__(self, name: str, sockets: Dict[Tuple[str, str], socket.socket], certificate: Path, key: Path, record: Callable[[Dict[str, Any]], None],
                 failed: Callable[[str, BaseException], None], quic_idle_timeout: Optional[float] = None, workers: Optional[lab.Workers] = None) -> None:
        self.name, self._record, self._failed = name, record, failed
        self._tcp_sockets = [s for (_a, kind), s in sockets.items() if kind == "tcp"]
        self._udp_sockets = [s for (_a, kind), s in sockets.items() if kind == "udp"]
        self.port: int = self._tcp_sockets[0].getsockname()[1]
        #: What the TCP answers say about HTTP/3: the same port.
        self.alt_svc = 'h3=":%d"' % self.port
        self._tls = _tls_server(certificate, key, ("h2", "http/1.1"))
        self._certificate, self._key, self._idle = certificate, key, quic_idle_timeout
        self._quic_first = _QuicFirst()
        self._connections = itertools.count(1)
        self._tls.sni_callback = self._server_name_seen
        self._services = [_TcpService(name, listener, self._serve_tcp, failed, self._accepted, workers) for listener in self._tcp_sockets]
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None

    # --- what a request gets --------------------------------------------------------------------------------------------------------------------
    def _answer(self, target: str, family: int, protocol: str, peer: str, transport: str, alpn: str, host: str, conn: Optional[int] = None,
                request_headers: Optional[Dict[str, str]] = None) -> Tuple[int, bytes, List[Tuple[str, str]]]:
        """``request_headers`` are the headers of the request with their names in lower case (h1, h2 and h3 each hand them over as they read them); the record keeps ``accept_encoding`` and ``available_dictionary`` as the server sees them (None when absent)."""
        path, mark, query = target.partition("?")
        seen = request_headers or {}
        self._record({"service": self.name, "event": "request", "transport": transport, "family": family, "alpn": alpn, "host": host, "path": path, "query": mark + query, "conn": conn,
                      "port": self.port, "client": lab.client_of_source(peer), "accept_encoding": seen.get("accept-encoding"), "available_dictionary": seen.get("available-dictionary")})
        if path == PRECONNECT_PATH:
            body = ('<!doctype html><meta charset="utf-8"><title>preconnect</title><link rel="preconnect" href="https://%s:%d"><p>preconnect</p>' % (PRE_HOST, self.port)).encode("utf-8")
            return 200, body, [("content-type", "text/html; charset=utf-8"), ("content-length", str(len(body))), ("alt-svc", self.alt_svc), ("cache-control", "no-store")]
        if path == MODEL_DICTIONARY_PATH:
            return 200, MODEL_DICTIONARY_BODY, [("content-type", "text/plain; charset=utf-8"), ("content-length", str(len(MODEL_DICTIONARY_BODY))), ("use-as-dictionary", 'match="%s"' % MODEL_USE_PATH),
                                                ("cache-control", "max-age=86400"), ("alt-svc", self.alt_svc)]
        if path == MODEL_USE_PATH:
            return 200, b"", [("content-type", "text/plain; charset=utf-8"), ("content-length", "0"), ("cache-control", "no-store"), ("alt-svc", self.alt_svc)]
        if path != FAMILY_PATH:
            return 404, b"", [("content-length", "0")]
        body = json.dumps({"family": family, "protocol": protocol}).encode("utf-8")
        return 200, body, [("content-type", "text/plain; charset=utf-8"), ("content-length", str(len(body))), ("access-control-allow-origin", "*"), ("alt-svc", self.alt_svc),
                           ("cache-control", "no-store")]

    # --- TCP: accept, TLS, then h2 or h1.1 -------------------------------------------------------------------------------------------------------
    def _accepted(self, peer: Tuple[Any, ...]) -> int:
        """Called for every TCP connection accepted, before anything is read from it: its number, and a record (the browser's own early connections send no request; ``source`` is the address the connection came from, unmapped)."""
        mono_ns, wall_ns = time.monotonic_ns(), time.time_ns()     # the monotonic clock of this process on accept and around the server's TLS handshake, and a wall clock next to it, to map these times to the browser's log (diagnosis only, nothing reads it)
        conn = next(self._connections)
        source = _unmapped(peer[0])
        self._record({"service": self.name, "event": "accept", "transport": "tcp", "family": family_of(source), "conn": conn, "port": self.port, "client": lab.client_of_source(source), "source": source,
                      "mono_ns": mono_ns, "wall_ns": wall_ns})
        return conn

    @staticmethod
    def _server_name_seen(tls: Any, server_name: Optional[str], _context: Any) -> None:
        """The server name of the ClientHello, kept on the socket for the record of the handshake."""
        tls.lab_server_name = server_name or ""

    def _serve_tcp(self, connection: socket.socket, peer: Tuple[Any, ...], track: Track, conn: int) -> None:
        source = _unmapped(peer[0])
        self._quic_first.hold(source, [])        # a QUIC handshake of this client in progress is served first, as on a real network (see ``_QuicFirst``)
        tls = self._tls.wrap_socket(connection, server_side=True, do_handshake_on_connect=False)
        track(tls)
        try:
            began_ns = time.monotonic_ns()
            tls.do_handshake()
            ended_ns = time.monotonic_ns()
            wall_ns = time.time_ns()
            alpn = tls.selected_alpn_protocol() or "http/1.1"
            self._record({"service": self.name, "event": "handshake", "transport": "tcp", "family": family_of(source), "alpn": alpn, "host": getattr(tls, "lab_server_name", ""), "conn": conn,
                          "port": self.port, "client": lab.client_of_source(source), "began_ns": began_ns, "ended_ns": ended_ns, "wall_ns": wall_ns})
            if alpn == "h2":
                self._h2(tls, source, family_of(source), conn)
            else:
                self._h1(tls, source, family_of(source), conn)
        finally:
            tls.close()

    def _h1(self, tls: ssl.SSLSocket, source: str, family: int, conn: int) -> None:
        head = _read_head(tls)
        if head is None:
            return
        _method, target, request_headers = _request_of(head)
        status, body, headers = self._answer(target, family, "h1", source, "tcp", "http/1.1", request_headers.get("host", ""), conn, request_headers)
        lines = "".join("%s: %s\r\n" % (k, v) for k, v in headers)
        tls.sendall(("HTTP/1.1 %d %s\r\n%sConnection: close\r\n\r\n" % (status, _REASONS[status], lines)).encode("latin-1") + body)

    def _h2(self, tls: ssl.SSLSocket, source: str, family: int, conn: int) -> None:
        import h2.config
        import h2.connection
        import h2.events
        import h2.exceptions

        connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=False, header_encoding="utf-8"))
        connection.initiate_connection()
        tls.sendall(connection.data_to_send())
        while True:
            data = tls.recv(65536)
            if not data:
                return
            try:
                events = connection.receive_data(data)
            except h2.exceptions.ProtocolError:
                tls.sendall(connection.data_to_send())
                return
            for event in events:
                if isinstance(event, h2.events.RequestReceived):
                    request = dict(event.headers)
                    status, body, headers = self._answer(request.get(":path", "/"), family, "h2", source, "tcp", "h2", request.get(":authority", ""), conn,
                                                         {str(k).lower(): str(v) for k, v in event.headers})
                    connection.send_headers(event.stream_id, [(":status", str(status))] + headers)
                    connection.send_data(event.stream_id, body, end_stream=True)
                elif isinstance(event, h2.events.DataReceived):
                    connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                elif isinstance(event, h2.events.ConnectionTerminated):
                    return
            out = connection.data_to_send()
            if out:
                tls.sendall(out)

    # --- UDP: QUIC and HTTP/3 -------------------------------------------------------------------------------------------------------------------
    def _quic_server_class(self) -> Any:
        from aioquic.asyncio.protocol import QuicConnectionProtocol
        from aioquic.asyncio.server import QuicServer
        from aioquic.h3.connection import H3Connection
        from aioquic.h3.events import HeadersReceived
        from aioquic.quic.events import ConnectionTerminated, HandshakeCompleted, ProtocolNegotiated

        site = self

        class Protocol(QuicConnectionProtocol):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self._http: Any = None
                self._handshaking: Optional[str] = None
                self._began = False
                self._server_name: Optional[str] = None

            def datagram_received(self, data: bytes, addr: Any) -> None:
                first = not self._began
                if first:                                 # the first datagram of a peer is the start of its handshake: registered before the server answers it
                    self._began = True
                    self._handshaking = addr[0]
                    site._quic_first.began(addr[0])
                _HELLO.server_name = None
                super().datagram_received(data, addr)
                if self._server_name is None and getattr(_HELLO, "server_name", None) is not None:
                    self._server_name = _HELLO.server_name      # the ClientHello may take more than one datagram: the name is taken from the one that completes it
                if first:                                 # an attempt: recorded when it begins, as the ``accept`` of a TCP connection is, so a handshake that never completes is in the record too (``host`` is "" when the hello is not whole yet)
                    peer = _unmapped(addr[0])
                    site._record({"service": site.name, "event": "attempt", "transport": "quic", "family": family_of(peer), "host": self._server_name or "", "port": site.port,
                                  "client": lab.client_of_source(peer)})
                if self._quic._close_event is not None:
                    self._handshake_ended()

            def _handshake_ended(self) -> None:
                if self._handshaking is not None:
                    peer, self._handshaking = self._handshaking, None
                    site._quic_first.ended(peer)

            def quic_event_received(self, event: Any) -> None:
                if isinstance(event, (HandshakeCompleted, ConnectionTerminated)):
                    self._handshake_ended()
                if isinstance(event, HandshakeCompleted):
                    peer = _unmapped(self._quic._network_paths[0].addr[0])
                    site._record({"service": site.name, "event": "handshake", "transport": "quic", "family": family_of(peer), "alpn": "h3", "host": self._server_name or "", "port": site.port,
                                  "client": lab.client_of_source(peer)})
                if isinstance(event, ProtocolNegotiated):
                    self._http = H3Connection(self._quic)
                if self._http is None:
                    return
                for http_event in self._http.handle_event(event):
                    if isinstance(http_event, HeadersReceived):
                        request = dict(http_event.headers)
                        target = request.get(b":path", b"/").decode("latin-1")
                        peer = _unmapped(self._quic._network_paths[0].addr[0])
                        status, body, headers = site._answer(target, family_of(peer), "h3", peer, "quic", "h3", request.get(b":authority", b"").decode("latin-1"),
                                                             request_headers={k.decode("latin-1").lower(): v.decode("latin-1") for k, v in http_event.headers})
                        self._http.send_headers(http_event.stream_id, [(b":status", str(status).encode())] + [(k.encode(), v.encode()) for k, v in headers])
                        self._http.send_data(http_event.stream_id, body, end_stream=True)
                        self.transmit()

        class Endpoint(QuicServer):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self.lost = asyncio.Event()

            def connection_lost(self, exc: Optional[BaseException]) -> None:
                self.lost.set()

        return Endpoint, Protocol

    def _run_quic(self, started: threading.Event, failures: List[BaseException]) -> None:
        from aioquic.h3.connection import H3_ALPN
        from aioquic.quic.configuration import QuicConfiguration

        loop = self._loop
        assert loop is not None
        asyncio.set_event_loop(loop)
        endpoints: List[Any] = []
        try:
            _tap_client_hello()
            configuration = QuicConfiguration(is_client=False, alpn_protocols=H3_ALPN)
            if self._idle is not None:
                configuration.idle_timeout = self._idle
            configuration.load_cert_chain(str(self._certificate), str(self._key))
            endpoint_class, protocol_class = self._quic_server_class()
            for udp in self._udp_sockets:
                _transport, endpoint = loop.run_until_complete(loop.create_datagram_endpoint(
                    lambda: endpoint_class(configuration=configuration, create_protocol=protocol_class), sock=udp))
                endpoints.append(endpoint)
        except BaseException as failure:  # noqa: BLE001 - handed to the thread that started this one
            failures.append(failure)
        started.set()
        try:
            if not failures:
                loop.run_forever()
        finally:
            # The loop is closed HERE, on its own thread and after every endpoint has lost its transport: a loop that is only stopped is closed later by whichever thread the garbage
            # collector runs in, and on Windows the proactor's close then waits for the UDP receive still pending on it (see ``_h3_server.H3Server``).
            for endpoint in endpoints:
                endpoint.close()

            async def every_transport_is_gone() -> None:
                await asyncio.wait_for(asyncio.gather(*(e.lost.wait() for e in endpoints)), 30)

            try:
                loop.run_until_complete(every_transport_is_gone())
            except Exception as failure:  # noqa: BLE001 - a transport that did not end in 30 s is reported, the loop is closed anyway
                self._failed(self.name, failure)
            loop.close()

    def start(self) -> None:
        for service in self._services:
            service.start()
        self._loop = asyncio.new_event_loop()
        started, failures = threading.Event(), []
        self._thread = threading.Thread(target=self._run_quic, args=(started, failures), name="dsrv-%s-quic" % self.name, daemon=True)
        self._thread.start()
        if not started.wait(30) and not failures:
            failures.append(RuntimeError("no endpoint was made in 30 s"))
        if failures:
            self._thread.join(30)
            raise RuntimeError("the QUIC server of the %s site did not start: %r" % (self.name, failures[0])) from failures[0]

    def stop(self) -> List[str]:
        self._quic_first.release_all()
        survivors: List[str] = []
        for service in self._services:
            survivors += service.stop()
        if self._loop is not None and self._thread is not None and self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(30)
            if self._thread.is_alive():
                survivors.append(self._thread.name)
        for udp in self._udp_sockets:
            udp.close()
        return survivors


# ---------------------------------------------------------------------------------------------------------------------------------------------- the DoH

def _message_of(method: str, target: str, body: bytes) -> bytes:
    """The DNS message a DoH request carries: the body of a POST, the ``dns`` parameter (base64url) of a GET."""
    if method == "POST":
        return body
    values = parse_qs(urlsplit(target).query).get("dns")
    if not values:
        return b""
    return base64.urlsafe_b64decode(values[0] + "=" * (-len(values[0]) % 4))


class LabDoh(FakeDoh):
    """The DoH of the tests (``_doh_servers.FakeDoh``: RFC 8484 over h2 and h1.1, GET and POST, the HTTP checks) answering from the zone of the lab instead of one address per name. Its own
    listener (loopback, a port of the system's) is not used and is closed with it; the connections are handed to ``serve`` by the service that listens at the address of the provider, with
    the family of the client as ``via``."""

    def __init__(self, zone: Dict[str, Dict[str, List[str]]], record: Callable[[Dict[str, Any]], None], latency: Optional[Profile] = None) -> None:
        super().__init__()
        self.lab_zone, self.lab_record = zone, record
        #: The network of the lab (``_dualstack_latency``): an answer it says to hold is sent that long after its question, as the lab's DNS holds it (``_dualstack_dns.ZoneServer``).
        self.lab_latency = latency

    def _answer(self, via: str, method: str, target: str, content_type: str, body: bytes) -> Any:
        reply = super()._answer(via, method, target, content_type, body)
        if reply.status != 200:
            return reply
        query = dns.parse(_message_of(method, target, body))
        if query is None:
            return reply
        held = self.lab_latency.delay_of(query.name, query.type_name) if self.lab_latency is not None else 0.0
        self.lab_record({"service": "doh", "name": query.name, "type": query.type_name, "family": int(via) if via.isdigit() else 0, "method": method, **({"held": held} if self.lab_latency is not None else {})})
        return reply._replace(body=dns.answer(query, self.lab_zone), delay=reply.delay + held)

    def close(self) -> None:
        try:
            self._listener.shutdown(socket.SHUT_RDWR)       # wakes the accept thread of the unused listener on Linux
        except OSError:
            pass
        super().close()


# ---------------------------------------------------------------------------------------------------------------------------------------------- the STUN

_MAGIC = b"\x21\x12\xa4\x42"
BINDING_REQUEST = b"\x00\x01"
BINDING_RESPONSE = b"\x01\x01"
XOR_MAPPED_ADDRESS = 0x0020


def binding_response(request: bytes, source: Tuple[str, int], exit_address: Optional[str] = None) -> Optional[bytes]:
    """The Binding success response (RFC 5389) to ``request`` with ``XOR-MAPPED-ADDRESS`` = ``source`` (the address and port the request came from; the address is ``exit_address`` instead when
    one is given), or None when the datagram is not a Binding request (too short, another method, no magic cookie)."""
    if len(request) < 20 or request[0:2] != BINDING_REQUEST or request[4:8] != _MAGIC:
        return None
    transaction = request[8:20]
    address = ipaddress.ip_address(exit_address or _unmapped(source[0]))
    mask = _MAGIC if address.version == 4 else _MAGIC + transaction
    value = bytes(a ^ b for a, b in zip(address.packed, mask))
    attribute = struct.pack("!HH", XOR_MAPPED_ADDRESS, 4 + len(value)) + (b"\x00\x01" if address.version == 4 else b"\x00\x02") + struct.pack("!H", source[1] ^ 0x2112) + value
    return BINDING_RESPONSE + struct.pack("!H", len(attribute)) + _MAGIC + transaction + attribute


def via_of(address: str) -> str:
    """The kind of ICE server a request reached by its destination ``address``: ``name`` for the addresses ``stun.test`` leads to, ``lit6`` for any other IPv6 address and ``lit4`` for any other IPv4 one."""
    parsed = ipaddress.ip_address(_unmapped(address))
    if parsed in (ipaddress.ip_address(STUN_NAME4), ipaddress.ip_address(STUN_NAME6)):
        return VIA_NAME
    return VIA_LIT6 if parsed.version == 6 else VIA_LIT4


def _classifier() -> Callable[[str], str]:
    """The class of an address as the cells give it to the address of a candidate (``_dualstack_cells.address_class``): the one classification, read when the server is made (a lazy import: the cells import this module)."""
    import _dualstack_cells as cells

    return cells.address_class


class StunServer:
    """A STUN server on UDP sockets (one thread each): answers every Binding request with the address it came from (the declared exit of its family when ``exits`` is given) and records the family, ``via`` (the kind
    of ICE server of the socket the request reached, ``via_of``), ``port`` (the source port of the request, the port the answer reports back) and ``mapped`` (the class, as ``_dualstack_cells.address_class`` gives it, of the
    address the answer reports back: never the address). ``stop`` wakes each thread with a datagram of its own
    (closing a socket does not wake a ``recvfrom`` in another thread on Linux), joins it and closes the socket."""

    def __init__(self, sockets: Sequence[socket.socket], record: Callable[[Dict[str, Any]], None], exits: Optional[Dict[int, str]] = None) -> None:
        self._sockets, self._record, self._exits = list(sockets), record, exits
        self.port: int = self._sockets[0].getsockname()[1]
        self._classify = _classifier()
        self._via = {id(s): via_of(s.getsockname()[0]) for s in self._sockets}
        self._closing = threading.Event()
        self._threads = [threading.Thread(target=self._serve, args=(s,), name="dsrv-stun-%d" % i, daemon=True) for i, s in enumerate(self._sockets)]

    def start(self) -> None:
        for thread in self._threads:
            thread.start()

    def _serve(self, sock: socket.socket) -> None:
        while True:
            try:
                data, peer = sock.recvfrom(2048)
            except ConnectionResetError:
                continue                  # an earlier answer found nobody: that is that client's business, not the end of the server
            except OSError:
                return
            if self._closing.is_set():
                return
            reported = reported_address(peer[0], self._exits)
            response = binding_response(data, (peer[0], peer[1]), reported)
            if response is None:
                continue
            self._record({"service": "stun", "family": family_of(peer[0]), "client": lab.client_of_source(peer[0]), "via": self._via[id(sock)], "port": peer[1], "mapped": self._classify(reported)})
            try:
                sock.sendto(response, peer)
            except OSError:
                if self._closing.is_set():
                    return

    def stop(self) -> List[str]:
        self._closing.set()
        for sock in self._sockets:
            try:
                waker = socket.socket(sock.family, socket.SOCK_DGRAM)
                try:
                    waker.sendto(b"", sock.getsockname()[:2])
                finally:
                    waker.close()
            except OSError:
                pass
        survivors: List[str] = []
        for thread in self._threads:
            if thread.is_alive():
                thread.join(30)
                if thread.is_alive():
                    survivors.append(thread.name)
        for sock in self._sockets:
            sock.close()
        return survivors


# ---------------------------------------------------------------------------------------------------------------------------------------------- the portal

class PortalServer:
    """Plain HTTP/1.1 at the addresses of ``firefox-portal-detection.com``: the server the connectivity service and the captive-portal detector of Firefox ask. ``/success.txt`` (any query: the service adds ``?ipv4`` and
    ``?ipv6``) answers 200 and ``success\\n``; ``/generate_204`` answers 204 with no body; any other path is a 404. The record holds the family, the host, the path and the whole query."""

    def __init__(self, sockets: Dict[Tuple[str, str], socket.socket], record: Callable[[Dict[str, Any]], None], failed: Callable[[str, BaseException], None],
                 workers: Optional[lab.Workers] = None) -> None:
        self._record = record
        listeners = [s for (_a, kind), s in sockets.items() if kind == "tcp"]
        self.port: int = listeners[0].getsockname()[1]
        self._services = [_TcpService("portal", listener, self._serve, failed, None, workers) for listener in listeners]

    @staticmethod
    def response(target: str) -> Tuple[int, bytes, List[Tuple[str, str]]]:
        """The status, body and headers for the request target ``target``."""
        path = target.split("?", 1)[0]
        if path == SUCCESS_PATH:
            return 200, SUCCESS_BODY, [("Content-Type", "text/plain"), ("Content-Length", str(len(SUCCESS_BODY))), ("Cache-Control", "no-cache, no-store, must-revalidate")]
        if path == NO_CONTENT_PATH:
            return 204, b"", [("Cache-Control", "no-cache, no-store, must-revalidate")]
        return 404, b"", [("Content-Length", "0")]

    def _serve(self, connection: socket.socket, peer: Tuple[Any, ...], _track: Track, _token: Any) -> None:
        source = _unmapped(peer[0])
        head = _read_head(connection)      # type: ignore[arg-type] - a plain socket reads as the TLS one does
        if head is None:
            return
        _method, target, headers = _request_of(head)
        path, mark, query = target.partition("?")
        self._record({"service": "portal", "family": family_of(source), "host": headers.get("host", ""), "path": path, "query": mark + query, "client": lab.client_of_source(source)})
        status, body, response_headers = self.response(target)
        lines = "".join("%s: %s\r\n" % (k, v) for k, v in response_headers)
        connection.sendall(("HTTP/1.1 %d %s\r\n%sConnection: close\r\n\r\n" % (status, _REASONS[status], lines)).encode("latin-1") + body)

    def start(self) -> None:
        for service in self._services:
            service.start()

    def stop(self) -> List[str]:
        survivors: List[str] = []
        for service in self._services:
            survivors += service.stop()
        return survivors


# ---------------------------------------------------------------------------------------------------------------------------------------------- the plain site

class PlainSiteServer:
    """Plain HTTP/1.1, no TLS, at the addresses of the site and at a port of its own. ``name`` is what its records say: ``plain``, the origin ``pre.test`` has over ``http``, or ``plain-page``, which is given the port of
    the other (``pre_port``) and serves at ``PRECONNECT_PLAIN_PATH`` the page that names it in a preconnect link. ``GET /family`` answers what the site answers (``{"family": 4 | 6, "protocol": "h1"}``, text/plain); any
    other path is a 404. The record, in the same log as the site's, holds for each TCP connection accepted, before anything is
    read from it, an ``accept`` (``service`` its name, ``transport``, ``family``, ``conn``, ``port``, ``client`` and ``source``, as the site's own) and for each request a ``request`` (the same fields, and ``host``,
    ``path`` and the whole ``query``): a connection the browser opens ahead of a request is in the record with no request after it. The port of ``plain`` serves no other name, so every ``accept`` of it is a connection to ``pre.test``."""

    def __init__(self, name: str, sockets: Dict[Tuple[str, str], socket.socket], record: Callable[[Dict[str, Any]], None], failed: Callable[[str, BaseException], None], pre_port: Optional[int] = None,
                 workers: Optional[lab.Workers] = None) -> None:
        self.name, self._record, self._pre_port = name, record, pre_port
        listeners = [s for (_a, kind), s in sockets.items() if kind == "tcp"]
        self.port: int = listeners[0].getsockname()[1]
        self._connections = itertools.count(1)
        self._services = [_TcpService(self.name, listener, self._serve, failed, self._accepted, workers) for listener in listeners]

    def _accepted(self, peer: Tuple[Any, ...]) -> int:
        conn = next(self._connections)
        source = _unmapped(peer[0])
        self._record({"service": self.name, "event": "accept", "transport": "tcp", "family": family_of(source), "conn": conn, "port": self.port, "client": lab.client_of_source(source), "source": source})
        return conn

    def _serve(self, connection: socket.socket, peer: Tuple[Any, ...], _track: Track, conn: int) -> None:
        source = _unmapped(peer[0])
        head = _read_head(connection)      # type: ignore[arg-type] - a plain socket reads as the TLS one does
        if head is None:
            return
        _method, target, headers = _request_of(head)
        path, mark, query = target.partition("?")
        family = family_of(source)
        self._record({"service": self.name, "event": "request", "transport": "tcp", "family": family, "alpn": "http/1.1", "host": headers.get("host", ""), "path": path, "query": mark + query,
                      "conn": conn, "port": self.port, "client": lab.client_of_source(source), "source": source})
        if path == PRECONNECT_PLAIN_PATH and self._pre_port is not None:
            page = ('<!doctype html><meta charset="utf-8"><title>preconnect</title><link rel="preconnect" href="http://%s:%d"><p>preconnect</p>' % (PRE_HOST, self._pre_port)).encode("utf-8")
            connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: %d\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n" % len(page) + page)
            return
        if path != FAMILY_PATH:
            connection.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        body = json.dumps({"family": family, "protocol": "h1"}).encode("utf-8")
        connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: %d\r\nAccess-Control-Allow-Origin: *\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n" % len(body) + body)

    def start(self) -> None:
        for service in self._services:
            service.start()

    def stop(self) -> List[str]:
        survivors: List[str] = []
        for service in self._services:
            survivors += service.stop()
        return survivors


# ---------------------------------------------------------------------------------------------------------------------------------------------- the echoes

class EchoServer:
    """HTTPS for the hosts the core asks where it leaves from: the answer is the address the request came from (the declared exit of its family when ``exits`` is given; plain text, ``ip=`` lines
    for ``TRACE_PATH``), the record holds the family, the host the client asked for and the path."""

    def __init__(self, sockets: Dict[Tuple[str, str], socket.socket], certificate: Path, key: Path, record: Callable[[Dict[str, Any]], None],
                 failed: Callable[[str, BaseException], None], exits: Optional[Dict[int, str]] = None, workers: Optional[lab.Workers] = None) -> None:
        self._record, self._exits = record, exits
        self._tls = _tls_server(certificate, key, ())
        listeners = [s for (_a, kind), s in sockets.items() if kind == "tcp"]
        self.port: int = listeners[0].getsockname()[1]
        self._services = [_TcpService("echo", listener, self._serve, failed, None, workers) for listener in listeners]

    def _serve(self, connection: socket.socket, peer: Tuple[Any, ...], track: Track, _token: Any) -> None:
        source = _unmapped(peer[0])
        no_delay(connection)      # the echo of the exit is ours only: retail does not traverse it (see _tcp_nodelay)
        tls = self._tls.wrap_socket(connection, server_side=True, do_handshake_on_connect=False)
        track(tls)
        try:
            tls.do_handshake()
            head = _read_head(tls)
            if head is None:
                return
            _method, target, headers = _request_of(head)
            path = target.split("?", 1)[0]
            self._record({"service": "echo", "family": family_of(source), "host": headers.get("host", ""), "path": path, "client": lab.client_of_source(source)})
            reported = reported_address(source, self._exits)
            text = ("ip=%s\n" % reported) if path == TRACE_PATH else reported + "\n"
            body = text.encode("utf-8")
            tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: %d\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n" % len(body) + body)
        finally:
            tls.close()

    def start(self) -> None:
        for service in self._services:
            service.start()

    def stop(self) -> List[str]:
        survivors: List[str] = []
        for service in self._services:
            survivors += service.stop()
        return survivors


class MozillaServer:
    """HTTPS for the two production names of Mozilla that Nimbus needs (``_dualstack_mozilla``): the record that is pinned, at the production paths, under the lab's CA. One request on each connection
    (``Connection: close``); the record holds the family, the host the client asked for, the path, the whole query and the status."""

    def __init__(self, sockets: Dict[Tuple[str, str], socket.socket], certificate: Path, key: Path, record: Callable[[Dict[str, Any]], None],
                 failed: Callable[[str, BaseException], None], workers: Optional[lab.Workers] = None) -> None:
        self._record = record
        self._tls = _tls_server(certificate, key, ())
        listeners = [s for (_a, kind), s in sockets.items() if kind == "tcp"]
        self.port: int = listeners[0].getsockname()[1]
        self._services = [_TcpService("mozilla", listener, self._serve, failed, None, workers) for listener in listeners]

    def _serve(self, connection: socket.socket, peer: Tuple[Any, ...], track: Track, _token: Any) -> None:
        source = _unmapped(peer[0])
        tls = self._tls.wrap_socket(connection, server_side=True, do_handshake_on_connect=False)
        track(tls)
        try:
            tls.do_handshake()
            head = _read_head(tls)
            if head is None:
                return
            method, target, headers = _request_of(head)
            status, response_headers, body = mozilla.answer(method, headers.get("host", ""), target, time.time())
            query = "?" + target.split("?", 1)[1] if "?" in target else ""
            self._record({"service": "mozilla", "family": family_of(source), "host": headers.get("host", ""), "path": target.split("?", 1)[0], "query": query, "status": status,
                          "client": lab.client_of_source(source)})
            lines = "".join("%s: %s\r\n" % pair for pair in response_headers)
            tls.sendall(("HTTP/1.1 %d %s\r\n%s\r\n" % (status, _REASONS.get(status, "Error"), lines)).encode("ascii") + (b"" if method == "HEAD" else body))
        finally:
            tls.close()

    def start(self) -> None:
        for service in self._services:
            service.start()

    def stop(self) -> List[str]:
        survivors: List[str] = []
        for service in self._services:
            survivors += service.stop()
        return survivors


# ---------------------------------------------------------------------------------------------------------------------------------------------- all of them

class Services:
    """Every service of the plan, started together. ``start`` returns the published ports; ``stop`` closes everything and returns the names of the threads that outlived the close. Nothing is bound
    before the echo hosts of the core are all known (an unknown one raises before the first socket)."""

    def __init__(self, plan: Plan, out: Path, namespace: str = "", zone: Optional[Dict[str, Dict[str, List[str]]]] = None, core: Any = None,
                 quic_idle_timeout: Optional[float] = None, declared_exits: Optional[Dict[int, str]] = None, latency: Optional[Profile] = None) -> None:
        self.plan, self.out, self.namespace, self.core, self._idle = plan, out, namespace, core, quic_idle_timeout
        self.latency = latency
        self.declared_exits = declared_exits
        self.zone = zone
        self.ports: Dict[str, int] = {}
        self.authority: Optional[LabAuthority] = None
        self.log: Optional[_Log] = None
        self.sites: Dict[str, SiteServer] = {}
        self.doh: Optional[LabDoh] = None
        self._parts: List[Any] = []
        self._doh_services: List[_TcpService] = []
        #: The workers of the whole process, shared by every service: started before the first service starts, stopped after the last has stopped.
        self._workers = lab.Workers("services", self._record)
        self._errors: List[Tuple[str, BaseException]] = []
        self._opened: List[socket.socket] = []
        self._diagnostic = mozlog.diagnostic()

    @property
    def ca_bundle(self) -> Path:
        return self.out / CA_BUNDLE_NAME

    @property
    def errors(self) -> List[Tuple[str, BaseException]]:
        """The connections that ended in an exception (a handshake the client refused, a reset), service by service: read by the tests, recorded in the log of the services too."""
        return list(self._errors)

    def _record(self, record: Dict[str, Any]) -> None:
        if self.log is not None:
            if self._diagnostic and "wall_ns" not in record:
                record = dict(record, wall_ns=time.time_ns())
            self.log(dict(record, ns=self.namespace))

    def _failed(self, service: str, failure: BaseException) -> None:
        self._errors.append((service, failure))
        self._record({"service": service, "error": type(failure).__name__})

    def _open(self, addresses: Sequence[str], kinds: Sequence[str], port: int) -> Dict[Tuple[str, str], socket.socket]:
        sockets = open_sockets(addresses, kinds, port)
        self._opened += sockets.values()
        return sockets

    def start(self) -> Dict[str, int]:
        named, _literals = echo_hosts(self.core)
        core_stun(self.core)
        zone = self.zone if self.zone is not None else build_zone(self.core)
        self.out.mkdir(parents=True, exist_ok=True)
        self.log = _Log(self.out / LOG_NAME)
        self.authority = LabAuthority(self.out)
        plan = self.plan
        try:
            self._workers.start()
            site_names = sorted(lab.NAMES.values()) + [HINT_HOST, PRE_HOST]
            site_cert = self.authority.issue("site", site_names, plan.site)
            doh_cert = self.authority.issue("doh", [DOH_HOST], plan.doh)
            echo_cert = self.authority.issue("echo", sorted(named), plan.echo)
            mozilla_cert = self.authority.issue("mozilla", list(mozilla.hosts()), plan.mozilla) if plan.mozilla else None
            if plan.plain_port is not None:
                plain = PlainSiteServer("plain", self._open(plan.site, ("tcp",), plan.plain_port), self._record, self._failed, workers=self._workers)
                self._parts.append(plain)
                self.ports["plain"] = plain.port
                page = PlainSiteServer("plain-page", self._open(plan.site, ("tcp",), plan.plain_page_port), self._record, self._failed, plain.port, self._workers)
                self._parts.append(page)
                self.ports["plain-page"] = page.port
            for name, port in (("site", plan.site_port), ("hint", plan.hint_port)):
                if port is None:
                    continue
                site = SiteServer(name, self._open(plan.site, ("tcp", "udp"), port), *site_cert, self._record, self._failed, self._idle, self._workers)
                self.sites[name] = site
                self._parts.append(site)
                self.ports[name] = site.port
            self.doh = LabDoh(zone, self._record, self.latency)
            self.doh.use_certificate(*doh_cert)
            doh_listeners = list(self._open(plan.doh, ("tcp",), plan.doh_port).values())
            self.ports["doh"] = doh_listeners[0].getsockname()[1]
            self._doh_services = [_TcpService("doh", listener, self._serve_doh, self._failed, None, self._workers) for listener in doh_listeners]
            echo = EchoServer(self._open(plan.echo, ("tcp",), plan.echo_port), *echo_cert, self._record, self._failed, self.declared_exits, self._workers)
            self._parts.append(echo)
            self.ports["echo"] = echo.port
            if mozilla_cert is not None:
                server = MozillaServer(self._open(plan.mozilla, ("tcp",), plan.mozilla_port), *mozilla_cert, self._record, self._failed, self._workers)
                self._parts.append(server)
                self.ports["mozilla"] = server.port
            if plan.portal:
                portal = PortalServer(self._open(plan.portal, ("tcp",), plan.portal_port), self._record, self._failed, self._workers)
                self._parts.append(portal)
                self.ports["portal"] = portal.port
            stun_sockets = self._open(plan.stun, ("udp",), plan.stun_port)
            sockets = list(stun_sockets.values())
            for index, (address, number) in enumerate(plan.core_stun):
                measured = list(self._open([address], ("udp",), number).values())
                sockets += measured
                self.ports["stun_core_%d" % index] = measured[0].getsockname()[1]
            stun = StunServer(sockets, self._record, self.declared_exits)
            self._parts.append(stun)
            self.ports["stun"] = stun.port
            for part in self._parts:
                part.start()
            for service in self._doh_services:
                service.start()
        except BaseException:
            self.stop()
            raise
        return dict(self.ports)

    def _serve_doh(self, connection: socket.socket, peer: Tuple[Any, ...], _track: Track, _token: Any) -> None:
        assert self.doh is not None
        self.doh.serve(connection, str(family_of(_unmapped(peer[0]))))

    def stop(self) -> List[str]:
        survivors: List[str] = []
        for part in reversed(self._parts):
            survivors += part.stop()
        self._parts = []
        for service in self._doh_services:
            survivors += service.stop()
        self._doh_services = []
        survivors += self._workers.stop(30)      # after the last service stopped: no connection is handed to it any more
        if self.doh is not None:
            self.doh.close()
            self.doh = None
        for sock in self._opened:
            sock.close()
        self._opened = []
        if self.log is not None:
            self.log.close()
            self.log = None
        return survivors


class _Probe:
    """Diagnostic run only: a thread that ticks every 5 ms and records a tick that took more than 20 ms longer (a stall of this process), with the CPU this process burnt and the idle time of each CPU
    during it, and the last frames of every thread; and once a second the totals of its ticks. Records go to ``record``."""

    TICK_NS = 5_000_000
    STALL_NS = 20_000_000
    FRAMES = 6

    def __init__(self, record: Callable[[Dict[str, Any]], None]) -> None:
        self._record = record
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="dsrv-probe", daemon=True)
        self._birth = threading.Thread(target=self._birth_loop, name="dsrv-probe-birth", daemon=True)

    def start(self) -> None:
        self._thread.start()
        self._birth.start()

    def stop(self) -> None:
        self._stop.set()
        for thread in (self._thread, self._birth):
            if thread.is_alive() and thread is not threading.current_thread():
                thread.join(10)

    BIRTH_EVERY_S = 0.1
    BIRTH_SLOW_NS = 5_000_000

    def _birth_loop(self) -> None:
        """Every 100 ms: how long a thread takes to run its first line after ``start`` was called (the time of the birth of a thread in this process, the cost a connection no longer pays). A birth over 5 ms is a record;
        once a second the longest and the count are."""
        failed = False
        count, longest, second_start = 0, 0, time.perf_counter_ns()
        while not self._stop.wait(self.BIRTH_EVERY_S):
            try:
                first: List[int] = []
                t0, w0 = time.perf_counter_ns(), time.time_ns()
                empty = threading.Thread(target=lambda: first.append(time.perf_counter_ns()), name="dsrv-probe-birth-empty", daemon=True)
                empty.start()
                empty.join(10)
                if first:
                    birth_ns = first[0] - t0
                    count, longest = count + 1, max(longest, birth_ns)
                    if birth_ns > self.BIRTH_SLOW_NS:
                        self._record({"service": "probe", "event": "birth", "wall_ns": w0, "birth_ns": birth_ns})
                now = time.perf_counter_ns()
                if now - second_start >= 1_000_000_000:
                    self._record({"service": "probe", "event": "birth-second", "wall_ns": time.time_ns(), "max_birth_ns": longest, "count": count})
                    count, longest, second_start = 0, 0, now
            except Exception as failure:  # noqa: BLE001 - the probe never ends the services
                if not failed:
                    failed = True
                    try:
                        self._record({"service": "probe", "event": "error", "error": "birth: %s: %s" % (type(failure).__name__, failure)})
                    except Exception:  # noqa: BLE001
                        pass

    @staticmethod
    def _idle(psutil: Any) -> Optional[List[float]]:
        if psutil is None:
            return None
        try:
            return [cpu.idle for cpu in psutil.cpu_times(percpu=True)]
        except Exception:  # noqa: BLE001 - a diagnostic reading that fails is a None
            return None

    @staticmethod
    def _idle_delta(before: Optional[List[float]], after: Optional[List[float]]) -> Optional[List[int]]:
        if before is None or after is None or len(before) != len(after):
            return None
        return [int((b - a) * 1e9) for a, b in zip(before, after)]

    @staticmethod
    def _priority(psutil: Any) -> Optional[Dict[str, Any]]:
        """The priority (``psutil`` ``nice``) of the process of the services and of every process named firefox(.exe), and of the parent (the launcher) of the services and of every such process whose parent is not itself one; a process that goes away or denies the read is skipped."""
        if psutil is None:
            return None

        def parent_of(process: Any) -> Optional[Dict[str, Any]]:
            try:
                parent = process.parent()
                if parent is None:
                    return None
                return {"ppid": parent.pid, "name": parent.name(), "nice": parent.nice()}
            except Exception:  # noqa: BLE001 - a parent that is gone or denied is skipped
                return None

        found: Dict[int, int] = {}
        browsers: Dict[int, Any] = {}
        try:
            for process in psutil.process_iter(["name"]):
                try:
                    if (process.info.get("name") or "").lower() in ("firefox", "firefox.exe"):
                        browsers[process.pid] = process
                        found[process.pid] = process.nice()
                except Exception:  # noqa: BLE001 - a process that is gone or denied is skipped
                    pass
            launchers: Dict[str, Dict[str, Any]] = {}
            for pid, process in browsers.items():
                try:
                    if process.ppid() in browsers:
                        continue
                except Exception:  # noqa: BLE001
                    continue
                entry = parent_of(process)
                if entry is not None:
                    launchers[str(pid)] = entry
            me = psutil.Process()
            result: Dict[str, Any] = {"self": me.nice(), "firefox": found, "firefox_parent": launchers}
            own = parent_of(me)
            if own is not None:
                result["self_parent"] = own
            return result
        except Exception:  # noqa: BLE001 - a diagnostic reading that fails is a None
            return None

    def _threads(self) -> Dict[str, List[str]]:
        names = {t.ident: t.name for t in threading.enumerate()}
        found: Dict[str, List[str]] = {}
        for ident, frame in sys._current_frames().items():
            name = names.get(ident) or str(ident)
            if name in found:
                name = "%s#%s" % (name, ident)
            found[name] = ["%s:%d %s" % (Path(f.filename).name, f.lineno or 0, f.name) for f in traceback.extract_stack(frame)[-self.FRAMES:]]
        return found

    def _loop(self) -> None:
        try:
            import psutil
        except Exception:  # noqa: BLE001
            psutil = None
        failed = False
        total: Dict[str, Any] = {}
        second_start = time.perf_counter_ns()
        while not self._stop.is_set():
            try:
                t0, c0, i0 = time.perf_counter_ns(), time.process_time_ns(), self._idle(psutil)
                if self._stop.wait(self.TICK_NS / 1e9):
                    return
                t1, c1, i1 = time.perf_counter_ns(), time.process_time_ns(), self._idle(psutil)
                interval, cpu, idle = t1 - t0, c1 - c0, self._idle_delta(i0, i1)
                if interval - self.TICK_NS > self.STALL_NS:
                    self._record({"service": "probe", "event": "stall", "wall_ns": time.time_ns(), "interval_ns": interval, "process_cpu_ns": cpu, "cpu_idle_ns": idle, "threads": self._threads()})
                if not total:
                    total = {"interval_ns": 0, "process_cpu_ns": 0, "cpu_idle_ns": [0] * len(idle) if idle is not None else None, "ticks": 0, "max_tick_ns": 0}
                total["interval_ns"] += interval
                total["process_cpu_ns"] += cpu
                total["ticks"] += 1
                total["max_tick_ns"] = max(total["max_tick_ns"], interval)
                if total["cpu_idle_ns"] is not None:
                    total["cpu_idle_ns"] = [a + b for a, b in zip(total["cpu_idle_ns"], idle)] if idle is not None and len(idle) == len(total["cpu_idle_ns"]) else None
                if t1 - second_start >= 1_000_000_000:
                    self._record(dict(total, service="probe", event="second", wall_ns=time.time_ns(), priority=self._priority(psutil)))
                    total, second_start = {}, t1
            except Exception as failure:  # noqa: BLE001 - the probe never ends the services
                if not failed:
                    failed = True
                    try:
                        self._record({"service": "probe", "event": "error", "error": "%s: %s" % (type(failure).__name__, failure)})
                    except Exception:  # noqa: BLE001
                        pass


class _ThreadSampler:
    """Diagnostic run, Windows only: one reading of the machine's processes and threads (``NtQuerySystemInformation``, ``SystemProcessInformation``, x64 layouts) and of the time each CPU was busy (``SystemProcessorPerformanceInformation``),
    and the row of JSON-able values the thread probe writes for it (``sample``). Nothing here reads a thread by a call for each one except its name (``GetThreadDescription``, once for each thread, cached) and the priority class of the
    browser processes and of Dnscache (``classes``). The deltas are against the previous call, so the first call has none (a process born since the previous call has all its CPU as delta)."""

    PROCESS_INFORMATION = 5
    PROCESSOR_PERFORMANCE = 8
    STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
    FILETIME_UNIX_EPOCH = 116444736000000000      # the 100 ns ticks from 1601-01-01 to 1970-01-01
    TOP = 10
    BROWSER = "firefox.exe"
    #: ``SYSTEM_PROCESS_INFORMATION`` (x64): NextEntryOffset, NumberOfThreads, CycleTime, CreateTime, UserTime, KernelTime, ImageName (Length, MaximumLength, Buffer), BasePriority, UniqueProcessId, InheritedFromUniqueProcessId. The threads follow at ``PROCESS_SIZE``.
    _PROCESS = struct.Struct("<II16xQqqqHH4xQi4xQQ")
    PROCESS_SIZE = 256
    #: ``SYSTEM_THREAD_INFORMATION`` (x64, 80 bytes): KernelTime, UserTime, CreateTime, WaitTime, StartAddress, UniqueProcess, UniqueThread, Priority, BasePriority, ContextSwitches, ThreadState, WaitReason.
    _THREAD = struct.Struct("<qqqI4xQQQiiIII")
    THREAD_SIZE = 80
    #: The three first fields (IdleTime, KernelTime, which holds the idle time, UserTime) of ``SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION`` (48 bytes).
    _CPU = struct.Struct("<qqq")
    CPU_SIZE = 48
    ALWAYS_LISTED = ("DNS Resolver", "Socket Thread")
    READY_STATES = (1, 2, 3)      # Ready, Running, Standby
    PRIORITY_CLASSES = {0x20: "normal", 0x40: "idle", 0x80: "high", 0x100: "realtime", 0x4000: "below_normal", 0x8000: "above_normal"}
    NAME_WAIT_S = 2.0      # a thread without a name is asked again at every reading until it has one, up to this long after it was first seen

    def __init__(self, image: str = "firefox.exe", dns_pid: Optional[Callable[[], Optional[int]]] = None, detail_all: bool = False) -> None:
        import ctypes
        from ctypes import wintypes
        self._ctypes = ctypes
        self.BROWSER = image.lower()
        self._detail_all = detail_all      # the unit test of the probe: every process of the image, as the launcher and the main process are
        self._dns_pid = dns_pid
        ntdll, kernel32 = ctypes.WinDLL("ntdll"), ctypes.WinDLL("kernel32", use_last_error=True)
        self._query = ntdll.NtQuerySystemInformation
        self._query.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]
        self._query.restype = ctypes.c_long
        kernel32.OpenProcess.argtypes, kernel32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], ctypes.c_void_p
        kernel32.OpenThread.argtypes, kernel32.OpenThread.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], ctypes.c_void_p
        kernel32.GetPriorityClass.argtypes, kernel32.GetPriorityClass.restype = [ctypes.c_void_p], wintypes.DWORD
        kernel32.CloseHandle.argtypes, kernel32.CloseHandle.restype = [ctypes.c_void_p], wintypes.BOOL
        kernel32.LocalFree.argtypes, kernel32.LocalFree.restype = [ctypes.c_void_p], ctypes.c_void_p
        self._kernel32 = kernel32
        self._describe = getattr(kernel32, "GetThreadDescription", None)
        if self._describe is not None:
            self._describe.argtypes, self._describe.restype = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], ctypes.c_long
        self._buffer = ctypes.create_string_buffer(1 << 20)
        self._cpu_buffer = ctypes.create_string_buffer(self.CPU_SIZE * 512)
        self._idle_cycles = (ctypes.c_ulonglong * 256)()
        self._idle_length = ctypes.c_ulong(0)
        kernel32.QueryIdleProcessorCycleTime.argtypes, kernel32.QueryIdleProcessorCycleTime.restype = [ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p], wintypes.BOOL
        self._previous_idle_cycles: Optional[List[int]] = None
        self._length = ctypes.c_ulong(0)
        self._previous_cpu: Dict[int, int] = {}      # pid to the 100 ns ticks (kernel + user) of the previous reading
        self._previous_threads: Dict[int, Tuple[int, int]] = {}      # tid to (ticks, context switches)
        self._previous_busy: Optional[List[int]] = None
        self._previous_filetime = 0
        self._previous_cycles: Dict[int, int] = {}      # pid to the cycle count of the previous reading (the CPU times of the system are counted in ticks of 15.6 ms; the cycles are not)
        self._previous_self = time.process_time_ns()
        self._previous_qpc: Optional[int] = None
        self._names: Dict[int, Tuple[int, str]] = {}      # pid to (create time, image name)
        self._thread_names: Dict[int, Tuple[str, float]] = {}      # tid to (name, the monotonic time it was first seen)
        self._reported: Set[Tuple[int, int]] = set()
        self._dns = None
        self._dns_read = 0.0
        self.watched: List[Tuple[int, int]] = []      # (pid, ppid) of every browser process and of Dnscache in the last reading

    def _dnscache(self, found: Dict[int, Any]) -> Optional[int]:
        """The pid of Dnscache: asked of ``dns_pid`` at the start, and again (at most once a second) when it is not among the processes read."""
        if self._dns_pid is None:
            return None
        if (self._dns is None or self._dns not in found) and time.monotonic() - self._dns_read > 1.0:
            self._dns_read = time.monotonic()
            try:
                self._dns = self._dns_pid()
            except Exception:  # noqa: BLE001 - a service that cannot be asked is not there
                self._dns = None
        return self._dns

    def _read_processes(self) -> Any:
        ctypes = self._ctypes
        while True:
            status = self._query(self.PROCESS_INFORMATION, self._buffer, len(self._buffer), ctypes.byref(self._length)) & 0xFFFFFFFF
            if status == 0:
                return self._buffer
            if status != self.STATUS_INFO_LENGTH_MISMATCH:
                raise OSError("NtQuerySystemInformation(SystemProcessInformation) returned 0x%08X" % status)
            self._buffer = ctypes.create_string_buffer(max(self._length.value, len(self._buffer)) + (1 << 16))

    def _busy(self) -> Optional[List[int]]:
        """The ns each CPU was not idle since the previous reading (None for the first)."""
        status = self._query(self.PROCESSOR_PERFORMANCE, self._cpu_buffer, len(self._cpu_buffer), self._ctypes.byref(self._length)) & 0xFFFFFFFF
        if status != 0:
            raise OSError("NtQuerySystemInformation(SystemProcessorPerformanceInformation) returned 0x%08X" % status)
        now = []
        for index in range(self._length.value // self.CPU_SIZE):
            idle, kernel, user = self._CPU.unpack_from(self._cpu_buffer, index * self.CPU_SIZE)
            now.append(kernel + user - idle)
        before, self._previous_busy = self._previous_busy, now
        if before is None or len(before) != len(now):
            return None
        return [(b - a) * 100 for a, b in zip(before, now)]

    def _idle_cycles_delta(self) -> Optional[List[int]]:
        """The cycles each CPU (of the first processor group) spent idle since the previous reading (``QueryIdleProcessorCycleTime``); None for the first."""
        self._idle_length.value = self._ctypes.sizeof(self._idle_cycles)
        if not self._kernel32.QueryIdleProcessorCycleTime(self._ctypes.byref(self._idle_length), self._ctypes.byref(self._idle_cycles)):
            raise OSError("QueryIdleProcessorCycleTime failed: %d" % self._ctypes.get_last_error())
        now = list(self._idle_cycles[:self._idle_length.value // 8])
        before, self._previous_idle_cycles = self._previous_idle_cycles, now
        if before is None or len(before) != len(now):
            return None
        return [b - a for a, b in zip(before, now)]

    def _thread_name(self, tid: int) -> str:
        cached = self._thread_names.get(tid)
        now = time.monotonic()
        if cached is not None and (cached[0] or now - cached[1] > self.NAME_WAIT_S):
            return cached[0]
        name = ""
        if self._describe is not None:
            handle = self._kernel32.OpenThread(0x0800, False, tid)      # THREAD_QUERY_LIMITED_INFORMATION
            if handle:
                try:
                    text = self._ctypes.c_void_p()
                    if self._describe(handle, self._ctypes.byref(text)) >= 0 and text.value:
                        name = self._ctypes.wstring_at(text.value)
                        self._kernel32.LocalFree(text)
                finally:
                    self._kernel32.CloseHandle(handle)
        self._thread_names[tid] = (name, cached[1] if cached else now)
        return name

    def classes(self) -> List[Dict[str, Any]]:
        """The priority class of every process of ``watched`` (the browser's and Dnscache's of the last reading), one ``{"event": "class"}`` row each."""
        rows = []
        for pid, ppid in self.watched:
            value, error = None, None
            handle = self._kernel32.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
            if handle:
                try:
                    value = self._kernel32.GetPriorityClass(handle) or None
                finally:
                    self._kernel32.CloseHandle(handle)
            else:
                error = self._ctypes.get_last_error()
            rows.append({"event": "class", "wall_ns": time.time_ns(), "pid": pid, "ppid": ppid, "class": value, "class_name": self.PRIORITY_CLASSES.get(value or 0), "error": error})
        return rows

    def sample(self, detail: bool = True) -> Dict[str, Any]:
        """One reading and its row: ``launchers`` (the browser processes whose parent is not one), and with ``detail`` the whole row of a tick (``wall_ns``, ``qpc_ns``, ``dt_ns``, ``read_ns``: the time of the system call, ``cpu_busy_ns``, ``idle_cycles`` and ``busy_cycles`` (the cycles of each CPU idle, and of every process but the idle one, since the previous reading), ``self_cpu_ns``, ``procs``, ``top``, ``threads``)."""
        read_began = time.perf_counter_ns()
        buffer = self._read_processes()
        wall, qpc = time.time_ns(), time.perf_counter_ns()
        read_ns = qpc - read_began
        view, base = memoryview(buffer), self._ctypes.addressof(buffer)
        filetime_now = wall // 100 + self.FILETIME_UNIX_EPOCH
        unpack, names, previous = self._PROCESS.unpack_from, self._names, self._previous_cpu
        table: Dict[int, Tuple[Any, ...]] = {}
        previous_cycles = self._previous_cycles
        have_cycles = bool(previous_cycles)
        busy_cycles = 0
        deltas: List[Tuple[int, int]] = []
        browsers: List[int] = []
        offset = 0
        while True:
            following, thread_count, cycles, created, user, kernel, name_length, _max, name_pointer, base_priority, pid, ppid = unpack(view, offset)
            cached = names.get(pid)
            if cached is None or cached[0] != created:
                start = name_pointer - base
                cached = names[pid] = (created, bytes(view[start:start + name_length]).decode("utf-16-le", "replace") if name_length and 0 <= start < len(view) else "")
            total = user + kernel
            before = previous.get(pid)
            delta = total - before if before is not None else (total if created > self._previous_filetime else 0)
            earlier = previous_cycles.get(pid)
            cycle_delta = cycles - earlier if earlier is not None else (cycles if have_cycles else 0)      # a process born since the previous reading has all its cycles as delta
            if pid:
                busy_cycles += cycle_delta
            table[pid] = (ppid, base_priority, thread_count, delta * 100, created, offset, cached[1], total, cycles, cycle_delta)
            if cached[1].lower() == self.BROWSER:
                browsers.append(pid)
            if detail:
                if pid:
                    deltas.append((cycle_delta, pid))
            if not following:
                break
            offset += following
        self._previous_cpu = {pid: entry[7] for pid, entry in table.items()}
        self._previous_cycles = {pid: entry[8] for pid, entry in table.items()}
        if len(names) > 4 * len(table) + 64:
            self._names = {pid: names[pid] for pid in table if pid in names}
        self._previous_filetime = filetime_now
        dns = self._dnscache(table)
        in_browser = set(browsers)
        launchers = [pid for pid in browsers if table[pid][0] not in in_browser]
        self.watched = [(pid, table[pid][0]) for pid in browsers] + ([(dns, table[dns][0])] if dns in table else [])
        row: Dict[str, Any] = {"launchers": [(pid, table[pid][4]) for pid in launchers]}
        if not detail:
            self._previous_self = time.process_time_ns()
            return row
        detailed = [pid for pid in browsers if self._detail_all or (table[table[pid][0]][0] if table[pid][0] in table else None) not in in_browser]
        if dns in table:
            detailed.append(dns)
        watched = [pid for pid, _ppid in self.watched]
        first = [pid for pid in watched if (pid, table[pid][4]) not in self._reported]
        processes = []
        for pid in watched:
            ppid, base_priority, thread_count, delta_ns, created, _o, name, _t, _cy, cycle_delta = table[pid]
            entry: Dict[str, Any] = {"pid": pid, "ppid": ppid, "base_priority": base_priority, "cpu_ns": delta_ns, "cycles": cycle_delta if have_cycles else None, "threads": thread_count}
            if pid in first:
                entry.update(create_wall_ns=(created - self.FILETIME_UNIX_EPOCH) * 100, image=name)
                self._reported.add((pid, created))
            processes.append(entry)
        threads: Dict[str, List[Dict[str, Any]]] = {}
        seen_threads: Dict[int, Tuple[int, int]] = {}
        for pid in detailed:
            _p, _b, thread_count, _d, _c, process_offset, _n, _t, _y, _z = table[pid]
            listed = []
            for index in range(thread_count):
                (kernel_time, user_time, _created, _wait_time, _start, _cpid, tid, priority, base_priority, switches, state, reason) = self._THREAD.unpack_from(view, process_offset + self.PROCESS_SIZE + index * self.THREAD_SIZE)
                ticks = kernel_time + user_time
                seen_threads[tid] = (ticks, switches)
                known = self._previous_threads.get(tid)
                cpu_delta, switch_delta = ((ticks - known[0]) * 100, switches - known[1]) if known is not None else (0, 0)
                name = self._thread_name(tid)
                if state in self.READY_STATES or cpu_delta > 0 or name.startswith(self.ALWAYS_LISTED[0]) or name == self.ALWAYS_LISTED[1]:
                    item = {"tid": tid, "state": state, "wait_reason": reason, "priority": priority, "base_priority": base_priority, "cpu_ns": cpu_delta, "context_switches": switch_delta, "name": name}
                    if known is None:
                        item["new"] = True
                    listed.append(item)
            threads[str(pid)] = listed
        self._previous_threads = seen_threads
        top = [[pid, table[pid][6], table[pid][3], table[pid][1], table[pid][9] if have_cycles else None] for _cycles, pid in heapq.nlargest(self.TOP, deltas)]      # by cycles; ``cpu_ns`` is the ticks of the system
        busy, idle_cycles = self._busy(), self._idle_cycles_delta()
        interval = None if self._previous_qpc is None else qpc - self._previous_qpc
        self._previous_qpc = qpc
        own = time.process_time_ns()
        row.update({"event": "tick", "wall_ns": wall, "qpc_ns": qpc, "dt_ns": interval, "read_ns": read_ns, "cpu_busy_ns": busy, "idle_cycles": idle_cycles, "busy_cycles": busy_cycles if have_cycles else None, "self_cpu_ns": own - self._previous_self if self._previous_self is not None else None,
                    "procs": processes, "top": top, "threads": threads, "first_seen": first})
        self._previous_self = own
        return row


class _ThreadProbe:
    """Diagnostic run, Windows only: the thread of the probe that watches the machine while a browser starts, to say what the CPUs and the threads of the browser and of Dnscache did (see ``_ThreadSampler`` for the reading and the row).
    At rest it reads the processes every 100 ms and waits for a ``firefox.exe`` that is new and whose parent is not one (a launcher). Then, for 8 s (more when another one comes), it reads every 5 ms and writes one JSON row for each reading
    to ``threads-<part>-<namespace>-<pid>.jsonl.gz`` in the folder of the report of the part (``DUALSTACK_REPORT_DIR``, which the workflows upload), the priority class of the browser's processes and of Dnscache every 100 ms as
    ``{"event": "class"}`` rows. A failure writes ``{"event": "failed"}`` and ends the probe; the services go on."""

    REST_S = 0.1
    TICK_S = 0.005
    WINDOW_S = 8.0
    CLASS_EVERY_NS = 100_000_000
    FLUSH_EVERY_NS = 1_000_000_000

    def __init__(self, path: Path, sampler: Optional[_ThreadSampler] = None) -> None:
        self.path = path
        self._sampler = sampler
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="dsrv-thread-probe", daemon=True)
        self.costs_ns: List[int] = []      # the time of each reading with its row written, of the last window (what the probe costs)

    @staticmethod
    def file_name(namespace: str, environ: Optional[Dict[str, str]] = None, pid: Optional[int] = None) -> str:
        source = os.environ if environ is None else environ
        part = "".join(c if c.isalnum() else "-" for c in source.get("DUALSTACK_PART", "") or "0")
        space = "".join(c if c.isalnum() else "-" for c in namespace or "services")
        return "threads-part%s-%s-%d.jsonl.gz" % (part, space, os.getpid() if pid is None else pid)

    @staticmethod
    def folder(fallback: Path, environ: Optional[Dict[str, str]] = None) -> Path:
        given = (os.environ if environ is None else environ).get("DUALSTACK_REPORT_DIR")
        return Path(given) if given else fallback

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(10)

    def _loop(self) -> None:
        sink = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            sink = gzip.open(self.path, "wb", compresslevel=1)
            if self._sampler is None:
                try:
                    import psutil
                    dns = lambda: psutil.win_service_get("dnscache").pid() or None  # noqa: E731
                except Exception:  # noqa: BLE001
                    dns = None
                self._sampler = _ThreadSampler(dns_pid=dns)
            self._windows(sink, self._sampler)
        except BaseException as failure:  # noqa: BLE001 - the probe never ends the services; what failed is its last row
            try:
                if sink is not None:
                    self._write(sink, {"event": "failed", "wall_ns": time.time_ns(), "error": "%s: %s" % (type(failure).__name__, failure), "trace": traceback.format_exc()[-1500:]})
            except Exception:  # noqa: BLE001
                pass
        finally:
            if sink is not None:
                try:
                    sink.close()
                except Exception:  # noqa: BLE001
                    pass

    @staticmethod
    def _write(sink: Any, row: Dict[str, Any]) -> None:
        sink.write((json.dumps(row, separators=(",", ":"), default=list) + "\n").encode("utf-8"))

    def _windows(self, sink: Any, sampler: _ThreadSampler) -> None:
        seen: Set[Tuple[int, int]] = set()
        deadline: Optional[int] = None
        window_ticks = 0
        next_class = last_flush = 0
        while not self._stop.is_set():
            if deadline is None:
                if self._stop.wait(self.REST_S):
                    return
                row = sampler.sample(detail=False)
                fresh = [launcher for launcher in row["launchers"] if tuple(launcher) not in seen]
                seen.update(tuple(launcher) for launcher in row["launchers"])
                if not fresh:
                    continue
                now = time.perf_counter_ns()
                deadline, next_class, last_flush, window_ticks, self.costs_ns = now + int(self.WINDOW_S * 1e9), 0, now, 0, []
                self._write(sink, {"event": "window", "wall_ns": time.time_ns(), "launchers": fresh})
                continue
            time.sleep(self.TICK_S)
            began = time.perf_counter_ns()
            row = sampler.sample(detail=True)
            fresh = [launcher for launcher in row["launchers"] if tuple(launcher) not in seen]
            if fresh:
                seen.update(tuple(launcher) for launcher in fresh)
                deadline = max(deadline, began + int(self.WINDOW_S * 1e9))
                row["new_launchers"] = fresh
            row["probe_cost_ns"] = self.costs_ns[-1] if self.costs_ns else None      # of the reading before this one
            self._write(sink, row)
            if began >= next_class or row.get("first_seen"):
                next_class = began + self.CLASS_EVERY_NS
                for item in sampler.classes():
                    self._write(sink, item)
            window_ticks += 1
            ended = time.perf_counter_ns()
            self.costs_ns.append(ended - began)
            if ended - last_flush >= self.FLUSH_EVERY_NS:
                sink.flush()      # what is written survives a job that is cancelled
                last_flush = ended
            if ended >= deadline:
                self._write(sink, {"event": "window_end", "wall_ns": time.time_ns(), "ticks": window_ticks, "mean_cost_ns": sum(self.costs_ns) // max(1, len(self.costs_ns)), "max_cost_ns": max(self.costs_ns)})
                sink.flush()
                deadline = None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the command line

def main(argv: Optional[Sequence[str]] = None) -> int:
    global _TIMING
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--out", type=Path, required=True, help="the folder of the services: the CA bundle, the leaves, the record")
    serve.add_argument("--ports-file", type=Path, required=True, help="write {\"site\": N, ...} here before READY")
    serve.add_argument("--namespace", default="", help="the namespace these services run in, written in every record")
    serve.add_argument("--plan", choices=("lab", "loopback"), default="lab", help="lab: the addresses of the lab; loopback: 127.0.0.1 and ::1 (the unit tests)")
    serve.add_argument("--declared-exits", nargs="+", metavar="ADDRESS", help="answer the echoes and the STUN with these exits (one address for each family of the home the lab stands for, IPv4 first) by the family "
                       "the client arrived by, instead of the source address (Windows, where every address of the lab is local); the lab plan serves only these families")
    serve.add_argument("--latency", type=Path, help="the file of the network's latency (``_dualstack_latency.write_profile``): the answers of the DoH it names are held; without it nothing is held")
    zone = sub.add_parser("zone", help="write the complete zone as JSON")
    zone.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "zone":
        try:
            write_zone(args.out)
        except UnknownCoreHost as failure:
            print("the zone was not written: %s" % failure, file=sys.stderr, flush=True)
            return 2
        return 0
    try:
        exits = parse_declared_exits(*args.declared_exits) if args.declared_exits else None
    except ValueError as failure:
        parser.error(str(failure))
    families = tuple(exits) if exits else lab.ALL_FAMILIES
    stopped = threading.Event()

    def on_signal(_number: int, _frame: Any) -> None:
        stopped.set()

    for name in ("SIGTERM", "SIGINT", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), on_signal)
    try:
        services = Services(default_plan(families=families) if args.plan == "lab" else loopback_plan(), args.out, args.namespace, declared_exits=exits, latency=Profile(args.latency))
        ports = services.start()
    except UnknownCoreHost as failure:
        print("the services did not start: %s" % failure, file=sys.stderr, flush=True)
        return 2
    probe: Optional[_Probe] = None
    if mozlog.diagnostic():
        _TIMING = services._record
        probe = _Probe(services._record)
        probe.start()
    thread_probe: Optional[_ThreadProbe] = None
    if mozlog.diagnostic() and sys.platform == "win32":
        thread_probe = _ThreadProbe(_ThreadProbe.folder(args.out) / _ThreadProbe.file_name(args.namespace))
        thread_probe.start()
    args.ports_file.parent.mkdir(parents=True, exist_ok=True)
    args.ports_file.write_text(json.dumps(ports, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(ports, sort_keys=True), flush=True)
    lab.say_ready()
    while not stopped.wait(1.0):      # a wait on the event, brought back to the interpreter once a second so that Windows delivers CTRL_BREAK to the handler
        pass
    if thread_probe is not None:
        thread_probe.stop()      # closes its file, whatever the part did
    if probe is not None:
        probe.stop()
        _TIMING = None
    survivors = services.stop()
    if survivors:
        print("threads still alive after the close: %s" % ", ".join(survivors), file=sys.stderr, flush=True)
    return 1 if survivors else 0


if __name__ == "__main__":
    raise SystemExit(main())
