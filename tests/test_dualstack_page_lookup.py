"""The two verifications of what a site reads of the lookup of its name behind a proxy (``_dualstack_page_lookup``), on records made by hand.

``verify_resolvers``: who asked for the name of the page (the DoH of the lab, the proxy that resolves it to connect), ours against retail through the same double. ``verify_dns_phase``: the form of the phase of the lookup the page reads
in each context of ours, against the first visit of retail in its default context. The cases: the difference with its exact signature, the equal readings, a log that was not read, each form, blocked, a reference that makes a lookup, a lab
error, a reading that is missing, three contexts against one metre, the cells that are not in the list, the cell of the contexts and the permission of the third context. No clock is read and nothing waits.
"""
from __future__ import annotations

import dataclasses
import types
from typing import Any, Dict, List, Optional

import pytest

import _dualstack_cells as cells
import _dualstack_lab as lab
import _dualstack_lookup_timing as lookup
import _dualstack_matrix as m
import _dualstack_page_lookup as pl
import _dualstack_proxies as proxies
import _proxy_class_connect_5s as connect_5s

pytestmark = pytest.mark.unit

SECOND, THIRD = m.SECOND_CONTEXT, m.THIRD_CONTEXT
PORTS = m.Ports(site=4443, hint=4444, stun=4445, echo=4446, proxies={})
NAMES_ONLY = "socks5-names-only"
CONTEXTS = connect_5s.CELL_CONTEXTS

#: One navigation entry per form of the phase of the lookup (``fetchStart`` 10).
ENTRIES: Dict[str, Dict[str, float]] = {
    lookup.SAME: {"fetchStart": 10, "domainLookupStart": 10, "domainLookupEnd": 10, "connectStart": 10},
    lookup.LATE_START: {"fetchStart": 10, "domainLookupStart": 14, "domainLookupEnd": 14, "connectStart": 14},
    lookup.LOOKUP_TIME: {"fetchStart": 10, "domainLookupStart": 10, "domainLookupEnd": 16, "connectStart": 16},
    lookup.BOTH: {"fetchStart": 10, "domainLookupStart": 14, "domainLookupEnd": 20, "connectStart": 20},
}


def visit(dest: str, shape: Optional[str], context: str = cells.DEFAULT_CONTEXT, outcome: str = cells.OUTCOME_OK, entry: Any = None) -> Dict[str, Any]:
    navigation = entry if entry is not None else (ENTRIES[shape] if shape is not None else None)
    return {"context": context, "dest": dest, "n": 1, "outcome": outcome, "timing": {"navigation": navigation, "resources": []}}


def record(*visits: Dict[str, Any], launched: bool = True) -> Dict[str, Any]:
    return {"launch": {"ok": launched}, "visits": list(visits)}


def run(rec: Dict[str, Any], doh: tuple = (), proxy: tuple = (), unread: tuple = ()) -> m.RunData:
    return m.RunData(record=rec, doh_log=[{"service": "doh", "name": name, "type": "A"} for name in doh], proxy_log=list(proxy), unread=unread)


def connect(cell: m.Cell, name: str, outcome: str = proxies.OK, road: Optional[str] = None) -> Dict[str, Any]:
    return {"proxy": road or cell.road.name, "command": "CONNECT", "target": name, "target_kind": proxies.KIND_NAME, "outcome": outcome, "port": PORTS.site}


def to_address(cell: m.Cell, address: str = lab.SITE4) -> Dict[str, Any]:
    """A CONNECT the double served to an ADDRESS of the site: the browser had resolved the name."""
    return {"proxy": cell.road.name, "command": "CONNECT", "target": address, "target_kind": "lit4", "outcome": proxies.OK, "port": PORTS.site}


def judge(function: Any, cell: m.Cell, ours: m.RunData, retail: m.RunData) -> m.CellResult:
    result = m.CellResult(cell.id, [])
    function(cell, ours, retail, PORTS, result)
    return result


def retail_run(cell: m.Cell, shape: str = lookup.SAME, **logs: Any) -> m.RunData:
    """Retail through the same double: it loaded the dual page and the double served the CONNECT by the name."""
    return run(record(visit("dual", shape)), **{"proxy": (connect(cell, "dual.test"),), **logs})


def ours_run(cell: m.Cell, *visits: Dict[str, Any], how: str = "name", **logs: Any) -> m.RunData:
    """Ours: the visits, and the CONNECT of the page by the name (``name``), to an address (``address``) or none (``none``)."""
    seen = {"name": (connect(cell, "dual.test"),), "address": (to_address(cell),), "none": ()}[how]
    return run(record(*visits), **{"proxy": seen, **logs})


def signatures(result: m.CellResult) -> List[str]:
    return [d.signature for d in result.differences]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the resolvers

