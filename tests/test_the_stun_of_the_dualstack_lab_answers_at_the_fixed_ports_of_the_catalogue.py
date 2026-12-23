"""The STUN of the dual-stack lab at the fixed UDP ports of the class ``udp-carries-every-port`` (``_dualstack_services.STUN_FIXED_PORTS``, ``Plan.stun_fixed``).

The class (``classes/udp-carries-every-port.json``, ``request.ports``) is a relay that carries a datagram to port 3478, 19302 or 443 and gets an answer there; the lab's STUN answered only at the port of the system's pick
and at the ports of the core's own measurement, so such a relay had no server to reach on the others. What is held:

* the plan of the lab has the STUN at each fixed port on each of its two addresses (one only for the home with IPv4 only), leaves out an address and port that the core's measurement already names (bound once), and the plan of
  the unit tests has none (the ports are not free on every machine);
* the services bind the pairs of the plan, publish ``stun_<port>`` for each port, answer a Binding request on each of them with the address the request came from, at both families, and record it with the ``via`` of the address
  (``lit4``, ``lit6``); every thread is gone after ``stop``.

Needs the IPv6 loopback: without it the tests FAIL and say so. Loopback only; no test binds 3478, 19302 or 443.
"""
from __future__ import annotations

import dataclasses
import socket
import types
from typing import List, Tuple

import pytest

import _dualstack_services as services
from test_dualstack_services import LOOP4, LOOP6, Running, _need_ipv6_loopback, read_xor_mapped, stun_request

pytestmark = pytest.mark.unit


def test_the_fixed_ports_are_the_ports_of_the_catalogue_entry():
    """``request.ports`` of ``classes/udp-carries-every-port.json``: 3478, 19302 and 443."""
    assert services.STUN_FIXED_PORTS == (3478, 19302, 443)


def test_the_plan_of_the_lab_has_the_stun_at_each_fixed_port_on_each_address_and_the_plan_of_the_unit_tests_has_none():
    both = services.default_plan().stun_fixed
    assert both == tuple((address, port) for port in services.STUN_FIXED_PORTS for address in (services.STUN4, services.STUN6))
    assert services.default_plan(families=(4,)).stun_fixed == tuple((services.STUN4, port) for port in services.STUN_FIXED_PORTS), "the home with IPv4 only binds no IPv6 address"
    assert services.loopback_plan().stun_fixed == ()
    held = {address for _family, address in services.addresses_to_hold()}
    assert {address for address, _port in both} <= held, "the addresses are the ones of the STUN, which the lab holds"


def test_an_address_and_port_the_measurement_of_the_core_names_is_bound_once(monkeypatch):
    unlisted = "unlisted-stun.example"
    core = types.SimpleNamespace(_IP_ECHO_ENDPOINTS=(), _IPV6_ECHO_ENDPOINTS=(), DEFAULT_STUN_SERVERS=("%s:3478" % unlisted,))
    monkeypatch.setitem(services.STUN_DNS_FAMILIES, unlisted, (4,))
    plan = services.default_plan(core)
    assert plan.core_stun == ((services.STUN4, 3478),)
    assert (services.STUN4, 3478) not in plan.stun_fixed and (services.STUN6, 3478) in plan.stun_fixed, "only the pair the core names is left out"
    assert {(services.STUN4, 19302), (services.STUN4, 443), (services.STUN6, 19302), (services.STUN6, 443)} <= set(plan.stun_fixed)


def test_the_services_bind_the_pairs_of_the_plan_publish_one_key_for_each_port_and_answer_on_each_with_the_address_the_request_came_from(tmp_path):
    _need_ipv6_loopback()
    pairs = tuple((address, 0) for _port in services.STUN_FIXED_PORTS for address in (LOOP4, LOOP6))      # each pair asks the system for its number in the bind itself: a number chosen first and bound later can be taken in between
    plan = dataclasses.replace(services.loopback_plan(), stun_fixed=pairs)
    group = services.Services(plan, tmp_path / "fixed", namespace="fixed")
    ports = group.start()
    try:
        seen: Running = Running(group, ports, group.ca_bundle)
        numbers = [(address, ports["stun_fixed_%d" % index]) for index, (address, _zero) in enumerate(pairs)]
        assert len(set(numbers)) == len(numbers), "a number of its own on each address (the two families may be given the same one, as the lab's 3478 is on both): %s" % numbers
        assert {"stun_%d" % n: n for _a, n in numbers}.items() <= ports.items(), "one key for each port the bind took: %s" % ports
        before = len(seen.records())
        for address, number in numbers:
            transaction, response, source = stun_request(address, number)
            assert read_xor_mapped(response, transaction) == (address, source[1]), "the answer at %s:%d names the client" % (address, number)
        records: List[Tuple[str, int]] = [(r["via"], r["family"]) for r in seen.records()[before:] if r["service"] == "stun"]
        assert sorted(records) == sorted([("lit4", 4), ("lit6", 6)] * len(services.STUN_FIXED_PORTS)), "each request is recorded with the kind of ICE server of the address it reached"
    finally:
        assert group.stop() == []


def test_a_stun_port_of_the_plan_at_0_is_taken_by_the_bind_itself_published_as_stun_fixed_each_and_held_from_that_moment(tmp_path):
    """The unit tests that need the STUN at ports of their own (``test_proxy_class_udp_every_port.py``) asked a number of the system first, closed it and bound it later: between the two another socket of the process could take it
    (run 50772552120 of the wrapper, ``Address already in use`` on 43457, held by the pytest process itself). The plan asks for port 0 and the services say which number the bind took: ``stun_fixed_<i>`` for the i-th pair."""
    _need_ipv6_loopback()
    plan = dataclasses.replace(services.loopback_plan(), stun_fixed=tuple((LOOP4, 0) for _port in services.STUN_FIXED_PORTS))
    group = services.Services(plan, tmp_path / "zero", namespace="zero")
    ports = group.start()
    try:
        numbers = [ports["stun_fixed_%d" % index] for index in range(len(services.STUN_FIXED_PORTS))]
        assert len(set(numbers)) == len(numbers) and all(number > 0 for number in numbers), "one number of the system for each pair: %s" % numbers
        assert {"stun_%d" % n: n for n in numbers}.items() <= ports.items(), "the key of each number the bind took: %s" % ports
        for number in numbers:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as late, pytest.raises(OSError):
                late.bind((LOOP4, number))      # the number was held by the services from the bind that chose it: nobody can bind it after
            transaction, response, source = stun_request(LOOP4, number)
            assert read_xor_mapped(response, transaction) == (LOOP4, source[1]), "the STUN answers at the number the bind took"
    finally:
        assert group.stop() == []
