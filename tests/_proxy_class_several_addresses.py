"""The double of the class ``gateway-name-has-several-addresses``: a SOCKS5 gateway whose host name has ten IPv4 addresses, all reaching the one proxy, whose exit has no IPv6 and which never answers a CONNECT to IPv6.

THE TWO CLASSES IT COMBINES. The gateway of the entry that has the most addresses on a SOCKS5 ingress (``p5-socks5-a``) is also an entry of two other classes of the catalogue, and the road of this double is theirs together:
``refuses-connect-to-address-accepts-name`` (the road takes names only: ``seen[].what`` of ``p5-socks5-a``, "CONNECT to an address refused, same hosts by name accepted"; its refusal of an address is the lab's own, before the class is asked) and
``exit-without-ipv6-family`` (the exit has IPv4 only, the policy ``v4``: "IPv6-only name fails (6 of 6)", 320 of 320 attempts in the runs whose exit had no IPv6). This class replaces what the second one answers for the family the exit lacks (a reply
4 after a wait) with a hold, because that is what the gateway does to the core's probe when its name has several addresses. The road has no UDP (``udp`` ``none``) too: that is the road of every gateway that takes names only
(``_dualstack_matrix.NAMES_ONLY_SOCKS5_ROAD``, whose ASSOCIATE answer is the one ``refuses-udp-associate`` also saw on ``p5-socks5-a``), an option of the road and no rule of this double.

The class (``classes/gateway-name-has-several-addresses.json`` of the catalogue of the classes, ``description``): the host name of the gateway has several addresses, and a client that asks every address in turn after a failed request
sends the gateway the same request once per address. What the lab makes of it:

* THE NAME. ``_dualstack_services.GATEWAY_HOST`` has ``ADDRESSES`` A records and no AAAA in the lab's zone (``gateway_zone``) and in the resolver of the browser's machine (the trap: a browser given its proxy by name asks it of the
  home's resolver); the proxy listens at every one of them, at the one port (``ProxyConfig.also_listen``, ``lab.GATEWAY_ADDRESSES``: Linux holds them in the namespace of the proxies, Windows on its adapter).
  Both ours (the core, which looks the name up once per measurement and tries the next address when the connection to one fails, and our browser) and retail Firefox are given the proxy BY NAME (``Road.by_name``).
* THE HOLD. The CONNECT towards the family the exit does not have (IPv6: the exit policy of the road is ``v4``) is held: no answer at all (``hold_until_closed``), for an IPv6 literal and for a name that has no A record in
  the lab's DNS (the IPv6 echo name of the core's exit measurement is one); a name the zone does not have (the names of Mozilla that Firefox asks for by itself) is not that: it is answered at once, as the plain proxy answers it. A CONNECT towards IPv4 is served at once. The old core (b2d31a1) sent the held CONNECT again at each of the addresses, once per address up to ten
  times; the core of today sends it once. The road takes names only (below), so the lab's proxy refuses an IPv6 LITERAL (reply 2) before the class is asked: the literal branch of ``decide_connect`` is for a road that takes
  addresses.
* THE CELL judges the outcome against retail through the same double (``_proxy_classes.class_cell``): the page loads where retail loads it. How many times the gateway was sent the same CONNECT is in its record (every
  held CONNECT is a record ``held`` with its ``order``); the cell does not judge it, and no number of seconds.

The road, from the catalogue (the entry that has the largest number of addresses on a SOCKS5 ingress is ``p5-socks5-a``, and it is also a seen entry of the two classes below):

* ``socks5``, ``seen[].ingress`` of ``p5-socks5-a`` in this class;
* ``names_only``: ``p5-socks5-a`` is a seen entry of ``refuses-connect-to-address-accepts-name`` (``seen[].what``: "CONNECT to an address refused, same hosts by name accepted");
* exit without IPv6 (policy ``v4``): ``p5-socks5-a`` is a seen entry of ``exit-without-ipv6-family`` ("IPv6-only name fails (6 of 6)", and 320 of 320 attempts of the IPv6-only name failed in the runs of the core b2d31a1 whose exit had no IPv6);
* no UDP (``udp`` ``none``): ``p5-socks5-a`` is a seen entry of ``refuses-udp-associate`` ("UDP ASSOCIATE refused", 2 of 2), the way the road of ``_dualstack_matrix.NAMES_ONLY_SOCKS5_ROAD`` already is.

Imports only ``_dualstack_proxies`` at the top (the contract of ``_proxy_classes``): the matrix is imported inside ``cells()``.
"""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_proxies as proxies  # noqa: E402

