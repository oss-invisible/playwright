"""A run of the cells of the class ``http-522-after-three-seconds-to-connect-by-name`` that owes the request does not close its browser until the double has recorded a CONNECT to the name of the chain: retail in every cell, ours
on the road that takes names only.

The CONNECT the rule acts on is asked by the browser in its own background (the fetch of Remote Settings), after the page was read: a run that closed at once left the double with no record of the name, the rule did
not fire in the leg and the cell was a lab error that said nothing of ours. What is held:

* the wait is an event of the double's log: the run is closed only after a CONNECT by name to ``failing_name()`` was written beyond those that were there when the run started, whatever its outcome (``scripted_reply`` or
  ``client_gone``); a record of another name, of another command or of another road does not end it;
* a record that does not come before the guard (``_dualstack_cells.SETTLE_DEADLINE_S``, the one the lab has for an event it waits for in a record; put to zero here, so no test waits) leaves the run closing as it was, and
  the cell is a lab error (``rule_fired``, ``verify_class_rule_fired``), never a difference of ours;
* only a road of this class waits (``retail_waits_for`` of the module, the optional name of the contract of ``_proxy_classes``): the retail reference of each of its cells and ours where its leg is owed; every other
  reference and cell is given no wait, and a run with no wait reads no log and pauses for nothing;
* the contract (``check_rule_contract``) accepts the name and refuses a form it does not allow.

No test sleeps, reads a clock or asserts a number of seconds.
"""
from __future__ import annotations

import json
import types
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

import _dualstack_cells as cells
import _dualstack_matrix as m
import _dualstack_proxies as px
import _proxy_class_522_late as late522
import _proxy_classes as pc
from test_proxy_classes import _a_module_and_one_class_of_it, _fake_module

pytestmark = pytest.mark.unit

PORTS = m.Ports(1, 443, 2, 3, {r.name: ("127.0.0.1", 40000 + n) for n, r in enumerate(m.all_roads())}, 5, 6)
CELL_IDS = ("http-522-late-v4first", "http-522-late-v6first", "http-522-late-names-only")


def the_cell(cell_id: str = CELL_IDS[0]) -> Any:
    return next(cell for cell in late522.cells() if cell.id == cell_id)


def write(path: Path, road: str, target: str, outcome: str = px.SCRIPTED_REPLY, command: str = "CONNECT", kind: str = px.KIND_NAME) -> None:
    """A record as ``Proxy._record`` writes it."""
    config = px.ProxyConfig(name=road, kind=px.HTTP, host="127.0.0.1")
    records: List[Dict[str, Any]] = []
    px.Proxy._record(types.SimpleNamespace(log=records.append, config=config), command, outcome, kind=kind, target=target, port=443, order=1)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(records[0]) + "\n")


class QuitSession:
    """The ``RetailSession`` of the double, as ``close_retail`` uses it (``RetailTab.session``): ``quit`` ends the browser and answers its exit code; the order of the close is the ``closed`` of ``events``."""

    def quit(self, seconds: float) -> int:
        return 0


class RetailTab(cells.Tab):
    """A retail tab whose looks are the steps of the wait: ``at_look`` says what the browser's background does at each one. It has a ``session`` as the real ``cells.RetailTab`` has, for ``run_side`` closes it."""

    def __init__(self, events: List[str], at_look: Dict[int, Any]) -> None:
        self.events, self.at_look, self.looks = events, at_look, 0
        self.session = QuitSession()

    def pause(self) -> None:
        self.looks += 1
        self.events.append("look")
        action = self.at_look.get(self.looks)
        if action is not None:
            action()
            self.events.append("written")


def retail_case(cell: Any, log: Path) -> Dict[str, Any]:
    return cells.parse_case(m.build_reference_case(cell.ref_outcome, PORTS, "ca.pem", proxy_logs=[str(log)]), "retail")


def run_retail(monkeypatch: Any, case: Dict[str, Any], tab: RetailTab, events: List[str]) -> Dict[str, Any]:
    """``run_side`` of retail with no browser: the browser is ``tab``, its close is ``closed`` in ``events``, and the page was read (``measure_tabs`` is ``read``)."""

    def open_retail(stack: Any, given: Dict[str, Any]) -> cells.Opened:
        stack.callback(events.append, "closed")
        return cells.Opened(tab)

    monkeypatch.setitem(cells.OPENERS, "retail", open_retail)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, given, record: events.append("read"))
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", case, record)
    return record


