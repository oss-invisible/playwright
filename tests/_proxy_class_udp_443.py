"""The double of the class ``udp-only-to-port-443``: a SOCKS5 gateway that accepts the UDP ASSOCIATE and relays datagrams only to destination port 443, and drops every other port.

The class (``classes/udp-only-to-port-443.json``): two entries (``p1-socks5-b`` of P1 and ``p3-socks5-a`` of P3, residential, ``seen[].ingress`` socks5) accepted the ASSOCIATE with ``REP=0 succeeded``
(``double.parameters.udp_associate_reply``) and answered the datagrams sent to port 443 (30 of 36, ``response.answered_by_port``: 12 of 18 probes on one entry and 18 of 18 on the other, ``seen[0].what`` and ``seen[1].what``) and none
sent to port 3478 or 19302 (0 of 36 on the census, ``seen[].non_443``; 0 of 72 in ``response.answered_by_port``), whatever the STUN operator (``description``). The catalogue says the relay carries ``datagrams_relayed_to_ports``
[443] and drops ``datagrams_dropped_to_ports`` "every other port" (``double.parameters``).

THE DOUBLE. The ASSOCIATE is the plain proxy's with the ``udp`` mode ``both`` (reply 0, a relay address); what the module states is the relay: ``udp_forwards`` takes a datagram to port 443 and drops one to any other port (recorded
``dropped_class``), whatever the family or the name. It overrides that and nothing else. The exit, the greeting and every CONNECT are the plain proxy's: the exit is fixed (the plain proxy has one), though the two entries change exit at
every connection (``ingress.by_entry.<entry>.exit_across_6_requests`` "6 exits in 6 requests"): that is the class ``exit-changes-every-connection-without-session``, not this one, and the catalogue gives this class no exit of its own.
NO "SOMETIMES". The catalogue has no answer outside 443 (0 of 36 on the census, ``seen[].non_443``) and the double keeps no state. THE WAIT. The catalogue has no delay for the datagrams; the double never waits (the 11 s of the core's
measurement in ``seen[2..5]`` is the core's wait for an answer that never comes, not a delay of the relay).

THE EXIT POLICY, ``v6first``. The two entries are in ``classes/dual-stack-name-resolves-to-ipv6.json`` (``seen[]``: ``p1-socks5-b`` and ``p3-socks5-a``, "a name with both A and AAAA records arrives in ipv6 in every probe"; ``double.parameters.
dual_stack_name_resolves_to`` "ipv6", ``connect_reply`` "accepted") and in neither of ``dual-stack-name-resolves-to-ipv4.json``: the two entries do not diverge. Both accept the IPv6-only name (``classes/udp-only-to-port-443.json``
``ingress.by_entry.<entry>.ipv6_by_name`` "6 of 6 IPv6-only-name probes accepted") and the IPv4-only name (``ipv4_by_name`` 6 of 6), so the exit has both families and the name goes to IPv6 first: the policy of the plain proxy that
does it is ``v6first`` (``_dualstack_proxies``, ``order``). THE FORM OF THE TARGET: both entries accept a CONNECT to an IPv4 address and to a name (``classes/accepts-connect-by-address-and-name.json`` ``seen[]``, ``p1-socks5-b`` and
``p3-socks5-a``) and none is in ``refuses-connect-to-address-accepts-name.json`` (P5 only), so the road is not ``names_only``. The two entries have several addresses behind the name of the gateway (``classes/gateway-name-has-several-addresses.json``
``seen[]``): that is a class of its own and the road here is not ``by_name``.

THE PORT OF THE LAB'S SITE. The lab serves its ``site`` at a port the system picks (``_dualstack_services.default_plan``, ``site_port=0``), which stands for the 443 of the page (``_proxy_class_http454`` is the module that maps it). The
double does NOT map it: a SOCKS5 proxy gets no list of ports (``ProxyConfig.connect_ports`` is an option of an http or https proxy, ``_dualstack_proxies.py:290-292``, and ``_dualstack_matrix.proxy_configs`` writes it only for a road with
``ssl_ports_only``, ``_dualstack_matrix.py:1245-1248``), so the class has no way to learn it. It does not need it: the cell's workload ``hint`` visits ``h3hint`` at ``hint_port``, which is the REAL 443 (``_dualstack_services.default_plan``,
``hint_port=HTTPS_PORT``, line 327), so the QUIC datagrams of the page go to a port the double relays as it is. The real 443 is carried too, where the lab's STUN answers (``_dualstack_services.STUN_FIXED_PORTS``).

THE ROAD AND THE CELLS (``cells``): both are on the same road, SOCKS5 (``seen[].ingress``), the exit policy ``v6first``, ``udp`` ``both``, and the outcome is judged against retail through THE SAME double (``_proxy_classes.class_cell``).

Both cells launch ours with the STUN list of the core in production, carried to the lab (``Cell.exit_stun_core``): for each entry of ``invisible_core._udp_exit.DEFAULT_STUN_SERVERS`` (read from the core installed when the case is built, never copied)
the lab's STUN of the same family at the same port, in the order of the list (``_dualstack_matrix.build_case``, ``core_stun_on_the_lab``). The cell measures the product, not the list of the census. The list of the core today has entries at 443 as well as at 3478 (``DEFAULT_STUN_SERVERS``): the relay drops
the datagrams to 3478 and carries the ones to 443, so a family answers at 443 and the verdict expected of the core is ``coherent`` and the ``udp`` of its road ``whole`` (run 50635586900: ``exit.udp`` verdict "coherent", road ``whole``, ``servers_asked`` at 3478 and at 443, 4 datagrams carried to 443 and 4 dropped to 3478): a prediction, not a fact, and the list of the core can change. The true verdict, and what it was measured with, is recorded for each cell: ``exit_udp`` of the record of ours (``_dualstack_cells.exit_udp_record``: the verdict, the probe, the
exit, the road the engine is told and ``servers_asked``, the servers the launch asked, not the ones the session used) and ``exit.udp`` of the entry of the cell in the report (reported, never judged).

* ``udp-443-socks5``: the workload ``hint`` loaded through the double: ``WORKLOADS["hint"]`` has ``h3_visits`` 3 and no WebRTC (``webrtc`` None), so the cell reads that HTTP/3 passes through the relay (``road_references`` gives a SOCKS5
  road with ``udp`` ``both`` the home line of its families, ``cli46``, a network that carries UDP, so ``quic_road`` of the cell is true and the visits are repeated until the log of the sites records a request over QUIC). The core measures the UDP of its exit with
  the list above, at 3478 and at 443; the relay drops the datagrams to 3478 and carries the ones to 443, so the verdict expected of the core is ``coherent`` and the ``udp`` of its road ``whole`` (``_exit.py`` ``udp_road`` and ``to_road``); what it really was is in ``exit_udp`` of the record, reported and never judged. The datagrams of ours toward 443 are the core's measurement and the QUIC of the
  page, and HTTP/3 against the home line is the reading the cell judges. ``rule_fired`` does NOT ask for that datagram in the log: with the list of the core it is the judged reading, so asking it in ``rule_fired`` would make a product red (no HTTP/3 where the home line has it) a "lab error" of the rule, and would hide it.  That the double carries 443 and drops the others is proved in the same run by the probe of the laboratory (``PROBED_CELLS``, ``probe_through``, ``probe_problems``: THE PROBE below), and by the unit test of ``udp_forwards`` for the decision.
* ``udp-443-socks5-webrtc``: the workload ``permission`` (``WORKLOADS["permission"]``, ``_dualstack_matrix.py:398``: the destination ``dual``, WebRTC with the lab's STUN at ``ports.stun``, no HTTP/3 visit). The page asks
  nothing of the relay: the UDP of the lab's STUN is the core's own measurement, and it goes to 3478 and to 443 (the list of the core, as in the other cell); the relay drops the first and carries the second. The verdict expected of the core, with the list of today, is then ``coherent`` (a family answers at 443, ``_exit.udp_verdict_of``; the true one is in ``exit_udp`` of the record),
  the ``udp`` of its road is ``whole`` (``_exit.py:191-194`` ``udp_road``, ``_exit.py:251`` ``to_road``) and the engine lets the WebRTC of the page send its UDP through the relay (``_udp_exit.py:19-21`` and ``webrtc_udp_leaves_by_the_exit``). But the page gathers at the port the system gave the lab's STUN, not at 443, and the relay
  drops every datagram to it (run 50635586900: 24 and 28 datagrams dropped by the class, at two ports other than 443): the page gets no server-reflexive candidate. WHAT THE CELL READS OF THAT, and where: the verdict reaches the page as the candidates, the columns ``webrtc.reflexive`` and
  ``webrtc.relation.srflx`` (``UDP_WEBRTC_COLUMNS``, ``_dualstack_matrix.py:82``), which are of the UDP slot (``slot_of``, ``_dualstack_matrix.py:1272``) and are read by ``compare`` against ``Cell.udp_reference``
  (``_dualstack_matrix.py:307``): the cell sets ``ref_udp`` to ``WEBRTC_UDP_REFERENCE`` (``cli46u``, ``permission``), the network that carries no UDP, because the rule of the laboratory reads a road with no UDP on the port the page uses against the network that has none (``UDP_WEBRTC_COLUMNS``, ``_dualstack_matrix.py:82-84``); ``ref_family`` stays the home line ``cli46`` that ``class_cell`` takes from ``road_references`` (``_dualstack_matrix.py:437-438``), and the host candidates are read against it. The reference holds as long as the STUN of the page is not at 443: with the STUN of the page at 443 the relay would carry it and the page would see its server-reflexive candidates, to be read against ``cli46``. The cell is off Windows (``WEBRTC_WINDOWS_KEY``, as ``e1-permission``). No check is needed to read them: the loop of
  the columns of ``judge_cell`` compares every column of the record once the outcome is green. The check ``declaration`` is not the verdict: it reads ``v6`` of ``STEALTHFOX_WEBRTC_NETWORK`` (``check_declaration``,
  ``_dualstack_matrix.py:1581``), which follows the families of the exit and "does not depend on the UDP verdict" (``invisible_core/_webrtc_network.py:22``), so the cell carries ``exit-asked`` only, as the other cell.
  The rule: ``rule_fired`` is None for this cell when the log holds a datagram dropped by the class toward a port other than 443 (the core's request, or the WebRTC of the page).

The outcome is judged against retail through THE SAME double. ``LEGS_WITHOUT_THE_REQUEST`` names the leg that sends no ASSOCIATE (retail), in both cells.

THE PROBE. Neither leg proves, in the run, that the double carries port 443: retail sends no ASSOCIATE and ours may send no datagram to 443 (the core's datagrams to 443 are its measurement, not a reading of the page), so ``rule_fired`` cannot ask for that datagram. The laboratory proves it, not the browser: before the
leg of ours of each of the two cells (``test_dualstack_matrix_e2e.probe_relay``, called by ``execute`` BEFORE the marks of the logs of the run are taken, so its records are in no reading of the run and not in ``rule_fired``), a client of the bench (``probe_through``, run in the namespace of the
home of the cell) opens an association through the double of the road of the cell and sends two datagrams: a STUN Binding to the lab's STUN at port ``RELAYED_PORT`` (443), which must be carried (a ``forwarded`` record in the log of the double) and answered, and a STUN Binding to the
lab's STUN at ``PROBE_DROPPED_PORT`` (3478), which must be dropped by the class (a ``dropped_class`` record). The datagram that must be dropped is sent first and the one that must be carried second: the association is served one datagram at a time, so the answer to the second says the record of the first is written.
``probe_problems`` says what is missing: a missing thing is a lab error (``verify_class_rule_fired``, ``reference_problems``), never a finding about ours. The wait for the answer is the event of the answer; ``PROBE_GUARD_S`` only bounds a double that never answers.

Imports only ``_dualstack_proxies`` at the top (the contract of ``_proxy_classes``): the matrix is imported inside ``cells()``.
"""
from __future__ import annotations

