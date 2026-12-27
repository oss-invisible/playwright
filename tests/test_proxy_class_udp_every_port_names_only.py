"""The variant of the class ``udp-carries-every-port`` on a road that takes names only (``_proxy_class_udp_every_port``, ``NAMES_ONLY_CELL_ID``): a SOCKS5 gateway that refuses every CONNECT to an address and accepts the name
(``classes/refuses-connect-to-address-accepts-name.json``) and relays every IPv4 datagram on any port (``classes/udp-carries-every-port.json``). PREDICTED, NOT MEASURED: no entry of the catalogue is both; the cell is the branch
"carried on a road that takes names only", a prediction from the public documentation of a provider, never seen on a real proxy, not a measurement, built from the two doubles that exist.

* The cell: the road (SOCKS5, exit policy ``v4``, ``udp`` ``both``, ``names_only``, the class), the workload ``standard``, the destinations the road does not reach (``Cell.unreachable``), the outcome judged against retail through the
  same double, the readings against the home line ``cli4`` (no reference of the UDP of its own, so HTTP/3 goes through the relay: ``quic_road``), the lab's STUN at every port of the class, and what Windows runs of it.
* The rule: ``rule_fired`` fires in a leg when the relay carried a datagram toward each of the ports of the class AND the double refused a CONNECT to an address (a record ``CONNECT`` ``literal_refused``); it names what is lacking
  otherwise. The cell of the plain road keeps the rule it had. The retail leg of the variant is the one declared without the request; ``check_rule_contract`` holds.
* The double: the proxy of the class on a road that takes names only carries a datagram to a port and refuses an address and serves a name, in one run: the two halves of the rule are records of the same proxy.

No test waits for a time, reads a clock or asserts a number of seconds: a test that has to know that the proxy did something is told by an event, with a dead-man bound that is never a pace. Loopback only (the IPv4 one), at the
ports the system picks.
"""
from __future__ import annotations

import contextlib
import dataclasses
import socket
import struct
import threading
from typing import Any, Dict, List

import pytest

import _dualstack_lab as lab
import _dualstack_matrix as m
import _dualstack_proxies as px
import _dualstack_services as services
import _proxy_class_udp_every_port as every
import _proxy_classes as pc
from test_proxy_class_udp_associate_names_only import DEAD_MAN, LOOP4, associate, records_of, refuses_an_address_and_tunnels_a_name, running

pytestmark = pytest.mark.unit

#: What ``standard`` visits and the road does not reach: the name that has only an AAAA and the IPv6 literal (the exit has no IPv6), and the IPv4 literal (a road that takes names only refuses an address), in the order of the lab.
UNREACHABLE = ("v6only", "lit6", "lit4")


def the_cell() -> "m.Cell":
    return next(c for c in every.cells() if c.id == every.NAMES_ONLY_CELL_ID)


def udp_record(port: int, outcome: str = px.FORWARDED, direction: str = "out", command: str = "UDP") -> Dict[str, Any]:
    """A record of the log of a double, as ``Proxy._udp_record`` writes it (the fields ``rule_fired`` reads)."""
    return {"command": command, "outcome": outcome, "direction": direction, "port": port, "target_kind": "lit4", "family": 4}


def refused_record(outcome: str = px.LITERAL_REFUSED, command: str = "CONNECT") -> Dict[str, Any]:
    """A record of a CONNECT to an address that a road that takes names only refused, as ``Proxy._literal_refused`` writes it (``atyp`` 3: what the browser sends for a literal destination)."""
    return {"command": command, "outcome": outcome, "target_kind": "lit4", "target": None, "port": 443, "atyp": 3, "family": None}


def carried_everywhere() -> List[Dict[str, Any]]:
    return [udp_record(port) for port in every.PORTS]


def missing_of(text: str) -> str:
    """The part of the text of ``rule_fired`` that names the ports the relay carried nothing toward."""
    return text.split(" (it carried")[0]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cell and the road

def test_the_module_has_the_cell_of_the_plain_road_and_then_the_cell_of_the_variant_and_the_variant_is_in_the_catalogue():
    found = every.cells()
    assert [c.id for c in found] == [every.CELL_ID, every.NAMES_ONLY_CELL_ID] and every.NAMES_ONLY_CELL_ID == "udp-every-port-socks5-names-only"
    assert [c.road.klass for c in found] == [every.KLASS, every.KLASS] and [c.exit_stun_ports for c in found] == [every.PORTS, every.PORTS]
    catalogue = [c.id for c in m.cells_catalogue()]
    assert all(c.id in catalogue for c in found) and len(set(catalogue)) == len(catalogue)