def test_the_cells_of_the_lists_are_read_from_the_matrix_and_the_module_of_the_class():
    assert pl.NAMES_ONLY_CELLS == tuple(c.id for c in m._names_only_cells()) == ("socks5-names-only", "http-names-only", "names-only-literal")
    assert pl.DNS_CELLS == pl.NAMES_ONLY_CELLS + (connect_5s.CELL_CONTEXTS,) and connect_5s.CELL_CONTEXTS == "connect-5s-contexts"


def test_the_two_rows_are_the_last_of_the_verifications_of_an_outcome_and_resolve():
    assert m.OUTCOME_VERIFICATIONS[-2:] == (("_dualstack_page_lookup", "verify_resolvers"), ("_dualstack_page_lookup", "verify_dns_phase"))
    assert [function for _row, function in m.outcome_verifications()[-2:]] == [pl.verify_resolvers, pl.verify_dns_phase]


def test_ours_that_asks_the_doh_and_the_proxy_against_retail_that_only_the_proxy_asks_is_a_difference_with_its_exact_signature():
    cell = m.cell_by_id(NAMES_ONLY)
    result = judge(pl.verify_resolvers, cell, run(record(), doh=("dual.test",), proxy=(connect(cell, "dual.test"),)), retail_run(cell))
    assert signatures(result) == ["resolvers.dual ours=browser-doh+proxy retail=proxy"] and not result.differences[0].unmeasured and result.reference_problems == []
    assert result.readings_ours["resolvers.dual"] == "browser-doh+proxy" and result.readings_retail["resolvers.dual"] == "proxy"


def test_the_same_readings_are_no_difference():
    cell = m.cell_by_id(NAMES_ONLY)
    assert judge(pl.verify_resolvers, cell, run(record(), proxy=(connect(cell, "dual.test"),)), retail_run(cell)).differences == []
    both = run(record(), doh=("dual.test",), proxy=(connect(cell, "dual.test"),))
    assert judge(pl.verify_resolvers, cell, both, retail_run(cell, doh=("dual.test",))).differences == []


def test_a_retail_that_loaded_the_page_and_does_not_read_the_proxy_among_its_resolvers_is_a_problem_of_the_reference_and_none_against_none_is_never_green():
    cell = m.cell_by_id(NAMES_ONLY)
    for ours, retail in ((run(record()), run(record(visit("dual", lookup.SAME)))),      # none against none
                         (run(record(), proxy=(connect(cell, "dual.test"),)), run(record(visit("dual", lookup.SAME)))),      # ours reads the proxy, retail none
                         (run(record(), proxy=(connect(cell, "dual.test"),)), run(record(visit("dual", lookup.SAME)), doh=("dual.test",)))):      # retail the DoH only
        result = judge(pl.verify_resolvers, cell, ours, retail)
        assert result.differences == [] and len(result.reference_problems) == 1, result
        assert "retail run through the same double loaded dual" in result.reference_problems[0] and "no CONNECT served by the name dual.test" in result.reference_problems[0], result.reference_problems
    unloaded = judge(pl.verify_resolvers, cell, run(record()), run(record()))
    assert unloaded.differences == [] and unloaded.reference_problems == [] and unloaded.readings_ours["resolvers.dual"] == "none", "a retail that loaded nothing is said by the row of the outcome"


def test_retail_that_asks_the_doh_and_ours_only_the_proxy_is_a_difference_too():
    cell = m.cell_by_id(NAMES_ONLY)
    result = judge(pl.verify_resolvers, cell, run(record(), proxy=(connect(cell, "dual.test"),)), retail_run(cell, doh=("dual.test",)))
    assert signatures(result) == ["resolvers.dual ours=proxy retail=browser-doh+proxy"]


@pytest.mark.parametrize("unread", [("doh",), ("proxy",)])
def test_a_log_that_ours_did_not_read_is_not_measured_and_red(unread):
    cell = m.cell_by_id(NAMES_ONLY)
    result = judge(pl.verify_resolvers, cell, run(record(), proxy=(connect(cell, "dual.test"),), unread=unread), retail_run(cell))
    assert [(d.column, d.unmeasured) for d in result.differences] == [("resolvers.dual", True)] and "ours=unmeasured" in result.differences[0].signature and result.reference_problems == []


def test_a_log_that_retail_did_not_read_is_a_problem_of_the_reference_and_no_finding_about_ours():
    cell = m.cell_by_id(NAMES_ONLY)
    result = judge(pl.verify_resolvers, cell, run(record(), proxy=(connect(cell, "dual.test"),)), retail_run(cell, unread=("doh",)))
    assert result.differences == [] and len(result.reference_problems) == 1 and "did not read who asked for the name dual.test" in result.reference_problems[0]


