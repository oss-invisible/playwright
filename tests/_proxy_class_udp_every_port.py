"""The double of the class ``udp-carries-every-port``: a SOCKS5 gateway that accepts the UDP ASSOCIATE and relays every IPv4 datagram on any port, and whose exit has no IPv6.

The class (``classes/udp-carries-every-port.json`` of the catalogue): one entry (``p2-socks5-a``, an ISP exit, ``seen[]`` of 18/12) accepted the ASSOCIATE with ``REP=0 succeeded`` (``double.parameters.udp_associate_reply``) and every
IPv4 STUN and QUIC target answered, on ports 3478, 19302 and 443 (``request.ports``, ``seen[].what``: 48 of 48), and the address a STUN server saw was the TCP exit (``seen[].stun_mapped_equal_to_exit``: 36 of 36;
``double.parameters.mapped_address``); the IPv6 STUN target never answered (6 of 6 probes, the exit has no IPv6: ``double.parameters.ipv6_datagrams`` "not answered"). The core's verdict on it is ``coherent``
(``response.core_verdict``).

THE DOUBLE. The ASSOCIATE is the plain proxy's with the ``udp`` mode ``both`` (reply 0, a relay address); what the module states is the relay: ``udp_forwards`` takes a datagram to ANY port (``double.parameters.datagrams_relayed_to_ports``
"all (IPv4)", the lab's destination is its own STUN at the fixed ports of ``_dualstack_services.STUN_FIXED_PORTS``) and never one to an IPv6 literal (recorded ``dropped_class``); the exit policy of the road, ``v4``, drops a
name that has no IPv4 address as well (``dropped_family``). THE ADDRESS THE SERVER SEES. The relay sends from the exit socket of the proxy and the proxy dials the TCP exit from the same host, and the lab's STUN and echoes
report the address the request came from (or the declared exit of its family), so the mapped address and the TCP exit are one: no code of the double makes them so, and the test of the module reads both through the double. THE WAIT.
The catalogue has no delay for this class; the double never waits.

NO "SOMETIMES". Every datagram of the census was answered (48 of 48) and the core's rule gave ``coherent`` on each of the two runs, so the entry of ``_proxy_classes.CLASSES`` has no ``sometimes`` and the double keeps no state.

THE ROAD AND THE CELL (``cells``): SOCKS5 (``seen[].ingress``), the exit policy ``v4`` (the exit has no IPv6; ``ingress.by_entry.p2-socks5-a.ipv6_by_name`` 0 of 6), ``udp`` ``both``, and the dual-name page of the lab loaded through the
double. ``road_references`` gives such a road the home line of its families (an exit with IPv4 only) and no reference of the UDP of its own: the relay carries the families of the exit, as the home does. The outcome is judged against
retail through THE SAME double (``_proxy_classes.class_cell``). The launch of ours in this cell measures the UDP of its exit at the lab's STUN at EVERY port the class carries (``Cell.exit_stun_ports`` = ``PORTS``, set in ``cells()``; ``_dualstack_matrix.build_case`` writes ``udp_stun_servers`` as the lab's STUN over IPv4 at 3478, 19302 and 443 on Linux and on Windows, from any engine): the core sends each transmission of its Binding request to every server of the list (``_udp_exit.probe_udp_exit``, one association) and the engine asks every server at once (``StealthExitStun.cpp``, ``StealthExitStunBinding::Begin``), so the relay carries a datagram toward each port. The list has no IPv6 entry because the class has none: its IPv6 STUN target never answers (``seen[].what``, 6 of 6) and its exit has no IPv6, so nothing on the road could answer one and the double drops an IPv6 literal. ``rule_fired`` reads the log of the double of a leg and says which of the three ports the relay carried nothing toward; ``LEGS_WITHOUT_THE_REQUEST`` names the leg that sends no UDP at all.

THE VARIANT ON A ROAD THAT TAKES NAMES ONLY (``NAMES_ONLY_CELL_ID``, ``udp-every-port-socks5-names-only``). PREDICTED, NOT MEASURED: no entry of the catalogue is both. ``classes/udp-carries-every-port.json`` has one entry, ``p2-socks5-a``, that takes addresses; the entries that refuse every CONNECT to an address and
accept the name (``classes/refuses-connect-to-address-accepts-name.json``, ``seen[]``: "CONNECT to an address refused, same hosts by name accepted", 8 of 8) are of provider P5, whose entries answered the ASSOCIATE by refusing it or by accepting it and returning nothing. A third branch is
a prediction from the public documentation of a provider, never seen on a real proxy, not a measurement, with low confidence (the sources disagree): UDP carried on a road whose TCP side takes names only, so HTTP/3 and WebRTC go through the relay on that
road. The cell is that branch, built from the two doubles that exist: the TCP side of ``Proxy`` with ``names_only`` (the double of ``refuses-connect-to-address-accepts-name``, the cells ``socks5-names-only`` of ``_dualstack_matrix._names_only_cells``) and the relay of this module (``UdpEveryPortProxy``). No
code is new in ``PROXY``. The road is SOCKS5, the exit policy ``v4`` (as the cell above: the exit of the class has no IPv6, ``ingress.by_entry.p2-socks5-a.ipv6_by_name`` "0 of 6"), ``udp`` ``both``, ``names_only`` true, ``klass`` ``udp-carries-every-port``, so its name is ``socks5-both-v4-names-only-udp-carries-every-port``; the workload is ``standard``
(the visits of HTTP/3 and the WebRTC STUN through the relay are what the cell reads), ``Cell.exit_stun_ports`` is ``PORTS``. What the code says, read before the cell was written:

1. ``names_only`` touches the CONNECT and the refusal of an ASSOCIATE in mode ``none``, never a datagram. ``Proxy._literal_refused`` (``_dualstack_proxies.py:916-924``) is the one reader of the option, called by the SOCKS5 CONNECT (``:1540``) and by the HTTP CONNECT (``:1226``); the only other reader is the reply 0x02 of an ASSOCIATE
   in mode ``none`` (``:1575``, the cells of ``_proxy_class_udp_associate``). ``_socks5_associate`` (``:1562``) never calls ``_literal_refused``, and ``_udp_out`` (``:1620``) decides by the ``udp`` mode and ``udp_forwards`` (``:1654``) only: a datagram to an IPv4 literal is carried on this road as on the plain one.
   ``PROXY`` is not changed (the test of the module reads that it overrides ``udp_forwards`` and nothing else).
2. The destinations of ``standard`` (``_dualstack_lab.DESTINATIONS`` and ``h3hint``) that this road does not reach and the home line does (``Cell.unreachable``): ``v6only`` and ``lit6`` for the exit policy ``v4`` (``_dualstack_matrix.unreachable_through``, ``:543``: the exit has no IPv6) and ``lit4`` because
   the browser sends a literal destination as an address (ATYP 3 that carries it: ``_dualstack_proxies.py:917-919``) and a road that takes names only refuses it, as ``names-only-literal`` does (``("lit4",)``, ``_dualstack_matrix._names_only_cells``). ``dual``, ``v4only`` and ``h3hint`` are names with an IPv4 address and are carried. So
   ``unreachable`` is ``("v6only", "lit6", "lit4")``, in the order of ``lab.DESTINATIONS``, and the retail run through the same double must not load them (``verify_outcome_loads``, ``:2534``).
3. ``quic_road`` of the cell is true: ``road_references`` (``_dualstack_matrix.py:428``) gives a SOCKS5 road with ``udp`` ``both`` and no ``extra`` the families of the exit and no reference of the UDP (``:437-438``), so ``ref_udp`` is None, ``Cell.udp_reference`` is ``ref_family`` (``cli4``, a network with no proxy that carries UDP:
   ``quic_road``, ``:906``) and ``build_case`` (``:1180``) gives ours the extra visits of HTTP/3 (``extra_visits``, ``:921``: ``h3_visits`` of ``standard``). Ours makes them through the relay; the retail run through the double has ``quic_road`` false (``Reference`` with a road) and makes none.
4. On Windows the cell runs, in the lab of its home (``Cell.windows_home`` ``cli4``, ``class_cell`` of ``_proxy_classes``: its family reference is ``cli4``), and ``perimeter`` (``:875``) skips no slot: its UDP reference is that same home, so ``skip_slots`` is empty and the UDP columns are read as on Linux (the cells of the names-only road with ``udp`` ``none`` skip them
   because their reference is ``cli46u``; this one has none). ``build_case`` gives ours the lab's STUN at ``PORTS`` on both systems (``:1197``). The retail run through the double is a SOCKS5 run that resolves the names (``cells.retail_road_prefs``, ``_dualstack_cells.py:510-511``: ``network.proxy.socks_remote_dns`` true) on a workload that has WebRTC, so on Windows
   its ICE gathering cannot start and ``control_problems`` (with ``socks_proxy_resolves_names``, ``retail_gathering_cannot_start`` and ``no_gathering_problems``: retail with no permission of capture, a workload with no permission) expects the state of its version (``state_of_a_gathering_that_cannot_start``) with no candidate: the WebRTC of retail through the double is not read there, and what the cell reads on Windows is the outcome (``tcp.<dest>`` and ``unreachable``), the exit
   asked, the rule of the double, and the readings of ours (families, HTTP/3 and WebRTC through the relay) against the home line ``cli4`` (``ref_family``), which gathers.

THE RULE OF THE VARIANT (``rule_fired``) fires in a leg when both halves are in its records: the relay carried a datagram toward each port of ``PORTS`` (the rule of the class), and the double refused a CONNECT to an address (a record of ``command`` ``CONNECT`` and ``outcome`` ``literal_refused``, written by ``Proxy._literal_refused``, ``_dualstack_proxies.py:923``, with
no ``code``: the reply 0x02 is sent after it) which is the rule of the names-only road. THE LEG WITHOUT THE REQUEST of the variant is retail: it sends no datagram through the relay (``classes/refuses-udp-associate.json``, ``stock.sends_this_request`` false: 0 ASSOCIATE in its relay logs; ``classes/udp-carries-every-port.json``, ``request.sent_by.stock``: "not measured for datagrams"; the
lab asks it, since ``rule_fired`` says the truth of the records and a retail run that did send them would make the declaration false, a lab error) and it asks the proxy by name (``classes/refuses-connect-to-address-accepts-name.json``, ``stock.sends_instead``: "CONNECT by name (atyp name) on 443"; ``request.sent_by.stock``: "77 CONNECT by name, 0 by address"). The
literal destinations of ``standard`` it sends as ATYP 3 and the double refuses them too, so retail's records hold the second half and lack the first.

Imports only ``_dualstack_proxies`` at the top (the contract of ``_proxy_classes``): the matrix is imported inside ``cells()``.
"""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_proxies as proxies  # noqa: E402