@pytest.mark.parametrize("cell_id", CELL_IDS)
def test_ours_waits_for_the_connect_in_the_cell_where_its_leg_is_owed_and_in_no_other(cell_id):
    """RED on the code that gave ours no wait: on the road that takes names only ours asks the chain by name in its own background, as retail does, and a run that closed when its page was read left the double with no
    record of the name (run 53140639922, the cell was a lab error). The two roads of addresses owe nothing on the leg of ours, so there is nothing to wait for."""
    cell = the_cell(cell_id)
    case = m.build_case(cell, PORTS, "ca.pem", "g.mmdb", proxy_logs=["a.jsonl"])
    if cell_id == "http-522-late-names-only":
        assert case["wait_for_record"] == {"logs": ["a.jsonl"], "match": {"command": "CONNECT", "target_kind": px.KIND_NAME, "target": late522.failing_name(), "proxy": cell.road.name}}
        assert cells.parse_case(case, "ours")["wait_for_record"] == case["wait_for_record"]
    else:
        assert "wait_for_record" not in case


def test_the_run_of_ours_is_closed_only_after_the_connect_to_the_chain_host_is_in_the_log(monkeypatch, tmp_path):
    cell, log = the_cell("http-522-late-names-only"), tmp_path / "proxies.jsonl"
    events: List[str] = []
    tab = RetailTab(events, {2: lambda: write(log, cell.road.name, late522.failing_name(), px.CLIENT_GONE)})

    def open_ours(stack: Any, given: Dict[str, Any]) -> cells.Opened:
        stack.callback(events.append, "closed")
        return cells.Opened(tab)

    monkeypatch.setitem(cells.OPENERS, "ours", open_ours)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, given, record: events.append("read"))
    cells.run_side("ours", cells.parse_case(m.build_case(cell, PORTS, "ca.pem", "g.mmdb", proxy_logs=[str(log)]), "ours"), cells.new_record("ours", "unit"))
    assert events == ["read", "look", "look", "written", "closed"], events


def test_the_retail_run_is_closed_only_after_the_connect_to_the_chain_host_is_in_the_log(monkeypatch, tmp_path):
    """RED on the code that closed the browser when the page was read: ``closed`` came right after ``read``, before the double had a record of the name."""
    cell, log = the_cell(), tmp_path / "proxies.jsonl"
    write(log, cell.road.name, late522.failing_name(), px.CLIENT_GONE)      # a run before this one: it does not count
    events: List[str] = []
    tab = RetailTab(events, {3: lambda: write(log, cell.road.name, late522.failing_name())})
    run_retail(monkeypatch, retail_case(cell, log), tab, events)
    assert events == ["read", "look", "look", "look", "written", "closed"], events


@pytest.mark.parametrize("outcome", [px.SCRIPTED_REPLY, px.CLIENT_GONE])
def test_the_connect_ends_the_wait_whatever_its_outcome(monkeypatch, tmp_path, outcome):
    cell, log = the_cell(), tmp_path / "proxies.jsonl"
    events: List[str] = []
    run_retail(monkeypatch, retail_case(cell, log), RetailTab(events, {1: lambda: write(log, cell.road.name, late522.failing_name().upper() + ".", outcome)}), events)
    assert events == ["read", "look", "written", "closed"], events


def test_a_record_of_another_name_command_or_road_does_not_end_the_wait(monkeypatch, tmp_path):
    cell, log = the_cell(), tmp_path / "proxies.jsonl"
    events: List[str] = []
    other = [lambda: write(log, cell.road.name, "dual.test"), lambda: write(log, cell.road.name, late522.failing_name(), command="UDP"),
             lambda: write(log, "another-road", late522.failing_name()), lambda: write(log, cell.road.name, late522.failing_name(), kind=px.KIND_LIT4)]
    tab = RetailTab(events, {n + 1: action for n, action in enumerate(other)} | {5: lambda: write(log, cell.road.name, late522.failing_name())})
    run_retail(monkeypatch, retail_case(cell, log), tab, events)
    assert tab.looks == 5 and events[-1] == "closed" and events.count("written") == 5, events


def test_a_run_whose_connect_never_comes_closes_at_the_guard_and_the_cell_is_a_lab_error(monkeypatch, tmp_path):
    """The guard is the one the lab has (``SETTLE_DEADLINE_S``; zero here: the first look is the last, so nothing waits). The record the matrix reads has no CONNECT to the name, and the verification says lab error."""
    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 0.0)
    cell, log = the_cell(), tmp_path / "proxies.jsonl"
    events: List[str] = []
    tab = RetailTab(events, {})
    record = run_retail(monkeypatch, retail_case(cell, log), tab, events)
    assert events == ["read", "closed"] and tab.looks == 0 and record["errors"] == []
    retail = [r for r in (json.loads(line) for line in log.read_text(encoding="utf-8").splitlines())] if log.exists() else []
    result = m.CellResult(cell.id, [])
    m.verify_class_rule_fired(cell, types.SimpleNamespace(proxy_log=[]), types.SimpleNamespace(proxy_log=retail), object(), result)
    assert result.differences == [] and any("lab error" in p and "the leg retail" in p and "the rule of the class" in p for p in result.reference_problems), result.reference_problems


