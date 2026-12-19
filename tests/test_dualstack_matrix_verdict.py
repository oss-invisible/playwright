"""The matrix of "our browser against retail 159 in the dual-stack lab" (``_dualstack_matrix``) judges what its docstring says, with no browser and no lab.

What is held:

* THE CATALOGUE: unique cells; the reference of every road (the exit's families against the network that has them, what travels over UDP against the network that has the road's UDP, SOCKS4 against cli4 or
  against the retail through the same proxy); the v6 each road must declare; every case file (ours and the retail reference) is one ``_dualstack_cells.parse_case`` reads; every proxy has its config; the DoH
  of the lab is in the prefs of ours wherever a proxy is used and nowhere else; the parts are disjoint and together the whole catalogue;
* THE READINGS and the comparison: an outcome is a class and a family, a candidate a token of what a page can tell, a value ours did not measure can never be declared, a column on one side only is a difference, a
  column retail did not measure is a broken control; the signatures of the declared differences are the ones the comparison writes (E1, E1-e, E4, the HTTP proxy, the contexts, the plain request);
* THE CHECKS beside the columns, each with its negative and its positive: the v6 the core wrote, the ATYP against the family the core's own requests arrived by, the A and AAAA of the DoH, the order of the
  refusal and the grant at the proxy, the leak of the home's address, the zone of the GeoIP of the lab, the zone of a context;
* THE CONTROLS: retail not reaching IPv6 on cli46 and cli6, or reaching it on cli4, or a run that did not launch or read something, is red whatever ours does;
* THE FILE of known differences: its shape, a reason and a line for every entry, only cells of the catalogue, no duplicate, no difference that was not measured, only a shortening against ``origin/main`` (except an entry on a column main did not judge on that cell, computed from main's code; a
  pull request that introduces the file is free); and the verdict: undeclared is red, declared is not, a declared difference no longer seen is red, a slot a system cannot read is not judged;
* Each known difference is measured against retail in the same run: stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared.
* WINDOWS' PERIMETER: each cell that does not run there says which configuration of ``lab.WINDOWS_WHY_OS`` it lacks.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pytest

import _dualstack_cells as cells
import _dualstack_lab as lab
import _dualstack_matrix as m
import _dualstack_proxies as proxies
import _dualstack_proxydns as proxydns
import _dualstack_services as services
from _doh_servers import DOH_HOST
from _engine_tag import engine_number_of_tag

pytestmark = pytest.mark.unit

HERE = Path(__file__).resolve().parent
SITE_PORT, HINT_PORT, STUN_PORT, ECHO_PORT, PLAIN_PORT, PLAIN_PAGE_PORT = 40001, 443, 40002, 40003, 40004, 40005
FAKE_HOST = lab.PROXY_LAN4
IDS = [c.id for c in m.cells_catalogue()]


def sealed_tag(monkeypatch, tag: str) -> None:
    """The seal the process runs under has ``tag``, as ``active_seal()`` gives it (the number of the engine under test comes from it)."""
    from invisible_core import seal

    monkeypatch.setattr(seal, "active_seal", lambda: SimpleNamespace(tag=tag))


def sealed_to(monkeypatch, number: int) -> None:
    """The seal of the engine ``number`` under test: a tag ``firefox-<number>``."""
    sealed_tag(monkeypatch, "firefox-%d" % number)


def fake_ports() -> m.Ports:
    return m.Ports(SITE_PORT, HINT_PORT, STUN_PORT, ECHO_PORT, {r.name: (FAKE_HOST, 41000 + n) for n, r in enumerate(m.all_roads())}, PLAIN_PORT, PLAIN_PAGE_PORT)


def visit(dest: str, family: Any = 4, protocol: str = "h2", n: int = 1, outcome: str = "ok", context: str = cells.DEFAULT_CONTEXT) -> Dict[str, Any]:
    ok = outcome == "ok"
    return {"context": context, "dest": dest, "n": n, "outcome": outcome, "family": family if ok else None, "protocol": protocol if ok else None, "next_hop": protocol if ok else None}


def webrtc(candidates: Optional[List[Dict[str, Any]]] = None, srflx: Optional[List[Dict[str, Any]]] = None, consecutive: Any = None, gathering: str = "complete") -> Dict[str, Any]:
    """A WebRTC of a record. The relations to the public address are what the executor writes for these candidates: a host is public at an address the plan names as one a server sees (``<client>.lan6``, ``<router>.wan4``)."""
    found = candidates or []
    hosts = {f: [c for c in found if c["type"] == "host" and c["family"] == f] for f in (4, 6)}
    public = {"v%d" % f: (all(str(c["address_class"]).endswith((".lan6", ".wan4", ".wan6")) for c in hosts[f]) if hosts[f] else None) for f in (4, 6)}
    has_srflx = {"v%d" % f: any(c["type"] == "srflx" and c["family"] == f for c in found) for f in (4, 6)}
    return {"permission": False, "gathering": gathering, "candidates": found, "get_user_media": None,
            "relations": {"srflx_matches_host": srflx or [], "host_udp_ports_consecutive": consecutive, "host_is_public": public, "has_srflx": has_srflx}}


def candidate(kind: str, family: Optional[int], address_class: str, protocol: str = "udp") -> Dict[str, Any]:
    return {"type": kind, "protocol": protocol, "family": family, "port": 50000, "related_port": None, "address_class": address_class}


def record(visits: Optional[List[Dict[str, Any]]] = None, rtc: Any = None, session: Any = None, launch_ok: bool = True) -> Dict[str, Any]:
    return {"side": "ours", "case": "x", "launch": {"ok": launch_ok, "error": None if launch_ok else {"class": "GeoTimezoneError", "message": "refused"}}, "visits": visits or [],
            "webrtc": rtc, "session": session, "errors": [], "prefs_that_differ": {}}


def lab_rows(rec: Dict[str, Any], types: Sequence[str] = ("A", "AAAA")) -> List[Dict[str, Any]]:
    """The questions a real run puts to the names of its destinations: one for each of ``types`` (the address records) for the name of each destination of ``m.HTTPS_DESTINATIONS`` that the record visited."""
    visited = {v["dest"] for v in rec.get("visits") or [] if v.get("outcome") == "ok"}
    return [{"name": m.destination_host(dest), "type": kind} for dest in m.HTTPS_DESTINATIONS if dest in visited for kind in types]


def run(rec: Dict[str, Any], declared: Optional[str] = None, **logs: Any) -> m.RunData:
    """A run as the lab leaves it: the DNS and the DoH logs hold the address questions of the destinations visited (a run with no question at all for a name it reached is ``https_rr`` not measured), unless the test gives them."""
    logs.setdefault("dns_log", lab_rows(rec))
    logs.setdefault("doh_log", lab_rows(rec))
    return m.RunData(rec, declared, **logs)


def declared(v6: int) -> str:
    return "v4=%s;v6=%d;p6=%s" % (lab.v4(192, 168, 1, 2), v6, "")


# ---------------------------------------------------------------------------------------------------------------------------------------------- the catalogue

def test_every_cell_has_an_id_of_its_own_and_what_it_is_compared_with():
    assert len(IDS) == len(set(IDS))
    for cell in m.cells_catalogue():
        assert cell.executor == m.EXECUTOR_CONTEXT or cell.ref_family is not None, "%s has no reference: a cell is compared with retail" % cell.id
        assert cell.workload in m.WORKLOADS
        for ref in cell.references + (m.DIAGNOSTICS if cell.id == IDS[0] else ()):
            assert ref.workload in m.WORKLOADS and ref.net in {c.label for c in lab.CLIENTS}, "%s: the reference %s is not in the plan" % (cell.id, ref.id)


def test_every_cell_of_the_proxy_that_takes_names_only_has_retail_through_its_own_road_for_its_outcome():
    """A cell behind a proxy has retail behind THE SAME proxy, judged on the outcome (``Cell.ref_outcome``); its readings keep the reference of the user at home (``ref_family``, tested above for every cell)."""
    cells_of_the_group = [c for c in m.cells_catalogue() if c.group == m.NAMES_ONLY_GROUP]
    assert cells_of_the_group, "the group has cells"
    for cell in cells_of_the_group:
        assert cell.ref_outcome is not None and cell.ref_outcome.road == cell.road and cell.ref_outcome.road is not None, "%s: retail goes through the proxy of the cell" % cell.id
        assert cell.ref_outcome.workload == cell.workload and cell.ref_outcome.prefs == (), cell.id


@pytest.mark.parametrize("kind, policy, udp, family, udp_reference", [
    ("http", "v4", None, "cli4", "cli46u"), ("http", "v6", None, "cli6", "cli46u"), ("http", "v6first", None, "cli46", "cli46u"), ("https", "v4first", None, "cli46", "cli46u"),
    ("socks5", "v4", "both", "cli4", None), ("socks5", "v6", "both", "cli6", None), ("socks5", "v6first", "both", "cli46", None), ("socks5", "v4first", "both", "cli46", None),
    ("socks5", "v4", "v4", "cli4", None), ("socks5", "v6", "v4", "cli6", "cli46u"), ("socks5", "v6first", "v4", "cli46", "cli46u"),
    ("socks5", "v4", "none", "cli4", "cli46u"), ("socks5", "v6first", "none", "cli46", "cli46u"),
    ("socks4", "v4", None, "cli4", "cli46u"), ("socks4", "v6first", None, "cli4", "cli46u"), ("socks4", "v4first", None, "cli4", "cli46u"),
])
def test_the_reference_of_a_road_is_the_network_that_has_its_exit_and_its_udp(kind, policy, udp, family, udp_reference):
    family_ref, udp_ref = m.road_references(m.road(kind, policy, udp))
    assert family_ref == m.Reference(family, "standard")
    assert udp_ref == (m.Reference(udp_reference, "standard") if udp_reference else None)


def test_socks4_with_an_exit_that_has_only_ipv6_is_read_against_retail_through_the_same_proxy():
    r = m.road("socks4", "v6")
    family_ref, udp_ref = m.road_references(r)
    assert family_ref == m.Reference("clipx", "standard", road=r) and udp_ref is None
    assert m.Reference("clipx", "standard", road=r).id.startswith("clipx/socks4-v6/")


@pytest.mark.parametrize("kind, policy, udp, expected", [
    ("socks4", "v6", None, False), ("socks4", "v6first", None, False), ("socks4", "v4", None, False),
    ("http", "v6", None, True), ("https", "v6first", None, True), ("socks5", "v4", "both", False), ("socks5", "v6", "none", True), ("socks5", "v4first", "v4", True),
])
def test_the_v6_a_road_must_declare_is_one_if_and_only_if_the_reference_has_ipv6_and_the_road_carries_it(kind, policy, udp, expected):
    r = m.road(kind, policy, udp)
    assert m.road_expects_v6(r, m.road_references(r)[0]) is expected
    assert [c.expect_v6 for c in m.cells_catalogue() if c.id == "proxy-" + r.name] == [expected]


def test_the_direct_cells_expect_v6_where_the_network_has_it():
    assert {c.id: c.expect_v6 for c in m.cells_catalogue() if c.group == "direct"} == {"direct-cli4": False, "direct-cli6": None, "direct-cli46": True, "direct-cli46u": True}


def test_each_kind_of_proxy_is_under_each_of_the_four_exit_policies():
    found = {(c.road.kind, c.road.udp, c.road.policy) for c in m.cells_catalogue() if c.group == "proxy" and c.road is not None}
    assert len(found) == 24
    for kind, udp in m.ROAD_KINDS:
        assert {p for k, u, p in found if k == kind and u == m.road(kind, "v4", udp).udp} == set(proxies.POLICIES)


@pytest.mark.parametrize("cell", m.cells_catalogue(), ids=IDS)
def test_the_case_file_of_ours_is_one_the_executor_reads(cell):
    case = m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb")
    parsed = cells.parse_case(case, cell.side)
    assert parsed["name"] == cell.id and parsed["seed"] == m.SEED and parsed["ca_bundle"] == "ca.pem" and parsed["geoip_mmdb"] == "geoip.mmdb"
    assert (parsed["road"]["kind"] == cells.ROAD_DIRECT) == (cell.road is None)
    assert [c["name"] for c in parsed["contexts"]] == [c.name for c in cell.contexts]
    uses_a_proxy = cell.road is not None or bool(cell.contexts)
    assert (parsed["prefs"].get("network.trr.uri") is not None) == uses_a_proxy, "the DoH of the lab belongs in the prefs of ours where, and only where, a proxy is used"


@pytest.mark.parametrize("ref", m.references_of(list(m.cells_catalogue())), ids=lambda r: r.id)
def test_the_case_file_of_a_retail_reference_is_one_the_executor_reads(ref):
    parsed = cells.parse_case(m.build_reference_case(ref, fake_ports(), "lab-trust.pem"), "retail")
    assert parsed["declaration"] is None and parsed["contexts"] == [] and "network.trr.uri" not in parsed["prefs"]
    assert parsed["ca_bundle"] == "lab-trust.pem", "every retail run imports the authority of the lab: the executor reads it from the case"
    assert parsed["webrtc"] is None or parsed["webrtc"]["stun_port"] == STUN_PORT


def test_the_workloads_that_need_webrtc_ask_for_the_permission_or_not_as_their_name_says():
    assert m.WORKLOADS["standard"]["webrtc"]["permission"] is False and m.WORKLOADS["permission"]["webrtc"]["permission"] is True
    assert m.WORKLOADS["standard"]["destinations"][0] == "dual", "the dual name is visited first: the ATYP check reads the first connection"
    assert cells.HINT_DESTINATION in m.WORKLOADS["standard"]["destinations"] and m.WORKLOADS["standard"]["h3_visits"] > 0


def test_the_configs_make_every_road_of_the_catalogue_once_and_what_each_kind_needs():
    configs = m.proxy_configs(m.WHERE_PX, FAKE_HOST, ("cert.pem", "key.pem"), SITE_PORT) + m.proxy_configs(m.WHERE_CTX, FAKE_HOST, ("cert.pem", "key.pem"), SITE_PORT)
    assert sorted(c["name"] for c in configs) == sorted(r.name for r in m.all_roads())
    for config in configs:
        parsed = proxies.ProxyConfig.from_dict(config)
        assert parsed.port == 0 and (parsed.kind == "https") == (parsed.cert is not None)
        assert (parsed.kind == "socks5") == ("udp" in config)
    with pytest.raises(ValueError, match="certificate"):
        m.proxy_configs(m.WHERE_PX, FAKE_HOST, None, SITE_PORT)
    assert {r.where for r in m.all_roads()} == {m.WHERE_PX, m.WHERE_CTX}


def test_the_declaration_a_case_forces_is_the_one_the_engine_reads():
    on, off = m.declaration_text("cli46", True, engine=m.ENGINE_WITHOUT_P6 - 1), m.declaration_text("cli46", False, engine=m.ENGINE_WITHOUT_P6 - 1)
    assert on.endswith(";p6=3000:651:46::/64") and on.startswith("v4=%s;v6=1;" % lab.client("cli46").v4.client)
    assert off.endswith(";v6=0;p6=") and m.declared_v6(on) == 1 and m.declared_v6(off) == 0 and m.declared_v6(None) is None and m.declared_v6("nothing") is None


def test_the_declaration_of_the_engine_74_has_two_fields_and_no_p6_and_the_engine_73_keeps_its_third():
    home = lab.client("cli46").v4.client
    for engine in (m.ENGINE_WITHOUT_P6, m.ENGINE_WITHOUT_P6 + 1):
        assert m.declaration_text("cli46", True, engine=engine) == "v4=%s;v6=1" % home
        assert m.declaration_text("cli46", False, engine=engine) == "v4=%s;v6=0" % home
        assert m.declared_v6(m.declaration_text("cli46", True, engine=engine)) == 1 and m.declared_v6(m.declaration_text("cli46", False, engine=engine)) == 0
    for engine in (m.ENGINE_WITHOUT_P6 - 1, 73):
        assert m.declaration_text("cli46", True, engine=engine) == "v4=%s;v6=1;p6=3000:651:46::/64" % home
        assert m.declaration_text("cli46", False, engine=engine) == "v4=%s;v6=0;p6=" % home


def test_the_engine_of_a_declaration_is_the_number_of_the_tag_of_the_active_seal():
    from invisible_core import seal

    number = engine_number_of_tag(seal.active_seal().tag)
    assert number is not None and m.engine_number() == number and m.engine_number() > 0
    assert m.declaration_text("cli46", True) == m.declaration_text("cli46", True, engine=m.engine_number())
    assert m.declaration_text("cli46", False) == m.declaration_text("cli46", False, engine=m.engine_number())
    forced = [c for c in m.cells_catalogue() if c.declaration is not None]
    assert forced and all(c.declaration.startswith("v4=") and (";p6=" in c.declaration) == (m.engine_number() < m.ENGINE_WITHOUT_P6) for c in forced)


PLATFORMS = ("linux", "windows")


def runs_on(platform: str) -> List[str]:
    return [c.id for c in m.cells_catalogue() if m.perimeter(c, platform).runs]


def test_a_part_is_written_as_i_of_n():
    assert m.parse_part(None) == (1, 1) and m.parse_part("2/3") == (2, 3)
    for bad in ("0/3", "4/3", "x", "1/", "1of3"):
        with pytest.raises(ValueError, match="DUALSTACK_PART"):
            m.parse_part(bad)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_the_parts_of_the_catalogue_are_disjoint_complete_and_the_same_every_time(platform):
    everything = m.cells_catalogue()
    for total in range(1, 13):
        parts = m.plan_parts(everything, total, platform)
        assert [p.index for p in parts] == list(range(1, total + 1))
        found = [c.id for p in parts for c in p.cells]
        assert len(found) == len(set(found)), "a cell is in two parts (%d parts)" % total
        assert sorted(found) == sorted(runs_on(platform)), "the parts together are not the cells that run on %s (%d parts)" % (platform, total)
        assert m.plan_parts(everything, total, platform) == parts, "another call gave another division"
        for index, part in enumerate(parts, 1):
            assert m.select_cells(everything, (index, total), platform) == list(part.cells)
            assert [c.id for c in part.cells] == sorted((c.id for c in part.cells), key=IDS.index), "the cells of a part are in the order of the catalogue"
        assert [p.diagnostics for p in parts].count(True) == 1, "the diagnoses are run by one part, not by each (%d parts)" % total


@pytest.mark.parametrize("platform", PLATFORMS)
def test_a_part_runs_each_reference_its_cells_need_once_and_no_other(platform):
    for total in (1, 4, 7):
        for part in m.plan_parts(m.cells_catalogue(), total, platform):
            needed = [r for c in part.cells for r in m.needed_references(c, m.perimeter(c, platform))]
            assert list(part.references) == list(dict.fromkeys(needed))
            assert part.browser_runs == len(part.cells) + len(part.references) + (len(m.diagnosis_runs()) if part.diagnostics else 0)


def test_windows_does_not_count_the_cells_it_does_not_run_nor_the_udp_references_it_does_not_read():
    everything = m.cells_catalogue()
    (only,) = m.plan_parts(everything, 1, "windows")
    assert [c.id for c in only.cells] == runs_on("windows") and "direct-cli4" in [c.id for c in only.cells], "direct-cli4 runs on Windows, in a lab of its own home (Perimeter.lab_home)"
    assert "proxy-http-v4" not in [c.id for c in only.cells], "a cell that has a reference in cli4 and does not name that home (Cell.windows_home) is still the home with NAT44, which Windows does not make"
    assert m.Reference("cli46u", "standard") not in only.references, "proxy-http-v6first runs on Windows without its UDP slot: its reference of the UDP is not run"
    (linux,) = m.plan_parts(everything, 1, "linux")
    assert len(linux.cells) == len(everything) and m.Reference("cli46u", "standard") in linux.references


@pytest.mark.parametrize("platform", PLATFORMS)
def test_the_division_does_not_depend_on_the_hash_seed_of_the_process(platform):
    out = [subprocess.run([sys.executable, str(HERE / "_dualstack_matrix.py"), "plan", "--parts", "7", "--platform", platform], capture_output=True, text=True, check=True,
                          env={**os.environ, "PYTHONHASHSEED": seed}).stdout for seed in ("0", "1", "12345")]
    assert out[0] == out[1] == out[2] and out[0].startswith("part 1/7 (%s)" % platform)


def test_the_cost_of_a_part_is_a_count_of_visits_and_of_starts_of_a_browser():
    assert m.START_VISITS == 4
    with_udp, without_udp = m.Reference("cli46", "standard"), m.Reference("cli46u", "standard")
    assert m.run_visits("standard", with_udp) == (len(lab.DESTINATIONS) + 1) * (1 + m.H3_VISITS), "each destination: the first visit and the extra ones while it is not HTTP/3"
    assert m.run_visits("standard", without_udp) == len(lab.DESTINATIONS) + 1 and m.run_visits("standard", None) == len(lab.DESTINATIONS) + 1, "no UDP to the site: one visit each"
    assert m.run_visits("contexts", None, m.EXECUTOR_CELLS, m.cell_by_id("context-a").contexts) == 2 and m.run_visits("plain", None, m.EXECUTOR_PLAIN) == 1 and m.run_visits("preconnect", None, m.EXECUTOR_PRECONNECT) == 3, "the page, the fence and the real request"
    cell = Cell_("only", ref=m.Reference("cli46", "dual-only"))
    part = m.PartPlan(1, (cell,), (cell.ref_family,))
    assert (part.browser_runs, part.visits, part.cost) == (2, 2, 2 + 2 * m.START_VISITS), "one run of ours and one of retail, one visit each"
    assert m.PartPlan(1, (cell,), (cell.ref_family,), True).browser_runs == 2 + len(m.diagnosis_runs())


def Cell_(cell_id: str, ref: Optional[m.Reference], workload: str = "dual-only") -> m.Cell:
    return m.Cell(cell_id, "synthetic", "cli46", workload=workload, ref_family=ref)


def test_cells_that_ask_the_same_reference_are_in_the_same_part_when_the_cost_allows():
    """A small catalogue: two cells of one reference and two of another: with two parts each pair stays together (a reference is run once, not twice)."""
    a, b = m.Reference("cli46", "standard"), m.Reference("cli4", "standard")
    synthetic = [Cell_("a1", a, "standard"), Cell_("a2", a, "standard"), Cell_("b1", b, "standard"), Cell_("b2", b, "standard")]
    first, second = m.plan_parts(synthetic, 2, "linux")
    assert sorted(c.id for c in first.cells) != sorted(c.id for c in second.cells)
    for part in (first, second):
        assert sorted(c.id for c in part.cells) in (["a1", "a2"], ["b1", "b2"]) and len(part.references) == 1
    assert sorted(c.id for c in first.cells + second.cells) == ["a1", "a2", "b1", "b2"]
    (single,) = m.plan_parts(synthetic, 1, "linux")
    assert [c.id for c in single.cells] == ["a1", "a2", "b1", "b2"] and set(single.references) == {a, b}


def test_a_group_that_costs_more_than_the_mean_is_cut_and_the_pieces_go_to_other_parts():
    a = m.Reference("cli46", "standard")
    synthetic = [Cell_("a%d" % n, a, "standard") for n in range(6)] + [Cell_("lone", m.Reference("cli4", "standard"), "standard")]
    parts = m.plan_parts(synthetic, 3, "linux")
    assert sorted(c.id for p in parts for c in p.cells) == sorted(c.id for c in synthetic)
    assert all(p.cells for p in parts), "no part is left empty while one holds a group that costs more than the mean"
    assert max(p.cost for p in parts) < m.plan_parts(synthetic, 1, "linux")[0].cost


def test_the_plan_command_prints_every_part_and_the_total(capsys):
    assert m.main(["plan", "--parts", "3", "--platform", "windows"]) == 0
    text = capsys.readouterr().out
    assert [line.split(":")[0] for line in text.splitlines() if line.startswith("part ")] == ["part %d/3 (windows)" % n for n in (1, 2, 3)]
    assert "total (windows, 3 parts)" in text and "browser_runs=" in text and "max_visits=" in text and "cost=" in text
    with pytest.raises(ValueError, match="at least 1"):
        m.plan_parts(m.cells_catalogue(), 0)


# ---------------------------------------------------------------------------------------------------------------------------------------------- where UDP reaches the site

def expected_quic_road(udp: Optional[m.Reference]) -> bool:
    """The rule from its definition: the network of the reference that carries what travels over UDP is a network of the lab that carries UDP, and it is not the retail through a proxy."""
    return udp is not None and udp.net in m.UDP_NETWORKS and udp.road is None


@pytest.mark.parametrize("cell", m.cells_catalogue(), ids=IDS)
def test_the_case_of_each_cell_says_whether_udp_reaches_the_site_by_the_network_of_its_udp_reference(cell):
    udp = cell.ref_udp if cell.ref_udp is not None else cell.ref_family
    case = m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb")
    assert case["quic_road"] is expected_quic_road(udp)
    assert cells.parse_case(case, cell.side)["quic_road"] is case["quic_road"]


@pytest.mark.parametrize("ref", m.references_of(list(m.cells_catalogue())) + [d.reference for d in m.PROXY_DIAGNOSES], ids=lambda r: r.id)
def test_the_case_of_each_reference_says_whether_udp_reaches_the_site(ref):
    case = m.build_reference_case(ref, fake_ports(), "lab-trust.pem")
    assert case["quic_road"] is (ref.net in m.UDP_NETWORKS and ref.road is None)
    assert cells.parse_case(case, "retail")["quic_road"] is case["quic_road"]


def planned_visits(case: Dict[str, Any]) -> int:
    """The visits a case file asks for, read from the file: each destination of it (and of its contexts) once, and ``h3_visits`` more."""
    listed = len(case["destinations"]) + sum(len(c["destinations"]) for c in case.get("contexts", []))
    return listed * (1 + case["h3_visits"])


@pytest.mark.parametrize("cell", m.cells_catalogue(), ids=IDS)
def test_a_cell_gets_the_extra_visits_of_its_workload_only_where_udp_reaches_the_site(cell):
    udp = cell.ref_udp if cell.ref_udp is not None else cell.ref_family
    case = m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb")
    reaches = udp is not None and udp.net in m.UDP_NETWORKS and udp.road is None
    assert case["h3_visits"] == (m.WORKLOADS[cell.workload]["h3_visits"] if reaches else 0)
    assert m.run_visits(cell.workload, cell.udp_reference, cell.executor, cell.contexts) == planned_visits(case) + m.EXECUTOR_VISITS.get(cell.executor, 0), "the plan counts the visits the case makes"


@pytest.mark.parametrize("ref", m.references_of(list(m.cells_catalogue())) + [d.reference for d in m.PROXY_DIAGNOSES], ids=lambda r: r.id)
def test_a_reference_gets_the_extra_visits_of_its_workload_only_where_udp_reaches_the_site(ref):
    case = m.build_reference_case(ref, fake_ports(), "lab-trust.pem")
    reaches = ref.net in m.UDP_NETWORKS and ref.road is None
    assert case["h3_visits"] == (m.WORKLOADS[ref.workload]["h3_visits"] if reaches else 0)
    assert m.run_visits(ref.workload, ref, ref.executor) == planned_visits(case) + m.EXECUTOR_VISITS.get(ref.executor, 0)


def test_the_cost_of_a_part_counts_the_visits_of_the_cases_it_makes():
    """A part's visits are the sum, over its cells, its references and the diagnoses, of the visits the case files of those runs ask for."""
    for part in m.plan_parts(m.cells_catalogue(), 5, "linux"):
        want = [planned_visits(m.build_case(c, fake_ports(), "ca.pem", "g.mmdb")) + m.EXECUTOR_VISITS.get(c.executor, 0) for c in part.cells]
        want += [planned_visits(m.build_reference_case(r, fake_ports(), "t.pem")) + m.EXECUTOR_VISITS.get(r.executor, 0) for r in part.references]
        if part.diagnostics:
            want += [planned_visits(m.build_reference_case(r, fake_ports(), "t.pem")) for r in m.DIAGNOSTICS]
            want += [planned_visits(case) for d in m.PROXY_DIAGNOSES for case in (m.build_case(d.cell, fake_ports(), "ca.pem", "g.mmdb"), m.build_reference_case(d.reference, fake_ports(), "t.pem"))]
        assert part.runs == want


@pytest.mark.parametrize("cell_id, wait", [
    ("direct-cli4", True), ("direct-cli46", True), ("direct-cli46u", False),
    ("proxy-socks5-both-v6first", True), ("proxy-socks5-both-v4", True), ("proxy-socks5-v4-v4", True),
    ("proxy-socks5-none-v4", False), ("proxy-socks5-v4-v6first", False), ("proxy-http-v4", False), ("proxy-https-v6first", False), ("proxy-socks4-v4", False), ("proxy-socks4-v6", False),
])
def test_the_wait_for_quic_is_for_the_networks_that_carry_udp_and_not_for_a_proxy_without_it_or_cli46u(cell_id, wait):
    assert m.build_case(m.cell_by_id(cell_id), fake_ports(), "ca.pem", "geoip.mmdb")["quic_road"] is wait


def test_the_references_of_the_selected_cells_are_made_once_and_the_diagnosis_last():
    found = m.references_of(list(m.cells_catalogue()))
    assert len(found) == len(set(found)) and found[-len(m.DIAGNOSTICS):] == list(m.DIAGNOSTICS)
    assert m.Reference("cli46", "standard") in found and m.Reference("cli46u", "standard") in found


# ---------------------------------------------------------------------------------------------------------------------------------------------- Windows' perimeter

def test_linux_runs_everything_and_windows_says_why_for_what_it_does_not():
    for cell in m.cells_catalogue():
        assert m.perimeter(cell, "linux") == m.Perimeter()
        windows = m.perimeter(cell, "windows")
        assert windows.runs or windows.why_os, "%s does not run on Windows and says nothing" % cell.id
        for key, why, cost in windows.why_os:
            assert key in lab.WINDOWS_WHY_OS and why == lab.WINDOWS_WHY_OS[key][0] and cost == lab.WINDOWS_WHY_OS[key][1]


@pytest.mark.parametrize("cell_id, runs, skip, keys", [
    ("direct-cli46", True, (), ()),
    ("direct-cli4", True, (), ()),
    ("direct-cli6", False, (), ("direct IPv6 only",)),
    ("direct-cli46u", False, (), ("dual-stack network that filters UDP",)),
    ("proxy-socks5-both-v6first", True, (), ()),
    ("proxy-http-v6first", True, (m.UDP,), ("dual-stack network that filters UDP",)),
    ("proxy-http-v4", False, (), ("home with NAT44",)),
    ("proxy-socks4-v6", True, (), ()),
    ("context-a", False, (), ("proxies with an exit of their own, reached from a home", "home with NAT44")),
    ("e1-permission", False, (), ("a machine whose host addresses are only its own",)),
    ("e1e-permission-no-udp", False, (), ("dual-stack network that filters UDP",)),
    ("e4-v6off", False, (), ("home with NAT44",)),
])
def test_the_perimeter_of_windows_for_some_cells(cell_id, runs, skip, keys):
    perimeter = m.perimeter(m.cell_by_id(cell_id), "windows")
    assert (perimeter.runs, perimeter.skip_slots, tuple(k for k, _w, _c in perimeter.why_os)) == (runs, skip, keys)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the readings

def test_an_outcome_is_a_class_a_family_and_a_protocol():
    rec = record([visit("dual", 6), visit("v6only", outcome="error:dnsNotFound"), visit("v4only", outcome="unmeasured"), visit("lit4", 4, "h2"), visit("lit4", 4, "h3", n=2)])
    got = m.readings(rec)
    assert got["tcp.dual"] == "ok/6/h2" and got["tcp.v6only"] == "error" and got["tcp.v4only"] == m.UNMEASURED
    assert got["h3.dual"] == "no-h3" and got["h3.v6only"] == "n/a" and got["h3.v4only"] == m.UNMEASURED and got["h3.lit4"] == "h3/4"
    assert m.readings(rec, dests=["lit6"]) == {"tcp.lit6": m.UNMEASURED, "h3.lit6": m.UNMEASURED}


def test_two_error_pages_with_other_codes_are_the_same_outcome():
    assert m.readings(record([visit("dual", outcome="error:proxyConnectFailure")]))["tcp.dual"] == m.readings(record([visit("dual", outcome="error:dnsNotFound")]))["tcp.dual"] == "error"


def test_the_family_of_tcp_and_of_quic_are_read_apart_and_together():
    rec = record([visit("h3hint", 4, "h2"), visit("h3hint", 6, "h3", n=2)])
    got = m.readings(rec, sync=True)
    assert got["tcp.h3hint"] == "ok/4" and got["h3.h3hint"] == "h3/6" and got["h3.sync.h3hint"] == "tcp=4,quic=6", "a destination that has an HTTPS record reads the outcome and the family of its first visit, never its protocol"
    assert m.readings(record([visit("dual", 4, "h2")]))["tcp.dual"] == "ok/4/h2", "a destination with no HTTPS record keeps the protocol in its reading"
    assert m.readings(record([visit("h3hint", 6, "h2"), visit("h3hint", 6, "h3", n=2)]), sync=True)["h3.sync.h3hint"] == "same"
    assert m.readings(record([visit("h3hint", 6, "h2")]), sync=True)["h3.sync.h3hint"] == "no-h3"
    assert m.slot_of("h3.sync.h3hint") == m.UDP and m.slot_of("webrtc.reflexive") == m.UDP and m.slot_of("tcp.dual") == m.FAMILY and m.slot_of("webrtc.host") == m.FAMILY
    assert m.slot_of("webrtc.relation.srflx") == m.UDP and m.slot_of("webrtc.relation.host") == m.FAMILY, "the server-reflexive relation travels over UDP, the host relation is the machine's"


def test_what_a_page_can_tell_of_a_candidate_is_its_type_family_and_the_kind_of_address():
    assert [m.role_of(c) for c in ("mdns", "private", "cli46.lan4", "cli46.lan6", "rt46.wan4", "px.wan6", "other")] == ["mdns", "private", "private", "public", "public", "public", "public"]
    got = m.webrtc_columns(webrtc([candidate("host", None, "mdns"), candidate("host", None, "mdns"), candidate("srflx", 4, "rt4.wan4")],
                                  [{"family": 4, "protocol": "udp", "matches_host": False}], consecutive=True))
    assert got == {"webrtc.host": "host/udp/-/mdns|host/udp/-/mdns|rel:ports_consecutive=True", "webrtc.reflexive": "rel:srflx/4/udp/matches_host=False|srflx/udp/4/public",
                   "webrtc.relation.host": "host4=none|host6=none", "webrtc.relation.srflx": "srflx4=yes|srflx6=no"}
    assert m.webrtc_columns(None) == {} and m.webrtc_columns(webrtc(gathering="gathering")) == {"webrtc.host": m.UNMEASURED, "webrtc.reflexive": m.UNMEASURED, "webrtc.relation.host": m.UNMEASURED, "webrtc.relation.srflx": m.UNMEASURED}
    assert m.webrtc_columns(webrtc())["webrtc.reflexive"] == "none"


def test_tokens_are_compared_as_a_multiset():
    assert m.token_diff("a|a|b", "a|b|c") == ["+a", "-c"] and m.token_diff("a|b", "a|b") == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- the comparison

def test_a_column_that_agrees_is_no_difference_and_one_that_does_not_is_written_the_same_way_every_time():
    assert m.compare({"tcp.dual": "ok/6/h2"}, {"tcp.dual": "ok/6/h2"}, {}) == ([], [])
    differences, broken = m.compare({"tcp.dual": "ok/4/h2"}, {"tcp.dual": "ok/6/h2"}, {})
    assert broken == [] and [(d.column, d.signature, d.unmeasured) for d in differences] == [("tcp.dual", "tcp.dual ours=ok/4/h2 retail=ok/6/h2", False)]


def test_an_absence_is_not_an_agreement():
    differences, _ = m.compare({"tcp.dual": "ok/4/h2"}, {"tcp.dual": "ok/4/h2", "tcp.lit6": "ok/6/h2"}, {})
    assert [d.signature for d in differences] == ["tcp.lit6 ours=absent retail=ok/6/h2"]
    differences, _ = m.compare({"tcp.lit6": "ok/6/h2"}, {}, {})
    assert [d.signature for d in differences] == ["tcp.lit6 ours=ok/6/h2 retail=absent"]


def test_a_value_ours_did_not_measure_is_a_difference_and_one_retail_did_not_measure_is_a_broken_control():
    differences, broken = m.compare({"tcp.dual": m.UNMEASURED, "tcp.lit4": "ok/4/h2"}, {"tcp.dual": "ok/6/h2", "tcp.lit4": m.UNMEASURED}, {})
    assert [(d.column, d.unmeasured) for d in differences] == [("tcp.dual", True)] and broken == ["tcp.lit4"]


def test_each_column_is_read_against_the_reference_of_its_slot_and_a_skipped_slot_is_not_read():
    family, udp = {"tcp.dual": "ok/6/h2", "h3.dual": "h3/6"}, {"tcp.dual": "ok/4/h2", "h3.dual": "no-h3"}
    ours = {"tcp.dual": "ok/6/h2", "h3.dual": "no-h3"}
    assert m.compare(ours, family, udp) == ([], [])
    differences, _ = m.compare(ours, family, family)
    assert [d.column for d in differences] == ["h3.dual"]
    assert m.compare(ours, family, family, skip=(m.UDP,)) == ([], [])


def test_e1_with_the_permission_is_one_extra_reflexive_candidate_over_ipv6():
    retail = record(rtc=webrtc([candidate("host", 4, "cli46.lan4"), candidate("host", 6, "cli46.lan6"), candidate("srflx", 4, "rt46.wan4")],
                               [{"family": 4, "protocol": "udp", "matches_host": False}]))
    ours = record(rtc=webrtc([candidate("host", 4, "private"), candidate("host", 6, "other"), candidate("srflx", 4, "rt46.wan4"), candidate("srflx", 6, "cli46.lan6")],
                             [{"family": 4, "protocol": "udp", "matches_host": False}, {"family": 6, "protocol": "udp", "matches_host": False}]))
    differences, _ = m.compare(m.readings(ours, dests=[]), m.readings(retail, dests=[]), m.readings(retail, dests=[]))
    assert [d.signature for d in differences] == ["webrtc.reflexive +rel:srflx/6/udp/matches_host=False +srflx/udp/6/public", "webrtc.relation.host +host6=other -host6=public", "webrtc.relation.srflx -srflx6=no +srflx6=yes"]


def test_a_host_candidate_at_another_address_is_seen_by_the_relation_when_the_shape_is_the_same():
    """The shape (type, protocol, family, role) of ours and retail's candidates is the same; only the address of the IPv6 host differs from the public one. The old columns cannot see it."""
    retail = record(rtc=webrtc([candidate("host", 4, "cli46.lan4"), candidate("host", 6, "cli46.lan6"), candidate("srflx", 4, "rt46.wan4")], [{"family": 4, "protocol": "udp", "matches_host": False}]))
    ours = record(rtc=webrtc([candidate("host", 4, "private"), candidate("host", 6, "other"), candidate("srflx", 4, "rt46.wan4")], [{"family": 4, "protocol": "udp", "matches_host": False}]))
    got_ours, got_retail = m.readings(ours, dests=[]), m.readings(retail, dests=[])
    assert got_ours["webrtc.host"] == got_retail["webrtc.host"] and got_ours["webrtc.reflexive"] == got_retail["webrtc.reflexive"], "the shape of the candidates agrees"
    assert (got_retail["webrtc.relation.host"], got_retail["webrtc.relation.srflx"]) == ("host4=other|host6=public", "srflx4=yes|srflx6=no")
    assert (got_ours["webrtc.relation.host"], got_ours["webrtc.relation.srflx"]) == ("host4=other|host6=other", "srflx4=yes|srflx6=no")
    differences, _ = m.compare(got_ours, got_retail, got_retail)
    assert [d.signature for d in differences] == ["webrtc.relation.host +host6=other -host6=public"]
    assert m.compare(got_retail, got_retail, got_retail) == ([], []), "the public host and no IPv6 server-reflexive candidate agree with retail"


def test_the_relation_has_no_port_and_no_address_and_a_record_without_it_is_unmeasured():
    columns = m.webrtc_columns(webrtc([candidate("host", 6, "cli46.lan6"), candidate("srflx", 6, "cli46.lan6")]))
    got = columns["webrtc.relation.host"] + "|" + columns["webrtc.relation.srflx"]
    assert got == "host4=none|host6=public|srflx4=no|srflx6=yes" and not any(ch.isdigit() for ch in got.replace("host4", "").replace("host6", "").replace("srflx4", "").replace("srflx6", ""))
    old = webrtc([candidate("host", 6, "cli46.lan6")])
    old["relations"] = {"srflx_matches_host": [], "host_udp_ports_consecutive": None}
    unmeasured = m.webrtc_columns(old)
    assert unmeasured["webrtc.relation.host"] == unmeasured["webrtc.relation.srflx"] == m.UNMEASURED, "a record that does not carry the relations is not an agreement"


def test_e1e_with_no_udp_is_the_missing_ipv6_host_candidate():
    retail = record(rtc=webrtc([candidate("host", 4, "cli46u.lan4"), candidate("host", 6, "cli46u.lan6")]))
    ours = record(rtc=webrtc([candidate("host", 4, "private")]))
    differences, _ = m.compare(m.readings(ours, dests=[]), m.readings(retail, dests=[]), m.readings(retail, dests=[]))
    assert [d.signature for d in differences] == ["webrtc.host -host/udp/6/public", "webrtc.relation.host +host6=none -host6=public"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the checks beside the columns

def test_the_v6_the_core_wrote_is_read_from_the_environment_and_judged_by_the_road():
    assert m.check_declaration(True, declared(1)) is None and m.check_declaration(False, declared(0)) is None and m.check_declaration(None, None) is None
    assert m.check_declaration(True, declared(0)).signature == "declaration.v6 ours=0 expected=1"
    assert m.check_declaration(False, declared(1)).signature == "declaration.v6 ours=1 expected=0"
    missing = m.check_declaration(True, None)
    assert missing is not None and missing.unmeasured, "no declaration seen is not a pass"


def test_the_atyp_of_the_dual_visit_has_the_family_the_cores_own_requests_arrived_by():
    site = SITE_PORT
    connect = lambda atyp, outcome="ok", port=site: {"command": "CONNECT", "port": port, "atyp": atyp, "outcome": outcome}      # noqa: E731
    echo = lambda *families: [{"service": "echo", "family": f, "host": "icanhazip.com"} for f in families]      # noqa: E731
    assert m.check_atyp([connect(4)], site, echo(6)) is None
    assert m.check_atyp([connect(1)], site, echo(4)) is None
    assert m.check_atyp([connect(4), connect(1)], site, echo(4, 6)) is None
    assert m.check_atyp([connect(1)], site, echo(6)).signature == "atyp.family ours=4 expected=6"
    assert m.check_atyp([connect(3)], site, echo(4)).signature == "atyp.family ours=name expected=4"
    assert m.check_atyp([connect(4, "family_not_allowed"), connect(1)], site, echo(4)) is None, "the first grant is the dual visit: a refusal is not"
    assert m.check_atyp([connect(1, port=site + 1)], site, echo(4)).unmeasured and m.check_atyp([connect(1)], site, []).unmeasured


def test_the_doh_is_asked_for_a_and_aaaa_by_each_name_that_has_an_a_record_whatever_the_exit_declares():
    """The expectation does not depend on the declaration: Windows retail with only IPv4 asked A and AAAA (run 49156100056) and the DoH of Firefox skips the AAAA only with ``network.dns.disableIPv6``
    (``netwerk/dns/TRRQuery.cpp:129``)."""
    asked = lambda *items: [{"service": "doh", "type": t, "name": n} for n, t in items]      # noqa: E731
    both = [("dual.test", "A"), ("dual.test", "AAAA"), ("dual.test", "HTTPS")]
    assert m.RESOLVED_TYPES == "A+AAAA"
    assert m.check_doh(asked(*both)) is None
    assert m.check_doh(asked(("dual.test", "A"), ("dual.test", "HTTPS"))).signature == "doh.types ours=A expected=A+AAAA"
    assert m.check_doh(asked(("dual.test", "A"), ("dual.test", "A"))).signature == "doh.types ours=A expected=A+AAAA"
    assert m.check_doh([]).signature == "doh.types ours=none expected=A+AAAA"
    assert m.check_doh(asked(("dual.test", "AAAA"))).signature == "doh.types ours=AAAA expected=A+AAAA", "a name asked for AAAA only is a difference too"
    with pytest.raises(TypeError):
        m.check_doh(asked(*both), 0)      # type: ignore[call-arg]  # the declaration is no input of the expectation


def test_the_types_are_judged_name_by_name_so_a_name_that_lacks_one_is_not_hidden_by_another_that_has_it():
    asked = lambda *items: [{"service": "doh", "type": t, "name": n} for n, t in items]      # noqa: E731
    with_a = m.names_with_an_a_record()
    assert {"dual.test", "v4only.test", m.services.HINT_HOST, m.services.PRE_HOST} <= with_a and "v6only.test" not in with_a, "v6only.test carries the AAAA and no A record"
    one_lacks = asked(("dual.test", "A"), ("dual.test", "AAAA"), ("v4only.test", "A"), ("v6only.test", "AAAA"), ("v6only.test", "A"))
    assert m.check_doh(one_lacks).signature == "doh.types ours=A expected=A+AAAA", "the AAAA of dual.test is not lent to v4only.test, and v6only.test is not judged"
    assert m.check_doh(asked(("dual.test", "A"), ("dual.test", "AAAA"), ("v4only.test", "A"), ("v4only.test", "AAAA"), ("v6only.test", "AAAA"))) is None
    two = asked(("dual.test", "A"), ("v4only.test", "AAAA"))
    assert m.check_doh(two).signature == "doh.types ours=A|AAAA expected=A+AAAA"


def test_the_families_ours_tried_against_the_site_are_those_the_retail_run_of_the_reference_tried():
    site = SITE_PORT
    log = lambda *pairs: [{"command": "CONNECT", "port": site, "atyp": a, "outcome": o} for a, o in pairs]      # noqa: E731
    accepted = lambda *families, port=site: [{"service": "site", "event": "accept", "port": port, "family": f} for f in families]      # noqa: E731
    assert m.check_order(log((1, "ok")), site, accepted(4)) is None
    assert m.check_order(log((4, "family_not_allowed"), (1, "ok")), site, accepted(4, 4)).signature == "order.atyp ours=6,4 retail=4"
    assert m.check_order(log((1, "ok"), (4, "family_not_allowed")), site, accepted(4)).signature == "order.atyp ours=4,6 retail=4"
    assert m.check_order(log((4, "family_not_allowed"), (1, "ok")), site, accepted(6, 4)) is None, "retail that tried IPv6 first and then IPv4 is the same order"
    assert m.check_order(log((1, "ok")), site, accepted(6, 4)).signature == "order.atyp ours=4 retail=6,4"
    assert m.check_order(log((1, "ok"), (3, "ok")), site, accepted(4)) is None, "a name (ATYP 3) is no family"
    assert m.check_order([], site, accepted(4)).unmeasured and m.check_order(log((1, "ok")), site, []).unmeasured
    assert m.check_order(log((1, "ok")), site, accepted(4, port=site + 1)).unmeasured, "an accept on another port is not the site's"
    assert m.check_order(log((1, "ok")), site, [{"service": "hint", "event": "accept", "port": site, "family": 4}]).unmeasured, "only the site's own accepts count"


def test_a_connection_from_the_exit_of_the_home_over_either_family_is_a_leak():
    quiet = [{"service": "site", "client": "unknown", "family": 6, "event": "accept"}, {"service": "echo", "client": "cli46", "family": 6}, {"service": "doh", "client": "cli46", "family": 4}]
    assert m.check_leak(quiet, "cli46") is None, "only what reaches a site counts, and only from the home's own exit"
    for family in (4, 6):
        loud = [{"service": "site", "client": "cli46", "family": family, "event": "accept"}, {"service": "hint", "client": "cli46", "family": family, "event": "handshake"}]
        assert m.check_leak(loud, "cli46").signature == "leak.site ours=2 expected=0"


def test_the_proxies_of_context_a_leave_by_an_exit_the_home_does_not_have():
    assert m.WHERE_CTX == lab.CONTEXT_PROXY and {r.where for r in (m.HOME_SOCKS5_V4, m.HOME_HTTP_V4)} == {lab.CONTEXT_PROXY}
    assert not set(lab.context_proxy_exits()) & set(lab.client("cli46").seen), "a connection from the exit of the home must be told from one that left a proxy"
    assert all(lab.client_of_source(a) == "unknown" for a in lab.context_proxy_exits())


def test_the_address_the_lab_sees_of_a_client_is_the_exit_of_its_router_or_its_own_ipv6_address():
    c46 = lab.client("cli46")
    assert m.address_seen("cli46", 6) == c46.v6.client and m.address_seen("cli46", 4) == lab.router("rt46").wan4.client
    assert m.address_seen("cli6", 6) == lab.client("cli6").v6.client
    with pytest.raises(ValueError, match="IPv4"):
        m.address_seen("cli6", 4)
    assert m.proxy_exit_address(4) == lab.router("px").wan4.client and m.proxy_exit_address(6) == lab.router("px").wan6.client


def test_the_database_of_the_lab_gives_the_zone_of_an_exit(tmp_path):
    import _lab_egress

    path = tmp_path / "geoip.mmdb"
    path.write_bytes(_lab_egress.lab_database_bytes())
    lookup = m.zone_reader(path)
    zones = {row[0]: row[1] for table in lab._geoip_tables() for row in table.values()}
    assert lookup(m.address_seen("cli46", 6)) == zones["PT"] and lookup(m.address_seen("cli46", 4)) == zones["DE"]
    assert lookup(m.proxy_exit_address(4)) == zones["BR"] and lookup(m.proxy_exit_address(6)) == zones["KR"]
    assert lookup(lab.SITE4) is None


def test_the_zone_ours_declares_is_the_zone_of_the_address_retail_arrived_by():
    seen = {m.address_seen("cli46", 6): "Europe/Lisbon", m.address_seen("cli46", 4): "Europe/Berlin"}
    zone_of = seen.get
    retail = record([visit("dual", 6)])
    good = record(session={"timezone": "Europe/Lisbon", "language": "pt-PT", "languages": ["pt-PT", "pt"]})
    assert m.check_zone(good, retail, "cli46", zone_of) == []
    wrong = m.check_zone(record(session={"timezone": "Europe/Berlin", "language": "de", "languages": ["de"]}), retail, "cli46", zone_of)
    assert [d.signature for d in wrong] == ["zone.timezone ours=Europe/Berlin expected=Europe/Lisbon"]
    v4 = m.check_zone(record(session={"timezone": "Europe/Berlin", "language": "de", "languages": ["de"]}), record([visit("dual", 4)]), "cli46", zone_of)
    assert v4 == []
    odd = m.check_zone(record(session={"timezone": "Europe/Lisbon", "language": "pt", "languages": ["pt-PT"]}), retail, "cli46", zone_of)
    assert [d.signature for d in odd] == ["zone.language ours=pt expected=pt-PT"]
    assert all(d.unmeasured for d in m.check_zone(record(session=None), retail, "cli46", zone_of))
    assert all(d.unmeasured for d in m.check_zone(good, record([visit("dual", outcome="error:x")]), "cli46", zone_of))


def test_the_zone_of_a_context_is_the_zone_of_the_exit_of_its_own_proxy():
    zones = {m.proxy_exit_address(6): "Asia/Seoul", m.proxy_exit_address(4): "America/Sao_Paulo"}
    both = m.CONTEXT_ROAD_DUAL
    assert m.check_context_zone({"timezone": "Asia/Seoul", "family": 6}, zones.get, both) is None
    assert m.check_context_zone({"timezone": "America/Sao_Paulo", "family": 6}, zones.get, both).signature == "zone.context ours=America/Sao_Paulo expected=Asia/Seoul"
    assert m.check_context_zone({"timezone": "Asia/Seoul", "family": None}, zones.get, both).unmeasured, "an exit with both families is known by the visit only"


def test_the_exit_of_a_context_with_one_family_is_known_when_its_visit_failed():
    """context-c: the visit of the name behind an exit that has only IPv6 ends in an error page, so the record has no family: the expected zone is still the one of the IPv6 exit of the road."""
    zones = {m.proxy_exit_address(6): "Asia/Seoul", m.proxy_exit_address(4): "America/Sao_Paulo"}
    road = m.CONTEXT_ROAD_V6
    assert m.context_exit_family(road, None) == 6 and m.context_exit_family(m.LAUNCH_ROAD, None) == 4 and m.context_exit_family(m.CONTEXT_ROAD_DUAL, None) is None
    assert m.context_exit_family(m.CONTEXT_ROAD_DUAL, 4) == 4
    failed = {"timezone": "America/Sao_Paulo", "family": None}
    assert m.check_context_zone(failed, zones.get, road).signature == "zone.context ours=America/Sao_Paulo expected=Asia/Seoul"
    assert m.check_context_zone({"timezone": "Asia/Seoul", "family": None}, zones.get, road) is None
    assert m.check_context_zone({"timezone": m.UNMEASURED, "family": None}, zones.get, road).unmeasured
    cell = m.cell_by_id("context-c")
    result = m.judge_cell(cell, run(record(), extra=failed, trap_log=[]), {}, fake_ports(), zones.get)
    assert [d.signature for d in result.differences] == ["zone.context ours=America/Sao_Paulo expected=Asia/Seoul"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- one cell

def standard_visits(**families: Any) -> List[Dict[str, Any]]:
    out = []
    for dest in m.reads_of("standard"):
        out.append(visit(dest, families.get(dest, 6 if dest in ("dual", "v6only", "lit6", "h3hint") else 4)) if families.get(dest) != "error" else visit(dest, outcome="error:x"))
    return out


def standard_record(**families: Any) -> Dict[str, Any]:
    return record(standard_visits(**families), webrtc(), {"timezone": "Europe/Lisbon", "language": "pt-PT", "languages": ["pt-PT"]})


def refs_for(cell: m.Cell, rec: Dict[str, Any]) -> Dict[str, m.RunData]:
    return {r.id: run(copy.deepcopy(rec)) for r in cell.references}


def test_a_cell_that_reads_what_retail_reads_has_no_difference():
    cell = m.cell_by_id("direct-cli46")
    result = m.judge_cell(cell, run(standard_record(), declared(1)), refs_for(cell, standard_record()), fake_ports(), {m.address_seen("cli46", 6): "Europe/Lisbon"}.get)
    assert result.differences == [] and result.reference_problems == []


def test_a_cell_that_reads_ipv4_where_retail_reads_ipv6_differs_in_the_columns_and_in_the_declaration_of_the_core_of_today():
    cell = m.cell_by_id("direct-cli46")
    ours = standard_record(dual=4, h3hint=4)
    result = m.judge_cell(cell, run(ours, declared(0)), refs_for(cell, standard_record()), fake_ports(), lambda a: "Europe/Lisbon")
    assert sorted(d.signature for d in result.differences) == sorted(["declaration.v6 ours=0 expected=1", "tcp.dual ours=ok/4/h2 retail=ok/6/h2", "tcp.h3hint ours=ok/4 retail=ok/6"])


def test_a_launch_that_fails_is_one_difference_that_names_the_error_and_nothing_else():
    cell = m.cell_by_id("direct-cli46")
    result = m.judge_cell(cell, run(record(launch_ok=False)), refs_for(cell, standard_record()), fake_ports(), lambda a: None)
    assert [d.signature for d in result.differences] == ["launch ours=failed:GeoTimezoneError retail=ok"]


ECHOES = ("api.ipify.org", "icanhazip.com")
REFUSAL = ("an IPv6-only host without a proxy is not supported: the machine a session declares always has an IPv4 adapter. Use a proxy, or run on a network that has IPv4\n"
           "the IPv4 echoes asked of this exit failed (3):\n  https://api.ipify.org 0.1s connect_failed: x")


def refused(message: str = REFUSAL, cls: str = "GeoTimezoneError") -> m.RunData:
    rec = record()
    rec["launch"] = {"ok": False, "error": {"class": cls, "message": message}}
    return run(rec)


def test_a_direct_launch_on_an_exit_with_no_ipv4_must_be_refused_and_say_why_and_what_to_do():
    cell = m.cell_by_id("direct-cli6")
    assert cell.refusal and cell.checks == ("refusal",) and cell.expect_v6 is None
    judge = lambda data: [d.signature for d in m.judge_cell(cell, data, refs_for(cell, standard_record()), fake_ports(), lambda a: None, echo_names=ECHOES).differences]      # noqa: E731
    assert judge(refused()) == []
    assert judge(run(record())) == ["refusal.launch ours=launched expected=GeoTimezoneError ipv6_only_no_proxy"]
    assert judge(refused(cls="RuntimeError")) == ["refusal.launch ours=RuntimeError expected=GeoTimezoneError ipv6_only_no_proxy"]
    no_advice = judge(refused(REFUSAL.replace("Use a proxy, or ", "")))
    assert no_advice == ["refusal.message ours=without it expected=to use a proxy"]
    assert judge(refused(REFUSAL.replace("https://api.ipify.org", "<address>"))) == ["refusal.message ours=names no echo expected=the failed IPv4 echoes by name"]
    assert len(judge(refused("the geo database is missing"))) == 4


def test_with_a_proxy_that_has_only_ipv6_the_launch_is_not_refused():
    cell = m.cell_by_id("proxy-socks5-both-v6")
    assert not cell.refusal and cell.checks[0] == "declaration"
    result = m.judge_cell(cell, refused(), refs_for(cell, standard_record()), fake_ports(), lambda a: None)
    assert [d.signature for d in result.differences] == ["launch ours=failed:GeoTimezoneError retail=ok"], "a refusal behind a proxy is a difference nobody declares"


SOCKS4_REFUSAL = ("could not discover the egress IP through the proxy: nothing accepted a connection at the proxy host:port\n"
                  "tried 2 of 2 endpoint(s) in 0.0s of a 15s budget\n"
                  "  https://<address>/cdn-cgi/trace     0.00s  connect_failed: could not open a connection\n"
                  "  https://<address>/cdn-cgi/trace     0.00s  connect_failed: could not open a connection")


def test_a_launch_behind_socks4_on_an_exit_with_only_ipv6_must_be_refused_with_the_message_of_the_core():
    cell = m.cell_by_id("proxy-socks4-v6")
    assert cell.refusal and cell.checks == ("refusal",) and cell.road == m.road(m.proxies.SOCKS4, m.proxies.V6)
    assert [c.id for c in m.cells_catalogue() if c.refusal] == ["direct-cli6", "proxy-socks4-v6"]
    judge = lambda data: [d.signature for d in m.judge_cell(cell, data, refs_for(cell, standard_record()), fake_ports(), lambda a: None).differences]      # noqa: E731
    assert judge(refused(SOCKS4_REFUSAL)) == []
    assert judge(run(record())) == ["refusal.launch ours=launched expected=GeoTimezoneError"]
    assert judge(refused(SOCKS4_REFUSAL, cls="RuntimeError")) == ["refusal.launch ours=RuntimeError expected=GeoTimezoneError"]
    assert judge(refused(SOCKS4_REFUSAL.replace("through the proxy", "directly (no proxy set)"))) == ["refusal.message ours=without it expected=that the egress IP could not be discovered through the proxy"]
    assert judge(refused(SOCKS4_REFUSAL.replace("tried 2 of 2", "tried 1 of 2"))) == ["refusal.message ours=not every endpoint tried expected=every endpoint asked tried"]
    assert len(judge(refused("the geo database is missing"))) == 2
    other = m.cell_by_id("proxy-socks4-v4")
    assert not other.refusal and other.checks == ("declaration", "doh")


def test_a_reference_that_was_not_made_is_a_broken_control_and_not_a_pass():
    cell = m.cell_by_id("direct-cli46")
    result = m.judge_cell(cell, run(standard_record(), declared(1)), {}, fake_ports(), lambda a: "Europe/Lisbon")
    assert result.reference_problems == ["the retail run cli46/standard was not made"]


def test_a_cell_with_a_reference_of_the_udp_reads_its_columns_against_it():
    cell = m.cell_by_id("proxy-http-v6first")
    ours = standard_record()
    ours["visits"] = [dict(v) for v in ours["visits"]]
    refs = {"cli46/standard": run(standard_record()), "cli46u/standard": run(standard_record())}
    refs["cli46u/standard"].record["visits"] = [v for v in refs["cli46u/standard"].record["visits"]]
    result = m.judge_cell(cell, run(ours, declared(1)), refs, fake_ports(), lambda a: None)
    assert [d.signature for d in result.differences if d.column.startswith("h3.")] == []
    quic = standard_record()
    quic["visits"].append(visit("dual", 6, "h3", n=2))
    refs["cli46u/standard"] = run(quic)
    differences = m.judge_cell(cell, run(ours, declared(1)), refs, fake_ports(), lambda a: None).differences
    assert [d.signature for d in differences if d.column.startswith("h3.")] == ["h3.dual ours=no-h3 retail=h3/6"]
    skipped = m.judge_cell(cell, run(ours, declared(1)), {"cli46/standard": run(standard_record())}, fake_ports(), lambda a: None, skip=(m.UDP,))
    assert skipped.reference_problems == [] and [d for d in skipped.differences if d.column.startswith("h3.")] == []


def h3hint_record(family: Any, protocol: str = "h2", outcome: str = "ok", dest: str = "h3hint") -> Dict[str, Any]:
    """The standard record with the first visit of ``dest`` (the hint site, which has an HTTPS record, unless said otherwise) as given."""
    rec = standard_record()
    rec["visits"] = [visit(dest, family, protocol, outcome=outcome) if v["dest"] == dest else v for v in rec["visits"]]
    return rec


def tcp_h3hint(cell: m.Cell, ours: Dict[str, Any], family: Dict[str, Any], udp: Optional[Dict[str, Any]]) -> m.CellResult:
    refs = {cell.ref_family.id: run(family)}
    if cell.ref_udp is not None:
        refs[cell.ref_udp.id] = run(udp)
    return m.judge_cell(cell, run(ours, declared(0)), refs, fake_ports(), lambda a: None)


def test_the_protocol_of_the_first_visit_of_a_road_with_no_udp_is_read_against_the_reference_of_the_udp():
    """Run 48668050916: retail visits h3hint with h3 at the first visit on cli4 (QUIC reaches the site) and with h2 on cli46u and on every road with no UDP; ours behind an HTTP proxy reads h2."""
    cell = m.cell_by_id("proxy-http-v4")
    assert cell.ref_family.net == "cli4" and cell.ref_udp.net == "cli46u"
    dual = dict(dest="dual")
    result = tcp_h3hint(cell, h3hint_record(4, **dual), h3hint_record(4, "h3", **dual), h3hint_record(6, **dual))
    assert [d.signature for d in result.differences if d.column == "tcp.dual"] == [] and result.reference_problems == []
    assert result.readings_retail["tcp.dual"] == "ok/4/h2", "the outcome and the family are the families', the protocol is the UDP reference's"
    other = tcp_h3hint(cell, h3hint_record(6, **dual), h3hint_record(4, "h3", **dual), h3hint_record(6, **dual))
    assert [d.signature for d in other.differences if d.column == "tcp.dual"] == ["tcp.dual ours=ok/6/h2 retail=ok/4/h2"], "the family is still read against the families' reference"
    h3 = tcp_h3hint(cell, h3hint_record(4, "h3", **dual), h3hint_record(4, "h3", **dual), h3hint_record(6, **dual))
    assert [d.signature for d in h3.differences if d.column == "tcp.dual"] == ["tcp.dual ours=ok/4/h3 retail=ok/4/h2"], "ours reaching HTTP/3 where the road has no UDP is a difference"
    # the destination that has an HTTPS record: the outcome and the family are the families' reference's, the protocol of the first visit is reported and never a difference (a race in Firefox 159: nsHttpChannel.cpp:8343-8348)
    result = tcp_h3hint(cell, h3hint_record(4), h3hint_record(4, "h3"), h3hint_record(6))
    assert [d.signature for d in result.differences if d.column == "tcp.h3hint"] == [] and result.reference_problems == []
    assert result.readings_retail["tcp.h3hint"] == "ok/4" and result.readings_retail["protocol.h3hint"] == "h3" and result.readings_ours["protocol.h3hint"] == "h2"
    other = tcp_h3hint(cell, h3hint_record(6), h3hint_record(4, "h3"), h3hint_record(6))
    assert [d.signature for d in other.differences if d.column == "tcp.h3hint"] == ["tcp.h3hint ours=ok/6 retail=ok/4"], "the family is still read against the families' reference"
    h3 = tcp_h3hint(cell, h3hint_record(4, "h3"), h3hint_record(4, "h3"), h3hint_record(6))
    assert [d.signature for d in h3.differences if d.column == "tcp.h3hint"] == [], "ours reaching HTTP/3 at the first visit is no difference: retail's own first visit is h2 or h3 by a race"


def test_a_road_whose_udp_is_the_families_reference_keeps_reading_the_protocol_against_it():
    cell = m.cell_by_id("proxy-socks5-both-v4")
    assert cell.ref_udp is None and cell.udp_reference == cell.ref_family
    result = tcp_h3hint(cell, h3hint_record(4, dest="dual"), h3hint_record(4, "h3", dest="dual"), None)
    assert [d.signature for d in result.differences if d.column == "tcp.dual"] == ["tcp.dual ours=ok/4/h2 retail=ok/4/h3"]
    result = tcp_h3hint(cell, h3hint_record(4), h3hint_record(4, "h3"), None)
    assert [d.signature for d in result.differences if d.column == "tcp.h3hint"] == [], "the destination that has an HTTPS record does not judge the protocol of its first visit"


def test_a_first_visit_of_the_udp_reference_that_is_not_ok_leaves_the_protocol_not_measured_and_is_never_an_agreement():
    cell = m.cell_by_id("proxy-http-v4")
    result = tcp_h3hint(cell, h3hint_record(4, dest="dual"), h3hint_record(4, "h3", dest="dual"), h3hint_record(None, outcome="error:x", dest="dual"))
    assert [d.signature for d in result.differences if d.column == "tcp.dual"] == []
    assert "the retail reading tcp.dual was not measured" in result.reference_problems
    assert m.with_udp_protocol({"tcp.dual": "ok/4/h3", "tcp.v6only": "error"}, {"tcp.dual": "error", "tcp.v6only": "ok/6/h2"}) == {"tcp.dual": m.UNMEASURED, "tcp.v6only": "error"}
    assert m.with_udp_protocol({"tcp.dual": "ok/4/h3"}, {}) == {"tcp.dual": m.UNMEASURED}


def asked(*types: str, name: str = services.HINT_HOST) -> List[Dict[str, Any]]:
    """The questions of a browser to the lab's DNS (or to the DoH of the core) for ``name``, one for each type."""
    return [{"name": name, "type": kind} for kind in types]


def https_rr_of(result: m.CellResult) -> List[str]:
    return [d.signature for d in result.differences if d.column in ("https_rr.h3hint", "tcp.h3hint")]


def test_the_destinations_with_an_https_record_come_from_the_zone_of_the_lab():
    assert m.HTTPS_DESTINATIONS == ("h3hint",) and services.https_record_hosts() == frozenset({services.HINT_HOST})
    assert services.zone_records()[services.HINT_HOST]["HTTPS"] == services.page_zone_records()[services.HINT_HOST]["HTTPS"], "the zone the DNS server answers from is the table the destinations are read from"
    assert m.slot_of("https_rr.h3hint") == m.RESOLVER and m.slot_of("tcp.h3hint") == m.FAMILY


def test_a_first_visit_at_h3_against_a_retail_first_visit_at_h2_is_no_difference_when_the_https_record_was_asked_on_both_sides():
    """Run 48691380194: the same retail reference (cli46, standard) asked the HTTPS record of h3hint and went h2 at its first visit in part 4 and h3 in parts 3, 5 and 6: Firefox 159 does not wait for the record without TRR
    and without Happy Eyeballs (nsHttpChannel.cpp:8343-8348, nsHttpConnectionMgr.cpp:1759-1764, nsHttpTransaction.cpp:3816 ``if (mActivated)``), so the first visit is a race and the protocol is a reading, never a difference."""
    cell = m.cell_by_id("direct-cli46")
    zone_of = {m.address_seen("cli46", 6): "Europe/Lisbon"}.get
    log = asked("A", "AAAA", "HTTPS")
    retail_record = h3hint_record(6, "h2")
    retail_record["visits"].append(visit("h3hint", 6, "h3", n=2))      # retail reaches HTTP/3 at a later visit, as in the run
    retail = {cell.ref_family.id: run(retail_record, dns_log=log)}
    for ours_protocol in ("h3", "h2"):
        ours_record = h3hint_record(6, ours_protocol)
        ours_record["visits"].append(visit("h3hint", 6, "h3", n=2))
        result = m.judge_cell(cell, run(ours_record, declared(1), dns_log=log), retail, fake_ports(), zone_of)
        assert https_rr_of(result) == [] and result.differences == [] and result.reference_problems == []
        assert (result.readings_ours["protocol.h3hint"], result.readings_retail["protocol.h3hint"]) == (ours_protocol, "h2"), "the protocol is reported on both sides"
        assert (result.readings_ours["https_rr.h3hint"], result.readings_retail["https_rr.h3hint"]) == ("yes", "yes") and result.readings_ours["tcp.h3hint"] == result.readings_retail["tcp.h3hint"] == "ok/6"
    other = m.judge_cell(cell, run(h3hint_record(4, "h3"), declared(1), dns_log=log), retail, fake_ports(), zone_of)
    assert "tcp.h3hint ours=ok/4 retail=ok/6" in https_rr_of(other) and not any(s.startswith("https_rr.") for s in https_rr_of(other)), "the family of the first visit is still judged"


def test_ours_not_asking_the_https_record_where_retail_asks_it_is_the_difference_https_rr():
    """Behind a SOCKS proxy the names go to the DoH of the core (``doh_log``); the lab's DNS is retail's. A browser that asks A and AAAA and no HTTPS is the difference, whatever protocol its first visit has."""
    cell = m.cell_by_id("proxy-socks5-both-v6first")
    base = dict(proxy_log=[{"command": "CONNECT", "port": SITE_PORT, "atyp": 4, "outcome": "ok"}], echo_log=[{"service": "echo", "family": 6, "host": "icanhazip.com"}])
    retail = {cell.ref_family.id: run(h3hint_record(6, "h3"), dns_log=asked("A", "AAAA", "HTTPS"))}
    silent = m.judge_cell(cell, run(h3hint_record(6, "h2"), declared(1), doh_log=asked("A", "AAAA") + asked("A", "AAAA", name="dual.test"), **base), retail, fake_ports(), lambda a: None)
    assert https_rr_of(silent) == ["https_rr.h3hint ours=no retail=yes"], "the protocol (h2 against h3) is no difference, the HTTPS record not asked is"
    assert (silent.readings_ours["https_rr.h3hint"], silent.readings_retail["https_rr.h3hint"]) == ("no", "yes")
    asking = m.judge_cell(cell, run(h3hint_record(6, "h2"), declared(1), doh_log=asked("A", "AAAA", "HTTPS"), **base), retail, fake_ports(), lambda a: None)
    assert https_rr_of(asking) == [] and asking.readings_ours["https_rr.h3hint"] == "yes"
    other = m.judge_cell(cell, run(h3hint_record(6, "h2"), declared(1), dns_log=asked("A", "AAAA", "HTTPS"), doh_log=asked("A", "AAAA"), **base), retail, fake_ports(), lambda a: None)
    assert https_rr_of(other) == ["https_rr.h3hint ours=no retail=yes"], "behind a SOCKS proxy ours is read from the DoH, not from the lab's DNS"
    refused = m.judge_cell(cell, run(h3hint_record(None, outcome="error:x"), declared(1), doh_log=[], **base), retail, fake_ports(), lambda a: None)
    assert "https_rr.h3hint ours=no retail=yes" not in https_rr_of(refused) and refused.readings_ours["https_rr.h3hint"] == "n/a", "a destination that did not load is read by tcp.<dest>: no HTTPS question can be said of it"


def test_a_log_with_no_question_for_a_name_the_first_visit_reached_is_https_rr_not_measured_and_never_an_agreement():
    """``yes``: an HTTPS question for the name; ``no``: the name is in the log with A or AAAA and no HTTPS; not measured: the name is nowhere in the log although the first visit is ok (a log that lost the run)."""
    ok = {"tcp.h3hint": "ok/6/h2"}
    assert m.https_rr_readings(asked("A", "AAAA", "HTTPS"), ["h3hint"], ok) == {"https_rr.h3hint": "yes"}
    assert m.https_rr_readings(asked("A"), ["h3hint"], ok) == m.https_rr_readings(asked("AAAA"), ["h3hint"], ok) == {"https_rr.h3hint": "no"}
    assert m.https_rr_readings([], ["h3hint"], ok) == {"https_rr.h3hint": m.UNMEASURED}
    assert m.https_rr_readings(asked("A", "AAAA", name="dual.test"), ["h3hint"], ok) == {"https_rr.h3hint": m.UNMEASURED}, "another name is not this name"
    assert m.https_rr_readings([], ["h3hint"], {"tcp.h3hint": "error"}) == {"https_rr.h3hint": "no"}, "a first visit that did not load says nothing of the log (tcp.<dest> carries it)"
    cell = m.cell_by_id("direct-cli46")
    zone_of = {m.address_seen("cli46", 6): "Europe/Lisbon"}.get
    full = asked("A", "AAAA", "HTTPS")
    retail_ok = {cell.ref_family.id: run(h3hint_record(6), dns_log=full)}
    lost = m.judge_cell(cell, run(h3hint_record(6), declared(1), dns_log=[]), retail_ok, fake_ports(), zone_of)
    assert [(d.signature, d.unmeasured) for d in lost.differences] == [("https_rr.h3hint ours=unmeasured retail=yes", True)], "ours with no question at all does not agree with retail"
    lost_retail = m.judge_cell(cell, run(h3hint_record(6), declared(1), dns_log=asked("A", "AAAA")), {cell.ref_family.id: run(h3hint_record(6), dns_log=[])}, fake_ports(), zone_of)
    assert lost_retail.differences == [] and "the retail reading https_rr.h3hint was not measured" in lost_retail.reference_problems, "a retail log that lost the run is a broken control"
    both = m.judge_cell(cell, run(h3hint_record(6), declared(1), dns_log=[]), {cell.ref_family.id: run(h3hint_record(6), dns_log=[])}, fake_ports(), zone_of)
    assert [d.unmeasured for d in both.differences] == [True], "two lost logs are not an agreement either"
    socks = m.cell_by_id("proxy-socks5-both-v6first")
    base = dict(proxy_log=[{"command": "CONNECT", "port": SITE_PORT, "atyp": 4, "outcome": "ok"}], echo_log=[{"service": "echo", "family": 6, "host": "icanhazip.com"}])
    behind = m.judge_cell(socks, run(h3hint_record(6), declared(1), dns_log=full, doh_log=[], **base), retail_ok, fake_ports(), lambda a: None)
    assert [d.signature for d in behind.differences if d.column.startswith("https_rr.")] == ["https_rr.h3hint ours=unmeasured retail=yes"], "behind a SOCKS proxy ours is read from the DoH, whatever the lab's DNS holds"
    failed = m.judge_cell(cell, run(h3hint_record(None, outcome="error:x"), declared(1), dns_log=[]), retail_ok, fake_ports(), zone_of)
    assert [d.column for d in failed.differences if d.column.startswith("https_rr.")] == [], "a destination that did not load is n/a, not not measured"


def test_the_https_record_is_judged_behind_an_http_or_an_https_proxy_as_everywhere_else():
    """The engine 75 asks the HTTPS record inside the tunnel of a CONNECT as retail does without a proxy (the engines before it do not: ``nsHttpChannel.cpp:8334-8344``, ``httpsRRAllowed`` needs ``!UsingConnect()``), so the
    column is compared with retail's in the cells of an HTTP or an HTTPS proxy, whatever the engine. Ours asks it by the DoH of the core there (Juggler's ALWAYS_TUNNEL_VIA_PROXY, ``network/doh/FEATURE.md`` of the series),
    retail by the lab's DNS."""
    for cell_id in ("proxy-http-v4", "proxy-https-v6first"):
        cell = m.cell_by_id(cell_id)
        family = 4 if "v4" in cell_id else 6
        retail = {ref.id: run(h3hint_record(family, "h3"), dns_log=asked("A", "AAAA", "HTTPS")) for ref in cell.references}
        silent = m.judge_cell(cell, run(h3hint_record(family), declared(1), doh_log=asked("A", "AAAA")), retail, fake_ports(), lambda a: None)
        assert [d.signature for d in silent.differences if d.column.startswith("https_rr.")] == ["https_rr.h3hint ours=no retail=yes"], cell_id
        assert silent.readings_retail["https_rr.h3hint"] == "yes" and silent.readings_ours["https_rr.h3hint"] == "no", "both sides are read: %s" % cell_id
        asks = m.judge_cell(cell, run(h3hint_record(family), declared(1), doh_log=asked("A", "AAAA", "HTTPS")), retail, fake_ports(), lambda a: None)
        assert [d for d in asks.differences if d.column.startswith("https_rr.")] == [], cell_id
        assert asks.readings_ours["https_rr.h3hint"] == "yes"
    assert not hasattr(m, "unjudged_slots") and not hasattr(m, "NAME_AT_PROXY_WHY"), "no cell is left out of the HTTPS question"


def test_ours_is_read_from_the_doh_of_the_core_behind_every_kind_of_proxy_and_from_the_lab_dns_everywhere_else():
    """Behind an http or an https proxy Juggler sets ALWAYS_TUNNEL_VIA_PROXY on the proxy of the session: the browser resolves every name itself by the DoH of the core through the proxy and the CONNECT names the address
    (``network/doh/FEATURE.md`` of the series), so the lab's DNS never sees the names of ours there, as behind a SOCKS proxy; ours direct and every retail run are read from the lab's DNS."""
    doh, dns = asked("A", "AAAA", "HTTPS"), asked("A")
    through = m.RunData(h3hint_record(4), None, dns_log=dns, doh_log=doh)
    assert sorted(m.proxies.KINDS) == ["http", "https", "socks4", "socks5"], "the four kinds of proxy road are the four this test covers"
    for cell_id in ("proxy-http-v4first", "proxy-https-v4first", "proxy-socks5-both-v4first", "proxy-socks4-v4first"):
        cell = m.cell_by_id(cell_id)
        assert m.resolver_log(cell, through, True) is doh, cell_id
        assert m.resolver_log(cell, through, False) is dns, "retail is read from the lab's DNS whatever the road of the cell: %s" % cell_id
    direct = m.cell_by_id("direct-cli46")
    assert m.resolver_log(direct, through, True) is dns and m.resolver_log(direct, through, False) is dns


def test_behind_an_http_or_an_https_proxy_ours_https_rr_is_read_from_the_doh_of_the_core_whatever_the_lab_dns_holds():
    """Questions of ours in the DoH of the core: measured (``yes``, ``no`` without the HTTPS one) and compared with retail's, which are in the lab's DNS. Questions only in the lab's DNS and none in the DoH: not measured, red."""
    for cell_id in ("proxy-http-v4first", "proxy-https-v6first"):
        cell = m.cell_by_id(cell_id)
        family = 4 if "v4" in cell_id else 6
        retail = {ref.id: run(h3hint_record(family, "h3"), dns_log=asked("A", "AAAA", "HTTPS")) for ref in cell.references}
        columns = lambda result: [(d.signature, d.unmeasured) for d in result.differences if d.column.startswith("https_rr.")]      # noqa: E731
        asks = m.judge_cell(cell, run(h3hint_record(family), declared(1), dns_log=[], doh_log=asked("A", "AAAA", "HTTPS")), retail, fake_ports(), lambda a: None)
        assert columns(asks) == [] and asks.readings_ours["https_rr.h3hint"] == "yes", "a question in the DoH of the core is measured, whatever the lab's DNS holds: %s" % cell_id
        silent = m.judge_cell(cell, run(h3hint_record(family), declared(1), dns_log=asked("A", "AAAA", "HTTPS"), doh_log=asked("A", "AAAA")), retail, fake_ports(), lambda a: None)
        assert columns(silent) == [("https_rr.h3hint ours=no retail=yes", False)], "no HTTPS question in the DoH is a no, whatever the lab's DNS holds: %s" % cell_id
        lab_only = m.judge_cell(cell, run(h3hint_record(family), declared(1), dns_log=asked("A", "AAAA", "HTTPS"), doh_log=[]), retail, fake_ports(), lambda a: None)
        assert columns(lab_only) == [("https_rr.h3hint ours=unmeasured retail=yes", True)], "questions only in the lab's DNS are not ours: the cell is not measured and stays red: %s" % cell_id
        assert lab_only.readings_ours["https_rr.h3hint"] == m.UNMEASURED, cell_id


def test_behind_an_http_proxy_ours_https_rr_pre_is_read_from_the_doh_of_the_core_whatever_the_lab_dns_holds():
    """The same for the question of ``pre.test`` of the preconnect cell: ours in the DoH of the core is measured, ours only in the lab's DNS is not measured (``https_rr.pre``)."""
    cell_id = "preconnect-http-proxy-plain"
    cell = m.cell_by_id(cell_id)
    asks, silent = real_questions(PLAIN_PORT), real_questions(PLAIN_PORT, asked_for=())
    ours = ours_preconnect(cell_id, questions=asks)
    assert ours.doh_log == asks and ours.dns_log == [], "the fixture puts the questions of ours in the DoH of the core"
    assert judged(cell_id, ours, retail_preconnect(True, questions=asks)) == []
    assert judged(cell_id, ours_preconnect(cell_id, questions=silent), retail_preconnect(True, questions=asks)) == ["https_rr.pre ours=no retail=yes"]
    lab_only = m.RunData(record(), site_log=ours.site_log, proxy_log=ours.proxy_log, dns_log=asks, doh_log=[])
    result = m.judge_cell(cell, lab_only, {cell.ref_family.id: retail_preconnect(True, questions=asks)}, fake_ports(), lambda a: None)
    assert [(d.signature, d.unmeasured) for d in result.differences if d.column == m.PRE_HTTPS_COLUMN] == [("https_rr.pre ours=unmeasured expected=yes", True)], "the lab's DNS holds the question but it is not ours: not measured, red"
    assert m.pre_https_question(cell, lab_only, True, PLAIN_PORT) == m.UNMEASURED and m.pre_https_question(cell, lab_only, False, PLAIN_PORT) == "yes", "retail is read from the lab's DNS"


def test_a_destination_with_no_https_record_keeps_the_protocol_of_its_first_visit_in_the_comparison():
    cell = m.cell_by_id("direct-cli46")
    retail_record = h3hint_record(6, "h2", dest="dual")
    retail_record["visits"].append(visit("dual", 6, "h3", n=2))
    retail = {cell.ref_family.id: run(retail_record)}
    result = m.judge_cell(cell, run(h3hint_record(6, "h3", dest="dual"), declared(1)), retail, fake_ports(), {m.address_seen("cli46", 6): "Europe/Lisbon"}.get)
    assert [d.signature for d in result.differences if d.column.startswith("tcp.")] == ["tcp.dual ours=ok/6/h3 retail=ok/6/h2"] and "https_rr.dual" not in result.readings_ours


def test_a_destination_no_side_reached_reads_n_a_for_http3_on_both_sides():
    """proxy-http-v6: lit4 and v4only are unreachable behind an exit with only IPv6, for ours and for the retail of the families (cli6); the reference of the UDP is a network that reaches them over TCP and
    has no HTTP/3 (cli46u), and its ``no-h3`` was compared with the ``n/a`` of ours."""
    cell = m.cell_by_id("proxy-http-v6")
    assert cell.ref_family.net == "cli6" and cell.udp_reference.net == "cli46u"
    unreached = {"lit4": "error", "v4only": "error"}
    ours = standard_record(**unreached)
    refs = {"cli6/standard": run(standard_record(**unreached)), "cli46u/standard": run(standard_record())}
    differences = m.judge_cell(cell, run(ours, declared(1)), refs, fake_ports(), lambda a: None).differences
    assert [d.signature for d in differences if d.column in ("tcp.lit4", "h3.lit4", "tcp.v4only", "h3.v4only")] == []
    # a destination the families reference reached keeps its UDP reading: ours that did not reach it differs in both columns
    reached = {"cli6/standard": run(standard_record()), "cli46u/standard": run(standard_record())}
    differences = m.judge_cell(cell, run(ours, declared(1)), reached, fake_ports(), lambda a: None).differences
    assert sorted(d.signature for d in differences if d.column.endswith(".lit4")) == ["h3.lit4 ours=n/a retail=no-h3", "tcp.lit4 ours=error retail=ok/4/h2"]


def test_the_h3_of_the_udp_reference_is_n_a_only_where_the_families_reference_did_not_reach_the_destination():
    udp = {"h3.lit4": "no-h3", "h3.dual": "h3/6", "h3.sync.dual": "same", "tcp.lit4": "ok/4/h2"}
    family = {"tcp.lit4": "error", "tcp.dual": "ok/6/h2"}
    assert m.h3_where_reached(udp, family) == {"h3.lit4": "n/a", "h3.dual": "h3/6", "h3.sync.dual": "same", "tcp.lit4": "ok/4/h2"}
    assert udp["h3.lit4"] == "no-h3", "the readings of the run are not changed"


def test_the_context_b_stays_on_ipv4_while_retail_reads_ipv6():
    cell = m.cell_by_id("context-b")
    ours = record([visit("dual", 4, context="dual")])
    result = m.judge_cell(cell, run(ours, declared(0)), {"cli46/dual-only": run(record([visit("dual", 6)]))}, fake_ports(), lambda a: None)
    assert [d.signature for d in result.differences] == ["ctx:dual/tcp.dual ours=ok/4/h2 retail=ok/6/h2"]
    fixed = m.judge_cell(cell, run(record([visit("dual", 6, context="dual")]), declared(0)), {"cli46/dual-only": run(record([visit("dual", 6)]))}, fake_ports(), lambda a: None)
    assert fixed.differences == []


def test_the_context_a_loads_the_site_over_ipv4_with_the_order_of_the_families_of_a_direct_ipv4_user_and_no_leak():
    """The reference of ``context-a`` is ``cli4/dual-only`` run directly (a user at an exit with only IPv4); in the plan of the lab ``cli4`` has no IPv6 leg (``CLIENTS``), so the retail run of the
    reference tried one family: 4. Ours through the SOCKS5 proxy of the context: ATYP 1 only is the same sequence; ATYP 4 refused and then ATYP 1 is an IPv6 attempt that left the host (``ours=6,4 retail=4``)."""
    cell = m.cell_by_id("context-a")
    assert cell.ref_family == m.Reference("cli4", "dual-only") and cell.ref_family.road is None and lab.client("cli4").families == (4,)
    ours = record([visit("dual", 4, context="socks5v4"), visit("dual", 4, context="httpv4")])
    connect = lambda atyp, outcome: {"command": "CONNECT", "port": SITE_PORT, "atyp": atyp, "outcome": outcome}      # noqa: E731
    granted_only, refused_then_granted = [connect(1, "ok")], [connect(4, "family_not_allowed"), connect(1, "ok")]
    retail_site = [{"service": "site", "event": "accept", "port": SITE_PORT, "family": 4, "client": "cli4"}]
    refs = {"cli4/dual-only": run(record([visit("dual", 4)]), site_log=retail_site)}
    quiet = [{"service": "site", "client": "unknown"}]
    assert m.judge_cell(cell, run(ours, declared(1), proxy_log=granted_only, site_log=quiet), refs, fake_ports(), lambda a: None).differences == []
    v6_first = m.judge_cell(cell, run(ours, declared(1), proxy_log=refused_then_granted, site_log=quiet), refs, fake_ports(), lambda a: None).differences
    assert [d.signature for d in v6_first] == ["order.atyp ours=6,4 retail=4"]
    reversed_log = m.judge_cell(cell, run(ours, declared(1), proxy_log=list(reversed(refused_then_granted))), refs, fake_ports(), lambda a: None).differences
    assert [d.column for d in reversed_log] == ["order.atyp"]
    no_reference_accept = {"cli4/dual-only": run(record([visit("dual", 4)]))}
    unmeasured = m.judge_cell(cell, run(ours, declared(1), proxy_log=granted_only, site_log=quiet), no_reference_accept, fake_ports(), lambda a: None).differences
    assert [(d.column, d.unmeasured) for d in unmeasured] == [("order.atyp", True)]
    leaked = m.judge_cell(cell, run(ours, declared(1), proxy_log=granted_only, site_log=[{"service": "site", "client": "cli46", "family": 6}]), refs, fake_ports(), lambda a: None).differences
    assert [d.signature for d in leaked] == ["leak.site ours=1 expected=0"]
    v6 = m.judge_cell(cell, run(record([visit("dual", 6, context="socks5v4"), visit("dual", 4, context="httpv4")]), declared(1), proxy_log=granted_only), refs, fake_ports(), lambda a: None).differences
    assert [d.signature for d in v6] == ["ctx:socks5v4/tcp.dual ours=ok/6/h2 retail=ok/4/h2"]


def test_the_context_c_reads_the_session_of_the_context_from_the_record_of_its_executor():
    cell = m.cell_by_id("context-c")
    assert cell.executor == m.EXECUTOR_CONTEXT and cell.references == ()
    zone_of = {m.proxy_exit_address(6): "Asia/Seoul"}.get
    bad = m.judge_cell(cell, run(record(), extra={"timezone": "America/Sao_Paulo", "family": 6}, trap_log=[]), {}, fake_ports(), zone_of)
    assert [d.signature for d in bad.differences] == ["zone.context ours=America/Sao_Paulo expected=Asia/Seoul"]
    assert m.judge_cell(cell, run(record(), extra={"timezone": "Asia/Seoul", "family": 6}, trap_log=[]), {}, fake_ports(), zone_of).differences == []


def test_a_socks5_cell_judges_the_atyp_and_the_doh_beside_its_columns():
    cell = m.cell_by_id("proxy-socks5-both-v6first")
    assert cell.checks == ("declaration", "atyp", "doh")
    rec = standard_record()
    connect = [{"command": "CONNECT", "port": SITE_PORT, "atyp": 4, "outcome": "ok"}]
    echo = [{"service": "echo", "family": 6, "host": "icanhazip.com"}]
    doh = [{"service": "doh", "type": "A", "name": "dual.test"}, {"service": "doh", "type": "AAAA", "name": "dual.test"}] + lab_rows(rec)
    refs = {"cli46/standard": run(copy.deepcopy(rec))}
    assert m.judge_cell(cell, run(rec, declared(1), proxy_log=connect, echo_log=echo, doh_log=doh), refs, fake_ports(), lambda a: None).differences == []
    today = m.judge_cell(cell, run(rec, declared(0), proxy_log=connect, echo_log=echo, doh_log=doh[:1] + lab_rows(rec, ("A",))), refs, fake_ports(), lambda a: None).differences
    assert sorted(d.column for d in today) == ["declaration.v6", "doh.types"], "A only at the DoH is a difference whatever the declaration: retail asks A and AAAA"
    both = m.judge_cell(cell, run(rec, declared(0), proxy_log=connect, echo_log=echo, doh_log=doh), refs, fake_ports(), lambda a: None).differences
    assert [d.column for d in both] == ["declaration.v6"], "A and AAAA at the DoH with v6=0: only the declaration differs"


def test_the_name_of_the_doh_never_reaches_the_resolver_of_the_machine_of_an_exit_with_only_ipv6():
    """With no IPv4 at the exit the session's DoH is reached by its NAME, which the browser sends to the exit (SOCKS5 DOMAINNAME, the CONNECT of an HTTP or an HTTPS proxy): the resolver of the machine of the
    browser, the trap of the lab that records every question, is never asked it. The check reads the trap of the run, in the cells of the proxies whose exit has only IPv6 and in the context cell of such an exit."""
    carrying = sorted(c.id for c in m.cells_catalogue() if "doh-home" in c.checks)
    assert carrying == ["context-c", "proxy-http-v6", "proxy-https-v6", "proxy-socks5-both-v6", "proxy-socks5-none-v6", "proxy-socks5-v4-v6"], "the cells that read the trap for the name of the DoH: %s" % carrying
    assert not [c for c in carrying if m.perimeter(m.cell_by_id(c), "windows").runs], "the trap is the resolver of the Linux lab: a cell that has the check does not run where there is none"
    for cell_id in carrying:
        cell = m.cell_by_id(cell_id)
        assert cell.net == "clipx" and (cell_id == "context-c" or cell.road.policy == proxies.V6), "the check is of the exits with no IPv4 only: %s" % cell_id
    host = DOH_HOST
    asked = [{"name": host, "type": "A", "family": 4}, {"name": host, "type": "AAAA", "family": 4}]
    others = [{"name": "dual.test", "type": "A"}, {"name": "example.org", "type": "A", lab.TRAP_CONNECTIVITY_FIELD: True}]
    assert m.check_doh_home([]) is None and m.check_doh_home(others) is None, "no question, or questions for other names, is no leak of the name of the DoH"
    assert m.check_doh_home(asked + others).signature == "doh.home ours=2 expected=0", "each question for the name counts, whatever its type"
    assert m.check_doh_home([{"name": host, "type": "A", lab.TRAP_CONNECTIVITY_FIELD: True}]) is None, "an answer to the connectivity service is not a leak (the field marks the names the trap answers)"
    unmeasured = m.check_doh_home(None)
    assert unmeasured.unmeasured and unmeasured.signature == "doh.home ours=%s expected=0" % m.UNMEASURED, "a resolver that was not read is not an agreement"
    cell = m.cell_by_id("proxy-http-v6")
    refs = refs_for(cell, standard_record())

    def read(trap: Optional[List[Dict[str, Any]]]) -> List[str]:
        return [d.signature for d in m.judge_cell(cell, run(record(), declared(1), trap_log=trap), refs, fake_ports(), lambda a: None).differences if d.column == "doh.home"]

    assert read([]) == [] and read(others) == []
    assert read(asked) == ["doh.home ours=2 expected=0"], "the cell is red when the name of the DoH reached the resolver of the machine"
    assert read(None) == ["doh.home ours=%s expected=0" % m.UNMEASURED]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the controls

def control_record(lit6: str, dual: str, launch_ok: bool = True, rtc: Any = None, quic: bool = True) -> m.RunData:
    visits = [visit("dual", **({"outcome": "error:x"} if dual == "error" else {"family": int(dual)})), visit("lit6", **({"outcome": "error:x"} if lit6 == "error" else {"family": int(lit6)})),
              visit("lit4", 4)]
    if quic:      # the server serves Alt-Svc: a destination that was reached is reached again over HTTP/3
        visits += [visit(v["dest"], v["family"], "h3", n=2) for v in list(visits) if v["outcome"] == "ok"]
    data = run(record(visits, rtc if rtc is not None else webrtc(), launch_ok=launch_ok))
    data.record["tls"] = cells.TLS_RETAIL_CA
    return data


def reference_set(**runs: m.RunData) -> Dict[str, m.RunData]:
    return {m.Reference(label, "standard").id: data for label, data in runs.items()}


def test_retail_that_reaches_ipv6_where_it_should_and_not_where_it_should_not_is_a_sound_control():
    runs = reference_set(cli46=control_record("6", "6"), cli6=control_record("6", "6"), cli4=control_record("error", "4"))
    assert m.control_problems(runs, [m.Reference(label, "standard") for label in ("cli46", "cli6", "cli4")]) == []


@pytest.mark.parametrize("label, lit6, dual, text", [
    ("cli46", "error", "6", "does not reach the IPv6 literal over IPv6 on cli46"),
    ("cli6", "error", "error", "does not reach the IPv6 literal over IPv6 on cli6"),
    ("cli46", "6", "4", "does not prefer IPv6 for the dual name on cli46"),
    ("cli4", "6", "4", "reaches the IPv6 literal from the IPv4-only network cli4"),
])
def test_a_broken_control_is_named(label, lit6, dual, text):
    problems = m.control_problems(reference_set(**{label: control_record(lit6, dual)}), [m.Reference(label, "standard")])
    assert any(text in p for p in problems), problems


def test_a_retail_run_that_did_not_launch_was_not_made_or_did_not_read_something_is_a_broken_control():
    ref = m.Reference("cli46", "standard")
    assert any("did not launch" in p for p in m.control_problems(reference_set(cli46=control_record("6", "6", launch_ok=False)), [ref]))
    assert any("was not made" in p for p in m.control_problems({}, [ref]))
    untrusted = control_record("6", "6")
    untrusted.record["tls"] = cells.TLS_RETAIL
    assert any("did not import the lab's authority" in p for p in m.control_problems(reference_set(cli46=untrusted), [ref])), "a retail run that does not trust the lab reads every https visit as an error"
    assert any("webrtc.host was not measured" in p for p in m.control_problems(reference_set(cli46=control_record("6", "6", rtc=webrtc(gathering="gathering"))), [ref]))
    diagnosis = m.DIAGNOSTICS[0]
    assert m.control_problems({diagnosis.id: control_record("error", "error")}, [diagnosis]) == [], "the diagnosis is reported, never judged"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the file of known differences
# stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared

def entry(cell: str = "proxy-http-v4first", signature: str = "tcp.dual ours=ok/4/h2 retail=ok/6/h2", **changes: str) -> Dict[str, str]:
    return {**{"cell": cell, "signature": signature, "why": "a reason", "closes": "74: a line"}, **changes}


def file_of(*entries: Dict[str, str]) -> Dict[str, Any]:
    return {"differences": list(entries)}


def test_the_file_of_known_differences_of_the_branch_is_sound():
    raw = m.read_known()
    assert m.known_problems(raw, m.judged_ids(), None, "absent") == []
    assert m.known_problems(raw, m.judged_ids(), raw, "present") == [], "a file equal to main's is a shortening of it"
    assert {e["cell"] for e in raw["differences"]} <= set(m.judged_ids()) and len(raw["differences"]) >= 12
    for e in raw["differences"]:
        assert re.fullmatch(r"(\d+): \S.*", e["closes"]) and int(e["closes"].split(":", 1)[0]) >= m.FIRST_UNTIL_ENGINE and e["why"].strip(), e


def test_every_difference_the_file_declares_is_one_the_comparison_can_write():
    """The signature of each entry starts with a column the cell has (or a check it makes), so the entry can be seen."""
    for e in m.read_known()["differences"]:
        diagnosis = e["cell"] in [d.id for d in m.PROXY_DIAGNOSES]
        cell = None if diagnosis else m.cell_by_id(e["cell"])
        column = e["signature"].split(" ", 1)[0]
        base = column.split("/")[-1]
        names = {"tcp", "h3", "webrtc"}
        assert base.split(".")[0] in names | {"declaration", "atyp", "doh", "zone", "order", "leak", "connect", "h2", "preconnect", "https_rr", "model"}, e
        if base.startswith("https_rr."):
            dest = base.split(".", 1)[1]
            read = "preconnect" in cell.checks if base == m.PRE_HTTPS_COLUMN else dest in m.HTTPS_DESTINATIONS and dest in m.reads_of(cell.workload)
            assert read, "a cell that does not read the destination cannot see it: %s" % e
        if base.startswith("declaration"):
            assert "declaration" in cell.checks, e
        if base == "webrtc.ports":
            assert "host-ports" in cell.checks, e
        if base.startswith("zone.context"):
            assert "context-zone" in cell.checks, e
        if base.startswith("preconnect."):
            assert "preconnect" in cell.checks, e
        if base.startswith("connect."):
            assert "connect-target" in cell.checks, e
        if base.startswith("model."):
            assert "model" in cell.checks, e
        if base.startswith("h2."):
            assert diagnosis, e


@pytest.mark.parametrize("raw, text", [
    ([], "must be"), ({"differences": {}}, "must be"), ({"differences": [], "extra": 1}, "must be"),
    (file_of({"cell": "proxy-http-v4first"}), "exactly the keys"),
    (file_of(entry(why="")), "why is empty"), (file_of(entry(closes=" ")), "closes is empty"),
    (file_of(entry(cell="no-such-cell")), "not in the catalogue"),
    (file_of(entry(signature="tcp.dual ours=unmeasured retail=ok/6/h2")), "not measured"),
    (file_of(entry(), entry()), "declared twice"),
])
def test_a_file_that_is_not_sound_says_where_and_what(raw, text):
    assert any(text in p for p in m.known_problems(raw, IDS, None, "absent")), m.known_problems(raw, IDS, None, "absent")


def test_the_file_may_only_shorten_against_main_and_the_pull_request_that_introduces_it_is_free():
    mine = file_of(entry(), entry(cell="proxy-https-v4first"))
    assert m.known_problems(mine, IDS, None, "absent") == []
    assert m.known_problems(mine, IDS, mine, "present") == []
    assert m.known_problems(file_of(entry()), IDS, mine, "present") == []
    grown = m.known_problems(mine, IDS, file_of(entry()), "present")
    assert len(grown) == 1 and "may only shorten" in grown[0] and "proxy-https-v4first" in grown[0]
    assert "cannot be read" in m.known_problems(mine, IDS, None, "unknown")[0]


def test_the_file_of_main_is_read_from_git_or_from_the_copy_a_job_without_history_names(tmp_path):
    def fake(returns: Dict[str, Any]):
        def runner(argv, **_kw):
            key = "show" if "show" in argv else "verify"
            code, text = returns[key]
            return subprocess.CompletedProcess(argv, code, text, "")
        return runner

    body = json.dumps(file_of(entry()))
    assert m.main_known(fake({"verify": (0, ""), "show": (0, body)}), environ={}) == ("present", file_of(entry()))
    assert m.main_known(fake({"verify": (0, ""), "show": (128, "")}), environ={}) == ("absent", None)
    assert m.main_known(fake({"verify": (1, ""), "show": (128, "")}), environ={}) == ("unknown", None)
    copy_of_main = tmp_path / "main.json"
    copy_of_main.write_text(body, encoding="utf-8")
    assert m.main_known(environ={m.MAIN_FILE_VARIABLE: str(copy_of_main)}) == ("present", file_of(entry()))
    assert m.main_known(environ={m.MAIN_FILE_VARIABLE: "absent"}) == ("absent", None)


HTTPS_RR = "https_rr.dual ours=no retail=yes"
UNJUDGED = {"proxy-http-v4first": ("resolver",), "proxy-http-v6first": ("resolver",), "proxy-socks5-both-v4first": ()}


def test_a_new_entry_on_a_column_main_judged_on_that_cell_is_red_and_one_on_a_column_main_did_not_judge_there_is_free():
    """The rule: main's file may only shorten, unless main did not judge the column of the entry on that cell (the slot of the column is in what main does not judge there)."""
    main = file_of(entry())
    free = entry(signature=HTTPS_RR)
    assert m.known_problems(file_of(entry(), free), IDS, main, "present", UNJUDGED) == []
    assert any("may only shorten" in p for p in m.known_problems(file_of(entry(), free), IDS, main, "present", None)), "no table, nothing is admitted"
    judged_there = entry(cell="proxy-socks5-both-v4first", signature=HTTPS_RR)      # main judged https_rr there: the slot is not in its tuple
    problems = m.known_problems(file_of(entry(), judged_there), IDS, main, "present", UNJUDGED)
    assert len(problems) == 1 and "proxy-socks5-both-v4first" in problems[0] and "may only shorten" in problems[0]
    other_column = entry(signature="tcp.dual ours=ok/6/h2 retail=ok/4/h2")      # the slot of tcp.* is the families', which main judged on the cell of the table
    problems = m.known_problems(file_of(entry(), other_column), IDS, main, "present", UNJUDGED)
    assert len(problems) == 1 and "tcp.dual" in problems[0]
    assert m.known_problems(file_of(entry(), entry(signature="https_rr.pre ours=no retail=yes", os="windows")), IDS, main, "present", UNJUDGED) == [], "the os of an entry does not decide it"


def test_a_new_entry_on_a_cell_main_has_no_catalogue_entry_for_is_free_and_a_prefix_of_the_column_does_not_hide_its_slot():
    main = file_of(entry())
    on_new_cell = entry(cell="e2-https-connect-allowed", signature="tcp.dual ours=ok/6/h2 retail=ok/4/h2")
    assert "e2-https-connect-allowed" not in UNJUDGED
    assert m.known_problems(file_of(entry(), on_new_cell), IDS, main, "present", UNJUDGED) == []
    prefixed = entry(signature="ctx/" + HTTPS_RR)      # the slot is read from the column after the last slash, as ``judge`` reads it
    assert m.known_problems(file_of(entry(), prefixed), IDS, main, "present", UNJUDGED) == []
    assert m.known_problems(file_of(entry(), on_new_cell), IDS, None, "absent", UNJUDGED) == []


def test_the_slots_main_does_not_judge_are_read_from_the_copy_a_job_without_history_names(tmp_path):
    copy = tmp_path / "unjudged.json"
    copy.write_text(json.dumps({"proxy-http-v4": ["resolver"], "proxy-socks5-both-v4first": []}), encoding="utf-8")
    assert m.main_unjudged_slots(environ={m.MAIN_UNJUDGED_VARIABLE: str(copy)}) == ("present", {"proxy-http-v4": ("resolver",), "proxy-socks5-both-v4first": ()})
    assert m.main_unjudged_slots(environ={m.MAIN_UNJUDGED_VARIABLE: "absent"}) == ("absent", {})


def _toy_main(root: Path, matrix_source: Optional[str]) -> None:
    """A repository whose ``origin/main`` has (when ``matrix_source``) a ``tests/_dualstack_matrix.py`` of that text."""
    def git(*argv: str) -> None:
        subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *argv], check=True, capture_output=True)
    git("init", "-q")
    (root / "scripts").mkdir()
    (root / "scripts" / "keep.txt").write_text("x", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "other.py").write_text("", encoding="utf-8")
    if matrix_source is not None:
        (root / "tests" / "_dualstack_matrix.py").write_text(matrix_source, encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "main")
    git("update-ref", "refs/remotes/origin/main", "HEAD")


TOY_MATRIX = """
class _Cell:
    def __init__(self, id): self.id = id
def cells_catalogue(): return [_Cell("a"), _Cell("b")]
def unjudged_slots(cell): return ("resolver",) if cell.id == "a" else ()
def judged_ids(): return ["a", "b", "diagnosis"]
"""
TOY_OLD_MATRIX = """
class _Cell:
    def __init__(self, id): self.id = id
def cells_catalogue(): return [_Cell("a")]
"""


@pytest.mark.parametrize("source, expected", [
    (TOY_MATRIX, ("present", {"a": ("resolver",), "b": (), "diagnosis": ()})),      # computed by the code of main, a diagnosis judges everything
    (TOY_OLD_MATRIX, ("present", {"a": ()})),      # a main that has no such function judges everything
    (None, ("absent", {})),      # a main with no matrix: every cell is new
])
def test_the_slots_main_does_not_judge_are_computed_from_the_code_of_origin_main_never_from_a_list(tmp_path, monkeypatch, source, expected):
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    _toy_main(tmp_path, source)
    assert m.main_unjudged_slots(root=tmp_path, environ={}) == expected


def test_the_slots_main_does_not_judge_are_unknown_where_origin_main_is_not_in_the_checkout(tmp_path, monkeypatch):
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True, capture_output=True)
    assert m.main_unjudged_slots(root=tmp_path, environ={}) == ("unknown", None)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the entries with a reference (a difference of the retail of the lab)

LAB_REFERENCE = "windows-below-22000"


def of_the_lab(**changes: str) -> Dict[str, str]:
    """An entry of Windows that is a difference of the lab's retail (Windows Server 2022, build 20348): it carries ``reference``."""
    return entry(os="windows", reference=LAB_REFERENCE, **changes)


def test_a_new_entry_with_the_reference_of_the_lab_is_admitted_against_a_main_that_lacks_it_and_the_same_entry_without_it_is_red():
    main = file_of(entry(cell="proxy-https-v4first"))
    assert m.known_problems(file_of(entry(cell="proxy-https-v4first"), of_the_lab()), IDS, main, "present") == []
    bare = entry(os="windows")
    problems = m.known_problems(file_of(entry(cell="proxy-https-v4first"), bare), IDS, main, "present")
    assert len(problems) == 1 and "may only shorten" in problems[0] and "os windows" in problems[0], problems


def test_the_reference_is_not_part_of_the_identity_of_an_entry():
    main = file_of(entry(os="windows"))
    assert m.known_problems(file_of(of_the_lab()), IDS, main, "present") == [], "the same (cell, signature, os) with the key is main's entry"
    assert m.known_problems(file_of(of_the_lab(), of_the_lab()), IDS, None, "absent") != [], "and it is declared twice"


@pytest.mark.parametrize("changes", [{"os": "linux"}, {"os": None}, {"reference": "windows-below-20000"}])
def test_the_reference_is_only_the_one_value_and_only_on_an_entry_of_windows_and_says_where_what_and_how(changes):
    wrong = {**of_the_lab(), **changes}
    wrong = {k: v for k, v in wrong.items() if v is not None}
    problems = m.known_problems(file_of(wrong), IDS, None, "absent")
    assert len(problems) == 1, problems
    for word in (m.KNOWN_RELATIVE, "entry 0", "reference must be one of", LAB_REFERENCE, "os windows", "or take the key out"):
        assert word in problems[0], (word, problems)
    assert m.known_problems(file_of(wrong), IDS, file_of(), "present") != [], "and a wrong reference admits nothing against main"


def test_an_entry_with_the_reference_is_red_on_a_host_of_build_22000_or_more_seen_or_not_and_declared_below_it():
    known = [of_the_lab()]
    cell = "proxy-http-v4first"
    seen = [result(cell, SIG)]
    below = m.judge(seen, known, {}, [cell], engine=75, system="windows", host_build=20348)
    assert below.red == [] and below.rows[0]["status"] == "declared", below
    for build in (22000, 26100):
        above = m.judge(seen, known, {}, [cell], engine=75, system="windows", host_build=build)
        assert len(above.red) == 1 and cell in above.red[0] and SIG in above.red[0] and str(build) in above.red[0] and "22000" in above.red[0] and "Where:" in above.red[0] and "How: delete the entry" in above.red[0], above.red
        assert above.rows[0]["status"] == "declared", "the difference is declared; the entry is what is red"
    gone = m.judge([result(cell)], known, {}, [cell], engine=75, system="windows", host_build=26100).red
    assert len(gone) == 2 and any("22000" in r for r in gone) and any("no longer seen" in r for r in gone), gone
    below_gone = m.judge([result(cell)], known, {}, [cell], engine=75, system="windows", host_build=20348).red
    assert len(below_gone) == 1 and "no longer seen" in below_gone[0], "below 22000 the entry is the ordinary one"
    assert m.judge(seen, known, {}, [cell], engine=75, system="windows").red == [], "no build in the result of the leg: nothing is read from this process"
    assert m.judge([result(cell)], known, {}, [cell], engine=75, system="linux", host_build=26100).red == [], "an entry of Windows declares nothing on Linux"
    bare = [entry(os="windows")]
    assert m.judge(seen, bare, {}, [cell], engine=75, system="windows", host_build=26100).red == [], "an entry without the reference does not depend on the build"


@pytest.mark.parametrize("platform, build, red", [("windows", None, True), ("windows", 20348, False), ("linux", None, False)])
def test_a_windows_leg_that_did_not_record_its_build_is_a_problem_of_the_lab(platform, build, red):
    problems = m.leg_problems(platform, build)
    assert bool(problems) is red, problems
    if red:
        assert "windows_build" in problems[0] and "tests/test_dualstack_matrix_e2e.py" in problems[0] and "correct the lab" in problems[0]


def test_the_build_of_the_host_is_the_real_build_on_windows_and_none_elsewhere(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert m.host_windows_build() is None
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "getwindowsversion", lambda: SimpleNamespace(build=26100, platform_version=(10, 0, 20348)), raising=False)
    assert m.host_windows_build() == 26100, "the build of the system, never platform_version (which a manifest can change)"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the verdict

def result(cell: str, *signatures: str, unmeasured: bool = False, problems: Optional[List[str]] = None) -> m.CellResult:
    return m.CellResult(cell, [m.Difference(s.split(" ", 1)[0], s, unmeasured) for s in signatures], list(problems or []))


SIG = "tcp.dual ours=ok/4/h2 retail=ok/6/h2"


def test_a_difference_nobody_declares_is_red_and_says_where_what_and_how_to_correct_it():
    verdict = m.judge([result("proxy-http-v4first", SIG)], [], {}, ["proxy-http-v4first"])
    assert len(verdict.red) == 1 and verdict.rows[0]["status"] == "differs"
    for word in ("proxy-http-v4first", SIG, "Where:", "How:", m.KNOWN_RELATIVE, "74"):
        assert word in verdict.red[0]


def test_a_declared_difference_is_not_red_and_carries_its_reason():
    verdict = m.judge([result("proxy-http-v4first", SIG)], [entry()], {}, ["proxy-http-v4first"])
    assert verdict.red == [] and verdict.rows == [{"cell": "proxy-http-v4first", "column": "tcp.dual", "signature": SIG, "status": "declared", "why": "a reason", "closes": "74: a line"}]


def test_a_declared_difference_that_is_no_longer_seen_is_red():
    verdict = m.judge([result("proxy-http-v4first")], [entry()], {}, ["proxy-http-v4first"])
    assert len(verdict.red) == 1 and "no longer seen" in verdict.red[0] and verdict.rows[0]["status"] == "no longer seen"


@pytest.mark.parametrize("platform", ["linux", "windows"])
@pytest.mark.parametrize("cell", m.cells_catalogue(), ids=IDS)
def test_ours_gets_the_lab_stun_in_every_cell_on_linux_and_in_the_e1_cells_on_windows_over_ipv6_too_only_from_the_engine_that_takes_it(cell, platform):
    e1 = cell.id in ("e1-permission", "e1e-permission-no-udp")
    assert cell.exit_stun is e1
    asked = platform == "linux" or e1
    wanted = ["%s:%d" % (cells.services.STUN4, STUN_PORT), "[%s]:%d" % (cells.services.STUN6, STUN_PORT)]
    on_74 = m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb", engine=74, platform=platform)
    assert on_74.get("udp_stun") == (wanted if asked else None)
    assert cells.parse_case(on_74, cell.side)["udp_stun"] == (wanted if asked else [])
    on_73 = m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb", engine=73, platform=platform)
    assert on_73.get("udp_stun") == (wanted[:1] if platform == "linux" else None), "the core of the engine 73 refuses an IPv6 literal: on Linux the lab's STUN over IPv4 alone, on Windows nothing changes there"
    for reference in cell.references:
        assert "udp_stun" not in m.build_reference_case(reference, fake_ports(), "ca.pem"), "the retail browser is given nothing"


def test_an_entry_that_an_engine_closed_declares_nothing_from_that_engine_on():
    closed = entry(until_engine=74)
    on_73 = m.judge([result("proxy-http-v4first", SIG)], [closed], {}, ["proxy-http-v4first"], engine=73)
    assert on_73.red == [] and on_73.rows[0]["status"] == "declared", "on the engine 73 the entry declares"
    on_74 = m.judge([result("proxy-http-v4first", SIG)], [closed], {}, ["proxy-http-v4first"], engine=74)
    assert len(on_74.red) == 1 and on_74.rows[0]["status"] == "differs" and "Where:" in on_74.red[0], "on the engine 74 the same line is red"
    gone = m.judge([result("proxy-http-v4first")], [closed], {}, ["proxy-http-v4first"], engine=74)
    assert gone.red == [] and gone.rows == [] and gone.known == [], "an entry that does not hold is not no longer seen"
    assert m.judge([result("proxy-http-v4first")], [closed], {}, ["proxy-http-v4first"], engine=73).rows[0]["status"] == "no longer seen"
    assert m.judge([result("proxy-http-v4first")], [closed], {}, ["proxy-http-v4first"], engine=75).red == []


@pytest.mark.parametrize("engine", [0, 73, 74, 99])
def test_an_entry_without_until_engine_holds_for_every_engine(engine):
    verdict = m.judge([result("proxy-http-v4first", SIG)], [entry()], {}, ["proxy-http-v4first"], engine=engine)
    assert verdict.red == [] and verdict.rows[0]["status"] == "declared"


def test_an_entry_with_os_windows_declares_its_difference_on_windows():
    windows_only = entry(os="windows")
    seen = m.judge([result("proxy-http-v4first", SIG)], [windows_only], {}, ["proxy-http-v4first"], system="windows")
    assert seen.red == [] and seen.rows[0]["status"] == "declared" and seen.known[0]["status"] == "seen"
    gone = m.judge([result("proxy-http-v4first")], [windows_only], {}, ["proxy-http-v4first"], system="windows")
    assert len(gone.red) == 1 and "no longer seen" in gone.red[0] and gone.rows[0]["status"] == "no longer seen", "on its own system the entry is judged as any entry: not seen is red"


def test_an_entry_with_os_windows_declares_nothing_on_linux_the_difference_is_red_and_the_absent_one_is_not_no_longer_seen():
    windows_only = entry(os="windows")
    seen = m.judge([result("proxy-http-v4first", SIG)], [windows_only], {}, ["proxy-http-v4first"], system="linux")
    assert len(seen.red) == 1 and seen.rows[0]["status"] == "differs" and "Where:" in seen.red[0] and seen.known == [], "the same line is red on Linux"
    gone = m.judge([result("proxy-http-v4first")], [windows_only], {}, ["proxy-http-v4first"], system="linux")
    assert gone.red == [] and gone.rows == [] and gone.known == [], "an entry of the other system is not no longer seen"
    linux_only = entry(os="linux")
    assert m.judge([result("proxy-http-v4first", SIG)], [linux_only], {}, ["proxy-http-v4first"], system="windows").red != []
    assert m.judge([result("proxy-http-v4first")], [linux_only], {}, ["proxy-http-v4first"], system="windows").red == []


@pytest.mark.parametrize("system", PLATFORMS)
def test_an_entry_without_os_holds_on_both_systems(system):
    verdict = m.judge([result("proxy-http-v4first", SIG)], [entry()], {}, ["proxy-http-v4first"], system=system)
    assert verdict.red == [] and verdict.rows[0]["status"] == "declared"
    gone = m.judge([result("proxy-http-v4first")], [entry()], {}, ["proxy-http-v4first"], system=system)
    assert len(gone.red) == 1 and gone.rows[0]["status"] == "no longer seen"


@pytest.mark.parametrize("platform, system", [("win32", "windows"), ("linux", "linux"), ("linux2", "linux")])
def test_the_system_of_the_judge_is_the_one_the_process_runs_on_unless_the_call_names_one(monkeypatch, platform, system):
    monkeypatch.setattr(m.sys, "platform", platform)
    assert m.system_name() == system
    windows_only = entry(os="windows")
    assert m.entry_applies(windows_only) is (system == "windows")
    assert (m.judge([result("proxy-http-v4first", SIG)], [windows_only], {}, ["proxy-http-v4first"]).red == []) is (system == "windows")


@pytest.mark.parametrize("value", ["macos", "Windows", "win32", "", "both", None, 1, True, ["windows"]])
def test_the_file_check_refuses_an_os_that_is_not_linux_or_windows(value):
    problems = m.known_problems(file_of(entry(os=value)), IDS, None, "absent")
    assert any("os must be one of linux or windows" in p and "entry 0" in p for p in problems), problems


def test_the_file_check_accepts_linux_and_windows_and_two_entries_of_one_difference_for_the_two_systems_and_refuses_the_ones_that_overlap():
    assert m.known_problems(file_of(entry(os="linux"), entry(cell="proxy-https-v4first", os="windows")), IDS, None, "absent") == []
    assert m.known_problems(file_of(entry(os="linux"), entry(os="windows")), IDS, None, "absent") == [], "the same difference on two systems, each with its own reason"
    for first, second in (({}, {"os": "windows"}), ({"os": "windows"}, {}), ({"os": "windows"}, {"os": "windows"})):
        problems = m.known_problems(file_of(entry(**first), entry(**second)), IDS, None, "absent")
        assert any("declared twice" in p and "entry 1" in p for p in problems), (first, second, problems)


def test_an_entry_that_adds_drops_or_changes_its_os_against_main_is_a_new_entry_and_the_file_may_only_shorten():
    plain, windows, linux = file_of(entry()), file_of(entry(os="windows")), file_of(entry(os="linux"))
    assert m.known_problems(windows, IDS, windows, "present") == [] and m.known_problems(plain, IDS, plain, "present") == []
    assert m.known_problems(plain, IDS, file_of(entry(), entry(cell="proxy-https-v4first", os="windows")), "present") == [], "dropping an entry is a shortening"
    for mine, main in ((windows, plain), (plain, windows), (linux, windows), (windows, linux)):
        problems = m.known_problems(mine, IDS, main, "present")
        assert len(problems) == 1 and "may only shorten" in problems[0] and "proxy-http-v4first" in problems[0], (mine, main, problems)
    assert "os windows" in m.known_problems(windows, IDS, plain, "present")[0]


HTTPS_QUESTION_PROXY_CELLS = tuple("proxy-%s-%s" % (kind, policy) for kind in ("http", "https") for policy in ("v4", "v4first", "v6first"))
HTTPS_QUESTION_PROXY_CELLS_ON_WINDOWS = ("proxy-http-v4first", "proxy-http-v6first", "proxy-https-v4first", "proxy-https-v6first")      # the cells that run on Windows (proxy-http-v4, proxy-http-v6 and the https ones need the NAT44 home or the IPv6-only network, which the one adapter of Windows lacks)
PRE_HTTPS_QUESTION_PROXY_CELLS = ("preconnect-http-proxy", "preconnect-https-proxy", "preconnect-http-proxy-plain", "preconnect-https-proxy-plain")
HTTPS_QUESTION_DIRECT_CELLS_ON_WINDOWS = ("direct-cli46", "remote-cli46", "e4-sym")      # the direct cells where the declared Windows 11 asks the HTTPS question and the retail of Windows Server 2022 (build 20348) does not
HTTPS_QUESTION_SOCKS5_CELLS_ON_WINDOWS = (("proxy-socks5-none-v4first", "proxy-socks5-none-v6first", "proxy-socks5-both-v4first", "proxy-socks5-both-v6first", "proxy-socks5-v4-v4first", "proxy-socks5-v4-v6first")
                                          + ("preconnect-socks5-proxy", "preconnect-socks5-proxy-plain"))
CLOSES_76_WINDOWS = "76: the Windows reference of the matrix runs on a host of build 26100"      # the entries of the HTTPS question that exist because the reference of the matrix runs on a Windows below 22000 close when it runs on build 26100


def test_the_entries_of_the_file_that_name_an_os_are_ones_the_system_runs_and_write_the_difference_the_comparison_writes():
    known = m.read_known()["differences"]
    named = [e for e in known if "os" in e]
    assert not [e for e in known if "reference" in e], "no entry has a reference of the lab: the Windows reference of the matrix runs on Windows 11 (build 26100), and the judge makes such an entry red there"
    assert not [e for e in named if e["os"] == "windows" and e["signature"].startswith("https_rr.")], "retail on Windows 11 asks the HTTPS question ours asks: no entry of Windows declares it"
    assert not [e for e in named if e["os"] == "windows" and e["cell"] in set(HTTPS_QUESTION_DIRECT_CELLS_ON_WINDOWS) | set(HTTPS_QUESTION_SOCKS5_CELLS_ON_WINDOWS) | set(HTTPS_QUESTION_PROXY_CELLS_ON_WINDOWS) | set(PRE_HTTPS_QUESTION_PROXY_CELLS)], "no entry of Windows is left for the cells of the HTTPS question"
    assert {(e["cell"], e["signature"], e["os"]) for e in named} == (
        {("direct-cli46", "webrtc.ports ours=consecutive retail=apart", "linux"), ("e1-permission", "webrtc.host -rel:ports_consecutive=False +rel:ports_consecutive=True", "linux")}
        | {(c, m.difference_of("https_rr.h3hint", "no", "yes").signature, "linux") for c in HTTPS_QUESTION_PROXY_CELLS}      # behind an HTTP or an HTTPS proxy ours asks no HTTPS question until the engine 75 (the entries have until_engine 75)
        | {(c, m.difference_of("https_rr.pre", "no", "yes").signature, "linux") for c in PRE_HTTPS_QUESTION_PROXY_CELLS})
    for e in named:
        assert m.perimeter(m.cell_by_id(e["cell"]), e["os"]).runs, e
        until_75 = e.get("until_engine") == 75 and e["os"] == "linux"
        assert e["closes"].startswith("75: " if e["os"] == "windows" or until_75 else "74: E1, intended difference") and e["why"].strip(), e
        assert until_75 == (e["signature"].startswith(("https_rr.h3hint ours=no", "https_rr.pre ours=no"))), e
    assert not [e for e in named if e["closes"] == CLOSES_76_WINDOWS], "no entry closes with the 76: the entries that did are gone"
    assert not [e for e in known if e["signature"].startswith("h3.lit6")], "from the engine 75 Happy Eyeballs goes through the SOCKS5 proxy of the session, so the HTTP/3 of the IPv6 literal is the same as retail's and that difference is no longer declared"


@pytest.mark.parametrize("cell_id, signature", [(c, "https_rr.h3hint ours=no retail=yes") for c in HTTPS_QUESTION_PROXY_CELLS] + [(c, "https_rr.pre ours=no retail=yes") for c in PRE_HTTPS_QUESTION_PROXY_CELLS])
def test_the_https_question_behind_an_http_or_an_https_proxy_is_declared_on_linux_until_the_75_and_red_when_it_goes_changes_or_the_engine_is_the_75(cell_id, signature):
    """The record is off inside a tunnel of CONNECT until the engine 75 asks it (nsHttpChannel.cpp:8334-8344): ours asks no HTTPS question where retail run directly asks it. The entry holds on Linux (the retail of a
    Windows Server 2022 does not ask either) and declares nothing from the engine 75."""
    known = [e for e in m.read_known()["differences"] if (e["cell"], e["signature"]) == (cell_id, signature)]
    assert len(known) == 1
    declared = known[0]
    assert (declared["until_engine"], declared["os"]) == (75, "linux") and declared["closes"] == "75: the HTTPS record is asked inside the tunnel of a CONNECT behind an HTTP or an HTTPS proxy (part C)", declared
    assert "UsingConnect" in declared["why"] and "test_every_cell_reads_what_retail_reads_or_its_difference_is_declared" in declared["why"], declared
    seen = [result(cell_id, signature)]
    assert m.judge(seen, known, {}, [cell_id], engine=74, system="linux").red == [], "declared and seen"
    gone = m.judge([result(cell_id)], known, {}, [cell_id], engine=74, system="linux").red
    assert len(gone) == 1 and "no longer seen" in gone[0] and signature in gone[0], gone
    after = m.judge(seen, known, {}, [cell_id], engine=75, system="linux").red
    assert len(after) == 1 and signature in after[0] and "[differs]" in after[0], "from the 75 the entry declares nothing and the cell that still shows it is red"
    windows = m.judge(seen, known, {}, [cell_id], engine=74, system="windows").red
    assert len(windows) == 1 and "[differs]" in windows[0], "the entry is of Linux: the same difference on Windows is red"
    assert m.judge([result(cell_id)], known, {}, [cell_id], engine=74, system="windows").red == [], "and an entry of Linux is not 'no longer seen' on Windows"


def test_the_engine_under_test_is_the_one_the_core_is_sealed_to_unless_the_call_names_one(monkeypatch):
    closed = entry(until_engine=74)
    for number, red in ((73, 0), (74, 1)):
        sealed_to(monkeypatch, number)
        assert len(m.judge([result("proxy-http-v4first", SIG)], [closed], {}, ["proxy-http-v4first"]).red) == red


@pytest.mark.parametrize("tag, number", [("firefox-74-candidate", 74), ("firefox-73", 73)])
def test_the_engine_number_is_the_one_of_the_tag_of_the_active_seal_a_candidate_included(monkeypatch, tag, number):
    from invisible_core import constants

    monkeypatch.setattr(constants, "CONTRACT_N", 0)  # the core's own number for the seal of a candidate (core seal.py, ``Seal.contract_n``): it is not the engine under test
    sealed_tag(monkeypatch, tag)
    assert m.engine_number() == number


def test_a_seal_with_no_engine_number_is_an_error_that_names_its_tag_and_never_engine_0(monkeypatch):
    sealed_tag(monkeypatch, "local")
    with pytest.raises(RuntimeError) as refused:
        m.engine_number()
    assert "'local'" in str(refused.value) and "firefox-N-candidate" in str(refused.value)


def test_under_the_seal_of_the_candidate_74_the_cells_that_ask_it_launch_with_the_stun_of_the_lab_and_an_entry_until_engine_74_does_not_apply(monkeypatch):
    from invisible_core import constants

    monkeypatch.setattr(constants, "CONTRACT_N", 0)
    stun_cell = next(c for c in m.cells_catalogue() if c.exit_stun and c.id.startswith("e1"))
    closed = entry(until_engine=74)
    sealed_tag(monkeypatch, "firefox-73")
    assert "udp_stun" not in m.build_case(stun_cell, fake_ports(), "ca.pem", "geoip.mmdb", platform="windows")
    assert m.judge([result("proxy-http-v4first", SIG)], [closed], {}, ["proxy-http-v4first"]).red == []
    sealed_tag(monkeypatch, "firefox-74-candidate")
    assert m.build_case(stun_cell, fake_ports(), "ca.pem", "geoip.mmdb", platform="windows")["udp_stun"] == cells.exit_stun_servers(fake_ports().stun)
    assert len(m.judge([result("proxy-http-v4first", SIG)], [closed], {}, ["proxy-http-v4first"]).red) == 1


def test_under_the_seal_of_the_candidate_74_every_cell_on_linux_launches_with_the_stun_of_the_lab_and_over_ipv4_alone_under_the_seal_of_73(monkeypatch):
    from invisible_core import constants

    monkeypatch.setattr(constants, "CONTRACT_N", 0)
    plain = next(c for c in m.cells_catalogue() if not c.exit_stun)
    monkeypatch.setattr(m, "system_name", lambda: "linux")
    sealed_tag(monkeypatch, "firefox-73")
    assert m.build_case(plain, fake_ports(), "ca.pem", "geoip.mmdb").get("udp_stun") == cells.exit_stun_servers(fake_ports().stun)[:1]
    sealed_tag(monkeypatch, "firefox-74-candidate")
    assert m.build_case(plain, fake_ports(), "ca.pem", "geoip.mmdb").get("udp_stun") == cells.exit_stun_servers(fake_ports().stun)
    monkeypatch.setattr(m, "system_name", lambda: "windows")
    assert "udp_stun" not in m.build_case(plain, fake_ports(), "ca.pem", "geoip.mmdb")


@pytest.mark.parametrize("value", [73, 0, -1, "74", 74.0, True, None, [74]])
def test_the_file_check_refuses_an_until_engine_that_is_not_an_integer_of_74_or_more(value):
    problems = m.known_problems(file_of(entry(until_engine=value)), IDS, None, "absent")
    assert any("until_engine must be an integer of at least 74" in p for p in problems), problems


@pytest.mark.parametrize("closes", ["to be assigned (x)", "73: x", "75:", "74:x", "74:  ", "x74: y", "-75: x"])
def test_the_file_check_refuses_a_closes_that_is_not_an_engine_number_of_74_or_more_then_a_line(closes):
    problems = m.known_problems(file_of(entry(closes=closes)), IDS, None, "absent")
    assert any("closes must be" in p and "entry 0" in p and m.KNOWN_RELATIVE in p for p in problems), (closes, problems)


def test_the_file_check_refuses_an_until_engine_that_differs_from_the_number_of_closes_and_accepts_a_closes_without_until_engine():
    problems = m.known_problems(file_of(entry(until_engine=74, closes="75: x")), IDS, None, "absent")
    assert any("until_engine 74" in p and "closes" in p and "entry 0" in p for p in problems), problems
    assert m.known_problems(file_of(entry(closes="75: E5 (the HTTPS record behind SOCKS5 with UDP)")), IDS, None, "absent") == []


def test_the_file_check_accepts_until_engine_and_an_entry_without_it_and_the_file_marks_what_the_74_closes():
    assert m.known_problems(file_of(entry(until_engine=74), entry(cell="proxy-https-v4first", until_engine=80, closes="80: a line"), entry(cell="e4-v6off")), IDS, None, "absent") == []
    assert any("exactly the keys" in p for p in m.known_problems(file_of(entry(other=1)), IDS, None, "absent"))
    marked = {(e["cell"], e["signature"].split(" ", 1)[0]) for e in m.read_known()["differences"] if e.get("until_engine") == 74}
    assert marked == {("proxy-http-v4first", "tcp.dual"), ("proxy-https-v4first", "tcp.dual"), ("context-b", "ctx:dual/tcp.dual"), ("context-c", "zone.context"),
                      ("e1-permission", "webrtc.reflexive"), ("e1-permission", "webrtc.relation.host"), ("e1-permission", "webrtc.relation.srflx"),
                      ("e4-v6off", "h3.h3hint"), ("e4-v6off", "tcp.h3hint"),
                      ("d-h2-authority-of-an-ipv6-literal", "h2.authority.lit6"), ("d-h2-authority-of-an-ipv6-literal", "h2.authority.v6only"),
                      ("preconnect-http-proxy", "connect.target"),
                      ("proxy-http-v4first", "tcp.h3hint"), ("proxy-https-v4first", "tcp.h3hint")}
    for e in m.read_known()["differences"]:
        assert (e.get("until_engine") == 74) == ((e["cell"], e["signature"].split(" ", 1)[0]) in marked), e
        assert "until_engine" not in e or e["closes"].startswith("%d: " % e["until_engine"]), e
    assert not [e for e in m.read_known()["differences"] if e["cell"] in PRE_PROXY_CELLS and e["signature"].startswith("preconnect.")], "the engine 75 closes the connection ahead of the request behind an HTTP or an HTTPS proxy: nothing declares it"


def test_another_difference_in_a_cell_that_has_a_declared_one_is_red_and_the_declared_one_is_not():
    verdict = m.judge([result("proxy-http-v4first", SIG, "tcp.lit6 ours=error retail=ok/6/h2")], [entry()], {}, ["proxy-http-v4first"])
    assert len(verdict.red) == 1 and "tcp.lit6" in verdict.red[0]


def test_a_difference_ours_did_not_measure_is_red_even_when_an_entry_has_its_text():
    text = "tcp.dual ours=unmeasured retail=ok/6/h2"
    verdict = m.judge([result("proxy-http-v4first", text, unmeasured=True)], [entry(signature=text)], {}, ["proxy-http-v4first"])
    assert len(verdict.red) == 1 and verdict.rows[0]["status"] == "unmeasured"


def test_a_reference_that_was_not_measured_is_red_whatever_ours_did():
    verdict = m.judge([result("direct-cli46", problems=["the retail reading tcp.lit4 was not measured"])], [], {}, ["direct-cli46"])
    assert len(verdict.red) == 1 and "control broken" in verdict.red[0]


def test_an_entry_of_a_cell_that_did_not_run_in_this_part_or_a_slot_a_system_cannot_read_is_not_judged():
    udp_entry = entry(cell="proxy-http-v6first", signature="h3.dual ours=no-h3 retail=h3/6")
    assert m.judge([], [entry(), udp_entry], {}, []).red == []
    skipped = {"proxy-http-v6first": m.Perimeter(True, (m.UDP,), ())}
    assert m.judge([result("proxy-http-v6first")], [udp_entry], skipped, ["proxy-http-v6first"]).red == []
    assert len(m.judge([result("proxy-http-v6first")], [udp_entry], {}, ["proxy-http-v6first"]).red) == 1


def test_the_report_names_each_cell_its_references_and_what_differs():
    verdict = m.judge([result("proxy-http-v4first", SIG)], [entry()], {}, ["proxy-http-v4first"])
    text = m.render_markdown({"part": "1/3", "platform": "linux", "red": ["a red line"], "diagnosis": {"x": 1}, "os_perimeter": {"direct-cli4": [("home with NAT44", "w", "cost")]},
                              "cells": {"proxy-http-v4first": {"references": ["cli46/standard"], "status": "declared", "rows": verdict.rows}}})
    assert "part 1/3" in text and "RED (1)" in text and "| proxy-http-v4first | cli46/standard | declared |" in text and "declared: 74: a line" in text and "direct-cli4: home with NAT44" in text


def test_the_known_file_is_a_list_of_cells_the_catalogue_runs_and_every_cell_has_at_most_the_columns_it_reads():
    runnable = set(m.judged_ids())
    assert {e["cell"] for e in m.read_known()["differences"]} <= runnable
    assert Path(m.KNOWN_PATH).is_file() and m.KNOWN_RELATIVE == "tests/gates/dualstack_known_differences.json"


def test_a_cell_that_did_not_launch_is_one_difference_and_its_declared_ones_are_not_also_no_longer_seen():
    cell = "proxy-http-v4first"
    verdict = m.judge([result(cell, "launch ours=failed:GeoTimezoneError retail=ok")], [entry()], {}, [cell])
    assert len(verdict.red) == 1 and "launch" in verdict.red[0]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the strict relay, the preconnect, the HTTP/2 proxy, the calibration

def test_the_socks5_relay_that_carries_a_family_the_exit_lacks_expects_no_udp_and_is_read_against_the_udp_filtering_network():
    """The core's rule: the relay is coherent only when it carries every family the exit has and none the exit lacks. ``extra`` carries IPv4 and IPv6 whatever the policy: behind an exit with only
    IPv4 it is the incoherent relay, the families are those of cli4 and what travels over UDP is read against the network that filters UDP (cli46u), as for a road without UDP."""
    cell = m.cell_by_id("proxy-socks5-extra-v4")
    assert cell.road.udp == proxies.UDP_EXTRA and cell.road.policy == proxies.V4 and cell.road.name == "socks5-extra-v4" and cell.expect_v6 is False
    assert (cell.ref_family, cell.ref_udp) == (m.Reference("cli4", "standard"), m.Reference("cli46u", "standard")) and cell.workload == "standard"
    assert cell.udp_reference == m.Reference("cli46u", "standard")
    assert cell.checks == ("declaration", "atyp", "doh")
    assert m.quic_road(cell.udp_reference) is False and m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb")["quic_road"] is False
    config = [c for c in m.proxy_configs(m.WHERE_PX, FAKE_HOST, ("c", "k"), SITE_PORT) if c["name"] == "socks5-extra-v4"]
    assert len(config) == 1 and config[0]["policy"] == "v4" and proxies.ProxyConfig.from_dict(config[0]).udp == proxies.UDP_EXTRA


@pytest.mark.parametrize("policy, expected", [
    ("v4", (m.Reference("cli4", "standard"), m.Reference("cli46u", "standard"))),
    ("v6", (m.Reference("cli6", "standard"), m.Reference("cli46u", "standard"))),
    ("v6first", (m.Reference("cli46", "standard"), None)),
    ("v4first", (m.Reference("cli46", "standard"), None)),
])
def test_the_relay_that_carries_both_families_is_coherent_only_where_the_exit_has_both(policy, expected):
    assert m.road_references(m.road("socks5", policy, "extra")) == expected


@pytest.mark.parametrize("udp", ["both", "strict"])
@pytest.mark.parametrize("policy, family", [("v4", "cli4"), ("v6", "cli6"), ("v6first", "cli46"), ("v4first", "cli46")])
def test_the_relay_of_both_and_strict_carries_the_families_of_the_exit_so_udp_is_expected_whatever_the_policy(udp, policy, family):
    assert m.road_references(m.road("socks5", policy, udp)) == (m.Reference(family, "standard"), None)


def test_the_strict_socks5_relay_is_read_like_socks5_both_and_its_ice_must_succeed_on_the_published_engine():
    cell = m.cell_by_id("proxy-socks5-strict-v4")
    assert cell.road.udp == proxies.UDP_STRICT and cell.road.name == "socks5-strict-v4" and cell.expect_v6 is False
    assert (cell.ref_family, cell.ref_udp) == (m.Reference("cli4", "standard"), None) and cell.workload == "standard"
    assert m.road_references(m.road("socks5", "v6first", "strict")) == (m.Reference("cli46", "standard"), None)
    config = [c for c in m.proxy_configs(m.WHERE_PX, FAKE_HOST, ("c", "k"), SITE_PORT) if c["name"] == "socks5-strict-v4"]
    assert len(config) == 1 and config[0]["udp"] == "strict" and proxies.ProxyConfig.from_dict(config[0]).udp == proxies.UDP_STRICT
    # a srflx born through the relay is the column that says the ICE succeeded: when it is lost, the comparison on cli4 finds the column missing on ours
    retail = record(rtc=webrtc([candidate("host", None, "mdns"), candidate("srflx", 4, "rt4.wan4")], [{"family": 4, "protocol": "udp", "matches_host": False}]))
    ours = record(rtc=webrtc([candidate("host", None, "mdns")]))
    differences, _ = m.compare(m.readings(ours, dests=[]), m.readings(retail, dests=[]), m.readings(retail, dests=[]))
    assert [d.column for d in differences] == ["webrtc.reflexive", "webrtc.relation.srflx"]


def fenced(*pre: Dict[str, Any], after: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """The record of the site of a preconnect cell as it is written: what happened before the fence, the fence request, then what came after (the real request)."""
    return [*pre, {"service": "site", "event": "request", "host": "dual.test", "query": "?v=%d" % m.FENCE_VISIT, "seq": 99}, *after]


def test_the_preconnect_is_what_the_record_of_the_site_says_of_the_name_only_a_preconnect_names():
    name = m.services.PRE_HOST
    assert m.preconnect_reading(fenced()) == "none"
    assert m.preconnect_reading(fenced({"service": "site", "event": "handshake", "host": name, "conn": 3})) == "handshake"
    assert m.preconnect_reading(fenced({"event": "handshake", "host": name}, {"event": "request", "host": name, "query": ""})) == "handshake+request"
    assert m.preconnect_reading(fenced({"event": "accept", "conn": 2})) == "none", "an accepted connection has no name yet: only its handshake does"
    assert m.preconnect_reading([{"event": "handshake", "host": name}]) == m.UNMEASURED, "no fence request in the record: it is not complete"
    late = [{"event": "handshake", "host": name}, {"event": "request", "host": name, "query": "?v=%d" % m.REAL_VISIT}]
    assert m.preconnect_reading(fenced(after=late)) == "none", "what comes after the fence, the real request and its connection, is not what the preconnect did"


def http_connect(kind: Optional[str], port: int = SITE_PORT, form: str = "connect", command: str = "CONNECT") -> Dict[str, Any]:
    target = {"name": "pre.test", "lit4": str(lab.SITE4), "lit6": str(lab.SITE6), None: None}[kind]
    return {"proxy": "http-v4first", "type": "http", "command": command, "form": form, "target_kind": kind, "target": target, "port": port, "outcome": "ok"}


PRE = m.services.PRE_HOST
HOME_SOURCE = lab.client("cli46").seen[0]


def _accept(conn: int, source: str, port: int = SITE_PORT, service: str = "site") -> Dict[str, Any]:
    return {"service": service, "event": "accept", "transport": "tcp", "family": 4, "conn": conn, "port": port, "client": "unknown", "source": source}


def _handshake(conn: int, host: str) -> Dict[str, Any]:
    return {"service": "site", "event": "handshake", "transport": "tcp", "family": 4, "conn": conn, "port": SITE_PORT, "host": host}


def _request(visit: int, host: str, port: int = SITE_PORT, service: str = "site") -> Dict[str, Any]:
    return {"service": service, "event": "request", "transport": "tcp", "host": host, "port": port, "query": "?v=%d" % visit}


def pre_site_log(plain: bool, source: str, ahead: int = 1, late: int = 0, fence: bool = True, real: bool = True) -> List[Dict[str, Any]]:
    """The record a preconnect run leaves, in the order of the events: the page (one connection of the site), ``ahead`` connections of ``pre.test`` opened before the fence, the fence, ``late`` more opened
    by the real request, the real request. Over ``https`` a connection of ``pre.test`` is an accept of the site and the handshake that names it; over ``http`` an accept of the plain site."""
    def connection(n: int) -> List[Dict[str, Any]]:
        return [_accept(n, source, PLAIN_PORT, "plain")] if plain else [_accept(10 + n, source), _handshake(10 + n, PRE)]

    log = [_accept(1, source), _handshake(1, "dual.test"), _request(1, "dual.test")]
    for n in range(ahead):
        log += connection(n + 1)
    log += [_request(m.FENCE_VISIT, "dual.test")] if fence else []
    for n in range(late):
        log += connection(ahead + n + 1)
    return log + ([_request(m.REAL_VISIT, PRE, PLAIN_PORT if plain else SITE_PORT, "plain" if plain else "site")] if real else [])


def pre_dns(*types: str) -> List[Dict[str, Any]]:
    return [{"name": PRE, "type": kind} for kind in types]


def retail_preconnect(plain: bool = False, ahead: int = 1, late: int = 0, dns: Sequence[str] = ("A", "AAAA", "HTTPS"), questions: Optional[List[Dict[str, Any]]] = None, **log: Any) -> m.RunData:
    """The retail run directly in the home: its connections come from the home, no proxy stands between. ``questions`` is the whole log of the lab's DNS when a test writes it (``real_questions``)."""
    return m.RunData(record(), site_log=pre_site_log(plain, HOME_SOURCE, ahead, late, **log), dns_log=pre_dns(*dns) if questions is None else questions)


def ours_preconnect(cell_id: str, ahead: int = 1, late: int = 0, dns: Sequence[str] = ("A", "AAAA", "HTTPS"), source: Optional[str] = None, openings: Optional[int] = None,
                    absolute_late: bool = False, questions: Optional[List[Dict[str, Any]]] = None, **log: Any) -> m.RunData:
    """Our run through the proxy of the cell: the connections come from the exit of the proxy, the proxy carried the page and each connection of ``pre.test`` (``openings`` of them when the test says so, a
    request in absolute form for the late ones when ``absolute_late``), and the questions went to the resolver of its road (``resolver_log``: the DoH of the core behind every proxy, http, https and socks, as Juggler's ALWAYS_TUNNEL_VIA_PROXY makes the browser resolve by it)."""
    cell = m.cell_by_id(cell_id)
    plain = m.plain_scheme(cell.workload)
    exit_source = m.exit_sources(cell.road)[0] if source is None else source
    port = PLAIN_PORT if plain else SITE_PORT
    carried = ahead + late if openings is None else openings
    proxy_log = [http_connect("lit4", SITE_PORT)] + [http_connect("lit4", port) for _ in range(carried - (late if absolute_late else 0))]
    proxy_log += [http_connect("name", port, "absolute", "GET") for _ in range(late if absolute_late else 0)]
    return m.RunData(record(), site_log=pre_site_log(plain, exit_source, ahead, late, **log), proxy_log=proxy_log, doh_log=pre_dns(*dns) if questions is None else questions)


def judged(cell_id: str, ours: m.RunData, retail: m.RunData, skip: Sequence[str] = ()) -> List[str]:
    cell = m.cell_by_id(cell_id)
    return [d.signature for d in m.judge_cell(cell, ours, {cell.ref_family.id: retail}, fake_ports(), lambda a: None, skip).differences]


def test_the_preconnect_cell_is_judged_against_retail_with_the_same_page_and_the_same_presence():
    cell = m.cell_by_id("preconnect-http-proxy")
    assert cell.executor == m.EXECUTOR_PRECONNECT and cell.ref_family == m.Reference("cli46", "preconnect", executor=m.EXECUTOR_PRECONNECT) and m.reads_of("preconnect") == []
    ref = {cell.ref_family.id: retail_preconnect()}
    assert "connect-target" in cell.checks
    assert judged(cell.id, ours_preconnect(cell.id), retail_preconnect()) == []
    nothing = judged(cell.id, ours_preconnect(cell.id, ahead=0, late=1), retail_preconnect())
    assert nothing == ["preconnect.pre ours=none retail=handshake", "preconnect.accepts ours=0 retail=1"], nothing
    unmeasured = m.judge_cell(cell, m.RunData(record(), site_log=[], proxy_log=[http_connect("lit4")]), ref, fake_ports(), lambda a: None).differences
    assert unmeasured[0].unmeasured and unmeasured[0].column == "preconnect.pre"
    trusted = record([visit("dual")])
    trusted["tls"] = cells.TLS_RETAIL_CA
    broken = m.control_problems({cell.ref_family.id: m.RunData(trusted, site_log=[])}, [cell.ref_family])
    assert any("fence request" in p for p in broken)


PRECONNECT_CELLS = [c.id for c in m.cells_catalogue() if c.group == "preconnect"]
CLASS_B = ("preconnect-http-proxy-plain", "preconnect-https-proxy-plain")


def test_the_preconnect_cells_are_one_for_each_proxy_and_scheme_each_against_retail_run_directly_at_the_families_of_its_exit():
    """HTTP and HTTPS towards ``https://pre.test``; SOCKS5 and SOCKS4 towards both ``https://pre.test`` and ``http://pre.test``; the HTTP and HTTPS proxies towards ``http://pre.test`` too (the class b of the 75)."""
    assert PRECONNECT_CELLS == ["preconnect-http-proxy", "preconnect-https-proxy", "preconnect-socks5-proxy", "preconnect-socks4-proxy", "preconnect-http-proxy-plain",
                                "preconnect-https-proxy-plain", "preconnect-socks5-proxy-plain", "preconnect-socks4-proxy-plain"]
    proxy_roads = [c.road for c in m.cells_catalogue() if c.group == "proxy"]
    for cell_id in PRECONNECT_CELLS:
        cell = m.cell_by_id(cell_id)
        plain = cell_id.endswith("-plain")
        assert cell.executor == m.EXECUTOR_PRECONNECT and cell.workload == ("preconnect-plain" if plain else "preconnect") and "preconnect" in cell.checks and cell.road.policy == "v4first"
        assert cell.road in proxy_roads, "a road the catalogue already has: no proxy of its own"
        net = "cli4" if cell.road.kind == "socks4" else "cli46"
        prefs = (("network.http.happy_eyeballs_enabled", False),) if (net, cell.workload) == ("cli46", "preconnect-plain") else ()      # the one reference that starts with Happy Eyeballs off, and no other
        assert cell.ref_family == m.Reference(net, cell.workload, prefs=prefs, executor=m.EXECUTOR_PRECONNECT) and cell.ref_udp is None and cell.ref_family.road is None
        assert m.reads_of(cell.workload) == [] and m.plain_scheme(cell.workload) is plain
        case = m.build_case(cell, fake_ports(), "ca.pem", "g.mmdb")
        assert (case.get("plain_port") == PLAIN_PORT) is plain and ("plain_port" in cells.parse_case(case, "ours")) is plain and case["site_port"] == SITE_PORT
        assert (case.get("plain_page_port") == PLAIN_PAGE_PORT) is plain and ("plain_page_port" in cells.parse_case(case, "ours")) is plain, "the page that names http://pre.test is one of http, at a port of its own"
        assert m.build_reference_case(cell.ref_family, fake_ports(), "t.pem").get("plain_port") == (PLAIN_PORT if plain else None)
    assert [c.id for c in m.cells_catalogue() if "connect-target" in c.checks] == ["preconnect-http-proxy"]
    problems, _unused = m.uncovered_reference_deviations([m.cell_by_id(c) for c in PRECONNECT_CELLS])
    assert problems == [], "every reference is retail run directly in a network with the families of the exit: %s" % problems


def test_each_reading_of_the_preconnect_is_the_same_as_retail_or_a_difference_that_says_which_reading():
    for cell_id in PRECONNECT_CELLS:
        plain = cell_id.endswith("-plain")
        agree = judged(cell_id, ours_preconnect(cell_id), retail_preconnect(plain))
        assert agree == [], (cell_id, agree)
        # no connection ahead of the fence, one made by the real request: the browser did not make the speculative connection
        assert judged(cell_id, ours_preconnect(cell_id, ahead=0, late=1), retail_preconnect(plain)) == ([] if plain else ["preconnect.pre ours=none retail=handshake"]) + ["preconnect.accepts ours=0 retail=1"], cell_id
        # one more connection than retail's: the real request did not use the one of the preconnect, and the proxy opened one more toward pre.test
        assert judged(cell_id, ours_preconnect(cell_id, ahead=1, late=1), retail_preconnect(plain)) == ["preconnect.reuse ours=2 retail=1", "preconnect.openings ours=2 expected=1"], cell_id
        # a connection that the proxy opened and the site never accepted, or the other way: one CONNECT more or less than retail's connections
        assert judged(cell_id, ours_preconnect(cell_id, openings=2), retail_preconnect(plain)) == ["preconnect.openings ours=2 expected=1"], cell_id
        assert judged(cell_id, ours_preconnect(cell_id, openings=0), retail_preconnect(plain)) == ["preconnect.openings ours=0 expected=1"], cell_id
        # the questions asked about pre.test are not retail's: the addresses, and the HTTPS record
        resolves = m.cell_by_id(cell_id).road.kind in (proxies.SOCKS4, proxies.SOCKS5)      # the browser resolves the names: the expectation is the types of the resolution, not retail's
        assert judged(cell_id, ours_preconnect(cell_id, dns=("A", "HTTPS")), retail_preconnect(plain)) == ["preconnect.dns ours=A %s=A+AAAA" % ("expected" if resolves else "retail")], cell_id
        assert judged(cell_id, ours_preconnect(cell_id, dns=("A", "AAAA")), retail_preconnect(plain)) == ["https_rr.pre ours=no retail=yes"], cell_id
        assert judged(cell_id, ours_preconnect(cell_id), retail_preconnect(plain, dns=("A", "AAAA"))) == ["https_rr.pre ours=yes retail=no"], cell_id
        assert judged(cell_id, ours_preconnect(cell_id, dns=()), retail_preconnect(plain)) == ["preconnect.dns ours=unmeasured expected=A+AAAA"] + ["https_rr.pre ours=unmeasured expected=yes"], "no question in the log is not an agreement"
        # a connection that came from the machine of the browser, not from the exit of the proxy
        assert judged(cell_id, ours_preconnect(cell_id, source=lab.client("clipx").seen[0]), retail_preconnect(plain)) == ["preconnect.peer ours=host expected=exit"], cell_id
        assert judged(cell_id, ours_preconnect(cell_id, source=lab.client("clipx").seen[0]), retail_preconnect(plain), skip=(m.PEER,)) == [], "a system that cannot read the peer does not judge it"


def real_questions(port: int, asked_for: Sequence[str] = ("_%d._https.pre.test",), addresses: Sequence[str] = ("A", "AAAA")) -> List[Dict[str, Any]]:
    """The questions of a run of the preconnect as the lab's DNS recorded them (run 49135577921, part 1, retail ``cli4/preconnect``): the addresses of ``pre.test``, the HTTPS record of the names of the pages by
    ``_<port>._https.<name>`` where the browser is at a port that is not the default one, and the questions of the browser's own services. ``asked_for``: the names (``%d`` is ``port``) whose HTTPS record
    was asked beside the one of ``dual.test``."""
    rows = [{"name": "dual.test", "type": kind} for kind in addresses] + [{"name": PRE, "type": kind} for kind in addresses]
    rows += [{"name": "_%d._https.dual.test" % port, "type": "HTTPS"}] + [{"name": name % port if "%d" in name else name, "type": "HTTPS"} for name in asked_for]
    return rows + [{"name": "cloudflare-dns.com", "type": "HTTPS"}, {"name": "example.org", "type": "A"}, {"name": "example.org", "type": "AAAA"}, {"name": "firefox-portal-detection.com", "type": "A"}]


def test_the_question_for_the_https_record_of_pre_test_is_read_at_the_name_with_the_port_of_the_site():
    """A browser at a port other than 443 asks the HTTPS record of ``_<port>._https.pre.test`` (RFC 9460), not of ``pre.test``: run 49135577921 read ``no`` where retail had asked it. The port is the one of the
    site of the run (the site's for https, the plain site's for http), which is not the same number in the two kinds of cell."""
    for cell_id in PRECONNECT_CELLS:
        plain = cell_id.endswith("-plain")
        port = PLAIN_PORT if plain else SITE_PORT
        asks, silent = real_questions(port), real_questions(port, asked_for=())
        assert judged(cell_id, ours_preconnect(cell_id, questions=silent), retail_preconnect(plain, questions=asks)) == ["https_rr.pre ours=no retail=yes"], cell_id
        assert judged(cell_id, ours_preconnect(cell_id, questions=asks), retail_preconnect(plain, questions=silent)) == ["https_rr.pre ours=yes retail=no"], cell_id
        assert judged(cell_id, ours_preconnect(cell_id, questions=asks), retail_preconnect(plain, questions=asks)) == [], cell_id
        assert judged(cell_id, ours_preconnect(cell_id, questions=silent), retail_preconnect(plain, questions=silent)) == [], cell_id


def test_both_forms_of_the_name_are_the_question_and_the_name_of_another_port_is_not():
    cell_id = "preconnect-socks5-proxy"
    other = SITE_PORT + 1
    bare, qualified = real_questions(SITE_PORT, asked_for=("pre.test",)), real_questions(SITE_PORT)
    assert judged(cell_id, ours_preconnect(cell_id, questions=bare), retail_preconnect(questions=qualified)) == [], "the question at the name itself is a question, as the qualified one is"
    elsewhere = real_questions(other)
    assert judged(cell_id, ours_preconnect(cell_id, questions=elsewhere), retail_preconnect(questions=qualified)) == ["https_rr.pre ours=no retail=yes"], "the question of another port is not the question of this site"
    assert judged(cell_id, ours_preconnect(cell_id, questions=real_questions(PLAIN_PORT)), retail_preconnect(questions=qualified)) == ["https_rr.pre ours=no retail=yes"], "an https cell is asked at the port of the site, not of the plain site"
    no_pre = [row for row in qualified if row["name"] != PRE]
    assert judged(cell_id, ours_preconnect(cell_id, questions=[row for row in no_pre if row["type"] == "HTTPS" and "pre.test" not in row["name"]]), retail_preconnect(questions=qualified)) == [
        "preconnect.dns ours=unmeasured expected=A+AAAA", "https_rr.pre ours=unmeasured expected=yes"], "a log with no question about pre.test says nothing: not an agreement"


def test_the_destination_that_has_an_https_record_is_asked_at_the_name_itself_because_it_is_served_at_port_443():
    """``https_rr.<dest>`` reads the name of the destination: the only one with an HTTPS record in the zone is the hint site, at the default port, so that question has no port in its name."""
    assert m.HTTPS_DESTINATIONS == (cells.HINT_DESTINATION,)
    assert services.default_plan().hint_port == services.HTTPS_PORT == 443


def test_a_preconnect_reading_that_the_record_cannot_give_is_not_measured_and_never_an_agreement():
    for cell_id in PRECONNECT_CELLS:
        plain = cell_id.endswith("-plain")
        retail = retail_preconnect(plain)
        no_fence = judged(cell_id, ours_preconnect(cell_id, fence=False), retail)
        assert "preconnect.accepts ours=unmeasured expected=1" in no_fence, (cell_id, no_fence)
        no_real = judged(cell_id, ours_preconnect(cell_id, real=False), retail)
        assert no_real == ["preconnect.peer ours=unmeasured expected=exit", "preconnect.reuse ours=unmeasured expected=1", "preconnect.openings ours=unmeasured expected=1"], (cell_id, no_real)
    cell = m.cell_by_id(PRECONNECT_CELLS[0])
    unmeasured = [d for d in m.judge_cell(cell, ours_preconnect(cell.id, fence=False, real=False), {cell.ref_family.id: retail_preconnect()}, fake_ports(), lambda a: None).differences if d.column.startswith("preconnect.")]
    assert unmeasured and all(d.unmeasured for d in unmeasured if "ours=unmeasured" in d.signature), "what ours did not measure cannot be declared"


#: The cells whose page names ``https://pre.test``: each has a twin towards ``http://pre.test`` (``<id>-plain``).
HTTPS_PRECONNECT_CELLS = [c for c in PRECONNECT_CELLS if not c.endswith("-plain")]


def plain_reference_of(cell: m.Cell) -> m.Reference:
    """The retail run of the plain preconnect in the network of the cell's reference, built as the matrix builds the reference of a plain cell (``preconnect_reference``), not read from the cell."""
    return m.preconnect_reference(cell.ref_family.net, "preconnect-plain")


def over_quic(run: m.RunData) -> m.RunData:
    """``run`` with its real request come over HTTP/3, as the record of the site writes it (``_dualstack_services``: the QUIC handshake that names ``pre.test``, then the request with the transport ``quic``):
    the retail of runs 49982872018 and 49986541761, whose real request ``?v=98`` went over QUIC in every preconnect cell towards ``https://pre.test``."""
    log = list(run.site_log)
    place = next(i for i, r in enumerate(log) if r.get("event") == "request" and r.get("query") == "?v=%d" % m.REAL_VISIT)
    handshake = {"service": "site", "event": "handshake", "transport": "quic", "family": 4, "alpn": "h3", "host": PRE, "port": SITE_PORT}
    log[place:place + 1] = [handshake, dict(log[place], transport="quic", alpn="h3")]
    out = copy.copy(run)
    out.site_log = log
    return out


def references_of_the_part(cell: m.Cell, retail: m.RunData) -> Dict[str, m.RunData]:
    """The runs the part of a preconnect cell gives it: ``retail`` for its reference of the families and, for a cell towards ``https://pre.test``, a run of its plain reference (``Cell.ref_plain``) that reuses
    the connection of its preconnect. A test of another reading gives both: a reference of the cell that was not made is a broken control."""
    refs = {cell.ref_family.id: retail}
    if cell.ref_plain is not None:
        refs[cell.ref_plain.id] = retail_preconnect(plain=True)
    return refs


def judged_with_plain(cell_id: str, ours: m.RunData, retail: m.RunData, plain: Optional[m.RunData]) -> m.CellResult:
    """The cell judged against its retail run and, when ``plain`` is given, the retail run of the plain preconnect of its network: the references the part of the cell runs."""
    cell = m.cell_by_id(cell_id)
    refs = {cell.ref_family.id: retail}
    if plain is not None:
        refs[plain_reference_of(cell).id] = plain
    return m.judge_cell(cell, ours, refs, fake_ports(), lambda a: None)


def test_the_cells_towards_https_pre_test_and_only_they_have_the_reference_of_their_plain_twin():
    for cell in m.cells_catalogue():
        if cell.id in HTTPS_PRECONNECT_CELLS:
            twin = m.cell_by_id(cell.id + "-plain")
            assert cell.ref_plain == plain_reference_of(cell) == twin.ref_family, cell.id
            assert cell.ref_plain in cell.references, cell.id
            for platform in ("linux", "windows"):
                perimeter = m.perimeter(cell, platform)
                if perimeter.runs:
                    assert cell.ref_plain in m.needed_references(cell, perimeter), (cell.id, platform)
        else:
            assert cell.ref_plain is None, "%s: only a cell towards https://pre.test is read against a plain preconnect" % cell.id


def test_every_part_that_runs_a_cell_towards_https_pre_test_runs_its_plain_reference():
    """The cell is judged with the runs of the references of its part only (``test_dualstack_matrix_e2e.run_matrix``): its plain reference is run in its part, on Linux and on Windows, whatever the number of parts.
    With the plain reference out of the references of the cell, the Linux division in 8 parts ran ``cli4/preconnect`` in part 3 and ``cli46/preconnect`` in part 7, and both plain references only in part 6."""
    missing = []
    for platform in ("linux", "windows"):
        for total in range(1, 13):
            for part in m.plan_parts(m.cells_catalogue(), total, platform):
                for cell in part.cells:
                    if "preconnect" in cell.checks and not m.plain_scheme(cell.workload) and plain_reference_of(cell) not in part.references:
                        missing.append("%s, %d parts, part %d: %s runs without %s" % (platform, total, part.index, cell.id, plain_reference_of(cell).id))
    assert missing == [], missing


def test_a_retail_whose_real_request_went_over_quic_is_read_against_the_plain_reference():
    """Retail towards ``https://pre.test`` sent the real request over QUIC, and its record holds two TCP connections of ``pre.test`` before it: the one of the preconnect and the one HTTP/3 keeps in reserve
    (run 49982872018; one in run 49986541761, the same lab). Ours made one and the real request used it, as retail's plain preconnect does (one): green. Read against that retail run it was
    ``preconnect.reuse ours=1 retail=2``."""
    for cell_id in HTTPS_PRECONNECT_CELLS:
        retail = over_quic(retail_preconnect(ahead=1, late=1))
        assert [r["transport"] for r in retail.site_log if r.get("query") == "?v=%d" % m.REAL_VISIT] == ["quic"] and len(m.accepts_before(retail.site_log, False, m.REAL_VISIT)) == 2
        result = judged_with_plain(cell_id, ours_preconnect(cell_id), retail, retail_preconnect(plain=True))
        assert [d.signature for d in result.differences] == [], (cell_id, [d.signature for d in result.differences])


def test_two_openings_of_ours_against_a_plain_reference_that_made_one_are_red():
    """The other side: ours made a second connection and the proxy opened it, where retail's plain preconnect reuses its one. Against retail over QUIC (two) it would agree."""
    for cell_id in HTTPS_PRECONNECT_CELLS:
        cell = m.cell_by_id(cell_id)
        why = " (read against the retail run %s: the real request of the retail run %s went over QUIC)" % (plain_reference_of(cell).id, cell.ref_family.id)
        result = judged_with_plain(cell_id, ours_preconnect(cell_id, ahead=1, late=1), over_quic(retail_preconnect(ahead=1, late=1)), retail_preconnect(plain=True))
        assert [d.signature for d in result.differences] == ["preconnect.reuse ours=2 retail=1" + why, "preconnect.openings ours=2 expected=1" + why], cell_id
        assert not any(d.unmeasured for d in result.differences)


def test_a_plain_reference_not_made_or_not_measured_is_not_measured_and_never_an_agreement():
    for cell_id in HTTPS_PRECONNECT_CELLS:
        cell = m.cell_by_id(cell_id)
        why = " (read against the retail run %s: the real request of the retail run %s went over QUIC)" % (plain_reference_of(cell).id, cell.ref_family.id)
        retail = over_quic(retail_preconnect(ahead=1, late=1))
        for plain in (None, retail_preconnect(plain=True, real=False)):
            result = judged_with_plain(cell_id, ours_preconnect(cell_id), retail, plain)
            found = [d for d in result.differences if d.column in ("preconnect.reuse", "preconnect.openings")]
            assert [d.signature for d in found] == ["preconnect.reuse ours=1 retail=unmeasured, not measured" + why, "preconnect.openings ours=1 expected=unmeasured, not measured" + why], (cell_id, plain)
            assert all(d.unmeasured for d in found), "a reading with no reference cannot be declared"
        missing = judged_with_plain(cell_id, ours_preconnect(cell_id), retail, None)
        assert "the retail run %s was not made" % plain_reference_of(cell).id in missing.reference_problems, missing.reference_problems


def test_a_retail_whose_real_request_went_over_tcp_is_read_against_itself_as_before():
    for cell_id in HTTPS_PRECONNECT_CELLS:
        retail = retail_preconnect(ahead=1, late=1)
        assert m.real_request_transport(retail.site_log) == "tcp"
        for plain in (retail_preconnect(plain=True), None):
            two = judged_with_plain(cell_id, ours_preconnect(cell_id), retail, plain)
            assert [d.signature for d in two.differences] == ["preconnect.reuse ours=1 retail=2", "preconnect.openings ours=1 expected=2"], (cell_id, plain)
            same = judged_with_plain(cell_id, ours_preconnect(cell_id, ahead=1, late=1), retail, plain)
            assert [d.signature for d in same.differences] == [], (cell_id, plain)


@pytest.mark.parametrize("plain", [False, True], ids=["https", "http"])
def test_the_real_request_of_the_preconnect_cell_is_a_subresource_of_the_document_that_names_it_and_the_fence_waits_for_the_preconnect(plain, tmp_path, monkeypatch):
    """A navigation of the tab to ``pre.test`` is of another top-level site, so Firefox gives it a connection of its own and the reuse is never read: the document that has the link stays, and asks for the fence and
    for ``pre.test`` itself. The fence is asked for after the connection of the preconnect is in the record, never ahead of it."""
    log, seen = tmp_path / "site.jsonl", []

    def wrote(r: Dict[str, Any]) -> None:
        with open(log, "a", encoding="utf-8") as out:
            out.write(json.dumps(r) + "\n")

    log.write_text("", encoding="utf-8")
    wrote(_accept(1, "a", PLAIN_PORT, "plain") if plain else _handshake(1, PRE))      # of another run of the lab: it is not this preconnect

    class Tab(cells.Tab):
        def goto(self, url: str) -> None:
            seen.append("goto " + url)

        def pause(self) -> None:      # the connection of the preconnect arrives after the load
            seen.append("wait")
            wrote(_accept(2, "a", PLAIN_PORT, "plain") if plain else _handshake(2, PRE))

        def page_eval(self, code: str) -> Any:
            url = re.search(r'fetch\("([^"]+)"', code).group(1)
            seen.append("fetch %s%s" % (url, " with credentials" if "credentials: 'include'" in code else ""))
            wrote({"event": "request", "query": "?" + url.split("?")[1]})
            return True

    monkeypatch.setattr(m, "_launch", lambda side, case, record, stack: type("Opened", (), {"default": Tab()})())
    cell = m.cell_by_id("preconnect-socks5-proxy-plain" if plain else "preconnect-socks5-proxy")
    record_of_run = m.run_preconnect("ours", m.build_case(cell, fake_ports(), "ca.pem", "g.mmdb"), log)
    page, pre = ("http://dual.test:%d" % PLAIN_PAGE_PORT, "http://pre.test:%d" % PLAIN_PORT) if plain else ("https://dual.test:%d" % SITE_PORT, "https://pre.test:%d" % SITE_PORT)
    assert seen == ["goto %s/preconnect%s?v=1" % (page, "-plain" if plain else ""), "wait", "fetch %s/family?v=%d" % (page, m.FENCE_VISIT), "fetch %s/family?v=%d with credentials" % (pre, m.REAL_VISIT)], seen
    assert record_of_run["errors"] == [], record_of_run["errors"]


def test_the_connections_of_pre_test_over_https_are_the_accepts_whose_handshake_names_it_and_over_http_those_of_the_plain_site():
    mine = pre_site_log(False, "a", ahead=1, late=1)
    assert [r["conn"] for r in m.pre_accepts(mine, False)] == [11, 12] and [r["conn"] for r in m.accepts_before(mine, False, m.FENCE_VISIT)] == [11]
    assert [r["conn"] for r in m.accepts_before(mine, False, m.REAL_VISIT)] == [11, 12] and m.accepts_before(pre_site_log(False, "a", real=False), False, m.REAL_VISIT) is None
    assert m.pre_accepts(pre_site_log(True, "a", ahead=2), True)[0]["service"] == "plain" and len(m.pre_accepts(pre_site_log(True, "a", ahead=2), True)) == 2
    assert m.pre_accepts(pre_site_log(True, "a", ahead=2), False) == [], "the accepts of the plain site are not the site's"
    page_only = [_accept(1, "a"), _handshake(1, "dual.test"), _request(m.FENCE_VISIT, "dual.test")]
    assert m.accepts_before(page_only, False, m.FENCE_VISIT) == [], "the connection of the page is not a connection of pre.test"
    bare = [_accept(5, "a"), _request(m.FENCE_VISIT, "dual.test")]
    assert m.accepts_before(bare, False, m.FENCE_VISIT) == [], "an accept with no handshake has no name: it is not counted for pre.test"


def test_the_peer_of_a_connection_is_the_exit_of_the_proxy_of_the_cell_and_never_the_machine_of_the_browser():
    road = m.cell_by_id("preconnect-socks5-proxy").road
    exits = m.exit_sources(road)
    assert set(exits) == {lab.router("px").wan4.client, lab.router("px").wan6.client} and m.proxy_exit_address(4) in exits and m.proxy_exit_address(6) in exits
    assert exits[0] not in lab.client("clipx").seen and all(a not in lab.client("cli46").seen for a in exits)
    accepted = lambda *sources: [{"source": a} for a in sources]      # noqa: E731
    assert m.peer_reading([], road, "clipx") == "none"
    assert m.peer_reading(accepted(*exits), road, "clipx") == "exit"
    assert m.peer_reading(accepted(exits[0], lab.client("clipx").seen[0]), road, "clipx") == "host"
    assert m.peer_reading(accepted(HOME_SOURCE), road, "clipx") == "other"
    assert m.peer_reading(accepted("not an address"), road, "clipx") == "other"


def test_windows_runs_the_preconnect_cells_that_have_their_reference_there_without_the_peer_and_says_why_with_a_key_of_the_lab():
    for cell_id in PRECONNECT_CELLS:
        cell = m.cell_by_id(cell_id)
        linux, windows = m.perimeter(cell, "linux"), m.perimeter(cell, "windows")
        assert linux == m.Perimeter()
        if cell.road.kind == "socks4":
            assert not windows.runs and "home with NAT44" in [key for key, _w, _c in windows.why_os], "its reference is the home that has IPv4 only: not on Windows"
            continue
        assert windows.runs and windows.skip_slots == (m.PEER,) and [key for key, _w, _c in windows.why_os] == [m.PEER_WHY] and m.PEER_WHY in lab.WINDOWS_WHY_OS
    assert m.slot_of(m.PEER_COLUMN) == m.PEER and m.slot_of("preconnect.reuse") == m.FAMILY
    entry_of_peer = entry(cell="preconnect-socks5-proxy", signature="preconnect.peer ours=host expected=exit")
    skipped = {"preconnect-socks5-proxy": m.Perimeter(True, (m.PEER,), ())}
    assert m.judge([result("preconnect-socks5-proxy")], [entry_of_peer], skipped, ["preconnect-socks5-proxy"]).red == [], "an entry of the peer is not judged where the system cannot read it"


HAPPY_EYEBALLS_PREF = "network.http.happy_eyeballs_enabled"


def all_references():
    """Every reference a run of the matrix makes: those of the cells (the family and the UDP slot of each), the diagnoses of retail and the references of the proxy diagnoses."""
    found = [r for c in m.cells_catalogue() for r in c.references] + list(m.DIAGNOSTICS) + [d.reference for d in m.PROXY_DIAGNOSES]
    return list(dict.fromkeys(found))


def test_the_plain_preconnect_reference_of_the_dual_home_starts_with_happy_eyeballs_off_and_says_why():
    """The key of a connection has a byte for Happy Eyeballs and a rollout changes the pref in the middle of the run of about four seconds: a preconnect that starts before the change and a request that starts after it get two keys,
    and the site accepts two connections where ours makes one (run 49411148693). The reference is given the pref off, the default of Firefox 159, and the reason is written where the reference is."""
    plain = [c for c in m.cells_catalogue() if c.ref_family is not None and (c.ref_family.net, c.ref_family.workload) == ("cli46", "preconnect-plain")]
    assert [c.id for c in plain] == ["preconnect-http-proxy-plain", "preconnect-https-proxy-plain", "preconnect-socks5-proxy-plain"]
    reference = plain[0].ref_family
    assert all(c.ref_family == reference for c in plain), "the three cells are compared with one reference: one browser run"
    assert dict(reference.prefs) == {HAPPY_EYEBALLS_PREF: False} and reference.executor == m.EXECUTOR_PRECONNECT and reference.road is None
    assert reference.id == "cli46/preconnect-plain/%s=False" % HAPPY_EYEBALLS_PREF
    assert m.build_reference_case(reference, fake_ports(), "t.pem")["prefs"] == {HAPPY_EYEBALLS_PREF: False}, "the retail run is given it"
    why = m.PLAIN_PRECONNECT_REFERENCE_WHY
    assert "key of the connection" in why and "reuses the connection" in why and "rollout" in why and "wins over the rollout" in why and "default of Firefox 159" in why and "equality with retail" in why
    assert m.preconnect_reference("cli46", "preconnect-plain") == reference and (reference.net, reference.workload) == m.PLAIN_PRECONNECT_REFERENCE


def test_no_other_reference_of_the_matrix_is_given_happy_eyeballs_off_and_none_of_ours_is():
    """The correction is as narrow as the cell: the https preconnect of the same home, the plain one of the home that has IPv4 only and every other reference keep the prefs they had."""
    the_plain = m.cell_by_id("preconnect-http-proxy-plain").ref_family
    others = [r for r in all_references() if r != the_plain]
    assert len(others) == len(all_references()) - 1 and the_plain in all_references()
    assert [r.id for r in others if dict(r.prefs).get(HAPPY_EYEBALLS_PREF) is False] == [], "no other reference has the pref off"
    assert [m.cell_by_id(c).ref_family.prefs for c in ("preconnect-http-proxy", "preconnect-https-proxy", "preconnect-socks5-proxy", "preconnect-socks4-proxy", "preconnect-socks4-proxy-plain")] == [()] * 5
    assert [c.id for c in m.cells_catalogue() if dict(c.prefs).get(HAPPY_EYEBALLS_PREF) is False] == [], "ours is not given it in any cell"
    assert all(m.build_case(c, fake_ports(), "ca.pem", "g.mmdb").get("prefs", {}).get(HAPPY_EYEBALLS_PREF) is not False for c in m.cells_catalogue())
    assert all(HAPPY_EYEBALLS_PREF not in m.build_reference_case(r, fake_ports(), "t.pem").get("prefs", {}) for r in others if not r.prefs)


def test_the_record_of_the_plain_preconnect_reference_lists_happy_eyeballs_among_the_prefs_that_differ(monkeypatch):
    """The record of the retail run says what it was given beyond the defaults of the retail build (``prefs_that_differ``), as for every other pref of a case; the browser is not launched here."""
    def missing() -> str:
        raise cells.retail.MissingReference("MISSING REFERENCE: no retail Firefox 159")

    monkeypatch.setattr(cells.retail, "retail_executable", missing)
    reference = m.cell_by_id("preconnect-socks5-proxy-plain").ref_family
    case = cells.parse_case(m.build_reference_case(reference, fake_ports(), "t.pem"), "retail")
    fake = cells.new_record("retail", "retail-" + reference.id)      # a record that was never measured: only what a launch writes first
    cells.run_side("retail", case, fake)
    assert fake["prefs_that_differ"][HAPPY_EYEBALLS_PREF] is False and fake["launch"]["ok"] is False
    other = cells.new_record("retail", "x")
    cells.run_side("retail", cells.parse_case(m.build_reference_case(m.cell_by_id("preconnect-https-proxy").ref_family, fake_ports(), "t.pem"), "retail"), other)
    assert HAPPY_EYEBALLS_PREF not in other["prefs_that_differ"]


def test_the_retail_run_of_the_preconnect_is_a_broken_control_when_its_own_preconnect_or_its_record_is_not_there():
    for plain in (False, True):
        workload = "preconnect-plain" if plain else "preconnect"
        ref = m.Reference("cli46", workload, executor=m.EXECUTOR_PRECONNECT)
        trusted = record([visit("dual")])
        trusted["tls"] = cells.TLS_RETAIL_CA
        control = lambda data, *, ref=ref: m.control_problems({ref.id: data}, [ref])      # noqa: E731
        assert control(m.RunData(trusted, site_log=pre_site_log(plain, HOME_SOURCE), dns_log=pre_dns("A"))) == []
        assert any("no connection to pre.test before the fence" in p for p in control(m.RunData(trusted, site_log=pre_site_log(plain, HOME_SOURCE, ahead=0), dns_log=pre_dns("A"))))
        assert any("real request is not in the record" in p for p in control(m.RunData(trusted, site_log=pre_site_log(plain, HOME_SOURCE, real=False), dns_log=pre_dns("A"))))
        assert any("no question about pre.test" in p for p in control(m.RunData(trusted, site_log=pre_site_log(plain, HOME_SOURCE), dns_log=[])))


PRE_HTTPS_COLUMN_SIGNATURE = "https_rr.pre "


def without_the_https_question(red: Sequence[str]) -> List[str]:
    """The red lines that are not about the HTTPS question of the preconnect: the part C declares ``https_rr.pre`` on these cells until the engine 75, for a reason of its own (a line about that entry is not a line about the connection ahead)."""
    return [line for line in red if PRE_HTTPS_COLUMN_SIGNATURE not in line]


def test_the_class_b_of_the_75_behind_an_http_or_an_https_proxy_nothing_declares_the_plain_preconnect_and_the_cell_that_still_shows_it_is_red_at_every_engine():
    """Behind an HTTP or an HTTPS proxy every request, a plain ``http`` one too, is a CONNECT from the engine 75, so the browser makes the connection ahead of the fence and the site accepts it as it does for retail: the
    entries that declared ``preconnect.accepts ours=0 retail=1`` for the plain cells are gone. A cell of the plain preconnect that still reads no connection ahead of the fence is a difference nobody declares."""
    known = m.read_known()["differences"]
    assert not [e for e in known if e["cell"] in CLASS_B and not e["signature"].startswith(PRE_HTTPS_COLUMN_SIGNATURE)], "nothing but the HTTPS question of the part C is declared for the plain preconnect behind an HTTP or an HTTPS proxy"
    assert not [e for e in known if e["closes"].endswith("(class b)")], "no entry of the class b is left"
    for cell_id in CLASS_B:
        signatures = judged(cell_id, ours_preconnect(cell_id, ahead=0, late=1, absolute_late=cell_id.startswith("preconnect-http-proxy")), retail_preconnect(True))
        assert signatures == ["preconnect.accepts ours=0 retail=1"], (cell_id, signatures)
        for engine in (74, 75):
            red = without_the_https_question(m.judge([result(cell_id, "preconnect.accepts ours=0 retail=1")], known, {}, [cell_id], engine=engine, system="linux").red)
            assert len(red) == 1 and "preconnect.accepts ours=0 retail=1" in red[0] and "[differs]" in red[0], (cell_id, engine, red)
            assert without_the_https_question(m.judge([result(cell_id)], known, {}, [cell_id], engine=engine, system="linux").red) == [], "a cell that reads what retail reads is green"
    assert {(c, s) for c, s in {(e["cell"], e["signature"]) for e in known} if c in PRECONNECT_CELLS and c not in ("preconnect-http-proxy", "preconnect-https-proxy", *CLASS_B)} == set(), "of the others nothing is declared: the Windows reference of the matrix is Windows 11 (build 26100) and asks the HTTPS record behind SOCKS5 as ours does, and behind SOCKS4 ours asks the HTTPS record and the address types as retail does"
    for pre, same in (("preconnect-socks5-proxy", "proxy-socks5-both-v4first"),):
        assert m.cell_by_id(pre).road == m.cell_by_id(same).road
        assert not [e for e in known if (e["cell"], e["signature"].split(" ", 1)[0]) in ((pre, m.PRE_HTTPS_COLUMN), (same, "https_rr.h3hint"))], "neither the question of the preconnect nor the one of the channel is declared on the road of SOCKS5"


def test_the_plain_http_difference_of_e2_is_no_longer_declared_and_the_cell_that_still_shows_it_is_red_at_every_engine():
    """A plain http request behind an HTTP proxy is a CONNECT from the engine 75: the browser resolves the name and prefers IPv6 as retail does, so the entry of ``e2-plain-http`` is gone."""
    known = m.read_known()["differences"]
    assert not [e for e in known if e["cell"] == "e2-plain-http"]
    signature = "tcp.dual ours=ok/4/h1 retail=ok/6/h1"
    for engine in (74, 75):
        red = m.judge([result("e2-plain-http", signature)], known, {}, ["e2-plain-http"], engine=engine, system="linux").red
        assert len(red) == 1 and signature in red[0] and "[differs]" in red[0], (engine, red)
        assert m.judge([result("e2-plain-http")], known, {}, ["e2-plain-http"], engine=engine, system="linux").red == []


PRE_PROXY_CELLS = ("preconnect-http-proxy", "preconnect-https-proxy")
PRE_PROXY_SIGNATURES = ("preconnect.pre ours=none retail=handshake", "preconnect.accepts ours=0 retail=1")


def test_the_connection_ahead_of_the_request_behind_an_http_or_an_https_proxy_is_no_longer_declared_and_the_target_of_the_connect_stays_for_the_engines_before_the_74():
    """From the engine 75 the speculative connection behind an HTTP or an HTTPS proxy sends its CONNECT as retail's request does, so the browser makes the connection ahead of the request and the site accepts it:
    the entries of ``preconnect.pre`` and ``preconnect.accepts`` for the two proxies are gone. The target of the CONNECT (the engine 73) stays declared."""
    known = m.read_known()["differences"]
    entries = {(e["cell"], e["signature"]): e for e in known}
    assert not [e for e in known if e["cell"] in PRE_PROXY_CELLS and e["signature"].startswith(("preconnect.pre ", "preconnect.accepts "))]
    assert ("preconnect-http-proxy", "connect.target ours=name expected=literal") in entries, "the target of the CONNECT stays declared for the engines before the 74"
    others = {(c, s) for c, s in entries if s.startswith(("preconnect.pre ", "preconnect.accepts "))}
    assert not others, "nothing is declared for the connection ahead of the request in any cell"


@pytest.mark.parametrize("engine", [74, 75])
@pytest.mark.parametrize("cell_id", PRE_PROXY_CELLS)
def test_the_preconnect_behind_a_proxy_that_makes_no_connection_ahead_is_red_at_every_engine_and_one_that_reads_what_retail_reads_is_green(cell_id, engine):
    known = m.read_known()["differences"]
    once = m.judge([m.judge_cell(m.cell_by_id(cell_id), ours_preconnect(cell_id, ahead=0, late=1), references_of_the_part(m.cell_by_id(cell_id), retail_preconnect()), fake_ports(), lambda a: None)], known, {}, [cell_id], engine=engine, system="linux")
    assert [(r["column"], r["status"]) for r in once.rows if r["column"].startswith("preconnect.")] == [("preconnect.pre", "differs"), ("preconnect.accepts", "differs")], once.rows
    red = without_the_https_question(once.red)
    assert len(red) == 2 and all("[differs]" in line for line in red), once.red
    changed = m.judge([result(cell_id, PRE_PROXY_SIGNATURES[0], "preconnect.accepts ours=2 retail=1")], known, {}, [cell_id], engine=engine, system="linux")
    assert any("preconnect.accepts ours=2 retail=1 [differs]" in line for line in changed.red), changed.red
    assert without_the_https_question(m.judge([result(cell_id)], known, {}, [cell_id], engine=engine, system="linux").red) == []


@pytest.mark.parametrize("other", ["preconnect-socks5-proxy", "preconnect-socks4-proxy", "direct-cli46", "preconnect-http-proxy-plain"])
def test_the_same_difference_in_another_cell_than_the_two_proxies_is_red(other):
    verdict = m.judge([result(other, *PRE_PROXY_SIGNATURES[:1] if other.endswith("plain") else PRE_PROXY_SIGNATURES)], m.read_known()["differences"], {}, [other], engine=74, system="linux")
    assert any("preconnect.pre ours=none retail=handshake [differs]" in line and "cell %s:" % other in line for line in verdict.red), verdict.red


def test_four_more_entries_than_main_has_are_red_where_the_file_is_checked_against_main_and_free_where_the_pull_request_introduces_the_file():
    raw = m.read_known()
    ours = {(e["cell"], e["signature"]) for e in raw["differences"] if e["cell"] in ("proxy-http-v4first", "proxy-https-v4first") and e["signature"].startswith("tcp.")}
    assert len(ours) == 4
    main = {"differences": [e for e in raw["differences"] if (e["cell"], e["signature"]) not in ours]}
    problems = m.known_problems(raw, m.judged_ids(), main, "present")
    assert len(problems) == 4 and all("may only shorten" in p for p in problems), problems
    assert m.known_problems(raw, m.judged_ids(), None, "absent") == [], "the pull request that introduces the file is free"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the CONNECT to a port the proxy does not allow

REFUSED_CELL, ALLOWED_CELL = "e2-plain-http-connect-refused", "e2-https-connect-allowed"
REFUSED_ROW = {**http_connect("name", ECHO_PORT), "outcome": "connect_port_not_allowed", "status": 403, "target": "dual.test"}
REFUSED_PLAIN_ENTRIES = {"tcp.dual ours=error retail=ok/6/h1", "h3.dual ours=n/a retail=no-h3"}


#: What the page of the refused CONNECT shows in Firefox 159 when the 403 has no body, as the lab's proxy writes it (``m.EMPTY_RESPONSE_OUTCOMES``).
EMPTY_RESPONSE = "error:NS_ERROR_NET_EMPTY_RESPONSE"


def refused_run(proxy_log: Sequence[Dict[str, Any]] = (REFUSED_ROW,), outcome: str = EMPTY_RESPONSE) -> m.RunData:
    return m.RunData(record([visit("dual", 4, "h1", outcome=outcome)]), proxy_log=list(proxy_log))


#: The port the launch of the core sends its CONNECT to behind an http or https proxy, to the echo endpoints of its measurement of the exit: ``invisible_core._geo._LITERAL_ECHOES`` (core 74.88.0, src/invisible_core/_geo.py:281-284: ``https://1.1.1.1/cdn-cgi/trace``,
#: ``https://[2606:4700:4700::1111]/cdn-cgi/trace``, ... no port, so 443; the comment of :277-279 says ``CONNECT 1.1.1.1:443``), and the lab answers them at ``services.HTTPS_PORT`` (tests/_dualstack_services.py:299 ``echo_port=HTTPS_PORT``).
CORE_LAUNCH_CONNECT_PORT = 443


def test_the_two_cells_of_the_connect_to_a_port_the_proxy_does_not_allow_share_a_road_that_lists_the_port_of_the_site_and_the_443_of_the_echoes_of_the_core():
    """A proxy that serves a CONNECT to 443 only (the default rule of Squid) is, in the lab, one that serves the port of the https site (the sites are at ports the system picks, so the site's port stands for the 443 of the page)
    and the 443 itself, where the launch of the core reaches its echo endpoints."""
    refused, allowed = m.cell_by_id(REFUSED_CELL), m.cell_by_id(ALLOWED_CELL)
    assert refused.road == allowed.road == m.SSL_PORTS_ROAD and m.SSL_PORTS_ROAD.kind == proxies.HTTP and m.SSL_PORTS_ROAD.ssl_ports_only and m.SSL_PORTS_ROAD.name == "http-v6first-ssl-ports"
    assert (refused.workload, refused.executor, refused.ref_family, refused.checks) == ("plain", m.EXECUTOR_PLAIN, m.cell_by_id("e2-plain-http").ref_family, ("connect-refused",))
    assert (allowed.workload, allowed.executor, allowed.ref_family, allowed.checks) == ("dual-only", m.EXECUTOR_CELLS, m.Reference("cli46", "dual-only"), ("connect-allowed",))
    assert [r.name for r in m.all_roads() if r.ssl_ports_only] == [m.SSL_PORTS_ROAD.name]
    configs = {c["name"]: c for c in m.proxy_configs(m.WHERE_PX, FAKE_HOST, ("c", "k"), SITE_PORT)}
    assert proxies.ProxyConfig.from_dict(configs[m.SSL_PORTS_ROAD.name]).connect_ports == (SITE_PORT, CORE_LAUNCH_CONNECT_PORT)      # the 443 is the core's, see CORE_LAUNCH_CONNECT_PORT
    assert [name for name, config in configs.items() if "connect_ports" in config] == [m.SSL_PORTS_ROAD.name], "no other road limits the ports of a CONNECT"
    with pytest.raises(ValueError, match="needs that port"):
        m.proxy_configs(m.WHERE_PX, FAKE_HOST, ("c", "k"))


def test_the_road_of_the_connect_to_a_port_the_proxy_does_not_allow_serves_the_connect_of_the_launch_of_the_core_to_443_and_refuses_the_port_of_the_plain_echo_and_port_80():
    """Red when the road lists the port of the site only: the launch of the core is refused 403 on its CONNECT to the echo endpoints (443), the egress address is never read and the launch fails with GeoTimezoneError
    (candidate run 49904706997: both cells ``launch ours=failed:GeoTimezoneError retail=ok``, on Linux and Windows)."""
    assert services.default_plan().echo_port == services.HTTPS_PORT == CORE_LAUNCH_CONNECT_PORT, "the lab answers the echo endpoints of the core at the port the core's CONNECT names"
    config = proxies.ProxyConfig.from_dict({c["name"]: c for c in m.proxy_configs(m.WHERE_PX, FAKE_HOST, ("c", "k"), SITE_PORT)}[m.SSL_PORTS_ROAD.name])
    served = [port for port in (CORE_LAUNCH_CONNECT_PORT, SITE_PORT, ECHO_PORT, 80) if port in config.connect_ports]
    assert served == [CORE_LAUNCH_CONNECT_PORT, SITE_PORT], "the CONNECT of the launch (443) and the one to the site are served; the plain echo's port (what the refused cell sends) and 80 are refused: %s" % served


def test_the_plain_echo_of_the_cell_of_the_refused_connect_is_never_at_a_port_the_road_serves():
    for echo in (CORE_LAUNCH_CONNECT_PORT, SITE_PORT):
        with pytest.raises(ValueError, match="could not prove a refusal"):
            m.Ports(site=SITE_PORT, hint=HINT_PORT, stun=STUN_PORT, echo=echo, proxies={})
    assert m.Ports(site=SITE_PORT, hint=HINT_PORT, stun=STUN_PORT, echo=ECHO_PORT, proxies={}).echo == ECHO_PORT


@pytest.mark.parametrize("log, outcome, columns", [
    ([REFUSED_ROW], EMPTY_RESPONSE, []),
    ([REFUSED_ROW], "error:NS_ERROR_PROXY_FORBIDDEN", ["connect.error ours=NS_ERROR_PROXY_FORBIDDEN expected=empty-response"]),
    ([http_connect("name", ECHO_PORT)], EMPTY_RESPONSE, ["connect.refused ours=none expected=refused"]),
    ([REFUSED_ROW, http_connect(None, ECHO_PORT, form="absolute", command="GET")], EMPTY_RESPONSE, ["connect.absolute ours=absolute expected=none"]),
    ([REFUSED_ROW], "ok", ["connect.error ours=loaded expected=empty-response"]),
    ([REFUSED_ROW], "error:dnsNotFound", ["connect.error ours=dnsNotFound expected=empty-response"]),
    ([{**REFUSED_ROW, "port": 80}], EMPTY_RESPONSE, ["connect.refused ours=none expected=refused"]),
    ([], EMPTY_RESPONSE, ["connect.refused ours=%s expected=refused" % m.UNMEASURED]),
])
def test_the_refused_connect_is_read_from_the_proxy_and_the_page_and_a_fallback_to_the_absolute_form_is_a_difference(log, outcome, columns):
    found = m.check_connect_refused(refused_run(log, outcome), fake_ports())
    assert [d.signature for d in found] == columns, found
    assert [d.unmeasured for d in found] == [log == []] * len(found), "only the record that holds no row of the proxy is not measured"


def test_a_page_that_has_no_visit_is_not_measured_and_never_an_agreement_for_the_error_of_the_refused_connect():
    found = m.check_connect_refused(m.RunData(record(), proxy_log=[REFUSED_ROW]), fake_ports())
    assert [(d.signature, d.unmeasured) for d in found] == [("connect.error ours=%s expected=empty-response" % m.UNMEASURED, True)]



def the_refusal_the_lab_proxy_writes() -> Tuple[Dict[str, str], bytes]:
    """``(the headers, the body)`` of the 403 the lab's HTTP proxy sends for a CONNECT to a port it does not serve, as it writes them on a socket (``proxies.Proxy._status``)."""
    sender, receiver = socket.socketpair()
    try:
        proxies.Proxy._status(sender, 403, "Forbidden")
        sender.close()
        data = b""
        while True:
            chunk = receiver.recv(65536)
            if not chunk:
                break
            data += chunk
    finally:
        receiver.close()
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    assert lines[0] == "HTTP/1.1 403 Forbidden", lines[0]
    return {k.strip().lower(): v.strip() for k, v in (line.split(":", 1) for line in lines[1:])}, body


#: Every outcome of the page that is not the error of Mozilla for the refusal: loaded, another error page, another error, and the outcome of the other kind of refusal.
OTHER_OUTCOMES = ("ok", "error:dnsNotFound", "error:NS_ERROR_CONNECTION_REFUSED", "error:NS_ERROR_UNKNOWN_HOST")


def test_the_page_of_a_connect_refused_with_no_body_fails_as_an_empty_response_as_in_mozilla():
    """The lab's proxy answers the refused CONNECT with a 403 and ``Content-Length: 0``; Firefox 159 turns an error status with no content into NS_ERROR_NET_EMPTY_RESPONSE (uriloader/base/nsURILoader.cpp:121-152,
    browser.http.blank_page_with_error_response.enabled false on desktop), and so does stock 159 behind the same proxy (run s19). The cell read NS_ERROR_PROXY_FORBIDDEN as the only right outcome: red with
    ``connect.error ours=NS_ERROR_NET_EMPTY_RESPONSE expected=proxy-forbidden`` (gate-only 49986541761, Linux part 8 and Windows part 2)."""
    headers, body = the_refusal_the_lab_proxy_writes()
    assert headers.get("content-length") == "0" and body == b"", (headers, body)
    assert [d.signature for d in m.check_connect_refused(refused_run(outcome="error:NS_ERROR_NET_EMPTY_RESPONSE"), fake_ports())] == []
    for outcome in ("error:proxyConnectFailure", "error:NS_ERROR_PROXY_FORBIDDEN") + OTHER_OUTCOMES:
        found = [d.signature for d in m.check_connect_refused(refused_run(outcome=outcome), fake_ports())]
        shown = "loaded" if outcome == "ok" else outcome.split(":", 1)[1]
        assert found == ["connect.error ours=%s expected=empty-response" % shown], (outcome, found)


def test_the_page_of_a_connect_refused_with_a_body_fails_only_as_proxy_forbidden(monkeypatch):
    """The other side of the rule of Mozilla, with the same proxy writing a body (the constant it writes it from): only the error of the 403, as stock 159 shows it (run s20)."""
    page = b"<html><body>Forbidden</body></html>"
    monkeypatch.setattr(proxies, "REFUSAL_BODY", page)
    headers, body = the_refusal_the_lab_proxy_writes()
    assert headers.get("content-length") == str(len(page)) and body == page, (headers, body)
    for outcome in ("error:proxyConnectFailure", "error:NS_ERROR_PROXY_FORBIDDEN"):
        assert [d.signature for d in m.check_connect_refused(refused_run(outcome=outcome), fake_ports())] == [], outcome
    for outcome in ("error:NS_ERROR_NET_EMPTY_RESPONSE",) + OTHER_OUTCOMES:
        found = [d.signature for d in m.check_connect_refused(refused_run(outcome=outcome), fake_ports())]
        shown = "loaded" if outcome == "ok" else outcome.split(":", 1)[1]
        assert found == ["connect.error ours=%s expected=proxy-forbidden" % shown], (outcome, found)


@pytest.mark.parametrize("engine", [74, 75])
def test_the_plain_page_behind_a_proxy_that_refuses_the_connect_to_its_port_is_declared_for_every_engine_and_red_when_it_changes_or_goes(engine):
    known = m.read_known()["differences"]
    mine = [e for e in known if e["cell"] == REFUSED_CELL]
    assert {e["signature"] for e in mine} == REFUSED_PLAIN_ENTRIES, "the failure of the page and the reading of HTTP/3 that goes with it"
    for e in mine:
        assert "until_engine" not in e and "os" not in e and e["closes"].startswith("75: intended difference"), e
    tcp = [e for e in mine if e["signature"].startswith("tcp.dual")][0]
    for word in ("CONNECT, also to port 80", "SSL_ports", "NS_ERROR_PROXY_FORBIDDEN", "proxyConnectFailure", "nsHttp.cpp:866-872", "absolute form", "never a fallback", "connect.refused", "e2-https-connect-allowed",
                 "test_every_cell_reads_what_retail_reads_or_its_difference_is_declared"):
        assert word in tcp["why"], word
    seen = [result(REFUSED_CELL, *sorted(REFUSED_PLAIN_ENTRIES))]
    assert m.judge(seen, known, {}, [REFUSED_CELL], engine=engine, system="linux").red == []
    gone = m.judge([result(REFUSED_CELL)], known, {}, [REFUSED_CELL], engine=engine, system="linux").red
    assert len(gone) == 2 and all("no longer seen" in line for line in gone), gone
    changed = m.judge([result(REFUSED_CELL, "tcp.dual ours=ok/4/h1 retail=ok/6/h1", "h3.dual ours=n/a retail=no-h3")], known, {}, [REFUSED_CELL], engine=engine, system="windows").red
    assert any("tcp.dual ours=ok/4/h1 retail=ok/6/h1 [differs]" in line for line in changed) and any("no longer seen" in line and "tcp.dual ours=error" in line for line in changed), changed


def test_the_cell_of_the_refused_connect_reads_the_failure_of_the_page_against_retail_and_the_cell_beside_it_reads_that_https_goes_through_the_same_proxy():
    cell = m.cell_by_id(REFUSED_CELL)
    retail = {cell.ref_family.id: m.RunData(record([visit("dual", 6, "h1")]))}
    found = m.judge_cell(cell, refused_run(), retail, fake_ports(), lambda a: None)
    assert sorted(d.signature for d in found.differences) == sorted(REFUSED_PLAIN_ENTRIES) and found.reference_problems == []
    assert m.judge([found], m.read_known()["differences"], {}, [REFUSED_CELL], engine=75, system="linux").red == []
    beside = m.cell_by_id(ALLOWED_CELL)
    both = {beside.ref_family.id: m.RunData(record([visit("dual", 6, "h2")]))}
    served = m.RunData(record([visit("dual", 6, "h2")]), proxy_log=[http_connect("lit6", SITE_PORT)])
    assert m.judge_cell(beside, served, both, fake_ports(), lambda a: None).differences == []
    refused = m.RunData(record([visit("dual", outcome="error:proxyConnectFailure")]), proxy_log=[{**http_connect("lit6", SITE_PORT), "outcome": "connect_port_not_allowed"}])
    got = m.judge_cell(beside, refused, both, fake_ports(), lambda a: None).differences
    assert "connect.allowed ours=connect_port_not_allowed expected=ok" in [d.signature for d in got], got
    silent = m.judge_cell(beside, m.RunData(record([visit("dual", 6, "h2")])), both, fake_ports(), lambda a: None).differences
    assert [(d.signature, d.unmeasured) for d in silent] == [("connect.allowed ours=%s expected=ok" % m.UNMEASURED, True)]
    assert m.known_problems(m.read_known(), m.judged_ids(), None, "absent") == [], "the entries of the cell name cells of the catalogue"


def test_the_case_of_the_preconnect_and_of_the_diagnosis_are_ones_the_executor_reads():
    cell = m.cell_by_id("preconnect-http-proxy")
    parsed = cells.parse_case(m.build_case(cell, fake_ports(), "ca.pem", "g.mmdb"), "ours")
    assert parsed["destinations"] == [] and parsed["road"]["kind"] == "http" and "site_port" not in parsed
    assert m.build_case(cell, fake_ports(), "ca.pem", "g.mmdb")["site_port"] == SITE_PORT, "the executor of this module reads the port from the file"
    for diagnosis in m.PROXY_DIAGNOSES:
        ours = cells.parse_case(m.build_case(diagnosis.cell, fake_ports(), "ca.pem", "g.mmdb"), "ours")
        assert ours["destinations"] == ["lit6", "v6only"] and ours["road"]["kind"] == "https" and ours["h3_visits"] == 0
        retail_case = cells.parse_case(m.build_reference_case(diagnosis.reference, fake_ports(), "ca.pem"), "retail")
        assert retail_case["destinations"] == ["lit6", "v6only"] and retail_case["h3_visits"] == 0
        assert m.run_visits(diagnosis.workload, diagnosis.cell.udp_reference) == 2, "one visit for each destination"
        assert diagnosis.cell.id not in IDS, "a diagnosis is reported, never judged"


def test_the_https_proxy_of_the_diagnosis_offers_http2_and_its_raw_authority_is_reported_as_the_proxy_recorded_it():
    road_h2 = m.H2_ROAD
    assert road_h2.h2 and road_h2.name == "https-h2-v6first" and road_h2 in m.all_roads()
    config = [c for c in m.proxy_configs(m.WHERE_PX, FAKE_HOST, ("c", "k"), SITE_PORT) if c["name"] == road_h2.name]
    assert len(config) == 1 and config[0]["h2"] is True and proxies.ProxyConfig.from_dict(config[0]).h2
    assert all("h2" not in c for c in m.proxy_configs(m.WHERE_PX, FAKE_HOST, ("c", "k"), SITE_PORT) if c["name"] != road_h2.name)
    data = m.RunData(record(), proxy_log=[{"form": "h2", "authority": "[2001:db8::1]:443", "outcome": "ok", "status": 200, "target_kind": "lit6"},
                                          {"form": "h2", "authority": "2001:db8::1:443", "outcome": "bad_authority", "status": 400, "target_kind": None},
                                          {"form": "connect", "authority": None, "outcome": "ok"}])
    assert [(r["authority"], r["outcome"], r["status"]) for r in m.authority_records(data)] == [("[2001:db8::1]:443", "ok", 200), ("2001:db8::1:443", "bad_authority", 400)]


def h2_record(authority: Optional[str], outcome: str = "ok", status: int = 200) -> Dict[str, Any]:
    return {"proxy": "https-h2-v6first", "type": "https", "command": "CONNECT", "form": "h2", "authority": authority, "outcome": outcome, "status": status, "target_kind": None, "port": SITE_PORT}


LIT6 = str(lab.SITE6)
V6ONLY = lab.NAMES["v6only"]
LIT6_UNBRACKETED = "h2.authority.lit6 ours=unbracketed expected=bracketed"
V6ONLY_NAME = "h2.authority.v6only ours=name expected=bracketed"
H2_SIGNATURE = LIT6_UNBRACKETED
UNMEASURED_LIT6, UNMEASURED_V6ONLY = "h2.authority.lit6 ours=unmeasured expected=bracketed", "h2.authority.v6only ours=unmeasured expected=bracketed"


def bracketed(address: str = LIT6, port: int = SITE_PORT) -> Dict[str, Any]:
    return h2_record("[%s]:%d" % (address, port))


def bare(address: str = LIT6, port: int = SITE_PORT) -> Dict[str, Any]:
    return h2_record("%s:%d" % (address, port), "bad_authority", 400)


def named(port: int = SITE_PORT) -> Dict[str, Any]:
    return h2_record("%s:%d" % (V6ONLY, port))


@pytest.mark.parametrize("log, signatures", [
    ([bracketed(), bracketed()], []),
    ([bare(), named()], [LIT6_UNBRACKETED, V6ONLY_NAME]),
    ([bracketed(), named()], [V6ONLY_NAME]),
    ([bare(), bracketed()], [LIT6_UNBRACKETED]),
    ([bare(), bare()], [LIT6_UNBRACKETED, "h2.authority.v6only ours=unbracketed expected=bracketed"]),
    ([bracketed(), h2_record("dual.test:%d" % SITE_PORT)], ["h2.authority.v6only ours=other expected=bracketed"]),
    ([h2_record("dual.test:%d" % SITE_PORT)], ["h2.authority.lit6 ours=other expected=bracketed", "h2.authority.v6only ours=other expected=bracketed"]),
    ([bracketed()], [UNMEASURED_V6ONLY]),
    ([named()], [UNMEASURED_LIT6, V6ONLY_NAME]),
    ([bracketed(port=SITE_PORT + 1), bracketed(port=443)], [UNMEASURED_LIT6, UNMEASURED_V6ONLY]),
    ([h2_record(None, "refused_outside_lab", 403)], [UNMEASURED_LIT6, UNMEASURED_V6ONLY]),
    ([{"form": "connect", "target_kind": "lit6", "port": SITE_PORT}], [UNMEASURED_LIT6, UNMEASURED_V6ONLY]),
    ([], [UNMEASURED_LIT6, UNMEASURED_V6ONLY]),
], ids=["both bracketed", "73: unbracketed literal and a name", "the literal bracketed and the name not resolved", "the name not visited", "both unbracketed", "another name", "only another name",
        "no record of the name", "no record of the literal", "other ports", "no authority", "no h2 record", "no record"])
def test_the_raw_authority_of_ours_is_the_bracketed_form_for_the_literal_and_for_the_name_and_an_absent_value_is_red(log, signatures):
    """The engine 73: the literal is expected bracketed as well (the engine 74 writes it as Mozilla does, see the test of the engine 74 below)."""
    found = m.check_h2_authority(log, SITE_PORT, engine=73)
    assert [d.signature for d in found] == signatures
    assert [d.unmeasured for d in found] == [sig.endswith("ours=unmeasured expected=bracketed") for sig in signatures]
    diagnosis = "d-h2-authority-of-an-ipv6-literal"
    verdict = m.judge([m.CellResult(diagnosis, list(found))], [], {}, [diagnosis])
    assert len(verdict.red) == len(signatures)
    assert all("ours=unmeasured" not in sig or any(sig in line and "unmeasured" in line for line in verdict.red) for sig in signatures)
    declared = [entry(cell=diagnosis, signature=sig) for sig in signatures if "unmeasured" not in sig]
    assert len(m.judge([m.CellResult(diagnosis, list(found))], declared, {}, [diagnosis]).red) == sum("unmeasured" in sig for sig in signatures)


UNMEASURED_LIT6_74 = "h2.authority.lit6 ours=unmeasured expected=unbracketed"
LIT6_BRACKETED_74 = "h2.authority.lit6 ours=bracketed expected=unbracketed"


@pytest.mark.parametrize("log, signatures", [
    ([bare(), bracketed()], []),
    ([bare(), bare()], ["h2.authority.v6only ours=unbracketed expected=bracketed"]),
    ([bracketed(), bracketed()], [LIT6_BRACKETED_74]),
    ([bracketed(), named()], [LIT6_BRACKETED_74, V6ONLY_NAME]),
    ([bare(), named()], [V6ONLY_NAME]),
    ([bare(), h2_record("dual.test:%d" % SITE_PORT)], ["h2.authority.v6only ours=other expected=bracketed"]),
    ([h2_record("dual.test:%d" % SITE_PORT)], ["h2.authority.lit6 ours=other expected=unbracketed", "h2.authority.v6only ours=other expected=bracketed"]),
    ([bare()], [UNMEASURED_V6ONLY]),
    ([named()], [UNMEASURED_LIT6_74, V6ONLY_NAME]),
    ([bare(port=SITE_PORT + 1), bracketed(port=443)], [UNMEASURED_LIT6_74, UNMEASURED_V6ONLY]),
    ([], [UNMEASURED_LIT6_74, UNMEASURED_V6ONLY]),
], ids=["literal unbracketed and name bracketed", "both unbracketed", "both bracketed", "literal bracketed and a name", "literal unbracketed and a name", "another name", "only another name",
        "no record of the name", "no record of the literal", "other ports", "no record"])
def test_the_raw_authority_of_the_engine_74_is_the_origin_as_mozilla_writes_it_for_the_literal_and_the_bracketed_form_for_the_resolved_name(log, signatures):
    """Engine source commit 0510a2bbec (StealthConnectTarget.cpp, StealthConnectAuthorityOf): an origin the browser does not replace is returned unchanged, as Firefox 159 Http2StreamTunnel.cpp:309-312 builds it
    (``GetOrigin() + ":" + port``, no brackets, the same as retail); only an address resolved through the proxy is written as an RFC 3986 authority."""
    found = m.check_h2_authority(log, SITE_PORT, engine=74)
    assert [d.signature for d in found] == signatures
    assert [d.unmeasured for d in found] == ["ours=unmeasured" in sig for sig in signatures]
    assert m.check_h2_authority(log, SITE_PORT, engine=75) == found and m.ENGINE_WITH_MOZILLA_AUTHORITY == 74
    assert [m.h2_expected_form(d, 74) for d in m.H2_DESTINATIONS] == ["unbracketed", "bracketed"] and [m.h2_expected_form(d, 73) for d in m.H2_DESTINATIONS] == ["bracketed", "bracketed"]


def test_the_expected_authority_is_the_one_of_the_engine_the_core_is_sealed_to_unless_the_call_names_one(monkeypatch):
    for number, expected in ((73, "bracketed"), (74, "unbracketed")):
        sealed_to(monkeypatch, number)
        assert m.h2_expected_form("lit6") == expected and m.h2_expected_form("v6only") == "bracketed"
        assert [d.signature for d in m.check_h2_authority([bracketed(), bracketed()], SITE_PORT)] == ([] if number == 73 else [LIT6_BRACKETED_74])
        assert [d.signature for d in m.check_h2_authority([bare(), bracketed()], SITE_PORT)] == ([LIT6_UNBRACKETED] if number == 73 else [])


def test_the_authority_is_read_whatever_the_text_of_the_address_and_the_destinations_are_told_apart_by_the_order_of_the_records():
    expanded = "2001:0db8:0651:0000:0000:0000:0000:0065"
    assert m.h2_authority_readings([bracketed(expanded), bracketed(expanded)], SITE_PORT) == {"lit6": "bracketed", "v6only": "bracketed"}
    assert m.h2_authority_readings([bare(expanded), named()], SITE_PORT) == {"lit6": "unbracketed", "v6only": "name"}
    assert m.h2_authority_readings([bare(), bracketed()], SITE_PORT) == {"lit6": "unbracketed", "v6only": "bracketed"}
    assert m.h2_authority_readings([bracketed(), bare()], SITE_PORT) == {"lit6": "bracketed", "v6only": "unbracketed"}
    assert m.h2_authority_readings([named(), bare()], SITE_PORT) == {"lit6": "unbracketed", "v6only": "name"}, "the name is told by its own text, wherever it is"
    assert m.h2_authority_readings([bracketed(lab.SITE6, 443)], SITE_PORT) == {"lit6": m.UNMEASURED, "v6only": m.UNMEASURED}, "the core's own requests (another port) are not the site's"
    assert m.h2_resolved_address("lit6") == lab.SITE6 == m.h2_resolved_address("v6only"), "the name has only the AAAA record of the lab's zone, the site's address"
    assert "A" not in lab.ZONE_RECORDS[V6ONLY] and m.WORKLOADS["h2-authority"]["destinations"] == list(m.H2_DESTINATIONS) == ["lit6", "v6only"]


def test_the_diagnosis_is_judged_for_ours_and_the_retail_run_never_reaches_the_verdict(monkeypatch):
    import inspect

    sealed_to(monkeypatch, 73)

    diagnosis = m.diagnosis_by_id("d-h2-authority-of-an-ipv6-literal")
    assert list(inspect.signature(m.judge_diagnosis).parameters) == ["diagnosis", "ours", "ports"], "no retail argument: the retail run is reported and never judged"
    unbracketed = bare()
    ours_bad, ours_good = m.RunData(record(), proxy_log=[unbracketed, named()]), m.RunData(record(), proxy_log=[bracketed(), bracketed()])
    judged = m.judge_diagnosis(diagnosis, ours_bad, fake_ports())
    assert [d.signature for d in judged.differences] == [LIT6_UNBRACKETED, V6ONLY_NAME] and judged.readings_ours == {"h2.authority.lit6": "unbracketed", "h2.authority.v6only": "name"}
    assert m.judge_diagnosis(diagnosis, ours_good, fake_ports()).differences == []
    # the report keeps retail's records (``authority_records``); the verdict is made of ours alone: undeclared is red, declared is not
    assert m.authority_records(m.RunData(record(), proxy_log=[unbracketed, bracketed()])) == [{"authority": "%s:%d" % (LIT6, SITE_PORT), "outcome": "bad_authority", "status": 400, "target_kind": None},
                                                                                         {"authority": "[%s]:%d" % (LIT6, SITE_PORT), "outcome": "ok", "status": 200, "target_kind": None}]
    bad = m.judge_diagnosis(diagnosis, ours_bad, fake_ports())
    assert len(m.judge([bad], [], {}, [diagnosis.id]).red) == 2
    assert m.judge([bad], [entry(cell=diagnosis.id, signature=LIT6_UNBRACKETED), entry(cell=diagnosis.id, signature=V6ONLY_NAME)], {}, [diagnosis.id]).red == []
    assert len(m.judge([bad], [entry(cell=diagnosis.id, signature=LIT6_UNBRACKETED)], {}, [diagnosis.id]).red) == 1, "one entry for each signature"
    assert m.judge([m.judge_diagnosis(diagnosis, ours_good, fake_ports())], [], {}, [diagnosis.id]).red == []
    assert m.control_problems({}, [diagnosis.reference]) != [] and diagnosis.reference not in m.references_of(list(m.cells_catalogue())), "the retail run of the diagnosis is no reference of a cell"
    launched_not = m.judge_diagnosis(diagnosis, m.RunData(record(launch_ok=False)), fake_ports())
    assert [d.signature for d in launched_not.differences] == ["launch ours=failed:GeoTimezoneError expected=ok"]


def test_the_diagnosis_of_the_engine_74_judges_the_literal_unbracketed_and_the_known_differences_of_the_engine_73_no_longer_apply(monkeypatch):
    sealed_to(monkeypatch, 74)
    diagnosis = m.diagnosis_by_id("d-h2-authority-of-an-ipv6-literal")
    good = m.judge_diagnosis(diagnosis, m.RunData(record(), proxy_log=[bare(), bracketed()]), fake_ports())
    assert good.differences == [] and good.readings_ours == {"h2.authority.lit6": "unbracketed", "h2.authority.v6only": "bracketed"}
    assert m.judge([good], [], {}, [diagnosis.id]).red == []
    old = m.judge_diagnosis(diagnosis, m.RunData(record(), proxy_log=[bracketed(), named()]), fake_ports())
    assert [d.signature for d in old.differences] == [LIT6_BRACKETED_74, V6ONLY_NAME]
    # the entries of the engine 73 (until_engine 74) do not cover the engine 74: both are red there, and the literal unbracketed is no longer a difference to declare
    known = [e for e in m.read_known()["differences"] if e["cell"] == diagnosis.id]
    assert {e["signature"] for e in known} == {LIT6_UNBRACKETED, V6ONLY_NAME} and all(e["until_engine"] == 74 for e in known)
    assert len(m.judge([old], known, {}, [diagnosis.id], engine=74).red) >= 2
    sealed_to(monkeypatch, 73)
    bad73 = m.judge_diagnosis(diagnosis, m.RunData(record(), proxy_log=[bare(), named()]), fake_ports())
    assert [d.signature for d in bad73.differences] == [LIT6_UNBRACKETED, V6ONLY_NAME]
    assert m.judge([bad73], known, {}, [diagnosis.id], engine=73).red == []


def test_the_diagnosis_runs_once_for_each_platform_and_its_ids_are_what_the_known_file_may_name():
    assert "d-h2-authority-of-an-ipv6-literal" in m.judged_ids() and "d-h2-authority-of-an-ipv6-literal" not in IDS
    for platform in PLATFORMS:
        for total in (1, 3, 8):
            assert [p.diagnostics for p in m.plan_parts(m.cells_catalogue(), total, platform)].count(True) == 1, (platform, total)
    with pytest.raises(KeyError):
        m.diagnosis_by_id("no-such-diagnosis")


@pytest.mark.parametrize("log, signature", [
    ([http_connect("lit6")], None), ([http_connect("lit4")], None), ([http_connect("lit4"), http_connect("lit6")], None),
    ([http_connect("name")], "connect.target ours=name expected=literal"),
    ([http_connect("lit4"), http_connect("name")], "connect.target ours=name expected=literal"),
    ([], "connect.target ours=unmeasured expected=literal"),
    ([http_connect("lit6", port=443)], "connect.target ours=unmeasured expected=literal"),
    ([http_connect("lit6", form="absolute", command="GET")], "connect.target ours=unmeasured expected=literal"),
    ([http_connect(None)], "connect.target ours=unmeasured expected=literal"),
], ids=["literal 6", "literal 4", "both literals", "name", "a name among literals", "no record", "another port", "not a CONNECT", "refused target"])
def test_the_target_of_the_connect_of_the_preconnect_is_an_address_and_an_absent_value_is_red(log, signature):
    found = m.check_connect_target(log, SITE_PORT)
    assert (found.signature if found else None) == signature
    assert found is None or found.unmeasured == signature.endswith("ours=unmeasured expected=literal")
    cell = m.cell_by_id("preconnect-http-proxy")
    ours = ours_preconnect(cell.id)
    differences = m.judge_cell(cell, m.RunData(record(), site_log=ours.site_log, proxy_log=log, dns_log=ours.dns_log, doh_log=ours.doh_log), {cell.ref_family.id: retail_preconnect()}, fake_ports(), lambda a: None).differences
    assert [d.signature for d in differences if d.column == m.CONNECT_COLUMN] == ([signature] if signature else []), "the cell judges the target of the CONNECT with this check, beside the readings of the preconnect"


def test_the_signatures_of_the_known_file_are_the_ones_the_checks_write_and_the_file_names_the_line_of_74():
    entries = {(e["cell"], e["signature"]): e for e in m.read_known()["differences"]}
    h2 = "d-h2-authority-of-an-ipv6-literal"
    written = [(h2, d.signature) for d in m.check_h2_authority([bare(), named()], SITE_PORT, engine=73)] + [("preconnect-http-proxy", m.check_connect_target([http_connect("name")], SITE_PORT).signature)]
    assert written == [(h2, LIT6_UNBRACKETED), (h2, V6ONLY_NAME), ("preconnect-http-proxy", "connect.target ours=name expected=literal")]
    for key in written:
        assert not any(ch.isdigit() for ch in key[1].split("=", 1)[1].split()[0]), "a signature carries no port"
        assert entries[key]["closes"] == "74: E2" and entries[key]["why"].strip(), key
    assert "Http2StreamTunnel.cpp:309-312" in entries[(h2, LIT6_UNBRACKETED)]["why"] and "name" in entries[(h2, V6ONLY_NAME)]["why"]


def test_the_declared_differences_of_e1_are_the_ones_the_columns_write_and_say_the_fact():
    """The engine 73 builds the IPv6 host candidate from the declared prefix and a random identifier (run 48654348789, e1-permission: ``host6=other`` against the public address of retail). The engine 74 gives it the address
    a STUN binding observed, so on an exit with IPv6 and no UDP it has none (run 49106034642, part 6: e1e-permission-no-udp and direct-cli46u), an open defect; the consecutive ports of e1-permission are those of Windows."""
    entries = {}
    for e in m.read_known()["differences"]:
        if e["cell"] in ("e1-permission", "e1e-permission-no-udp", "direct-cli46u"):
            entries.setdefault(e["cell"], {})[e["signature"]] = e
    retail = webrtc([candidate("host", 4, "cli46.lan4"), candidate("host", 6, "cli46.lan6"), candidate("srflx", 4, "rt46.wan4")], [{"family": 4, "protocol": "udp", "matches_host": False}], consecutive=False)
    with_udp = webrtc([candidate("host", 4, "private"), candidate("host", 6, "other"), candidate("srflx", 4, "rt46.wan4"), candidate("srflx", 6, "cli46.lan6"), candidate("srflx", 6, "cli46.lan6")],
                      [{"family": 4, "protocol": "udp", "matches_host": False}] + [{"family": 6, "protocol": "udp", "matches_host": False}] * 2, consecutive=True)
    no_udp_retail = webrtc([candidate("host", 4, "cli46u.lan4"), candidate("host", 6, "cli46u.lan6")], consecutive=False)
    no_udp = webrtc([candidate("host", 4, "private")], consecutive=None)
    for c in (retail, with_udp, no_udp_retail, no_udp):      # each host has a TCP candidate beside the UDP one
        c["candidates"] += [{**h, "protocol": "tcp", "port": 9} for h in c["candidates"] if h["type"] == "host"]
    one, two = (webrtc([{**candidate("host", None, "mdns"), "protocol": kind} for kind in ("udp", "tcp")] * n) for n in (1, 2))
    for cell_id, ours, reference in (("e1-permission", with_udp, retail), ("e1e-permission-no-udp", no_udp, no_udp_retail), ("direct-cli46u", one, two)):
        got, ref = m.readings(record(rtc=ours), dests=[]), m.readings(record(rtc=reference), dests=[])
        written = [d.signature for d in m.compare(got, ref, ref)[0]]
        assert sorted(entries[cell_id]) == sorted(written), "%s: the file declares what the columns write for the measured shape: %s" % (cell_id, written)
        for entry in entries[cell_id].values():
            if cell_id != "e1-permission":
                assert entry["closes"] == "76: the IPv6 address of the exit is observed without UDP too (STUN over TCP)" and entry["why"].startswith("An open defect of ours.") and "until_engine" not in entry
            elif "ports_consecutive" in entry["signature"]:
                assert entry["os"] == "linux" and "until_engine" not in entry and "direct-cli46" in entry["why"] and "not yet found" not in entry["why"]
            else:
                assert entry["closes"] == "74: E1" and entry["until_engine"] == 74 and entry["why"].strip()
    assert entries["e1-permission"]["webrtc.relation.host +host6=other -host6=public"]["why"].count("random identifier") == 1
    assert "webrtc.relation +host6=none -host6=public" not in entries["e1e-permission-no-udp"] and not any(sig.startswith("webrtc.relation +") for e in entries.values() for sig in e), "no entry is of the old column"


def test_the_host_ports_are_compared_on_both_systems_and_only_linux_declares_that_retail_has_them_apart():
    """The relation of the candidates has no family to compare behind an mDNS name; the ports are read from the candidates themselves. On Windows retail's are consecutive, so ours must be."""
    def rtc(*ports: int) -> Dict[str, Any]:
        out = webrtc([candidate("host", None, "mdns") for _ in ports])
        out["candidates"] = [{**c, "port": p} for c, p in zip(out["candidates"], ports)] + [{**candidate("host", None, "mdns"), "protocol": "tcp", "port": 9}]
        return out

    assert [m.host_ports_reading(rtc(*p)) for p in ((61378, 61379), (61380, 61378, 61379), (60280, 33060), (5000, 5002), (5000,), ())] == ["consecutive", "consecutive", "apart", "apart", "one", "one"]
    assert m.host_ports_reading(None) == m.host_ports_reading({**rtc(1, 2), "gathering": "gathering"}) == m.UNMEASURED
    cell = m.cell_by_id("direct-cli46")
    assert [c.id for c in m.cells_catalogue() if "host-ports" in c.checks] == ["direct-cli46"] and m.perimeter(cell, "windows").runs and m.perimeter(cell, "linux").runs
    signature = "webrtc.ports ours=consecutive retail=apart"
    found = lambda mine, theirs: [d.signature for d in m.judge_cell(cell, m.RunData(record(rtc=mine)), {cell.ref_family.id: m.RunData(record(rtc=theirs))}, fake_ports(), lambda a: None).differences if d.column == "webrtc.ports"]      # noqa: E731
    assert found(rtc(1000, 1001), rtc(7, 8)) == [] and found(rtc(1000, 1001), rtc(7, 900)) == [signature] and found(rtc(1000, 1100), rtc(7, 8)) == ["webrtc.ports ours=apart retail=consecutive"]
    reads = {"linux": [signature], "windows": [signature]}      # the retail of the Windows leg is Windows 11 (build 26100): it asks the HTTPS question as ours does, so there is no second difference on Windows
    red = {system: m.judge([result(cell.id, *reads[system])], m.read_known()["differences"], {}, [cell.id], engine=74, system=system).red for system in ("linux", "windows")}
    assert red["linux"] == [] and len(red["windows"]) == 1 and "webrtc.ports" in red["windows"][0], red


def test_each_declared_difference_is_reported_seen_or_not_seen_even_when_the_rest_is_red():
    other = entry(cell="proxy-https-v4first")
    third = entry(cell="proxy-http-v6first", signature="h3.dual ours=no-h3 retail=h3/6")
    fourth = entry(cell="context-b", signature="ctx:dual/tcp.dual ours=ok/4/h2 retail=ok/6/h2")
    fifth = entry(cell="e4-v6off", signature="h3.h3hint ours=h3/6 retail=h3/4")
    results = [result("proxy-http-v4first", SIG, "tcp.lit6 ours=error retail=ok/6/h2"), result("proxy-https-v4first"), result("proxy-http-v6first"),
               result("e4-v6off", "launch ours=failed:GeoTimezoneError retail=ok")]
    skipped = {"proxy-http-v6first": m.Perimeter(True, (m.UDP,), ())}
    verdict = m.judge(results, [entry(), other, third, fourth, fifth], skipped, ["proxy-http-v4first", "proxy-https-v4first", "proxy-http-v6first", "e4-v6off"])
    states = {(k["cell"]): k["status"] for k in verdict.known}
    assert states == {"proxy-http-v4first": "seen", "proxy-https-v4first": "not seen", "proxy-http-v6first": "not judged: the column is of a slot this system cannot read",
                      "context-b": "not judged: the cell did not run in this part or on this system", "e4-v6off": "not judged: the browser of the cell did not launch"}
    assert verdict.red, "the rest is red and the calibration is there all the same"
    text = m.render_markdown({"part": "1/1", "platform": "linux", "red": verdict.red, "diagnosis": {}, "os_perimeter": {}, "cells": {}, "known": verdict.known})
    assert "Declared differences (calibration)" in text and "| proxy-http-v4first |" in text and "| not seen |" in text


def test_the_doh_judges_the_names_of_the_page_and_shows_the_other_names_apart():
    page, ice = "dual.test", m.services.STUN_HOST
    asked = lambda *items: [{"service": "doh", "name": n, "type": t} for n, t in items]      # noqa: E731
    assert {page, "v6only.test", "v4only.test", m.services.HINT_HOST} <= m.PAGE_NAMES and ice not in m.PAGE_NAMES
    today = asked((page, "A"), (page, "AAAA"), (ice, "A"), (ice, "AAAA"))
    assert m.check_doh(today) is None, "the lookup of the STUN name is not the page's and is not judged"
    assert m.doh_names(today) == "dual.test:A+AAAA, stun.test (not a name of the page):A+AAAA"
    assert m.check_doh(asked((page, "A"), (ice, "A"), (ice, "AAAA"))).signature == "doh.types ours=A expected=A+AAAA", "an AAAA of the STUN name is not lent to the page"
    assert m.check_doh(asked((ice, "A"), (ice, "AAAA"))).signature == "doh.types ours=none expected=A+AAAA" and m.doh_names([]) == "none"


def test_retail_that_reaches_a_destination_and_never_over_http3_on_a_network_with_udp_is_a_broken_control():
    for label in ("cli4", "cli6", "cli46"):
        ref = m.Reference(label, "standard")
        good = control_record("6", "6") if label != "cli4" else control_record("error", "4")
        assert m.control_problems({ref.id: good}, [ref]) == [], label
        silent = control_record("6", "6", quic=False) if label != "cli4" else control_record("error", "4", quic=False)
        problems = m.control_problems({ref.id: silent}, [ref])
        assert any("never over HTTP/3 (h3.dual is no-h3)" in p and "prove nothing" in p for p in problems), (label, problems)
    ref = m.Reference("cli46u", "standard")
    assert m.control_problems({ref.id: control_record("6", "6", quic=False)}, [ref]) == [], "cli46u drops UDP: there is no HTTP/3 to reach"
    only_one = control_record("6", "6")
    only_one.record["visits"] = [v for v in only_one.record["visits"] if not (v["dest"] == "lit4" and v["n"] == 2)]
    named = m.control_problems({"cli46/standard": only_one}, [m.Reference("cli46", "standard")])
    assert len(named) == 1 and "lit4" in named[0]


#: The WebRTC and its error that retail 159 wrote on Windows through the SOCKS4 proxy of the lab, which resolves the names (candidate run 49106034642, windows.2, clipx/socks4-v6/standard).
WINDOWS_SOCKS4_RTC = {"candidates": [], "gathering": "new", "get_user_media": None, "permission": False,
                      "relations": {"has_srflx": {"v4": False, "v6": False}, "host_is_public": {"v4": None, "v6": None}, "host_udp_ports_consecutive": None, "srflx_matches_host": []}}
WINDOWS_SOCKS4_ERROR = "webrtc: the gathering did not reach 'complete' before the deadline (last state: new)"
NOT_COMPLETE_COLUMNS = ["webrtc.host", "webrtc.reflexive", "webrtc.relation.host", "webrtc.relation.srflx"]


def socks_control(rtc: Any, *errors: str) -> m.RunData:
    data = control_record("6", "6", quic=False)
    data.record.update(webrtc=copy.deepcopy(rtc), errors=list(errors))
    return data


@pytest.mark.parametrize("kind", ["socks4", "socks5"])
def test_retail_on_windows_through_a_socks_proxy_that_resolves_the_names_starts_no_gathering_and_anything_else_is_a_broken_control(kind):
    ref = m.Reference("clipx", "standard", road=m.road(kind, "v6"))
    problems = lambda data, system="windows", of=ref: m.control_problems({of.id: data}, [of], system=system)      # noqa: E731
    tcp_only = webrtc([candidate("host", None, "mdns", "tcp")])
    assert problems(socks_control(WINDOWS_SOCKS4_RTC, WINDOWS_SOCKS4_ERROR)) == []
    wrong = {"it gathers": (tcp_only,), "complete with no candidate": (webrtc(),), "still gathering": (webrtc(gathering="gathering"), cells.not_complete_error("gathering")),
             "new with a candidate": ({**WINDOWS_SOCKS4_RTC, "candidates": tcp_only["candidates"]}, WINDOWS_SOCKS4_ERROR), "the page said nothing": (cells.webrtc_unmeasured(False),), "no reading": (None,),
             "the script of the page failed": (WINDOWS_SOCKS4_RTC, "webrtc: the page said InvalidStateError", WINDOWS_SOCKS4_ERROR)}
    for what, args in wrong.items():
        found = problems(socks_control(*args))
        assert found and all(p.startswith("the retail run %s: " % ref.id) for p in found), (what, found)


def test_the_control_of_retail_behind_a_socks_proxy_that_resolves_the_names_is_sound_on_windows_with_no_gathering(monkeypatch):
    """The record of candidate run 49106034642 (windows.2), judged on Windows with the arguments the control always had: the old control said its four WebRTC columns were not measured."""
    monkeypatch.setattr(m, "system_name", lambda: "windows")
    ref = m.cell_by_id("proxy-socks4-v6").ref_family
    assert m.control_problems({ref.id: socks_control(WINDOWS_SOCKS4_RTC, WINDOWS_SOCKS4_ERROR)}, [ref]) == []


def test_only_the_webrtc_of_a_run_on_windows_whose_socks_proxy_resolves_the_names_is_read_that_way():
    through = lambda kind, **more: m.Reference("clipx", "standard", road=m.road(kind, "v6") if kind else None, **more)      # noqa: E731
    problems = lambda ref, data, system: m.control_problems({ref.id: data}, [ref], system=system)      # noqa: E731
    new, complete = socks_control(WINDOWS_SOCKS4_RTC, WINDOWS_SOCKS4_ERROR), socks_control(webrtc([candidate("host", None, "mdns", "tcp")]))
    unmeasured = lambda ref: ["the retail run %s: %s was not measured" % (ref.id, column) for column in NOT_COMPLETE_COLUMNS]      # noqa: E731
    by_browser = through("socks4", prefs=(("network.proxy.socks_remote_dns", False),))
    assert problems(through("socks4"), new, "linux") == unmeasured(through("socks4")) and problems(through("socks4"), complete, "linux") == []
    for ref in (through("http"), through("https"), through(None), by_browser):
        assert problems(ref, new, "windows") == unmeasured(ref) and problems(ref, complete, "windows") == [], ref.id
    blind = socks_control(WINDOWS_SOCKS4_RTC, WINDOWS_SOCKS4_ERROR)
    blind.record["visits"] = [{**v, "outcome": m.UNMEASURED, "family": None} if v["dest"] == "dual" else v for v in blind.record["visits"]]
    assert any("tcp.dual was not measured" in p for p in problems(through("socks4"), blind, "windows")), "every other reading of the run is still asked for"
    assert [c.id for c in m.cells_catalogue() for r in (c.ref_family, c.ref_udp) if r is not None and m.socks_proxy_resolves_names(r)] == ["proxy-socks4-v6"]
    assert m.cell_by_id("proxy-socks4-v6").refusal, "the cell asserts a refusal: no WebRTC of ours is compared with that run"


def test_retail_that_reaches_the_ipv6_literal_without_http3_on_a_network_with_udp_is_a_sound_control_and_a_name_without_it_is_not():
    """Firefox never uses an Alt-Svc mapping for an IPv6 literal origin (Firefox 159, FIREFOX_159_0_RELEASE 9a2dc53c369c7ae5172018b35988e1d2ffeff402: netwerk/protocol/http/AlternateServices.cpp:320-322, 467-571, 792-826, 977-1033, nsHttpChannel.cpp:8264): the literal stays on HTTP/2 whatever the network carries, while a name does not."""
    for label in ("cli6", "cli46"):
        ref = m.Reference(label, "standard")
        records = control_record("6", "6")
        records.record["visits"] = [v for v in records.record["visits"] if not (v["dest"] == "lit6" and v["n"] == 2)]
        reading = m.readings(records.record)
        assert reading["tcp.lit6"] == "ok/6/h2" and reading["h3.lit6"] == "no-h3" and reading["h3.dual"] == "h3/6"
        assert m.control_problems({ref.id: records}, [ref]) == [], label
        named = control_record("6", "6")
        named.record["visits"] = [v for v in named.record["visits"] if not (v["dest"] == "dual" and v["n"] == 2)]
        problems = m.control_problems({ref.id: named}, [ref])
        assert len(problems) == 1 and "never over HTTP/3 (h3.dual is no-h3)" in problems[0], (label, problems)


def test_the_report_opens_with_the_line_of_issue_651_for_each_cell():
    cell = {"references": ["cli46/standard"], "status": "RED", "declared_v6": 0, "rows": [{"signature": "zone.timezone ours=Europe/Berlin expected=Europe/Lisbon", "status": "differs"}],
            "readings_ours": {"tcp.dual": "ok/4/h2", "tcp.v6only": "error", "tcp.lit6": "ok/6/h2", "webrtc.reflexive": "srflx/udp/4/public"},
            "readings_retail": {"tcp.dual": "ok/6/h2", "tcp.v6only": "ok/6/h2", "tcp.lit6": "ok/6/h2", "webrtc.reflexive": "rel:srflx/6/udp/matches_host=False|srflx/udp/4/public|srflx/udp/6/public"}}
    report = {"part": "1/3", "platform": "linux", "red": ["x"], "diagnosis": {}, "os_perimeter": {}, "cells": {"direct-cli46": cell, "context-c": {**cell, "rows": [], "declared_v6": None}}}
    rows = m.summary_rows(report)
    assert rows[0] == {"cell": "direct-cli46", "v6 declared (ours vs expected)": "0 vs 1", "tcp.dual": "ok/4/h2 vs ok/6/h2", "tcp.v6only": "error vs ok/6/h2", "tcp.lit6": "ok/6/h2 vs ok/6/h2",
                       "IPv6 srflx": "no vs yes", "zone": "ours=Europe/Berlin expected=Europe/Lisbon"}
    assert rows[1]["v6 declared (ours vs expected)"] == "? vs -" and rows[1]["zone"] == "-"
    text = m.render_markdown(report)
    assert text.index("The line of issue 651") < text.index("- RED") < text.index("| cell | retail reference |")
    assert "| direct-cli46 | 0 vs 1 | ok/4/h2 vs ok/6/h2 | error vs ok/6/h2 | ok/6/h2 vs ok/6/h2 | no vs yes | ours=Europe/Berlin expected=Europe/Lisbon |" in text


def test_the_names_a_run_asked_the_dns_of_the_lab_are_read_in_the_format_of_the_doh_with_the_names_of_the_page_first():
    page, ice = "dual.test", m.services.STUN_HOST
    asked = lambda *items: [{"name": n, "type": t, "family": 4, "client": "cli46", "ns": "x", "transport": "udp"} for n, t in items]      # noqa: E731
    log = asked((ice, "A"), (page, "HTTPS"), (page, "AAAA"), (page, "A"), (ice, "AAAA"), (page, "A"))
    assert m.dns_names(log) == "dual.test:A+AAAA+HTTPS, stun.test (not a name of the page):A+AAAA", "the page first, the others marked, the types sorted"
    assert m.dns_names([]) == "none" and m.dns_names(asked((page, "PTR"))) == "none"
    assert m.dns_names(asked((m.services.HINT_HOST, "HTTPS"))) == "%s:HTTPS" % m.services.HINT_HOST
    assert m.dns_queries(log) == [[ice, "A"], [page, "HTTPS"], [page, "AAAA"], [page, "A"], [ice, "AAAA"]], "the order they arrived, a pair once"


def test_the_types_that_are_not_a_aaaa_or_https_are_counted_apart_and_never_named():
    page = "dual.test"
    log = [{"name": page, "type": t} for t in ("A", "PTR", "SOA", "PTR", "TYPE99", "HTTPS")] + [{"name": "other.test", "type": "TXT"}, {"name": "no-type.test"}]
    assert m.dns_other_types(log) == "PTR:2, SOA:1, TXT:1, TYPE99:1"
    assert m.dns_names(log) == "dual.test:A+HTTPS", "a name asked only a type of the others is not listed with them"
    assert m.dns_other_types([{"name": page, "type": "A"}]) == "none"
    assert [p[1] for p in m.dns_queries(log)] == ["A", "PTR", "SOA", "TYPE99", "HTTPS", "TXT"], "the pairs of the diagnosis hold every type"
    assert m.dns_report(log) == {"dns.names": "dual.test:A+HTTPS", "dns.other_types": "PTR:2, SOA:1, TXT:1, TYPE99:1"}


def test_the_dns_names_are_in_the_readings_of_ours_and_the_report_and_never_in_the_comparison():
    cell = m.cell_by_id("direct-cli46")
    refs = refs_for(cell, standard_record())
    zone_of = {m.address_seen("cli46", 6): "Europe/Lisbon"}.get
    quiet = m.judge_cell(cell, run(standard_record(), declared(1)), refs, fake_ports(), zone_of)
    asked = [{"name": "dual.test", "type": t} for t in ("A", "AAAA", "HTTPS")] + [{"name": "dual.test", "type": "PTR"}]
    loud = m.judge_cell(cell, run(standard_record(), declared(1), dns_log=asked + lab_rows(standard_record())), refs, fake_ports(), zone_of)
    assert quiet.differences == loud.differences == [] and quiet.reference_problems == loud.reference_problems == []
    assert quiet.readings_ours["dns.names"] == "h3hint.test:A+AAAA" and quiet.readings_ours["dns.other_types"] == "none", "a run that reached h3hint asked its address records: no question at all would be https_rr not measured"
    assert loud.readings_ours["dns.names"] == "dual.test:A+AAAA+HTTPS, h3hint.test:A+AAAA" and loud.readings_ours["dns.other_types"] == "PTR:1"
    assert not any(k.startswith("dns.") for k in loud.readings_retail), "retail's readings are the columns; the names are only shown"
    other = [{"name": "dual.test", "type": "A"}] + lab_rows(standard_record())
    assert m.judge_cell(cell, run(standard_record(), declared(1), dns_log=other), refs, fake_ports(), zone_of).differences == [], "a difference only in dns.names is not a difference"
    # the DoH cell: the names of the DNS do not enter its check either
    socks = m.cell_by_id("proxy-socks5-both-v6first")
    connect = [{"command": "CONNECT", "port": SITE_PORT, "atyp": 4, "outcome": "ok"}]
    echo = [{"service": "echo", "family": 6, "host": "icanhazip.com"}]
    doh = [{"service": "doh", "type": "A", "name": "dual.test"}, {"service": "doh", "type": "AAAA", "name": "dual.test"}] + lab_rows(standard_record())
    base = dict(proxy_log=connect, echo_log=echo, doh_log=doh)
    refs_socks = {"cli46/standard": run(standard_record())}
    judged = lambda log: m.judge_cell(socks, run(standard_record(), declared(1), dns_log=log, **base), refs_socks, fake_ports(), lambda a: None).differences      # noqa: E731
    assert judged([]) == judged(asked) == []
    text = m.render_markdown({"part": "1/1", "platform": "linux", "red": [], "diagnosis": {}, "os_perimeter": {},
                              "cells": {"direct-cli46": {"references": [], "status": "same", "rows": [], "readings_ours": loud.readings_ours, "readings_retail": {}, "declared_v6": 1}}})
    assert "Names our browser asked the lab's DNS (reported, never judged)" in text and "| direct-cli46 | dual.test:A+AAAA+HTTPS, h3hint.test:A+AAAA | PTR:1 |" in text
    assert m.RunData(standard_record()).dns_log == [], "a run that has no record of the DNS has no query"


def test_a_road_with_no_udp_is_not_judged_on_the_srflx_relation_against_a_reference_that_has_udp():
    """The relation of the server-reflexive candidates is read against the reference of the UDP: on a road with no UDP (the reference of the UDP is cli46u) ours and retail both have no server-reflexive
    candidate, while the reference of the families (cli4, which carries UDP) has one. Read against that one, the column said ``+srflx4=no -srflx4=yes`` for a road that is its own reference."""
    udp_less = record(rtc=webrtc([candidate("host", None, "mdns")]))
    with_udp = record(rtc=webrtc([candidate("host", None, "mdns"), candidate("srflx", 4, "rt4.wan4")], [{"family": 4, "protocol": "udp", "matches_host": False}]))
    ours, family_ref, udp_ref = (m.readings(r, dests=[]) for r in (udp_less, with_udp, udp_less))
    assert m.compare(ours, family_ref, udp_ref) == ([], []), "the road agrees with the reference that carries what the road carries"
    assert [d.signature for d in m.compare(ours, family_ref, family_ref)[0]] == ["webrtc.reflexive +none -rel:srflx/4/udp/matches_host=False -srflx/udp/4/public", "webrtc.relation.srflx +srflx4=no -srflx4=yes"]


def test_the_host_relation_is_read_against_the_reference_of_the_families_and_the_srflx_one_against_the_udp_one():
    host_other, host_public = record(rtc=webrtc([candidate("host", 6, "other")])), record(rtc=webrtc([candidate("host", 6, "cli46.lan6")]))
    ours, same, different = (m.readings(r, dests=[]) for r in (host_other, host_other, host_public))
    assert [d.signature for d in m.compare(ours, same, different)[0]] == [], "the reference of the UDP does not judge the host candidates"
    assert [d.signature for d in m.compare(ours, different, same)[0]] == ["webrtc.relation.host +host6=other -host6=public"], "the reference of the families does"
    no_srflx, srflx = (m.readings(record(rtc=webrtc([candidate("host", 6, "other")] + extra)), dests=[]) for extra in ([], [candidate("srflx", 6, "px.wan6")]))
    assert [d.column for d in m.compare(no_srflx, no_srflx, srflx)[0]] == ["webrtc.reflexive", "webrtc.relation.srflx"], "the reference of the UDP judges the server-reflexive candidates"
    assert m.compare(no_srflx, srflx, no_srflx)[0] == [], "the reference of the families does not"


def test_the_exits_with_only_ipv6_declare_what_run_48654348789_read_and_name_the_line_that_closes_them():
    """Behind a proxy whose exit has only IPv6 the DoH is reached by its name, which the exit resolves (the engine 75; before it the one IPv4 address of the bootstrap was out of reach and nothing resolved,
    whatever the UDP mode, behind SOCKS5, HTTP and HTTPS alike): the cells of those exits declare nothing of it, and the proof that it is closed is the candidate with the engine 75, where those cells read what retail reads.
    The five cells use the proxy of the launch: when the exit of the launch has no IPv4 the core declares the network of the machine with ``v4=none``, so the machine has no private IPv4 address and its host candidates
    are the ones of a retail home that has only IPv6: no entry is left in any of them. A proxy of a context on an exit with only IPv6 (the private IPv4 address of the seed stays) is measured by no cell today and belongs to the engine 76."""
    closes_host = "a machine declared with a private IPv4 address on an exit that has only IPv6"
    declared: Dict[str, Dict[str, str]] = {}
    for e in m.read_known()["differences"]:
        if "os" not in e:      # the entries that hold on both systems; those of one system (os) are the exact set of test_the_entries_of_the_file_that_name_an_os_are_ones_the_system_runs_and_write_the_difference_the_comparison_writes
            declared.setdefault(e["cell"], {})[e["signature"]] = e["closes"]
    v6_cells = ("proxy-socks5-both-v6", "proxy-socks5-none-v6", "proxy-socks5-v4-v6", "proxy-http-v6", "proxy-https-v6")
    for cell in v6_cells:      # the DoH is reached by its name, which the exit resolves (the engine 75), and the launch declares v4=none on an exit with no IPv4: nothing is declared, so every column of these cells is the retail's
        assert declared.get(cell, {}) == {}, (cell, declared.get(cell))
    assert not [(e["cell"], e["signature"]) for e in m.read_known()["differences"] if closes_host in e["closes"]], "no entry of any cell names a machine declared with a private IPv4 address on an exit that has only IPv6 as the line that closes it"
    assert not [(e["cell"], e["signature"]) for e in m.read_known()["differences"] if "bootstrap" in e["closes"] or "DoH" in e["closes"]], "no entry of any cell names the bootstrap of the DoH as the line that closes it"
    assert "proxy-socks5-extra-v4" not in declared      # the lookup of the engine is not limited to IPv4 (the engine 75): the cell of an exit with only IPv4 asks A and AAAA, and nothing is declared there
    for cell, sigs in declared.items():
        for sig, closes in sigs.items():
            assert not (sig.startswith("tcp.h3hint") and re.search(r"/h\d", sig)), (cell, sig, "the protocol of the first visit to a destination with an HTTPS record is a reading, never in a signature")
            assert not sig.startswith("https_rr."), (cell, sig, "the HTTPS record is asked behind every SOCKS road as retail asks it; where only one system differs (os) the entry is named for that system, and so is the one of an HTTP or an HTTPS proxy before the engine 75")
    assert not [cell for cell, sigs in declared.items() if cell.startswith(("proxy-http-", "proxy-https-")) and any(sig.startswith("https_rr.") for sig in sigs)], "the entries of the HTTPS question behind an HTTP or an HTTPS proxy name their system"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the address types asked of the names of the page

DOH_ENTRY = "doh.types ours=A expected=A+AAAA"
PRE_DNS_ENTRY = "preconnect.dns ours=A expected=A+AAAA"
LOOKUP_CLOSES = "75: the lookup of the engine is not limited to IPv4 when the exit has no IPv6 (StealthLookupFamily, StealthSessionResolver.cpp)"


def socks_cells_of_an_exit_with_only_ipv4(check: str) -> List[str]:
    """The cells whose browser resolves the names (a SOCKS road) and whose exit has no IPv6: the policy ``v4`` (the core declares ``v6=0``) or a road that carries no IPv6 (SOCKS4)."""
    return sorted(c.id for c in m.cells_catalogue() if check in c.checks and c.road is not None and c.road.kind in (proxies.SOCKS4, proxies.SOCKS5) and (c.road.policy == "v4" or not c.road.carries_v6))


def test_a_socks_cell_expects_a_and_aaaa_of_each_name_whatever_the_exit_declares():
    """Windows retail with only IPv4 asked A and AAAA for a name with an A record (run 49156100056) and the DoH of Firefox skips the AAAA only with ``network.dns.disableIPv6`` (``netwerk/dns/TRRQuery.cpp:129``): the
    expectation does not follow the declaration of the session."""
    cell = m.cell_by_id("proxy-socks5-both-v6first")
    rec = standard_record()
    connect = [{"command": "CONNECT", "port": SITE_PORT, "atyp": 4, "outcome": "ok"}]
    echo = [{"service": "echo", "family": 6, "host": "icanhazip.com"}]
    refs = {"cli46/standard": run(copy.deepcopy(rec))}

    def columns(v6: int, types: Sequence[str]) -> List[str]:
        doh = lab_rows(rec, types)
        return [d.signature for d in m.judge_cell(cell, run(rec, declared(v6), proxy_log=connect, echo_log=echo, doh_log=doh), refs, fake_ports(), lambda a: None).differences if d.column == "doh.types"]

    assert columns(1, ("A", "AAAA")) == [] and columns(0, ("A", "AAAA")) == [], "A and AAAA is what retail asks, declared or not"
    assert columns(0, ("A",)) == [DOH_ENTRY], "A only is a difference with v6=0 too"
    assert columns(1, ("A",)) == [DOH_ENTRY]


DOH_CELLS_OF_AN_EXIT_WITH_ONLY_IPV4 = ["proxy-socks4-v4", "proxy-socks4-v4first", "proxy-socks4-v6first", "proxy-socks5-both-v4", "proxy-socks5-extra-v4", "proxy-socks5-none-v4", "proxy-socks5-strict-v4", "proxy-socks5-v4-v4"]
PRE_CELLS_OF_AN_EXIT_WITH_ONLY_IPV4 = ["preconnect-socks4-proxy", "preconnect-socks4-proxy-plain"]


def test_the_lookup_limited_to_ipv4_is_declared_nowhere_since_the_engine_asks_a_and_aaaa_whatever_the_exit():
    """The engine 75 does not limit the lookup of a context to IPv4 when its exit has no IPv6 (it asks A and AAAA, and refuses the IPv6 address when it connects): the entries that declared the A-only lookup in the
    cells of an exit with only IPv4 are gone, and those cells are the ones that would still show it."""
    known = m.read_known()["differences"]
    assert sorted(DOH_CELLS_OF_AN_EXIT_WITH_ONLY_IPV4) == socks_cells_of_an_exit_with_only_ipv4("doh"), "the cells that were declared are still the cells of an exit with only IPv4 that read the types of the DoH"
    assert sorted(PRE_CELLS_OF_AN_EXIT_WITH_ONLY_IPV4) == socks_cells_of_an_exit_with_only_ipv4("preconnect")
    assert not [e for e in known if e["signature"] in (DOH_ENTRY, PRE_DNS_ENTRY)], "nothing declares an A-only lookup"
    assert not [e for e in known if e["signature"].startswith("doh.types ours=A+AAAA expected=A")], "nor one that said retail asks A only: it asks A and AAAA"
    assert not [e for e in known if e["signature"].startswith("doh.types")], "the three exits with only IPv6 declare nothing either: the DoH is reached by its name, which the exit resolves, and the types are asked as retail asks them"
    assert not [e for e in known if e["signature"].startswith("preconnect.dns")], "behind an HTTP or an HTTPS proxy the proxy resolves, and behind SOCKS the lookup asks both: no entry"


@pytest.mark.parametrize("cell_id, signature", [(c, DOH_ENTRY) for c in ("proxy-socks5-both-v4", "proxy-socks4-v4first")] + [(c, PRE_DNS_ENTRY) for c in ("preconnect-socks4-proxy", "preconnect-socks4-proxy-plain")])
@pytest.mark.parametrize("engine", [74, 75])
def test_a_cell_of_an_exit_with_only_ipv4_that_still_asks_a_only_is_red_at_every_engine_and_one_that_asks_both_is_green(cell_id, signature, engine):
    known = m.read_known()["differences"]
    assert not [e for e in known if (e["cell"], e["signature"]) == (cell_id, signature)]
    red = m.judge([result(cell_id, signature)], known, {}, [cell_id], engine=engine, system="linux").red
    assert len(red) == 1 and signature in red[0] and "[differs]" in red[0], red
    assert m.judge([result(cell_id)], known, {}, [cell_id], engine=engine, system="linux").red == [], "A and AAAA is what retail asks: nothing is red"


@pytest.mark.parametrize("cell_id", ["proxy-socks5-both-v6first", "proxy-socks5-both-v4first", "proxy-socks5-v4-v6first", "proxy-socks5-none-v6first"])
def test_the_same_lookup_in_a_cell_with_ipv6_is_red_and_nothing_declares_it(cell_id):
    known = m.read_known()["differences"]
    assert cell_id not in socks_cells_of_an_exit_with_only_ipv4("doh") and not [e for e in known if e["cell"] == cell_id and e["signature"] == DOH_ENTRY]
    red = m.judge([result(cell_id, DOH_ENTRY)], [e for e in known if e["cell"] != cell_id], {}, [cell_id], engine=74, system="linux").red
    assert len(red) == 1 and DOH_ENTRY in red[0] and "[differs]" in red[0], red


def test_the_windows_control_that_asks_only_a_is_red_and_the_one_that_asks_both_is_the_control():
    """Where Windows retail stands against a SOCKS cell it must itself ask A and AAAA for the names that have an A record; a retail that asks A only is not the control the expectation stands on."""
    cell = m.cell_by_id("proxy-socks5-both-v4first")
    rec = standard_record()
    doh = lab_rows(rec)

    def problems(types: Sequence[str]) -> List[str]:
        refs = {"cli46/standard": run(copy.deepcopy(rec), dns_log=lab_rows(rec, types))}
        return m.judge_cell(cell, run(rec, declared(1), proxy_log=[{"command": "CONNECT", "port": SITE_PORT, "atyp": 4, "outcome": "ok"}], echo_log=[{"service": "echo", "family": 4, "host": "icanhazip.com"}], doh_log=doh),
                            refs, fake_ports(), lambda a: None).reference_problems

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(m, "system_name", lambda: "windows")
        assert problems(("A", "AAAA")) == []
        only_a = problems(("A",))
        assert len(only_a) == 1 and "asked the lab's DNS for" in only_a[0] and "A+AAAA" in only_a[0] and "h3hint.test:A and" in only_a[0], only_a
        assert any("asked the lab's DNS for no name of the page" in p for p in problems(())), "a retail run that asked no name of the page is not a control either"
        patch.setattr(m, "system_name", lambda: "linux")
        assert problems(("A",)) == [], "the glibc resolver of Linux retail asks by another rule: nothing is read from it"


def test_the_windows_control_of_the_preconnect_that_asks_only_a_is_red_behind_socks_and_not_read_behind_the_others():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(m, "system_name", lambda: "windows")
        for cell_id in ("preconnect-socks5-proxy", "preconnect-socks5-proxy-plain"):
            plain = cell_id.endswith("-plain")
            cell = m.cell_by_id(cell_id)
            for dns, bad in ((("A", "AAAA", "HTTPS"), False), (("A", "HTTPS"), True)):
                found = m.judge_cell(cell, ours_preconnect(cell_id), references_of_the_part(cell, retail_preconnect(plain, dns=dns)), fake_ports(), lambda a: None).reference_problems
                assert bool(found) is bad and (not bad or ("pre.test" in found[0] and "A+AAAA" in found[0])), (cell_id, dns, found)
        for cell_id in ("preconnect-http-proxy", "preconnect-https-proxy"):
            cell = m.cell_by_id(cell_id)
            found = m.judge_cell(cell, ours_preconnect(cell_id), references_of_the_part(cell, retail_preconnect(dns=("A", "HTTPS"))), fake_ports(), lambda a: None).reference_problems
            assert found == [], "behind an HTTP or an HTTPS proxy the proxy resolves: the browser's own lookup is not read"


def test_behind_an_http_or_an_https_proxy_the_types_of_the_preconnect_are_still_read_against_retail():
    for cell_id in ("preconnect-http-proxy", "preconnect-https-proxy", "preconnect-http-proxy-plain", "preconnect-https-proxy-plain"):
        plain = cell_id.endswith("-plain")
        assert judged(cell_id, ours_preconnect(cell_id, dns=("A", "HTTPS")), retail_preconnect(plain)) == ["preconnect.dns ours=A retail=A+AAAA"], cell_id
        assert judged(cell_id, ours_preconnect(cell_id, dns=("A", "HTTPS")), retail_preconnect(plain, dns=("A", "HTTPS"))) == [], cell_id


# ---------------------------------------------------------------------------------------------------------------------------------------------- the HTTPS question of the plain preconnect behind SOCKS

HTTPS_PRE = "https_rr.pre ours=no retail=yes"
HTTPS_PRE_WINDOWS = "https_rr.pre ours=yes retail=no"


def test_the_https_question_of_the_plain_preconnect_behind_socks_is_declared_with_its_cause_ours_asks_it_on_windows_behind_socks5_and_nowhere_behind_socks4():
    """SOCKS5: the core turns the DNS prefetch of the channel on behind a proxy, ours asks the HTTPS record and the retail of the Windows leg (Windows 11, build 26100, ``IsWin11OrLater``) asks it too: nothing is declared; SOCKS4:
    the strategy of the channel is the one of the origin from the engine 75 (the browser resolves), ours asks the record as retail does, and the cells run on Linux only: nothing is declared."""
    entries = {(e["cell"], e["signature"]): e for e in m.read_known()["differences"]}
    assert ("preconnect-socks5-proxy-plain", HTTPS_PRE) not in entries, "ours asks the question behind SOCKS5 now: the Linux entry is gone, nobody declares ours=no there"
    for cell_id in ("preconnect-socks5-proxy", "preconnect-socks5-proxy-plain"):
        assert (cell_id, HTTPS_PRE_WINDOWS) not in entries, "the retail of the Windows leg (Windows 11, build 26100) asks the HTTPS question ours asks: nobody declares ours=yes retail=no on Windows"
    assert not [e for e in entries.values() if e["cell"].startswith("preconnect-socks4-") and e["signature"].startswith("https_rr.")], "behind SOCKS4 ours asks the HTTPS record as retail does: nothing is declared"
    assert m.perimeter(m.cell_by_id("preconnect-socks5-proxy-plain"), "windows").runs, "the cell runs on Windows, where the reading is the retail's: no entry names that system"
    assert not any(m.perimeter(m.cell_by_id(c), "windows").runs for c in ("preconnect-socks4-proxy", "preconnect-socks4-proxy-plain")), "the SOCKS4 cells run on Linux only: no entry of Windows is needed or possible for them"


def test_the_plain_https_question_of_socks5_is_red_when_it_goes_and_the_cell_of_a_system_without_the_entry_is_red_when_it_shows_it():
    cell_id, signature = "preconnect-socks5-proxy-plain", HTTPS_PRE_WINDOWS
    known = m.read_known()["differences"]
    assert not [e for e in known if e["cell"] == cell_id], "nothing is declared for the plain preconnect behind SOCKS5 on either system"
    for system in ("windows", "linux"):
        for engine in (74, 75):
            shown = m.judge([result(cell_id, signature)], known, {}, [cell_id], engine=engine, system=system).red
            assert len(shown) == 1 and signature in shown[0] and "[differs]" in shown[0], (system, engine, shown)
            assert m.judge([result(cell_id)], known, {}, [cell_id], engine=engine, system=system).red == [], "a cell that reads what retail reads is green"


@pytest.mark.parametrize("cell_id", ["preconnect-socks4-proxy", "preconnect-socks4-proxy-plain"])
@pytest.mark.parametrize("engine", [74, 75])
def test_the_https_question_the_plain_or_the_tls_preconnect_does_not_ask_behind_socks4_is_red_at_every_engine(cell_id, engine):
    known = m.read_known()["differences"]
    red = m.judge([result(cell_id, HTTPS_PRE)], known, {}, [cell_id], engine=engine, system="linux").red
    assert len(red) == 1 and HTTPS_PRE in red[0] and "[differs]" in red[0], red
    assert m.judge([result(cell_id)], known, {}, [cell_id], engine=engine, system="linux").red == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- the STUN server of each server-reflexive candidate

def srflx_at(address_class: str, port: int = 50000, family: int = 6, kind: str = "srflx") -> Dict[str, Any]:
    return {**candidate(kind, family, address_class), "port": port}


def answered(via: str, mapped: str, port: int = 50000) -> Dict[str, Any]:
    """A record of the lab's STUN: the ICE server of the page the request reached, the source port, the class of the address it reported back."""
    return {"service": "stun", "family": 6, "client": "cli6", "ns": "x", "via": via, "port": port, "mapped": mapped}


def test_each_srflx_candidate_reads_the_stun_servers_that_answered_it():
    wan = "rt6.wan6"
    retail = record(rtc=webrtc([candidate("host", 6, "cli6.lan6"), srflx_at(wan), srflx_at(wan)]))
    both = [answered("lit6", wan), answered("name", wan)]
    assert m.stun_sources(retail, both) == "srflx/udp/6/rt6.wan6<-lit6+name|srflx/udp/6/rt6.wan6<-lit6+name", "two candidates of the same class and port, each read with the two servers that answered"
    ours = record(rtc=webrtc([candidate("host", 6, "cli6.lan6"), srflx_at(wan)]))
    assert m.stun_sources(ours, [answered("lit6", wan)]) == "srflx/udp/6/rt6.wan6<-lit6"
    assert m.stun_sources(ours, [answered("lit6", wan), answered("lit6", wan)]) == "srflx/udp/6/rt6.wan6<-lit6", "the same server twice is named once"


def test_a_run_with_no_srflx_candidate_reads_none_and_a_candidate_with_no_answer_reads_a_question_mark():
    assert m.stun_sources(record(rtc=webrtc([candidate("host", 6, "cli6.lan6")])), [answered("lit6", "rt6.wan6")]) == "none"
    assert m.stun_sources(record(rtc=None), []) == "none" and m.stun_sources(record(), []) == "none"
    assert m.stun_sources(record(rtc=webrtc([srflx_at("rt6.wan6", kind="relay")])), [answered("name", "rt6.wan6")]) == "none", "only the server-reflexive candidates are read"
    lone = record(rtc=webrtc([srflx_at("rt6.wan6"), srflx_at("rt4.wan4", family=4)]))
    assert m.stun_sources(lone, []) == "srflx/udp/6/rt6.wan6<-?|srflx/udp/4/rt4.wan4<-?"
    assert m.stun_sources(lone, [answered("lit4", "rt4.wan4")]) == "srflx/udp/6/rt6.wan6<-?|srflx/udp/4/rt4.wan4<-lit4", "an answer is attributed by its class: the other candidate keeps its question mark"


def test_an_answer_of_another_port_is_not_attributed_to_a_candidate():
    ours = record(rtc=webrtc([srflx_at("rt6.wan6", port=50000)]))
    assert m.stun_sources(ours, [answered("name", "rt6.wan6", port=50001)]) == "srflx/udp/6/rt6.wan6<-?"
    assert m.stun_sources(ours, [answered("name", "rt6.wan6", port=50001), answered("lit6", "rt6.wan6", port=50000)]) == "srflx/udp/6/rt6.wan6<-lit6"
    assert m.stun_sources(ours, [answered("name", "rt4.wan4", port=50000)]) == "srflx/udp/6/rt6.wan6<-?", "another class is not the candidate's answer either"


def test_the_stun_server_of_a_candidate_is_reported_and_never_compared():
    cell = m.cell_by_id("direct-cli46")
    rec = standard_record()
    rec["webrtc"] = webrtc([candidate("host", 6, "cli46.lan6"), srflx_at("rt46.wan6"), srflx_at("rt46.wan6")])
    refs = refs_for(cell, rec)
    zone_of = {m.address_seen("cli46", 6): "Europe/Lisbon"}.get
    plain = m.judge_cell(cell, run(copy.deepcopy(rec), declared(1)), refs, fake_ports(), zone_of)
    loud = m.judge_cell(cell, run(copy.deepcopy(rec), declared(1), stun_log=[answered("lit6", "rt46.wan6")]), refs, fake_ports(), zone_of)
    assert plain.differences == loud.differences == [] and plain.readings_ours == loud.readings_ours and plain.readings_retail == loud.readings_retail, "a run that differs only in the server of the candidates differs in nothing"
    assert not any("stun" in key for key in list(loud.readings_ours) + list(loud.readings_retail)), "the server of a candidate is no reading"
    assert m.judge([plain], [], {}, ["direct-cli46"]).red == m.judge([loud], [], {}, ["direct-cli46"]).red == []
    retail_runs = {r.id: run(copy.deepcopy(rec), stun_log=[answered("lit6", "rt46.wan6"), answered("name", "rt46.wan6")]) for r in cell.references}
    reported = m.stun_report(cell, run(copy.deepcopy(rec), declared(1), stun_log=[answered("lit6", "rt46.wan6")]), retail_runs)
    assert reported == {"ours": "srflx/udp/6/rt46.wan6<-lit6|srflx/udp/6/rt46.wan6<-lit6", "retail": "srflx/udp/6/rt46.wan6<-lit6+name|srflx/udp/6/rt46.wan6<-lit6+name"}
    assert m.stun_report(cell, run(record(rtc=None)), retail_runs) is None, "a cell that has no WebRTC has nothing to report"
    assert m.RunData(standard_record()).stun_log == []


def test_the_stun_servers_are_a_table_of_the_report_and_wired_in_the_executor_of_the_matrix():
    entry = {"references": [], "status": "same", "rows": [], "readings_ours": {}, "readings_retail": {}, "declared_v6": 1,
             "webrtc.stun": {"ours": "srflx/udp/6/rt6.wan6<-lit6", "retail": "srflx/udp/6/rt6.wan6<-lit6+name|srflx/udp/6/rt6.wan6<-lit6+name"}}
    text = m.render_markdown({"part": "1/1", "platform": "linux", "red": [], "diagnosis": {}, "os_perimeter": {}, "cells": {"direct-cli46": entry, "other": {**entry, "webrtc.stun": None}}})
    assert "STUN server of each server-reflexive candidate (reported, never judged)" in text
    assert "| direct-cli46 | srflx/udp/6/rt6.wan6<-lit6 | srflx/udp/6/rt6.wan6<-lit6+name\\|srflx/udp/6/rt6.wan6<-lit6+name |" in text and "| other |" not in text.split("STUN server of each")[1]
    quiet = m.render_markdown({"part": "1/1", "platform": "linux", "red": [], "diagnosis": {}, "os_perimeter": {}, "cells": {"direct-cli46": {**entry, "webrtc.stun": None}}})
    assert "STUN server of each" not in quiet
    source = (HERE / "test_dualstack_matrix_e2e.py").read_text(encoding="utf-8")
    assert "slices = matrix.slices_of(" in source and "**slices)" in source, "the executor hands the slices of the servers' records of the run (the STUN's included) to RunData"
    stun = {"service": "stun", "family": 4, "via": "name", "port": 50000, "mapped": "rt6.wan6"}
    assert m.slices_of([{"service": "site"}, stun, {"service": "echo"}], [], set())["stun_log"] == [stun], "the slice of the STUN is the records of the service stun"
    assert '"webrtc.stun": matrix.stun_report(' in source, "the cell entry of the JSON report carries webrtc.stun"


def test_the_doh_report_shows_the_https_record_asked_for_a_name_and_for_a_name_of_the_service_binding():
    hint, port = m.services.HINT_HOST, 8443
    asked = lambda *items: [{"service": "doh", "name": n, "type": t} for n, t in items]      # noqa: E731
    shown = m.doh_names(asked((hint, "A"), (hint, "HTTPS"), ("_%d._https.dual.test" % port, "HTTPS")))
    assert shown == "%s:A+HTTPS, _%d._https.dual.test (not a name of the page):HTTPS" % (hint, port), "the report of the DoH shows the HTTPS question, the service binding name included"
    assert m.doh_names(asked((hint, "A"), (hint, "AAAA"))) == "%s:A+AAAA" % hint and m.doh_names(asked((hint, "TXT"))) == "none"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the references against the exit of the cell

def _measuring_test_exists(node: str) -> bool:
    path, _, name = node.partition("::")
    file = Path(__file__).resolve().parent.parent / path
    return file.is_file() and re.search(r"^def %s\(" % re.escape(name), file.read_text(encoding="utf-8"), re.M) is not None


def test_the_exit_a_cell_declares_is_read_from_the_cell_and_never_from_its_references():
    expected = {"direct-cli4": (4,), "direct-cli6": (6,), "direct-cli46u": (4, 6), "e4-v6off": (4,), "e4-sym": (4, 6), "proxy-http-v4": (4,), "proxy-https-v6": (6,), "proxy-socks5-both-v6first": (4, 6),
                "proxy-socks4-v4first": (4,), "proxy-socks4-v6first": (4,), "proxy-socks4-v6": (), "context-a": (4,), "context-b": (4, 6)}
    assert {cell_id: m.exit_families(m.cell_by_id(cell_id)) for cell_id in expected} == expected


def test_every_reference_of_a_cell_is_retail_run_directly_at_the_families_of_its_exit_or_its_exception_is_declared():
    problems, unused = m.uncovered_reference_deviations(m.cells_catalogue())
    assert not problems, "references that are not retail run directly at the families of the exit of their cell:\n  " + "\n  ".join(problems)
    assert not unused, "exceptions that no cell needs any more (remove them): " + ", ".join("%s: %s" % (e.slot, e.why[:40]) for e in unused)
    for e in m.REFERENCE_EXCEPTIONS:
        assert e.why and e.measured_by and all(_measuring_test_exists(node) for node in e.measured_by), "an exception names its why and tests that exist: %s" % (e.measured_by,)


def test_the_exceptions_of_the_references_are_the_socks4_control_and_the_udp_reference_of_the_exits_with_one_family():
    by_slot = {slot: sorted(c.id for c in m.cells_catalogue() if slot in {s for s, _ in m.reference_deviations(c)}) for slot in ("ref_family", "ref_udp")}
    assert by_slot["ref_family"] == ["proxy-socks4-v6"]
    assert by_slot["ref_udp"] == sorted(["proxy-http-v4", "proxy-http-v6", "proxy-https-v4", "proxy-https-v6", "proxy-socks5-v4-v6", "proxy-socks5-none-v4", "proxy-socks5-none-v6", "proxy-socks4-v4",
                                         "proxy-socks4-v6first", "proxy-socks4-v4first", "proxy-socks5-extra-v4", "socks5-names-only", "http-names-only", "names-only-literal", "names-only-h3-direct-home"]), "the cells whose reference of the UDP is cli46u at an exit with one family"
    assert {c.ref_udp.net for c in m.cells_catalogue() if c.ref_udp is not None and "ref_udp" in {s for s, _ in m.reference_deviations(c)}} == {"cli46u"}


def test_a_reference_through_a_proxy_or_in_a_network_of_other_families_is_refused_and_an_exception_nobody_needs_is_too():
    import dataclasses

    through_proxy = dataclasses.replace(m.cell_by_id("direct-cli4"), id="fake-through-proxy", ref_family=m.Reference("clipx", "standard", road=m.road(proxies.HTTP, proxies.V4)))
    other_families = dataclasses.replace(m.cell_by_id("direct-cli4"), id="fake-other-families", ref_family=m.Reference("cli46", "standard"))
    problems, unused = m.uncovered_reference_deviations([through_proxy, other_families])
    assert len(problems) == 2 and "cell fake-through-proxy, ref_family" in problems[0] and "through the proxy http-v4" in problems[0] and "tests/_dualstack_matrix.py" in problems[0]
    assert "cell fake-other-families, ref_family" in problems[1] and "cli46/standard runs in cli46, which has IPv4+6, and the cell declares an exit with IPv4" in problems[1]
    assert len(unused) == len(m.REFERENCE_EXCEPTIONS), "no exception of the table covers these cells"
    clean, _ = m.uncovered_reference_deviations([m.cell_by_id("direct-cli4")])
    assert clean == []
    useless = m.ReferenceException("ref_family", lambda cell: True, "nothing", ())
    assert m.uncovered_reference_deviations([m.cell_by_id("direct-cli4")], (useless,)) == ([], [useless])
    only_udp = dataclasses.replace(m.cell_by_id("proxy-http-v4"), id="fake-udp", ref_udp=m.Reference("cli46u", "standard"))
    assert m.uncovered_reference_deviations([only_udp])[0] == [], "the reference of the UDP of an exit with one family is declared"
    dual_exit = dataclasses.replace(m.cell_by_id("proxy-http-v6first"), id="fake-dual", ref_udp=m.Reference("cli4", "standard"))
    assert len(m.uncovered_reference_deviations([dual_exit])[0]) == 1, "a reference of the UDP of one family at an exit of two is not the declared exception"


def test_the_udp_reference_gives_the_cell_only_the_udp_columns_and_the_protocol():
    """The condition of the exception of ``ref_udp`` (cli46u at an exit with one family): what is read from that reference is only ``h3.*``, ``h3.sync.*``, ``webrtc.reflexive``, ``webrtc.relation.srflx`` and the protocol of the first visit."""
    assert m.UDP_WEBRTC_COLUMNS == ("webrtc.reflexive", "webrtc.relation.srflx")
    columns = set(m.readings(standard_record(), dests=list(cells.DESTINATIONS), sync=True)) | {m.HTTPS_COLUMN + d for d in cells.DESTINATIONS} | {"protocol.dual", "doh.names", "dns.queries", "leak.site"}
    columns |= {"ctx:a/" + c for c in columns}
    assert {"webrtc.host", "webrtc.relation.host", "tcp.dual", "h3.dual", "h3.sync.dual"} <= columns, "the sample has every kind of column the matrix reads"
    sent_to_udp = {c for c in columns if m.slot_of(c.split("/")[-1]) == m.UDP}
    assert sent_to_udp == {c for c in columns if c.split("/")[-1].startswith("h3.") or c.split("/")[-1] in ("webrtc.reflexive", "webrtc.relation.srflx")} and sent_to_udp
    # the protocol and nothing else of the first visit: the outcome and the family are the families', whatever the reference of the UDP reached
    dest = m.HTTPS_DESTINATIONS[0]
    family = {"tcp.dual": "ok/6/h2", "tcp.dead": "error", "ctx:a/tcp.dual": "ok/6/h2", "tcp." + dest: "ok/6", "tcp.lost": "ok/6/h2", "h3.dual": "h3/6"}
    udp = {"tcp.dual": "ok/4/h3", "tcp.dead": "ok/4/h3", "ctx:a/tcp.dual": "ok/4/h3", "tcp." + dest: "ok/4", "tcp.lost": "error", "h3.dual": "no-h3"}
    assert m.with_udp_protocol(family, udp) == {"tcp.dual": "ok/6/h3", "tcp.dead": "error", "ctx:a/tcp.dual": "ok/6/h3", "tcp." + dest: "ok/6", "tcp.lost": m.UNMEASURED, "h3.dual": "h3/6"}
    # and the comparison reads each column against its slot only: another family, outcome or WebRTC in the other reference changes nothing
    ours = {"tcp.dual": "ok/6/h2", "h3.dual": "no-h3", "webrtc.host": "host/udp/-/mdns", "webrtc.reflexive": ""}
    differences, broken = m.compare(ours, {"tcp.dual": "ok/6/h2", "h3.dual": "h3/6", "webrtc.host": "host/udp/-/mdns", "webrtc.reflexive": "srflx/udp/4/public"},
                                    {"tcp.dual": "ok/4/h3", "h3.dual": "no-h3", "webrtc.host": "host/udp/6/public", "webrtc.reflexive": ""})
    assert differences == [] and broken == []


def test_the_router_of_the_udp_reference_drops_every_datagram_but_the_dns_of_the_lab():
    """The condition of the exception of ``ref_udp``, read from the plan and from the function that writes the filter of the router (run with a recorder of its commands, as it needs root to run for real)."""
    assert lab.DNS_PORT == 53 and lab.client("cli46u").router == "rt46u"
    assert [r.label for r in lab.ROUTERS if r.drops_udp] == ["rt46u"], "the router of cli46u is the only one that drops UDP"
    udp_references = {c.ref_udp.net for c in m.cells_catalogue() if c.ref_udp is not None}
    assert udp_references == {"cli46u"}, "every reference of the UDP of the catalogue is the home behind that router"
    router = lab.router("rt46u")
    for tool in ("nft", "iptables"):
        calls: List[Any] = []
        lab.LinuxLab._firewall(SimpleNamespace(firewall=tool, fast_reject=False, _tool=lambda ns, *argv, calls=calls: calls.append(argv)), router)
        if tool == "nft":
            bodies = [argv[6:] for argv in calls if argv[:3] == ("nft", "add", "rule") and "dsfilter" in argv]
            assert any(argv[:5] == ("nft", "add", "chain", "inet", "dsfilter") and "policy accept" in argv[-1] for argv in calls)
            assert bodies == [("ct", "state", "established,related", "accept"), ("ip", "daddr", lab.DNS4, "udp", "dport", "53", "accept"), ("ip6", "daddr", lab.DNS6, "udp", "dport", "53", "accept"),
                              ("meta", "l4proto", "udp", "drop")]
        else:
            for command, dns in (("iptables", lab.DNS4), ("ip6tables", lab.DNS6)):
                bodies = [argv[4:] for argv in calls if argv[0] == command and "FORWARD" in argv]
                assert bodies == [("-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "ACCEPT"), ("-p", "udp", "-d", dns, "--dport", "53", "-j", "ACCEPT"), ("-p", "udp", "-j", "DROP")]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cell of the question of HTTP/3 by the families: the family of HTTP/3, not the race

HINT = m.services.HINT_HOST


def attempt(seq: int, transport: str, family: int, host: str = "", conn: Optional[int] = None, event: Optional[str] = None) -> Dict[str, Any]:
    """A record of the hint site as the server writes it: the ``accept`` of a TCP connection (``conn`` is its number) or the ``attempt`` of a QUIC connection, which names its host when the hello was whole."""
    return {"service": "hint", "event": event or ("accept" if transport == "tcp" else "attempt"), "transport": transport, "family": family, "host": host, "conn": conn, "port": 443, "client": "cli46", "seq": seq}


def handshake(seq: int, family: int, conn: int, host: str = HINT) -> Dict[str, Any]:
    return {**attempt(seq, "tcp", family, host, conn), "event": "handshake", "alpn": "h2"}


def hint_visits(*won: Any) -> Dict[str, Any]:
    """The record of a run of the hint workload: ``won`` is ``(family, protocol)`` of each visit, in order."""
    return record([visit("h3hint", family, protocol, n=n) for n, (family, protocol) in enumerate(won, 1)])


def judged_hint(ours: m.RunData, retail: m.RunData, cell_id: str = "e4-sym") -> m.CellResult:
    cell = m.cell_by_id(cell_id)
    return m.judge_cell(cell, ours, {cell.ref_family.id: retail}, fake_ports(), lambda a: None)


#: Retail then ours, run windows.1 of 49135577921 (what the reports say of e4-sym): retail won the first visit with IPv4 (h2) and the others over HTTP/3 with IPv6; ours won the first visit with IPv6; both attempted IPv6 first and then IPv4.
RETAIL_WON = hint_visits((4, "h2"), (6, "h3"), (6, "h3"))
OURS_WON = hint_visits((6, "h2"), (6, "h3"), (6, "h3"))
BOTH_FAMILIES = [attempt(1, "tcp", 6, conn=1), attempt(2, "tcp", 4, conn=2), handshake(3, 4, 2), attempt(4, "quic", 6, HINT), attempt(5, "quic", 6, HINT)]
#: Retail 159, run 49163102015, 15 runs per system: on Windows the first attempt towards 443 was IPv4 in 5 of 15 (the A answered and the 25 ms Resolution Delay ended before the AAAA), on Linux IPv6 in 15 of 15; the HTTP/3 visits were IPv6 in 30 of 30.
IPV6_ONLY = [attempt(1, "tcp", 6, conn=1), handshake(2, 6, 1), attempt(3, "quic", 6, HINT)]
IPV4_FIRST = [attempt(1, "tcp", 4, conn=1), attempt(2, "tcp", 6, conn=2), handshake(3, 4, 1), attempt(4, "quic", 6, HINT)]


def test_the_cell_that_asks_about_the_families_is_green_when_only_the_first_attempt_the_attempted_families_and_the_winner_differ():
    """Which family is attempted first, whether the other is attempted at all and which wins the first visit are a race of the resolver and of Happy Eyeballs (run 49163102015: retail itself starts with IPv4 in 5
    runs of 15 on Windows and with IPv6 in 15 of 15 on Linux); only the family of the HTTP/3 visits is judged."""
    for ours_log, retail_log, ours_visits, retail_visits in ((IPV6_ONLY, IPV4_FIRST, OURS_WON, RETAIL_WON), (IPV4_FIRST, IPV6_ONLY, RETAIL_WON, OURS_WON), (BOTH_FAMILIES, IPV6_ONLY, OURS_WON, OURS_WON), (IPV6_ONLY, BOTH_FAMILIES, OURS_WON, RETAIL_WON)):
        result = judged_hint(run(ours_visits, declared(1), site_log=ours_log), run(retail_visits, declared(1), site_log=retail_log))
        assert result.differences == [] and result.reference_problems == [], (ours_log, retail_log, result)


def test_the_attempts_and_the_winner_of_the_cell_that_asks_about_the_families_are_in_the_report_of_both_sides():
    result = judged_hint(run(OURS_WON, declared(1), site_log=IPV6_ONLY), run(RETAIL_WON, declared(1), site_log=IPV4_FIRST))
    assert (result.readings_ours["attempt.first.h3hint"], result.readings_retail["attempt.first.h3hint"]) == ("6", "4")
    assert (result.readings_ours["attempt.families.h3hint"], result.readings_retail["attempt.families.h3hint"]) == ("6", "4+6")
    assert (result.readings_ours["won.h3hint"], result.readings_retail["won.h3hint"]) == ("6", "4")
    assert (result.readings_ours["sync.h3hint"], result.readings_retail["sync.h3hint"]) == ("same", "tcp=4,quic=6")


def test_a_record_with_no_attempt_reports_unmeasured_and_the_verdict_comes_from_the_http3_family():
    both = judged_hint(run(OURS_WON, declared(1), site_log=[]), run(OURS_WON, declared(1), site_log=[]))
    assert both.differences == [] and both.reference_problems == []
    assert (both.readings_ours["attempt.first.h3hint"], both.readings_retail["attempt.first.h3hint"], both.readings_ours["attempt.families.h3hint"]) == (m.UNMEASURED,) * 3
    quic4 = hint_visits((6, "h2"), (4, "h3"), (4, "h3"))
    red = judged_hint(run(quic4, declared(1), site_log=[]), run(OURS_WON, declared(1), site_log=[]))
    assert [d.signature for d in red.differences] == ["h3.h3hint ours=h3/4 retail=h3/6"]


def test_an_http3_family_that_was_not_measured_is_never_a_green_in_the_cell_that_asks_about_the_families():
    nothing = hint_visits()
    ours_lost = judged_hint(run(nothing, declared(1), site_log=IPV6_ONLY), run(OURS_WON, declared(1), site_log=IPV6_ONLY))
    assert ("h3.h3hint ours=unmeasured retail=h3/6", True) in [(d.signature, d.unmeasured) for d in ours_lost.differences]
    retail_lost = judged_hint(run(OURS_WON, declared(1), site_log=IPV6_ONLY), run(nothing, declared(1), site_log=IPV6_ONLY))
    assert "the retail reading h3.h3hint was not measured" in retail_lost.reference_problems


def test_the_attempts_are_those_of_the_name_in_the_order_of_the_server_record_over_tcp_and_quic():
    rows = [attempt(7, "quic", 4, HINT), attempt(5, "tcp", 6, conn=3), attempt(2, "tcp", 4, conn=1), handshake(3, 4, 1, "dual.test"), attempt(4, "quic", 6, "dual.test"), handshake(6, 6, 3), {**attempt(1, "tcp", 6, conn=9), "service": "site"}]
    assert m.attempts(rows, HINT, "hint") == [6, 4], "the connection that named another host, the QUIC hello that named another host and the attempt of another service are not attempts for the name; the order is the one of seq, over TCP and QUIC"
    assert m.attempt_readings(rows, ["h3hint", "dual"]) == {"attempt.first.h3hint": "6", "attempt.families.h3hint": "4+6"}
    assert m.attempt_readings([], ["h3hint"]) == {"attempt.first.h3hint": m.UNMEASURED, "attempt.families.h3hint": m.UNMEASURED}


def test_a_quic_attempt_before_any_tcp_one_is_the_first_attempt():
    rows = [attempt(1, "quic", 6, HINT), attempt(2, "tcp", 4, conn=1)]
    assert m.attempt_readings(rows, ["h3hint"]) == {"attempt.first.h3hint": "6", "attempt.families.h3hint": "4+6"}


def test_the_family_of_the_http3_visits_is_still_judged_in_the_cell_that_asks_about_the_families():
    quic4 = hint_visits((6, "h2"), (4, "h3"), (4, "h3"))
    result = judged_hint(run(quic4, declared(1), site_log=BOTH_FAMILIES), run(RETAIL_WON, declared(1), site_log=BOTH_FAMILIES))
    assert [d.signature for d in result.differences] == ["h3.h3hint ours=h3/4 retail=h3/6"]


def test_a_cell_that_does_not_ask_about_the_families_still_judges_the_family_of_its_first_visit():
    cell = m.cell_by_id("e4-v6off")
    assert not cell.sync
    result = m.judge_cell(cell, run(hint_visits((6, "h2")), declared(0)), {cell.ref_family.id: run(hint_visits((4, "h2")), declared(0))}, fake_ports(), lambda a: None)
    assert [d.signature for d in result.differences] == ["tcp.h3hint ours=ok/6 retail=ok/4"] and "won.h3hint" not in result.readings_ours


def test_the_only_name_visited_at_the_port_of_the_hint_site_is_the_hint_name():
    """An ``accept`` carries no name, so the attempts are counted for the hint service, whose port (443) is the port of no other destination: every other destination is at the port of the site."""
    assert m.services.default_plan().hint_port == m.services.HTTPS_PORT and m.WORKLOADS["hint"]["destinations"] == [cells.HINT_DESTINATION]
    case = {"hint_port": m.services.HTTPS_PORT, "site_port": SITE_PORT}
    at_443 = [d for d in cells.DESTINATIONS if cells.destination_netloc(case, d).rpartition(":")[2] == str(m.services.HTTPS_PORT) or ":" not in cells.destination_netloc(case, d)]
    assert at_443 == [cells.HINT_DESTINATION]


# ---------------------------------------------------------------------------------------------------------------------------------------------- what a proxy road asks of the DNS, read from the Firefox log (``_dualstack_proxydns``)

def moz_line(stamp: str, thread: str, module: str, text: str, level: str = "D", pid: int = 8178) -> str:
    """A line of a log written with ``timestamp,sync``, as Firefox writes it."""
    return "2026-12-16 %s UTC - [Parent %d: %s]: %s/%s %s" % (stamp, pid, thread, level, module, text)


#: The lines of three real logs of the preconnect cell (matrix run 49759982406, part 3 and 5 of the Linux legs), cut to what the column reads, in the order of their files. Retail run directly asks the HTTPS record
#: of ``pre.test`` when it makes the speculative connection (``mFetchHTTPSRR=1``), before the fence; ours behind SOCKS5 asked it after the real request, and behind SOCKS4 never.
RETAIL_PRE_BEFORE = [
    moz_line("09:08:21.632052", "Main Thread", "nsHttp", "nsHttpConnectionMgr::SpeculativeConnect [ci=.S.........[tlsflags0x00000000]pre.test:38823^partitionKey=%28https%2Cdual.test%29]", "V"),
    moz_line("09:08:21.632101", "Socket Thread", "nsHttp", "nsHttpConnectionMgr::OnMsgSpeculativeConnect [ci=.S.........[tlsflags0x00000000]pre.test:38823^partitionKey=%28https%2Cdual.test%29, mFetchHTTPSRR=1]", "V"),
    moz_line("09:08:21.632141", "Socket Thread", "nsHostResolver", "Resolving host [pre.test]<^partitionKey=%28https%2Cdual.test%29> type 65. [this=7f54da127d00]"),
    moz_line("09:08:21.632147", "Socket Thread", "nsHostResolver", "  Using port prefixed host name [_38823._https.pre.test]"),
    moz_line("09:08:21.705036", "Main Thread", "nsHttp", "HttpChannelParent RecvAsyncOpen [this=7f54c75b0b00 uri=https://dual.test:38823/family?v=99, gid=17179869187 browserid=9]"),
    moz_line("09:08:21.925572", "Main Thread", "nsHttp", "HttpChannelParent RecvAsyncOpen [this=7f54c75b0b00 uri=https://pre.test:38823/family?v=98, gid=17179869188 browserid=9]"),
]
OURS_SOCKS5_PRE_AFTER = [
    moz_line("09:12:44.968985", "Main Thread", "nsHttp", "nsHttpConnectionMgr::SpeculativeConnect [ci=.S.........[tlsflags0x00000000]pre.test:38823 (socks:192.168.200.1:45841)[:]^userContextId=6]", "V", 18217),
    moz_line("09:12:44.969032", "Socket Thread", "nsHttp", "nsHttpConnectionMgr::OnMsgSpeculativeConnect [ci=.S.........[tlsflags0x00000000]pre.test:38823 (socks:192.168.200.1:45841)[:]^userContextId=6, mFetchHTTPSRR=0]", "V", 18217),
    moz_line("09:12:44.969151", "Socket Thread", "nsHostResolver", "Resolving host [pre.test]<^userContextId=6&partitionKey=%28https%2Cdual.test%29> type 0. [this=7f2ab7526560]", pid=18217),
    moz_line("09:12:45.360948", "Main Thread", "nsHttp", "HttpChannelParent RecvAsyncOpen [this=7f2aa2520f80 uri=https://dual.test:38823/family?v=99, gid=12884901891 browserid=9]", pid=18217),
    moz_line("09:12:45.583549", "Main Thread", "nsHttp", "HttpChannelParent RecvAsyncOpen [this=7f2aa7ab5940 uri=https://pre.test:38823/family?v=98, gid=12884901892 browserid=9]", pid=18217),
    moz_line("09:12:45.585302", "Main Thread", "nsHostResolver", "Resolving host [pre.test]<^userContextId=6&partitionKey=%28https%2Cdual.test%29> type 65. [this=7f2ab7526560]", pid=18217),
]
OURS_SOCKS4_PRE_NEVER = [
    moz_line("09:12:00.073548", "Main Thread", "nsHttp", "nsHttpConnectionMgr::SpeculativeConnect [ci=.S.........[tlsflags0x00000000]pre.test:40559 (socks4:192.168.200.1:38721)[:][!h3]^userContextId=6]", "V", 14527),
    moz_line("09:12:00.073813", "Socket Thread", "nsHostResolver", "Resolving host [pre.test]<^userContextId=6&partitionKey=%28https%2Cdual.test%29> type 0. [this=7fbd0416ca00]", pid=14527),
    moz_line("09:12:00.392329", "Main Thread", "nsHttp", "HttpChannelParent RecvAsyncOpen [this=7fbd0416ca80 uri=https://dual.test:40559/family?v=99, gid=12884901891 browserid=9]", pid=14527),
    moz_line("09:12:00.606684", "Main Thread", "nsHttp", "HttpChannelParent RecvAsyncOpen [this=7fbd119a77c0 uri=https://pre.test:40559/family?v=98, gid=12884901892 browserid=9]", pid=14527),
]
FENCE = 99      # ``_dualstack_matrix.FENCE_VISIT``


def entries_of(lines: Sequence[str]) -> List[proxydns.Entry]:
    return proxydns.parse_log(lines)


def test_the_lines_of_a_log_are_read_with_their_place_their_module_and_their_text_and_a_line_that_is_not_one_is_dropped():
    lines = RETAIL_PRE_BEFORE[:3] + ["a continuation line of a message that holds a line break", ""]
    found = entries_of(lines)
    assert [e.number for e in found] == [1, 2, 3] and [(e.process, e.thread, e.module) for e in found][2] == ("Parent", "Socket Thread", "nsHostResolver")
    assert found[2].text.startswith("Resolving host [pre.test]") and found[0].stamp == "2026-12-16 09:08:21.632052"
    assert proxydns.main_logs([Path("mozlog-ours-x.-child.12.moz.log.child-1.moz_log.gz")]) == [], "the content processes hold no network: only the files of the main process are read"


@pytest.mark.parametrize("lines, reading", [(RETAIL_PRE_BEFORE, "before"), (OURS_SOCKS5_PRE_AFTER, "after"), (OURS_SOCKS4_PRE_NEVER, "never")])
def test_the_question_for_the_https_record_of_the_preconnect_is_read_against_the_fence(lines, reading):
    assert proxydns.pre_https_order(entries_of(lines), services.PRE_HOST, FENCE) == reading


def test_a_log_without_the_fence_says_nothing_of_the_order_and_a_question_for_another_name_is_not_the_one_asked():
    assert proxydns.pre_https_order(entries_of(RETAIL_PRE_BEFORE[:4]), services.PRE_HOST, FENCE) == proxydns.UNMEASURED, "the fence request is not in the log: not measured, never `before`"
    other = [line.replace("[pre.test]", "[dual.test]") for line in RETAIL_PRE_BEFORE]
    assert proxydns.pre_https_order(entries_of(other), services.PRE_HOST, FENCE) == "never", "a question of type 65 for another name is not the question of pre.test"
    only_a = [line.replace("type 65", "type 0") for line in RETAIL_PRE_BEFORE]
    assert proxydns.pre_https_order(entries_of(only_a), services.PRE_HOST, FENCE) == "never", "the question for the addresses is not the question for the HTTPS record"
    assert proxydns.pre_https_order(entries_of(RETAIL_PRE_BEFORE), services.PRE_HOST, 98) == "before", "the fence is the visit the caller names"


def test_the_column_pre_https_first_is_red_where_ours_asks_after_the_fence_or_never_and_green_where_it_asks_before():
    retail = [entries_of(RETAIL_PRE_BEFORE)]
    for lines, reading in ((OURS_SOCKS5_PRE_AFTER, "after"), (OURS_SOCKS4_PRE_NEVER, "never")):      # the old engine: the speculative connection is made without the question (mFetchHTTPSRR=0)
        findings, broken = proxydns.check_pre_https_first([entries_of(lines)], retail, services.PRE_HOST, FENCE)
        assert [(f.column, f.signature, f.unmeasured) for f in findings] == [("pre.https_first", "pre.https_first ours=%s retail=before" % reading, False)] and broken == []
    assert proxydns.check_pre_https_first(retail, retail, services.PRE_HOST, FENCE) == ([], []), "ours asks it before the fence as retail does: nothing is red"
    both_never = [entries_of(OURS_SOCKS4_PRE_NEVER)]
    assert proxydns.check_pre_https_first(both_never, both_never, services.PRE_HOST, FENCE) == ([], []), "retail that never asks it (the question is not asked with Happy Eyeballs on) is the reference, whatever it reads"


def test_a_preconnect_run_that_was_not_logged_or_that_never_reached_the_fence_is_not_measured_and_a_retail_that_was_not_is_a_broken_control():
    retail = [entries_of(RETAIL_PRE_BEFORE)]
    findings, broken = proxydns.check_pre_https_first(None, retail, services.PRE_HOST, FENCE)
    assert [(f.signature, f.unmeasured) for f in findings] == [("pre.https_first ours=%s retail=before" % proxydns.UNMEASURED, True)] and broken == []
    findings, broken = proxydns.check_pre_https_first([entries_of(RETAIL_PRE_BEFORE[:4])], retail, services.PRE_HOST, FENCE)
    assert [f.unmeasured for f in findings] == [True] and broken == []
    findings, broken = proxydns.check_pre_https_first([entries_of(OURS_SOCKS5_PRE_AFTER)], None, services.PRE_HOST, FENCE)
    assert findings == [] and broken == ["pre.https_first"], "no reading of retail: the control is broken, nothing is said about ours"


def test_the_process_of_the_run_that_holds_the_page_is_the_one_read_among_the_launches_of_a_run():
    """A run logs the launch of the browser more than once (a probe, the page): the first process whose log has the reading gives it."""
    probe = entries_of([moz_line("09:12:00.000001", "Main Thread", "nsHttp", "nsHttpHandler::NewProxiedChannel [proxyInfo=0]")])
    assert proxydns.run_reading([probe, entries_of(OURS_SOCKS5_PRE_AFTER)], lambda e: proxydns.pre_https_order(e, services.PRE_HOST, FENCE)) == "after"
    assert proxydns.run_reading([probe], lambda e: proxydns.pre_https_order(e, services.PRE_HOST, FENCE)) == proxydns.UNMEASURED


# the first page of ``dual.test`` as the log of a real run writes it (matrix run 49759982406, part 5 of the Linux legs): the channel is told by its Init and its uri, the prefetch line names it
def channel_lines(channel: str, host: str, port: int, strategy: Optional[int], lookups: Sequence[str], before: Sequence[str] = ()) -> List[str]:
    lines = [moz_line("09:07:18.900000", "Main Thread", "nsHttp", "HttpBaseChannel::Init [this=%s]" % channel, "E"),
             moz_line("09:07:18.900001", "Main Thread", "nsHttp", "host=%s port=%d" % (host, port), "E"),
             moz_line("09:07:18.900002", "Main Thread", "nsHttp", "uri=https://%s:%d/family?v=1" % (host, port), "E")]
    lines += list(before)
    if strategy is not None:
        lines.append(moz_line("09:07:18.937026", "Main Thread", "nsHttp", "nsHttpChannel::MaybeStartDNSPrefetch [this=%s, strategy=%d] prefetching" % (channel, strategy)))
    lines += list(lookups)
    return lines


def resolving(host: str, kind: int, thread: str = "Main Thread") -> str:
    return moz_line("09:07:18.937036", thread, "nsHostResolver", "Resolving host [%s]<^partitionKey=%%28https%%2Cdual.test%%29> type %d. [this=7fd5eb528be0]" % (host, kind))


RETAIL_FIRST_PAGE = channel_lines("7fd5cf1bcf00", "dual.test", 35723, 1, [resolving("dual.test", 65), resolving("dual.test", 0)])
OURS_HTTP_PROXY_OLD = channel_lines("7fdc749d6600", "dual.test", 40559, 2, [resolving("dual.test", 0, "Socket Thread")])      # strategy 2: the proxy resolves; the lookup that follows is not the channel's prefetch


@pytest.mark.parametrize("lines, reading", [
    (RETAIL_FIRST_PAGE, "origin"),
    (OURS_HTTP_PROXY_OLD, "proxy"),
    (channel_lines("7fd5cf1bcf00", "dual.test", 35723, 1, [resolving("dual.test", 0)], before=[resolving("dual.test", 0, "Socket Thread")]), "late"),
    (channel_lines("7fd5cf1bcf00", "dual.test", 35723, 1, []), "unresolved"),
    (channel_lines("7fd5cf1bcf00", "dual.test", 35723, None, [resolving("dual.test", 0)]), "none"),
    (channel_lines("7fd5cf1bcf00", "v4only.test", 35723, 1, [resolving("v4only.test", 65)]), proxydns.UNMEASURED),
])
def test_the_dns_strategy_of_the_first_channel_of_a_name_is_read_with_the_lookup_that_follows_its_prefetch(lines, reading):
    assert proxydns.prefetch_reading(entries_of(lines), "dual.test") == reading


def test_the_prefetch_of_another_channel_is_not_the_prefetch_of_the_channel_of_the_name():
    other = [moz_line("09:07:18.800000", "Main Thread", "nsHttp", "nsHttpChannel::MaybeStartDNSPrefetch [this=7fffffffffff, strategy=1] prefetching")]
    lines = channel_lines("7fdc749d6600", "dual.test", 40559, None, [resolving("dual.test", 0)], before=other)
    assert proxydns.prefetch_reading(entries_of(lines), "dual.test") == "none"
    assert proxydns.prefetch_reading(entries_of(lines + channel_lines("7fdc749d7000", "dual.test", 40559, 1, [resolving("dual.test", 65)])), "dual.test") == "none", "the first channel of the name is the one read"


def test_the_column_dns_prefetch_is_red_behind_a_proxy_whose_channel_does_not_prefetch_the_origin_and_green_where_it_does():
    retail = [entries_of(RETAIL_FIRST_PAGE)]
    findings, broken = proxydns.check_prefetch([entries_of(OURS_HTTP_PROXY_OLD)], retail, {"dual": "dual.test"})
    assert [(f.column, f.signature) for f in findings] == [("dns.prefetch.dual", "dns.prefetch.dual ours=proxy retail=origin")] and broken == []
    assert proxydns.check_prefetch(retail, retail, {"dual": "dual.test"}) == ([], []), "the strategy of the origin, a lookup after the prefetch line: as retail"
    findings, broken = proxydns.check_prefetch(None, retail, {"dual": "dual.test"})
    assert [(f.signature, f.unmeasured) for f in findings] == [("dns.prefetch.dual ours=%s retail=origin" % proxydns.UNMEASURED, True)]
    findings, broken = proxydns.check_prefetch([entries_of(OURS_HTTP_PROXY_OLD)], [entries_of(OURS_HTTP_PROXY_OLD[:2])], {"dual": "dual.test"})
    assert findings == [] and broken == ["dns.prefetch.dual"], "a retail log that holds no channel of the name is a broken control"
    both = {"dual": "dual.test", "v4only": "v4only.test"}
    findings, _ = proxydns.check_prefetch([entries_of(OURS_HTTP_PROXY_OLD)], [entries_of(RETAIL_FIRST_PAGE + channel_lines("7fd5cf1bd000", "v4only.test", 35723, 1, [resolving("v4only.test", 65)]))], both)
    assert [f.column for f in findings] == ["dns.prefetch.dual", "dns.prefetch.v4only"], "one finding per name, in the order of the destinations"


TIMING = {"fetchStart": 100.0, "domainLookupStart": 104.25, "domainLookupEnd": 105.5, "connectStart": 105.5, "requestStart": 110.0}


def visits(*rows: Dict[str, Any]) -> Dict[str, Any]:
    return {"visits": [dict({"context": "default", "dest": "dual", "n": 1, "outcome": "ok"}, **row) for row in rows]}


def test_the_lookup_time_the_page_read_is_reported_in_milliseconds_with_no_threshold_and_a_visit_that_read_none_is_not_measured():
    reported = proxydns.timing_readings(visits({"timing": {"navigation": TIMING, "resources": []}}), ["dual", "v4only"])
    assert reported == {"timing.dual": "domainLookupStart 4.2 ms after fetchStart, domainLookup 1.2 ms long; no resource"}, "a name with no visit has no reading"
    with_resource = proxydns.timing_readings(visits({"timing": {"navigation": TIMING, "resources": [{**TIMING, "name": "u", "domainLookupStart": 100.0, "domainLookupEnd": 100.0}]}}), ["dual"])
    assert with_resource["timing.dual"].endswith("; first resource: domainLookupStart 0.0 ms after fetchStart, domainLookup 0.0 ms long")
    for row in ({}, {"timing": None}, {"timing": {"navigation": None, "resources": []}}, {"timing": {"navigation": {"fetchStart": 1.0}, "resources": []}}):
        assert proxydns.timing_readings(visits(row), ["dual"]) == {"timing.dual": proxydns.UNMEASURED}, row
    slower = {**TIMING, "domainLookupStart": 180.0, "domainLookupEnd": 190.0}
    ours = proxydns.timing_reading(visits({"timing": {"navigation": slower, "resources": []}})["visits"][0])
    retail = proxydns.timing_reading(visits({"timing": {"navigation": TIMING, "resources": []}})["visits"][0])
    assert ours != retail and not [name for name in dir(proxydns) if name.startswith("check_timing")], "the milliseconds are shown beside the other reading of each side and nothing judges them"


def test_the_first_visit_of_a_name_is_the_one_whose_timing_is_read():
    record = visits({"n": 2, "timing": {"navigation": {**TIMING, "domainLookupStart": 150.0}, "resources": []}}, {"n": 1, "timing": {"navigation": TIMING, "resources": []}})
    assert proxydns.timing_readings(record, ["dual"])["timing.dual"].startswith("domainLookupStart 4.2 ms after fetchStart")
    assert proxydns.timing_readings(record, ["dual"], "other") == {}


# ---------------------------------------------------------------------------------------------------------------------------------------------- direct-cli4 on Windows: a client on a network with IPv4 only

def test_direct_cli4_is_in_one_part_of_windows_with_the_retail_run_of_its_network():
    for total in (1, 3):
        holders = [p for p in m.plan_parts(m.cells_catalogue(), total, "windows") if "direct-cli4" in [c.id for c in p.cells]]
        assert len(holders) == 1, "the cell is in exactly one part of %d" % total
        assert m.Reference("cli4", "standard") in holders[0].references, "the part runs retail in the network with IPv4 only that the cell is read against"
    windows_cells = [c.id for p in m.plan_parts(m.cells_catalogue(), 3, "windows") for c in p.cells]
    assert sorted(windows_cells) == sorted(runs_on("windows")) and len(windows_cells) == len(set(windows_cells))


def test_retail_that_reaches_the_ipv6_literal_in_the_ipv4_only_network_is_a_broken_control_on_windows_as_on_linux():
    ref = m.Reference("cli4", "standard")
    leaking = m.control_problems({ref.id: control_record("6", "4")}, [ref], system="windows")
    assert any("reaches the IPv6 literal from the IPv4-only network cli4" in p and "the lab leaks IPv6 into it" in p for p in leaking), leaking
    assert m.control_problems({ref.id: control_record("error", "4")}, [ref], system="windows") == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- a guard that ended a wait reads blocked, and blocked is never a reading that agrees

GUARD = "blocked: no request over QUIC within the guard of 30 s"


def quic_visit(dest: str, n: int, request: bool, deadline: bool = False, protocol: str = "h2") -> Dict[str, Any]:
    return {**visit(dest, 6, protocol, n=n), "quic": {"request": request, "family": 6 if request else None, "handshake": False, "deadline": deadline}}


def test_the_visits_that_the_guard_ended_with_no_request_over_quic_read_blocked_and_not_no_h3():
    """RED on the code that read ``no-h3`` there: a destination where nothing was waited for to the end read as a browser that never used QUIC."""
    ended = record([quic_visit("dual", 1, False), quic_visit("dual", 2, False), quic_visit("dual", 3, False, deadline=True)])
    got = m.readings(ended, sync=True)
    assert got["tcp.dual"] == "ok/6/h2"
    assert got["h3.dual"].startswith("blocked:") and "no request over QUIC within the guard of %d s" % cells.QUIC_DEADLINE_S in got["h3.dual"]
    assert got["h3.sync.dual"] == got["h3.dual"]
    served = record([quic_visit("dual", 1, False), quic_visit("dual", 2, True, protocol="h3"), quic_visit("dual", 3, True, protocol="h3")])
    assert m.readings(served, sync=True)["h3.dual"] == "h3/6" and not any(v.startswith("blocked:") for v in m.readings(served, sync=True).values())
    assert m.readings(record([visit("dual", 6, "h2")]), sync=True)["h3.dual"] == "no-h3", "a visit with no reading of the log (a network with no UDP) still reads no-h3"


def test_a_blocked_reading_of_ours_is_a_difference_that_cannot_be_declared_even_when_retail_is_blocked_too():
    blocked = "blocked: no request over QUIC within the guard of 30 s"
    for theirs in ("h3/6", "no-h3", blocked):
        differences, broken = m.compare({"h3.dual": blocked}, {"h3.dual": theirs}, {"h3.dual": theirs})
        assert [(d.column, d.unmeasured) for d in differences] == [("h3.dual", True)] and broken == [], theirs
    assert m.judge([result("proxy-http-v4", "h3.dual ours=%s retail=%s" % (blocked, blocked), unmeasured=True)],
                   [entry(cell="proxy-http-v4", signature="h3.dual ours=%s retail=%s" % (blocked, blocked))], {}, ["proxy-http-v4"]).red


def test_a_blocked_reading_of_retail_is_a_broken_control_and_never_an_agreement():
    blocked = "blocked: no request over QUIC within the guard of 30 s"
    differences, broken = m.compare({"h3.dual": "h3/6"}, {"h3.dual": blocked}, {"h3.dual": blocked})
    assert differences == [] and broken == ["h3.dual"]
    ref = m.Reference("cli46", "standard")
    data = control_record("6", "6")
    data.record["visits"] = [v for v in data.record["visits"] if v["n"] == 1] + [quic_visit("dual", 2, False, deadline=True)]
    problems = m.control_problems({ref.id: data}, [ref], system="linux")
    assert any("the retail run %s: h3.dual is blocked:" % ref.id in p for p in problems), problems


@pytest.mark.parametrize("fence", [True, False], ids=["fence", "real"])
def test_a_request_of_the_preconnect_that_never_reaches_the_record_is_a_blocked_error(fence, tmp_path, monkeypatch):
    """RED on the code that said ``did not reach the site's record before the deadline``: the error is a blocked one, with what the record saw."""
    log = tmp_path / "site.jsonl"
    log.write_text(json.dumps(_handshake(1, PRE)) + "\n", encoding="utf-8")
    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 0.0)

    class Tab(cells.Tab):
        def goto(self, url: str) -> None:
            return None

        def pause(self) -> None:
            pass

        def page_eval(self, code: str) -> Any:
            url = re.search(r'fetch\("([^"]+)"', code).group(1)
            if fence != (url.endswith("v=%d" % m.FENCE_VISIT)):      # the request of the other visit reaches the record, the one of this test does not
                with open(log, "a", encoding="utf-8") as out:
                    out.write(json.dumps({"event": "request", "query": "?" + url.split("?")[1]}) + "\n")
            return True

    monkeypatch.setattr(m, "_launch", lambda side, case, record, stack: type("Opened", (), {"default": Tab()})())
    cell = m.cell_by_id("preconnect-socks5-proxy")
    record_of_run = m.run_preconnect("ours", m.build_case(cell, fake_ports(), "ca.pem", "g.mmdb"), log)
    blocked = [e for e in record_of_run["errors"] if e.startswith("blocked:")]
    assert len(blocked) == 1 and ("fence" if fence else "real") in blocked[0] and "within the guard of 0 s" in blocked[0], record_of_run["errors"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the proxy that takes names only

NAMES_ONLY_CELLS = ("socks5-names-only", "http-names-only", "names-only-literal")
NAMES_ONLY_DUAL_CELLS = NAMES_ONLY_CELLS[:2]      # the ones that load the dual name alone


def names_only_proxy_rows(outcome: str = "ok") -> List[Dict[str, Any]]:
    """What the proxy records for the question of the exit of the core: a CONNECT to the echo endpoints' port, and then the one to the site."""
    return [{"proxy": "x", "type": "http", "command": "CONNECT", "target_kind": "name", "target": "echo.test", "port": services.HTTPS_PORT, "outcome": outcome},
            {"proxy": "x", "type": "http", "command": "CONNECT", "target_kind": "name", "target": "dual.test", "port": SITE_PORT, "outcome": "ok"}]


def test_the_cells_of_the_proxy_that_takes_names_only_are_judged_on_the_outcome_against_retail_through_the_same_proxy_and_read_against_the_home_line_of_their_road():
    roads = {"socks5-names-only": m.NAMES_ONLY_SOCKS5_ROAD, "http-names-only": m.NAMES_ONLY_HTTP_ROAD, "names-only-literal": m.NAMES_ONLY_SOCKS5_ROAD}
    workloads = {"socks5-names-only": "dual-only", "http-names-only": "dual-only", "names-only-literal": "dual-lit4"}
    assert [c.id for c in m.cells_catalogue() if c.group == m.NAMES_ONLY_GROUP] == list(NAMES_ONLY_CELLS)
    for cell_id, expected in roads.items():
        cell = m.cell_by_id(cell_id)
        workload = workloads[cell_id]
        assert cell.road == expected and expected.names_only and cell.workload == workload and cell.checks == ("exit-asked",) and not cell.refusal
        assert cell.ref_outcome == m.Reference("clipx", workload, road=expected), "retail goes through the proxy the cell is about"
        family, udp = m.road_references(expected)
        assert cell.ref_family == m.Reference("cli4", workload) == m.Reference(family.net, workload) and cell.ref_family.road is None, "the readings are read against the user at home on the road of the proxy"
        assert cell.ref_udp == m.Reference("cli46u", workload) == m.Reference(udp.net, workload) and cell.ref_udp.road is None and cell.ref_plain is None, "the road carries no UDP: the home that has none"
        assert cell.expect_v6 is m.road_expects_v6(expected, family) is False
        assert cell.references == (cell.ref_family, cell.ref_udp, cell.ref_outcome)
        assert not m.quic_road(cell.udp_reference), "no UDP reaches the site through the proxy of the cell, so its first visit is read as it is"
        assert [slot for slot, _ in m.reference_deviations(cell)] == ["ref_udp"] and m.uncovered_reference_deviations([cell])[0] == [], "the reference of the UDP is the declared exception of an exit with one family"
        for system in ("linux", "windows"):
            assert cell.ref_outcome in m.needed_references(cell, m.perimeter(cell, system)), "the retail run of the outcome is needed on every system"
        windows = m.perimeter(cell, "windows")
        assert cell.windows_home == m.WINDOWS_IPV4_ONLY_HOME == "cli4" and windows.runs and windows.lab_home == "cli4", "the home line of the road is cli4: the cell runs in the lab of the home with IPv4 only"
        assert windows.skip_slots == (m.UDP,) and [key for key, _why, _cost in windows.why_os] == ["dual-stack network that filters UDP"], "the UDP columns need the network that filters UDP, which Windows cannot make: read on Linux only"
        needed = m.needed_references(cell, windows)
        assert cell.ref_family in needed and cell.ref_outcome in needed and cell.ref_udp not in needed, "on Windows: the family reference and the outcome through the proxy, not the reference of the UDP"
    assert {c.id: c.unreachable for c in m.cells_catalogue() if c.unreachable} == {"names-only-literal": ("lit4",)}, "the one cell that visits the IPv4 literal declares it unreachable"
    assert m.WORKLOADS["dual-lit4"] == {"destinations": ["dual", "lit4"], "h3_visits": 0, "session": False, "webrtc": None}
    assert m.NAMES_ONLY_SOCKS5_ROAD.name == "socks5-none-v4-names-only" and m.NAMES_ONLY_HTTP_ROAD.name == "http-v4-names-only"
    configs = {c["name"]: c for c in m.proxy_configs(m.WHERE_PX, FAKE_HOST, ("c", "k"), SITE_PORT)}
    assert [name for name, config in configs.items() if config.get("names_only")] == [m.NAMES_ONLY_SOCKS5_ROAD.name, m.NAMES_ONLY_HTTP_ROAD.name]
    assert all(proxies.ProxyConfig.from_dict(configs[r.name]).names_only for r in roads.values()) and configs[m.NAMES_ONLY_SOCKS5_ROAD.name]["udp"] == "none"
    names_only_roads = [r for r in m.all_roads() if r.names_only]
    assert len(names_only_roads) == 3 and set(names_only_roads) == {m.NAMES_ONLY_SOCKS5_ROAD, m.NAMES_ONLY_HTTP_ROAD, m.HOME_NAMES_ONLY_SOCKS5_ROAD}, "the roads that take names only are exactly three: the two of the cells above and the one of the cell of the HTTPS record (hosted where a home reaches it)"


def test_a_cell_judged_on_the_outcome_refuses_what_is_not_the_outcome_of_retail_through_its_own_proxy_and_the_readings_of_the_home_line():
    road, other = m.NAMES_ONLY_SOCKS5_ROAD, m.NAMES_ONLY_HTTP_ROAD
    ref = m.Reference("clipx", "dual-only", road=road)
    home = m.Reference("cli4", "dual-only")
    good = dict(road=road, workload="dual-only", ref_family=home, ref_outcome=ref, checks=("exit-asked",))
    assert m.Cell("x", "g", "clipx", **good).references == (home, ref) and m.OUTCOME_CHECKS == ("exit-asked", "connect-name", "direct-udp", "connect-start")
    assert m.Cell("x", "g", "clipx", **dict(good, ref_udp=m.Reference("cli46u", "dual-only"))).references == (home, m.Reference("cli46u", "dual-only"), ref)
    assert m.Cell("x", "g", "clipx", **dict(good, workload="dual-lit4", unreachable=("lit4",))).unreachable == ("lit4",)
    refused = {"no road": dict(good, road=None), "does not go through the road of the cell": dict(good, ref_outcome=m.Reference("clipx", "dual-only", road=other)),
               "prefs of its own": dict(good, ref_outcome=m.Reference("clipx", "dual-only", road=road, prefs=(("a.b", True),))),
               "no ref_family": dict(good, ref_family=None),
               "its ref_family goes through a proxy": dict(good, ref_family=m.Reference("clipx", "dual-only", road=road)),
               "its ref_udp goes through a proxy": dict(good, ref_udp=m.Reference("clipx", "dual-only", road=road)),
               "a ref_plain": dict(good, ref_plain=m.Reference("cli4", "dual-only")),
               "not in OUTCOME_CHECKS": dict(good, checks=("exit-asked", "declaration")),
               "contexts": dict(good, contexts=(m.Context("c", road, ("dual",)),)),
               "unreachable destinations and no ref_outcome": dict(road=road, workload="dual-lit4", ref_family=home, unreachable=("lit4",)),
               "unreachable destinations \\['lit4'\\] that its workload dual-only does not visit": dict(good, unreachable=("lit4",))}
    for text, kwargs in refused.items():
        with pytest.raises(ValueError, match=text) as caught:
            m.Cell("x", "g", "clipx", **kwargs)
        assert "the cell x" in str(caught.value), "the message names the cell"


def test_the_exit_asked_through_a_proxy_that_takes_names_only_is_read_from_the_record_of_the_proxy_and_of_the_echo():
    echo = [{"service": "echo", "family": 4}]
    assert m.check_exit_asked(names_only_proxy_rows(), echo) is None
    refused = m.check_exit_asked(names_only_proxy_rows("literal_refused"), [])
    assert refused is not None and refused.signature == "exit.asked ours=literal_refused expected=answered through the proxy" and not refused.unmeasured
    never = m.check_exit_asked([r for r in names_only_proxy_rows() if r["port"] != services.HTTPS_PORT], echo)
    assert never is not None and never.signature == "exit.asked ours=not asked expected=answered through the proxy"
    answered_but_not_by_the_echo = m.check_exit_asked(names_only_proxy_rows(), [])
    assert answered_but_not_by_the_echo is not None and answered_but_not_by_the_echo.column == m.EXIT_ASKED_COLUMN


@pytest.mark.parametrize("cell_id", NAMES_ONLY_DUAL_CELLS)
def test_behind_the_proxy_that_takes_names_only_the_outcome_is_judged_against_retail_through_the_same_proxy(cell_id):
    """The outcome of the cell, from its records: today the core asks the exit by address, the proxy refuses it and the launch ends (``launch ours=failed:GeoTimezoneError retail=ok``); a launch that measured its exit
    through the proxy and loaded the dual name where retail through that proxy loaded it reads no difference of the outcome, whatever the family and the protocol it was loaded over (``judge_outcome`` reads none)."""
    cell = m.cell_by_id(cell_id)
    echo = [{"service": "echo", "family": 4}]
    home = home_line_runs(cell)

    def judge(ours, retail):
        return m.judge_cell(cell, ours, {**home, **({cell.ref_outcome.id: retail} if retail is not None else {})}, fake_ports(), lambda a: None)

    retail_ok = run(record([visit("dual", 4, "h2")]))
    failed = judge(run(record(launch_ok=False), proxy_log=names_only_proxy_rows("literal_refused")), retail_ok)
    assert [d.signature for d in failed.differences] == ["launch ours=failed:GeoTimezoneError retail=ok"] and failed.reference_problems == []
    loaded = judge(run(record([visit("dual", 4, "h2")]), proxy_log=names_only_proxy_rows(), echo_log=echo), retail_ok)
    assert loaded.differences == [] and loaded.reference_problems == []
    no_exit = judge(run(record([visit("dual", 4, "h2")]), proxy_log=names_only_proxy_rows("literal_refused")), retail_ok)
    assert [d.column for d in no_exit.differences] == [m.EXIT_ASKED_COLUMN] and no_exit.reference_problems == [], "a page that loaded without the question of the exit going through the proxy is not the outcome"
    other_family = m.judge_outcome(cell, run(record([visit("dual", 6, "h3")]), proxy_log=names_only_proxy_rows(), echo_log=echo), retail_ok, fake_ports(), m.CellResult(cell.id, []))
    assert other_family.differences == [] and other_family.reference_problems == [], "the outcome does not read the family and the protocol"
    assert other_family.readings_ours["tcp.dual"] == "ok/6/h3" and other_family.readings_retail["tcp.dual"] == "ok/4/h2", "shown, never compared by the outcome"
    not_loaded = judge(run(record([visit("dual", outcome="error:net_error")]), proxy_log=names_only_proxy_rows(), echo_log=echo), retail_ok)
    assert [d.signature for d in not_loaded.differences] == ["load.dual ours=error retail=ok"] and not_loaded.reference_problems == []
    never_visited = judge(run(record([]), proxy_log=names_only_proxy_rows(), echo_log=echo), retail_ok)
    assert [d.signature for d in never_visited.differences] == ["load.dual ours=%s retail=ok" % m.UNMEASURED]
    retail_refused = judge(run(record([visit("dual", 4, "h2")]), proxy_log=names_only_proxy_rows(), echo_log=echo), run(record([visit("dual", outcome="error:net_error")])))
    assert retail_refused.differences == [] and len(retail_refused.reference_problems) == 1 and "did not load dual" in retail_refused.reference_problems[0], retail_refused.reference_problems
    both_refused = judge(run(record([visit("dual", outcome="error:net_error")]), proxy_log=names_only_proxy_rows(), echo_log=echo), run(record([visit("dual", outcome="error:net_error")])))
    assert both_refused.differences == [] and len(both_refused.reference_problems) == 1, "a proxy of the lab that refuses what retail sends proves nothing: a problem of the reference, not a difference of ours"
    not_made = judge(run(record([visit("dual", 4, "h2")]), proxy_log=names_only_proxy_rows(), echo_log=echo), None)
    assert not_made.differences == [] and not_made.reference_problems == ["the retail run %s was not made" % cell.ref_outcome.id]


def home_line_runs(cell: m.Cell, family: int = 4) -> Dict[str, m.RunData]:
    """The runs of the home line of the road of ``cell`` (its ``ref_family`` and ``ref_udp``): retail run directly reaches every destination of the workload, the IPv4 literal too, over ``family`` and HTTP/2."""
    rec = record([visit(dest, family, "h2") for dest in m.reads_of(cell.workload)])
    return {ref.id: run(rec) for ref in (cell.ref_family, cell.ref_udp) if ref is not None}


def names_only_ours(cell: m.Cell, family: int = 4, loaded_unreachable: bool = False, **logs: Any) -> m.RunData:
    """Ours behind the proxy that takes names only: every destination of the workload loaded over ``family`` and HTTP/2, but an unreachable one (it does not load unless ``loaded_unreachable``), the exit asked through the proxy."""
    rows = [visit(dest, family, "h2") if dest not in cell.unreachable or loaded_unreachable else visit(dest, outcome="error:net_error") for dest in m.reads_of(cell.workload)]
    return run(record(rows), **{"proxy_log": names_only_proxy_rows(), "echo_log": [{"service": "echo", "family": 4}], **logs})


def names_only_through_the_proxy(cell: m.Cell, not_loaded: Sequence[str] = ()) -> m.RunData:
    """Retail through the same proxy: it loads every destination of the workload that is not in ``not_loaded`` (the unreachable ones of the cell, for one that is as declared)."""
    return run(record([visit(dest, 4, "h2") if dest not in not_loaded else visit(dest, outcome="error:net_error") for dest in m.reads_of(cell.workload)]))


def judge_names_only(cell: m.Cell, ours: m.RunData, through_the_proxy: Optional[m.RunData], home: Optional[Dict[str, m.RunData]] = None) -> m.CellResult:
    refs = {**(home_line_runs(cell) if home is None else home), **({cell.ref_outcome.id: through_the_proxy} if through_the_proxy is not None else {})}
    return m.judge_cell(cell, ours, refs, fake_ports(), lambda a: None)


@pytest.mark.parametrize("cell_id", NAMES_ONLY_CELLS)
def test_a_red_outcome_of_a_cell_behind_the_proxy_that_takes_names_only_is_all_it_says_and_no_reading_is_compared(cell_id):
    cell = m.cell_by_id(cell_id)
    through = names_only_through_the_proxy(cell, cell.unreachable)
    other_family = 6      # a reading that WOULD differ from the home line (IPv4), if the readings were compared
    assert [d.column for d in judge_names_only(cell, names_only_ours(cell, other_family), through).differences] == ["tcp.dual"], "the readings do say it when the outcome is green"
    no_exit = judge_names_only(cell, names_only_ours(cell, other_family, proxy_log=names_only_proxy_rows("literal_refused")), through)
    assert [d.signature for d in no_exit.differences] == ["exit.asked ours=literal_refused expected=answered through the proxy"] and no_exit.reference_problems == []
    not_loaded = judge_names_only(cell, run(record([visit("dual", outcome="error:net_error")] + [visit(d, outcome="error:net_error") for d in cell.unreachable]), proxy_log=names_only_proxy_rows(), echo_log=[{"service": "echo", "family": 4}]), through)
    assert [d.signature for d in not_loaded.differences] == ["load.dual ours=error retail=ok"] and not_loaded.reference_problems == []
    retail_refused = judge_names_only(cell, names_only_ours(cell, other_family), names_only_through_the_proxy(cell, ("dual",) + cell.unreachable))
    assert retail_refused.differences == [] and len(retail_refused.reference_problems) == 1 and "did not load dual" in retail_refused.reference_problems[0], "a problem of the reference says nothing of the readings"


@pytest.mark.parametrize("cell_id", NAMES_ONLY_CELLS)
def test_a_green_outcome_of_a_cell_behind_the_proxy_that_takes_names_only_leaves_the_readings_to_the_home_line_of_the_road(cell_id):
    cell = m.cell_by_id(cell_id)
    through = names_only_through_the_proxy(cell, cell.unreachable)
    equal = judge_names_only(cell, names_only_ours(cell), through)
    assert equal.differences == [] and equal.reference_problems == [], "the same family, protocol and HTTP/3 as the user at home"
    assert equal.readings_ours["tcp.dual"] == "ok/4/h2" == equal.readings_retail["tcp.dual"] and equal.readings_ours["h3.dual"] == "no-h3", "the readings are the ones compared with the home line"
    other_family = judge_names_only(cell, names_only_ours(cell, 6), through)
    assert [d.signature for d in other_family.differences] == ["tcp.dual ours=ok/6/h2 retail=ok/4/h2"] and other_family.reference_problems == [], "a reading that differs from the home line is a difference"
    other_protocol = judge_names_only(cell, run(record([visit("dual", 4, "h3")] + [visit(d, outcome="error:net_error") for d in cell.unreachable]), proxy_log=names_only_proxy_rows(), echo_log=[{"service": "echo", "family": 4}]), through)
    assert {d.column for d in other_protocol.differences} == {"tcp.dual", "h3.dual"}, "the protocol and HTTP/3 are read too, where the outcome reads none"
    no_home = judge_names_only(cell, names_only_ours(cell), through, home={})
    assert no_home.differences == [] and len(no_home.reference_problems) == len(cell.references) - 1 and all("was not made" in p for p in no_home.reference_problems), no_home.reference_problems


def test_the_ip_literal_a_road_that_takes_names_only_cannot_reach_is_declared_by_the_cell_and_red_where_it_loads():
    cell = m.cell_by_id("names-only-literal")
    assert cell.unreachable == ("lit4",) and m.reads_of(cell.workload) == ["dual", "lit4"]
    through = names_only_through_the_proxy(cell, ("lit4",))
    as_declared = judge_names_only(cell, names_only_ours(cell), through)
    assert as_declared.differences == [] and as_declared.reference_problems == [], "dual loads and the IPv4 literal does not, for ours and for retail through the same proxy: the home line, which loads both, is not read for it"
    assert as_declared.readings_ours["tcp.lit4"] == "error" == as_declared.readings_retail["tcp.lit4"] and as_declared.readings_ours["tcp.dual"] == "ok/4/h2", "shown in the readings"
    loads = judge_names_only(cell, names_only_ours(cell, loaded_unreachable=True), through)
    assert [(d.column, d.signature) for d in loads.differences] == [("load.lit4", "load.lit4 ours=ok expected=not loaded")] and loads.reference_problems == []
    retail_loads_it = judge_names_only(cell, names_only_ours(cell), names_only_through_the_proxy(cell))
    assert retail_loads_it.differences == [] and len(retail_loads_it.reference_problems) == 1, "retail through the proxy loaded the literal: the proxy of the lab tunnelled an address, a problem of the reference and no difference of ours"
    assert retail_loads_it.reference_problems[0] == ("the retail run %s through the same proxy loaded lit4 (tcp.lit4 is ok/4/h2): the proxy of the lab tunnelled an address, so it does not take names only and the cell proves nothing" % cell.ref_outcome.id)
    both_load_it = judge_names_only(cell, names_only_ours(cell, loaded_unreachable=True), names_only_through_the_proxy(cell))
    assert [d.signature for d in both_load_it.differences] == [] and len(both_load_it.reference_problems) == 1, "a reference that loads the literal proves nothing: ours loading it is not said to be a difference there"
    dual_refused = judge_names_only(cell, names_only_ours(cell), names_only_through_the_proxy(cell, ("dual", "lit4")))
    assert dual_refused.differences == [] and len(dual_refused.reference_problems) == 1 and "did not load dual" in dual_refused.reference_problems[0] and "tcp.lit4" not in dual_refused.reference_problems[0]
    other_family = judge_names_only(cell, names_only_ours(cell, 6), through)
    assert [d.signature for d in other_family.differences] == ["tcp.dual ours=ok/6/h2 retail=ok/4/h2"], "the readings against the home line do not report lit4, which the home line loads and ours does not"
    outcome = m.judge_outcome(cell, names_only_ours(cell, loaded_unreachable=True), through, fake_ports(), m.CellResult(cell.id, []))
    assert [d.signature for d in outcome.differences] == ["load.lit4 ours=ok expected=not loaded"]


def test_no_entry_of_the_file_of_known_differences_names_the_cells_of_the_proxy_that_takes_names_only():
    """The outcome of these cells is the whole of what they say: a difference of ours there is red, never declared."""
    assert not [e for e in m.read_known()["differences"] if e["cell"] in NAMES_ONLY_CELLS]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the HTTPS record behind a proxy that takes names only and carries no UDP

def udp_source(client: str, family: int, head: bytes, service: str = "hint", port: int = 50000) -> Dict[str, Any]:
    """What the listener of a site writes for the first datagram of a source (``_dualstack_services``, ``event`` ``datagram``)."""
    return {"service": service, "event": "datagram", "transport": "udp", "family": family, "port": 443, "client": client, "source_port": port, "size": 1200, "head": head.hex()}


QUIC_INITIAL = bytes([0xC3, 0, 0, 0, 1, 8, 0, 0])
#: Literals, not names of the matrix: this module is read (its decorators and its constants run) against an older ``_dualstack_matrix`` too, which has none of these names, and a test that guards a defect must reach its assertion there.
PROBE_HEAD = b"LABPROBE"      # ``m.UDP_PROBE``
H3_CELL = "names-only-h3-direct-home"      # ``m.NAMES_ONLY_H3_CELL``
SECOND = "second-context"      # ``m.SECOND_CONTEXT``
IDLE_PREF = "network.http.http3.idle_timeout"      # ``m.H3_IDLE_TIMEOUT_PREF``
PROBES = [udp_source("cli46", 4, PROBE_HEAD), udp_source("cli46", 6, PROBE_HEAD)]


def test_the_cell_of_the_https_record_is_a_home_that_reaches_the_site_behind_a_proxy_that_takes_names_only_and_carries_no_udp():
    cell = m.cell_by_id(m.NAMES_ONLY_H3_CELL)
    road = m.HOME_NAMES_ONLY_SOCKS5_ROAD
    assert cell.group == m.NAMES_ONLY_H3_GROUP != m.NAMES_ONLY_GROUP and cell.net == "cli46" and lab.client(cell.net).direct, "the home has a road to the site: a datagram around the proxy arrives"
    assert cell.road == road and road.names_only and road.kind == proxies.SOCKS5 and road.udp == proxies.UDP_NONE and road.where == m.WHERE_CTX, "the proxy of the class: SOCKS5, names only, UDP ASSOCIATE refused, where a home reaches it"
    assert cell.workload == "hint" and cells.HINT_DESTINATION in m.WORKLOADS["hint"]["destinations"] and m.destination_host(cells.HINT_DESTINATION) == services.HINT_HOST
    assert cell.ref_outcome == m.Reference("cli46", "hint", road=road, reads=(m.H3_IDLE_TIMEOUT_PREF,)), "retail from the same home through the same proxy: the outcome is judged against it, and it reads the idle timeout of its build"
    assert cell.checks == ("exit-asked", m.CONNECT_NAME_CHECK, m.DIRECT_UDP_CHECK, m.CONNECT_START_CHECK) and set(cell.checks) <= set(m.OUTCOME_CHECKS)
    assert cell.windows_key in {key for key in lab.WINDOWS_WHY_OS} and not m.perimeter(cell, "windows").runs and m.perimeter(cell, "linux").runs
    parsed = cells.parse_case(m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb"), cell.side)
    assert parsed["road"]["kind"] == proxies.SOCKS5 and parsed["destinations"] == [cells.HINT_DESTINATION]
    assert [c["name"] for c in m.proxy_configs(m.WHERE_CTX, FAKE_HOST, ("c", "k"), SITE_PORT) if c.get("names_only")] == [road.name]
    assert len(m.UDP_PROBE) == services.UDP_HEAD_BYTES and not m.UDP_PROBE[0] & 0x80, "the probe is not a QUIC packet (the high bit of the first byte)"
    assert cell.contexts == (m.Context(m.SECOND_CONTEXT, road, (cells.HINT_DESTINATION,)),), "a second context of the same browser, on the same road, loads the same page"
    assert parsed["contexts"] == [{"name": m.SECOND_CONTEXT, "road": parsed["road"], "destinations": [cells.HINT_DESTINATION]}], "the case file makes the executor open it and visit the page after the default context"
    assert m.exit_families(cell) == (4,) and m.all_roads().count(road) == 1, "the second context adds no road and no family"


def test_no_datagram_from_the_home_counts_as_zero_only_when_the_listener_heard_the_probe_over_both_families():
    assert m.check_direct_udp(PROBES, "cli46") == [], "the probe heard and nothing else: the count is zero"
    deaf = m.check_direct_udp([], "cli46")
    assert [d.signature for d in deaf] == ["direct.udp.listener ours=unmeasured expected=the datagram of the test counted, over IPv4+6"] and deaf[0].unmeasured, "a listener that heard nothing is red, never a zero"
    half = m.check_direct_udp(PROBES[:1], "cli46")
    assert [d.signature for d in half] == ["direct.udp.listener ours=unmeasured expected=the datagram of the test counted, over IPv6"]
    from_elsewhere = [udp_source("cli4", 4, m.UDP_PROBE), udp_source("cli4", 6, m.UDP_PROBE)]
    assert [d.column for d in m.check_direct_udp(from_elsewhere, "cli46")] == ["direct.udp.listener"], "a probe of another home is not the home's"


@pytest.mark.parametrize("family, service", [(4, "hint"), (6, "hint"), (4, "site")])
def test_a_datagram_that_reaches_the_site_from_the_home_besides_the_probe_is_the_count(family, service):
    leak = udp_source("cli46", family, QUIC_INITIAL, service, 50001)
    found = m.check_direct_udp(PROBES + [leak], "cli46")
    assert [d.signature for d in found] == ["direct.udp.site ours=1 expected=0"] and not found[0].unmeasured
    two = m.check_direct_udp(PROBES + [leak, dict(leak, source_port=50002)], "cli46")
    assert [d.signature for d in two] == ["direct.udp.site ours=2 expected=0"]
    quiet = [udp_source("clipx", 4, QUIC_INITIAL), dict(leak, event="attempt"), dict(leak, service="stun")]
    assert m.check_direct_udp(PROBES + quiet, "cli46") == [], "only a datagram of the home to a site counts: another client, another event and another service do not"


def test_the_connect_of_the_page_is_to_the_name_and_a_connect_to_a_hint_address_is_a_difference():
    def row(target, kind, outcome, port=443):
        return {"proxy": "x", "type": "socks5", "command": "CONNECT", "target_kind": kind, "target": target, "port": port, "outcome": outcome}

    name = row(services.HINT_HOST, "name", "ok")
    assert m.check_connect_name([row("echo.test", "name", "ok"), name], 443) is None
    never = m.check_connect_name([row("echo.test", "name", "ok")], 443)
    assert never is not None and never.unmeasured and never.signature == "connect.name ours=unmeasured expected=a CONNECT to the name of the site"
    for address in (lab.SITE4, lab.SITE6):
        refused = m.check_connect_name([name, row(address, "lit4" if address == lab.SITE4 else "lit6", "literal_refused")], 443)
        assert refused is not None and refused.signature.startswith("connect.name ours=") and "literal_refused" in refused.signature and not refused.unmeasured
    only_address = m.check_connect_name([row(lab.SITE4, "lit4", "literal_refused")], 443)
    assert only_address is not None and "name:ok" in only_address.signature
    assert m.check_connect_name([name], 8443) is not None, "a CONNECT at another port is not the page's"


def h3_connect(target: str, kind: str, outcome: str = "ok") -> Dict[str, Any]:
    """The record of the proxy for a CONNECT of the page ``h3hint.test`` (to its name, or to an address of its record)."""
    return {"proxy": "x", "type": "socks5", "command": "CONNECT", "target_kind": kind, "target": target, "port": HINT_PORT, "outcome": outcome}


QUICK_MS = 6.0      # what a page reads as connectStart when the browser connects as soon as the proxy answers (the 76 lab: ~6 ms)
IDLE_TIMEOUT_S = 30      # the value of the pref in the build the fakes come from; a test that shows the threshold is the pref gives another


def timed(row: Dict[str, Any], connect_start: float) -> Dict[str, Any]:
    """The visit ``row`` with the Navigation Timing of its document as the page reads it (``cells.READ_JS``): ``connectStart`` is ``connect_start`` ms after the start of the navigation."""
    return dict(row, timing={"navigation": {"fetchStart": 0.0, "domainLookupStart": 0.0, "domainLookupEnd": 0.0, "connectStart": connect_start, "requestStart": connect_start + 5.0}, "resources": []})


def with_pref(rec: Dict[str, Any], seconds: Any = IDLE_TIMEOUT_S, name: str = IDLE_PREF) -> Dict[str, Any]:
    """The record ``rec`` as the executor writes it when the case asked the browser for a pref of its build (``build_prefs``, ``cells.pref_reading``)."""
    return dict(rec, build_prefs={name: {"branch": "effective", "value": seconds}})


def names_only_h3_ours(connects: Sequence[Dict[str, Any]], site_log: Sequence[Dict[str, Any]], first: Optional[Dict[str, Any]] = None, second: Optional[Dict[str, Any]] = None,
                       seconds: Any = IDLE_TIMEOUT_S, **more: Any) -> m.RunData:
    """Ours in the cell of the HTTPS record: the page loaded over HTTP/2 in the default context and again in the second context of the same browser (``first`` and ``second`` are the visits when a test gives them, each connecting
    at once, ``QUICK_MS``, when it does not), the exit asked through the proxy, ``connects`` the CONNECTs of the page and ``site_log`` what the listener of the site counted; the pref of the idle timeout of its build is ``seconds``."""
    visits = [first or timed(visit(cells.HINT_DESTINATION, 4, "h2"), QUICK_MS), second or timed(visit(cells.HINT_DESTINATION, 4, "h2", context=SECOND), QUICK_MS)]
    return run(with_pref(record(visits), seconds), proxy_log=[names_only_proxy_rows()[0]] + list(connects), echo_log=[{"service": "echo", "family": 4}], site_log=list(site_log), **more)


def names_only_h3_through(seconds: Any = IDLE_TIMEOUT_S, connect_start: float = QUICK_MS) -> m.RunData:
    """Retail through the same proxy (the reference of the outcome and the meter of the load): it loaded the page, its ``connectStart`` read ``connect_start`` ms, and the idle timeout of its build is ``seconds``."""
    return run(with_pref(record([timed(visit(cells.HINT_DESTINATION, 4, "h2"), connect_start)]), seconds))


def the_cell_of_the_https_record() -> m.Cell:
    """The cell by its id, as a literal: a catalogue that has none is an assertion that fails, not an error of a name."""
    found = [c for c in m.cells_catalogue() if c.id == H3_CELL]
    assert found, "the catalogue has no cell %s: no cell loads the page whose HTTPS record announces h3 behind a SOCKS5 proxy that takes names only and carries no UDP" % H3_CELL
    return found[0]


@pytest.mark.parametrize("connects, site_log, signatures", [
    pytest.param([h3_connect(services.HINT_HOST, "name")], PROBES + [udp_source("cli46", 4, QUIC_INITIAL, "hint", 50001)], ["direct.udp.site ours=1 expected=0"], id="a-datagram-reaches-the-site-direct"),
    pytest.param([h3_connect(lab.SITE4, "lit4")], PROBES, ["connect.name ours=lit4:ok expected=name:ok only"], id="the-connect-is-to-an-address-instead-of-the-name"),
])
def test_a_page_that_loaded_is_red_when_a_datagram_reached_the_site_direct_or_the_connect_was_to_an_address(connects, site_log, signatures):
    """The two checks of the cell of the HTTPS record are judged by ``judge_outcome`` (through ``judge_cell``): the same run with the CONNECT to the name and nothing but the probe at the site is green, and each of the two
    readings alone makes it red, whatever else the page did (it loaded, and the exit was asked through the proxy)."""
    cell = the_cell_of_the_https_record()
    through = names_only_h3_through()
    green = m.judge_outcome(cell, names_only_h3_ours([h3_connect(services.HINT_HOST, "name")], PROBES), through, fake_ports(), m.CellResult(cell.id, []))
    assert green.differences == [] and green.reference_problems == []
    red = judge_names_only(cell, names_only_h3_ours(connects, site_log), through)
    assert [d.signature for d in red.differences] == signatures and red.reference_problems == []


def timed_out(context: str) -> Dict[str, Any]:
    return visit(cells.HINT_DESTINATION, outcome="error:timeout", context=context)


@pytest.mark.parametrize("first, second, signatures", [
    pytest.param(None, timed_out(SECOND), ["load.ctx:second-context/h3hint ours=error retail=ok"], id="the-second-context-does-not-load"),
    pytest.param(None, {**visit(cells.HINT_DESTINATION, 4, "h2", context="elsewhere")}, ["load.ctx:second-context/h3hint ours=unmeasured retail=ok"], id="the-second-context-never-loaded-the-page"),
    pytest.param(timed_out(cells.DEFAULT_CONTEXT), None, ["load.h3hint ours=error retail=ok"], id="the-first-context-does-not-load-and-the-second-does"),
])
def test_the_page_of_the_second_context_of_the_same_browser_is_judged_as_the_first_and_a_red_says_which_context_did_not_load(first, second, signatures):
    """What the first answers of the DoH set in the browser is in force for the second context and not for the first: the page loads in the first and its lookups never answer in the second. The load of each context is a column
    of its own, so a red says which one failed: ``load.h3hint`` is the default context, ``load.ctx:second-context/h3hint`` the second."""
    cell = m.cell_by_id(m.NAMES_ONLY_H3_CELL)
    through = names_only_h3_through()
    green = m.judge_outcome(cell, names_only_h3_ours([h3_connect(services.HINT_HOST, "name")], PROBES), through, fake_ports(), m.CellResult(cell.id, []))
    assert green.differences == [] and green.reference_problems == [] and green.readings_ours["ctx:second-context/tcp.h3hint"].startswith("ok/4"), "both contexts loaded: nothing is red, and the second one is shown"
    red = judge_names_only(cell, names_only_h3_ours([h3_connect(services.HINT_HOST, "name")], PROBES, first=first, second=second), through)
    assert [d.signature for d in red.differences] == signatures and red.reference_problems == []


def test_a_cell_judged_on_the_outcome_takes_no_context_but_a_second_one_of_its_own_browser_on_its_road_and_workload():
    cell = m.cell_by_id(m.NAMES_ONLY_H3_CELL)
    other = m.road(proxies.SOCKS5, proxies.V4, proxies.UDP_NONE, where=m.WHERE_CTX)
    assert other != cell.road
    for text, context in (("another road", m.Context(m.SECOND_CONTEXT, other, (cells.HINT_DESTINATION,))), ("another name", m.Context("c", cell.road, (cells.HINT_DESTINATION,))),
                          ("another destination", m.Context(m.SECOND_CONTEXT, cell.road, ("dual",)))):
        with pytest.raises(ValueError, match="has a ref_outcome and contexts") as caught:
            dataclasses.replace(cell, contexts=(context,))
        assert "the cell %s" % cell.id in str(caught.value), text
    assert dataclasses.replace(cell, contexts=()).contexts == () and dataclasses.replace(cell).contexts == cell.contexts


# ---------------------------------------------------------------------------------------------------------------------------------------------- the page that waits for the idle timeout of HTTP/3 (connectStart)

FIRST_CONTEXT = cells.DEFAULT_CONTEXT
#: ``(context, the prefix of its columns)``: the first context and the second one of the same browser, each with the column of its own.
CONTEXTS = [pytest.param(FIRST_CONTEXT, "", id="first-context"), pytest.param(SECOND, "ctx:second-context/", id="second-context")]


def ours_connecting(first_ms: float, second_ms: float, seconds: Any = IDLE_TIMEOUT_S) -> m.RunData:
    """Ours in the cell of the HTTPS record: the page loaded in each context, its ``connectStart`` read ``first_ms`` and ``second_ms``, and the pref of the idle timeout of its build is ``seconds``."""
    return names_only_h3_ours([h3_connect(services.HINT_HOST, "name")], PROBES, first=timed(visit(cells.HINT_DESTINATION, 4, "h2"), first_ms),
                              second=timed(visit(cells.HINT_DESTINATION, 4, "h2", context=SECOND), second_ms), seconds=seconds)


def judged_h3(ours: m.RunData, through: m.RunData) -> m.CellResult:
    cell = the_cell_of_the_https_record()
    return m.judge_outcome(cell, ours, through, fake_ports(), m.CellResult(cell.id, []))


def in_context(context: str, ms: float) -> Tuple[float, float]:
    """``(the connectStart of the first context, of the second)`` when ``context`` reads ``ms`` and the other connects at once."""
    return (ms, QUICK_MS) if context == FIRST_CONTEXT else (QUICK_MS, ms)


def kind_of(result: m.CellResult) -> str:
    """``green`` (nothing is red), ``red`` (one difference that is not unmeasured: the page waited), ``blocked`` (one that is unmeasured and reads ``blocked: ``), ``unmeasured`` or ``other``, with the signatures."""
    found = result.differences
    if not found and not result.reference_problems:
        return "green"
    if len(found) == 1 and not result.reference_problems:
        d = found[0]
        if not d.unmeasured and "waited for the HTTP/3 idle timeout" in d.signature:
            return "red"
        if d.unmeasured and " ours=blocked: " in d.signature:
            return "blocked"
        if d.unmeasured and " ours=unmeasured " in d.signature:
            return "unmeasured"
    return "other: %s %s" % ([d.signature for d in found], result.reference_problems)


@pytest.mark.parametrize("seconds", [30, 10])
def test_a_page_that_connects_as_soon_as_the_proxy_answers_is_green_in_each_context_and_its_connect_start_is_shown(seconds):
    """Both contexts connect at once and retail through the same proxy too, whatever the idle timeout of the build is: nothing is red, and what each page read is in the report."""
    result = judged_h3(ours_connecting(QUICK_MS, QUICK_MS, seconds), names_only_h3_through(seconds))
    assert result.differences == [] and result.reference_problems == [], [d.signature for d in result.differences] + result.reference_problems
    assert result.readings_ours.get("connect.h3hint") == "6 ms" and result.readings_ours.get("connect.ctx:second-context/h3hint") == "6 ms", "ours: the connectStart of each context is shown: %s" % result.readings_ours
    assert result.readings_retail.get("connect.h3hint") == "6 ms", "retail's reading, the meter of the load, is shown: %s" % result.readings_retail


@pytest.mark.parametrize("context, prefix", CONTEXTS)
@pytest.mark.parametrize("seconds, ms", [(30, 30096), (10, 10100)])
def test_a_page_that_waited_for_the_http3_idle_timeout_of_its_build_is_red_in_the_context_that_waited(context, prefix, seconds, ms):
    """The defect of engine 76: the page loads, and the browser began to connect only after the idle timeout of HTTP/3 (connectStart ~30096 ms against ~6). The column says which context waited; the other one is not touched."""
    first, second = in_context(context, ms)
    result = judged_h3(ours_connecting(first, second, seconds), names_only_h3_through(seconds))
    column = "connect.%sh3hint" % prefix
    assert [d.signature for d in result.differences] == ["%s ours=%d ms expected=below %d ms: the page waited for the HTTP/3 idle timeout of the build (network.http.http3.idle_timeout = %d s)" % (column, ms, seconds * 1000, seconds)], \
        "a connectStart of %d ms in the %s with an idle timeout of %d s: the page waited for it" % (ms, context, seconds)
    assert not result.differences[0].unmeasured and result.reference_problems == [], "a wait is a defect of the page, not an unmeasured reading, and the meter is fine"


@pytest.mark.parametrize("ms, seconds, expected", [
    (8000, 30, "green"), (8000, 10, "blocked"), (12000, 30, "green"), (12000, 10, "red"), (14999, 30, "green"), (15000, 30, "blocked"), (29999, 30, "blocked"), (30000, 30, "red"), (4999, 10, "green"), (5000, 10, "blocked"),
])
def test_the_threshold_is_half_of_the_idle_timeout_the_browser_reports_and_the_whole_of_it_and_no_number_of_the_test(ms, seconds, expected):
    """The same time is read differently by a build whose pref says 30 s and one that says 10 s: half of the pref (inclusive) and the pref (inclusive) are the two edges, taken from the record of ours."""
    result = judged_h3(ours_connecting(ms, QUICK_MS, seconds), names_only_h3_through(seconds))
    assert kind_of(result) == expected, "connectStart %d ms with network.http.http3.idle_timeout = %d s: expected %s, got %s" % (ms, seconds, expected, kind_of(result))


@pytest.mark.parametrize("context, prefix", CONTEXTS)
def test_a_page_between_half_the_idle_timeout_and_the_whole_of_it_is_blocked_in_the_column_of_its_context_and_never_green(context, prefix):
    first, second = in_context(context, 20000)
    result = judged_h3(ours_connecting(first, second), names_only_h3_through())
    assert kind_of(result) == "blocked", [d.signature for d in result.differences]
    d = result.differences[0]
    assert d.column == "connect.%sh3hint" % prefix and d.signature.startswith("%s ours=blocked: " % d.column) and "20000 ms" in d.signature and "15000 ms" in d.signature, d.signature


def kinds_by_column(result: m.CellResult) -> Dict[str, List[str]]:
    """What each difference of ``result`` says, by column: ``unequal`` (the two idle timeouts differ), ``blocked``, ``red`` (the page waited), ``unmeasured`` or ``other``."""
    out: Dict[str, List[str]] = {}
    for d in result.differences:
        kind = ("unequal" if "expected=the same idle timeout" in d.signature else "blocked" if " ours=blocked: " in d.signature else "red" if "waited for the HTTP/3 idle timeout" in d.signature
                else "unmeasured" if d.unmeasured else "other")
        out.setdefault(d.column, []).append(kind)
    return out


BOTH_COLUMNS = ("connect.h3hint", "connect.ctx:second-context/h3hint")


@pytest.mark.parametrize("meter_ms, meter_seconds, seconds, expected", [
    pytest.param(16000, 30, 30, ["blocked"], id="retail-reads-half-of-the-timeout-both-builds-share"),
    pytest.param(6000, 10, 30, ["unequal", "blocked"], id="retail-reads-half-of-its-own-smaller-timeout"),
    pytest.param(5000, 30, 10, ["unequal", "blocked"], id="retail-reads-half-of-OURS-which-is-the-smaller-one"),
    pytest.param(4999, 30, 10, ["unequal"], id="retail-reads-less-than-half-of-the-smaller-one"),
])
def test_a_slow_load_of_retail_through_the_same_proxy_blocks_the_verdict_from_half_of_the_smaller_of_the_two_idle_timeouts(meter_ms, meter_seconds, seconds, expected):
    """Retail is the meter of the load: when it reads half of the SMALLER idle timeout of the two builds or more, ours reading 6 ms in either context is not shown to be quick, and a green would be a claim nothing supports."""
    result = judged_h3(ours_connecting(QUICK_MS, QUICK_MS, seconds), names_only_h3_through(meter_seconds, meter_ms))
    assert kinds_by_column(result) == {column: expected for column in BOTH_COLUMNS}, [d.signature for d in result.differences]
    assert all(d.unmeasured for d in result.differences if " ours=blocked: " in d.signature), "a blocked reading cannot be declared away"
    assert all(d.signature.startswith("%s ours=blocked: retail through the same proxy read %d ms" % (d.column, meter_ms)) for d in result.differences if " ours=blocked: " in d.signature), [d.signature for d in result.differences]


@pytest.mark.parametrize("seconds, meter_seconds", [(30, 10), (10, 30)])
def test_an_idle_timeout_of_ours_that_is_not_the_one_of_retail_is_red_by_itself_in_each_column(seconds, meter_seconds):
    """A site reads the idle timeout on the wire (the QUIC transport parameter max_idle_timeout): two builds that hold different values are a difference whatever the page did, and it is not an unmeasured reading."""
    result = judged_h3(ours_connecting(QUICK_MS, QUICK_MS, seconds), names_only_h3_through(meter_seconds))
    assert [(d.column, d.signature) for d in result.differences] == [
        (column, "%s ours=%d s retail=%d s expected=the same idle timeout (network.http.http3.idle_timeout): a site reads it on the wire, in the QUIC transport parameter max_idle_timeout" % (column, seconds, meter_seconds)) for column in BOTH_COLUMNS]
    assert not any(d.unmeasured for d in result.differences) and result.reference_problems == []


@pytest.mark.parametrize("column, signature, unmeasured", [
    pytest.param("connect.h3hint", "connect.h3hint ours=30096 ms expected=below 30000 ms: the page waited for the HTTP/3 idle timeout of the build (network.http.http3.idle_timeout = 30 s)", False, id="the-page-waited"),
    pytest.param("connect.ctx:second-context/h3hint", "connect.ctx:second-context/h3hint ours=blocked: connectStart 20000 ms is between half of the idle timeout and the whole of it expected=below 15000 ms", True, id="blocked"),
    pytest.param("connect.h3hint", "connect.h3hint ours=30 s retail=10 s expected=the same idle timeout (network.http.http3.idle_timeout)", False, id="the-two-timeouts-differ"),
])
def test_a_difference_of_the_time_of_a_page_cannot_be_declared_in_the_file_of_known_differences(column, signature, unmeasured):
    """The time of the page is a defect of the page and not a difference to wait for: the file refuses the entry, and the verdict neither takes it nor lets it close the difference."""
    cell = H3_CELL
    problems = m.known_problems(file_of(entry(cell, signature)), IDS, file_of(), "present")
    assert any("the time of a page" in p and "cannot be declared" in p for p in problems), problems
    verdict = m.judge([m.CellResult(cell, [m.Difference(column, signature, unmeasured)])], [entry(cell, signature)], {}, [cell], engine=75, system="linux")
    assert [row["status"] for row in verdict.rows] == ["unmeasured" if unmeasured else "differs"], "the entry does not declare it: %s" % verdict.rows
    assert any("declares the time of a page" in red and "cannot be declared" in red for red in verdict.red), verdict.red


@pytest.mark.parametrize("context, prefix", CONTEXTS)
def test_the_column_that_check_connect_start_gives_to_a_difference_is_a_column_of_the_time_of_a_page(context, prefix):
    """The columns of the time of a page are the ones ``check_connect_start`` names, built by the same function: a page that waited is a difference in the column ``is_time_column`` recognises."""
    first, second = in_context(context, 30096)
    result = judged_h3(ours_connecting(first, second), names_only_h3_through())
    assert [d.column for d in result.differences] == ["connect.%sh3hint" % prefix] == [m.connect_start_column(prefix, "h3hint")], [d.signature for d in result.differences]
    assert m.is_time_column(result.differences[0].column)


def test_the_columns_of_the_time_of_a_page_are_the_two_that_the_cell_of_the_https_record_reads_and_no_other():
    assert m.time_columns() == {"connect.h3hint", "connect.ctx:second-context/h3hint"}, sorted(m.time_columns())
    assert all(m.is_time_column(column) for column in ("connect.h3hint", "connect.ctx:second-context/h3hint"))


@pytest.mark.parametrize("column", ["connect.name", "connect.target", "connect.refused", "connect.absolute", "connect.error", "connect.allowed"])
def test_a_column_of_the_connect_of_the_proxy_that_begins_with_connect_is_not_the_time_of_a_page(column):
    """Only the columns of ``check_connect_start`` are the time of a page: the other checks of the CONNECT of the proxy begin with the same word and are differences that can be declared."""
    assert not m.is_time_column(column)


def test_the_file_of_known_differences_declares_no_time_of_a_page_and_keeps_the_entry_of_the_connect_target_of_the_preconnect():
    """The entry ``connect.target ours=name expected=literal`` of the cell ``preconnect-http-proxy`` is a difference of the CONNECT of the proxy, not the time of a page: ``known_problems`` does not refuse it."""
    raw = m.read_known()
    problems = m.known_problems(raw, m.judged_ids(), raw, "present")
    assert [p for p in problems if "the time of a page" in p] == [], problems
    declared = [e for e in raw["differences"] if e["cell"] == "preconnect-http-proxy" and e["signature"] == "connect.target ours=name expected=literal"]
    assert len(declared) == 1 and not m.is_time_column("connect.target")


def without_pref(run_data: m.RunData) -> m.RunData:
    run_data.record.pop("build_prefs")
    return run_data


def pref_of(run_data: m.RunData, value: Any) -> m.RunData:
    run_data.record["build_prefs"][IDLE_PREF]["value"] = value
    return run_data


def without_timing(run_data: m.RunData) -> m.RunData:
    for row in run_data.record["visits"]:
        row.pop("timing", None)
    return run_data


def timing_without_connect_start(run_data: m.RunData) -> m.RunData:
    for row in run_data.record["visits"]:
        row["timing"]["navigation"]["connectStart"] = None
    return run_data


@pytest.mark.parametrize("ours, expected_what", [
    pytest.param(lambda: without_pref(ours_connecting(QUICK_MS, QUICK_MS)), "the pref network.http.http3.idle_timeout of the build, read from the browser", id="ours-has-no-pref"),
    pytest.param(lambda: pref_of(ours_connecting(QUICK_MS, QUICK_MS), "unmeasured"), "the pref network.http.http3.idle_timeout of the build, read from the browser", id="the-browser-held-no-pref"),
    pytest.param(lambda: pref_of(ours_connecting(QUICK_MS, QUICK_MS), 0), "the pref network.http.http3.idle_timeout of the build, read from the browser", id="the-pref-is-no-timeout"),
    pytest.param(lambda: without_timing(ours_connecting(QUICK_MS, QUICK_MS)), "the connectStart of the navigation of the page", id="the-page-gave-no-timing"),
    pytest.param(lambda: timing_without_connect_start(ours_connecting(QUICK_MS, QUICK_MS)), "the connectStart of the navigation of the page", id="the-timing-has-no-connectStart"),
])
def test_a_pref_or_a_connect_start_the_record_of_ours_does_not_hold_is_unmeasured_in_each_context_and_never_an_agreement(ours, expected_what):
    result = judged_h3(ours(), names_only_h3_through())
    assert [d.signature for d in result.differences] == ["connect.h3hint ours=unmeasured expected=%s" % expected_what, "connect.ctx:second-context/h3hint ours=unmeasured expected=%s" % expected_what], [d.signature for d in result.differences]
    assert all(d.unmeasured for d in result.differences), "an unmeasured reading cannot be declared away"


@pytest.mark.parametrize("meter", [pytest.param(lambda: without_pref(names_only_h3_through()), id="retail-has-no-pref"), pytest.param(lambda: without_timing(names_only_h3_through()), id="retail-has-no-timing"),
                                   pytest.param(lambda: pref_of(names_only_h3_through(), 0), id="retail-pref-is-no-timeout")])
def test_a_meter_that_the_retail_run_did_not_read_is_a_problem_of_the_reference_and_never_a_green(meter):
    result = judged_h3(ours_connecting(QUICK_MS, QUICK_MS), meter())
    assert result.differences == [] and len(result.reference_problems) == 1, "the problem of the meter is said once: %s %s" % ([d.signature for d in result.differences], result.reference_problems)
    assert "the meter of the load is broken" in result.reference_problems[0] and "load of h3hint" in result.reference_problems[0], result.reference_problems


def test_a_visit_that_did_not_load_says_so_by_its_own_column_and_has_no_connect_start_to_judge():
    result = judged_h3(names_only_h3_ours([h3_connect(services.HINT_HOST, "name")], PROBES, first=timed_out(FIRST_CONTEXT)), names_only_h3_through())
    assert [d.signature for d in result.differences] == ["load.h3hint ours=error retail=ok"], "the load is red once; no time is read of a page that did not load"


@pytest.mark.parametrize("probe, site_log, expected", [
    pytest.param({"counted": False, "guard_s": 60.0}, [], ["direct.udp.listener ours=blocked: the listener of the site counted no datagram of the test within the guard of 60 s expected=the datagram of the test counted, over IPv4+6"], id="the-guard-ended-the-wait"),
    pytest.param({"counted": False, "guard_s": 60.0}, PROBES[:1], ["direct.udp.listener ours=blocked: the listener of the site counted no datagram of the test within the guard of 60 s expected=the datagram of the test counted, over IPv6"], id="the-guard-ended-after-one-family"),
    pytest.param({"counted": True, "guard_s": 60.0}, [], ["direct.udp.listener ours=unmeasured expected=the datagram of the test counted, over IPv4+6"], id="the-wait-ended-by-itself-and-the-record-has-no-probe"),
])
def test_a_guard_that_ended_the_wait_for_the_probe_is_blocked_and_never_the_unmeasured_of_a_listener_that_was_shown_deaf(probe, site_log, expected):
    ours = names_only_h3_ours([h3_connect(services.HINT_HOST, "name")], site_log)
    ours.record["udp_probe"] = probe
    result = judged_h3(ours, names_only_h3_through())
    assert [d.signature for d in result.differences] == expected, [d.signature for d in result.differences]
    assert all(d.unmeasured for d in result.differences), "red, and never an outcome of the comparison"
    ended = [d for d in result.differences if " ours=blocked: " in d.signature]
    assert bool(ended) == (probe["counted"] is False) and all(cells.is_blocked(d.signature.split(" ours=")[1]) for d in ended), "a guard that ended reads blocked, as the visits that a guard ended do"


def test_the_cell_of_the_https_record_asks_the_browser_for_the_idle_timeout_of_its_build_and_so_does_retail_through_its_proxy():
    cell = the_cell_of_the_https_record()
    assert "connect-start" in cell.checks, "the cell has the time check: %s" % (cell.checks,)
    assert getattr(cell.ref_outcome, "reads", None) == (IDLE_PREF,), "retail through the same proxy reads the pref of its build too: it is the meter of the load"
    ours_case = m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb")
    retail_case = m.build_reference_case(cell.ref_outcome, fake_ports(), "ca.pem")
    assert ours_case.get("read_prefs") == [IDLE_PREF] and retail_case.get("read_prefs") == [IDLE_PREF], "both case files name the pref, so both records carry it (ours: %s, retail: %s)" % (ours_case.get("read_prefs"), retail_case.get("read_prefs"))
    assert cells.parse_case(ours_case, cell.side).get("read_prefs") == [IDLE_PREF] and cells.parse_case(retail_case, "retail").get("read_prefs") == [IDLE_PREF]
    assert "read_prefs" not in m.build_reference_case(cell.ref_family, fake_ports(), "ca.pem"), "the home line is not asked for it"
    with pytest.raises(ValueError, match="does not read network.http.http3.idle_timeout"):
        dataclasses.replace(cell, ref_outcome=m.Reference("cli46", "hint", road=cell.road))