def test_a_connect_that_the_double_did_not_serve_or_of_another_road_or_to_another_name_is_nobody():
    cell = m.cell_by_id(NAMES_ONLY)
    refused = (connect(cell, "dual.test", outcome=proxies.CONNECT_FAILED), connect(cell, "dual.test", road="another-road"), connect(cell, "v4only.test"))
    result = judge(pl.verify_resolvers, cell, run(record(), proxy=refused), run(record()))
    assert result.differences == [] and result.readings_ours["resolvers.dual"] == "none"


def test_a_literal_has_no_name_to_ask_for_and_only_the_names_of_the_workload_are_read():
    cell = m.cell_by_id("names-only-literal")
    result = judge(pl.verify_resolvers, cell, run(record(), proxy=(connect(cell, "dual.test"),)), retail_run(cell))
    assert sorted(result.readings_ours) == ["resolvers.dual"] and result.differences == []


def test_nothing_is_read_when_the_launch_of_either_leg_failed():
    cell = m.cell_by_id(NAMES_ONLY)
    mine, theirs = run(record(), doh=("dual.test",)), retail_run(cell)
    assert judge(pl.verify_resolvers, cell, run(record(launched=False), doh=("dual.test",)), theirs).readings_ours == {}
    assert judge(pl.verify_resolvers, cell, mine, run(record(launched=False))).readings_ours == {}
    assert judge(pl.verify_resolvers, cell, mine, theirs).differences != []


def test_a_retail_that_did_not_load_the_page_is_no_reference_and_the_row_of_the_loads_says_so():
    cell = m.cell_by_id(NAMES_ONLY)
    result = judge(pl.verify_resolvers, cell, run(record(), proxy=(connect(cell, "dual.test"),)), run(record(visit("dual", lookup.SAME, outcome="error:net_error"))))
    assert result.differences == [] and result.reference_problems == []


def test_the_resolvers_are_read_only_on_the_cells_of_the_list():
    other = m.cell_by_id("connect-5s-doh")
    result = judge(pl.verify_resolvers, other, run(record(), doh=("dual.test",)), run(record(visit("dual", lookup.SAME))))
    assert result.differences == [] and result.readings_ours == {} and result.reference_problems == []


# ---------------------------------------------------------------------------------------------------------------------------------------------- the phase of the lookup

@pytest.mark.parametrize("shape", [lookup.LATE_START, lookup.LOOKUP_TIME, lookup.BOTH])
def test_a_lookup_read_by_ours_against_a_retail_that_reads_none_is_a_difference_with_the_same_signature_whatever_the_form(shape):
    cell = m.cell_by_id(NAMES_ONLY)
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", shape)), retail_run(cell))
    assert signatures(result) == ["dns.dual ours=a-lookup retail=no-lookup"] and not result.differences[0].unmeasured and result.reference_problems == []
    assert result.readings_ours["dns.dual"] == shape and result.readings_retail["dns.dual"] == lookup.SAME, "the forms stay in the readings"


def test_a_retail_that_reads_ds_after_fetch_start_with_no_duration_is_a_valid_reference_and_ours_with_a_duration_is_a_difference_against_it():
    cell = m.cell_by_id("http-names-only")
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.BOTH)), retail_run(cell, lookup.LATE_START))
    assert signatures(result) == ["dns.dual ours=a-lookup retail=no-lookup"] and result.reference_problems == []
    assert result.readings_ours["dns.dual"] == lookup.BOTH and result.readings_retail["dns.dual"] == lookup.LATE_START
    assert signatures(judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LOOKUP_TIME)), retail_run(cell, lookup.LATE_START))) == ["dns.dual ours=a-lookup retail=no-lookup"]


def test_a_retail_with_a_duration_is_a_problem_of_the_reference_whatever_ours_reads():
    cell = m.cell_by_id("http-names-only")
    for retail in (lookup.LOOKUP_TIME, lookup.BOTH):
        for ours in (lookup.SAME, lookup.LATE_START, lookup.BOTH):
            result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", ours)), retail_run(cell, retail))
            assert result.differences == [] and len(result.reference_problems) == 1 and "a lookup that takes time" in result.reference_problems[0], (retail, ours)


def test_equal_forms_ds_after_fetch_start_go_to_the_event_of_the_connect_of_the_page():
    cell = m.cell_by_id("http-names-only")
    assert cell.road.names_only      # the form a CONNECT must have is the one of the road (StealthConnectTarget.h:29-37): the name here, so an address is blocked
    green = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LATE_START)), retail_run(cell, lookup.LATE_START))
    assert green.differences == [] and green.reference_problems == []
    blocked = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LATE_START), how="address"), retail_run(cell, lookup.LATE_START))
    assert [(d.column, d.unmeasured) for d in blocked.differences] == [("dns.dual", True)] and blocked.differences[0].signature.startswith("dns.dual ours=" + cells.BLOCKED)
    none = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LATE_START), how="none"), retail_run(cell, lookup.LATE_START))
    assert [(d.column, d.unmeasured) for d in none.differences] == [("dns.dual", True)] and "ours=unmeasured" in none.differences[0].signature


