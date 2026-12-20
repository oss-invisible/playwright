"""The double of the class ``udp-only-to-port-443`` (``_proxy_class_udp_443``): the datagrams it relays and the ones it drops, the cell, and the rule that says the double did what the class does.

* The decisions: ``udp_forwards`` is True for a datagram to port 443 (an IPv4 literal, an IPv6 literal and a name) and False for 3478, 19302 and any other port; the double overrides that and nothing else, and keeps no state.
* The wire: the ASSOCIATE is accepted (reply 0, a relay address); a datagram to 3478 or to 19302 is dropped by the class and recorded, and nothing is sent. The port 443 is not bound here (a test never binds 3478 or 443): the carried
  datagram is the decision of ``udp_forwards`` and the record the rule reads.
* The cells: the SOCKS5 road with the exit policy ``v6first`` and ``udp`` ``both``, the outcome judged against retail through the same double. ``udp-443-socks5``: the workload ``hint`` (HTTP/3 visits, no WebRTC); the hint site is at the real 443, the port the
  relay carries. ``udp-443-socks5-webrtc``: the workload ``permission`` (WebRTC, no HTTP/3 visit), the same road; the core measures the UDP at 3478, which the relay drops, and at 443, which it carries; the page gathers at the port of the lab's STUN, which the relay drops, so the cell reads the candidates of the UDP against the network that carries none (``cli46u``) and the host candidates against the home line, and it is off Windows. Both launch ours with the STUN
  list of the core in production carried to the lab (``Cell.exit_stun_core``): the list is read from the core installed, never copied here.
* The rule: ``rule_fired`` of both cells is None when the log holds a datagram dropped toward a port other than 443, and says there is none otherwise; it asks for no datagram carried toward 443 (the one of ours toward 443 is the QUIC of the page, the reading
  the cell judges). The contract of ``_proxy_classes`` holds for the module.
* The probe of the laboratory: in the run, before the leg of ours, the laboratory proves that the double carries 443 and drops 3478 (``probe_through``, ``probe_problems``): a double that carries 443 and drops the other port passes; one that does not carry 443 and one that carries 3478 too
  are each a lab error that says so; a probe that was not made, or whose ASSOCIATE was refused, is one too. ``execute`` makes the probe before the marks of the run, so its records are in no slice of the run and not in ``rule_fired`` of ours (a real double, a real client in its own process and a
  responder on the loopback; the port the relay carries is the responder's, as in the test of the wire). ``verify_class_rule_fired`` asks the module for it and the call of ``execute`` for each cell of the module passes it.

No test waits for a time, reads a clock or asserts a number of seconds: a test that has to know the proxy did something is told by an event, with a dead-man bound that is never a pace (the probe of a double that answers nothing is given a guard of 0: it looks once). Loopback only, no port of the lab's plan is bound.
"""
from __future__ import annotations

import contextlib
import dataclasses
import functools
import json
import socket
import struct
import sys
import threading
import types
from pathlib import Path
from typing import Any, Dict, Iterator, List, Tuple

import pytest

import _dualstack_lab as lab
import _dualstack_matrix as m
import _dualstack_proxies as px
import _dualstack_services as services
import _proxy_class_udp_443 as only
import _proxy_classes as pc
import test_dualstack_matrix_e2e as e2e
from test_proxy_class_udp_associate import DEAD_MAN, LOOP4, associate, records_of, running

pytestmark = pytest.mark.unit


def relay_of(answer: bytes):
    return socket.inet_ntoa(answer[4:8]), struct.unpack(">H", answer[8:10])[0]


def udp_record(port: int, outcome: str = px.FORWARDED, direction: str = "out", command: str = "UDP") -> Dict[str, Any]:
    """A record of the log of a double, as ``Proxy._udp_record`` writes it (the fields ``rule_fired`` reads)."""
    return {"command": command, "outcome": outcome, "direction": direction, "port": port, "target_kind": "lit4", "family": 4}


def the_cell() -> "m.Cell":
    return only.cells()[0]


def the_webrtc_cell() -> "m.Cell":
    return only.cells()[1]


def test_the_values_of_the_double_are_the_fields_of_its_catalogue_entry():
    """``double.parameters.datagrams_relayed_to_ports`` [443]; ``double.parameters.udp_associate_reply`` ``REP=0 succeeded``."""
    assert only.RELAYED_PORT == 443 and only.ACCEPTED_REPLY == 0
    assert sorted(only.DROPPED_PORTS) == [3478, 19302] and only.RELAYED_PORT not in only.DROPPED_PORTS
    assert only.KLASS == "udp-only-to-port-443" and only.WORKLOAD == "hint"
    assert only.WEBRTC_CELL_ID == "udp-443-socks5-webrtc" and only.WEBRTC_WORKLOAD == "permission" and only.CELL_ID != only.WEBRTC_CELL_ID


def test_a_datagram_to_port_443_is_relayed_whatever_its_destination_and_one_to_any_other_port_is_dropped():
    with running(only.PROXY, klass=only.KLASS, udp=px.UDP_BOTH) as (proxy, _records):
        for host, family in ((LOOP4, 4), ("::1", 6), ("a.test", None)):
            assert proxy.udp_forwards(host, 443, family) is True, host
            for port in (3478, 19302, 1, 53, 80, 442, 444, 8443, 65535):
                assert proxy.udp_forwards(host, port, family) is False, (host, port)
        assert proxy.decide_associate() is None, "the ASSOCIATE is the udp mode's: both accepts it and relays"