KLASS = "udp-carries-every-port"
CELL_ID = "udp-every-port-socks5"
#: The cell of the variant on a road that takes names only: a prediction from the public documentation of a provider, never seen on a real proxy, not a measurement (see THE VARIANT in the docstring of the module).
NAMES_ONLY_CELL_ID = "udp-every-port-socks5-names-only"
#: The destinations of the lab written as an address (``_dualstack_lab.destination_host``): the browser sends them to a proxy as an address, so a road that takes names only does not carry them (``_dualstack_proxies.py:917-919``).
LITERAL_DESTINATIONS = ("lit6", "lit4")

#: The ports a datagram was answered at: classes/udp-carries-every-port.json, request.ports ([3478, 19302, 443]). The double relays every port; these are the ones the census names.
PORTS = (3478, 19302, 443)
#: The reply to the UDP ASSOCIATE: classes/udp-carries-every-port.json, double.parameters.udp_associate_reply ("REP=0 succeeded").
ACCEPTED_REPLY = 0


class UdpEveryPortProxy(proxies.Proxy):
    """A SOCKS5 proxy that relays a datagram to any port and to no IPv6 literal (the class); the ASSOCIATE, the CONNECT, the greeting and the exit are the plain proxy's. It overrides ``udp_forwards`` and nothing else."""

    def udp_forwards(self, host: str, port: int, family: Optional[int]) -> bool:
        """True for a datagram to any port of an IPv4 literal or of a name (classes/udp-carries-every-port.json, double.parameters.datagrams_relayed_to_ports: "all (IPv4)"); False for an IPv6 literal
        (double.parameters.ipv6_datagrams: "not answered")."""
        return family != 6