if TYPE_CHECKING:
    from _dualstack_matrix import Cell

#: The id of the class this module is the double of.
KLASS = "gateway-name-has-several-addresses"
#: How many addresses the name of the gateway has: the largest number any SOCKS5 entry has, 10 (``ingress.name_addresses.p5-socks5-a`` of ``classes/gateway-name-has-several-addresses.json``, for both cores measured,
#: b2d31a1 and b5cb55d; the same number is ``double.parameters.addresses_by_entry.p5-socks5-a``). ``_dualstack_lab.GATEWAY_ADDRESSES`` holds this many (``test_a_gateway_with_several_addresses``).
ADDRESSES = 10
#: The cell of the class: the dual-stack name behind the gateway, the workload of ``dual-only`` (the class has no other workload in the catalogue: its response kind is ``accepts``).
CELL_ID = "gateway-several-addresses"
WORKLOAD = "dual-only"


class _GatewayWithSeveralAddresses(proxies.Proxy):
    """A proxy that holds every CONNECT towards a family its exit does not have and serves the others at once. Overrides ``decide_connect`` and nothing else."""

    def decide_connect(self, host: str, port: int, family: Optional[int], order: int) -> proxies.ConnectDecision:
        """``hold_until_closed()`` for a CONNECT to an address of a family the exit policy does not allow (an IPv6 literal on a ``v4`` exit) and for a name the lab's DNS has, none of whose addresses is of a family the policy allows
        (an IPv6-only name: no A record); what the class says and nothing else. ``SERVE_NOW`` for every other. A name the zone does not have (the names Firefox asks for by itself: ``normandy.cdn.mozilla.net``, ``location.services.mozilla.com``) is
        answered as the plain proxy answers it, at once (``super().decide_connect``): holding it would make the first startup wait for Normandy (30 s), and the cell would read that wait as a deadline of the launch. A name whose
        lookup fails is served too: the plain path answers its own error."""
        allowed = proxies.preference(self.config.policy)
        if family is not None:
            return proxies.SERVE_NOW if family in allowed else proxies.hold_until_closed()
        try:
            found = list(self._resolve_name(host))
        except (OSError, ValueError):
            return proxies.SERVE_NOW
        if not found:
            return super().decide_connect(host, port, family, order)
        return proxies.SERVE_NOW if any(kind in allowed for kind, _address in found) else proxies.hold_until_closed()


PROXY = _GatewayWithSeveralAddresses

#: The cell where retail does not send the request on which the rule fires, a CONNECT towards the family the exit does not have (an IPv6 literal or an IPv6-only name, ``ipv6_only_names``; the Mozilla names Firefox asks for itself, which the double holds too, are not that). The workload ``dual-only`` has retail visit the name of the page only (``_dualstack_matrix.py``
#: ``WORKLOADS["dual-only"]``: ``destinations`` ``["dual"]``, a name with both families), which the exit serves; the road takes names only, so an IPv6 literal is refused before the class is asked (the module docstring, THE HOLD), and the name
#: with no A record that the class holds is the core's IPv6 echo name of its exit measurement.
LEGS_WITHOUT_THE_REQUEST: Dict[str, Dict[str, str]] = {CELL_ID: {"retail": "retail visits only the name of the page, which has an IPv4 address and is served at once (workload dual-only, _dualstack_matrix.py WORKLOADS), and the road "
                                                                        "takes names only, so an IPv6 literal never reaches the class; the held name is the core's IPv6 echo name"}}