def test_the_road_of_the_variant_is_socks5_with_the_exit_of_the_cell_of_the_plain_road_a_relay_that_carries_udp_and_names_only():
    r = every.road(names_only=True)
    assert (r.kind, r.policy, r.udp, r.names_only, r.by_name, r.klass, r.where) == ("socks5", "v4", "both", True, False, every.KLASS, m.WHERE_PX)
    assert r.name == "socks5-both-v4-names-only-udp-carries-every-port" and the_cell().road == r
    plain = every.road()
    assert plain == every.road(names_only=False) and (plain.policy, plain.udp, plain.names_only) == (r.policy, r.udp, False) and plain != r, "the class and the option are part of the name: it is a proxy of its own"
    assert next(c for c in every.cells() if c.id == every.CELL_ID).road == plain


def test_the_cell_of_the_variant_loads_the_standard_workload_and_names_the_destinations_the_road_does_not_reach_and_is_judged_against_retail_through_the_same_double():
    cell = the_cell()
    r = cell.road
    assert cell.workload == "standard" and cell.checks == ("exit-asked",) and not cell.refusal and cell.exit_stun_ports == every.PORTS
    assert cell.unreachable == UNREACHABLE and tuple(d for d in lab.DESTINATIONS if d in UNREACHABLE) == UNREACHABLE, "in the order of lab.DESTINATIONS"
    assert set(cell.unreachable) == set(m.unreachable_through(r)) | {"lit4"} and set(m.unreachable_through(r)) == {"v6only", "lit6"}, "the exit has no IPv6, and an address is refused"
    assert set(m.reads_of(cell.workload)) - set(cell.unreachable) == {"dual", "v4only", "h3hint"}, "the names with an IPv4 address (and the hint site) are carried"
    assert cell.ref_outcome == m.Reference("clipx", "standard", road=r) and m.quic_road(cell.ref_outcome) is False, "retail goes through the same double and makes no HTTP/3 visit"
    assert m.reference_deviations(cell) == [] and m.uncovered_reference_deviations([cell])[0] == []


def test_the_readings_are_against_the_home_of_an_exit_with_ipv4_only_and_the_relay_carries_http3_so_ours_makes_the_visits_for_it():
    cell = the_cell()
    family, udp_ref = m.road_references(cell.road)
    assert udp_ref is None and cell.ref_udp is None and cell.ref_family == m.Reference(family.net, "standard") == m.Reference("cli4", "standard") and cell.ref_family.road is None
    assert cell.expect_v6 is m.road_expects_v6(cell.road, family) is False
    assert cell.udp_reference == cell.ref_family and m.quic_road(cell.udp_reference) is True, "the home line carries UDP and so does the relay: ours makes the visits that look for HTTP/3"
    assert m.extra_visits(cell.workload, cell.udp_reference) == m.WORKLOADS["standard"]["h3_visits"] > 0 and m.extra_visits(cell.workload, cell.ref_outcome) == 0


@pytest.mark.parametrize("platform", ["linux", "windows"])
@pytest.mark.parametrize("engine", [73, 74])
def test_ours_is_launched_with_the_lab_stun_over_ipv4_at_every_port_and_the_visits_and_the_webrtc_of_the_standard_workload_and_retail_with_none_of_the_stun(platform, engine):
    cell = the_cell()
    ports = m.Ports(1, 443, 2, 3, {cell.road.name: ("127.0.0.1", 4)}, 5, 6)
    case = m.build_case(cell, ports, "ca.pem", "geoip.mmdb", engine=engine, platform=platform)
    assert case["udp_stun"] == ["%s:%d" % (services.STUN4, port) for port in every.PORTS] and not any(entry.startswith("[") for entry in case["udp_stun"])
    assert case["quic_road"] is True and case["h3_visits"] == m.WORKLOADS["standard"]["h3_visits"] and case["webrtc"] is not None and case["road"]["kind"] == "socks5"
    reference = m.build_reference_case(cell.ref_outcome, ports, "ca.pem")
    assert reference["quic_road"] is False and reference["h3_visits"] == 0 and "udp_stun" not in reference