def test_the_proxy_of_the_module_overrides_the_datagrams_and_nothing_else_and_has_no_state():
    assert only.PROXY.__mro__[1] is px.Proxy
    assert [name for name in vars(only.PROXY) if not name.startswith("__")] == ["udp_forwards"]
    assert only.PROXY.reset_state is px.Proxy.reset_state


def test_the_associate_is_accepted_with_reply_0_and_a_relay_address():
    with running(only.PROXY, klass=only.KLASS, udp=px.UDP_BOTH) as (proxy, _records):
        control, answer = associate(proxy)
        with contextlib.closing(control):
            assert answer[:2] == bytes((5, only.ACCEPTED_REPLY)) and answer[3] == 1, "REP 0 and an IPv4 relay address"
            assert relay_of(answer)[1] != 0


@pytest.mark.parametrize("port", only.DROPPED_PORTS)
def test_a_datagram_to_a_port_other_than_443_is_dropped_by_the_class_and_recorded_and_nothing_is_sent(port, monkeypatch):
    """The record of the drop, and no datagram at a receiver: a datagram addressed to a receiver of the test (loopback, the port the system gave it, other than 443) is dropped too and the receiver is empty when the drop is recorded;
    then the relay is made to carry that port and the next datagram to the same receiver is the first that arrives, so the one dropped before it was never sent (the datagrams of one loopback pair arrive in the order they were sent).
    The events that decide are the records of the proxy; the one wait, ``DEAD_MAN``, is the guard against a test that never ends."""
    dropped = threading.Semaphore(0)
    with running(only.PROXY, on_record=lambda r: dropped.release() if r.get("outcome") == px.DROPPED_CLASS else None, klass=only.KLASS, udp=px.UDP_BOTH) as (proxy, records):
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        control, answer = associate(proxy)
        with contextlib.closing(control), contextlib.closing(client), contextlib.closing(receiver):
            client.bind((LOOP4, 0))
            receiver.bind((LOOP4, 0))
            receiver_port = receiver.getsockname()[1]
            assert receiver_port != only.RELAYED_PORT
            for target in (port, receiver_port):
                client.sendto(b"\x00\x00\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", target) + b"ping", relay_of(answer))
                assert dropped.acquire(timeout=DEAD_MAN), "the proxy never dropped the datagram"
            receiver.setblocking(False)
            with pytest.raises(BlockingIOError):
                receiver.recvfrom(65535)
            monkeypatch.setattr(only, "RELAYED_PORT", receiver_port)
            client.sendto(b"\x00\x00\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", receiver_port) + b"carried", relay_of(answer))
            receiver.settimeout(DEAD_MAN)
            arrived, _peer = receiver.recvfrom(65535)
            assert arrived == b"carried", "the first datagram the receiver got is the one the relay carried: the dropped one was never sent"
    datagrams = records_of(records, "UDP")
    assert [(r["outcome"], r["port"], r["target_kind"], r["direction"]) for r in datagrams] == [(px.DROPPED_CLASS, port, "lit4", "out"), (px.DROPPED_CLASS, receiver_port, "lit4", "out"),
                                                                                                (px.FORWARDED, receiver_port, "lit4", "out")]


def test_the_cell_goes_through_a_socks5_road_with_the_policy_of_the_two_entries_and_a_relay_that_carries_udp_and_is_judged_against_retail_through_the_same_double():
    found = only.cells()
    assert [c.id for c in found] == [only.CELL_ID, only.WEBRTC_CELL_ID] and found[0].workload == "hint" and found[0].checks == ("exit-asked",)
    assert all(c.exit_stun_core is True and c.exit_stun_ports == () for c in found), "both cells launch ours with the STUN list of the core, none with the ports of the census"
    cell = found[0]
    road = cell.road
    assert (road.kind, road.policy, road.udp, road.names_only, road.by_name, road.klass, road.where) == ("socks5", "v6first", "both", False, False, only.KLASS, m.WHERE_PX)
    assert road.name == "socks5-both-v6first-udp-only-to-port-443" and cell.ref_outcome == m.Reference("clipx", "hint", road=road)
    family, udp_ref = m.road_references(road)
    assert udp_ref is None and family == m.Reference("cli46", "standard") and cell.ref_family == m.Reference("cli46", "hint") and cell.ref_udp is None, \
        "a relay with udp both carries the families of the exit: no reference of the UDP of its own"
    assert cell.ref_outcome.road == cell.road and cell.windows_home is None and m.reference_deviations(cell) == [] and m.uncovered_reference_deviations([cell])[0] == []


def test_the_workload_looks_for_http3_and_has_no_webrtc_and_the_hint_site_is_at_the_port_the_relay_carries():
    """``hint``: ``h3_visits`` > 0, ``webrtc`` None; the hint site is at the real 443 (``default_plan``, ``hint_port=HTTPS_PORT``), the relay carries 443."""
    cell = the_cell()
    assert m.WORKLOADS[cell.workload]["h3_visits"] > 0 and m.WORKLOADS[cell.workload]["webrtc"] is None and m.WORKLOADS[cell.workload]["destinations"] == ["h3hint"]
    assert services.default_plan().hint_port == services.HTTPS_PORT == only.RELAYED_PORT