PROXY = UdpEveryPortProxy


#: The legs of the cell that send no datagram through the relay: retail. Its workload is ``dual-only``: no WebRTC (``_dualstack_matrix.WORKLOADS["dual-only"]["webrtc"]`` is None, and ``measure_webrtc`` of ``_dualstack_cells`` runs only when the case has one) and no visit
#: looking for HTTP/3 (``h3_visits`` 0, and ``quic_road`` is false for a reference with a road), and the measurement of the UDP of the exit is the core's: retail has none. The catalogue has not measured stock for datagrams (``request.sent_by.stock``), so this is
#: the workload's and the code's statement, and the test of the module reads each of those facts. Ours is not here: its launch sends the request.
_RETAIL_SENDS_NO_DATAGRAM = ("retail sends no datagram through the relay: the workload dual-only has no WebRTC (_dualstack_matrix.WORKLOADS['dual-only']['webrtc'] is None) and no visit looking for HTTP/3 (h3_visits 0, quic_road false for a reference with a road), "
                             "and the measurement of the UDP of the exit is the core's, which retail has not; the catalogue has not measured stock for datagrams (request.sent_by.stock)")
#: The retail leg of the variant: it sends no datagram through the relay and asks the proxy by name; the address refused by the double is its literal destinations (ATYP 3), which does not make the rule of the cell fire (the datagrams are the other half).
_RETAIL_SENDS_NO_DATAGRAM_AND_NAMES = ("retail sends no datagram through the relay (classes/refuses-udp-associate.json stock.sends_this_request is false: 0 ASSOCIATE in its relay logs; classes/udp-carries-every-port.json request.sent_by.stock: not measured for datagrams) "
                                       "and asks the proxy by name (classes/refuses-connect-to-address-accepts-name.json stock.sends_instead: CONNECT by name; the lab gives retail network.proxy.socks_remote_dns true, _dualstack_cells.py retail_road_prefs); "
                                       "the datagrams of the rule are the core's own UDP measurement and the HTTP/3 and WebRTC of ours")