import dataclasses
import json
import select
import socket
import struct
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_proxies as proxies  # noqa: E402

KLASS = "udp-only-to-port-443"
CELL_ID = "udp-443-socks5"
#: The workload of the cell: HTTP/3 visits (``h3_visits`` > 0) and no WebRTC (``webrtc`` None), ``_dualstack_matrix.WORKLOADS["hint"]``.
WORKLOAD = "hint"
#: The cell that reads the UDP verdict of the core and the WebRTC candidates on the same road, and the workload it loads: ``_dualstack_matrix.WORKLOADS["permission"]`` (destination ``dual``, WebRTC with the lab's STUN at the port the
#: system gave it, no HTTP/3 visit). Both cells launch ours with the STUN list of the core (``exit_stun_core``, see THE ROAD AND THE CELLS in the docstring of the module).
WEBRTC_CELL_ID = "udp-443-socks5-webrtc"
WEBRTC_WORKLOAD = "permission"
#: The network the UDP columns of the WebRTC cell (``webrtc.reflexive``, ``webrtc.relation.srflx``) are read against: ``cli46u``, the dual-stack network whose router drops every datagram. The rule of the laboratory (``_dualstack_matrix.py``, the comment of
#: ``UDP_WEBRTC_COLUMNS``) reads a road that carries no UDP on the port the page uses against the network that has none, and this road carries 443 only while the page gathers at the port the system gave the lab's STUN (``ports.stun``), which the relay drops.
#: The core asks the 443 too (``DEFAULT_STUN_SERVERS``) and the road of its exit is ``whole``, but that is the core's measurement, not the port of the page. It holds as long as the STUN of the page is not at 443.
WEBRTC_UDP_REFERENCE = "cli46u"
#: The configuration of the lab that keeps the WebRTC cell off Windows, the one of ``e1-permission`` (``lab.WINDOWS_WHY_OS``): a retail Firefox that gathers lists every address of the adapter of the lab as a host candidate, so there is no home to compare them with.
WEBRTC_WINDOWS_KEY = "a machine whose host addresses are only its own"