def test_ours_is_launched_on_a_road_that_carries_udp_so_the_visits_look_for_http3_and_retail_through_the_double_does_not():
    cell = the_cell()
    assert m.quic_road(cell.udp_reference) is True and m.extra_visits(cell.workload, cell.udp_reference) == m.WORKLOADS[cell.workload]["h3_visits"]
    ports = m.Ports(1, services.HTTPS_PORT, 2, 3, {cell.road.name: ("127.0.0.1", 4)}, 5, 6)
    case = m.build_case(cell, ports, "ca.pem", "geoip.mmdb", engine=74, platform="linux")
    assert case["quic_road"] is True and case["h3_visits"] == m.WORKLOADS["hint"]["h3_visits"] and case["destinations"] == ["h3hint"]
    assert case["hint_port"] == only.RELAYED_PORT and case.get("webrtc") is None
    assert m.quic_road(cell.ref_outcome) is False and m.extra_visits(cell.workload, cell.ref_outcome) == 0
    reference = m.build_reference_case(cell.ref_outcome, ports, "ca.pem")
    assert reference["quic_road"] is False and reference["h3_visits"] == 0 and reference.get("webrtc") is None and "udp_stun" not in reference


def core_list_on_the_lab(engine: int) -> list:
    """The STUN list of the core installed, each entry on the lab's STUN of its family at its port (the IPv6 entries from the engine that takes them), each once, in order: what a cell with ``exit_stun_core`` is launched with."""
    from invisible_core._udp_exit import DEFAULT_STUN_SERVERS
    out: list = []
    for entry in DEFAULT_STUN_SERVERS:
        port = int(entry.rsplit(":", 1)[1])
        text = "[%s]:%d" % (services.STUN6, port) if entry.startswith("[") else "%s:%d" % (services.STUN4, port)
        if text not in out and (not entry.startswith("[") or engine >= m.ENGINE_WITH_STUN6):
            out.append(text)
    return out


@pytest.mark.parametrize("platform", ["linux", "windows"])
@pytest.mark.parametrize("engine", [73, 74])
@pytest.mark.parametrize("which", [0, 1])
def test_ours_is_launched_with_the_stun_list_of_the_core_carried_to_the_lab_on_both_systems(which, engine, platform):
    """The cell measures the product: the list of ``DEFAULT_STUN_SERVERS`` of the core installed, on the lab's STUN of each family, at the port of each entry (3478), the IPv6 entry only from the engine that takes it, whatever the system."""
    cell = only.cells()[which]
    case = m.build_case(cell, m.Ports(1, 443, 2, 3, {cell.road.name: ("127.0.0.1", 4)}, 5, 6), "ca.pem", "geoip.mmdb", engine=engine, platform=platform)
    assert case["udp_stun"] == core_list_on_the_lab(engine) and case["udp_stun"][0].startswith(services.STUN4)
    assert any(entry.startswith("[") for entry in case["udp_stun"]) is (engine >= m.ENGINE_WITH_STUN6)
    assert all(int(entry.rsplit(":", 1)[1]) in services.STUN_FIXED_PORTS for entry in case["udp_stun"]), "every port of the list is one the lab's STUN answers at"


@pytest.mark.parametrize("leg", ["ours", "retail"])
def test_the_rule_fired_when_the_log_holds_a_datagram_dropped_toward_a_port_other_than_443_and_asks_for_no_datagram_carried_toward_443(leg):
    cell = the_cell()
    for port in (3478, 19302, 8443):
        assert only.rule_fired(cell, leg, [udp_record(port, px.DROPPED_CLASS)]) is None, "the drop is the rule; the datagram carried toward 443 is the QUIC of the page, a reading the cell judges, not a condition of the rule"
    assert only.rule_fired(cell, leg, [udp_record(443), udp_record(3478, px.DROPPED_CLASS), udp_record(443, px.DELIVERED, "in")]) is None
    assert only.rule_fired(cell, leg, [udp_record(3478, px.DROPPED_CLASS), udp_record(19302, px.DROPPED_CLASS), udp_record(443), udp_record(443)]) is None


def test_the_rule_says_what_is_missing_when_no_datagram_was_dropped_toward_a_port_other_than_443():
    cell = the_cell()
    for records in ([], [udp_record(443)], [udp_record(3478)], [udp_record(443, px.DROPPED_CLASS)], [udp_record(3478, px.DROPPED_CLASS, "in")], [udp_record(3478, px.DROPPED_CLASS, command="CONNECT")]):
        said = only.rule_fired(cell, "ours", records)
        assert said is not None and "no datagram dropped toward a port other than 443" in said and "no datagram carried" not in said and "ours" in said, records
    neither = only.rule_fired(cell, "retail", [])
    assert "it carried toward none, it dropped toward none" in neither and "retail" in neither


def test_the_rule_is_the_rule_of_this_cell_and_of_the_two_legs_only():
    with pytest.raises(ValueError):
        only.rule_fired(dataclasses.replace(the_cell(), id="another-cell"), "ours", [])
    with pytest.raises(ValueError):
        only.rule_fired(the_cell(), "third", [])


