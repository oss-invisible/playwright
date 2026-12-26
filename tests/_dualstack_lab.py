"""The dual-stack network lab of the wrapper's network tests: the plan of its addresses, and the building and tearing down of the network (Linux and Windows).

One plan, here. The DNS server (``_dualstack_dns.py``), the echo server (``_dualstack_echo.py``) and the probe (``scripts/dualstack_probe.py``) read the addresses, the names, the
ports and the clients from this module and keep no copy. No address is written out as text in this repository: the plan builds its addresses from numbers (``v4``, ``v6``), as
``scripts/ci_lab_geoip.py`` does. The sites, the DNS and the services are in the documentation ranges; the exits of the homes are public (the core accepts only public exits, and our engine refuses the documentation
IPv6 range as a prefix): IPv4 networks of ``scripts/ci_lab_geoip.py`` NETWORKS, IPv6 prefixes in 3000::/5 (its NETWORKS6), read from that script.

WHAT THE LAB IS. A browser reads three facts about the network before it asks for an IPv6 address (netwerk/dns/GetAddrInfo.cpp: ``SkipIPv6DNSLookup`` asks
``nsINetworkLinkService::HasNonLocalIPv6Address``):

* Linux (netwerk/system/netlink/NetlinkService.cpp, ``CalculateIDForFamily``): a default route of the family whose gateway has its MAC in the neighbour table. An address on
  ``lo`` is not enough. So every client has a veth to the server namespace, a default route per family it has, and a PERMANENT neighbour entry for each gateway (the browser sees
  the route at start-up, whatever the neighbour discovery has done by then).
* Windows (netwerk/system/win32/nsNotifyAddrListener.cpp): an adapter that is up, is not the software loopback, and has an IPv6 address that is neither link-local nor loopback. An
  address added to the runner's own adapter took the runner off the network (wrapper ci/required-suites.json, runs 43314251547 and 43334169682), and the software loopback takes no
  address, so the lab is one Microsoft KM-TEST Loopback adapter made through SetupAPI (the calls of ``devcon install``, from C# compiled by ``Add-Type``: the runner image has no devcon).

THE NAMESPACES (Linux), the topology of ``LinuxLab``. Every name below is written with the default prefix ``ds``; the prefix is the one of ``ns_prefix()`` (the variable ``DUALSTACK_NS_PREFIX``,
one to four of [a-z0-9], ``ds`` when it is not set), so that two labs with two prefixes live side by side on one machine: every name that lives in the namespace space of the machine (the namespaces,
the veth ends before they are moved, ``/etc/netns/<ns>``) carries the prefix, and nothing of a lab is added to the root namespace (the addresses, routes, neighbours and rules are all inside its own
namespaces). ``ds-srv`` holds the sites, the DNS and the services on a dummy interface and forwards nothing. A home is a router and its client:
``ds-rt4``/``ds-cli4`` (IPv4 only, NAT44), ``ds-rt46``/``ds-cli46`` (dual stack: NAT44 and IPv6 routed without NAT) and ``ds-rt46u``/``ds-cli46u`` (as the last, and the router drops every
forwarded UDP datagram except those to port 53 of the lab's DNS); ``ds-cli6`` (IPv6 only) is linked to the server without a router. ``ds-px`` is the namespace of the proxies (public WAN, forwarding
off) and ``ds-clipx`` the browser behind a proxy: its default routes lead to ``ds-px``, which forwards nothing, and its resolver is a trap (``_dualstack_trap.py``). ``/etc/netns/<ns>/resolv.conf``
and ``nsswitch.conf`` (``hosts: files dns``) are read by ``ip netns exec``, so the resolver of the host never answers in place of the lab.

Everything here that starts a process closes it with its whole tree (``kill_tree``).
"""
from __future__ import annotations

import importlib.util
import ipaddress
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from _ports import process_name, who_holds
from _waits import wait_until

HERE = Path(__file__).resolve().parent
DNS_SCRIPT = HERE / "_dualstack_dns.py"
ECHO_SCRIPT = HERE / "_dualstack_echo.py"
TRAP_SCRIPT = HERE / "_dualstack_trap.py"

#: What a server prints, alone on a line, once its sockets are bound and it is listening: the probe waits for this line, never for a time. A server prints it only through ``say_ready`` (which first raises the
#: priority of the process), never with its own ``print``.
READY_LINE = "READY"
#: The line a server of DNS (the zone server and the trap) reads on its standard input to write every record it owes to its log, and the line it prints, alone, when that is done. A reader of the log asks first
#: (``ServerProcess.flush``) so that every query a client was answered is in the file; it waits for the line, never for a time.
FLUSH_COMMAND = "flush"
FLUSHED_LINE = "FLUSHED"
#: The line the process of the fake proxies reads on its standard input to put every proxy of the process back to what a new one has (``Proxy.begin_run``), and the line it prints, alone, once it has done it for all of them.
#: The lab asks (``ServerProcess.reset``) before each run, so that the doubles of the classes of the catalogue that keep a state (a first CONNECT that waits, an exit that changes) give every run the stimulus a new
#: process gives: it waits for the line, never for a time.
RESET_COMMAND = "reset"
RESET_LINE = "RESET"
#: The line the process of the fake proxies reads on its standard input to make every proxy write a record ``{"command": "MARK", "seq": <the count of the requests that had arrived>}`` (``Proxy.mark``), and the line it prints,
#: alone, after the last of them (``ServerProcess.mark``). A run that wants its own requests told from the ones before it asks for a mark at the moment its browser has been launched, before its first page.
MARK_COMMAND = "mark"
MARK_LINE = "MARK"
#: The channel between the executor of a cell (the child process of ``execute``) and its parent, for a run of ours that has a road of its own: the executor cannot write on the standard input of the proxies, so on
#: its standard output it writes ``MARK_REQUEST`` alone on a line and waits for a line on its standard input; the parent asks every process of proxies for a mark and answers ``MARK_ANSWER`` (done) or ``MARK_FAILED``
#: (a process of proxies did not answer: the run is a lab error). Only a case with ``mark_channel`` true has the channel (``execute`` writes it); a run without it asks nothing and waits for nothing.
MARK_REQUEST = "MARK_REQUEST"
MARK_ANSWER = "MARK_DONE"
MARK_FAILED = "MARK_FAILED"
#: How long ``ServerProcess.flush``, ``reset`` and ``stop`` wait for their answer line: a bound for a server that is stuck, never the pace of a server that works.
FLUSH_DEADLINE = 60.0
#: How many characters of the end of a failed server's stderr go into the message of the error.
STDERR_TAIL = 1500


# ---------------------------------------------------------------------------------------------------------------------------------------------- addresses

def v4(a: int, b: int, c: int, d: int) -> str:
    """A dotted address from its four numbers."""
    return ".".join(str(n) for n in (a, b, c, d))


def v6(*groups: int) -> str:
    """The compressed text of an IPv6 address from its eight 16-bit groups."""
    if len(groups) != 8:
        raise ValueError("an IPv6 address has eight groups, got %d" % len(groups))
    value = 0
    for group in groups:
        value = (value << 16) | group
    return str(ipaddress.IPv6Address(value))


#: The wildcard of an IPv6 listening socket (dual stack with IPV6_V6ONLY off), by number like every other address.
ANY6 = str(ipaddress.IPv6Address(0))

# ---------------------------------------------------------------------------------------------------------------------------------------------- the plan

#: The prefix of the names a lab owns in the namespace space of the machine: the variable that sets it, the default, and what it may be (it ends up in an interface name, at most 15 characters, see ``temp_link_names``).
PREFIX_VARIABLE = "DUALSTACK_NS_PREFIX"
DEFAULT_NS_PREFIX = "ds"
PREFIX_PATTERN = re.compile(r"[a-z0-9]{1,4}")
#: The label of the server namespace (the routers and the clients are named by their own labels).
SERVER_LABEL = "srv"
#: The longest name of a network interface the kernel takes.
IFACE_NAME_MAX = 15

#: The sites (what the names of the zone and the literals point to) and the DNS, both on the dummy interface of the server namespace.
SITE4 = v4(198, 51, 100, 65)
SITE6 = v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x65)
DNS4 = v4(198, 51, 100, 53)
DNS6 = v6(0x2001, 0xDB8, 0x651, 0, 0, 0, 0, 0x53)
#: The families of the lab that every home of Linux holds, and the dual-stack home of Windows: the lab of any other home on Windows holds the families of that home (``WindowsLab.families``).
ALL_FAMILIES: Tuple[int, ...] = (4, 6)
#: The address the DNS server listens on, for each family of the lab.
DNS_OF_FAMILY: Dict[int, str] = {4: DNS4, 6: DNS6}
DNS_PORT = 53
#: The echo server binds port 0 and publishes the port it got (``--ports-file``, read by ``read_echo_port``): no port of the lab is fixed but the DNS port, which a resolver
#: configuration cannot name.

#: The zone the lab answers for: name -> {record type: [addresses]}. Any other name is NXDOMAIN; any other type of these names is NODATA.
NAMES = {"dual": "dual.test", "v6only": "v6only.test", "v4only": "v4only.test"}
ZONE_RECORDS: Dict[str, Dict[str, List[str]]] = {
    NAMES["dual"]: {"A": [SITE4], "AAAA": [SITE6]},
    NAMES["v6only"]: {"AAAA": [SITE6]},
    NAMES["v4only"]: {"A": [SITE4]},
}
#: The suffix the Windows name-resolution policy rule covers.
ZONE_SUFFIX = ".test"


class LabError(RuntimeError):
    """The lab could not be built, or a step of it failed: the probe could not measure."""


def checked_prefix(value: str) -> str:
    """``value`` when it is a prefix of the lab (one to four of [a-z0-9]), ``LabError`` otherwise."""
    if PREFIX_PATTERN.fullmatch(value) is None:
        raise LabError("%s is %r: a prefix is one to four characters of [a-z0-9]" % (PREFIX_VARIABLE, value))
    return value


def ns_prefix() -> str:
    """The prefix of this lab: ``DUALSTACK_NS_PREFIX`` (checked), ``ds`` when it is not set."""
    value = os.environ.get(PREFIX_VARIABLE)
    return DEFAULT_NS_PREFIX if value is None else checked_prefix(value)


def namespace_name(label: str, prefix: Optional[str] = None) -> str:
    """The namespace of ``label`` under ``prefix`` (this lab's when None): ``<prefix>-<label>``. The prefix has no dash, so two prefixes never make the same name."""
    return "%s-%s" % (ns_prefix() if prefix is None else checked_prefix(prefix), label)


def server_ns(prefix: Optional[str] = None) -> str:
    return namespace_name(SERVER_LABEL, prefix)


def temp_link_names(count: int, prefix: Optional[str] = None) -> Tuple[str, str]:
    """The names the two ends of the ``count``-th veth pair have in the root namespace, between their creation and their move into the namespaces: ``<prefix>-ta<count>`` and ``<prefix>-tb<count>``.
    They are the one thing of a lab that is in the root namespace, so they carry the prefix like everything else that is named there."""
    base = ns_prefix() if prefix is None else checked_prefix(prefix)
    names = ("%s-ta%d" % (base, count), "%s-tb%d" % (base, count))
    if any(len(n) > IFACE_NAME_MAX for n in names):
        raise LabError("the veth end %s is longer than %d characters, the longest name the kernel takes" % (max(names, key=len), IFACE_NAME_MAX))
    return names


@dataclass(frozen=True)
class Leg:
    """One family of one client: its own address, its gateway and the prefix length. For a client the gateway is the address of its router on the LAN (or of the server, when it has no
    router); for the WAN leg of a router ``client`` is the router's own address and ``gateway`` the server's end of the link."""
    client: str
    gateway: str
    prefix: int


@lru_cache(maxsize=None)
def _geoip_tables() -> Tuple[Dict[str, Tuple[Any, ...]], Dict[str, Tuple[Any, ...]]]:
    """``(NETWORKS, NETWORKS6)`` of scripts/ci_lab_geoip.py: the one table of the lab's public networks (the core accepts only public exits, and the GeoIP database of every leg is made from
    it), read from the script itself so that no network is written twice."""
    spec = importlib.util.spec_from_file_location("ci_lab_geoip_of_the_lab", HERE.parent / "scripts" / "ci_lab_geoip.py")
    if spec is None or spec.loader is None:
        raise LabError("scripts/ci_lab_geoip.py cannot be loaded from %s" % HERE.parent)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.NETWORKS, module.NETWORKS6


def _network_of(country: str, version: int) -> Any:
    table = _geoip_tables()[0 if version == 4 else 1]
    found = [ipaddress.ip_network(cidr) for cidr, row in table.items() if row[0] == country]
    if len(found) != 1:
        raise LabError("the GeoIP table of scripts/ci_lab_geoip.py has %d IPv%d networks for %s, the plan needs exactly one" % (len(found), version, country))
    return found[0]


def wan4(country: str) -> Leg:
    """The IPv4 WAN link of a router whose exit is the network of ``country``: the router is the .5 of the /24 (as the tests of the GeoIP database look it up), the server the .1."""
    base = int(_network_of(country, 4).network_address)
    return Leg(str(ipaddress.IPv4Address(base + 5)), str(ipaddress.IPv4Address(base + 1)), 24)


def exit_hosts(country: str, count: int) -> Tuple[str, ...]:
    """The ``count`` hosts of the /24 of ``country`` that follow the router of ``wan4`` (.6, .7, ...): the extra source addresses of a namespace of proxies whose exit changes (``Router.exits4``)."""
    base = int(_network_of(country, 4).network_address)
    if not 0 < count <= 200:
        raise LabError("the plan has room for 1 to 200 extra exits in the /24 of %s, not %d" % (country, count))
    return tuple(str(ipaddress.IPv4Address(base + 6 + index)) for index in range(count))


def subnet6(country: str, index: int) -> Leg:
    """The ``index``-th /64 of the /48 of ``country`` (3000::/5, scripts/ci_lab_geoip.py NETWORKS6): the host is ::2, its gateway ::1."""
    base = int(_network_of(country, 6).network_address) + (index << 64)
    return Leg(str(ipaddress.IPv6Address(base + 2)), str(ipaddress.IPv6Address(base + 1)), 64)


def lan6(country: str) -> Leg:
    """The first /64 of the /48 of ``country``: the client is ::2, its gateway ::1."""
    return subnet6(country, 0)


def link6(country: str) -> Leg:
    """The second /64 of the /48 of ``country``: the IPv6 WAN link of a router (the router ::2, the server ::1). The LAN prefix is routed through it, without NAT."""
    return subnet6(country, 1)


@dataclass(frozen=True)
class Router:
    """A router namespace of a home (or a namespace of proxies, which forwards nothing). ``wan4`` and ``wan6`` are its links to the server namespace (None: none of that family).
    ``behind`` names the router of a home it hangs from, through an uplink on that home's extended LAN (``up4``, ``up6``: ``client`` is its own address on it, ``gateway`` the home router's):
    the home router routes to it without translation, and it has routes back to the home's clients."""
    label: str
    wan4: Optional[Leg]
    wan6: Optional[Leg]
    forwards: bool = True
    nat44: bool = False
    drops_udp: bool = False
    behind: Optional[str] = None
    up4: Optional[Leg] = None
    up6: Optional[Leg] = None
    #: Source addresses besides ``wan4`` that the namespace holds on its WAN link, in the same /24 (``exit_hosts``): the exits a double of a class of proxies leaves from when its exit changes
    #: (``_proxy_class_exit_rotates``). The server reaches them through the same link. Empty for every router that has one exit.
    exits4: Tuple[str, ...] = ()

    @property
    def ns(self) -> str:
        return namespace_name(self.label)