@pytest.mark.parametrize("cell_id", CELL_IDS)
def test_the_retail_reference_of_each_cell_of_the_class_waits_for_the_connect_to_the_name_on_its_own_road(cell_id):
    cell = the_cell(cell_id)
    case = m.build_reference_case(cell.ref_outcome, PORTS, "ca.pem", proxy_logs=["a.jsonl", "b.jsonl"])
    assert case["wait_for_record"] == {"logs": ["a.jsonl", "b.jsonl"], "match": {"command": "CONNECT", "target_kind": px.KIND_NAME, "target": late522.failing_name(), "proxy": cell.road.name}}
    assert cells.parse_case(case, "retail")["wait_for_record"] == case["wait_for_record"]


def test_a_reference_that_is_not_of_this_class_waits_for_nothing_and_the_cells_that_do_not_declare_it_keep_their_runs():
    """Every other cell of the catalogue, and every reference of the plan: no key in the case, with the proxy logs given or not."""
    declared = {cell.ref_outcome.id for cell in late522.cells()}
    references = {ref.id: ref for cell in m.cells_catalogue() for ref in (cell.ref_family, cell.ref_udp, cell.ref_outcome) if ref is not None}
    assert declared <= set(references) and len(references) > len(declared)
    for ref in references.values():
        case = m.build_reference_case(ref, PORTS, "ca.pem", proxy_logs=["a.jsonl"])
        assert ("wait_for_record" in case) == (ref.id in declared), ref.id
    for cell in m.cells_catalogue():
        assert "wait_for_record" not in m.build_case(cell, PORTS, "ca.pem", "g.mmdb"), cell.id      # no logs of proxies: nothing to read
        assert ("wait_for_record" in m.build_case(cell, PORTS, "ca.pem", "g.mmdb", proxy_logs=["a.jsonl"])) == (cell.id == "http-522-late-names-only"), cell.id
    assert "wait_for_record" not in m.build_reference_case(the_cell().ref_outcome, PORTS, "ca.pem"), "a case built with no logs of proxies waits for nothing"


def test_a_run_that_has_no_wait_reads_no_log_and_pauses_for_nothing(monkeypatch, tmp_path):
    events: List[str] = []
    tab = RetailTab(events, {})
    monkeypatch.setattr(cells.lab, "read_jsonl", lambda path: pytest.fail("a run with no wait read a log: %s" % path))
    run_retail(monkeypatch, cells.parse_case({"name": "unit", "destinations": []}, "retail"), tab, events)
    assert events == ["read", "closed"] and tab.looks == 0


def test_the_wait_is_for_retail_and_ours_and_refuses_what_it_cannot_read():
    wait = {"logs": ["a.jsonl"], "match": {"command": "CONNECT"}}
    base = {"name": "unit", "destinations": []}
    for side in ("retail", "ours"):
        assert cells.parse_case(dict(base, wait_for_record=wait), side)["wait_for_record"] == wait
    with pytest.raises(cells.CaseError, match="retail and ours only"):
        cells.parse_case(dict(base, wait_for_record=wait), "ours-remote")
    for bad in ({"logs": [], "match": {"a": "b"}}, {"logs": ["a"], "match": {}}, {"logs": ["a"]}, {"logs": [1], "match": {"a": "b"}}, {"logs": ["a"], "match": {"a": "b"}, "seconds": 3}, "x"):
        with pytest.raises(cells.CaseError):
            cells.parse_case(dict(base, wait_for_record=bad), "retail")


def test_the_module_says_what_the_retail_run_waits_for_and_the_contract_accepts_it_and_refuses_the_forms_it_does_not_allow():
    assert late522.retail_waits_for() == {"command": "CONNECT", "target_kind": px.KIND_NAME, "target": late522.failing_name()}
    pc.check_rule_contract("_proxy_class_522_late", late522, list(late522.cells()), pc.modules()["_proxy_class_522_late"])
    module, klass, found = _a_module_and_one_class_of_it()
    pc.check_rule_contract(module, _fake_module(retail_waits_for=lambda: {"command": "CONNECT"}), found, (klass,))
    for fake, match in ((_fake_module(retail_waits_for=None), "takes nothing"), (_fake_module(retail_waits_for=lambda cell: {}), "takes nothing"), (_fake_module(retail_waits_for=lambda: {}), "non-empty"),
                        (_fake_module(retail_waits_for=lambda: {"target": 443}), "non-empty"), (_fake_module(retail_waits_for=lambda: ["CONNECT"]), "non-empty")):
        with pytest.raises(ValueError, match=match):
            pc.check_rule_contract(module, fake, found, (klass,))


def test_only_the_module_of_this_class_has_the_wait():
    """The other modules of the registry keep the run of their retail as it was: the class of the refused service of Mozilla (``_proxy_class_refuses_service``) is the other module that names the record its retail run waits for, and its run
    closes on the question to the resolver of its machine after that record (``tests/test_proxy_classes.py``), not on the record alone."""
    for name in pc.modules():
        assert hasattr(pc.load_module(name), "retail_waits_for") == (name in ("_proxy_class_522_late", "_proxy_class_refuses_service")), name