def test_the_leg_that_sends_no_associate_is_retail_and_the_catalogue_and_the_road_say_so():
    assert set(only.LEGS_WITHOUT_THE_REQUEST) == {only.CELL_ID, only.WEBRTC_CELL_ID} and all(set(legs) == {"retail"} for legs in only.LEGS_WITHOUT_THE_REQUEST.values())
    reason = only.LEGS_WITHOUT_THE_REQUEST[only.CELL_ID]["retail"]
    assert reason.strip() and "stock.sends_this_request is false" in reason and "stock.udp_associate_in_the_relay_log is 0" in reason
    why = only.LEGS_WITHOUT_THE_REQUEST[only.WEBRTC_CELL_ID]["retail"]
    assert why.strip() and "nsSOCKSIOLayer.cpp" in why and "CONNECT only" in why, "the declaration of the WebRTC cell rests on the SOCKS client of Firefox, which sends no ASSOCIATE"


def test_the_module_keeps_the_contract_of_the_classes_of_proxies():
    import sys
    module = sys.modules[only.__name__]
    found = only.cells()
    pc.check_cells(only.__name__, found)
    pc.check_rule_contract(only.__name__, module, found, (only.KLASS,))
    assert all(cell.road.klass == only.KLASS and cell.ref_outcome.road == cell.road for cell in found)
    assert issubclass(only.PROXY, px.Proxy) and only.PROXY is not px.Proxy


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cell that reads the WebRTC candidates

def test_the_webrtc_cell_is_on_the_road_of_the_other_cell_with_the_workload_permission_and_the_stun_list_of_the_core():
    cell, other = the_webrtc_cell(), the_cell()
    assert cell.id == only.WEBRTC_CELL_ID and cell.workload == "permission" and cell.checks == ("exit-asked",) and cell.exit_stun_ports == () and cell.exit_stun_core is True and cell.exit_stun is False
    assert cell.road == other.road and cell.road.name == "socks5-both-v6first-udp-only-to-port-443" and cell.ref_outcome == m.Reference("clipx", "permission", road=cell.road)
    assert cell.ref_family == m.Reference("cli46", "permission") and cell.ref_udp == m.Reference("cli46u", "permission") and cell.udp_reference == cell.ref_udp, \
        "the candidates of the UDP are read against the network that carries no UDP on the port the page uses, the host ones against the home line"
    assert m.reference_deviations(cell) == [] and m.uncovered_reference_deviations([cell])[0] == []


def test_the_workload_of_the_webrtc_cell_gathers_with_the_lab_stun_and_visits_no_http3_and_the_candidates_are_of_the_udp_slot():
    spec = m.WORKLOADS[the_webrtc_cell().workload]
    assert spec["webrtc"]["permission"] is True and spec["h3_visits"] == 0 and spec["destinations"] == ["dual"]
    assert m.UDP_WEBRTC_COLUMNS == ("webrtc.reflexive", "webrtc.relation.srflx") and all(m.slot_of(column) == m.UDP for column in m.UDP_WEBRTC_COLUMNS)
    assert only.WEBRTC_WORKLOAD in m.WORKLOADS and m.extra_visits(only.WEBRTC_WORKLOAD, the_webrtc_cell().udp_reference) == 0


@pytest.mark.parametrize("platform", ["linux", "windows"])
@pytest.mark.parametrize("engine", [73, 74])
def test_ours_in_the_webrtc_cell_measures_the_udp_with_the_list_of_the_core_on_the_lab_on_both_systems_and_the_page_gathers_at_the_port_of_the_lab_stun(engine, platform):
    """The page gathers at the port the system gave the lab's STUN (``ports.stun``); the launch of ours is given the list of the core, at the ports of its entries, whatever that port is."""
    cell = the_webrtc_cell()
    ports = m.Ports(1, services.HTTPS_PORT, 4321, 3, {cell.road.name: ("127.0.0.1", 4)}, 5, 6)
    case = m.build_case(cell, ports, "ca.pem", "geoip.mmdb", engine=engine, platform=platform)
    assert case["udp_stun"] == core_list_on_the_lab(engine) and not any(entry.endswith(":4321") for entry in case["udp_stun"])
    assert case["webrtc"] == {"permission": True, "stun": list(m.WORKLOADS["permission"]["webrtc"]["stun"]), "stun_port": 4321} and case["h3_visits"] == 0
    assert case["quic_road"] is False, "the UDP reference of the cell is the network that drops the UDP (quic_road of cli46u), as in the cell of the exit with IPv6 and no UDP; the workload has no HTTP/3 visit, so no visit changes"
    assert case["destinations"] == ["dual"] and case["road"]["kind"] == "socks5"
    reference = m.build_reference_case(cell.ref_outcome, ports, "ca.pem")
    assert "udp_stun" not in reference and reference["h3_visits"] == 0 and reference["quic_road"] is False