def ipv6_only_names() -> frozenset:
    """The names whose addresses in the lab are all IPv6, the ones the exit of the road (IPv4 only) lacks: the IPv6-only destination of the matrix (``_dualstack_lab.NAMES["v6only"]``) and the IPv6 echo names of the core
    (hosts of ``invisible_core._geo._NAME_ECHOES["v6"]``, read from the installed core). A name outside the lab, such as the ones Firefox asks for itself (``location.services.mozilla.com``, ``incoming.telemetry.mozilla.org``), is not among them: the double holds
    it too (no address of the allowed family in the lab's DNS, ``decide_connect``), but that is not the request the class exists for, the probe of the core."""
    import invisible_core._geo as geo      # the table of the installed core, read here and not copied: a heavy import never at the top (the contract of ``_proxy_classes``)
    echoes = getattr(geo, "_NAME_ECHOES", None)
    urls = echoes.get("v6") if isinstance(echoes, dict) else None
    if not urls:
        raise ValueError("the installed core has no _NAME_ECHOES[\"v6\"] (invisible_core._geo): the double of %s cannot tell which names are IPv6-only echoes" % KLASS)
    hosts = [(urlsplit(url).hostname or "").lower() for url in urls]
    if not hosts or "" in hosts:
        raise ValueError("_NAME_ECHOES[\"v6\"] of the installed core has no readable name: the double of %s has no IPv6-only echo to hold" % KLASS)
    return frozenset([proxies.lab.NAMES["v6only"]] + hosts)


def rule_fired(cell: "Cell", leg: str, records: Sequence[Dict[str, Any]]) -> Optional[str]:    # noqa: F821
    """None when the rule of the class fired in the leg ``leg`` (``ours`` or ``retail``) of the proxy of the road of ``cell``, else the text of what is missing. ``records`` are the records of that proxy for the road of the cell
    (``_dualstack_proxies.Proxy._record``). The rule fired when a CONNECT was held: a record with the command ``CONNECT`` and the outcome ``held`` (written by ``Proxy._connect_settled`` for a ``hold_until_closed``), towards the
    family the exit does not have: an IPv6 literal (``target_kind`` ``lit6``) or a name of ``ipv6_only_names``. A held CONNECT to any other name (Firefox's own, Mozilla's, which the lab does not have) is not the rule: run
    50514651613 (job 155866680576, ``proxies-px-log``, part 6) has retail held on ``location.services.mozilla.com``, ``ads.mozilla.org``, ``push.services.mozilla.com`` and ``incoming.telemetry.mozilla.org``, the cell of
    the dual name sending no other request than the page. That the browser was given the proxy by the name of the gateway and asked it of its resolver is not in the record of the proxy: it is the record of the DNS trap
    (``_dualstack_lab.trap_gateway_queries``)."""
    if leg not in ("ours", "retail"):
        raise ValueError("a leg is ours or retail, got %r" % (leg,))
    connects = [r for r in records if r.get("command") == "CONNECT"]
    only_v6 = ipv6_only_names()
    for r in connects:
        if r.get("outcome") == proxies.HELD and (r.get("target_kind") == proxies.KIND_LIT6 or (r.get("target_kind") == proxies.KIND_NAME and str(r.get("target") or "").lower().rstrip(".") in only_v6)):
            return None
    outcomes = sorted({"%s/%s" % (r.get("target_kind"), r.get("outcome")) for r in connects})
    return "no CONNECT held (outcome %s) towards an IPv6 literal or an IPv6-only name in the %s leg (%d CONNECTs; the kinds and outcomes: %s)" % (proxies.HELD, leg, len(connects), ", ".join(outcomes) or "none")


def road():
    """The road of the class: SOCKS5 with an exit that has IPv4 only, no UDP, taking names only, and given to the browser by the name of the gateway (``Road.by_name``). Call it inside ``cells()`` or a test."""
    import _dualstack_matrix as m
    return m.road(proxies.SOCKS5, proxies.V4, proxies.UDP_NONE, names_only=True, by_name=True, klass=KLASS)


def cells() -> List["Cell"]:
    """The cell of the class. Its retail reference starts as ours does, on a new profile with ``-first-startup`` (``Reference.first_startup``, as the reference of ``remote-cli46``): the cell reads how long the LAUNCH took against the launch of retail
    (``_dualstack_deadlines``: ``L - R``), and the launch of ours waits for the first Nimbus update as the first window of a new profile does (``FirstStartup.sys.mjs``); a retail started without the flag does not, so the two launches would not be the same
    work (run 50635586900: 39-40 s of ours against 4-6 s of retail)."""
    import _proxy_classes
    cell = _proxy_classes.class_cell(CELL_ID, road(), WORKLOAD)
    return [dataclasses.replace(cell, ref_outcome=dataclasses.replace(cell.ref_outcome, first_startup=True))]