def test_ours_with_no_phase_at_all_against_a_retail_with_ds_after_fetch_start_is_a_difference_with_the_forms_in_the_signature():
    """The two readings are born in different places of the code (a null of ours, ``PerformanceTiming.h:95-96``; the ``RESOLVING_HOST`` of the proxy of retail), so whatever the CONNECT of the page was, it is a difference and not unmeasured."""
    cell = m.cell_by_id("http-names-only")
    for how in ("name", "address", "none"):
        result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.SAME), how=how), retail_run(cell, lookup.LATE_START))
        assert signatures(result) == ["dns.dual ours=ds=f,de=f retail=ds>f"] and not result.differences[0].unmeasured and result.reference_problems == [], how
        assert result.readings_ours["dns.dual"] == lookup.SAME and result.readings_retail["dns.dual"] == lookup.LATE_START
    contexts = m.cell_by_id(CONTEXTS)
    every = judge(pl.verify_dns_phase, contexts, ours_run(contexts, visit("dual", lookup.SAME), visit("dual", lookup.SAME, context=SECOND), visit("dual", lookup.SAME, context=THIRD)), retail_run(contexts, lookup.LATE_START))
    assert signatures(every) == ["dns.dual ours=ds=f,de=f retail=ds>f", "dns.ctx:second-context/dual ours=ds=f,de=f retail=ds>f", "dns.ctx:third-context/dual ours=ds=f,de=f retail=ds>f"]
    assert [d.unmeasured for d in every.differences] == [False, False, False] and every.reference_problems == []
    after_the_first = judge(pl.verify_dns_phase, contexts, ours_run(contexts, visit("dual", lookup.LATE_START), visit("dual", lookup.SAME, context=SECOND), visit("dual", lookup.LATE_START, context=THIRD)), retail_run(contexts, lookup.LATE_START))
    assert signatures(after_the_first) == ["dns.ctx:second-context/dual ours=ds=f,de=f retail=ds>f"] and after_the_first.reference_problems == []


def test_the_forms_ds_f_and_de_ds_of_ours_give_the_same_signature_so_one_declaration_holds_for_both_runs():
    cell = m.cell_by_id(NAMES_ONLY)
    first = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LATE_START)), retail_run(cell))
    second = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LOOKUP_TIME)), retail_run(cell))
    assert signatures(first) == signatures(second) == ["dns.dual ours=a-lookup retail=no-lookup"]


def test_equal_forms_with_the_connect_of_the_page_by_the_name_are_green_even_when_the_doh_was_asked_for_the_name():
    cell = m.cell_by_id(NAMES_ONLY)
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.SAME), doh=("dual.test",)), retail_run(cell))
    assert result.differences == [] and result.reference_problems == [] and result.readings_ours["dns.dual"] == result.readings_retail["dns.dual"] == lookup.SAME


def test_equal_forms_with_the_connect_of_the_page_to_an_address_are_blocked_and_never_green_and_the_text_names_no_form():
    cell = m.cell_by_id(NAMES_ONLY)
    assert cell.road.names_only, "the form of the CONNECT is read from the road: on a road that takes names only the page is sent the name (StealthConnectTarget.h:29-37), so an address means the browser resolved it"
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.SAME), how="address"), retail_run(cell))
    assert [(d.column, d.unmeasured) for d in result.differences] == [("dns.dual", True)] and result.differences[0].signature.startswith("dns.dual ours=" + cells.BLOCKED), result.differences
    assert result.reference_problems == []
    assert not any(form in result.differences[0].signature for form in (lookup.LATE_START, lookup.LOOKUP_TIME, lookup.BOTH))


def test_equal_forms_with_no_connect_of_the_page_on_the_road_are_not_measured_and_red():
    cell = m.cell_by_id(NAMES_ONLY)
    elsewhere = (connect(cell, "dual.test", road="another-road"), to_address(cell) | {"proxy": "another-road"})
    for seen in (ours_run(cell, visit("dual", lookup.SAME), how="none"), run(record(visit("dual", lookup.SAME)), proxy=elsewhere)):
        result = judge(pl.verify_dns_phase, cell, seen, retail_run(cell))
        assert [(d.column, d.unmeasured) for d in result.differences] == [("dns.dual", True)] and "ours=unmeasured" in result.differences[0].signature and result.reference_problems == []
    refused = run(record(visit("dual", lookup.SAME)), proxy=(connect(cell, "dual.test", outcome=proxies.CONNECT_FAILED),))
    assert judge(pl.verify_dns_phase, cell, refused, retail_run(cell)).differences == [], "what counts is what the browser sent (the name), as in connect.form: the outcome of the CONNECT is judged by the row of the loads"