def test_a_port_of_the_core_list_that_the_lab_stun_does_not_answer_at_is_refused_naming_the_port_and_the_cell(monkeypatch):
    from invisible_core import _udp_exit
    cell = the_cell()
    monkeypatch.setattr(_udp_exit, "DEFAULT_STUN_SERVERS", ("203.0.113.1:3478", "203.0.113.2:5349"))
    with pytest.raises(ValueError) as refused:
        m.build_case(cell, m.Ports(1, 443, 2, 3, {cell.road.name: ("127.0.0.1", 4)}, 5, 6), "ca.pem", "geoip.mmdb", engine=74, platform="linux")
    assert "5349" in str(refused.value) and cell.id in str(refused.value)


def test_the_list_of_the_core_is_read_when_the_case_is_built_in_its_order_each_entry_once_and_the_ipv6_entry_from_the_engine_that_takes_it(monkeypatch):
    from invisible_core import _udp_exit
    cell = the_cell()
    ports = m.Ports(1, 443, 2, 3, {cell.road.name: ("127.0.0.1", 4)}, 5, 6)
    monkeypatch.setattr(_udp_exit, "DEFAULT_STUN_SERVERS", ("[2001:db8::1]:19302", "203.0.113.1:443", "203.0.113.2:443", "203.0.113.3:3478", "[2001:db8::2]:19302"))
    assert m.build_case(cell, ports, "ca.pem", "geoip.mmdb", engine=74, platform="linux")["udp_stun"] == ["[%s]:19302" % services.STUN6, "%s:443" % services.STUN4, "%s:3478" % services.STUN4]
    assert m.build_case(cell, ports, "ca.pem", "geoip.mmdb", engine=73, platform="windows")["udp_stun"] == ["%s:443" % services.STUN4, "%s:3478" % services.STUN4]


def test_a_cell_with_the_ports_of_a_census_and_the_list_of_the_core_together_is_refused():
    cell = dataclasses.replace(the_cell(), exit_stun_ports=services.STUN_FIXED_PORTS)
    with pytest.raises(ValueError) as refused:
        m.build_case(cell, m.Ports(1, 443, 2, 3, {cell.road.name: ("127.0.0.1", 4)}, 5, 6), "ca.pem", "geoip.mmdb", engine=74, platform="linux")
    assert "exit_stun_ports" in str(refused.value) and "exit_stun_core" in str(refused.value) and cell.id in str(refused.value)


@pytest.mark.parametrize("leg", ["ours", "retail"])
def test_the_rule_of_the_webrtc_cell_fired_when_the_log_holds_a_datagram_dropped_toward_a_port_other_than_443(leg):
    cell = the_webrtc_cell()
    for port in (3478, 19302, 3479, 8443):
        assert only.rule_fired(cell, leg, [udp_record(port, px.DROPPED_CLASS)]) is None, port
    assert only.rule_fired(cell, leg, [udp_record(443), udp_record(3478, px.DROPPED_CLASS), udp_record(443, px.DELIVERED, "in")]) is None, "the datagram carried toward 443 is no part of the rule here"


def test_the_rule_of_the_webrtc_cell_says_what_is_missing_when_no_datagram_was_dropped_toward_a_port_other_than_443():
    cell = the_webrtc_cell()
    for records in ([], [udp_record(443)], [udp_record(3478)], [udp_record(443, px.DROPPED_CLASS)], [udp_record(3478, px.DROPPED_CLASS, "in")], [udp_record(3478, px.DROPPED_CLASS, command="CONNECT")]):
        said = only.rule_fired(cell, "ours", records)
        assert said is not None and "no datagram dropped toward a port other than 443" in said and "no datagram carried" not in said and "ours" in said, records
    carried = only.rule_fired(cell, "retail", [udp_record(443)])
    assert carried is not None and "it carried toward 443, it dropped toward none" in carried and "retail" in carried


# ---------------------------------------------------------------------------------------------------------------------------------------------- the probe of the laboratory

class Responder:
    """A STUN server of the test on the loopback: it answers every Binding request with a Binding success response (the type, no attribute, the transaction of the request), at the port the system gave it. It ends on a datagram of its own owner, not on a time."""

    def __init__(self) -> None:
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind((LOOP4, 0))
        self.port = self.socket.getsockname()[1]
        self.thread = threading.Thread(target=self.serve, name="responder-%d" % self.port, daemon=True)

    def serve(self) -> None:
        while True:
            data, peer = self.socket.recvfrom(65535)
            if data == b"stop":
                return
            if len(data) >= 20 and data[:2] == b"\x00\x01":
                self.socket.sendto(b"\x01\x01\x00\x00" + data[4:20], peer)

    def close(self) -> None:
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        with contextlib.closing(sender):
            sender.sendto(b"stop", (LOOP4, self.port))
        self.thread.join(DEAD_MAN)
        self.socket.close()
        assert not self.thread.is_alive(), "the responder did not end"


@contextlib.contextmanager
def responders(count: int) -> Iterator[List[Responder]]:
    found = [Responder() for _ in range(count)]
    for each in found:
        each.thread.start()
    try:
        yield found
    finally:
        for each in found:
            each.close()


class CarriesEverything(px.Proxy):
    """The plain proxy: its relay carries every port (the default of ``udp_forwards``)."""


class CarriesNothing(px.Proxy):
    """A relay that drops every datagram, port 443 too."""

    def udp_forwards(self, host: str, port: int, family: Any) -> bool:
        return False