#: The only port the relay carries: classes/udp-only-to-port-443.json, double.parameters.datagrams_relayed_to_ports ([443]).
RELAYED_PORT = 443
#: The ports the relay drops, named by the census: classes/udp-only-to-port-443.json, response.answered_by_port (3478 and 19302, 0 of 60 and 0 of 12), ``double.parameters.datagrams_dropped_to_ports`` ("every other port").
DROPPED_PORTS = (3478, 19302)
#: The reply to the UDP ASSOCIATE: classes/udp-only-to-port-443.json, double.parameters.udp_associate_reply ("REP=0 succeeded").
ACCEPTED_REPLY = 0
#: The port of the second datagram of the probe of the laboratory, the one the relay must drop: the port of the core's own measurement (``invisible_core._udp_exit.DEFAULT_STUN_SERVERS``), 3478, named by the census as dropped (``DROPPED_PORTS``).
PROBE_DROPPED_PORT = DROPPED_PORTS[0]
#: The end of the wait of the probe for the answer to its Binding at ``RELAYED_PORT``: a guard against a double that never answers, never a pace (the answer of a double that carries the port ends the wait at once).
PROBE_GUARD_S = 30.0
#: The two cells whose leg of ours is preceded by the probe of the laboratory (``test_dualstack_matrix_e2e.probe_relay``, ``_dualstack_matrix.relay_probe_module``): both.
PROBED_CELLS = (CELL_ID, WEBRTC_CELL_ID)