def test_a_lookup_that_ours_read_is_a_difference_whatever_the_connect_of_the_page():
    cell = m.cell_by_id(NAMES_ONLY)
    for how in ("name", "address", "none"):
        result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LOOKUP_TIME), how=how), retail_run(cell))
        assert signatures(result) == ["dns.dual ours=a-lookup retail=no-lookup"], how


def test_a_retail_that_reads_a_lookup_is_a_problem_of_the_reference_with_the_lines_of_the_source_and_no_finding_about_ours():
    cell = m.cell_by_id(NAMES_ONLY)
    for ours in (lookup.SAME, lookup.LOOKUP_TIME):
        result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", ours)), retail_run(cell, lookup.LOOKUP_TIME))
        assert result.differences == [] and len(result.reference_problems) == 1
        assert "de>ds" in result.reference_problems[0] and "PerformanceTiming.h:95-96" in result.reference_problems[0] and "no lookup of its own" in result.reference_problems[0], result.reference_problems


def test_an_order_that_cannot_happen_is_a_lab_error_on_either_side():
    cell = m.cell_by_id(NAMES_ONLY)
    broken = {"fetchStart": 10, "domainLookupStart": 5, "domainLookupEnd": 5}
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", None, entry=broken)), retail_run(cell))
    assert result.differences == [] and len(result.reference_problems) == 1 and result.reference_problems[0].startswith("lab error: ") and "ours" in result.reference_problems[0]
    retail = run(record(visit("dual", None, entry=broken)), proxy=(connect(cell, "dual.test"),))
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.SAME)), retail)
    assert result.differences == [] and len(result.reference_problems) == 1 and "retail" in result.reference_problems[0]


@pytest.mark.parametrize("entry", [None, {"fetchStart": 10, "domainLookupStart": 10}, {"fetchStart": "x", "domainLookupStart": 10, "domainLookupEnd": 10}])
def test_a_reading_of_ours_that_is_missing_is_not_measured_and_red(entry):
    cell = m.cell_by_id(NAMES_ONLY)
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, {**visit("dual", None), "timing": {"navigation": entry}}), retail_run(cell))
    assert [(d.column, d.unmeasured) for d in result.differences] == [("dns.dual", True)] and "ours=unmeasured" in result.differences[0].signature and result.reference_problems == []


def test_a_reading_of_retail_that_is_missing_is_a_problem_of_the_reference():
    cell = m.cell_by_id(NAMES_ONLY)
    retail = run(record({**visit("dual", None), "timing": {}}), proxy=(connect(cell, "dual.test"),))
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LOOKUP_TIME)), retail)
    assert result.differences == [] and len(result.reference_problems) == 1 and "did not read the phase of the lookup" in result.reference_problems[0]


def test_a_page_that_did_not_load_has_no_reading_and_says_nothing_here():
    cell = m.cell_by_id(NAMES_ONLY)
    failed = visit("dual", lookup.LOOKUP_TIME, outcome="error:timeout")
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, failed), retail_run(cell))
    assert result.differences == [] and result.reference_problems == [] and result.readings_ours == {}
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LOOKUP_TIME)), run(record(failed)))
    assert result.differences == [] and result.reference_problems == []
    assert judge(pl.verify_dns_phase, cell, run(record(visit("dual", lookup.LOOKUP_TIME), launched=False)), retail_run(cell)).differences == []


def test_three_contexts_are_read_against_the_same_metre_the_first_visit_of_retail_in_its_default_context():
    cell = m.cell_by_id(CONTEXTS)
    assert [c.name for c in cell.contexts] == [SECOND, THIRD]
    retail = run(record(visit("dual", lookup.SAME), visit("dual", lookup.BOTH, context=SECOND)), proxy=(connect(cell, "dual.test"),))      # only the default context of retail is the metre
    green = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.SAME), visit("dual", lookup.SAME, context=SECOND), visit("dual", lookup.SAME, context=THIRD)), retail)
    assert green.differences == [] and green.reference_problems == []
    assert sorted(green.readings_ours) == ["dns.ctx:second-context/dual", "dns.ctx:third-context/dual", "dns.dual"]
    red = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.SAME), visit("dual", lookup.SAME, context=SECOND), visit("dual", lookup.LATE_START, context=THIRD)), retail)
    assert signatures(red) == ["dns.ctx:third-context/dual ours=a-lookup retail=no-lookup"] and red.reference_problems == []
    every = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LOOKUP_TIME), visit("dual", lookup.BOTH, context=SECOND), visit("dual", lookup.LATE_START, context=THIRD)), retail)
    assert signatures(every) == ["dns.dual ours=a-lookup retail=no-lookup", "dns.ctx:second-context/dual ours=a-lookup retail=no-lookup", "dns.ctx:third-context/dual ours=a-lookup retail=no-lookup"]