@contextlib.contextmanager
def serving(cls: type, name: str = "unit-udp-443-probe", log: Any = None, udp: str = px.UDP_BOTH) -> Iterator[Tuple[Any, List[Dict[str, Any]], threading.Semaphore]]:
    """A started SOCKS5 proxy of ``cls`` named ``name`` on the loopback; the records it wrote (and ``log`` called with each, when given) and a semaphore released once for each UDP record it wrote, so a test is told by an event that a datagram was handled."""
    records: List[Dict[str, Any]] = []
    handled = threading.Semaphore(0)

    def write(record: Dict[str, Any]) -> None:
        records.append(record)
        if log is not None:
            log(record)
        if record.get("command") == "UDP":
            handled.release()

    config = px.ProxyConfig(name=name, kind=px.SOCKS5, host=LOOP4, port=0, policy=px.V4, udp=udp, klass=only.KLASS if cls is only.PROXY else "")
    proxy = cls(config, lambda host: [(4, LOOP4)], write)
    proxy.start()
    try:
        yield proxy, records, handled
    finally:
        survivors = proxy.stop()
    assert survivors == [], "threads of the proxy outlived its close: %s" % survivors


def the_probe(proxy: Any, carried: int, dropped: int, records: List[Dict[str, Any]], guard_s: float = DEAD_MAN, before_close: Any = None) -> Dict[str, Any]:
    """What ``execute`` hands the module: the answer of the client of the probe and the records the double wrote for it (``before_close``: what the client does before it closes the association, ``probe_through``)."""
    return {"client": only.probe_through(LOOP4, proxy.port, LOOP4, guard_s, carried, dropped, before_close=before_close), "records": list(records)}


def test_the_probe_of_the_laboratory_passes_a_double_that_carries_443_and_drops_the_other_port(monkeypatch):
    """The double of the class, made to carry the port of a responder of the test (the lab's 443 is not bound here) and to drop 3478: the Binding to the carried port is answered and recorded as carried, the one to 3478 is recorded as dropped by the class and
    nothing is sent. The answer is the event the probe waits for: the datagram to drop is sent first, so the answer says its record is written."""
    with responders(1) as [stun], serving(only.PROXY) as (proxy, records, _handled):
        monkeypatch.setattr(only, "RELAYED_PORT", stun.port)
        probe = the_probe(proxy, stun.port, only.PROBE_DROPPED_PORT, records)
    assert probe["client"] == {"associated": True, "reply": 0, "answered": True, "carried_port": stun.port, "dropped_port": only.PROBE_DROPPED_PORT, "error": None}, probe["client"]
    assert only.probe_problems(probe) == []
    out = [(r["outcome"], r["port"]) for r in probe["records"] if r.get("command") == "UDP" and r.get("direction") == "out"]
    assert out == [(px.DROPPED_CLASS, only.PROBE_DROPPED_PORT), (px.FORWARDED, stun.port)]


def test_the_probe_of_the_laboratory_is_a_lab_error_for_a_double_that_does_not_carry_port_443():
    """A relay that drops port 443 too: the Binding to the carried port is in the log as dropped, not carried, and nothing answers. The probe looks once (guard 0: no wait for a time) and closes the association only after the two records, the events that say the double handled both
    (``before_close``): the control connection of a client that closed first would end the association of the double before it read the datagrams."""
    with responders(1) as [stun], serving(CarriesNothing) as (proxy, records, handled):
        def after_both_records() -> None:
            for seen in range(2):
                assert handled.acquire(timeout=DEAD_MAN), "blocked: the double wrote %d of the 2 UDP records of the probe in %s s, so it did not handle the datagram: %s" % (seen, DEAD_MAN, [(r.get("outcome"), r.get("port")) for r in records if r.get("command") == "UDP"])

        probe = the_probe(proxy, stun.port, only.PROBE_DROPPED_PORT, records, guard_s=0.0, before_close=after_both_records)
        probe["records"] = list(records)
    problems = only.probe_problems(probe)
    assert len(problems) == 2 and "is not in the log of the double as carried" in problems[0] and "does not carry port %d" % stun.port in problems[0] and "no answer" in problems[1], problems


def test_the_probe_of_the_laboratory_is_a_lab_error_for_a_double_that_carries_port_3478_too():
    """The plain relay carries every port: the datagram of the probe to the port that must be dropped is in the log as carried (a responder of the test stands for 3478 there), and the text says the double carries a port it must drop."""
    with responders(2) as [stun, other], serving(CarriesEverything) as (proxy, records, handled):
        probe = the_probe(proxy, stun.port, other.port, records)
        assert handled.acquire(timeout=DEAD_MAN) and handled.acquire(timeout=DEAD_MAN), "the double did not handle both datagrams"
        probe["records"] = list(records)
    problems = only.probe_problems(probe)
    assert len(problems) == 1 and "to port %d was carried by the double" % other.port in problems[0] and "carries a port it must drop" in problems[0], problems


def test_a_probe_that_was_not_made_and_an_associate_that_is_refused_are_lab_errors():
    assert "was not made" in only.probe_problems(None)[0]
    with serving(CarriesEverything, udp=px.UDP_NONE) as (proxy, records, _handled):
        probe = the_probe(proxy, only.RELAYED_PORT, only.PROBE_DROPPED_PORT, records, guard_s=0.0)
    assert probe["client"]["associated"] is False and probe["client"]["reply"] == 7 and "was answered" in probe["client"]["error"]
    problems = only.probe_problems(probe)
    assert len(problems) == 1 and "could not open an association through the double" in problems[0], problems