@dataclass(frozen=True)
class Client:
    """A client namespace: its LAN legs (``v4``, ``v6``), the router it sits behind (None: linked to the server directly), whether it has a direct road out (``direct``: False for the
    browser that is meant to reach the world only through a proxy), and the resolver its resolv.conf names (None: the lab's DNS of each family it has)."""
    label: str
    v4: Optional[Leg]
    v6: Optional[Leg]
    router: Optional[str] = None
    direct: bool = True
    resolver: Optional[Tuple[str, ...]] = None

    @property
    def ns(self) -> str:
        return namespace_name(self.label)

    @property
    def families(self) -> Tuple[int, ...]:
        """The families of its LAN legs."""
        return tuple(f for f, leg in ((4, self.v4), (6, self.v6)) if leg is not None)

    @property
    def reach(self) -> Tuple[int, ...]:
        """The families over which it reaches the sites: its own, or none when it has no direct road."""
        return self.families if self.direct else ()

    @property
    def nameservers(self) -> Tuple[str, ...]:
        """What the namespace's resolv.conf names: the resolver of the plan, or the lab's DNS of each family the client has (IPv4 first)."""
        if self.resolver is not None:
            return self.resolver
        return tuple(a for a, leg in ((DNS4, self.v4), (DNS6, self.v6)) if leg is not None)

    def exit_address(self, family: int) -> Optional[str]:
        """The source address a server sees of this client over ``family`` (None: it has none): its own IPv6 address, and its IPv4 address, which is the router's WAN address when the
        router translates it."""
        leg = self.v4 if family == 4 else self.v6
        if leg is None:
            return None
        home = router(self.router) if self.router else None
        if family == 4 and home is not None and home.nat44 and home.wan4 is not None:
            return home.wan4.client
        return leg.client

    @property
    def seen(self) -> Tuple[str, ...]:
        """The source addresses a server sees of this client: its IPv4 exit and its IPv6 one."""
        return tuple(a for a in (self.exit_address(4), self.exit_address(6)) if a is not None)


#: The extra exits of the namespace of the proxies: six, the most a class of the catalogue needs (classes/exit-changes-every-connection-without-session.json, response.without_session.distinct_exits_per_6_requests).
PROXY_EXITS4 = exit_hosts("BR", 6)

#: THE table of the routers: each one's links to the server. Exits are public: the IPv4 network is the one of ``scripts/ci_lab_geoip.py`` NETWORKS for the country named, the IPv6 prefix
#: one of its NETWORKS6 (3000::/5, see there). A home's IPv4 and IPv6 exits are in different countries on purpose.
ROUTERS: Tuple[Router, ...] = (
    Router("rt4", wan4("JP"), None, nat44=True),
    Router("rt46", wan4("DE"), link6("PT"), nat44=True),
    Router("rt46u", wan4("IN"), link6("ES"), nat44=True, drops_udp=True),
    Router("px", wan4("BR"), lan6("KR"), forwards=False, exits4=PROXY_EXITS4),
    # The proxies of context A: reachable from the dual-stack home over its extended LAN (private IPv4, a second /64 of the home's prefix, no translation) and leaving by an exit of their own.
    Router("pxa", wan4("AU"), lan6("AU"), forwards=False, behind="rt46", up4=Leg(v4(192, 168, 146, 2), v4(192, 168, 146, 1), 24), up6=subnet6("PT", 2)),
)

#: The LAN of the proxies (the namespace of the proxies is the gateway of ``clipx``): where the proxies listen and where the DNS trap listens.
PROXY_LAN4 = v4(192, 168, 200, 1)
PROXY_LAN6 = v6(0x3000, 0x651, 0xC, 0, 0, 0, 0, 1)
#: The IPv4 addresses of the host name of a SOCKS5 gateway that has several (``_dualstack_services.GATEWAY_HOST``): all reach the same proxy at the same port (``ProxyConfig.also_listen``). TEN, the most any SOCKS5 entry of the
#: catalogue has (classes/gateway-name-has-several-addresses.json, ``ingress.name_addresses.p5-socks5-a``: 10; ``tests/_proxy_class_several_addresses.ADDRESSES`` is the same number and a test compares them). Documentation
#: addresses (RFC 5737) of the lab's own range, at host numbers no service of the lab uses (``_dualstack_services``: .53 .65 .77 .81-.84 .131 .132). The same on both systems: Linux holds them on the LAN device of the proxies'
#: namespace (``LinuxLab._gateway``), Windows on its adapter (``windows_addresses``), and the zone gives the name exactly these.
GATEWAY_ADDRESSES: Tuple[str, ...] = tuple(v4(198, 51, 100, 91 + index) for index in range(10))

#: THE table of the clients (the one place their addresses are written). Homes: ``cli4`` (IPv4 only, NAT44), ``cli46`` (dual stack: NAT44 and IPv6 routed without NAT), ``cli46u`` (as cli46,
#: and the router drops every forwarded UDP datagram except those to port 53 of the lab's DNS), ``cli6`` (IPv6 only, linked to the server without a router), ``clipx`` (the browser behind a
#: proxy: its default routes lead to the proxies' namespace, which forwards nothing, and its resolver is a trap that records every query and refuses it).
CLIENTS: Tuple[Client, ...] = (
    Client("cli4", Leg(v4(192, 168, 4, 2), v4(192, 168, 4, 1), 24), None, router="rt4"),
    Client("cli6", None, lan6("CA")),
    Client("cli46", Leg(v4(192, 168, 46, 2), v4(192, 168, 46, 1), 24), lan6("PT"), router="rt46"),
    Client("cli46u", Leg(v4(192, 168, 47, 2), v4(192, 168, 47, 1), 24), lan6("ES"), router="rt46u"),
    Client("clipx", Leg(v4(192, 168, 200, 2), PROXY_LAN4, 24), Leg(v6(0x3000, 0x651, 0xC, 0, 0, 0, 0, 2), PROXY_LAN6, 64), router="px", direct=False,
           resolver=(PROXY_LAN4, PROXY_LAN6)),
)
DUAL_STACK = "cli46"
LABEL_ON_WINDOWS = "windows"
#: The client whose resolver is the trap.
PROXY_CLIENT = "clipx"
#: The namespace of the proxies of context A, and the home it is reachable from.
CONTEXT_PROXY = "pxa"

#: What the names of a lab look like under any prefix, for the teardown that is asked for everything: ``<prefix>-<label of the plan>`` and a veth end of the root namespace.
LAB_NAME_AFTER_PREFIX = "-(?:%s)" % "|".join(re.escape(l) for l in (SERVER_LABEL,) + tuple(r.label for r in ROUTERS) + tuple(c.label for c in CLIENTS))
TEMP_LINK_AFTER_PREFIX = "-t[ab][0-9]+"


def resolver_plan() -> Dict[str, Tuple[str, ...]]:
    """The namespaces that have a ``/etc/netns/<ns>/resolv.conf`` of their own and the nameservers each one names, in order: each client (its resolver: the lab's DNS of each family it has, or the trap for the browser behind a
    proxy), and each router that forwards nothing (the proxies' namespaces: the lab's DNS). ``LinuxLab.build`` writes the files from this and ``_dualstack_structure`` reads them back against it."""
    plan: Dict[str, Tuple[str, ...]] = {c.ns: c.nameservers for c in CLIENTS}
    plan.update({r.ns: (DNS4, DNS6) for r in ROUTERS if not r.forwards})
    return plan


def client(label: str) -> Client:
    for c in CLIENTS:
        if c.label == label:
            return c
    raise KeyError("no client %r in the plan (%s)" % (label, ", ".join(c.label for c in CLIENTS)))


def context_proxy_host(family: int = 4) -> str:
    """The address the proxies of context A listen on, as the home reaches it: ``pxa``'s address on the home's extended LAN (private IPv4, or the second /64 of the home's IPv6 prefix)."""
    leg = router(CONTEXT_PROXY).up4 if family == 4 else router(CONTEXT_PROXY).up6
    if leg is None:
        raise KeyError("the proxies of context A have no IPv%d address on the extended LAN" % family)
    return leg.client


def context_proxy_exits() -> Tuple[str, ...]:
    """The addresses a site sees of a connection the proxies of context A open (their own public exits, IPv4 then IPv6). A connection that reaches the sites from the exit of the home
    (``client(DUAL_STACK).seen``) while the context is in use did not go through them: it is a leak."""
    wan = router(CONTEXT_PROXY)
    return tuple(leg.client for leg in (wan.wan4, wan.wan6) if leg is not None)


def router(label: Optional[str]) -> Router:
    for r in ROUTERS:
        if r.label == label:
            return r
    raise KeyError("no router %r in the plan (%s)" % (label, ", ".join(r.label for r in ROUTERS)))


def client_of_source(address: str) -> str:
    """The label of the client a server sees at ``address`` (a source address; ``Client.seen``: the router's WAN address for a home with NAT44), ``unknown`` for any other. A zone id and an
    IPv4-mapped form are read through."""
    text = address.split("%", 1)[0]
    try:
        parsed = ipaddress.ip_address(text)
    except ValueError:
        return "unknown"
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        parsed = parsed.ipv4_mapped
    for c in CLIENTS:
        if any(ipaddress.ip_address(seen) == parsed for seen in c.seen):
            return c.label
    return "unknown"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cases

#: The five destinations of a case, in the order they are visited: the three names of the zone, the IPv6 literal of the site and the IPv4 literal of the site.
DESTINATIONS = ("dual", "v6only", "v4only", "lit6", "lit4")


#: The destination of the name the zone does not have: the DNS of the lab answers NXDOMAIN for it (``ZONE_RECORDS`` has no record of it), as it does for every name outside the zone. It is NOT one of ``DESTINATIONS`` (no case of the matrix visits it unless it asks for it:
#: the cell of the SOCKS5 proxy that answers 0x04, ``_proxy_class_socks5_unreachable``).
NXDOMAIN_KEY = "nxdomain"
NXDOMAIN_NAME = "nx.test"


def destination_host(key: str) -> str:
    if key in NAMES:
        return NAMES[key]
    if key == NXDOMAIN_KEY:
        return NXDOMAIN_NAME
    if key == "lit6":
        return "[%s]" % SITE6
    if key == "lit4":
        return SITE4
    raise KeyError(key)


def destination_url(key: str, port: int) -> str:
    return "http://%s:%d/family" % (destination_host(key), port)


ERROR = "error"


def expected(families: Sequence[int], key: str) -> str:
    """What a retail Firefox that reaches the sites over ``families`` reads for ``key``: the family the echo saw (``4`` or ``6``, a dual-stack name prefers IPv6), or ``error`` (a page of
    errors: no address of a family it has, or no route)."""
    has4, has6 = 4 in families, 6 in families
    if key == "dual":
        return "6" if has6 else "4" if has4 else ERROR
    if key == "v6only" or key == "lit6":
        return "6" if has6 else ERROR
    if key == "v4only" or key == "lit4":
        return "4" if has4 else ERROR
    raise KeyError(key)


# ---------------------------------------------------------------------------------------------------------------------------------------------- processes