LEGS_WITHOUT_THE_REQUEST: Dict[str, Dict[str, str]] = {CELL_ID: {"retail": _RETAIL_SENDS_NO_DATAGRAM}, NAMES_ONLY_CELL_ID: {"retail": _RETAIL_SENDS_NO_DATAGRAM_AND_NAMES}}


def rule_fired(cell: "Cell", leg: str, records: Sequence[Dict[str, Any]]) -> Optional[str]:    # noqa: F821
    """Whether the rule of the class fired on ``leg`` (``ours`` or ``retail``) of ``cell``: ``records`` are the records of the log of the double of that leg on the road of the cell.

    The rule of ``CELL_ID`` is a relay that carries a datagram toward each of the three ports of ``PORTS`` (a record of ``command`` ``UDP``, ``direction`` ``out`` and ``outcome`` ``forwarded``, written by ``_dualstack_proxies.Proxy._udp_out``); the rule of ``NAMES_ONLY_CELL_ID`` is that
    one and, besides, a CONNECT to an address that the road refused because it takes names only (a record of ``command`` ``CONNECT`` and ``outcome`` ``literal_refused``, written by ``Proxy._literal_refused``). None when the rule fired, otherwise the text that names what the records lack: the ports the
    relay carried nothing toward, and, in the variant, that no CONNECT to an address was refused (the two texts, joined by "; ", when both are lacking). A datagram the class dropped (an IPv6 literal) or one that was only delivered back is not a datagram carried toward a port. It says what the records of the leg hold, also on a leg
    of ``LEGS_WITHOUT_THE_REQUEST`` (there the text is the expected answer: the verification of the matrix reads None as a false declaration)."""
    if cell.id not in (CELL_ID, NAMES_ONLY_CELL_ID):
        raise ValueError("rule_fired is the rule of the cells %s and %s, not of %s" % (CELL_ID, NAMES_ONLY_CELL_ID, cell.id))
    if leg not in ("ours", "retail"):
        raise ValueError("the leg is ours or retail, not %r" % (leg,))
    lacking: List[str] = []
    carried = {record.get("port") for record in records if record.get("command") == "UDP" and record.get("direction") == "out" and record.get("outcome") == proxies.FORWARDED}
    missing = [port for port in PORTS if port not in carried]
    if missing:
        lacking.append("the relay of the class carried no datagram of %s toward port%s %s (it carried %s)" % (
            leg, "s" if len(missing) > 1 else "", ", ".join(str(port) for port in missing), ", ".join(str(port) for port in sorted(p for p in carried if p is not None)) or "none"))
    if cell.id == NAMES_ONLY_CELL_ID and not any(record.get("command") == "CONNECT" and record.get("outcome") == proxies.LITERAL_REFUSED for record in records):
        lacking.append("the road takes names only and refused no CONNECT to an address in the %s leg (no record of command CONNECT and outcome %s)" % (leg, proxies.LITERAL_REFUSED))
    return "; ".join(lacking) if lacking else None


def road(names_only: bool = False):
    """The road of the class: SOCKS5 with the exit policy ``v4`` and ``udp`` ``both``, for the cell of the plain road and, with ``names_only``, for the variant on the road that takes names only. Call it inside ``cells()`` or a test."""
    import _dualstack_matrix as m
    return m.road(proxies.SOCKS5, proxies.V4, proxies.UDP_BOTH, names_only=names_only, klass=KLASS)


def cells() -> List["Cell"]:    # noqa: F821
    """The cells of the class: the dual-name page loaded through the SOCKS5 road with the exit policy ``v4`` and ``udp`` ``both``, the workload ``dual-only`` and the outcome judged against retail through the same double; then the variant on the road that
    takes names only, with the workload ``standard`` and the destinations that road does not reach (``unreachable``). Ours measures the UDP of its exit at the lab's STUN at the ports of the class (``exit_stun_ports``) in both."""
    import _dualstack_matrix as m
    from _proxy_classes import class_cell
    plain = dataclasses.replace(class_cell(CELL_ID, road(), "dual-only"), exit_stun_ports=PORTS)
    names_road = road(names_only=True)
    gone = set(m.unreachable_through(names_road)) | set(LITERAL_DESTINATIONS)
    names_only = dataclasses.replace(class_cell(NAMES_ONLY_CELL_ID, names_road, "standard", unreachable=tuple(dest for dest in m.lab.DESTINATIONS if dest in gone)), exit_stun_ports=PORTS)
    return [plain, names_only]