def test_the_module_lists_the_cells_the_laboratory_probes_and_the_contract_refuses_a_module_that_has_only_part_of_the_probe():
    assert only.PROBED_CELLS == (only.CELL_ID, only.WEBRTC_CELL_ID) and all(m.relay_probe_module(cell) is sys.modules[only.__name__] for cell in only.cells())
    assert m.relay_probe_module(next(c for c in m.cells_catalogue() if c.road is None or c.road.klass != only.KLASS)) is None
    found = only.cells()
    for names in ({"PROBED_CELLS": (only.CELL_ID,)}, {"probe_argv": only.probe_argv, "probe_problems": only.probe_problems}, {"PROBED_CELLS": ("another-cell",), "probe_argv": only.probe_argv, "probe_problems": only.probe_problems}):
        partial = types.SimpleNamespace(rule_fired=only.rule_fired, **names)
        with pytest.raises(ValueError) as refused:
            pc.check_rule_contract("partial", partial, found, (only.KLASS,))
        assert "PROBED_CELLS" in str(refused.value)


def test_the_verification_of_the_class_asks_the_probe_of_the_laboratory_and_a_probe_that_is_missing_or_wrong_is_a_lab_error_not_a_difference():
    cell = the_cell()
    log = [dict(udp_record(3478, px.DROPPED_CLASS), proxy=cell.road.name)]
    good = {"client": {"associated": True, "answered": True, "carried_port": 443, "dropped_port": 3478, "error": None}, "records": [dict(udp_record(3478, px.DROPPED_CLASS), proxy=cell.road.name), dict(udp_record(443), proxy=cell.road.name)]}
    for probe, expected in ((good, 0), (None, 1), ({**good, "records": good["records"][:1]}, 1)):
        result = m.CellResult(cell.id, [])
        m.verify_class_rule_fired(cell, m.RunData({}, proxy_log=log, relay_probe=probe), m.RunData({}), None, result)
        said = [problem for problem in result.reference_problems if "probe of the laboratory" in problem]
        assert len(said) == expected and len(result.reference_problems) == expected and result.differences == [], result.reference_problems
        assert all(problem.startswith("lab error: ") and only.KLASS in problem and cell.id in problem for problem in said)
    source = Path(e2e.__file__).read_text(encoding="utf-8")
    assert "probe_relay_of=(probed, cell.road) if (probed := matrix.relay_probe_module(cell)) is not None else None" in source, "the call that runs a cell of ours passes the probe of its class"


def _world(tmp_path: Path, road: Any, proxy_port: int, log: Path) -> "e2e.World":
    services_log = tmp_path / "services.jsonl"
    services_log.write_text("", encoding="utf-8")
    ports = m.Ports(site=1, hint=2, stun=3, echo=4, proxies={road.name: (LOOP4, proxy_port)})
    return e2e.World(platform="linux", work=tmp_path / "work", ports=ports, ca_bundle=tmp_path / "ca.pem", geoip=tmp_path / "geoip.mmdb", prefix=lambda net: [], services_log=services_log, proxy_logs=[log], trap_log=None, description={})


def test_a_probe_whose_wait_for_the_closed_record_ends_by_the_guard_is_a_lab_error_with_the_name_of_the_wait_and_not_a_silence(tmp_path, monkeypatch):
    """``probe_relay`` with a client that was associated and a wait (``wait_until``) that the guard ends: the result is ``{"error": ...}`` that names the wait, so ``probe_problems`` says it; with a wait that ends by its event the client is as it answered and the double passes
    the part of the association (what is left to say is what the log does not hold). No time passes: the wait is made false, not long."""
    cell = the_cell()
    log = tmp_path / "proxies.jsonl"
    log.write_text("", encoding="utf-8")
    answer = {"associated": True, "answered": True, "carried_port": 443, "dropped_port": 3478, "error": None}
    probed = types.SimpleNamespace(probe_argv=lambda host, port, stun, guard: [sys.executable, "-c", "import json; print(json.dumps(%r))" % answer], probe_problems=only.probe_problems)
    world = _world(tmp_path, cell.road, 1, log)
    waits: List[Any] = []

    def ended(by_the_guard: bool) -> Any:
        return lambda condition, seconds, pump, *rest: waits.append(seconds) or (not by_the_guard)

    monkeypatch.setattr(e2e, "wait_until", ended(False))
    done = e2e.probe_relay(world, "cli46", probed, cell.road)
    assert done["client"] == answer and waits == [e2e.PROBE_DEADLINE_S], "the wait that ends by its event leaves the answer of the client as it is"
    monkeypatch.setattr(e2e, "wait_until", ended(True))
    guarded = e2e.probe_relay(world, "cli46", probed, cell.road)
    assert "the double wrote no closed record of the association of the probe within PROBE_DEADLINE_S" in guarded["client"]["error"]
    said = only.probe_problems(guarded)
    assert len(said) == 1 and "opened an association through the double and then failed" in said[0] and "the double wrote no closed record of the association of the probe within PROBE_DEADLINE_S" in said[0], said