def run(argv: Sequence[str], check: bool = True, timeout: float = 120.0) -> "subprocess.CompletedProcess[str]":
    """A command, its output captured. ``check``: a failure raises ``LabError`` with the command and what it said."""
    try:
        done = subprocess.run(list(argv), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as failure:
        raise LabError("cannot run %s: %s" % (" ".join(argv), failure)) from failure
    if check and done.returncode != 0:
        raise LabError("%s exited %d: %s %s" % (" ".join(argv), done.returncode, done.stdout.strip(), done.stderr.strip()))
    return done


def kill_tree(pid: int) -> None:
    """The process and everything below it, killed; nothing if it is gone already, and a process that ends while the tree is being collected is not an error: a server of the lab that exits at
    once (the case this is called for) is exactly the one that may be gone before ``children`` reads it, and the error to report is its own, not that of the race."""
    import psutil

    try:
        root = psutil.Process(pid)
        victims = root.children(recursive=True) + [root]
    except psutil.Error:
        return
    for victim in victims:
        try:
            victim.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(victims, timeout=30)


class LineReader:
    """The lines a child process prints, read by ONE thread for as long as the process lives, so that every wait for a line (``READY``, then ``FLUSHED``, again and again) takes its line from the same queue: a thread
    per wait would leave the earlier ones reading the pipe, and the line a later wait is for could be taken by a thread nobody asks."""

    def __init__(self, process: "subprocess.Popen[str]") -> None:
        self._lines: "queue.Queue[Optional[str]]" = queue.Queue()
        self._ended = False
        threading.Thread(target=self._pump, args=(process,), daemon=True).start()

    def _pump(self, process: "subprocess.Popen[str]") -> None:
        assert process.stdout is not None
        for line in process.stdout:
            self._lines.put(line.strip())
        self._lines.put(None)

    def wait(self, wanted: str, seconds: float) -> bool:
        """True once ``wanted`` is on a line alone; False when the process's output ends or ``seconds`` pass first."""
        end = time.monotonic() + seconds
        while not self._ended:
            try:
                line = self._lines.get(timeout=max(0.0, end - time.monotonic()))
            except queue.Empty:
                return False
            if line is None:
                self._ended = True
                return False
            if line == wanted:
                return True
        return False


def wait_for_line(process: "subprocess.Popen[str]", wanted: str, seconds: float) -> bool:
    """True once ``process`` has printed ``wanted`` alone on a line; False when it ends or ``seconds`` pass first. A thread reads the pipe, so the wait is on the line. For a process that is waited on more than once
    (``ServerProcess``) the reader is a ``LineReader`` kept for the process's life."""
    return LineReader(process).wait(wanted, seconds)


def say_ready() -> None:
    """What every server of the lab calls, in its own process, instead of printing ``READY_LINE`` itself: on Windows it gives that process the HIGH priority class (never REALTIME), then prints the line.

    A server of the lab stands "beyond the wire" for the browser under test, and a real server does not share its cores with the client. With every process at NORMAL, when the content processes of the browser start
    the process of the services is left without CPU for tens of ms, and the family that wins Happy Eyeballs becomes random. The class is taken by the process itself and not given by a flag of ``Popen``: a flag goes to the
    process that ``Popen`` creates, and the python of a venv on Windows is a launcher whose child (the interpreter that runs the server) is born NORMAL. It is taken when the server says it is ready, that is before the lab
    lets a client in. Only the servers call it, and ``WindowsLab`` for the DNS Client service: the browser is never touched (an affinity would change ``navigator.hardwareConcurrency``).

    The DNS path of the browser on Windows is: ``getaddrinfo`` of the browser, then the DNS Client service of Windows (``Dnscache``, in an ``svchost`` process), then the lab's DNS. The lab's DNS answers in under a
    millisecond and is HIGH by this function; ``Dnscache`` is NORMAL on a machine, and in the startup burst of the browser (every vCPU of the runner busy with browser threads at priority 9 and 10) its ready threads did
    not run for 13 to 35 ms (e2e run 50238666671), so the AAAA answer reached Happy Eyeballs after its timer. ``WindowsLab`` raises that process to HIGH at the build (``_raise_dns_client``), reads the class back from
    the system, and the structure of the lab reads it again before the teardown (``_dualstack_structure.read_windows``); the browser is not changed by either. What the browser has is what the system gives it, measured in
    that run: the launcher has the class of the python that starts it (BELOW_NORMAL on the runner, inherited), the main process is BELOW_NORMAL for about 100 ms from its birth and then NORMAL by itself, before any
    visit, and its children are born NORMAL. On Windows a process that a server starts later, with no priority flag, is NORMAL. On Linux nothing is declared: a negative nice needs root, and the units that start a
    server run without privileges; the resolver of the client is the C library, straight to the lab's DNS."""
    if sys.platform == "win32":
        import psutil

        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    print(READY_LINE, flush=True)


class ServerProcess:
    """A server of the lab (DNS or echo) as a child process: started with a prefix (``ip netns exec ds-srv`` on Linux), ready when it prints ``READY``, closed with its tree. A server of DNS (``flushable``) is given a pipe
    for its standard input: ``flush`` asks it to write its log and waits for ``FLUSHED``, ``stop`` asks first, so that the file holds every query the server answered. The process of the fake proxies
    (``resettable``) is given the pipe too: ``reset`` asks it to put every proxy back to what a new one has and waits for ``RESET``; it has no log to flush, so ``stop`` asks it nothing."""

    def __init__(self, name: str, argv: Sequence[str], folder: Path, flushable: bool = False, resettable: bool = False) -> None:
        self.name, self.argv, self.folder, self.flushable, self.resettable = name, list(argv), folder, flushable, resettable
        self.process: Optional["subprocess.Popen[str]"] = None
        self._stderr = None
        self._lines: Optional[LineReader] = None
        self._ready = False

    def start(self, seconds: float = 60.0) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self._stderr = open(self.stderr_path, "w", encoding="utf-8")
        self.process = subprocess.Popen(self.argv, stdin=subprocess.PIPE if self.flushable or self.resettable else None, stdout=subprocess.PIPE, stderr=self._stderr, text=True)
        self._lines = LineReader(self.process)
        if not self._lines.wait(READY_LINE, seconds):
            code = self._exit_code()
            self.stop()
            raise LabError(self.failure(code))
        self._ready = True

    def flush(self, seconds: float = FLUSH_DEADLINE) -> None:
        """Returns once the server has written to its log every query it had answered before the call. ``LabError`` when the server is not one that flushes, is gone, or does not say ``FLUSHED``."""
        if not self.flushable:
            raise LabError("the %s server was not started to flush its log" % self.name)
        self._ask(FLUSH_COMMAND, FLUSHED_LINE, seconds, "its log cannot be flushed", "its log may lack queries it answered")

    def reset(self, seconds: float = FLUSH_DEADLINE) -> None:
        """Returns once the proxies of this process have all been put back to what a new one has (``Proxy.begin_run``): the line ``RESET`` is printed after the last one. ``LabError`` when the process is not one that
        resets, is gone, or does not say ``RESET``: a run made after that would be given the state the doubles had at the end of the one before."""
        if not self.resettable:
            raise LabError("the %s server was not started to reset its proxies" % self.name)
        self._ask(RESET_COMMAND, RESET_LINE, seconds, "its proxies cannot be reset", "its proxies may still hold the state of the run before")

    def mark(self, seconds: float = FLUSH_DEADLINE) -> None:
        """Returns once every proxy of this process has written its mark record (``Proxy.mark``): the line ``MARK`` is printed after the last one. ``LabError`` when the process is not one that marks (it is the one that
        resets), is gone, or does not say ``MARK``: the run that asked would have no mark to cut its requests by."""
        if not self.resettable:
            raise LabError("the %s server was not started to mark its proxies" % self.name)
        self._ask(MARK_COMMAND, MARK_LINE, seconds, "its proxies cannot be marked", "its proxies may not have written their marks")

    def _ask(self, command: str, answer: str, seconds: float, unasked: str, unanswered: str) -> None:
        """Writes ``command`` on the standard input of the server and returns once it has printed ``answer`` alone on a line: the wait is on that line, ``seconds`` is only the guard that turns a server that is stuck into a
        ``LabError`` (``unasked``: what could not be done when the server is gone, ``unanswered``: what may be wrong when it does not answer)."""
        process = self.process
        if process is None or process.stdin is None or self._lines is None:
            raise LabError("the %s server is not running: %s" % (self.name, unasked))
        try:
            process.stdin.write(command + "\n")
            process.stdin.flush()
        except (OSError, ValueError) as failure:
            raise LabError("the %s server does not read its standard input (exit %r): %s: %s" % (self.name, process.poll(), type(failure).__name__, failure)) from failure
        if not self._lines.wait(answer, seconds):
            raise LabError("the %s server did not print %s after %s (exit %r); %s" % (self.name, answer, command, process.poll(), unanswered))

    def _exit_code(self, seconds: float = 10.0) -> Optional[int]:
        """The exit code of a server whose output ended (the process may be a moment from being reaped), None if it still runs after ``seconds`` (a bound, never a pace)."""
        assert self.process is not None
        try:
            return self.process.wait(seconds)
        except subprocess.TimeoutExpired:
            return None

    @property
    def stderr_path(self) -> Path:
        return self.folder / ("%s.stderr.txt" % self.name)

    def failure(self, code: Optional[int]) -> str:
        """What a server that did not report ``READY`` says: its exit code and the end of its stderr (read once the server is closed, so every byte it wrote is there)."""
        try:
            said = self.stderr_path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError as failure:
            said = "(its stderr cannot be read: %s)" % failure
        return "the %s server did not report %s (exit %r), its stderr ends: %s" % (self.name, READY_LINE, code, said[-STDERR_TAIL:] if said else "(nothing)")

    @property
    def pid(self) -> int:
        return self.process.pid if self.process is not None else 0

    def stop(self) -> None:
        if self.process is not None:
            if self.flushable and self._ready and self.process.poll() is None:
                try:
                    self.flush(FLUSH_DEADLINE)      # the tree is killed next: what the server had answered is in its file first
                except LabError:
                    pass
            if self.process.stdin is not None:
                try:
                    self.process.stdin.close()
                except OSError:
                    pass
            kill_tree(self.process.pid)
            try:
                self.process.wait(30)
            except Exception:       # the process is gone already
                pass
            self.process = None
            self._ready = False
        if self._stderr is not None:
            self._stderr.close()
            self._stderr = None


def dns_argv(namespace: str, log: Path, latency: Optional[Path] = None, families: Sequence[int] = ALL_FAMILIES, client: Optional[str] = None) -> List[str]:
    """The lab's DNS server, bound to the address of each of ``families`` (the families of the lab); with ``latency`` it holds the answers the profile in that file names (``_dualstack_latency``).

    ``client`` is the label every question is recorded with (``--client``). The server of the lab of Windows (``namespace`` is ``LABEL_ON_WINDOWS``) must be given it, the home the lab is built for: the one adapter holds every address of the lab,
    so the system takes the address a question is sent to as its source, and ``client_of_source`` of that address names no client (every question would read ``unknown``, and the questions of a browser could not be told from none). On
    Linux the source of a question is the address of its client and the label is read from it, so a ``client`` there is an error as well: it would hide which client asked."""
    if (namespace == LABEL_ON_WINDOWS) != (client is not None):
        raise LabError("the DNS of the namespace %r is given the client %r: the server of the lab of Windows is given the home it is built for, and the server of a lab of Linux none" % (namespace, client))
    argv = [sys.executable, str(DNS_SCRIPT), "serve", "--ns", namespace, "--log", str(log), "--port", str(DNS_PORT)]
    if client is not None:
        argv += ["--client", client]
    if latency is not None:
        argv += ["--latency", str(latency)]
    for family in families:
        argv += ["--bind", DNS_OF_FAMILY[family]]
    return argv


def echo_argv(log: Path, ports_file: Path, latency: Optional[Path] = None) -> List[str]:
    """The command of the echo process. ``latency``: the profile file of the lab's network, so the echo tells each connection it accepts to the lab's DNS (``_dualstack_echo``)."""
    return [sys.executable, str(ECHO_SCRIPT), "serve", "--log", str(log), "--ports-file", str(ports_file)] + (["--latency", str(latency)] if latency is not None else [])


def held_addresses(families: Sequence[int] = ALL_FAMILIES) -> List[Tuple[int, str]]:
    """``(family, address)`` of the services of ``families`` (``_dualstack_services.addresses_to_hold``): what the server namespace and the Windows adapter hold besides the sites and the DNS. A services module
    that cannot be read, or a core that asks an echo host it has no family for, is a lab that cannot be built (``LabError``), never a crash of the probe."""
    try:
        import _dualstack_services as services

        return services.addresses_to_hold(families=families)
    except (ImportError, AttributeError, ValueError, RuntimeError) as failure:
        raise LabError("the addresses of the services: %s: %s" % (type(failure).__name__, failure)) from failure


#: The comment the lab writes on every name-resolution rule it adds, so that the teardown removes them all whatever happened to the names they hold.
NRPT_COMMENT = "dualstack-lab"
#: The names of the runner itself that keep the resolvers of the runner when the rule for "." sends every other name to the lab's DNS (a suffix starts with a dot and stands for the names under it whose labels change from
#: runner to runner: ``hosted-compute-*-<region>-<n>.githubapp.com``, ``<random>.dx.internal.cloudapp.net``, ``productionresultssa<n>.blob.core.windows.net``). THE RULE, from the diagnostic run 49792315354 of the e2e
#: workflow (3 Windows jobs, ``tests/data/dualstack_runner_names/run-49792315354.json``, made by ``scripts/dualstack_runner_names.py``): the names asked by a process that is not firefox.exe in at least one job, minus (a) the names
#: of the lab's zone (``services.build_zone()``), (b) the names firefox.exe also asks (archive.mozilla.org, github.com, release-assets.githubusercontent.com), (c) local names (a single label, ``..localmachine``, ``ip6.arpa``).
#: A run sees only the names asked in its own minutes, so the list also holds, whole, the wildcard GitHub declares needed for the runner's essential operations (``*.actions.githubusercontent.com``:
#: https://docs.github.com/en/actions/reference/runners/self-hosted-runners#accessible-domains-by-function).
#: ``test_the_runner_names_of_the_closed_lab_are_what_the_diagnostic_run_saw.py`` recomputes the rule from the data and checks the list against it.
RUNNER_NAMES: Tuple[str, ...] = (
    ".githubapp.com", ".internal.cloudapp.net", ".blob.core.windows.net",
    ".actions.githubusercontent.com", "time.windows.com", "dns.msftncsi.com", "ipv6.msftconnecttest.com", "crl.microsoft.com", "settings-win.data.microsoft.com", "login.live.com",
    "mobile.events.data.microsoft.com", "ecs.office.com", "www.microsoft.com", "api.github.com", "pypi.org", "files.pythonhosted.org",
)


def trap_argv(namespace: str, log: Path) -> List[str]:
    """The DNS trap of the proxies' namespace: it listens on the LAN addresses of the proxies, records every query that arrives and refuses it (a leak of the system resolver), except the four names of Firefox's connectivity
    service, which it answers and marks (``trap_queries`` tells them apart)."""
    argv = [sys.executable, str(TRAP_SCRIPT), "serve", "--ns", namespace, "--log", str(log), "--port", str(DNS_PORT)]
    for address in (PROXY_LAN4, PROXY_LAN6):
        argv += ["--bind", address]
    return argv


def read_echo_port(ports_file: Path) -> int:
    """The port the echo server got, from the file it wrote before it printed ``READY``."""
    try:
        return int(json.loads(ports_file.read_text(encoding="utf-8"))["port"])
    except (OSError, ValueError, KeyError) as failure:
        raise LabError("the echo server published no port in %s: %s" % (ports_file, failure)) from failure


# ---------------------------------------------------------------------------------------------------------------------------------------------- Linux

def firewall_tool() -> str:
    """The tool that makes NAT and filters: nft when it is installed, otherwise iptables (and ip6tables). Neither is an error of the lab: it cannot be built."""
    if shutil.which("nft"):
        return "nft"
    if shutil.which("iptables") and shutil.which("ip6tables"):
        return "iptables"
    raise LabError("neither nft nor iptables and ip6tables is installed: the homes' NAT44 and the UDP filter cannot be made")


class LinuxLab:
    """The namespaces, veths, routes, neighbours, NAT, filters and resolver files of the plan. Needs root and iproute2 (and nft or iptables). ``teardown`` removes everything with the
    prefix of the lab (``ns_prefix()``), whatever state a failed build left.

    THE TOPOLOGY. ``ds-srv`` holds the sites, the DNS and the addresses of the services on a dummy interface, forwards nothing, and has a link to each router and to ``ds-cli6``.
    A home is a router namespace (``ds-rt4``, ``ds-rt46``, ``ds-rt46u``) with its client behind it: the router forwards, translates IPv4 (NAT44, masquerade on its WAN) and routes the
    client's IPv6 prefix without translation; ``ds-rt46u`` also drops every forwarded UDP datagram except those to port 53 of the lab's DNS. ``ds-px`` is the namespace of the proxies:
    public WAN links to the server, forwarding OFF, a LAN to ``ds-clipx`` whose default routes lead to it, so a direct connection of that client cannot succeed. Every gateway has a PERMANENT
    neighbour entry in the namespace that uses it, so the browser sees its routes at start-up."""

    ETC = Path("/etc/netns")

    def __init__(self) -> None:
        self.forwarding: Dict[str, Dict[str, str]] = {}
        self.firewall = ""
        self.fast_reject = False
        self._links = 0
        self._neighbours: List[Tuple[str, str, str, str, str]] = []

    @staticmethod
    def ip(*args: str, ns: Optional[str] = None, check: bool = True) -> "subprocess.CompletedProcess[str]":
        return run(["ip"] + (["-n", ns] if ns else []) + list(args), check=check)

    @staticmethod
    def sysctl(ns: str, setting: str) -> None:
        run(["ip", "netns", "exec", ns, "sysctl", "-qw", setting])

    @staticmethod
    def sysctl_read(ns: str, key: str) -> str:
        return run(["ip", "netns", "exec", ns, "sysctl", "-n", key]).stdout.strip()

    @staticmethod
    def exec_prefix(ns: str) -> List[str]:
        return ["ip", "netns", "exec", ns]

    def mac(self, ns: str, device: str) -> str:
        info = json.loads(self.ip("-j", "link", "show", "dev", device, ns=ns).stdout)
        return info[0]["address"]

    def namespaces(self) -> List[str]:
        return [server_ns()] + [r.ns for r in ROUTERS] + [c.ns for c in CLIENTS]

    # ------------------------------------------------------------------------------------------------------------------------------------ building blocks

    def link(self, ns_a: str, dev_a: str, ns_b: str, dev_b: str) -> None:
        """A veth pair, one end in each namespace under its name, both up."""
        self._links += 1
        first, second = temp_link_names(self._links)
        self.ip("link", "add", first, "type", "veth", "peer", "name", second)
        for temporary, ns, device in ((first, ns_a, dev_a), (second, ns_b, dev_b)):
            self.ip("link", "set", temporary, "netns", ns)
            self.ip("link", "set", temporary, "name", device, ns=ns)
            self.sysctl(ns, "net.ipv6.conf.%s.accept_ra=0" % device)
            self.ip("link", "set", device, "up", ns=ns)

    def add_address(self, ns: str, device: str, address: str, prefix: int) -> None:
        self.ip("addr", "add", "%s/%d" % (address, prefix), "dev", device, *(["nodad"] if ":" in address else []), ns=ns)

    def default_route(self, ns: str, device: str, gateway: str) -> None:
        self.ip(*(["-6"] if ":" in gateway else []), "route", "add", "default", "via", gateway, "dev", device, ns=ns)

    def gateway_is(self, ns: str, device: str, gateway: str, peer_ns: str, peer_device: str) -> None:
        """Remember that ``ns`` reaches ``gateway`` through ``device``, whose other end is ``peer_device`` of ``peer_ns``: ``permanent_neighbours`` writes the entry once every link exists."""
        self._neighbours.append((ns, device, gateway, peer_ns, peer_device))

    def permanent_neighbours(self) -> None:
        for ns, device, gateway, peer_ns, peer_device in self._neighbours:
            self.ip(*(["-6"] if ":" in gateway else []), "neigh", "replace", gateway, "lladdr", self.mac(peer_ns, peer_device), "dev", device, "nud", "permanent", ns=ns)

    def _sysctls(self, ns: str) -> None:
        """Every setting of a new namespace the plan relies on, written EXPLICITLY at its creation: a new namespace inherits these from the namespace the runner started in (which runs Docker, and
        so forwards IPv4), and a value nobody wrote is a value the lab does not control. Forwarding is 1 in the routers of the homes and 0 in every other namespace (the server, the proxies,
        the clients); router advertisements are not accepted (the plan's addresses and routes are static); the reverse-path filter is off (the lab's paths are symmetric, and a filter in
        a router that translates would be a second, silent policy)."""
        forwards = ns in [r.ns for r in ROUTERS if r.forwards]
        for setting in ("net.ipv4.ip_forward=%d" % forwards, "net.ipv6.conf.all.forwarding=%d" % forwards,
                        "net.ipv6.conf.all.accept_ra=0", "net.ipv6.conf.default.accept_ra=0",
                        "net.ipv4.conf.all.rp_filter=0", "net.ipv4.conf.default.rp_filter=0"):
            self.sysctl(ns, setting)

    # ------------------------------------------------------------------------------------------------------------------------------------ the build

    def build(self) -> None:
        if not sys.platform.startswith("linux") or os.geteuid() != 0:
            raise LabError("the Linux lab needs root on Linux (ip netns): running as uid %s on %s" % (getattr(os, "geteuid", lambda: "?")(), sys.platform))
        if shutil.which("ip") is None:
            raise LabError("iproute2 (the ip command) is not installed")
        self.firewall = firewall_tool()
        self.teardown()
        for ns in self.namespaces():
            self.ip("netns", "add", ns)
            self.ip("link", "set", "lo", "up", ns=ns)
            self._sysctls(ns)
        self._server()
        for r in ROUTERS:
            self._router(r)
        for c in CLIENTS:
            self._client(c)
        self._gateway()
        self.permanent_neighbours()
        for r in ROUTERS:
            self._firewall(r)
        for ns, nameservers in resolver_plan().items():
            self._resolver_files(ns, nameservers)
        self.forwarding = {ns: {"ipv4": self.sysctl_read(ns, "net.ipv4.ip_forward"), "ipv6": self.sysctl_read(ns, "net.ipv6.conf.all.forwarding")} for ns in self.namespaces()}
        for ns, seen in self.forwarding.items():
            routes = ns in [r.ns for r in ROUTERS if r.forwards]
            if seen != ({"ipv4": "1", "ipv6": "1"} if routes else {"ipv4": "0", "ipv6": "0"}):
                raise LabError("%s forwards as %r: only the routers of the homes forward, every other namespace (the server, the proxies, the clients) must not" % (ns, seen))

    def _server(self) -> None:
        """The server: the sites, the DNS and the addresses of the services on a dummy interface; nothing is forwarded."""
        self.ip("link", "add", "lab0", "type", "dummy", ns=server_ns())
        self.ip("link", "set", "lab0", "up", ns=server_ns())
        for address in (SITE4, DNS4):
            self.add_address(server_ns(), "lab0", address, 32)
        for address in (SITE6, DNS6):
            self.add_address(server_ns(), "lab0", address, 128)
        for family, address in held_addresses():
            self.add_address(server_ns(), "lab0", address, 32 if family == 4 else 128)

    def _router(self, r: Router) -> None:
        """The WAN of a router: a link to the server with its public addresses, the router's default routes through the server's end."""
        device = "s-" + r.label
        self.link(server_ns(), device, r.ns, "wan0")
        for leg in (r.wan4, r.wan6):
            if leg is None:
                continue
            self.add_address(server_ns(), device, leg.gateway, leg.prefix)
            self.add_address(r.ns, "wan0", leg.client, leg.prefix)
            self.default_route(r.ns, "wan0", leg.gateway)
            self.gateway_is(r.ns, "wan0", leg.gateway, server_ns(), device)
        if r.exits4 and r.wan4 is None:
            raise LabError("the router %s has extra exits and no IPv4 WAN link to hold them on" % r.label)
        for address in r.exits4:
            self.add_address(r.ns, "wan0", address, r.wan4.prefix)
            self.gateway_is(server_ns(), device, address, r.ns, "wan0")
        if r.behind is not None:
            self._uplink(r)

    def _uplink(self, r: Router) -> None:
        """The uplink of a router that hangs from a home: a link to the home's router on the extended LAN (the home router gets the gateway address, no translation), and routes back to the
        home's clients through it (the default routes stay on the WAN, so what the router itself opens leaves by its own exit)."""
        home = router(r.behind)
        self.link(home.ns, "lan1", r.ns, "up0")
        for leg in (r.up4, r.up6):
            if leg is None:
                continue
            self.add_address(home.ns, "lan1", leg.gateway, leg.prefix)
            self.add_address(r.ns, "up0", leg.client, leg.prefix)
            self.gateway_is(r.ns, "up0", leg.gateway, home.ns, "lan1")
        for c in CLIENTS:
            if c.router != r.behind:
                continue
            for leg, uplink in ((c.v4, r.up4), (c.v6, r.up6)):
                if leg is not None and uplink is not None:
                    prefix = ipaddress.ip_interface("%s/%d" % (leg.client, leg.prefix)).network
                    self.ip(*(["-6"] if ":" in leg.client else []), "route", "add", str(prefix), "via", uplink.gateway, "dev", "up0", ns=r.ns)

    def _client(self, c: Client) -> None:
        """A client: its link to its router (or to the server), its addresses and default routes; the server's route back to its IPv6 prefix through the router's WAN."""
        home = router(c.router) if c.router else None
        near_ns, near_device = (home.ns, "lan0") if home is not None else (server_ns(), "s-" + c.label)
        self.link(near_ns, near_device, c.ns, "eth0")
        for leg in (c.v4, c.v6):
            if leg is None:
                continue
            self.add_address(near_ns, near_device, leg.gateway, leg.prefix)
            self.add_address(c.ns, "eth0", leg.client, leg.prefix)
            self.default_route(c.ns, "eth0", leg.gateway)
            self.gateway_is(c.ns, "eth0", leg.gateway, near_ns, near_device)
        if home is not None and home.wan6 is not None and c.v6 is not None and home.forwards:
            prefix = ipaddress.ip_interface("%s/%d" % (c.v6.client, c.v6.prefix)).network
            self.ip("-6", "route", "add", str(prefix), "via", home.wan6.client, "dev", "s-" + home.label, ns=server_ns())
            self.gateway_is(server_ns(), "s-" + home.label, home.wan6.client, home.ns, "wan0")

    def _gateway(self) -> None:
        """The addresses of the name of a gateway that has several (``GATEWAY_ADDRESSES``), held by the namespace of the proxies on its LAN device (``lan0``, the one ``_client`` made for ``clipx``) as host addresses: a connection of
        the browser's namespace to one of them goes to the proxies' namespace by its default route (the namespace of the proxies is its gateway) and is delivered locally there. The reject rule of the entrance (``_firewall``)
        takes ``fib daddr type unicast`` only: an address the namespace holds is ``local`` and passes."""
        for address in GATEWAY_ADDRESSES:
            self.add_address(router("px").ns, "lan0", address, 32)

    # ------------------------------------------------------------------------------------------------------------------------------------ NAT and filters

    def _tool(self, ns: str, *argv: str) -> None:
        run(["ip", "netns", "exec", ns] + list(argv))

    def _firewall(self, r: Router) -> None:
        nft = self.firewall == "nft"
        if r.nat44:
            if nft:
                self._tool(r.ns, "nft", "add", "table", "ip", "dsnat")
                self._tool(r.ns, "nft", "add", "chain", "ip", "dsnat", "post", "{ type nat hook postrouting priority 100 ; }")
                self._tool(r.ns, "nft", "add", "rule", "ip", "dsnat", "post", "oifname", "wan0", "masquerade")
            else:
                self._tool(r.ns, "iptables", "-w", "-t", "nat", "-A", "POSTROUTING", "-o", "wan0", "-j", "MASQUERADE")
        if r.drops_udp:
            # What came back for something that was let out passes; the DNS of the lab (port 53, over UDP) is let out; every other forwarded UDP datagram is dropped.
            if nft:
                self._tool(r.ns, "nft", "add", "table", "inet", "dsfilter")
                self._tool(r.ns, "nft", "add", "chain", "inet", "dsfilter", "forward", "{ type filter hook forward priority 0 ; policy accept ; }")
                for rule in (["ct", "state", "established,related", "accept"], ["ip", "daddr", DNS4, "udp", "dport", str(DNS_PORT), "accept"],
                             ["ip6", "daddr", DNS6, "udp", "dport", str(DNS_PORT), "accept"], ["meta", "l4proto", "udp", "drop"]):
                    self._tool(r.ns, "nft", "add", "rule", "inet", "dsfilter", "forward", *rule)
            else:
                for tool, dns in (("iptables", DNS4), ("ip6tables", DNS6)):
                    self._tool(r.ns, tool, "-w", "-A", "FORWARD", "-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "ACCEPT")
                    self._tool(r.ns, tool, "-w", "-A", "FORWARD", "-p", "udp", "-d", dns, "--dport", str(DNS_PORT), "-j", "ACCEPT")
                    self._tool(r.ns, tool, "-w", "-A", "FORWARD", "-p", "udp", "-j", "DROP")
        if not r.forwards and r.behind is None and nft:
            # The proxies' namespace forwards nothing, so a direct connection of its client gets no answer; a refusal at the entrance makes the browser's error immediate instead of a timeout.
            self._tool(r.ns, "nft", "add", "table", "inet", "dsreject")
            self._tool(r.ns, "nft", "add", "chain", "inet", "dsreject", "entrance", "{ type filter hook prerouting priority -300 ; }")
            self._tool(r.ns, "nft", "add", "rule", "inet", "dsreject", "entrance", "iifname", "lan0", "fib", "daddr", "type", "unicast", "reject")
            self.fast_reject = True

    def _resolver_files(self, ns: str, nameservers: Sequence[str]) -> None:
        folder = self.ETC / ns
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "resolv.conf").write_text("".join("nameserver %s\n" % a for a in nameservers), encoding="utf-8")
        # The host's own nsswitch.conf with its hosts line replaced: the other databases (passwd, group) stay as the host has them.
        host = Path("/etc/nsswitch.conf")
        lines = host.read_text(encoding="utf-8").splitlines() if host.is_file() else []
        kept = [line for line in lines if not line.lstrip().startswith("hosts:")]
        (folder / "nsswitch.conf").write_text("\n".join(kept + ["hosts: files dns", ""]), encoding="utf-8")

    def describe(self) -> Dict[str, Any]:
        """What the network looks like from each namespace, for the record: addresses, routes, neighbours, forwarding, and the NAT and filter rules as the tool prints them."""
        out: Dict[str, Any] = {"firewall": self.firewall, "fast_reject_of_the_proxies": self.fast_reject, "forwarding": self.forwarding}
        for ns in self.namespaces():
            rules = run(["ip", "netns", "exec", ns, "nft", "list", "ruleset"] if self.firewall == "nft" else ["ip", "netns", "exec", ns, "iptables-save"], check=False).stdout
            folder = self.ETC / ns
            out[ns] = {
                "addr": run(["ip", "-n", ns, "addr", "show"], check=False).stdout,
                "route4": run(["ip", "-n", ns, "route", "show"], check=False).stdout,
                "route6": run(["ip", "-n", ns, "-6", "route", "show"], check=False).stdout,
                "neigh": run(["ip", "-n", ns, "neigh", "show"], check=False).stdout,
                "rules": rules,
                "resolv.conf": (folder / "resolv.conf").read_text(encoding="utf-8") if (folder / "resolv.conf").is_file() else "",
            }
        return out

    @classmethod
    def teardown(cls, prefix: Optional[str] = None, everything: bool = False) -> None:
        """The namespaces of the lab of ``prefix`` (this lab's when None) deleted, and the processes in them, their resolver folders and any veth end a failed build left in the root namespace;
        with ``everything``, those of a lab of any prefix. Nothing else is touched; safe to call twice."""
        owner = PREFIX_PATTERN.pattern if everything else re.escape(ns_prefix() if prefix is None else checked_prefix(prefix))
        wanted, temporary = re.compile(owner + LAB_NAME_AFTER_PREFIX), re.compile(owner + TEMP_LINK_AFTER_PREFIX)
        names = [line.split()[0] for line in run(["ip", "netns", "list"], check=False).stdout.splitlines() if line.strip()]
        for name in names:
            if wanted.fullmatch(name):
                for pid in run(["ip", "netns", "pids", name], check=False).stdout.split():
                    if pid.isdigit():
                        kill_tree(int(pid))
                run(["ip", "netns", "delete", name], check=False)
        if cls.ETC.is_dir():
            for folder in cls.ETC.iterdir():
                if wanted.fullmatch(folder.name):
                    shutil.rmtree(folder, ignore_errors=True)
        try:
            links = [item.get("ifname", "") for item in json.loads(run(["ip", "-j", "link", "show"], check=False).stdout or "[]")]
        except ValueError:
            links = []
        for link in links:
            if temporary.fullmatch(link):
                run(["ip", "link", "delete", link], check=False)


# ---------------------------------------------------------------------------------------------------------------------------------------------- Windows

ADAPTER_ALIAS = "ds-lab"
ADAPTER_DESCRIPTION = "Microsoft KM-TEST Loopback Adapter"
LOOPBACK_HARDWARE_ID = "*MSLOOP"


def powershell(script: str, check: bool = True, timeout: float = 180.0) -> "subprocess.CompletedProcess[str]":
    return run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", "$ErrorActionPreference = 'Stop'; " + script], check=check, timeout=timeout)


#: The service of Windows that answers the name lookups of every process (``getaddrinfo`` asks it): the DNS Client. It runs in an ``svchost`` process at the class NORMAL, and the lab gives that process ``DNS_CLIENT_CLASS``
#: at the build (``WindowsLab._raise_dns_client``), as it gives its own servers (``say_ready``): the DNS path of the machine of the browser must answer within what the lab declares.
DNS_CLIENT_SERVICE = "Dnscache"
#: The class the lab gives the process of the DNS Client service, as .NET's ``ProcessPriorityClass`` names it (``High`` is HIGH_PRIORITY_CLASS, 0x80; never ``RealTime``).
DNS_CLIENT_CLASS = "High"


def dns_client_script(set_class: Optional[str] = None) -> str:
    """The PowerShell of the DNS Client reading: ONE script, no double quote in it (``powershell()`` passes it on a command line). It finds the process of the service ``DNS_CLIENT_SERVICE`` (``Win32_Service``: ``ProcessId``,
    0 for a service that does not run), lists the services that process hosts, reads its priority class, sets it to ``set_class`` when that is given (the text of an error is kept, never raised), and reads the class again
    from a new ``Get-Process`` object. It prints one line of compressed JSON: ``service``, ``pid``, ``services``, ``before``, ``class``, ``error``. With ``set_class`` None the text has no assignment at all: it only reads."""
    setting = ""
    if set_class is not None:
        setting = "try { $p = Get-Process -Id $id; $p.PriorityClass = '%s' } catch { $err = [string]$_.Exception.Message }; " % set_class
    return ("$name = '%s'; $err = $null; $before = $null; $class = $null; $services = @(); $id = 0; "
            "$svc = Get-CimInstance -ClassName Win32_Service | Where-Object { $_.Name -eq $name } | Select-Object -First 1; "
            "if ($svc -and $svc.ProcessId) { $id = [int]$svc.ProcessId }; "
            "if ($id -gt 0) { "
            "$services = @(Get-CimInstance -ClassName Win32_Service | Where-Object { $_.ProcessId -eq $id } | ForEach-Object { [string]$_.Name }); "
            "$before = [string](Get-Process -Id $id).PriorityClass; "
            "%s"
            "$class = [string](Get-Process -Id $id).PriorityClass }; "
            "ConvertTo-Json -Compress -InputObject ([pscustomobject]@{ service = $name; pid = $id; services = $services; before = $before; class = $class; error = $err })"
            % (DNS_CLIENT_SERVICE, setting))


def dns_client_reading(set_class: Optional[str] = None, check: bool = True) -> Dict[str, Any]:
    """What ``dns_client_script`` printed, as a dict (``service``, ``pid``, ``services`` (list), ``before``, ``class``, ``error``). With ``set_class`` None nothing is set. Raises ``LabError`` when the system printed no JSON."""
    done = powershell(dns_client_script(set_class), check=check)
    text = done.stdout.strip().splitlines()[-1] if done.stdout.strip() else ""
    try:
        record = json.loads(text)
    except ValueError as failure:
        raise LabError("the DNS Client service was not read: PowerShell printed %r (%s: %s)" % (done.stdout.strip()[:200], type(failure).__name__, failure)) from failure
    if not isinstance(record, dict):
        raise LabError("the DNS Client service was not read: PowerShell printed %r" % done.stdout.strip()[:200])
    services = record.get("services")
    record["services"] = [] if services is None else ([str(services)] if isinstance(services, str) else [str(x) for x in services])
    record["pid"] = int(record.get("pid") or 0)
    return record


def dns_path_of(description: Optional[Dict[str, Any]]) -> str:
    """One sentence that names the DNS path of the machine of the browser, from the description of a lab (``World.description``: the key ``windows`` holds ``WindowsLab.state()``, the key ``linux`` ``LinuxLab.describe()``).
    It is printed next to a Happy Eyeballs problem, so that whoever reads it knows which parts stand between the lab's DNS and the browser."""
    description = description or {}
    if description.get("windows") is not None:
        record = (description["windows"] or {}).get("dns_client")
        if not record:
            return "the DNS Client service of Windows (%s) answers the browser's lookups, and the lab did not record it (tests/_dualstack_lab.py, WindowsLab._raise_dns_client)" % DNS_CLIENT_SERVICE
        return ("the DNS Client service of Windows (%s, pid %s, in a process shared with the services %s), raised by the lab to %s at its build (tests/_dualstack_lab.py, WindowsLab._raise_dns_client; class before %s, "
                "class read back at the build %s), between the getaddrinfo of the browser and the lab's DNS"
                % (record.get("service", DNS_CLIENT_SERVICE), record.get("pid"), ", ".join(record.get("services") or []) or "none", DNS_CLIENT_CLASS, record.get("before"), record.get("class")))
    if description.get("linux") is not None:
        return ("the resolver of the C library in the namespace of the client, straight to the lab's DNS named in /etc/netns/<ns>/resolv.conf, with no service of the system between the getaddrinfo of the browser "
                "and the lab's DNS")
    return "the lab did not record its DNS path (no description of the lab)"


#: The device of the lab made and removed through SetupAPI, the calls ``devcon install <inf> *MSLOOP`` and ``devcon remove *MSLOOP`` make (the windows-2025 runner image has no devcon.exe, and
#: nothing is downloaded). Compiled by ``Add-Type`` in the PowerShell of ``powershell()``, so it is C# 5 (no ``?.``, no interpolation, no ``out var``) and holds no single quote (it is passed in a
#: PowerShell here-string). The process must be 64-bit (``UpdateDriverForPlugAndPlayDevices`` refuses from WOW64): a 64-bit Python finds the 64-bit ``powershell.exe`` through the PATH, and the
#: class says so when it is not.
LOOPBACK_CSHARP = r"""
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;

public static class LabLoopback
{
    [StructLayout(LayoutKind.Sequential)]
    struct SP_DEVINFO_DATA { public int cbSize; public Guid ClassGuid; public int DevInst; public IntPtr Reserved; }

    const int DICD_GENERATE_ID = 0x1;
    const int SPDRP_HARDWAREID = 0x1;
    const int DIF_REMOVE = 0x5;
    const int DIF_REGISTERDEVICE = 0x19;
    const int DIGCF_PRESENT = 0x2;
    const int INSTALLFLAG_FORCE = 0x1;
    const int ERROR_INSUFFICIENT_BUFFER = 122;
    const int ERROR_NO_MORE_ITEMS = 259;
    const string HardwareId = "*MSLOOP";
    static readonly IntPtr InvalidHandle = new IntPtr(-1);
    static readonly Guid NetClass = new Guid("4d36e972-e325-11ce-bfc1-08002be10318");

    [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool SetupDiGetINFClassW(string infName, ref Guid classGuid, StringBuilder className, int classNameSize, out int requiredSize);
    [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern IntPtr SetupDiCreateDeviceInfoList(ref Guid classGuid, IntPtr hwndParent);
    [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool SetupDiCreateDeviceInfoW(IntPtr deviceInfoSet, string deviceName, ref Guid classGuid, string deviceDescription, IntPtr hwndParent, int creationFlags, ref SP_DEVINFO_DATA deviceInfoData);
    [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool SetupDiSetDeviceRegistryPropertyW(IntPtr deviceInfoSet, ref SP_DEVINFO_DATA deviceInfoData, int property, byte[] propertyBuffer, int propertyBufferSize);
    [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool SetupDiGetDeviceRegistryPropertyW(IntPtr deviceInfoSet, ref SP_DEVINFO_DATA deviceInfoData, int property, out int propertyRegDataType, byte[] propertyBuffer, int propertyBufferSize, out int requiredSize);
    [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool SetupDiCallClassInstaller(int installFunction, IntPtr deviceInfoSet, ref SP_DEVINFO_DATA deviceInfoData);
    [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern IntPtr SetupDiGetClassDevsW(ref Guid classGuid, string enumerator, IntPtr hwndParent, int flags);
    [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool SetupDiEnumDeviceInfo(IntPtr deviceInfoSet, int memberIndex, ref SP_DEVINFO_DATA deviceInfoData);
    [DllImport("setupapi.dll", SetLastError = true)]
    static extern bool SetupDiDestroyDeviceInfoList(IntPtr deviceInfoSet);
    [DllImport("newdev.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool UpdateDriverForPlugAndPlayDevicesW(IntPtr hwndParent, string hardwareId, string fullInfPath, int installFlags, [MarshalAs(UnmanagedType.Bool)] out bool rebootRequired);

    static Exception Failure(string call)
    {
        int error = Marshal.GetLastWin32Error();
        return new InvalidOperationException(call + " failed: Win32 error " + error + " (" + new Win32Exception(error).Message + ")");
    }

    static void Check(bool ok, string call)
    {
        if (!ok) { throw Failure(call); }
    }

    static SP_DEVINFO_DATA NewData()
    {
        SP_DEVINFO_DATA data = new SP_DEVINFO_DATA();
        data.cbSize = Marshal.SizeOf(typeof(SP_DEVINFO_DATA));
        return data;
    }

    static void Require64Bit()
    {
        if (IntPtr.Size != 8) { throw new InvalidOperationException("the process is 32-bit: UpdateDriverForPlugAndPlayDevices refuses from WOW64, run the 64-bit powershell.exe"); }
    }

    // What devcon install <inf> *MSLOOP does: the class of the INF, a device info of that class with a generated id, its hardware id, DIF_REGISTERDEVICE, then the driver of the INF.
    // Whatever fails after the device was registered, the device is removed before the error goes out, so nothing is left.
    public static void Install(string inf)
    {
        Require64Bit();
        Guid classGuid = new Guid();
        StringBuilder className = new StringBuilder(64);
        int needed;
        Check(SetupDiGetINFClassW(inf, ref classGuid, className, className.Capacity, out needed), "SetupDiGetINFClass(" + inf + ")");
        IntPtr set = SetupDiCreateDeviceInfoList(ref classGuid, IntPtr.Zero);
        if (set == InvalidHandle) { throw Failure("SetupDiCreateDeviceInfoList"); }
        SP_DEVINFO_DATA data = NewData();
        bool registered = false;
        try
        {
            Check(SetupDiCreateDeviceInfoW(set, className.ToString(), ref classGuid, null, IntPtr.Zero, DICD_GENERATE_ID, ref data), "SetupDiCreateDeviceInfo(" + className + ")");
            byte[] ids = Encoding.Unicode.GetBytes(HardwareId + "\0\0");
            Check(SetupDiSetDeviceRegistryPropertyW(set, ref data, SPDRP_HARDWAREID, ids, ids.Length), "SetupDiSetDeviceRegistryProperty(SPDRP_HARDWAREID)");
            Check(SetupDiCallClassInstaller(DIF_REGISTERDEVICE, set, ref data), "SetupDiCallClassInstaller(DIF_REGISTERDEVICE)");
            registered = true;
            bool reboot;
            Check(UpdateDriverForPlugAndPlayDevicesW(IntPtr.Zero, HardwareId, inf, INSTALLFLAG_FORCE, out reboot), "UpdateDriverForPlugAndPlayDevices(" + HardwareId + ", " + inf + ")");
            Console.WriteLine("installed " + HardwareId + " from " + inf + (reboot ? " (a reboot is requested; the adapter works without one)" : ""));
        }
        catch
        {
            if (registered) { SetupDiCallClassInstaller(DIF_REMOVE, set, ref data); }
            throw;
        }
        finally
        {
            SetupDiDestroyDeviceInfoList(set);
        }
    }

    static bool HasHardwareId(IntPtr set, ref SP_DEVINFO_DATA data)
    {
        int type;
        int required;
        SetupDiGetDeviceRegistryPropertyW(set, ref data, SPDRP_HARDWAREID, out type, null, 0, out required);
        if (Marshal.GetLastWin32Error() != ERROR_INSUFFICIENT_BUFFER || required <= 0) { return false; }
        byte[] buffer = new byte[required];
        if (!SetupDiGetDeviceRegistryPropertyW(set, ref data, SPDRP_HARDWAREID, out type, buffer, buffer.Length, out required)) { return false; }
        foreach (string id in Encoding.Unicode.GetString(buffer, 0, required).Split(new char[] { (char)0 }, StringSplitOptions.RemoveEmptyEntries))
        {
            if (string.Equals(id, HardwareId, StringComparison.OrdinalIgnoreCase)) { return true; }
        }
        return false;
    }

    // The present devices of class Net that have the hardware id; with remove they are removed (DIF_REMOVE), as devcon remove does. Returns how many there are.
    static int Visit(bool remove)
    {
        Guid net = NetClass;
        IntPtr set = SetupDiGetClassDevsW(ref net, null, IntPtr.Zero, DIGCF_PRESENT);
        if (set == InvalidHandle) { throw Failure("SetupDiGetClassDevs(Net)"); }
        int found = 0;
        string failed = "";
        try
        {
            for (int index = 0; ; index++)
            {
                SP_DEVINFO_DATA data = NewData();
                if (!SetupDiEnumDeviceInfo(set, index, ref data))
                {
                    if (Marshal.GetLastWin32Error() == ERROR_NO_MORE_ITEMS) { break; }
                    throw Failure("SetupDiEnumDeviceInfo(" + index + ")");
                }
                if (!HasHardwareId(set, ref data)) { continue; }
                found++;
                if (remove && !SetupDiCallClassInstaller(DIF_REMOVE, set, ref data)) { failed += " " + Failure("SetupDiCallClassInstaller(DIF_REMOVE)").Message + ";"; }
            }
        }
        finally
        {
            SetupDiDestroyDeviceInfoList(set);
        }
        if (failed.Length > 0) { throw new InvalidOperationException("devices with hardware id " + HardwareId + " not removed:" + failed); }
        return found;
    }

    public static int Count() { return Visit(false); }

    public static void Remove() { Console.WriteLine("removed " + Visit(true) + " device(s) with hardware id " + HardwareId); }
}
"""


def loopback_script(call: str) -> str:
    """The PowerShell that compiles ``LOOPBACK_CSHARP`` and runs ``call`` (one static method of ``LabLoopback``). The source holds no single quote: it goes in a literal here-string."""
    assert "'" not in LOOPBACK_CSHARP
    return "Add-Type -TypeDefinition @'\n" + LOOPBACK_CSHARP.strip("\n") + "\n'@\n" + call


def install_loopback_adapter(inf: str) -> None:
    """The Microsoft KM-TEST Loopback adapter made from ``inf``, as ``devcon install <inf> *MSLOOP`` makes it. A reboot request is not an error (the adapter works without one). Anything else is a ``LabError``
    with what the script printed; a device the script registered before it failed is removed by the script."""
    done = powershell(loopback_script("[LabLoopback]::Install('%s')" % inf.replace("'", "''")), check=False, timeout=300)
    if done.returncode != 0:
        raise LabError("installing %s from %s exited %d: %s %s" % (LOOPBACK_HARDWARE_ID, inf, done.returncode, done.stdout.strip(), done.stderr.strip()))


def remove_loopback_adapters() -> None:
    """Every present device with the hardware id of the loopback adapter removed, as ``devcon remove *MSLOOP`` does; the failure is not raised (the teardown is called twice and must not stop)."""
    powershell(loopback_script("[LabLoopback]::Remove()"), check=False, timeout=300)


#: What the Windows lab does not make, and why: configuration -> (why, what that costs). The probe and the tests of the matrix read it to say "not here" with the reason, never to skip silently.
WINDOWS_WHY_OS: Dict[str, Tuple[str, str]] = {
    "direct IPv6 only": (
        "The runner's own IPv4 stays: an address added to the runner's adapter took it off the network (ci/required-suites.json, runs 43314251547 and 43334169682), and removing its IPv4 "
        "would do the same. The software loopback takes no address, so the only adapter the lab can own is the loopback adapter, and the runner keeps its own road beside it.",
        "No Windows leg proves a client that has no IPv4 at all; the Linux leg (ds-cli6) is the only one."),
    "home with NAT44": (
        "There are no network namespaces: every connection of the lab is local, on the one adapter, so no router stands between the browser and the sites and no address is translated.",
        "The echo sees the address the browser chose, never a translated one; the NAT44 behaviour is proved on Linux only."),
    "dual-stack network that filters UDP": (
        "No namespaces and no router to drop a forwarded datagram: a local connection is never forwarded, and a host firewall rule on the one adapter would also cut the lab's own DNS.",
        "The cells that need UDP dropped are Linux only."),
    "proxies with an exit of their own, reached from a home": (
        "There is one adapter and no second network: a proxy of the lab listens on an address of that adapter and a connection it opens to a site leaves from the adapter's own address, which is "
        "also the browser's, so a connection that bypasses the proxy cannot be told from one that went through it by its source.",
        "The leak of context A past its proxy is measured on Linux only (ds-pxa and its exit)."),
    "browser with a proxy and no direct road": (
        "The browser shares the one adapter with the sites, so it has a direct road to everything the adapter holds; there is no namespace whose routes lead only to the proxies.",
        "A leak past the proxy cannot be measured by a missing road on Windows; the Linux leg (ds-clipx) measures it."),
    # TODO(75): an isolated Windows lab (a machine or a network of its own) where the client holds only its own addresses.
    "a machine whose host addresses are only its own": (
        "The one adapter of the Windows lab holds every address of the lab (the sites, the DNS, the services, the legs of the home and the exit of its router, ``windows_addresses``) and the runner keeps its own: a retail Firefox "
        "that the page lets gather lists every address of the machine as a host candidate (run 49061443448: 11 IPv4 and 7 IPv6 of the lab, besides the runner's), so there is no \"home\" of the cell to compare them with.",
        "The host candidates that a page reads once it has the permission are compared on Linux only (e1-permission)."),
}


def proxy_exits(router_label: str, label: str = DUAL_STACK) -> Tuple[str, ...]:
    """The addresses the proxies of the router ``router_label`` (``px``, or ``CONTEXT_PROXY``) leave from towards the sites, for the families of the home ``label``, IPv4 first: the WAN legs of that router (``Router.wan4``,
    ``Router.wan6``), the same addresses a site reads on Linux, where the namespace of the proxies holds them. On Windows the adapter holds them too (``windows_addresses``) and the proxies are given them as their
    ``--declared-exits``, so a connection that crossed a proxy reaches the sites from an address of its own and never from the exit of the home the direct client has."""
    families = client(label).families
    wan = router(router_label)
    return tuple(leg.client for family, leg in ((4, wan.wan4), (6, wan.wan6)) if leg is not None and family in families)


def windows_addresses(label: str = DUAL_STACK) -> List[Tuple[str, int]]:
    """Every address of the Windows adapter, with its prefix length, for the home ``label`` (the dual-stack home by default; ``cli4``, the home with IPv4 only, gives the cell ``direct-cli4``): the sites and the DNS,
    the addresses of the services (``_dualstack_services.addresses_to_hold``), the home's own addresses (its LAN legs, with their prefix) and the exit of its router (the public IPv4 address its NAT44 would
    show) and the exits of the two namespaces of proxies (``proxy_exits``: an address of their own for each family of the home, other than the exit of the home). The lab's addresses are hosts (/32, /128). A home with no IPv6 leg holds no IPv6 address at all: neither the site's nor the DNS's nor a service's."""
    home = client(label)
    families = home.families
    out: List[Tuple[str, int]] = [(SITE4, 32), (DNS4, 32)] + ([(SITE6, 128), (DNS6, 128)] if 6 in families else [])
    out += [(address, 32 if family == 4 else 128) for family, address in held_addresses(families)]
    out += [(address, 32) for address in GATEWAY_ADDRESSES]
    out += [(leg.client, leg.prefix) for leg in (home.v4, home.v6) if leg is not None]
    wan = router(home.router).wan4 if home.router is not None else None
    if wan is not None:
        out.append((wan.client, 32))
    for router_label in ("px", CONTEXT_PROXY):
        out += [(address, 32 if ipaddress.ip_address(address).version == 4 else 128) for address in proxy_exits(router_label, label)]
    return list(dict.fromkeys(out))


#: What the system says of the IPv6 addresses of its adapters, as ``ipv6_adapters`` reads it: one object for each network interface (the name, the type, the operational status) with the IPv6 addresses it holds.
#: The same view of the machine as Firefox's: ``netwerk/system/win32/nsNotifyAddrListener.cpp`` walks the adapters, and an adapter that is up, is not the software loopback, and holds an IPv6 address that is neither
#: link-local nor loopback makes the network an IPv6 one.
IPV6_ADAPTERS_SCRIPT = (
    "$rows = foreach ($n in [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) { "
    "$v6 = @($n.GetIPProperties().UnicastAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetworkV6' } | ForEach-Object { [string]$_.Address.IPAddressToString }); "
    "[pscustomobject]@{ name = [string]$n.Name; type = [string]$n.NetworkInterfaceType; status = [string]$n.OperationalStatus; addresses = $v6 } }; "
    "ConvertTo-Json -Compress -Depth 4 -InputObject @($rows)")
#: The type and the status the lab reads as the software loopback and as an adapter that is up (``NetworkInterfaceType.Loopback``, ``OperationalStatus.Up``).
ADAPTER_LOOPBACK_TYPE, ADAPTER_UP_STATUS = "Loopback", "Up"


def ipv6_adapters() -> List[Dict[str, Any]]:
    """The adapters of this machine with their IPv6 addresses, as the system lists them now (``IPV6_ADAPTERS_SCRIPT``): ``name``, ``type``, ``status``, ``addresses`` (a list of text)."""
    text = powershell(IPV6_ADAPTERS_SCRIPT).stdout.strip()
    if not text:
        return []
    parsed = json.loads(text)
    rows = [parsed] if isinstance(parsed, dict) else list(parsed)
    for row in rows:
        listed = row.get("addresses")
        row["addresses"] = [] if listed is None else [listed] if isinstance(listed, str) else list(listed)
    return rows


def non_local_ipv6(adapters: Sequence[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """``(adapter, address)`` for each IPv6 address that makes the network an IPv6 one for Firefox on Windows: on an adapter that is up and is not the software loopback, an address that is neither link-local
    nor loopback (the criterion of ``netwerk/system/win32/nsNotifyAddrListener.cpp``, the one of the head of this module)."""
    found: List[Tuple[str, str]] = []
    for adapter in adapters:
        if adapter.get("status") != ADAPTER_UP_STATUS or adapter.get("type") == ADAPTER_LOOPBACK_TYPE:
            continue
        for text in adapter.get("addresses") or []:
            address = ipaddress.ip_address(str(text).split("%", 1)[0])
            if address.version == 6 and not (address.is_link_local or address.is_loopback):
                found.append((str(adapter.get("name")), str(address)))
    return found


def mask_ipv6(address: str) -> str:
    """An IPv6 address with all but its first two groups hidden (``2001:db8:x:x:x:x:x:x``): a report never carries a whole address of a machine."""
    groups = ipaddress.ip_address(address).exploded.split(":")
    return ":".join([format(int(g, 16), "x") for g in groups[:2]] + ["x"] * 6)


def ipv4_only_problem(adapters: Sequence[Dict[str, Any]]) -> Optional[str]:
    """None when no adapter that is up and is not the loopback holds an IPv6 address that is not link-local (the network is IPv4 only for Firefox on Windows), else the text that says where, what, how to correct it and the
    rule, with each address masked (``mask_ipv6``)."""
    found = non_local_ipv6(adapters)
    if not found:
        return None
    return ("the lab is not IPv4-only (tests/_dualstack_lab.py, WindowsLab.check_ipv4_only): %s; "
            "to fix: take the IPv6 address off the adapter, or run the cell on a machine whose adapters that are up hold no IPv6 address but a link-local one; "
            "the rule: Firefox on Windows reads an adapter that is up, is not the loopback and has an IPv6 address that is not link-local as a network with IPv6 (netwerk/system/win32/nsNotifyAddrListener.cpp), "
            "so on this machine the cell direct-cli4 would be a client with IPv6 that the lab calls a client without it"
            % "; ".join("the adapter %r is up, is not the loopback, and holds the IPv6 address %s" % (name, mask_ipv6(address)) for name, address in found))


#: The command that lists the request queues of the kernel's HTTP service (http.sys) with their process ids and registered URLs.
NETSH_REQUEST_QUEUES = ["netsh", "http", "show", "servicestate", "view=requestq", "verbose=yes"]
#: The processes that are never stopped as a holder: 0 (idle) and 4 (System, the kernel itself: its HTTP service is what holds the registration for the process that made it).
UNSTOPPABLE_PIDS = (0, 4)
#: The runner's own agents (image names without .exe), which run the job and are never stopped as a holder.
RUNNER_AGENTS = ("Runner.Listener", "Runner.Worker", "hosted-compute-agent", "provisioner")
#: The IIS services behind ``HTTP://*:80/`` of a pool with no worker process (the request queue lists no process id: nothing but the service that made the registration holds it), in the order they are
#: stopped: the site service first, the one it depends on after it and only when the port is still held (stopping ``WAS`` stops every service that depends on it).
WEB_SERVICES = ("W3SVC", "WAS")
#: How long a service is given to reach ``Stopped`` (the limit of the wait on its state, never a fixed pause).
SERVICE_STOP_SECONDS = 60.0
#: The variable that names the folder of the report of a part (``_dualstack_matrix.REPORT_VARIABLE``): the netsh text read by ``_free_http_port`` is written there when it is set.
REPORT_DIR_VARIABLE = "DUALSTACK_REPORT_DIR"
_URL_PORT = re.compile(r"^[a-z]+://(?:\[[^\]]*\]|[^:/]*):(\d+)(?:/|$)", re.IGNORECASE)
_QUEUE_NAME = re.compile(r"request queue name:", re.IGNORECASE)
_QUEUE_NAME_VALUE = re.compile(r"request queue name:[ \t]*(.*?)(?=\s+(?:Properties|Version|State|Registered URLs|Process IDs|Number of [a-z ]+):|$)", re.IGNORECASE | re.MULTILINE)
_PROCESS_IDS = re.compile(r"process ids\s*:((?:\s+\d+(?=\s|$))*)", re.IGNORECASE)
_REGISTERED_URLS = re.compile(r"registered urls\s*:((?:\s+[a-z][a-z0-9+.-]*://\S+)*)", re.IGNORECASE)


@dataclass(frozen=True)
class RequestQueue:
    """One request queue of http.sys as ``netsh http show servicestate view=requestq`` lists it: its name, the processes attached to it, the URLs registered on it and the text of its block as netsh
    printed it."""

    name: str
    pids: Tuple[int, ...]
    urls: Tuple[str, ...]
    raw: str = field(default="", compare=False)

    def raw_lines_without_urls_off(self, port: int) -> List[str]:
        """The lines of the block as netsh printed them (stripped), without the registered URLs of another port: the format as it is, and no URL that is not the holder's."""
        out = []
        for part in self.raw.splitlines():
            part = part.strip()
            match = _URL_PORT.match(part)
            if part and (match is None or int(match.group(1)) == port):
                out.append(part)
        return out

    def urls_on(self, port: int) -> Tuple[str, ...]:
        """The registered URLs whose port is ``port`` (``HTTP://+:80/``, ``HTTP://*:80/x``, ``HTTP://host:80/``; not 8080)."""
        found = []
        for url in self.urls:
            match = _URL_PORT.match(url)
            if match is not None and int(match.group(1)) == port:
                found.append(url)
        return tuple(found)


def parse_request_queues(text: str) -> List[RequestQueue]:
    """The request queues in the text of ``netsh http show servicestate view=requestq verbose=yes``, read by their labels and not by their lines (so the text as netsh prints it, one item to a line, and
    the same text with its lines joined by spaces, as the refusal of a run printed it, read the same): each queue starts at a ``Request queue name:`` label and goes to the next one; the integers after
    ``Process IDs:`` and the ``scheme://...`` words after ``Registered URLs:`` of the block belong to it; the block is kept as netsh printed it (its blank lines dropped)."""
    begins: List[int] = []
    for match in _QUEUE_NAME.finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        begins.append(line_start if not text[line_start:match.start()].strip() else match.start())
    queues: List[RequestQueue] = []
    for index, begin in enumerate(begins):
        block = text[begin:begins[index + 1] if index + 1 < len(begins) else len(text)]
        name = _QUEUE_NAME_VALUE.search(block)
        pids = [int(word) for found in _PROCESS_IDS.finditer(block) for word in found.group(1).split()]
        urls = [word for found in _REGISTERED_URLS.finditer(block) for word in found.group(1).split()]
        queues.append(RequestQueue(name.group(1).strip() if name else "", tuple(pids), tuple(urls), "\n".join(line.rstrip() for line in block.splitlines() if line.strip())))
    return queues


def queues_holding(queues: Sequence[RequestQueue], port: int) -> List[RequestQueue]:
    """The queues with a registered URL on ``port``: the registrations that make http.sys listen on the wildcard of that port, which a bind to one address of it is refused for (WinError 10013)."""
    return [queue_ for queue_ in queues if queue_.urls_on(port)]


def netsh_request_queues() -> str:
    """The text netsh prints for the request queues of http.sys (empty when netsh says nothing)."""
    return run(NETSH_REQUEST_QUEUES, check=False, timeout=60).stdout


#: The blocks of UDP ports Windows keeps reserved, one command per family: no bind of port 0 gets one of them. The blocks change while the machine runs.
NETSH_KEPT_PORTS = tuple(["netsh", "int", family, "show", "excludedportrange", "protocol=udp"] for family in ("ipv4", "ipv6"))


def fused_port_blocks(blocks: Sequence[Sequence[int]]) -> List[List[int]]:
    """``[first, last]`` blocks, sorted, with those that touch or overlap made one."""
    out: List[List[int]] = []
    for first, last in sorted((int(a), int(b)) for a, b in blocks):
        if out and first <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], last)
        else:
            out.append([first, last])
    return out


def parse_kept_ports(text: str) -> List[List[int]]:
    """The blocks of the table netsh prints for ``show excludedportrange`` (``[first, last]``, fused). Only the line of dashes of the table and the digits at the start of a line are read, so the language of Windows does not
    matter. A table with no row is no block; a text with no table is a ``LabError`` with what netsh said."""
    if not re.search(r"(?m)^-{3,}[ \t]+-{3,}", text):
        raise LabError("netsh printed no table of the excluded port ranges: %r" % text.strip())
    return fused_port_blocks(re.findall(r"(?m)^[ \t]*(\d+)[ \t]+(\d+)", text))


def kept_udp_ports() -> List[List[int]]:
    """The blocks of UDP ports the system keeps now, of the two families, fused; none outside Windows. A netsh that fails or prints no table is a ``LabError``, never an empty list."""
    if sys.platform != "win32":
        return []
    return fused_port_blocks([block for argv in NETSH_KEPT_PORTS for block in parse_kept_ports(run(argv, timeout=60).stdout)])


def services_of_pid(pid: int) -> List[str]:
    """The names of the Windows services hosted by process ``pid`` (Win32_Service ProcessId): empty when it is not a service."""
    out = powershell("Get-CimInstance -ClassName Win32_Service -Filter 'ProcessId = %d' | ForEach-Object { $_.Name }" % pid, check=False).stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def stop_service(name: str) -> None:
    """Stops service ``name`` (and the services that depend on it); returns when it is stopped (``Stop-Service`` waits for it)."""
    powershell("Stop-Service -Name '%s' -Force" % name)


def stop_service_and_wait(name: str, seconds: float = SERVICE_STOP_SECONDS) -> str:
    """Stops service ``name`` and the services that depend on it, and waits for its STATE, never a fixed pause, under ONE limit of ``seconds`` for all of it. Returns ``"not installed"`` for a service
    the machine does not have, ``"stopped"`` for one that is stopped (it was, or it is now).

    One loop led by the states. Each turn reads the service and its dependents again: a service in a ``*Pending`` state is waited for until that state ends (it accepts no request there), else the
    first one that is not ``Stopped`` (the dependents before the service) is asked to stop and waited for. A request that is refused is asked again in the next turn. Each wait is ``WaitForStatus``
    over at most one second, so that a state that ends somewhere else (a start that fails) is read again. A service that is not ``Stopped`` when the limit ends is a ``LabError`` with its state, the
    state of every dependent and the last failure."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise LabError("the name of a service to stop is a plain name, not %r" % name)
    script = (
        "$limit = [TimeSpan]::FromSeconds(%d); $clock = [System.Diagnostics.Stopwatch]::StartNew(); $last = 'none'; "
        "$ends = @{ StartPending = 'Running'; ContinuePending = 'Running'; PausePending = 'Paused'; StopPending = 'Stopped' }; "
        "function Read-Failure($failed) { $e = $failed.Exception; $text = $e.Message; while ($null -ne $e.InnerException) { $e = $e.InnerException; $text = $text + ' <- ' + $e.Message }; $text -replace '\\s+', ' ' }; "
        "while ($true) { "
        "$service = Get-Service -Name '%s' -ErrorAction SilentlyContinue; "
        "if ($null -eq $service) { 'not installed'; break }; "
        "$all = @($service.DependentServices) + @($service); "
        "foreach ($one in $all) { $one.Refresh() }; "
        "if ([string]$service.Status -eq 'Stopped') { 'Stopped'; break }; "
        "$left = $limit - $clock.Elapsed; "
        "if ($left -le [TimeSpan]::Zero) { "
        "$states = @($service.DependentServices | ForEach-Object { $_.Name + '=' + [string]$_.Status }) -join ', '; "
        "[string]$service.Status + ' (dependents: ' + $(if ($states) { $states } else { 'none' }) + '; last failure: ' + $last + ')'; break }; "
        "$slice = [TimeSpan]::FromSeconds([Math]::Min(1.0, $left.TotalSeconds)); "
        "$pending = @($all | Where-Object { $ends.ContainsKey([string]$_.Status) }); "
        "if ($pending.Count -gt 0) { $target = $pending[0]; "
        "try { $target.WaitForStatus($ends[[string]$target.Status], $slice) } catch [System.ServiceProcess.TimeoutException] { } catch { $last = 'wait of ' + $target.Name + ': ' + (Read-Failure $_) } } "
        "else { $target = @($all | Where-Object { [string]$_.Status -ne 'Stopped' })[0]; "
        "try { $target.Stop() } catch { $last = 'stop of ' + $target.Name + ': ' + (Read-Failure $_) }; "
        "try { $target.WaitForStatus('Stopped', $slice) } catch [System.ServiceProcess.TimeoutException] { } catch { $last = 'wait of ' + $target.Name + ': ' + (Read-Failure $_) } } }" % (int(seconds), name))
    answer = powershell(script, timeout=seconds * 3 + 60).stdout.strip().splitlines()
    state = answer[-1].strip() if answer else ""
    if state == "not installed":
        return state
    if state == "Stopped":
        return "stopped"
    raise LabError("service %s is not Stopped %.0f s after it was asked to stop: the state read last is %r (tests/_dualstack_lab.py, stop_service_and_wait)" % (name, seconds, state or "nothing"))


def ancestor_pids() -> set:
    """The pid of this process and of every ancestor of it (the whole parent chain, read with psutil)."""
    import psutil

    found = {os.getpid()}
    try:
        found.update(parent.pid for parent in psutil.Process().parents())
    except psutil.Error:
        found.add(os.getppid())
    return found


def is_runner_agent(pid: int) -> bool:
    """True when the image of process ``pid`` is one of ``RUNNER_AGENTS``."""
    name = process_name(str(pid)).lower()
    return name.removesuffix(".exe") in {agent.lower() for agent in RUNNER_AGENTS}


def stop_process(pid: int) -> None:
    """Stops process ``pid`` and returns when it has ended."""
    powershell("Stop-Process -Id %d -Force; Wait-Process -Id %d -ErrorAction SilentlyContinue" % (pid, pid))


def http_port_target(families: Sequence[int]) -> Tuple[List[str], int]:
    """``(the addresses, the port)`` of the portal server of ``families`` (the families of the lab, ``_dualstack_services`` plan): the services of the lab whose TCP port is below 1024 and fixed (the portal server and the plain
    listener at the echoes, ``plan.echo_plain``, which listens on the same port 80) are held by http.sys at that port, and the portal addresses are the ones the lab checks. The addresses are those the lab holds: a lab of a home
    with IPv4 only binds and checks no IPv6 address."""
    try:
        import _dualstack_services as services

        plan = services.default_plan(families=families)
        return list(plan.portal), plan.portal_port
    except (ImportError, AttributeError, ValueError, RuntimeError) as failure:
        raise LabError("the address and the port of the portal server: %s: %s" % (type(failure).__name__, failure)) from failure


def port_refusals(addresses: Sequence[str], port: int) -> List[str]:
    """``address: refusal`` for each address a TCP socket cannot be bound to at ``port`` (the sockets are closed at once); empty when the port is free on all of them."""
    out: List[str] = []
    for address in addresses:
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            if family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.bind((address, port))
        except OSError as failure:
            out.append("%s: %s" % (address, failure))
        finally:
            sock.close()
    return out


class WindowsLab:
    """One KM-TEST loopback adapter with the lab's addresses, and a name-resolution policy rule for the root of the name space (every name goes to the lab's DNS, but ``RUNNER_NAMES``). ``online`` (optional) is the probe's check that the runner is still on the
    network, returning ``(reachable, detail)``; ``checks`` is the record of it after each step (empty without one). ``label`` is the home the adapter stands for (the dual-stack one by default): the families of that home
    are the families of the lab, and a lab of the home ``cli4`` holds IPv4 addresses only and is read back as IPv4-only (``check_ipv4_only``)."""

    def __init__(self, online: Optional[Callable[[], Tuple[bool, str]]] = None, label: str = DUAL_STACK) -> None:
        self.online = online
        self.label = label
        self.families = client(label).families
        self.checks: List[Dict[str, Any]] = []
        self.nrpt_rule: Optional[str] = None
        self.nrpt_exceptions: Optional[str] = None
        #: The record of the DNS Client service as ``_raise_dns_client`` left it (``dns_client_reading``: ``service``, ``pid``, ``services``, ``before``, ``class``, ``error``); None until the build made it.
        self.dns_client: Optional[Dict[str, Any]] = None
        self.adapter_made = False
        #: Each holder of the portal's port the lab stopped (``_free_http_port``): the record of it, in ``state()``.
        self.freed: List[str] = []
        #: Each holder the lab would not stop (a process that runs the job, a system process) and why: named in the refusal.
        self.kept: List[str] = []

    def check_online(self, after: str) -> None:
        if self.online is None:
            return
        ok, detail = self.online()
        self.checks.append({"after": after, "online": ok, "detail": detail})
        if not ok:
            raise LabError("the runner is off the network after %s (%s)" % (after, detail))

    def build(self) -> None:
        if sys.platform != "win32":
            raise LabError("the Windows lab runs on Windows")
        import ctypes

        if not ctypes.windll.shell32.IsUserAnAdmin():
            raise LabError("the Windows lab needs an administrator (a device is installed, the policy rule is machine-wide)")
        self.check_online("start")
        inf = os.path.join(os.environ.get("windir", r"C:\Windows"), "inf", "netloop.inf")
        self.teardown()
        install_loopback_adapter(inf)
        self.adapter_made = True
        self._wait_for_adapter()
        self.check_online("the adapter was made")
        self._addresses()
        self.check_online("the addresses were added")
        self._free_http_port()
        self.check_online("the port of the portal server was freed")
        self._nrpt()
        self.check_online("the name-resolution rule was added")
        self._raise_dns_client()
        self.check_online("the DNS Client service was raised")
        if 6 not in self.families:
            self.check_ipv4_only()

    def check_ipv4_only(self) -> None:
        """The precondition of a lab with no IPv6, measured from the system and never skipped: no adapter that is up and is not the loopback holds an IPv6 address that is not link-local (``ipv4_only_problem``,
        the criterion of Firefox on Windows). Where one does, the lab is not built: ``LabError`` with the text of the problem, each address masked."""
        problem = ipv4_only_problem(ipv6_adapters())
        if problem is not None:
            raise LabError(problem)

    def _save_netsh(self, when: str, text: str) -> None:
        """The text of netsh as it was printed, ``netsh-requestq-<when>.txt`` in the folder of the report of the part (``DUALSTACK_REPORT_DIR``, uploaded with it), ``netsh-requestq-<when>-<home>.txt`` for the lab of a home that is
        not the dual-stack one (a part that builds two labs keeps the text of each); nothing is written when the variable is not set, and a folder that cannot be written is said on stderr and does not stop the build."""
        folder = os.environ.get(REPORT_DIR_VARIABLE)
        if not folder:
            return
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            with open(Path(folder) / ("netsh-requestq-%s%s.txt" % (when, "" if self.label == DUAL_STACK else "-" + self.label)), "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        except OSError as failure:
            print("the lab could not save the netsh text (%s) in %s: %s" % (when, folder, failure), file=sys.stderr, flush=True)

    def _free_http_port(self) -> None:
        """The port of the portal server (80) must be bindable on the lab's addresses before the services bind it. On a runner the kernel's HTTP service (http.sys) can hold a URL registration on
        port 80 for some process (IIS, a service of the image): its sockets show as the System process listening on the wildcard, and a bind to one address is refused (WinError 10013). The
        request queues with a URL on that port are read from netsh. A queue with processes attached is stopped through the service that hosts each process (the process, when it is no service); a queue
        with NO process attached (an IIS pool with no worker: ``DefaultAppPool`` on ``HTTP://*:80/``) is held by the web services themselves: W3SVC is stopped and netsh is read again, and WAS is stopped only when a queue
        with no process still holds the port. Stopping WAS stops the services that depend on it too, which do not hold the port (job 160534992576: the stop of WAS was refused because ``NetPipeActivator``,
        which depends on it, could not be stopped within the limit; why is not known). Each stop is waited for by the state of the service.
        Then netsh is read again and must show no URL on the port, else the lab stops (``LabError``) with the whole text of netsh; then a bind must work. A process that runs the job (this one, any
        ancestor of it, a runner agent) or the System process is never stopped; a shared svchost is stopped through its services, because the registration belongs to the process. The text of netsh,
        before and after, is saved in the folder of the report."""
        addresses, port = http_port_target(self.families)
        own = ancestor_pids()
        before = netsh_request_queues()
        self._save_netsh("before", before)
        for queue_ in queues_holding(parse_request_queues(before), port):
            urls = ", ".join(queue_.urls_on(port))
            if not queue_.pids:
                for name in WEB_SERVICES:
                    state = stop_service_and_wait(name)
                    self.freed.append("service %s %s (request queue %s, %s, no process attached)" % (name, state, queue_.name, urls))
                    if all(left.pids for left in queues_holding(parse_request_queues(netsh_request_queues()), port)):
                        break
                continue
            for pid in queue_.pids:
                if pid in UNSTOPPABLE_PIDS or pid in own or is_runner_agent(pid):
                    why = "the System process" if pid in UNSTOPPABLE_PIDS else "an ancestor of the lab process" if pid in own else "a runner agent"
                    self.kept.append("process %d %s (request queue %s, %s) is %s and is not stopped" % (pid, process_name(str(pid)), queue_.name, urls, why))
                    continue
                services = services_of_pid(pid)
                for name in services:
                    stop_service(name)
                    self.freed.append("service %s (pid %d, request queue %s, %s)" % (name, pid, queue_.name, urls))
                if not services:
                    stop_process(pid)
                    self.freed.append("process %d (request queue %s, %s)" % (pid, queue_.name, urls))
        for line in self.freed:
            print("the lab stopped the holder of port %d: %s" % (port, line), file=sys.stderr, flush=True)
        after = netsh_request_queues()
        self._save_netsh("after", after)
        left = queues_holding(parse_request_queues(after), port)
        if left:
            raise LabError(
                "the lab was not built, no finding about ours: http.sys still has a URL registered on port %d after the holders were stopped (tests/_dualstack_lab.py, WindowsLab._free_http_port); "
                "queues left: %s; stopped before: %s; not stopped: %s; the text of `%s` read again, as netsh printed it:\n%s"
                % (port, ", ".join("%s: %s" % (q.name, ", ".join(q.urls_on(port))) for q in left), "; ".join(self.freed) or "nothing", "; ".join(self.kept) or "nothing", " ".join(NETSH_REQUEST_QUEUES), after))
        refused = port_refusals(addresses, port)
        if refused:
            raise LabError(
                "the lab was not built, no finding about ours: port %d cannot be bound on %s: %s (tests/_dualstack_lab.py, WindowsLab._free_http_port); stopped before: %s; "
                "not stopped: %s; http.sys request queues with a URL on port %d: none; sockets%s; "
                "to fix: stop the program or the service that holds port %d on the runner (netsh http show servicestate view=requestq verbose=yes names the process of each registration; "
                "the System process listening on the wildcard is http.sys itself); "
                "the rule: the lab owns port %d on its own addresses, because the portal host of the connectivity check is asked there, so the holder is stopped, never the portal moved to another port"
                % (port, ", ".join(addresses), "; ".join(refused), "; ".join(self.freed) or "nothing", "; ".join(self.kept) or "nothing", port, who_holds(port), port, port))

    def _wait_for_adapter(self, seconds: float = 120.0) -> None:
        script = ("$a = Get-NetAdapter | Where-Object { $_.InterfaceDescription -like '%s*' } | Select-Object -First 1; "
                  "if ($a) { Rename-NetAdapter -Name $a.Name -NewName '%s' -ErrorAction SilentlyContinue; "
                  "Get-NetAdapter -Name '%s' | ForEach-Object { [string]$_.Status } }" % (ADAPTER_DESCRIPTION, ADAPTER_ALIAS, ADAPTER_ALIAS))
        seen: List[str] = []

        def up() -> bool:
            seen.append(powershell(script, check=False).stdout.strip())
            return seen[-1] == "Up"

        if not wait_until(up, seconds, lambda: time.sleep(1.0)):
            raise LabError("the adapter %r did not come up in %.0f s (last: %r)" % (ADAPTER_DESCRIPTION, seconds, seen[-1] if seen else ""))

    def _addresses(self, seconds: float = 120.0) -> None:
        wanted = windows_addresses(self.label)
        lines = ["Set-NetIPInterface -InterfaceAlias '%s' -AddressFamily IPv4 -Dhcp Disabled -DadTransmits 0" % ADAPTER_ALIAS,
                 "Set-NetIPInterface -InterfaceAlias '%s' -AddressFamily IPv6 -DadTransmits 0 -RouterDiscovery Disabled" % ADAPTER_ALIAS]
        for address, prefix in wanted:
            lines.append("New-NetIPAddress -InterfaceAlias '%s' -IPAddress '%s' -PrefixLength %d | Out-Null" % (ADAPTER_ALIAS, address, prefix))
        powershell("; ".join(lines))
        state: List[str] = []

        def preferred() -> bool:
            state.append(powershell("Get-NetIPAddress -InterfaceAlias '%s' | ForEach-Object { '{0} {1}' -f $_.IPAddress, [string]$_.AddressState }" % ADAPTER_ALIAS, check=False).stdout)
            held = set()
            for row in state[-1].splitlines():
                parts = row.split()
                if len(parts) == 2 and parts[1] == "Preferred":
                    held.add(str(ipaddress.ip_address(parts[0].split("%", 1)[0])))
            return all(str(ipaddress.ip_address(a)) in held for a, _ in wanted)

        if not wait_until(preferred, seconds, lambda: time.sleep(1.0)):
            raise LabError("the addresses of the adapter were not all preferred in %.0f s (last: %s)" % (seconds, state[-1] if state else ""))

    def _nrpt(self) -> None:
        # One rule for the root of the name space ("."): every name the system asks is sent to the lab's DNS (IPv4 address), which answers the names of the zone (the sites, the echo hosts, the connectivity
        # hosts of Firefox, the two production names of Mozilla that Nimbus needs) and refuses and logs every other. A name the browser asks that the lab does not know is therefore in the log of the lab's DNS
        # (the names detector reads it), and no name leaves for the internet by a path the rule did not cover. The only names that keep the resolvers of the runner are ``RUNNER_NAMES`` (the runner's own
        # services); the resolvers are read BEFORE the rule is added. The DNS client cache is cleared so nothing answered before the rule is served after it.
        exceptions = list(RUNNER_NAMES)
        resolvers: List[str] = []
        if exceptions:
            seen = powershell("@(Get-DnsClientServerAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -ne '%s' } | ForEach-Object { $_.ServerAddresses } | Select-Object -Unique) | ConvertTo-Json -Compress"
                              % ADAPTER_ALIAS).stdout.strip()
            parsed = json.loads(seen) if seen else []
            resolvers = [parsed] if isinstance(parsed, str) else list(parsed)
            if not resolvers:
                raise LabError("the runner names %s keep the resolvers of the runner, and the machine has none to give them" % ", ".join(exceptions))
        out = powershell("(Add-DnsClientNrptRule -Namespace '.' -NameServers '%s' -Comment '%s' -PassThru).Name" % (DNS4, NRPT_COMMENT)).stdout.strip()
        if not out:
            raise LabError("Add-DnsClientNrptRule returned no rule name")
        self.nrpt_rule = out.splitlines()[-1].strip()
        if exceptions:
            names = ",".join("'%s'" % n for n in exceptions)
            kept = powershell("(Add-DnsClientNrptRule -Namespace %s -NameServers %s -Comment '%s' -PassThru).Name"
                              % (names, ",".join("'%s'" % r for r in resolvers), NRPT_COMMENT)).stdout.strip()
            if not kept:
                raise LabError("Add-DnsClientNrptRule returned no rule name for the names of the runner")
            self.nrpt_exceptions = kept.splitlines()[-1].strip()
        powershell("Clear-DnsClientCache")

    def _raise_dns_client(self) -> None:
        """The process of the DNS Client service (``Dnscache``) is given the class ``DNS_CLIENT_CLASS``, and the class is read back from the system in a new object. Every name the browser asks goes ``getaddrinfo`` -> that
        service -> the lab's DNS (the rule of ``_nrpt``); the lab's DNS answers in under a millisecond and its servers are HIGH (``say_ready``), and the service is NORMAL: in the startup burst of the browser, with every vCPU
        busy with threads at priority 9 and 10, its ready threads did not run for 13 to 35 ms (e2e run 50238666671) and the AAAA answer reached Happy Eyeballs after its timer. The class is put back at the teardown
        (``teardown(dns_client=...)``) if the process is still the same. The browser is not touched. ``LabError`` when there is no process, the set failed, a run of PowerShell failed or the class read back is not the wanted one."""
        problem: Optional[str] = None
        try:
            self.dns_client = dns_client_reading()      # first a reading that sets nothing: the class before is kept at once, so that the teardown can put it back even if the call that raises it fails
            self.dns_client = dns_client_reading(DNS_CLIENT_CLASS)
        except Exception as failure:      # noqa: BLE001  the run of PowerShell failed, or printed no JSON: the lab is not built, with what was read until then
            problem = "the system failed: %s: %s" % (type(failure).__name__, failure)
        record = self.dns_client
        if problem is None and record is not None and (record["pid"] <= 0 or record.get("error") or record.get("class") != DNS_CLIENT_CLASS):
            problem = record.get("error") or "none"
        if problem is not None:
            pid = record["pid"] if record is not None else "unknown"
            raise LabError(
                "the lab was not built, no finding about ours: the process of the DNS Client service is not at the class %s (tests/_dualstack_lab.py, WindowsLab._raise_dns_client): service %s, pid %s%s, "
                "services in that process: %s, class before %s, class read back %s, error: %s; "
                "to fix: run the lab as an administrator on a machine where the service %s runs and its process can be given a priority class (Get-Process -Id <pid>).PriorityClass = '%s'; "
                "the rule: the DNS path of the client machine must answer within what the lab declares, so the process of the DNS Client service stands above the browser, as the servers of the lab do (say_ready)"
                % (DNS_CLIENT_CLASS, record.get("service") if record is not None else DNS_CLIENT_SERVICE, pid, " (no process)" if pid == 0 else "", ", ".join(record["services"]) if record is not None and record["services"] else "none",
                   record.get("before") if record is not None else None, record.get("class") if record is not None else None, " ".join(problem.split()), DNS_CLIENT_SERVICE, DNS_CLIENT_CLASS))

    def diagnose(self, names: Sequence[str]) -> Dict[str, Any]:
        """Resolve-DnsName of each name (A and AAAA) as Windows answers it, and the adapter as Windows lists it. Reported, never judged."""
        out: Dict[str, Any] = {}
        for name in names:
            for kind in ("A", "AAAA"):
                done = powershell("Resolve-DnsName -Name '%s' -Type %s -DnsOnly | Select-Object Name, Type, IPAddress | ConvertTo-Json -Compress" % (name, kind), check=False)
                out["%s %s" % (name, kind)] = (done.stdout.strip() or done.stderr.strip())[:400]
        out["adapter"] = powershell("Get-NetAdapter -Name '%s' | Format-List Name, InterfaceDescription, Status, InterfaceType | Out-String" % ADAPTER_ALIAS, check=False).stdout
        out["addresses"] = powershell("Get-NetIPAddress -InterfaceAlias '%s' | Format-Table IPAddress, PrefixLength, AddressState -AutoSize | Out-String" % ADAPTER_ALIAS, check=False).stdout
        return out

    def dns_proof(self, name: str = NAMES["dual"]) -> str:
        """What this Windows says about ``name`` once the rule of ``_nrpt`` is in and the lab's DNS answers: the rule as the system lists it, then Resolve-DnsName of ``name`` for A and for AAAA. The text is printed by the
        job, never judged: a reading that fails puts its error in the text and the next one goes on. These are questions of the diagnosis, not of a run: the caller marks the log of the lab's DNS after them, and the
        cache of the DNS client is cleared again at the end, so no browser finds ``name`` in it because of them."""
        rule = self.nrpt_rule
        readings = [("NRPT rule %s" % rule, "Get-DnsClientNrptRule -Name '%s' | Format-List Name, Namespace, NameServers | Out-String" % rule if rule else "throw 'no rule was added'")]
        readings += [("%s %s" % (name, kind), "Resolve-DnsName -Name '%s' -Type %s -DnsOnly | Select-Object Name, Type, IPAddress | ConvertTo-Json -Compress" % (name, kind)) for kind in ("A", "AAAA")]
        parts: List[str] = []
        try:
            for title, script in readings:
                try:
                    done = powershell(script, check=False)
                    text = done.stdout.strip() or "(no output) " + done.stderr.strip()
                except Exception as failure:      # noqa: BLE001  a reading that cannot be made is said, never a stop
                    text = "error: %s: %s" % (type(failure).__name__, failure)
                parts.append("%s: %s" % (title, text[:600]))
        finally:
            try:
                powershell("Clear-DnsClientCache", check=False)
            except Exception as failure:      # noqa: BLE001
                parts.append("Clear-DnsClientCache: error: %s: %s" % (type(failure).__name__, failure))
        return "\n".join(parts)

    def state(self) -> Dict[str, Any]:
        return {"nrpt_rule": self.nrpt_rule, "nrpt_exceptions": self.nrpt_exceptions, "runner_names": list(RUNNER_NAMES), "adapter_made": self.adapter_made, "label": self.label, "families": list(self.families), "freed": list(self.freed), "kept": list(self.kept),
                "dns_client": self.dns_client}

    @staticmethod
    def _restore_dns_client(record: Optional[Dict[str, Any]]) -> None:
        """The class that ``record`` says the process of the DNS Client service had before the lab, set back if the service still runs in that same process (a service that was restarted is another process, left as it is)."""
        if not record or not record.get("pid") or not record.get("before"):
            return
        try:
            now = dns_client_reading(check=False)
            if now["pid"] != record["pid"]:
                return
            if now.get("class") == record["before"]:
                return
            back = dns_client_reading(str(record["before"]), check=False)
            if back.get("error") or back.get("class") != record["before"]:
                print("the lab could not put the class of the DNS Client service back (pid %s, wanted %s, read %s): %s" % (record["pid"], record["before"], back.get("class"), back.get("error") or "no error"), file=sys.stderr, flush=True)
        except Exception as failure:      # noqa: BLE001  a teardown goes on whatever this step meets
            print("the lab could not put the class of the DNS Client service back (pid %s, wanted %s): %s: %s" % (record.get("pid"), record.get("before"), type(failure).__name__, failure), file=sys.stderr, flush=True)

    @classmethod
    def teardown(cls, nrpt_rule: Optional[str] = None, dns_client: Optional[Dict[str, Any]] = None) -> None:
        """The policy rules (the named one, every rule the lab tagged, and any rule for the zone), then the adapter, removed; safe to call twice. With ``dns_client`` (``WindowsLab.dns_client``) the class the process of
        the DNS Client service had before the lab raised it is set back, when the service still runs in the process the record names; a failure of that is said on the standard error and never stops the teardown."""
        if sys.platform != "win32":
            return
        cls._restore_dns_client(dns_client)
        if nrpt_rule:
            powershell("Remove-DnsClientNrptRule -Name '%s' -Force -ErrorAction SilentlyContinue" % nrpt_rule, check=False)
        powershell("Get-DnsClientNrptRule | Where-Object { $_.Comment -eq '%s' -or $_.Namespace -contains '%s' } | ForEach-Object { Remove-DnsClientNrptRule -Name $_.Name -Force }; Clear-DnsClientCache"
                   % (NRPT_COMMENT, ZONE_SUFFIX), check=False)
        remove_loopback_adapters()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


#: How many worker threads a server process of the lab starts before it accepts a connection (``Workers``). A thread that is born while the browser under test starts its own processes is slow (33 to 84 ms
#: after the accept in first visits, up to 313 ms measured) and a thread that is already running is not, so a connection, a request or a held answer is handed to a worker that lives already. The most
#: connections the services process held at once in the dual-stack runs on Windows was 6 (run 50171945166): the pool is at least twice that, and never fewer than 32 for a process.
WORKERS = 32


def note_to_stderr(record: Dict[str, Any]) -> None:
    """The ``note`` of a pool that has no log of its own: one JSON line on the standard error of the server process (the file ``ServerProcess`` keeps), never in a log that is read as records of the server."""
    print(json.dumps(record, sort_keys=True), file=sys.stderr, flush=True)


class Job:
    """What ``Workers.run`` returns: the handle of one job, with the parts of ``threading.Thread`` its owners use. ``name`` is the name the job had as a thread, ``is_alive`` is true until the job has ended and
    ``join`` waits for its end (a job that joins itself returns at once, as the guards of its owners do not wait for themselves)."""

    def __init__(self, name: str, target: Callable[..., Any], args: Tuple[Any, ...]) -> None:
        self.name = name
        self._target, self._args = target, args
        self._done = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def is_alive(self) -> bool:
        return not self._done.is_set()

    def is_current(self) -> bool:
        """True when the calling thread is the worker that runs this job (the ``thread is threading.current_thread()`` of the owners)."""
        return self._thread is threading.current_thread()

    def join(self, timeout: Optional[float] = None) -> None:
        if self.is_current():
            return
        self._done.wait(timeout)


class _Worker:
    def __init__(self, pool: "Workers", index: int) -> None:
        self.wake = threading.Event()
        self.job: Optional[Job] = None
        self.thread = threading.Thread(target=pool._work, args=(self,), name="lab-%s-worker-%d" % (pool.name, index), daemon=True)
        self.idle_name = self.thread.name


class Workers:
    """The threads a server process of the lab serves its connections with, all born before the server says READY.

    ``start`` starts ``size`` daemon threads and returns when they all run. ``run(target, name, *args)`` hands the job to an idle worker at once (a stack of idle workers, each with its own event: no queue, so a job
    never waits for another). When every worker is busy a new one is created WITH the job, started, and stays in the pool; that birth is reported to ``note`` (``{"service": "workers", "event": "born", "pool", "job",
    "workers", "wall_ns"}``) BEFORE the new worker takes the job, so that whoever saw the job served finds the birth noted: it is the one thing that can make a connection late, and it is never silent. While a worker runs a job its thread has the name of the job, and it has its idle name after. A job that
    raises is reported as an exception in a thread is (``threading.excepthook``) and the worker goes back to idle.

    ``stop(timeout)`` takes no new job and ends every idle worker and every worker whose job ends during the stop, joining them; a worker that is still in its job is not waited for (its owner joins its own jobs
    with its own deadline) and leaves when the job ends. It returns the names of the workers that did not end within ``timeout``.

    Thread-local state of a job: a worker serves many jobs, so a ``threading.local`` that a job sets must be reset by the job at its start and at its end (``ZoneServer._serve`` does)."""

    def __init__(self, pool: str, note: Callable[[Dict[str, Any]], None], size: int = WORKERS) -> None:
        self.name, self._note, self._size = pool, note, size
        self._lock = threading.Lock()
        self._all: List[_Worker] = []
        self._idle: List[_Worker] = []
        self._leaving: List[_Worker] = []
        self._started = False
        self._stopping = False

    @property
    def workers(self) -> int:
        """How many workers the pool has now (``size`` after ``start``, more after a birth)."""
        with self._lock:
            return len(self._all)

    def start(self) -> None:
        with self._lock:
            if self._started:
                raise RuntimeError("the workers %r are started already" % self.name)
            self._started = True
            made = [_Worker(self, index) for index in range(self._size)]
            self._all.extend(made)
        for worker in made:
            worker.thread.start()      # returns once the thread runs
        with self._lock:
            self._idle.extend(made)

    def run(self, target: Callable[..., Any], name: str, *args: Any) -> Job:
        job = Job(name, target, args)
        born: Optional[int] = None
        with self._lock:
            if not self._started or self._stopping:
                raise RuntimeError("the workers %r are %s" % (self.name, "stopped" if self._started else "not started"))
            worker = self._idle.pop() if self._idle else None
            if worker is None:
                worker = _Worker(self, len(self._all))
                self._all.append(worker)
                born = len(self._all)
            worker.job, job._thread = job, worker.thread
        if born is not None:
            try:
                worker.thread.start()      # the thread waits for ``wake``: it does not take the job yet
            except BaseException:
                with self._lock:
                    self._all.remove(worker)
                raise
            try:
                self._note({"service": "workers", "event": "born", "pool": self.name, "job": name, "workers": born, "wall_ns": time.time_ns()})
            except Exception as failure:  # noqa: BLE001 - a note that cannot be written must not take the job with it
                print("the note of a worker born in %r was not written: %r" % (self.name, failure), file=sys.stderr, flush=True)
        worker.wake.set()      # the job starts here: for a worker born WITH it, after the note of the birth (a connection that was served has its birth in the log)
        return job

    def _work(self, worker: _Worker) -> None:
        thread = threading.current_thread()
        while True:
            worker.wake.wait()
            worker.wake.clear()
            job = worker.job
            worker.job = None
            if job is None:
                return
            thread.name = job.name
            try:
                job._target(*job._args)
            except BaseException:  # noqa: BLE001 - reported as a thread reports it; the worker lives on
                try:
                    threading.excepthook(threading.ExceptHookArgs((*sys.exc_info(), thread)))      # type: ignore[arg-type]
                except Exception:  # noqa: BLE001
                    pass
            finally:
                thread.name = worker.idle_name
            with self._lock:
                leaves = self._stopping
                if leaves:
                    self._leaving.append(worker)
                else:
                    self._idle.append(worker)      # idle again BEFORE the job counts as ended: whoever saw the job end finds this worker free
            job._done.set()
            if leaves:
                return

    def stop(self, timeout: float) -> List[str]:
        deadline = time.monotonic() + timeout
        with self._lock:
            self._stopping = True
            ending = list(self._idle)
            self._idle.clear()
        for worker in ending:
            worker.wake.set()      # no job: the worker ends
        with self._lock:
            ending += self._leaving
        survivors: List[str] = []
        for worker in ending:
            if worker.thread is threading.current_thread():
                continue
            worker.thread.join(max(0.0, deadline - time.monotonic()))
            if worker.thread.is_alive():
                survivors.append(worker.thread.name)
        return survivors


class JsonLog:
    """One JSON object per line, written and flushed under a lock that holds for the threads of this process only (the record of a server, read by ``read_jsonl`` from the process of the probe, while the server is open or after it is closed). A record exists in the log once its newline is written: a reader of another process can see the end of the file between the text of a record and its newline, and ``read_jsonl`` leaves that last, unfinished line out."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(path, "w", encoding="utf-8")
        self._lock = threading.Lock()

    def __call__(self, record: Dict[str, object]) -> None:
        with self._lock:
            self._file.write(json.dumps(record, sort_keys=True) + "\n")
            self._file.flush()


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    """The whole records of a server's log (one JSON object per line); no file is no record.

    A record exists once its newline is written, and the server writes while the probe reads (the log of the lab's sites is read at every visit, while the server runs, from another process): what follows the
    last newline is a record still being written, which the next reading will see whole, and it is left out. A whole line that is not JSON is an error."""
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    whole = text[: text.rfind("\n") + 1]
    return [json.loads(line) for line in whole.splitlines() if line.strip()]


#: The field the DNS trap writes (true) in the record of a question of Firefox's connectivity service, which the trap answers: a question the browser asks of the system's resolver at any road, which a retail
#: Firefox behind a proxy asks of the resolver of its home too. Every other record of the trap is a leak.
TRAP_CONNECTIVITY_FIELD = "connectivity"
#: The field the DNS trap writes (true) in the record of a question for the host name of a gateway (``_dualstack_services.GATEWAY_HOST``), which the trap answers: a user's browser (retail or ours) that is given its proxy BY NAME
#: asks that name of the resolver of its own machine, the home's, and is answered; it is no leak of a name the proxy should resolve.
TRAP_GATEWAY_FIELD = "gateway"


def trap_queries(records: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """``(the leaks, the questions of the connectivity service)`` of the records of the DNS trap: the second are the ones it answered and marked ``TRAP_CONNECTIVITY_FIELD``. A question for the name of a gateway
    (``TRAP_GATEWAY_FIELD``, ``trap_gateway_queries``) is neither."""
    service = [r for r in records if r.get(TRAP_CONNECTIVITY_FIELD) is True]
    return [r for r in records if r.get(TRAP_CONNECTIVITY_FIELD) is not True and r.get(TRAP_GATEWAY_FIELD) is not True], service


def trap_gateway_queries(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The questions of the records of the DNS trap that it answered and marked ``TRAP_GATEWAY_FIELD``: the browser asking the name of its proxy."""
    return [r for r in records if r.get(TRAP_GATEWAY_FIELD) is True]


def resolve_families(name: str, port: int) -> Dict[str, Any]:
    """What the system resolver gives for ``name`` as Firefox asks it (the flags of nsHostResolver: stream sockets, no canonical name, only the families the host has): the families, or the error."""
    try:
        rows = socket.getaddrinfo(name, port, socket.AF_UNSPEC, socket.SOCK_STREAM, 0, socket.AI_ADDRCONFIG)
    except OSError as failure:
        return {"families": [], "error": "%s: %s" % (type(failure).__name__, failure)}
    return {"families": sorted({6 if row[0] == socket.AF_INET6 else 4 for row in rows}), "error": None}