def test_the_connect_of_the_page_of_each_context_is_read_on_the_road_of_that_context_and_the_contexts_of_one_road_share_the_reading():
    cell = m.cell_by_id(CONTEXTS)
    assert all(c.road == cell.road for c in cell.contexts) and pl._road_of(cell, cells.DEFAULT_CONTEXT) == pl._road_of(cell, SECOND) == pl._road_of(cell, THIRD) == cell.road.name
    same = (visit("dual", lookup.SAME), visit("dual", lookup.SAME, context=SECOND), visit("dual", lookup.SAME, context=THIRD))
    assert not cell.road.names_only, "the road of the cell is a plain one: the page goes by address (StealthConnectTarget.h:29-37), so the CONNECT to an address is the form of the road"
    by_address = judge(pl.verify_dns_phase, cell, ours_run(cell, *same, how="address"), retail_run(cell))
    assert by_address.differences == [] and by_address.reference_problems == [], "equal forms and a CONNECT in the form of the road (an address on a plain road) are green in every context"
    late = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.SAME), visit("dual", lookup.BOTH, context=SECOND), visit("dual", lookup.LATE_START, context=THIRD), how="address"), retail_run(cell))
    assert [d.column for d in late.differences] == ["dns.ctx:second-context/dual", "dns.ctx:third-context/dual"] and [d.unmeasured for d in late.differences] == [False, False]
    assert signatures(late) == ["dns.ctx:second-context/dual ours=a-lookup retail=no-lookup", "dns.ctx:third-context/dual ours=a-lookup retail=no-lookup"], "a duration read in a later context is still a difference"
    nothing = judge(pl.verify_dns_phase, cell, ours_run(cell, *same, how="none"), retail_run(cell))
    assert [(d.column, d.unmeasured) for d in nothing.differences] == [("dns.dual", True), ("dns.ctx:second-context/dual", True), ("dns.ctx:third-context/dual", True)]
    assert all("ours=unmeasured" in d.signature for d in nothing.differences)
    other = m.Context(SECOND, m.road(proxies.SOCKS5, proxies.V4, proxies.UDP_NONE, where=m.WHERE_CTX), ("dual",))
    assert pl._road_of(types.SimpleNamespace(contexts=(other,), road=cell.road), SECOND) == other.road.name != cell.road.name, "a context on another road is read on the road of the context"


def test_equal_forms_ds_after_fetch_start_on_a_plain_road_with_the_connect_of_the_page_to_an_address_are_green_and_the_form_is_read_from_the_road():
    """The red on the old code: the cell ``connect-5s-contexts`` (a plain road), forms ``ds>f`` equal on both sides, the CONNECT of the page to ``SITE4``: the old rule asked a CONNECT by name on every road and read ``blocked`` (``dns.dual ours=blocked``, run 50635586900)."""
    cell = m.cell_by_id(CONTEXTS)
    assert not cell.road.names_only
    green = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LATE_START), how="address"), retail_run(cell, lookup.LATE_START))
    assert green.differences == [] and green.reference_problems == []
    assert green.readings_ours["dns.dual"] == green.readings_retail["dns.dual"] == lookup.LATE_START
    by_name = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LATE_START), how="name"), retail_run(cell, lookup.LATE_START))
    assert by_name.differences == [], "a CONNECT by name is green on any road: the browser did not resolve the name"
    none = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.LATE_START), how="none"), retail_run(cell, lookup.LATE_START))
    assert [(d.column, d.unmeasured) for d in none.differences] == [("dns.dual", True)] and "ours=unmeasured" in none.differences[0].signature, "no CONNECT on the road stays unmeasured"
    names_only = m.cell_by_id("http-names-only")
    assert [(d.column, d.unmeasured) for d in judge(pl.verify_dns_phase, names_only, ours_run(names_only, visit("dual", lookup.LATE_START), how="address"), retail_run(names_only, lookup.LATE_START)).differences] == [("dns.dual", True)], "an address on a road that takes names only stays blocked"
    other = m.Context(SECOND, m.road(proxies.HTTP, proxies.V4, names_only=True), ("dual",))
    assert pl._road_in(types.SimpleNamespace(contexts=(other,), road=cell.road), SECOND).names_only and not pl._road_in(cell, cells.DEFAULT_CONTEXT).names_only


