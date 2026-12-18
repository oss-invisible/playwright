"""Wrapper#651 in the network of the lab: with IPv6 off in ours (``network.dns.disableIPv6``) and on in retail, the cell is red, ``tcp.dual ours=ok/4 retail=ok/6``.

The control of the lab (``he.control``) must not hide that class of defect, and the network of the lab must not make the two browsers agree on a family that only the lab chose. Ours with IPv6 off asks the lab's DNS for the
A of the names and never for the AAAA; retail, with IPv6, is given the AAAA at once and the A held, and connects over IPv6. The control of each run is green (ours has no second answer to order, retail's were given the
network); the difference is what the column ``tcp.<dest>`` reads, and the verdict is red for it. A matrix that read ok/4 for both because the lab held the AAAA of the names would have lost the defect: the twin cell
(AAAA held) reads ok/4 for both browsers when both ask for both types, and ok/4 against ok/6 here, where one of them asks for the A alone.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_heorder as he  # noqa: E402
import _dualstack_matrix as m  # noqa: E402
from test_dualstack_matrix_verdict import declared, fake_ports, record, standard_record, standard_visits, visit  # noqa: E402
from test_the_dualstack_control_reads_what_happy_eyeballs_was_given import HOST, served, unheld_log  # noqa: E402

pytestmark = pytest.mark.unit

STARTED = 1_800_000_000.0
ZONE = {m.address_seen("cli46", 6): "Europe/Lisbon"}


def lab_input(types: List[str]) -> List[Dict[str, Any]]:
    """The questions of the lab on the network of the cell (nothing is held) for the types the browser asked."""
    return [row for row in unheld_log(STARTED) if row["type"] in types]


def folder(tmp_path: Path, name: str) -> Path:
    (tmp_path / name).mkdir()
    return tmp_path / name


def run_with(rec: Dict[str, Any], log: List[Dict[str, Any]], logs: List[Path], flag: bool = False) -> m.RunData:
    return m.RunData(rec, declared(1) if flag else None, dns_log=log, mozlog=logs)


def test_ours_with_ipv6_off_reads_ipv4_where_retail_reads_ipv6_and_the_cell_is_red_with_both_controls_green(tmp_path):
    cell = m.cell_by_id("direct-cli46")
    retail_record = standard_record()
    ours_record = record(standard_visits(dual=4, h3hint=4), standard_record()["webrtc"], standard_record()["session"])
    ours = run_with(ours_record, lab_input(["A"]), served(folder(tmp_path, "ours"), STARTED, {"A": 0.003}), flag=True)      # IPv6 off: the A alone was asked
    retail_log = served(folder(tmp_path, "retail"), STARTED, {"AAAA": 0.003})
    retail = run_with(retail_record, lab_input(["A", "AAAA"]), retail_log)
    result = m.judge_cell(cell, ours, {cell.ref_family.id: retail}, fake_ports(), ZONE.get)
    assert result.reference_problems == [], "the network of both runs is the lab's: the control has nothing to say, the browsers differ"
    assert [d.signature for d in result.differences if d.column == "tcp.dual"] == ["tcp.dual ours=ok/4/h2 retail=ok/6/h2"]
    verdict = m.judge([result], [], {cell.id: m.Perimeter()}, [cell.id], system="linux")
    assert verdict.red and any("tcp.dual ours=ok/4/h2 retail=ok/6/h2" in line for line in verdict.red), "an undeclared difference is red: the old lab read ok/6 for both only by chance, the new one cannot hide it"


def test_the_same_cell_with_ipv6_on_in_both_is_green_in_the_network_of_the_lab(tmp_path):
    cell = m.cell_by_id("direct-cli46")
    both = lab_input(["A", "AAAA"])
    ours = run_with(standard_record(), both, served(folder(tmp_path, "ours"), STARTED, {"AAAA": 0.003}), flag=True)
    retail = run_with(standard_record(), both, served(folder(tmp_path, "retail"), STARTED, {"AAAA": 0.003}))
    result = m.judge_cell(cell, ours, {cell.ref_family.id: retail}, fake_ports(), ZONE.get)
    assert result.reference_problems == [] and [d for d in result.differences if d.column.startswith("tcp.")] == []
    assert result.readings_ours["he.control"] == "ok" and result.readings_retail["he.control"] == "ok"