def test_on_windows_the_cell_runs_in_the_lab_of_its_home_and_skips_no_slot_and_retail_through_the_double_does_not_gather():
    """``perimeter``: the UDP reference is the home ``cli4`` that Windows makes, so no slot is skipped; ``control_problems``: retail through a SOCKS5 proxy that resolves the names on a workload with WebRTC."""
    cell = the_cell()
    windows = m.perimeter(cell, "windows")
    assert cell.windows_home == m.WINDOWS_IPV4_ONLY_HOME == "cli4" and windows.runs and windows.lab_home == "cli4" and windows.skip_slots == () and windows.why_os == ()
    assert m.perimeter(cell, "linux") == m.Perimeter()
    assert m.socks_proxy_resolves_names(cell.ref_outcome) is True and m.WORKLOADS[cell.ref_outcome.workload]["webrtc"] is not None, "the case of ``gathers`` in control_problems: retail on Windows cannot start its ICE gathering here"


def test_the_configuration_of_the_road_carries_the_option_and_the_class_and_builds_the_double_of_the_module():
    r = every.road(names_only=True)
    configs = {c["name"]: c for c in m.proxy_configs(m.WHERE_PX, LOOP4, ("cert.pem", "key.pem"), 1)}
    parsed = px.ProxyConfig.from_dict(configs[r.name])
    assert (parsed.kind, parsed.policy, parsed.udp, parsed.klass, parsed.names_only) == ("socks5", "v4", "both", every.KLASS, True)
    assert px.proxy_type(every.KLASS) is every.PROXY and every.PROXY.__mro__[1] is px.Proxy
    assert [name for name in vars(every.PROXY) if not name.startswith("__")] == ["udp_forwards"], "the double is the one of the class: no code is new"
    assert "names_only" not in configs[every.road().name] and configs[every.road().name]["klass"] == every.KLASS


# ---------------------------------------------------------------------------------------------------------------------------------------------- the rule

@pytest.mark.parametrize("leg", ["ours", "retail"])
def test_the_rule_fired_when_the_relay_carried_a_datagram_toward_each_port_and_the_road_refused_an_address_and_says_nothing(leg):
    records = carried_everywhere() + [refused_record(), udp_record(443, px.DELIVERED, "in")]
    assert every.rule_fired(the_cell(), leg, records) is None


@pytest.mark.parametrize("port", every.PORTS)
def test_the_rule_did_not_fire_and_names_the_port_the_relay_carried_nothing_toward_when_an_address_was_refused(port):
    text = every.rule_fired(the_cell(), "ours", [udp_record(p) for p in every.PORTS if p != port] + [refused_record()])
    assert text is not None and missing_of(text).endswith("toward port %d" % port) and "ours" in text
    assert all(str(other) not in missing_of(text) for other in every.PORTS if other != port) and "refused no CONNECT" not in text


@pytest.mark.parametrize("leg", ["ours", "retail"])
def test_the_rule_did_not_fire_and_says_no_address_was_refused_when_every_port_was_carried_and_no_connect_was(leg):
    text = every.rule_fired(the_cell(), leg, carried_everywhere() + [refused_record(px.OK), refused_record(px.PORT_NOT_ALLOWED), refused_record(command="UDP_ASSOCIATE"), refused_record(px.LITERAL_REFUSED, "UDP")])
    assert text is not None and "refused no CONNECT to an address" in text and leg in text and "carried no datagram" not in text
    assert every.rule_fired(the_cell(), leg, carried_everywhere()) == text, "a CONNECT that was served, one refused for another reason and a record of another command are not the refusal of a road that takes names only"


def test_the_rule_names_both_halves_when_both_are_lacking_and_each_half_alone_when_one_is():
    cell = the_cell()
    both = every.rule_fired(cell, "retail", [])
    assert both is not None and "carried no datagram of retail toward ports 3478, 19302, 443 (it carried none)" in both and "; " in both and both.endswith("outcome literal_refused)")
    no_datagram = every.rule_fired(cell, "retail", [refused_record()])
    assert no_datagram == both.split("; ")[0] and "refused no CONNECT" not in no_datagram
    noise = [udp_record(3478, px.DROPPED_CLASS), udp_record(19302, px.DELIVERED, "in"), udp_record(443, px.FORWARDED, "out", command="CONNECT"), udp_record(3478, px.DELIVERED)]
    assert every.rule_fired(cell, "ours", noise + [refused_record()]) == no_datagram.replace("retail", "ours")