class UdpOnlyTo443Proxy(proxies.Proxy):
    """A SOCKS5 proxy that relays a datagram to port 443 and drops one to any other port (the class); the ASSOCIATE, the CONNECT, the greeting and the exit are the plain proxy's. It overrides ``udp_forwards`` and nothing else."""

    def udp_forwards(self, host: str, port: int, family: Optional[int]) -> bool:
        """True for a datagram to port 443, of any family and of a name (classes/udp-only-to-port-443.json, double.parameters.datagrams_relayed_to_ports: [443]); False for every other port
        (double.parameters.datagrams_dropped_to_ports: "every other port")."""
        return port == RELAYED_PORT


PROXY = UdpOnlyTo443Proxy


#: The leg of the cell that sends no ASSOCIATE through the relay: retail. ``classes/udp-only-to-port-443.json``, ``stock.sends_this_request`` false and ``stock.udp_associate_in_the_relay_log`` 0 (``p1-socks5-b``) and 0 (``p3-socks5-a``): retail
#: sent no ASSOCIATE in its page load behind either entry; and the retail run of the cell goes through the double (``ref_outcome`` has a road), so ``quic_road`` of it is false and its workload makes no extra visit looking for HTTP/3
#: (``_dualstack_matrix.extra_visits``). The request is the core's own, its UDP measurement (``request.sent_by.product``). Ours is not here: its launch sends the request.
_RETAIL_SENDS_NO_ASSOCIATE = ("retail sends no UDP ASSOCIATE through the relay: classes/udp-only-to-port-443.json stock.sends_this_request is false and stock.udp_associate_in_the_relay_log is 0 (p1-socks5-b) and 0 (p3-socks5-a), "
                              "and its run goes through the double (ref_outcome has a road), so quic_road is false and the workload hint makes no visit looking for HTTP/3 (_dualstack_matrix.extra_visits); "
                              "the ASSOCIATE and the datagrams are the core's UDP measurement (request.sent_by.product)")