def test_a_context_of_ours_with_no_visit_has_no_reading():
    cell = m.cell_by_id(CONTEXTS)
    result = judge(pl.verify_dns_phase, cell, ours_run(cell, visit("dual", lookup.SAME)), retail_run(cell))
    assert result.differences == [] and sorted(result.readings_ours) == ["dns.dual"]


def test_the_phase_of_the_lookup_is_read_only_on_the_cells_of_the_list():
    other = m.cell_by_id("connect-5s-doh")
    result = judge(pl.verify_dns_phase, other, run(record(visit("dual", lookup.LOOKUP_TIME)), doh=("dual.test",)), run(record(visit("dual", lookup.SAME))))
    assert result.differences == [] and result.reference_problems == [] and result.readings_ours == {}
    assert "connect-5s-page-name" not in pl.DNS_CELLS and "connect-5s-doh" not in pl.DNS_CELLS


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cell with two more contexts

def test_the_cell_connect_5s_contexts_has_two_contexts_on_the_road_and_the_class_of_the_cell_without_contexts():
    cell, plain = m.cell_by_id(CONTEXTS), m.cell_by_id("connect-5s-doh")
    assert cell.id in [c.id for c in connect_5s.cells()]
    assert cell.road == plain.road and cell.road.klass == plain.road.klass == connect_5s.KLASS and cell.workload == plain.workload == "dual-only" and not cell.road.names_only
    assert cell.contexts == tuple(m.Context(name, cell.road, tuple(m.reads_of(cell.workload))) for name in (SECOND, THIRD))
    assert cell.ref_outcome == plain.ref_outcome and cell.ref_context_outcome is None and plain.contexts == ()
    assert dataclasses.replace(cell) == cell