def test_the_cell_of_the_plain_road_keeps_the_rule_it_had_and_asks_no_refusal_of_an_address():
    plain = next(c for c in every.cells() if c.id == every.CELL_ID)
    assert every.rule_fired(plain, "ours", carried_everywhere()) is None and every.rule_fired(plain, "retail", carried_everywhere() + [refused_record()]) is None
    text = every.rule_fired(plain, "ours", [udp_record(p) for p in every.PORTS if p != 443])
    assert text == "the relay of the class carried no datagram of ours toward port 443 (it carried 3478, 19302)"
    assert every.rule_fired(plain, "ours", []) == "the relay of the class carried no datagram of ours toward ports 3478, 19302, 443 (it carried none)"


def test_the_rule_is_the_rule_of_the_two_cells_of_the_module_and_of_the_two_legs_only():
    with pytest.raises(ValueError):
        every.rule_fired(dataclasses.replace(the_cell(), id="another-cell"), "ours", [])
    with pytest.raises(ValueError):
        every.rule_fired(the_cell(), "third", [])


def test_the_leg_without_the_request_of_the_variant_is_retail_and_says_what_it_sends_and_the_contract_of_the_module_holds():
    assert set(every.LEGS_WITHOUT_THE_REQUEST) == {every.CELL_ID, every.NAMES_ONLY_CELL_ID}
    assert set(every.LEGS_WITHOUT_THE_REQUEST[every.NAMES_ONLY_CELL_ID]) == {"retail"} and every.LEGS_WITHOUT_THE_REQUEST[every.NAMES_ONLY_CELL_ID]["retail"].strip()
    assert "by name" in every.LEGS_WITHOUT_THE_REQUEST[every.NAMES_ONLY_CELL_ID]["retail"] and "refuses-connect-to-address-accepts-name.json" in every.LEGS_WITHOUT_THE_REQUEST[every.NAMES_ONLY_CELL_ID]["retail"]
    retail_records = [refused_record(), {"command": "CONNECT", "outcome": px.OK, "target_kind": "name", "atyp": 3, "port": 443, "family": 4}]
    assert every.rule_fired(the_cell(), "retail", retail_records) is not None, "the leg is declared without the request, and its records say the rule did not fire: the declaration is true"
    pc.check_rule_contract("_proxy_class_udp_every_port", every, every.cells(), (every.KLASS,))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the double on the road that takes names only

def test_the_proxy_of_the_class_on_a_road_that_takes_names_only_carries_a_datagram_to_a_port_refuses_an_address_and_serves_a_name_and_the_rule_reads_the_records_of_both():
    forwarded = threading.Semaphore(0)
    with running(every.PROXY, on_record=lambda r: forwarded.release() if r.get("outcome") == px.FORWARDED else None, udp=px.UDP_BOTH, klass=every.KLASS) as (proxy, records):
        site = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        site.bind((LOOP4, 0))
        site.settimeout(DEAD_MAN)
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client.bind((LOOP4, 0))
        control, answer = associate(proxy)
        with contextlib.closing(control), contextlib.closing(site), contextlib.closing(client):
            assert answer[:2] == bytes((5, every.ACCEPTED_REPLY)) and answer[3] == 1, "REP 0 and a relay address, though the proxy takes names only"
            relay = (socket.inet_ntoa(answer[4:8]), struct.unpack(">H", answer[8:10])[0])
            port = site.getsockname()[1]
            client.sendto(b"\x00\x00\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", port) + b"ping", relay)
            assert forwarded.acquire(timeout=DEAD_MAN), "the proxy never carried the datagram"
            assert site.recvfrom(65535)[0] == b"ping", "the datagram reached the port of the site"
            refuses_an_address_and_tunnels_a_name(proxy, records)
    assert [(r["outcome"], r["port"]) for r in records_of(records, "UDP")] == [(px.FORWARDED, port)]
    text = every.rule_fired(the_cell(), "ours", records)
    assert text is not None and "refused no CONNECT" not in text and "toward ports 3478, 19302, 443" in text, "the refusal of an address is in the records, and the three ports were not asked"
    assert every.rule_fired(the_cell(), "ours", records + carried_everywhere()) is None