#: The same leg of the WebRTC cell. Its workload has WebRTC and no HTTP/3 visit; retail's page sends no ASSOCIATE through a SOCKS5 proxy for it either: the SOCKS client of Firefox 159 writes the command CONNECT only (netwerk/socket/nsSOCKSIOLayer.cpp:829 for
#: SOCKS5, :644 for SOCKS4; the one UDP-capable use of the proxy settings in the WebRTC code, ``WebrtcTCPSocket::OpenWithoutHttpProxy``, opens a TCP transport), so the ICE of retail reaches the lab's STUN directly, and its run goes through the double
#: (``ref_outcome`` has a road) so ``quic_road`` is false and the workload makes no visit looking for HTTP/3; the ASSOCIATE and the datagram are the core's UDP measurement (``request.sent_by.product``).
_RETAIL_SENDS_NO_ASSOCIATE_WEBRTC = ("retail sends no UDP ASSOCIATE through the relay in the WebRTC cell: the SOCKS client of Firefox 159 writes the command CONNECT only (netwerk/socket/nsSOCKSIOLayer.cpp:829 and :644) and the WebRTC code "
                                     "opens a TCP transport through the proxy settings (WebrtcTCPSocket::OpenWithoutHttpProxy), so its ICE sends its datagrams directly; its run goes through the double (ref_outcome has a road), so quic_road is false and "
                                     "the workload permission makes no visit looking for HTTP/3 (_dualstack_matrix.extra_visits); the ASSOCIATE and the datagram are the core's UDP measurement (request.sent_by.product)")
LEGS_WITHOUT_THE_REQUEST: Dict[str, Dict[str, str]] = {CELL_ID: {"retail": _RETAIL_SENDS_NO_ASSOCIATE}, WEBRTC_CELL_ID: {"retail": _RETAIL_SENDS_NO_ASSOCIATE_WEBRTC}}


