"""The verification of the deadline of the launch and of the opening of a context (``_dualstack_deadlines.verify_launch_deadline``), on records made by hand.

It reads ``record["launch"]["returned_seconds"]`` of ours and of retail through the same double and ``record["contexts_opened"]`` of ours, against ``T``, the default of the parameter ``budget`` of
``invisible_core._geo.measure_exit`` of the installed core. The cases: green, red by the launch, red by a context, blocked (the machine is not shown to be unloaded), not measured, a launch of ours that failed, a cell that is
not in the list, the deadline read from the installed core, the case of 62 seconds, and the columns that cannot be declared. No clock is read and nothing waits.
"""
from __future__ import annotations

import dataclasses
import inspect
import types
from typing import Any, Dict, List, Optional

import pytest

import _dualstack_cells as cells
import _dualstack_deadlines as dl
import _dualstack_matrix as m
import _proxy_class_http525 as http525
import _proxy_class_proxy_by_name as proxy_by_name
import _proxy_class_several_addresses as several_addresses
import test_dualstack_matrix_verdict as verdict

pytestmark = pytest.mark.unit

T = dl.declared_deadline()
CTX = m.SECOND_CONTEXT


def record(returned: Optional[float], ok: bool = True, opened: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    launch: Dict[str, Any] = {"ok": ok, "error": None if ok else {"class": "X", "message": "m"}}
    if returned is not None:
        launch["returned_seconds"] = returned
    found: Dict[str, Any] = {"launch": launch}
    if opened is not None:
        found["contexts_opened"] = opened
    return found


def judge(cell_id: str, ours: Dict[str, Any], retail: Dict[str, Any], contexts: tuple = ()) -> m.CellResult:
    cell = types.SimpleNamespace(id=cell_id, contexts=tuple(types.SimpleNamespace(name=name) for name in contexts))
    result = m.CellResult(cell_id, [])
    dl.verify_launch_deadline(cell, m.RunData(ours), m.RunData(retail), None, result)
    return result


def columns(result: m.CellResult) -> List[str]:
    return [d.column for d in result.differences]


def test_the_cells_of_the_list_are_read_from_the_modules_of_the_classes():
    assert dl.DEADLINE_CELLS == (http525.CELL_ID, several_addresses.CELL_ID, proxy_by_name.CELL_CONTEXT, proxy_by_name.CELL_GATEWAY_CONTEXT)
    assert dl.DEADLINE_CELLS == ("http-525-late", "gateway-several-addresses", "by-name-socks5-context", "gateway-several-addresses-context")


def test_the_deadline_is_the_default_of_the_budget_of_measure_exit_of_the_installed_core():
    from invisible_core import _geo
    declared = inspect.signature(_geo.measure_exit).parameters["budget"].default
    assert isinstance(declared, float) and declared > 0 and T == declared


@pytest.mark.parametrize("cell_id", dl.DEADLINE_CELLS)
def test_green_when_ours_took_about_what_retail_took(cell_id):
    result = judge(cell_id, record(3.4), record(3.0))
    assert result.differences == [] and result.reference_problems == []


def test_green_with_a_context_that_opened_quickly():
    result = judge(proxy_by_name.CELL_CONTEXT, record(3.4, opened={CTX: 0.5}), record(3.0), (CTX,))
    assert result.differences == [] and result.reference_problems == []


def test_red_when_the_launch_of_ours_took_the_deadline_more_than_retail():
    result = judge(several_addresses.CELL_ID, record(3.0 + T), record(3.0))
    assert columns(result) == ["launch.deadline"] and not result.differences[0].unmeasured and result.reference_problems == []
    text = result.differences[0].signature
    assert text.startswith("launch.deadline ours=%g s retail=3 s: ours took %g s more than retail through the same double; the declared deadline of the measurement of the exit is %g s (budget of invisible_core._geo.measure_exit)"
                           % (3.0 + T, T, T)), text


def test_one_hundredth_below_the_deadline_is_not_red():
    result = judge(http525.CELL_ID, record(0.5 + T - 0.01), record(0.5))
    assert result.differences == []


def test_the_case_of_62_seconds_is_red_with_the_deadline_of_15():
    # the launch of b2d31a1 on the gateway whose name has several addresses: 34 s where retail took 3 s, against the deadline of 15 s
    assert T == 15.0
    result = judge(several_addresses.CELL_ID, record(34.0), record(3.0))
    assert columns(result) == ["launch.deadline"]
    assert "ours=34 s retail=3 s: ours took 31 s more than retail" in result.differences[0].signature


def test_red_by_the_context_when_its_opening_took_the_deadline_or_more():
    result = judge(proxy_by_name.CELL_CONTEXT, record(3.4, opened={CTX: T}), record(3.0), (CTX,))
    assert columns(result) == ["context.deadline." + CTX] and not result.differences[0].unmeasured
    assert result.differences[0].signature.startswith("context.deadline.%s ours=%g s: " % (CTX, T))


def test_the_launch_and_the_context_are_both_named_when_both_are_late():
    result = judge(proxy_by_name.CELL_CONTEXT, record(3.0 + T, opened={CTX: T + 1}), record(3.0), (CTX,))
    assert columns(result) == ["launch.deadline", "context.deadline." + CTX]


@pytest.mark.parametrize("returned, meter", [(11.1, 9.1), (T - 0.01, T / 2)])
def test_a_launch_of_ours_below_the_deadline_is_not_blocked_whatever_retail_took(returned, meter):
    # run 50877991670: L 11.1 s, R 9.1 s, T 15 s. A launch below T cannot have waited the deadline: no load of the machine can hide a late launch there, so the meter has nothing to prove
    result = judge(http525.CELL_ID, record(returned), record(meter))
    assert result.differences == [] and result.reference_problems == []


def test_blocked_when_retail_took_half_of_the_deadline_and_ours_took_the_deadline_without_being_late():
    result = judge(http525.CELL_ID, record(T), record(T / 2))
    assert columns(result) == ["launch.deadline"]
    difference = result.differences[0]
    assert difference.unmeasured and "ours=" + cells.BLOCKED in difference.signature and "half of the deadline" in difference.signature, difference


def test_a_retail_launch_just_below_half_is_not_blocked():
    assert judge(http525.CELL_ID, record(T), record(T / 2 - 0.01)).differences == []


def test_a_launch_that_is_late_is_red_and_not_blocked_even_when_retail_took_half():
    result = judge(http525.CELL_ID, record(T / 2 + T), record(T / 2))
    assert columns(result) == ["launch.deadline"] and not result.differences[0].unmeasured


@pytest.mark.parametrize("cell_id", dl.DEADLINE_CELLS)
def test_the_retail_that_meters_the_launch_waits_for_no_first_update(cell_id):
    # ours starts on a new profile with no wait for the first Nimbus update, so the meter R is a retail started the same way: a retail that waited for it would widen the meter by the seconds of that wait
    # (33.7 s on Linux, run 50727996117) and no late launch of ours would be seen
    case = m.build_reference_case(m.cell_by_id(cell_id).ref_outcome, verdict.fake_ports(), "ca.pem")
    assert "first_startup" not in case
    with pytest.raises(cells.CaseError, match="first_startup.*does not read"):
        cells.parse_case(dict(case, first_startup=True), "retail")
    assert columns(judge(cell_id, record(5.0 + T), record(5.0))) == ["launch.deadline"]


def test_not_measured_when_ours_has_no_launch_reading():
    result = judge(http525.CELL_ID, record(None), record(3.0))
    assert columns(result) == ["launch.deadline"] and result.differences[0].unmeasured and cells.UNMEASURED in result.differences[0].signature
    assert result.reference_problems == []


def test_not_measured_when_a_context_of_the_cell_has_no_reading():
    result = judge(proxy_by_name.CELL_CONTEXT, record(3.0), record(3.0), (CTX,))
    assert columns(result) == ["context.deadline." + CTX] and result.differences[0].unmeasured


def test_a_problem_of_the_reference_when_retail_has_no_launch_reading():
    result = judge(http525.CELL_ID, record(3.0), record(None))
    assert result.differences == [] and len(result.reference_problems) == 1 and "retail run through the same double" in result.reference_problems[0]


def test_a_retail_that_did_not_launch_is_no_meter_whatever_seconds_its_record_carries():
    # the retail run failed quickly: its record has returned_seconds 0.5, which would inflate L - R and read as a late launch of ours (T 15, ours 16 s)
    assert T == 15.0
    result = judge(http525.CELL_ID, record(16.0), record(0.5, ok=False))
    assert result.differences == [] and result.reference_problems == [], "the failure of retail is said by the row of the outcome"
    blocked = judge(http525.CELL_ID, record(3.0), record(T, ok=False))
    assert blocked.differences == [] and blocked.reference_problems == [], "a failed retail launch is no half-deadline meter either"
    with_context = judge(proxy_by_name.CELL_CONTEXT, record(3.0, opened={CTX: T}), record(0.5, ok=False), (CTX,))
    assert columns(with_context) == ["context.deadline." + CTX], "the openings of the contexts of ours are read as they were"


def test_a_launch_of_ours_that_failed_says_nothing_here():
    result = judge(http525.CELL_ID, record(40.0, ok=False), record(3.0))
    assert result.differences == [] and result.reference_problems == []


def test_a_cell_that_is_not_in_the_list_is_not_read():
    result = judge("proxy-http-v4", record(400.0), record(3.0))
    assert result.differences == [] and result.reference_problems == []


def test_a_core_without_the_budget_is_a_problem_of_the_reference_and_never_green(monkeypatch):
    from invisible_core import _geo

    def measure_exit(proxy, stun_servers, *, timeout=10.0):      # the core of today without its budget
        return None

    monkeypatch.setattr(_geo, "measure_exit", measure_exit)
    result = judge(http525.CELL_ID, record(3.0), record(3.0))
    assert result.differences == [] and len(result.reference_problems) == 1 and "budget" in result.reference_problems[0] and "not declared" in result.reference_problems[0]


def test_a_budget_that_is_not_a_number_of_seconds_is_a_problem_of_the_reference(monkeypatch):
    from invisible_core import _geo

    def measure_exit(proxy, stun_servers, *, budget=None):
        return None

    monkeypatch.setattr(_geo, "measure_exit", measure_exit)
    result = judge(http525.CELL_ID, record(3.0), record(3.0))
    assert result.differences == [] and "not a number of seconds" in result.reference_problems[0]


def test_the_columns_of_the_deadline_cannot_be_declared():
    assert m.is_deadline_column("launch.deadline") and m.is_deadline_column("context.deadline." + CTX)
    assert m.is_time_column("launch.deadline") and m.is_time_column("context.deadline." + CTX)
    assert not m.is_deadline_column("launch") and not m.is_deadline_column("load.dual") and not m.is_time_column("connect.target")
    for column in ("launch.deadline", "context.deadline." + CTX):
        entry = {"cell": http525.CELL_ID, "signature": "%s ours=40 s retail=3 s" % column, "why": "w", "closes": "77: 1", "until_engine": 77}
        problems = m.known_problems({"differences": [entry]}, m.judged_ids(), None, "absent")
        assert any("cannot be declared" in problem and column in problem for problem in problems), problems


def test_the_row_is_the_fourth_of_the_verifications_of_an_outcome_and_resolves():
    assert m.OUTCOME_VERIFICATIONS[3] == ("_dualstack_deadlines", "verify_launch_deadline")
    assert m.outcome_verifications()[3][1] is dl.verify_launch_deadline


def test_the_context_is_read_on_a_cell_whose_second_context_goes_through_another_proxy():
    cell = m.cell_by_id(proxy_by_name.CELL_CONTEXT)
    assert [c.name for c in cell.contexts] == [CTX] and cell.contexts[0].road != cell.road, "the core measures the exit of the proxy of that context"
    assert cell.ref_context_outcome is not None


def test_the_cell_of_the_field_case_has_its_second_context_on_the_gateway_with_several_addresses_given_by_name_and_retail_through_it():
    cell = m.cell_by_id(proxy_by_name.CELL_GATEWAY_CONTEXT)
    gateway = several_addresses.road()
    assert cell.id == "gateway-several-addresses-context" and cell.road == m.cell_by_id(proxy_by_name.CELL_CONTEXT).road
    assert cell.road.klass == proxy_by_name.KLASS and cell.road.by_name and not cell.road.names_only, "the launch goes through the road given by name that answers at once"
    assert cell.contexts == (m.Context(CTX, gateway, tuple(m.reads_of(cell.workload))),) and cell.contexts[0].road != cell.road
    assert gateway.klass == several_addresses.KLASS and gateway.by_name and gateway == several_addresses.road(), "the road of the context is the one the module of the gateway builds"
    assert cell.ref_context_outcome == m.retail_through(cell.workload, gateway) and cell.ref_outcome == m.retail_through(cell.workload, cell.road)
    assert [c.id for c in proxy_by_name.cells()].count(proxy_by_name.CELL_GATEWAY_CONTEXT) == 1 and dataclasses.replace(cell) == cell


def test_the_62_seconds_of_a_context_behind_the_gateway_are_red_with_the_deadline_of_the_core_and_the_opening_below_it_is_green():
    # b2d31a1 sent the held CONNECT again at each of the ten addresses: about 62 s for the opening of the context, against the deadline of 15 s
    assert T == 15.0
    old = judge(proxy_by_name.CELL_GATEWAY_CONTEXT, record(3.4, opened={CTX: 62.0}), record(3.0), (CTX,))
    assert columns(old) == ["context.deadline." + CTX] and not old.differences[0].unmeasured and old.differences[0].signature.startswith("context.deadline.%s ours=62 s: " % CTX)
    today = judge(proxy_by_name.CELL_GATEWAY_CONTEXT, record(3.4, opened={CTX: 3.6}), record(3.0), (CTX,))
    assert today.differences == [] and today.reference_problems == []


def test_the_rule_of_the_double_of_the_launch_and_of_the_road_of_the_context_is_read_for_the_cell_of_the_field_case():
    cell = m.cell_by_id(proxy_by_name.CELL_GATEWAY_CONTEXT)
    served = [{"command": "CONNECT", "outcome": "ok", "target_kind": "name", "target": "dual.test"}]
    for leg in ("ours", "retail"):
        assert proxy_by_name.rule_fired(cell, leg, served) is None and proxy_by_name.context_rule_fired(cell, leg, served) is None
        assert "no CONNECT served" in proxy_by_name.rule_fired(cell, leg, []) and "no CONNECT served" in proxy_by_name.context_rule_fired(cell, leg, [])
    assert m.class_module_of(cell)[1] is proxy_by_name and m.other_road_context(cell) is cell.contexts[0]
    assert proxy_by_name.LEGS_WITHOUT_THE_REQUEST.get(cell.id) is None, "both legs send the page through the double of the launch and retail sends it through the gateway"
