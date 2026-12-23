"""The doubles of two classes about the SOCKS5 UDP ASSOCIATE: ``refuses-udp-associate`` and ``accepts-udp-associate-returns-no-datagram``.

Both are a SOCKS5 gateway that serves CONNECT as the plain proxy does (the greeting, the exit policy, the tunnels, the names: nothing of ``Proxy`` changes); what changes is the answer to the UDP ASSOCIATE, and only that.
One ``PROXY`` serves both ids and reads ``self.config.klass`` to know which one it is.

* ``refuses-udp-associate`` (``classes/refuses-udp-associate.json``): the gateway refuses the ASSOCIATE with the reply ``REFUSED_REPLY`` while it serves the CONNECT (``double.parameters.tcp_connect``: "unchanged"). The
  lab had no road for it: ``udp`` ``none`` answers 0x07, and the only road that answers 0x02 (``udp`` ``none`` and ``names_only``) refuses addresses too, which is another class (``refuses-connect-to-address-accepts-name``).
  The double overrides ``decide_associate`` (the point of ``Proxy`` for an ASSOCIATE: the default is None and the ``udp`` mode decides) and refuses with that reply on every ASSOCIATE; the road keeps ``udp`` ``none``, the
  mode that carries no UDP, so the record of the proxy and the reference of the UDP of the cell say the same. THE WAIT. The catalogue has a delay of the refusal (``response.refuses[0].ms``: 125 to 141 ms, median 140.5;
  ``product.relay_phase3.*.by_code."2".ms``: 26 to 31 ms behind the product's own relay) and says what it is worth: ``double.today.rule`` counts a delay only "where the delay is what the class is about", and
  ``double.today.reproduces`` is "the chosen reply code, at once". The round trip to a gateway is a datum of the network between the client and the gateway, not a wait of the class, so the double answers at once and
  has no wait constant.
* ``accepts-udp-associate-returns-no-datagram`` (``classes/accepts-udp-associate-returns-no-datagram.json``): the gateway accepts the ASSOCIATE (reply 0, a relay address: ``double.parameters.udp_associate_reply``) and no
  datagram ever comes back, from any target and on any port (``double.parameters.datagrams_relayed`` 0, ``applies_to_ports`` "all"; ``response.drops.datagrams_back`` 0 of 54). The double is the road with ``udp``
  ``both``, which accepts and relays, and ``udp_forwards`` answers False for every datagram: the relay takes it, records it as ``dropped_class`` and sends nothing to any exit, so nothing is sent and nothing returns.
  The wait the core makes for the answer (10016 ms in the census, 11109 to 20531 ms in the core's measurement) is the core's own timeout for a datagram that does not come, not a wait of the double: the double
  never waits, and the cell does not read a clock.

NO "SOMETIMES". Both classes were seen to do the same every time they were measured (the refusal 4 of 4 answers and 16 of 16 runs of the core's measurement on each of its two entries; the datagrams 0 of 54 and the
core's measurement 16 of 16 runs on each of its two cores), so neither entry of ``_proxy_classes.CLASSES`` has a ``sometimes``, and the double has no state (``reset_state`` is the default).

THE ROADS, from the catalogue (each option is the one an entry of the class has):

* ``socks5``: ``seen[].ingress`` of every entry of both classes.
* the exit policy ``v4first`` (a name with both families arrives in IPv4, the exit has both): ``p1-socks5-a`` (the entry of ``refuses-udp-associate`` that takes addresses, ``accepts-connect-by-address-and-name``
  ``seen[].entry``) and ``p5-socks5-b`` (the entry of the other class) are ``seen[].entry`` of ``dual-stack-name-resolves-to-ipv4``, and the core's measurement found an exit with IPv4 and IPv6 on ``p1-socks5-a`` in every run
  without a session (``product.exit_measure.p1-socks5-a.<core>.nosession.exit_with_v4`` and ``exit_with_v6``, 8 of 8 for each core). The roads of ``CELL_IDS`` do not take names only (``names_only`` is another class, ``refuses-connect-to-address-accepts-name``, which the cells ``socks5-names-only`` and ``names-only-literal`` already measure
  with the reply 0x02): the refusal of an ASSOCIATE with reply 2 is judged alone, on the entry that takes addresses; the entries that take names only are the cells of ``NAMES_ONLY_CELL_IDS`` (THE VARIANT, below).
* THE REFERENCE OF THE UDP (``_dualstack_matrix.road_references``). ``refuses-udp-associate``: ``udp`` ``none`` is a road that carries no UDP, so ``road_references`` gives the family of the exit (cli46, the exit has both) and
  the UDP of the home whose router drops every datagram (cli46u): retail behind a gateway that refuses the ASSOCIATE has no UDP either. ``accepts-udp-associate-returns-no-datagram``: ``udp`` ``both`` is the road of a relay that
  carries UDP, and ``road_references`` would give it no reference of the UDP (the home line carries it), which is not what this relay does: nothing returns, as in cli46u. The cell takes the UDP reference of the
  road that carries nothing, cli46u, explicitly (``cells``): h3 and the reflexive candidates of ours and of retail through the double are read against the home that has none. cli46u has both families, as the exit has, so
  it is no exception of ``REFERENCE_EXCEPTIONS`` and the cells are in none of the lists of the verdict tests for an exit with one family.

THE VARIANT ON THE ROAD OF THE GATE THAT TAKES NAMES ONLY (one more cell for each class, ``NAMES_ONLY_CELL_IDS``). The same two answers to the ASSOCIATE were seen on the entries of the provider whose gateway also refuses
every CONNECT to an address and accepts the name (``classes/refuses-connect-to-address-accepts-name.json``, ``seen[].what``: "CONNECT to an address refused, same hosts by name accepted", 8 of 8 on each of the two entries below):

* ``refuses-udp-associate``: the entry ``p5-socks5-a`` (``classes/refuses-udp-associate.json``, ``seen[]`` with ``entry`` ``p5-socks5-a``: "UDP ASSOCIATE refused" 2 of 2, 16 of 16 runs of the core's exit measurement on each
  core, and "refused with reply 2" 2 of 2 in each arm of the page load through the relay), which is also a ``seen[].entry`` of ``refuses-connect-to-address-accepts-name``;
* ``accepts-udp-associate-returns-no-datagram``: the entry ``p5-socks5-b`` (``classes/accepts-udp-associate-returns-no-datagram.json``, ``seen[]``: every row of the class is of this entry: 0 of 54 datagrams back, 16 of 16
  runs of the core's exit measurement on each core), which is also a ``seen[].entry`` of ``refuses-connect-to-address-accepts-name``.

The road of each is the road of the class with ``names_only`` (a CONNECT to an address is refused with reply 2 before the class is asked, a CONNECT to a name is resolved by the lab and served) and the exit policy ``v4``
(``NAMES_ONLY_POLICY``): on both entries the IPv6-only name was not accepted (``ingress.by_entry.<entry>.ipv6_by_name``: "0 of 6 IPv6-only-name probes accepted" in the two classes' files), and the entries are seen entries of
``exit-without-ipv6-family`` (``classes/exit-without-ipv6-family.json``, ``seen[]`` of ``p5-socks5-a`` and ``p5-socks5-b``: "IPv6-only name fails (6 of 6)"). The "sometimes" of the exit: the core measured an exit with no IPv6
in 8 of 16 runs on ``p5-socks5-a`` (``b2d31a1``) and 13 of 16 (``b5cb55d``), and in 8 of 16 and 13 of 16 on ``p5-socks5-b``, the other runs had IPv6, which this variant does not do (the roads of the cells above, whose exit has both families, are the plain proxies' exit); the double fixes the exit with IPv4 only, for every run,
and draws nothing. The answer to the ASSOCIATE and the datagrams are those of the class, unchanged, and the proxy still keeps no state. THE ROAD DIFFERS
from the one of the plain cells in the policy (``v4``, not ``v4first``) and in ``names_only``; the UDP of the first is ``none`` (the reply 2 that the mode ``none`` gives where ``names_only`` is set is the reply of the class,
and ``decide_associate`` says it explicitly: the class holds it whatever the mode is), and the UDP of the second is ``both`` with every datagram dropped. The reference of the UDP of both cells is the home whose router
drops every datagram (cli46u): at an exit with one family it is the declared exception of ``REFERENCE_EXCEPTIONS`` (``_udp_reference_drops_every_datagram``), so the cells are in the list of the cells of an exit with one family
and no UDP relay of the verdict tests. Neither cell has a wait.

Imports only ``_dualstack_proxies`` at the top (the contract of ``_proxy_classes``): the matrix is imported inside ``cells()``.
"""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_proxies as proxies  # noqa: E402