def rule_fired(cell: "Cell", leg: str, records: Sequence[Dict[str, Any]]) -> Optional[str]:    # noqa: F821
    """Whether the rule of the class, a relay that carries port 443 and drops the others, fired on ``leg`` (``ours`` or ``retail``) of ``cell``: ``records`` are the records of the log of the double of that leg on the road of the cell.

    Both cells: None when the log holds a datagram dropped by the class toward a port other than 443 (the core's request of the UDP measurement, or the WebRTC of the page), otherwise the text that says there is none. The rule does not ask for a datagram carried
    toward 443 (see the docstring of the module: the one datagram of ours toward 443 is the QUIC of the page, a reading the cell judges): that the double carries 443 and drops the others is proved by the probe of the laboratory in the same run (``probe_through``,
    ``probe_problems``, THE PROBE in the docstring of the module), whose records are written before the marks of the run and are not in ``records``. It says what the records of the leg hold, also on a leg of ``LEGS_WITHOUT_THE_REQUEST`` (there the text is the
    expected answer: the verification of the matrix reads None as a false declaration)."""
    if cell.id not in (CELL_ID, WEBRTC_CELL_ID):
        raise ValueError("rule_fired is the rule of the cells %s and %s, not of %s" % (CELL_ID, WEBRTC_CELL_ID, cell.id))
    if leg not in ("ours", "retail"):
        raise ValueError("the leg is ours or retail, not %r" % (leg,))
    out = [record for record in records if record.get("command") == "UDP" and record.get("direction") == "out"]
    carried = sorted({record.get("port") for record in out if record.get("outcome") == proxies.FORWARDED and record.get("port") is not None})
    dropped = sorted({record.get("port") for record in out if record.get("outcome") == proxies.DROPPED_CLASS and record.get("port") is not None})
    missing = []
    if not any(port != RELAYED_PORT for port in dropped):
        missing.append("no datagram dropped toward a port other than %d" % RELAYED_PORT)
    if not missing:
        return None
    return "the relay of the class held, in the %s leg, %s (it carried toward %s, it dropped toward %s)" % (
        leg, " and ".join(missing), ", ".join(str(port) for port in carried) or "none", ", ".join(str(port) for port in dropped) or "none")


# ---------------------------------------------------------------------------------------------------------------------------------------------- the probe of the laboratory

def binding_request(transaction: bytes) -> bytes:
    """A STUN Binding request with no attribute (RFC 5389: type 0x0001, length 0, the magic cookie, the 12 bytes of ``transaction``), the datagram the probe sends."""
    return b"\x00\x01\x00\x00\x21\x12\xa4\x42" + transaction


def _read_exactly(connection: socket.socket, count: int) -> bytes:
    data = b""
    while len(data) < count:
        chunk = connection.recv(count - len(data))
        if not chunk:
            break
        data += chunk
    return data


def _udp_header(host: str, port: int) -> bytes:
    return b"\x00\x00\x00\x01" + socket.inet_aton(host) + struct.pack(">H", port)