#: The record of the executor of ours in these tests: a launch that went well and nothing else.
OURS_RECORD = {"side": "ours", "name": "ours-udp-443", "launch": {"ok": True}, "errors": []}


def the_launch_of_ours(monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    """The executor of ours is a child that runs ``code`` (it knows the record to write, ``sys.argv[1]``)."""
    monkeypatch.setattr(e2e, "_command", lambda executor, side, case, out, world: [sys.executable, "-c", code, str(out)])


@pytest.mark.parametrize("the_core_measures", [False, True])
def test_the_records_of_the_probe_are_written_before_the_marks_of_the_run_so_they_are_in_no_reading_and_not_in_the_rule_of_ours(the_core_measures, tmp_path, monkeypatch):
    """``execute`` with a real double on the loopback, the real client of the probe in a process of its own and a responder. The launch of ours is a child that does nothing (False) or, as the core does, sends its own datagram toward 3478 and one toward the carried port (True).
    In both the log of the double holds the records of the probe, and ``data.proxy_log`` (the slice of the run, ``rule_fired`` of ours) holds none of them: with no datagram of ours the rule says none was dropped (the drop of the probe does not stand for it), and with the datagrams of ours it
    holds exactly those and the rule fires. The probe itself is in ``data.relay_probe`` and passes."""
    cell = the_cell()
    log = tmp_path / "proxies.jsonl"
    with responders(1) as [stun], serving(only.PROXY, cell.road.name, lab.JsonLog(log)) as (proxy, _records, _handled):
        monkeypatch.setattr(only, "RELAYED_PORT", stun.port)
        monkeypatch.setattr(services, "STUN4", LOOP4)
        monkeypatch.setattr(only, "probe_argv", functools.partial(only.probe_argv, carried_port=stun.port, dropped_port=only.PROBE_DROPPED_PORT))
        measure = ("sys.path.insert(0, %r); import _proxy_class_udp_443 as o; o.probe_through(%r, %d, %r, 60.0, %d, 3478); " % (str(Path(__file__).resolve().parent), LOOP4, proxy.port, LOOP4, stun.port)) if the_core_measures else ""
        the_launch_of_ours(monkeypatch, "import json, sys; %sopen(sys.argv[1], 'w').write(json.dumps(%r))" % (measure, OURS_RECORD))
        world = _world(tmp_path, cell.road, proxy.port, log)
        data = e2e.execute(world, "ours-udp-443", m.EXECUTOR_CELLS, "ours", {"name": "ours-udp-443"}, "cli46", [cell.road], watch=False, probe_relay_of=(only, cell.road))
    assert data.record["launch"]["ok"] is True and only.probe_problems(data.relay_probe) == [], data.relay_probe
    written = [(r["outcome"], r["port"]) for r in lab.read_jsonl(log) if r.get("command") == "UDP" and r.get("direction") == "out"]
    expected_probe = [(px.DROPPED_CLASS, 3478), (px.FORWARDED, stun.port)]
    assert written == expected_probe * (2 if the_core_measures else 1), "the log of the double holds the datagrams of the probe, and those of the launch of ours when it measures"
    slice_of_the_run = [(r["outcome"], r["port"]) for r in data.proxy_log if r.get("command") == "UDP" and r.get("direction") == "out"]
    assert slice_of_the_run == (expected_probe if the_core_measures else []), "the slice of the run holds the datagrams of the launch of ours and none of the probe"
    said = only.rule_fired(cell, "ours", [r for r in data.proxy_log if r.get("proxy") == cell.road.name])
    assert (said is None) is the_core_measures, said


def test_the_webrtc_cell_reads_its_udp_columns_against_the_network_that_carries_no_udp_on_the_port_the_page_uses():
    """The road carries 443 and the page gathers at the port of the lab's STUN, which the relay drops: the rule of the laboratory (``UDP_WEBRTC_COLUMNS``) reads that against the network without UDP. The other cell keeps no reference of the UDP."""
    cell, other = the_webrtc_cell(), the_cell()
    assert cell.ref_udp == m.Reference(only.WEBRTC_UDP_REFERENCE, "permission") == m.Reference("cli46u", "permission") and cell.ref_family == m.Reference("cli46", "permission")
    assert cell.udp_reference.net == "cli46u" and lab.client("cli46u").families == lab.client("cli46").families, "the same families as the exit: only the UDP differs"
    assert other.ref_udp is None and other.udp_reference == other.ref_family, "the cell of HTTP/3 is not changed"


def test_the_webrtc_cell_is_off_windows_for_the_reason_of_e1_permission():
    """A retail Firefox on Windows that gathers lists every address of the adapter of the lab as a host candidate: the same key as ``e1-permission``, and the cell of HTTP/3 runs where it ran."""
    cell, other = the_webrtc_cell(), the_cell()
    assert cell.windows_key == only.WEBRTC_WINDOWS_KEY == m.cell_by_id("e1-permission").windows_key and other.windows_key is None
    on_windows = m.perimeter(cell, "windows")
    assert on_windows.runs is False and [key for key, _, _ in on_windows.why_os] == [only.WEBRTC_WINDOWS_KEY], "the cell does not run on Windows and says why with the words of e1-permission"
    assert m.perimeter(cell, "linux").runs is True and m.perimeter(other, "windows").runs is True