#: The two ids this module is the double of.
REFUSES = "refuses-udp-associate"
SILENT = "accepts-udp-associate-returns-no-datagram"

#: The reply to the UDP ASSOCIATE of the refusing gateway: classes/refuses-udp-associate.json, response.refuses[0].reply ("REP=2 not allowed by ruleset", in 4 of 4 answers; also double.parameters.udp_associate_reply and
#: product.relay_phase3.<arm>.by_code "2", 2 of 2 in each arm).
REFUSED_REPLY = 2
#: The reply to the UDP ASSOCIATE of the silent gateway: classes/accepts-udp-associate-returns-no-datagram.json, response.drops.associate ("REP=0 succeeded"; double.parameters.udp_associate_reply: a relay address is given).
ACCEPTED_REPLY = 0
#: How many datagrams the silent gateway relays, on any port: classes/accepts-udp-associate-returns-no-datagram.json, double.parameters.datagrams_relayed (0) and applies_to_ports ("all"); response.drops.datagrams_back 0 of 54.
DATAGRAMS_RELAYED = 0

#: The cells, one for each class: the dual-stack name loaded behind the double (the workload ``dual-only``: the class has no other in the catalogue), the outcome judged against retail through the same double.
CELL_IDS = {REFUSES: "udp-associate-refused", SILENT: "udp-associate-silent"}
WORKLOAD = "dual-only"
#: The cells of the variant on the road of the gateway that takes names only (see THE VARIANT in the docstring of the module): the dual-stack name behind the same double, with the exit policy ``NAMES_ONLY_POLICY``.
NAMES_ONLY_CELL_IDS = {REFUSES: "udp-associate-refused-names-only", SILENT: "udp-associate-silent-names-only"}
#: The entry of the catalogue of each class that takes names only: ``seen[].entry`` of ``classes/refuses-udp-associate.json`` and of ``classes/accepts-udp-associate-returns-no-datagram.json`` that is also a ``seen[].entry``
#: of ``classes/refuses-connect-to-address-accepts-name.json``.
NAMES_ONLY_ENTRIES = {REFUSES: "p5-socks5-a", SILENT: "p5-socks5-b"}
#: The exit policy of the road that takes names only: the exit has IPv4 only.      # classes/<id>.json, ingress.by_entry.<entry>.ipv6_by_name ("0 of 6 IPv6-only-name probes accepted") of both classes, and
#: classes/exit-without-ipv6-family.json, seen[] of p5-socks5-a and p5-socks5-b ("IPv6-only name fails (6 of 6)")
NAMES_ONLY_POLICY = proxies.V4