def probe_through(proxy_host: str, proxy_port: int, stun_host: str, guard_s: float = PROBE_GUARD_S, carried_port: Optional[int] = None, dropped_port: Optional[int] = None,
                  before_close: Optional[Callable[[], None]] = None) -> Dict[str, Any]:
    """The client of the probe of the laboratory, run in the namespace of the home of the cell (``python <this file> <proxy host> <proxy port> <stun host> <guard>``, ``probe_argv``): a SOCKS5 UDP ASSOCIATE through the proxy ``proxy_host``:``proxy_port``
    and two STUN Binding requests through the relay to ``stun_host`` (an IPv4 address of the lab's STUN), the one to ``dropped_port`` (``PROBE_DROPPED_PORT``) first and the one to ``carried_port`` (``RELAYED_PORT``) second; then it waits for the answer to the second, an event
    (``guard_s`` only bounds a relay that never answers; 0 looks once and does not wait). Nothing here is a verdict: it returns ``{"associated", "reply", "answered", "carried_port", "dropped_port", "error"}`` (``error``: None, or the text of what could not be done, a refused
    ASSOCIATE or a socket that failed), and ``probe_problems`` judges it with the records the double wrote. The ports are read when the function is called, so a test that gives the relay another port to carry gives the probe the same one. ``before_close`` (None: nothing) is called once the two datagrams are sent and the answer was looked for, and before the sockets and the control connection are closed: a test that has to be told by an event that the relay handled
    the datagrams waits for it there, so the association ends after the event and never after a time (the laboratory passes none)."""
    carried = RELAYED_PORT if carried_port is None else carried_port
    dropped = PROBE_DROPPED_PORT if dropped_port is None else dropped_port
    found: Dict[str, Any] = {"associated": False, "reply": None, "answered": False, "carried_port": carried, "dropped_port": dropped, "error": None}
    control = None
    datagrams = None
    try:
        control = socket.create_connection((proxy_host, proxy_port), timeout=max(guard_s, 1.0))
        control.sendall(b"\x05\x01\x00")
        greeting = _read_exactly(control, 2)
        if greeting != b"\x05\x00":
            found["error"] = "the greeting of the proxy was %s, not 0500" % greeting.hex()
            return found
        control.sendall(b"\x05\x03\x00\x01" + bytes(4) + bytes(2))
        reply = _read_exactly(control, 10)
        found["reply"] = reply[1] if len(reply) > 1 else None
        if len(reply) < 10 or reply[1] != ACCEPTED_REPLY or reply[3] != 1:
            found["error"] = "the UDP ASSOCIATE was answered %s, not an IPv4 relay with reply %d" % (reply.hex() or "nothing", ACCEPTED_REPLY)
            return found
        found["associated"] = True
        relay = (socket.inet_ntoa(reply[4:8]), struct.unpack(">H", reply[8:10])[0])
        datagrams = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        datagrams.bind((control.getsockname()[0], 0))  # the address the control connection left from, not every interface
        transaction = b"labrelay0001"
        datagrams.sendto(_udp_header(stun_host, dropped) + binding_request(b"labrelay0000"), relay)
        datagrams.sendto(_udp_header(stun_host, carried) + binding_request(transaction), relay)
        while select.select([datagrams], [], [], guard_s)[0]:
            packet = datagrams.recv(65535)
            if len(packet) >= 30 and packet[:4] == b"\x00\x00\x00\x01" and struct.unpack(">H", packet[8:10])[0] == carried and packet[10:12] == b"\x01\x01" and packet[18:30] == transaction:
                found["answered"] = True
                break
        if before_close is not None:
            before_close()
    except OSError as failure:
        found["error"] = "%s: %s" % (type(failure).__name__, failure)
    finally:
        for sock in (datagrams, control):
            if sock is not None:
                sock.close()
    return found


def probe_argv(proxy_host: str, proxy_port: int, stun_host: str, guard_s: float = PROBE_GUARD_S, carried_port: Optional[int] = None, dropped_port: Optional[int] = None) -> List[str]:
    """The command that runs ``probe_through`` in a process of its own and prints its answer as one line of JSON: the laboratory puts the prefix of the namespace of the home in front of it (``test_dualstack_matrix_e2e.probe_relay``). The ports are the constants of the module
    unless given."""
    argv = [sys.executable, str(Path(__file__).resolve()), proxy_host, str(proxy_port), stun_host, repr(guard_s)]
    return argv + ([] if carried_port is None and dropped_port is None else [str(carried_port), str(dropped_port)])