def test_the_cell_connect_5s_contexts_is_read_in_three_contexts_by_the_time_of_a_page_and_the_phase_of_the_lookup():
    cell = m.cell_by_id(CONTEXTS)
    assert [prefix for _context, prefix, _dest in m.connect_start_pages(cell, m.reads_of(cell.workload))] == ["", "ctx:second-context/", "ctx:third-context/"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the permission of the third context

def test_a_cell_judged_on_the_outcome_takes_the_second_and_the_third_context_on_its_road_and_nothing_else():
    cell = m.cell_by_id(CONTEXTS)
    reads = tuple(m.reads_of(cell.workload))
    second, third = m.Context(SECOND, cell.road, reads), m.Context(THIRD, cell.road, reads)
    assert dataclasses.replace(cell, contexts=(second,)).contexts == (second,) and dataclasses.replace(cell, contexts=(second, third)).contexts == (second, third)
    elsewhere = m.road(proxies.SOCKS5, proxies.V4, proxies.UDP_NONE, where=m.WHERE_CTX)
    assert elsewhere != cell.road
    refused = {
        "the third alone": (third,),
        "the third before the second": (third, second),
        "a third with another name": (second, m.Context("fourth-context", cell.road, reads)),
        "three contexts": (second, third, m.Context(THIRD, cell.road, reads)),
        "a third with another destination": (second, m.Context(THIRD, cell.road, ("v4only",))),
        "a third on another road": (second, m.Context(THIRD, elsewhere, reads)),
        "a second on another road with the third": (m.Context(SECOND, elsewhere, reads), third),
    }
    for why, contexts in refused.items():
        with pytest.raises(ValueError, match="has a ref_outcome and contexts") as caught:
            dataclasses.replace(cell, contexts=contexts)
        assert "the cell %s" % cell.id in str(caught.value), why


def test_the_third_context_is_refused_on_a_cell_whose_second_context_is_on_another_road():
    cell = m.cell_by_id("by-name-socks5-context")
    other = cell.contexts[0]
    assert other.road != cell.road and dataclasses.replace(cell) == cell
    with pytest.raises(ValueError, match="has a ref_outcome and contexts"):
        dataclasses.replace(cell, contexts=(other, m.Context(THIRD, other.road, other.destinations)))
    with pytest.raises(ValueError, match="has a ref_outcome and contexts: its second-context is on the road of the cell"):
        dataclasses.replace(cell, contexts=(m.Context(SECOND, cell.road, other.destinations), m.Context(THIRD, cell.road, other.destinations)))


def test_the_permission_changes_nothing_for_the_cell_of_the_https_record_and_the_cells_that_are_not_judged_on_the_outcome():
    h3 = m.cell_by_id(m.NAMES_ONLY_H3_CELL)
    assert [c.name for c in h3.contexts] == [SECOND] and dataclasses.replace(h3) == h3
    with pytest.raises(ValueError, match="has a ref_outcome and contexts: its second-context is on the road of the cell"):
        dataclasses.replace(h3, ref_context_outcome=m.retail_through(h3.workload, h3.road))
    with_context = [c for c in m.cells_catalogue() if c.contexts and c.ref_outcome is None]
    assert with_context and all(dataclasses.replace(c) == c for c in with_context), "the cells with contexts that are not judged on the outcome keep their own contexts"


# ---------------------------------------------------------------------------------------------------------------------------------------------- an entry that may be absent

LATER = "dns.ctx:second-context/dual ours=a-lookup retail=no-lookup"
CLOSES = "78: D1, a connection behind a proxy waits for the session's own DNS lookup"


def known(**more: Any) -> Dict[str, Any]:
    return {"cell": CONTEXTS, "signature": LATER, "why": "the lookup of a context after the first may find its answer ready", "closes": CLOSES, "until_engine": 78, **more}


def found(*signatures: str, cell: str = CONTEXTS) -> m.CellResult:
    return m.CellResult(cell, [m.Difference(s.split(" ", 1)[0], s) for s in signatures], [])


def verdict(results: List[m.CellResult], entry: Dict[str, Any], system: str = "linux") -> m.Verdict:
    return m.judge(results, [entry], {}, [CONTEXTS], engine=77, system=system)


def test_an_entry_that_may_be_absent_is_valid_and_the_difference_seen_is_declared_and_green():
    entry = known(may_be_absent=True)
    assert m.known_problems({"differences": [entry]}, m.judged_ids(), None, "absent") == []
    seen = verdict([found(LATER)], entry)
    assert seen.red == [] and [row["status"] for row in seen.rows] == ["declared"]


def test_a_run_where_the_difference_is_not_seen_is_green_with_the_key_and_no_longer_seen_without_it():
    entry = known(may_be_absent=True)
    assert m.known_problems({"differences": [entry]}, m.judged_ids(), None, "absent") == []
    absent = verdict([found()], entry)
    assert absent.red == [] and absent.rows == []
    plain = verdict([found()], known())
    assert len(plain.red) == 1 and "no longer seen" in plain.red[0], "without the key the entry goes on being red when the difference is gone"


def test_a_third_reading_of_the_same_column_another_cell_and_another_system_stay_red_with_the_key():
    entry = known(may_be_absent=True)
    assert m.known_problems({"differences": [entry]}, m.judged_ids(), None, "absent") == []
    other_signature = "dns.ctx:second-context/dual ours=unmeasured expected=the fetchStart, domainLookupStart and domainLookupEnd of the navigation of the page"
    third = verdict([found(other_signature)], entry)
    assert len(third.red) == 1 and third.rows[0]["status"] == "differs" and "Where:" in third.red[0]
    both = verdict([found(LATER, "dns.ctx:second-context/dual ours=a-lookup retail=no-lookup-2")], entry)
    assert len(both.red) == 1 and both.rows[0]["status"] == "declared" and both.rows[1]["status"] == "differs"
    elsewhere = m.judge([found(LATER, cell="connect-5s-doh")], [entry], {}, [CONTEXTS, "connect-5s-doh"], engine=77, system="linux")
    assert len(elsewhere.red) == 1 and elsewhere.rows[0]["status"] == "differs", "another cell is not declared"
    windows_only = known(may_be_absent=True, os="windows")
    assert m.known_problems({"differences": [windows_only]}, m.judged_ids(), None, "absent") == []
    on_linux = verdict([found(LATER)], windows_only, system="linux")
    assert len(on_linux.red) == 1 and on_linux.rows[0]["status"] == "differs", "an entry of the other system declares nothing"
    assert verdict([found()], windows_only, system="linux").red == [], "and is not no longer seen there"


@pytest.mark.parametrize("change", [{"may_be_absent": 1}, {"may_be_absent": "true"}, {"may_be_absent": False}, {"may_be_absent": None}])
def test_the_key_must_be_true(change):
    problems = m.known_problems({"differences": [known(**change)]}, m.judged_ids(), None, "absent")
    assert len(problems) == 1 and "may_be_absent must be true" in problems[0] and "until_engine" in problems[0], problems


def test_the_key_needs_until_engine_and_changes_no_identity():
    entry = known(may_be_absent=True)
    del entry["until_engine"]
    problems = m.known_problems({"differences": [entry]}, m.judged_ids(), None, "absent")
    assert len(problems) >= 1 and any("may_be_absent must be true and only on an entry that has until_engine" in p for p in problems), problems
    twice = m.known_problems({"differences": [known(may_be_absent=True), known()]}, m.judged_ids(), None, "absent")
    assert twice != [], "two entries of the same cell, signature and system are still one identity, with or without the key"