class UdpAssociateProxy(proxies.Proxy):
    """A SOCKS5 proxy whose UDP ASSOCIATE is refused with ``REFUSED_REPLY`` (the class ``refuses-udp-associate``) or accepted with every datagram dropped (the class ``accepts-udp-associate-returns-no-datagram``). It overrides
    ``decide_associate`` and ``udp_forwards`` and nothing else: the CONNECT, the greeting, the exit and the names are those of ``Proxy``."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.config.klass not in (REFUSES, SILENT):
            raise ValueError("the module of the classes of the UDP ASSOCIATE has no class %r (it has %s and %s)" % (self.config.klass, REFUSES, SILENT))

    def decide_associate(self) -> Optional[int]:
        """``REFUSED_REPLY`` for the class that refuses, whatever the ``udp`` mode of the road is; None for the class that accepts: its mode (``both``) accepts and relays, and ``udp_forwards`` drops what comes."""
        return REFUSED_REPLY if self.config.klass == REFUSES else None

    def udp_forwards(self, host: str, port: int, family: Optional[int]) -> bool:
        """False for every datagram of the class that accepts the association and returns nothing (``DATAGRAMS_RELAYED`` is 0, on every port); the default for the class that refuses (it has no association)."""
        if self.config.klass == SILENT:
            return DATAGRAMS_RELAYED > 0
        return super().udp_forwards(host, port, family)


PROXY = UdpAssociateProxy

#: The cells where a leg does not send the request on which the rule fires, by cell and leg, with the reason. Retail sends no SOCKS5 UDP ASSOCIATE for the page the cells load: ``classes/refuses-udp-associate.json`` (``request.sent_by.stock``,
#: ``stock.sends_this_request`` false: 0 ASSOCIATE in the relay logs of retail's page loads) and ``classes/accepts-udp-associate-returns-no-datagram.json`` (``stock.sends_this_request`` false), and the workload ``dual-only`` loads one page and makes
#: no HTTP/3 visit (``_dualstack_matrix.py``, ``WORKLOADS["dual-only"]``: ``h3_visits`` 0). The request is the core's own, its UDP measurement (``request.sent_by.product``), so on these cells the rule is read in the leg of ours only.
_RETAIL_SENDS_NO_ASSOCIATE = ("retail sends no UDP ASSOCIATE for this workload: classes/<id>.json stock.sends_this_request is false (0 ASSOCIATE in the relay logs of its page loads) and the workload dual-only has h3_visits 0 "
                              "(_dualstack_matrix.py WORKLOADS); the ASSOCIATE and the datagram are the core's UDP measurement")
LEGS_WITHOUT_THE_REQUEST: Dict[str, Dict[str, str]] = {cell_id: {"retail": _RETAIL_SENDS_NO_ASSOCIATE} for cell_id in (*CELL_IDS.values(), *NAMES_ONLY_CELL_IDS.values())}


def rule_fired(cell: "Cell", leg: str, records: Sequence[Dict[str, Any]]) -> Optional[str]:    # noqa: F821
    """None when the rule of the class of ``cell`` fired in the leg ``leg`` (``ours`` or ``retail``) of the proxy of its road, else the text of what is missing. ``records`` are the records of that proxy for the road of the cell
    (``_dualstack_proxies.Proxy._record``). ``refuses-udp-associate``: a record ``UDP_ASSOCIATE`` with the outcome ``udp_refused`` and ``code`` ``REFUSED_REPLY`` (written by ``Proxy._socks5_associate`` when ``decide_associate``
    gives the reply: the ``udp_refused`` of the ``udp`` mode ``none`` has no ``code``). ``accepts-udp-associate-returns-no-datagram``: a record ``UDP`` with the outcome ``dropped_class`` towards the site (``direction`` ``out``,
    written by ``Proxy._udp_out`` when ``udp_forwards`` is False)."""
    if leg not in ("ours", "retail"):
        raise ValueError("a leg is ours or retail, got %r" % (leg,))
    klass = cell.road.klass
    if klass == REFUSES:
        if any(r.get("command") == "UDP_ASSOCIATE" and r.get("outcome") == proxies.UDP_REFUSED and r.get("code") == REFUSED_REPLY for r in records):
            return None
        asked = ["%s%s" % (r.get("outcome"), "" if r.get("code") is None else "/%s" % r.get("code")) for r in records if r.get("command") == "UDP_ASSOCIATE"]
        return "no UDP_ASSOCIATE refused with the reply %d in the %s leg (the ASSOCIATE records: %s)" % (REFUSED_REPLY, leg, ", ".join(asked) or "none")
    if klass == SILENT:
        if any(r.get("command") == "UDP" and r.get("direction") == "out" and r.get("outcome") == proxies.DROPPED_CLASS for r in records):
            return None
        seen = sorted({str(r.get("outcome")) for r in records if r.get("command") in ("UDP", "UDP_ASSOCIATE")})
        return "no datagram dropped by the class (outcome %s) in the %s leg (the UDP outcomes: %s)" % (proxies.DROPPED_CLASS, leg, ", ".join(seen) or "none")
    raise ValueError("the module of the classes of the UDP ASSOCIATE has no class %r" % (klass,))


def road(klass: str, names_only: bool = False):
    """The road of a class of the module: SOCKS5 with no option else, with ``udp`` ``none`` for the class that refuses the association and ``both`` for the one that accepts it. The default is the exit policy ``v4first`` and
    the proxy that takes names and addresses; ``names_only`` is the road of the gateway that takes names only, with the exit policy ``NAMES_ONLY_POLICY`` (``v4``). Call it inside ``cells()`` or a test."""
    import _dualstack_matrix as m
    if klass not in CELL_IDS:
        raise ValueError("the module of the classes of the UDP ASSOCIATE has no class %r (it has %s and %s)" % (klass, REFUSES, SILENT))
    return m.road(proxies.SOCKS5, NAMES_ONLY_POLICY if names_only else proxies.V4FIRST, proxies.UDP_NONE if klass == REFUSES else proxies.UDP_BOTH, names_only=names_only, klass=klass)


def cells() -> List["Cell"]:    # noqa: F821
    """The cells: for each class, the dual-stack page loaded through the gateway that refuses the ASSOCIATE (the readings against the home of its road, cli46, and the UDP against cli46u: ``road_references``) and through the
    gateway that accepts it and returns nothing (the same families, and the UDP against cli46u by the cell, not by ``road_references``: see the docstring of the module); then the same two through the gateway that takes
    names only, whose exit has IPv4 only (the readings against the home of its road, cli4, and the UDP against cli46u). Each is judged on the outcome against retail through the same double."""
    import _dualstack_matrix as m
    from _proxy_classes import class_cell
    found = []
    for names_only in (False, True):
        ids = NAMES_ONLY_CELL_IDS if names_only else CELL_IDS
        refused = class_cell(ids[REFUSES], road(REFUSES, names_only), WORKLOAD)
        silent = class_cell(ids[SILENT], road(SILENT, names_only), WORKLOAD)
        if not names_only:
            # The browser dials the two literals of the dual name through the gateway and the first TLS handshake wins: the site completes the one of IPv6 before it answers the ClientHello of IPv4, so the family is decided by that
            # event and not by which tunnel the machine served first, for ours and for retail through the same double (run 51328581802, tcp.dual: ours IPv4, retail IPv6).
            refused, silent = (dataclasses.replace(c, tls_after_ipv6=True, ref_outcome=dataclasses.replace(c.ref_outcome, tls_after_ipv6=True)) for c in (refused, silent))
        # ``road_references`` gives a road with ``udp`` ``both`` no reference of the UDP of its own (the home line carries UDP): this relay carries none, so the cell is read against the home that carries none.
        found += [refused, dataclasses.replace(silent, ref_udp=m.Reference("cli46u", WORKLOAD))]
    return found