def probe_problems(probe: Optional[Dict[str, Any]]) -> List[str]:
    """What the probe of the laboratory (``probe_through``, run before the leg of ours) says is wrong with the double, as texts; nothing is wrong when it returns ``[]``. ``probe`` is ``{"client": <the answer of probe_through>, "records": <the records of the log of the double on the road of
    the cell, written during the probe>}``, or None for a probe that was not made, which is a problem too. The double passes when: the ASSOCIATE was accepted; the log holds the datagram to the carried port as ``forwarded`` and the client got the answer to it; the log holds the datagram
    to the dropped port as ``dropped_class`` and not as ``forwarded``. Each of these that is missing is a text, and each is a lab error (``_dualstack_matrix.verify_class_rule_fired``), never a finding about ours."""
    if probe is None:
        return ["the probe of the laboratory was not made before the leg of ours: nothing proves in this run that the double carries port %d and drops port %d" % (RELAYED_PORT, PROBE_DROPPED_PORT)]
    client = probe.get("client") or {}
    carried = client.get("carried_port", RELAYED_PORT)
    dropped = client.get("dropped_port", PROBE_DROPPED_PORT)
    if not client.get("associated"):
        return ["the probe of the laboratory could not open an association through the double: %s" % (client.get("error") or "no answer of the proxy")]
    if client.get("error"):
        return ["the probe of the laboratory opened an association through the double and then failed: %s" % client["error"]]
    out = [r for r in probe.get("records") or [] if r.get("command") == "UDP" and r.get("direction") == "out"]

    def outcomes(port: int) -> List[str]:
        return sorted(str(r.get("outcome")) for r in out if r.get("port") == port)

    problems: List[str] = []
    if proxies.FORWARDED not in outcomes(carried):
        problems.append("the datagram of the probe to port %d is not in the log of the double as carried (its records toward that port: %s): the double does not carry port %d" % (carried, ", ".join(outcomes(carried)) or "none", carried))
    if not client.get("answered"):
        problems.append("the probe got no answer to its STUN Binding to port %d through the double" % carried)
    if proxies.FORWARDED in outcomes(dropped):
        problems.append("the datagram of the probe to port %d was carried by the double (its records toward that port: %s): the double carries a port it must drop" % (dropped, ", ".join(outcomes(dropped))))
    elif proxies.DROPPED_CLASS not in outcomes(dropped):
        problems.append("the datagram of the probe to port %d is not in the log of the double as dropped by the class (its records toward that port: %s)" % (dropped, ", ".join(outcomes(dropped)) or "none"))
    return problems


def cells() -> List["Cell"]:    # noqa: F821
    """The cells of the class, both through the SOCKS5 road with the exit policy ``v6first`` and ``udp`` ``both``, the outcome judged against retail through the same double. ``udp-443-socks5``: the workload ``hint`` (HTTP/3 visits, no WebRTC);
    both launch ours with the STUN list of the core in production carried to the lab (``exit_stun_core``). The WebRTC cell is read, for the UDP columns, against the network that carries no UDP on the port the page uses (``WEBRTC_UDP_REFERENCE``), and keeps off Windows
    (``WEBRTC_WINDOWS_KEY``)."""
    import _dualstack_matrix as m
    from _proxy_classes import class_cell
    road = m.road(proxies.SOCKS5, proxies.V6FIRST, proxies.UDP_BOTH, klass=KLASS)
    found = [dataclasses.replace(class_cell(cell_id, road, workload), exit_stun_core=True) for cell_id, workload in ((CELL_ID, WORKLOAD), (WEBRTC_CELL_ID, WEBRTC_WORKLOAD))]
    return [dataclasses.replace(cell, ref_udp=m.Reference(WEBRTC_UDP_REFERENCE, cell.workload), windows_key=WEBRTC_WINDOWS_KEY) if cell.id == WEBRTC_CELL_ID else cell for cell in found]


if __name__ == "__main__":      # the probe of the laboratory, in the namespace of the home of the cell: the answer is one line of JSON on the standard output
    arguments = sys.argv[1:]
    print(json.dumps(probe_through(arguments[0], int(arguments[1]), arguments[2], float(arguments[3]), *(int(a) for a in arguments[4:6]))))
