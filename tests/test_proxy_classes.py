"""The registry of the classes of proxies (``_proxy_classes``) and the points of ``Proxy`` that a class overrides (``_dualstack_proxies``).

* Every class of the catalogue is in the registry and nothing else is; each has a module with its double and its cells, or a reason why it has none, or cells of the matrix that already measure it (and those exist).
  A class that is none of these is red: somebody has to decide it. A module that is registered and missing is red, and so is every test that reads the catalogue of cells (``cells_catalogue``), by design.
* Every class says whether it is on the path of the release (``ClassEntry.path``): the classes on the path are exactly ``PATH_IDS``, none of them is pending or has a reason, and a pending class has its ``due`` and its note.
* ``covered_by`` names only cells that exist and have a ``ref_outcome`` through their own road (stock behind the same double); ``check_cells`` holds every module of ``CELL_MODULES`` to the same, the registry's or not.
* Every module of a class has ``rule_fired(cell, leg, records)`` and may declare ``LEGS_WITHOUT_THE_REQUEST``; each class is proven by at least one cell in which ours sends the request (``check_rule_contract``).
* The points of ``Proxy`` that a class overrides do, by default, what the proxy did before they existed (a plain proxy tunnels, answers the greeting, passes the headers, forwards the datagrams), and an override
  of each is taken (a code answered, a connection held, a source address, a datagram dropped, a request and an answer written by the class).
* A wait of a double ends when the proxy closes; no test waits for a time, and none asserts a number of seconds: a test that has to know a double reached its wait is told by an event.
* The matrix names the modules of the classes in one list (``_dualstack_matrix.CELL_MODULES``) and the verifications of an outcome in another (``OUTCOME_VERIFICATIONS``); nothing is found by the name of a file. Every module of the
  registry that is written is in the first, every ``_proxy_class_*`` in it is a module of the registry, and every row of the second resolves and is called by ``judge_outcome``, in order.
* A double that keeps a state between its connections puts it back with ``reset_state`` (called at the birth of every browser run): the same sequence of decisions after the reset is answered as the first time.

Loopback only (the IPv4 one).
"""
from __future__ import annotations

import contextlib
import dataclasses
import inspect
import ipaddress
import json
import os
import re
import select
import socket
import struct
import sys
import threading
import types
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import pytest

import _dualstack_cells as cells
import _dualstack_deadlines as deadlines
import _dualstack_lab as lab
import _dualstack_matrix as m
import _dualstack_page_lookup as page_lookup
import _dualstack_proxies as px
import _dualstack_services as services
import _proxy_class_proxy_by_name as by_name
import _proxy_class_several_addresses as several
import _proxy_class_socks5_unreachable as unreach
import _proxy_class_takes_addresses as takes
import _proxy_classes as pc
from _servers import LISTEN_QUEUE

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parent
LOOP4 = "127.0.0.1"
#: A socket or a wait that has not finished in this many seconds is stuck, not slow: a bound for a failure, never a pace.
DEAD_MAN = 20.0

#: The ids of the catalogue of proxy classes (the files ``classes/<id>.json``; 30 files, ``classes/*.json`` on main of the catalogue of the classes, which is the source), ``proxy-given-by-name``, the road variant of the cells that give the proxy by name, which has no file of its own, and the class of the lab that has no file of the catalogue yet (the one measured on retail 159.0.1; the one of the run of tf-crawl through the proxy ISP-A of 20/12 has its file since 20/12, among the 30), as the registry must have them: no more, no fewer.
EXPECTED_IDS = (
    "accepts-connect-after-about-five-seconds", "accepts-connect-by-address-and-name", "accepts-connect-to-port-80", "accepts-udp-associate-returns-no-datagram", "dual-stack-name-family-varies",
    "dual-stack-name-resolves-to-ipv4", "dual-stack-name-resolves-to-ipv6", "exit-changes-every-connection-without-session", "exit-changes-inside-session", "exit-without-ipv6-family",
    "fails-sometimes-inside-session", "fixed-exit-without-session-parameter", "gateway-name-has-several-addresses", "http-407-connection-close-without-credentials", "http-454-to-ipv6-literal",
    "http-522-after-three-seconds-to-connect-by-name", "http-525-after-about-ten-seconds", "ipv6-literal-fails-name-works", "proxy-given-by-name",
    "refuses-connect-to-address-accepts-name", "refuses-udp-associate", "resolves-names-at-resolver-in-another-country", "response-chunked-to-content-length", "response-headers-reordered",
    "rewrites-request-headers-absolute-form", "socks-reply-4-after-three-seconds-to-connect-by-name", "socks-reply-unanswered-within-three-seconds", "udp-carries-every-port", "udp-only-to-port-443",
    "udp-returns-unexpected-datagram",
    "socks-reply-4-after-three-seconds-to-a-service-of-mozilla", "socks5-takes-addresses", "socks-reply-4-to-connect-by-name-and-by-address",
)
#: The classes ON THE PATH of the release: the 17 that the catalogue (``classes/<id>.json`` on main of the catalogue of the classes, ``seen[].provider`` and ``seen[].ingress``) has seen on P2 or on P5 over SOCKS5, and three defects that the release corrects,
#: and the class "UDP to port 443 only", a prediction from the public documentation of a provider, never seen on a real proxy, not a measurement (a class with no double until then; the class itself is measured, seen on P1 and P3 over SOCKS5).
PATH_IDS = (
    "accepts-connect-by-address-and-name", "accepts-connect-to-port-80", "accepts-udp-associate-returns-no-datagram", "dual-stack-name-resolves-to-ipv4", "exit-changes-every-connection-without-session",
    "exit-without-ipv6-family", "fails-sometimes-inside-session", "fixed-exit-without-session-parameter", "gateway-name-has-several-addresses", "refuses-connect-to-address-accepts-name",
    "refuses-udp-associate", "socks-reply-4-after-three-seconds-to-connect-by-name", "socks-reply-unanswered-within-three-seconds", "udp-carries-every-port",
    "accepts-connect-after-about-five-seconds", "http-525-after-about-ten-seconds", "http-454-to-ipv6-literal",
    "udp-only-to-port-443",
)
PENDING_DUE = "2026-12-23"
MODULES = tuple(sorted(pc.modules()))      # the modules that are written: a pending class has no module here


def cell_ids_without_classes() -> set:
    """The ids of the cells the matrix had before the classes: the ones a ``covered_by`` may name."""
    return {c.id for c in m._direct_cells() + m._proxy_cells() + m._extra_cells() + m._names_only_cells()}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the registry

def test_the_registry_has_the_ids_of_the_catalogue_and_no_other():
    assert len(EXPECTED_IDS) == 33 and len(set(EXPECTED_IDS)) == 33
    assert sorted(k for k in pc.CLASSES if k not in pc.CLASSES_OF_THE_DECLARED_LIST) == sorted(EXPECTED_IDS), "an id in the registry that the catalogue has not, or one of the catalogue the registry has not"
    assert not set(EXPECTED_IDS) & pc.CLASSES_OF_THE_DECLARED_LIST, "a class of the declared list is not a class of the catalogue"
    assert all(entry.id == klass for klass, entry in pc.CLASSES.items())


def test_the_classes_on_the_path_of_the_release_are_exactly_the_ones_the_catalogue_puts_there():
    assert len(PATH_IDS) == 18 and len(set(PATH_IDS)) == 18 and set(PATH_IDS) <= set(EXPECTED_IDS)
    assert sorted(klass for klass, entry in pc.CLASSES.items() if entry.path) == sorted(PATH_IDS), "a class on the path with no path written, or a path written on a class that is not on it"


@pytest.mark.parametrize("klass", PATH_IDS)
def test_a_class_on_the_path_is_measured_by_a_double_or_cells_and_says_where_it_was_seen(klass):
    entry = pc.CLASSES[klass]
    assert not entry.pending and not entry.reason and (entry.module or entry.covered_by), "the class %s is on the path of the release and is not measured: it has a module or covered_by" % klass
    assert entry.path.isascii() and "seen[]" in entry.path, "the path of %s says where the catalogue has it seen" % klass


@pytest.mark.parametrize("klass", [klass for klass, entry in pc.CLASSES.items() if entry.pending])
def test_a_pending_class_is_off_the_path_and_has_its_due_date_and_the_reason_it_is_off(klass):
    entry = pc.CLASSES[klass]
    assert not entry.path and klass not in PATH_IDS and not entry.reason and not entry.covered_by
    assert entry.due == PENDING_DUE, "the class %s is pending and its double is due on %s" % (klass, PENDING_DUE)
    assert entry.note.isascii() and "not on the path of the release" in entry.note and "seen" in entry.note, "the note of %s says on which providers and ingresses it was seen and why that is not the path" % klass


def test_only_a_pending_class_has_a_due_date_and_a_class_on_the_path_is_never_pending_or_a_reason():
    assert [klass for klass, entry in pc.CLASSES.items() if entry.due and not entry.pending] == []
    for given in (dict(pending=True, note="a note"), dict(reason="not reproducible in the lab: x")):
        with pytest.raises(ValueError, match="on the path"):
            pc.ClassEntry("a-class", path="seen on P2", **given)
    with pytest.raises(ValueError, match="due date"):
        pc.ClassEntry("a-class", module="_proxy_class_x", due=PENDING_DUE)
    assert pc.ClassEntry("a-class", path="seen on P2", module="_proxy_class_x").path and pc.ClassEntry("a-class", pending=True, note="a note", due=PENDING_DUE).due == PENDING_DUE


@pytest.mark.parametrize("klass", EXPECTED_IDS)
def test_every_class_has_its_module_or_its_reason_or_cells_that_exist(klass):
    entry = pc.CLASSES[klass]
    if entry.pending:      # allowed only with its reason written: the pending classes are the list of what is not measured, which blocks the publication from the sheet of the release, not the verdict of a round
        assert entry.note.strip() and entry.note.isascii(), "the class %s is pending with no reason written" % klass
        return
    if entry.module is not None:
        assert (TESTS / (entry.module + ".py")).is_file(), "tests/%s.py is the module of the class %s and does not exist" % (entry.module, klass)
    elif entry.reason is not None:
        assert entry.reason.isascii() and entry.reason.startswith(("not reproducible in the lab: ", "to be remeasured: ")), entry.reason
    else:
        missing = [cell for cell in entry.covered_by if cell not in cell_ids_without_classes()]
        assert not missing, "the cells %s that cover the class %s are not in the matrix" % (", ".join(missing), klass)


@pytest.mark.parametrize("klass", [klass for klass, entry in pc.CLASSES.items() if entry.covered_by])
def test_a_class_covered_by_cells_of_the_matrix_has_them_judged_against_retail_through_the_same_double(klass):
    """A class that has no module of its own is the cells of the matrix it names (``covered_by``): each is judged on the outcome against retail run through its own double (``Cell.ref_outcome``), as the cells of a module are. The double of the retail is the one ``retail_through`` gives: the road itself, or behind SOCKS4 its home twin (``home_twin``, tests/_dualstack_matrix.py:214-230)."""
    cells_by_id = {c.id: c for c in m.cells_catalogue()}
    for cell_id in pc.CLASSES[klass].covered_by:
        cell = cells_by_id[cell_id]
        assert cell.road is not None and cell.ref_outcome is not None
        expected = m.retail_through(cell.workload, cell.road).road
        assert cell.ref_outcome.road == expected, "the cell %s of the class %s is not judged against retail through its own double: expected %r, found %r" % (cell_id, klass, expected, cell.ref_outcome.road)


@pytest.mark.parametrize("module", MODULES)
def test_a_module_of_a_class_has_its_proxy_and_cells_judged_against_retail_through_the_same_double(module):
    ids = pc.modules()[module]
    for klass in ids:
        proxy = pc.proxy_class(klass)
        assert issubclass(proxy, px.Proxy) and proxy is not px.Proxy, "PROXY of %s is a subclass of Proxy of its own" % module
    found = list(pc.load_module(module).cells())
    assert found or all(pc.CLASSES[klass].cellless for klass in ids), "%s has no cell" % module
    assert len({c.id for c in found}) == len(found), "two cells of %s have the same id" % module
    for cell in found:
        assert cell.road is not None and cell.road.klass in ids, "the road of the cell %s is not of a class of %s" % (cell.id, module)
        assert cell.ref_outcome is not None and cell.ref_outcome.road == cell.road, "the cell %s is not judged against retail through its own double" % cell.id
    for klass in ids:
        assert pc.CLASSES[klass].cellless or any(c.road.klass == klass for c in found), "%s has no cell of the class %s" % (module, klass)


def cells_of_the_classes() -> List[Any]:
    """The cells of the modules the matrix names (``CELL_MODULES``), taken the way ``cells_catalogue`` takes them."""
    return [cell for name in m.CELL_MODULES for cell in pc.load_module(name).cells()]


def test_the_catalogue_of_cells_holds_the_cells_of_the_classes_once_each():
    ids = [c.id for c in m.cells_catalogue()]
    assert len(ids) == len(set(ids))
    assert {c.id for c in cells_of_the_classes()} <= set(ids)
    assert not ({c.id for c in cells_of_the_classes()} & cell_ids_without_classes()), "a cell of a class takes the id of a cell that the matrix already had"


def test_a_module_that_is_registered_and_missing_is_an_error_and_never_a_class_or_a_cell_less(monkeypatch):
    monkeypatch.setattr(pc, "CLASSES", {"a-class": pc.ClassEntry("a-class", module="_proxy_class_that_is_not_there")})
    monkeypatch.setattr(m, "CELL_MODULES", ("_proxy_class_that_is_not_there",))
    with pytest.raises(pc.MissingClassModule, match="_proxy_class_that_is_not_there"):
        m.cells_catalogue()
    with pytest.raises(pc.MissingClassModule, match="_proxy_class_that_is_not_there"):
        pc.proxy_class("a-class")


def test_the_modules_the_matrix_names_are_the_modules_of_the_registry_that_are_written():
    absent = [name for name in pc.modules() if name not in m.CELL_MODULES]
    assert not absent, "%s is a registered module that is written (not pending) and CELL_MODULES of the matrix does not name it: its cells are not in the catalogue" % ", ".join(absent)
    assert len(set(m.CELL_MODULES)) == len(m.CELL_MODULES), "a module is named once"
    unregistered = [name for name in m.CELL_MODULES if name.startswith("_proxy_class_") and name not in pc.modules()]
    assert not unregistered, "%s is named in CELL_MODULES and is not a registered module that is written: register it (not pending), or take it out" % ", ".join(unregistered)


def test_a_module_the_registry_does_not_hold_is_not_checked_and_one_it_holds_is_checked_cell_by_cell():
    cell = cells_of_the_classes()[0]
    assert pc.check_cells("_proxy_class_that_the_registry_does_not_hold", [cell]) == [cell]
    module, ids = next(iter(pc.modules().items()))
    other = next(c for c in cells_of_the_classes() if c.road.klass not in ids)
    with pytest.raises(ValueError, match=other.id):
        pc.check_cells(module, [other])
    with pytest.raises(ValueError, match="has no cell for the class"):
        pc.check_cells(module, [])


def test_every_module_of_the_matrix_is_checked_cell_by_cell_the_registry_s_or_not():
    """``check_cells`` holds EVERY module of ``CELL_MODULES`` to a road and a ``ref_outcome`` through it, also a module that the registry does not hold (another coordinator's)."""
    good = cells_of_the_classes()[0]
    no_outcome = dataclasses.replace(good, ref_outcome=None, unreachable=())
    no_road = dataclasses.replace(good, road=None, ref_outcome=None, unreachable=())
    held = next(iter(pc.modules()))
    assert pc.check_cells("_proxy_class_that_the_registry_does_not_hold", [good]) == [good]
    with pytest.raises(ValueError, match="no ref_outcome through its own road"):
        pc.check_cells("_proxy_class_that_the_registry_does_not_hold", [no_outcome])
    with pytest.raises(ValueError, match="has no road"):
        pc.check_cells("_proxy_class_that_the_registry_does_not_hold", [no_road])
    with pytest.raises(ValueError, match=no_outcome.id):
        pc.check_cells(held, [no_outcome])
    for name in m.CELL_MODULES:
        found = list(pc.load_module(name).cells())
        assert pc.check_cells(name, found) == found
        assert all(cell.road is not None and cell.ref_outcome is not None and cell.ref_outcome.road == cell.road for cell in found), name


def test_every_cell_a_class_is_covered_by_exists_and_has_stock_behind_the_same_double():
    pc.check_covered_by(m.cells_catalogue())


def test_a_class_covered_by_a_cell_that_is_missing_or_has_no_ref_outcome_is_an_error_that_names_both(monkeypatch):
    cells = list(m.cells_catalogue())
    covered = next(entry for entry in pc.CLASSES.values() if entry.covered_by)
    cell = next(c for c in cells if c.id == covered.covered_by[0])
    without = [dataclasses.replace(cell, ref_outcome=None, unreachable=()) if c.id == cell.id else c for c in cells]
    with pytest.raises(ValueError, match="%s.*%s" % (covered.id, cell.id)):
        pc.check_covered_by(without)
    with pytest.raises(ValueError, match="%s.*%s" % (covered.id, cell.id)):
        pc.check_covered_by([c for c in cells if c.id != cell.id])
    monkeypatch.setattr(pc, "CLASSES", {"a-class": pc.ClassEntry("a-class", covered_by=("a-cell-that-is-not-there",))})
    with pytest.raises(ValueError, match="a-class.*a-cell-that-is-not-there"):
        pc.check_covered_by(cells)


def test_every_row_of_the_verifications_of_an_outcome_resolves_to_a_function():
    rows = m.outcome_verifications()
    assert [row for row, _function in rows] == list(m.OUTCOME_VERIFICATIONS) and len(set(m.OUTCOME_VERIFICATIONS)) == len(m.OUTCOME_VERIFICATIONS)
    assert [function for _row, function in rows] == [m.verify_outcome_loads, m.verify_outcome_checks, m.verify_class_rule_fired, deadlines.verify_launch_deadline,
                                                           page_lookup.verify_resolvers, page_lookup.verify_dns_phase], "today the six rows are the load of each destination, the checks of the cell, the rule of the class that fired, the deadline of the launch, the resolvers of the name of the page and the phase of its lookup, in this order"
    for row, function in rows:
        assert list(inspect.signature(function).parameters) == ["cell", "ours", "outcome_run", "ports", "result"], row


@pytest.mark.parametrize("row", [("_module_of_a_row_that_is_not_there", "verify"), ("_dualstack_matrix", "a_function_that_is_not_there")], ids=["module", "function"])
def test_a_row_of_the_verifications_that_does_not_resolve_is_an_error_that_names_the_row(monkeypatch, row):
    monkeypatch.setattr(m, "OUTCOME_VERIFICATIONS", tuple(m.OUTCOME_VERIFICATIONS) + (row,))
    with pytest.raises(ValueError, match=re.escape(repr(row))):
        m.outcome_verifications()
    cell = m.cell_by_id("socks5-names-only")
    monkeypatch.setattr(m, "readings", lambda *args, **kwargs: {})
    with pytest.raises(ValueError, match=re.escape(repr(row))):
        m.judge_outcome(cell, types.SimpleNamespace(record={}), types.SimpleNamespace(record={}), object(), m.CellResult(cell.id, []))


def test_judge_outcome_calls_every_row_of_the_verifications_in_order_with_the_cell_the_runs_the_ports_and_the_result(monkeypatch):
    calls: List[Tuple[str, Tuple[Any, ...]]] = []
    module = types.ModuleType("_module_of_the_rows_of_the_test")
    module.first = lambda *args: calls.append(("first", args))
    module.second = lambda *args: calls.append(("second", args))
    monkeypatch.setitem(sys.modules, "_module_of_the_rows_of_the_test", module)
    monkeypatch.setattr(m, "OUTCOME_VERIFICATIONS", (("_module_of_the_rows_of_the_test", "first"), ("_module_of_the_rows_of_the_test", "second")))
    monkeypatch.setattr(m, "readings", lambda record, **kwargs: {"tcp.dual": record["reading"]})
    cell = m.cell_by_id("socks5-names-only")
    ours, retail, ports, result = types.SimpleNamespace(record={"reading": "ok/4"}), types.SimpleNamespace(record={"reading": "ok/6"}), object(), m.CellResult(cell.id, [])
    assert m.judge_outcome(cell, ours, retail, ports, result) is result
    assert [name for name, _args in calls] == ["first", "second"]
    assert all(args[0] is cell and args[1] is ours and args[2] is retail and args[3] is ports and args[4] is result for _name, args in calls)
    assert result.readings_ours == {"tcp.dual": "ok/4"} and result.readings_retail == {"tcp.dual": "ok/6"}, "the readings are in the result before the first row is called"
    calls.clear()
    assert m.judge_outcome(cell, ours, None, ports, result) is result and calls == [], "a retail run that was not made is a problem of the reference already, and no row is called"


@pytest.mark.parametrize("klass", ["udp-returns-unexpected-datagram", "refuses-connect-to-address-accepts-name", "ipv6-literal-fails-name-works"])
def test_a_class_without_a_module_has_no_proxy_class(klass):
    with pytest.raises(ValueError, match=klass):
        pc.proxy_class(klass)
    with pytest.raises(KeyError, match="no-such-class"):
        pc.proxy_class("no-such-class")


def test_an_entry_has_exactly_one_of_a_module_a_reason_cells_or_nothing_yet():
    for given in ({}, {"module": "_proxy_class_x", "reason": "not reproducible in the lab: x"}, {"reason": "not reproducible in the lab: x", "covered_by": ("a",)}):
        with pytest.raises(ValueError, match="exactly one"):
            pc.ClassEntry("a-class", **given)
    with pytest.raises(ValueError, match="_proxy_class_"):
        pc.ClassEntry("a-class", module="other_name")
    with pytest.raises(ValueError, match="pending"):
        pc.ClassEntry("a-class", pending=True, reason="not reproducible in the lab: x")
    with pytest.raises(ValueError, match="pending"):
        pc.ClassEntry("a-class", pending=True)
    with pytest.raises(ValueError, match="pending with no note"):
        pc.ClassEntry("a-class", pending=True, module="_proxy_class_x")
    assert pc.ClassEntry("a-class", pending=True, module="_proxy_class_x", note="a note").pending and pc.ClassEntry("a-class", pending=True, note="a note").pending


def test_a_pending_class_is_no_cell_of_the_matrix_and_no_error_while_the_class_with_a_missing_module_is_one(monkeypatch):
    monkeypatch.setattr(pc, "CLASSES", {"a-class": pc.ClassEntry("a-class", module="_proxy_class_that_is_not_there", pending=True, note="a note"), "b-class": pc.ClassEntry("b-class", pending=True, note="a note")})
    assert pc.check_cells("_proxy_class_that_is_not_there", []) == [] and pc.modules() == {} and pc.pending_ids() == ["a-class", "b-class"], "a pending class is not checked: it brings no cell and asks for none"
    for klass in ("a-class", "b-class"):
        with pytest.raises(ValueError, match="no double yet"):
            pc.proxy_class(klass)


#: The classes that were seen to answer differently from one time to the next on the real proxy: each says how a fixed rule of its double (by name or by order number, never random) stands for that.
SOMETIMES_IDS = ("socks-reply-4-after-three-seconds-to-a-service-of-mozilla", "socks-reply-4-after-three-seconds-to-connect-by-name", "http-522-after-three-seconds-to-connect-by-name", "accepts-connect-after-about-five-seconds",
                 "socks-reply-unanswered-within-three-seconds", "exit-changes-inside-session", "fails-sometimes-inside-session", "ipv6-literal-fails-name-works",
                 "http-525-after-about-ten-seconds", "http-454-to-ipv6-literal")


@pytest.mark.parametrize("klass", SOMETIMES_IDS)
def test_a_class_that_answers_differently_from_one_time_to_the_next_says_how_a_fixed_rule_stands_for_it(klass):
    if pc.CLASSES[klass].pending:      # no double yet: its reason is written (test_every_class_has_its_module_or_its_reason_or_cells_that_exist), and the rule comes with the double
        return
    assert pc.CLASSES[klass].sometimes.strip(), "the entry of %s has no `sometimes`: say how a rule fixed and declared (by name or by order number, never random) represents what the real proxy does sometimes" % klass


# ---------------------------------------------------------------------------------------------------------------------------------------------- the contract of a module about the rule of its class

def _a_module_and_one_class_of_it():
    """A module of the registry, one of its classes, and the cells of that class."""
    module, ids = next(iter(pc.modules().items()))
    found = [cell for cell in pc.load_module(module).cells() if cell.road.klass == ids[0]]
    return module, ids[0], found


def _fake_module(rule: Any = lambda cell, leg, records: None, **names: Any) -> Any:
    return types.SimpleNamespace(rule_fired=rule, **names)


@pytest.mark.parametrize("module", MODULES)
def test_a_module_says_when_the_rule_of_its_class_fired_and_proves_the_class_where_ours_sends_the_request(module):
    """``rule_fired`` is callable on every module; every key of ``LEGS_WITHOUT_THE_REQUEST`` is a cell of the module and every leg is ours or retail; every class has a cell where ours is NOT declared without the request."""
    loaded = pc.load_module(module)
    assert callable(getattr(loaded, "rule_fired", None)), "%s has no rule_fired(cell, leg, records)" % module
    found = list(loaded.cells())
    without = getattr(loaded, "LEGS_WITHOUT_THE_REQUEST", {})
    assert set(without) <= {cell.id for cell in found} and all(set(legs) <= set(pc.LEGS) for legs in without.values())
    for klass in pc.modules()[module]:
        assert pc.CLASSES[klass].cellless or any(cell.road.klass == klass and "ours" not in without.get(cell.id, {}) for cell in found), "every cell of %s declares ours without the request" % klass
    pc.check_rule_contract(module, loaded, found, pc.modules()[module])


def test_the_contract_of_the_rule_of_a_class_refuses_what_it_does_not_allow():
    module, klass, found = _a_module_and_one_class_of_it()
    cell = found[0]
    pc.check_rule_contract(module, _fake_module(), found, (klass,))
    pc.check_rule_contract(module, _fake_module(LEGS_WITHOUT_THE_REQUEST={cell.id: {"retail": "retail asks by name"}}), found, (klass,))
    for fake, match in ((types.SimpleNamespace(), "no callable rule_fired"), (types.SimpleNamespace(rule_fired=None), "no callable rule_fired"), (_fake_module(lambda cell: None), "takes"),
                        (_fake_module(LEGS_WITHOUT_THE_REQUEST={"a-cell-that-is-not-there": {"ours": "x"}}), "not a cell of the module"),
                        (_fake_module(LEGS_WITHOUT_THE_REQUEST={cell.id: {"both": "x"}}), "the leg 'both'"),
                        (_fake_module(LEGS_WITHOUT_THE_REQUEST={cell.id: {"retail": " "}}), "no reason"),
                        (_fake_module(LEGS_WITHOUT_THE_REQUEST={c.id: {"ours": "x"} for c in found}), "declares ours without the request")):
        with pytest.raises(ValueError, match=match):
            pc.check_rule_contract(module, fake, found, (klass,))


# ---------------------------------------------------------------------------------------------------------------------------------------------- from the road to the process of the doubles

def test_a_road_with_a_class_is_a_proxy_of_its_own_and_its_configuration_names_the_class():
    plain, named = m.road(px.SOCKS5, px.V4, px.UDP_NONE), m.road(px.SOCKS5, px.V4, px.UDP_NONE, klass="a-class")
    assert plain.klass == "" and plain.name == "socks5-none-v4" and m.NAMES_ONLY_SOCKS5_ROAD.name == "socks5-none-v4-names-only", "a road without a class keeps its name"
    assert named.name == "socks5-none-v4-a-class" and named != plain and named != m.road(px.SOCKS5, px.V4, px.UDP_NONE, klass="another-class")
    assert px.ProxyConfig.from_dict({"name": "n", "type": "http", "host": LOOP4, "klass": "a-class"}).klass == "a-class"
    assert px.ProxyConfig.from_dict({"name": "n", "type": "http", "host": LOOP4}).klass == ""


def test_the_process_of_the_doubles_builds_the_proxy_from_the_module_of_the_class(monkeypatch):
    class Double(px.Proxy):
        pass

    module = types.ModuleType("_proxy_class_double_for_the_test")
    module.PROXY = Double
    monkeypatch.setitem(sys.modules, "_proxy_class_double_for_the_test", module)
    monkeypatch.setattr(pc, "CLASSES", {"a-class": pc.ClassEntry("a-class", module="_proxy_class_double_for_the_test")})
    assert px.proxy_type("a-class") is Double and px.proxy_type("") is px.Proxy


def test_a_decision_on_a_connect_is_checked_where_it_is_made():
    assert px.SERVE_NOW == px.ConnectDecision() and px.serve_after(5) == px.ConnectDecision(px.SERVE, 0, 5)
    assert px.reply_after(4, 7) == px.ConnectDecision(px.REPLY, 4, 7) and px.hold_until_closed() == px.ConnectDecision(px.HOLD)
    for bad in (dict(action="burn"), dict(action=px.REPLY), dict(action=px.REPLY, code=700), dict(action=px.HOLD, delay_ms=1), dict(action=px.SERVE, delay_ms=-1)):
        with pytest.raises(ValueError):
            px.ConnectDecision(**bad)


def test_the_points_a_class_overrides_have_the_signatures_the_contract_gives_and_a_docstring():
    points = {"socks5_negotiate": ["self", "conn"], "decide_connect": ["self", "host", "port", "family", "order"], "exit_source": ["self", "family", "address", "port"],
              "open_upstream": ["self", "family", "address", "port"], "udp_forwards": ["self", "host", "port", "family"], "request_headers": ["self", "method", "target", "headers"],
              "relay_response": ["self", "conn", "upstream"]}
    for name, parameters in points.items():
        point = getattr(px.Proxy, name)
        assert list(inspect.signature(point).parameters) == parameters, name
        assert point.__doc__ and len(point.__doc__) > 40, "%s has no docstring" % name


# ---------------------------------------------------------------------------------------------------------------------------------------------- a proxy and its client, on loopback

@contextlib.contextmanager
def running(cls: type, kind: str, on_record: Optional[Callable[[Dict[str, Any]], None]] = None, **options: Any) -> Iterator[Tuple[Any, List[Dict[str, Any]]]]:
    """A started proxy of ``cls`` (the IPv4 loopback only, exit policy ``v4``) and the records it wrote; stopped when the block ends, with no thread left."""
    records: List[Dict[str, Any]] = []

    def log(record: Dict[str, Any]) -> None:
        records.append(record)
        if on_record is not None:
            on_record(record)

    config = px.ProxyConfig(name="unit-%s" % kind, kind=kind, host=LOOP4, port=0, policy=px.V4, **options)
    proxy = cls(config, lambda name: [(4, LOOP4)], log)
    proxy.start()
    try:
        yield proxy, records
    finally:
        survivors = proxy.stop()
    assert survivors == [], "threads of the proxy outlived its close: %s" % survivors


@contextlib.contextmanager
def listening() -> Iterator[socket.socket]:
    """A TCP site: a listening socket (the kernel completes the connections; ``accept`` hands them over)."""
    site = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    site.bind((LOOP4, 0))
    site.listen(LISTEN_QUEUE)
    site.settimeout(DEAD_MAN)
    try:
        yield site
    finally:
        site.close()


def read_n(sock: socket.socket, count: int) -> bytes:
    data = b""
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk:
            break
        data += chunk
    return data


def read_all(sock: socket.socket) -> bytes:
    data = b""
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            return data
        data += chunk


def socks5_request(proxy: Any, port: int, wait_for_reply: bool = True) -> Tuple[socket.socket, bytes]:
    """The greeting and a CONNECT to ``LOOP4``:``port`` (ATYP 1) through ``proxy``: the client socket and the 10 bytes of the reply (empty when ``wait_for_reply`` is False)."""
    client = socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)
    client.sendall(b"\x05\x01\x00")
    assert read_n(client, 2) == b"\x05\x00"
    client.sendall(b"\x05\x01\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", port))
    return client, read_n(client, 10) if wait_for_reply else b""


def http_connect(proxy: Any, port: int) -> Tuple[socket.socket, bytes]:
    """A CONNECT to ``LOOP4``:``port`` through ``proxy`` (HTTP/1.1): the client socket and the head of the answer."""
    client = socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)
    client.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n\r\n" % (LOOP4, port, LOOP4, port)).encode("ascii"))
    head = b""
    while b"\r\n\r\n" not in head:
        chunk = client.recv(4096)
        if not chunk:
            break
        head += chunk
    return client, head


def scripted(decision: px.ConnectDecision, seen: Optional[List[Tuple[Any, ...]]] = None, reached: Optional[threading.Event] = None) -> type:
    """A class of proxy that answers every CONNECT with ``decision``, notes what it was asked in ``seen`` and sets ``reached`` before it returns."""
    class Scripted(px.Proxy):
        def decide_connect(self, host: str, port: int, family: Optional[int], order: int) -> px.ConnectDecision:
            if seen is not None:
                seen.append((host, port, family, order))
            if reached is not None:
                reached.set()
            return decision

    return Scripted


# ---------------------------------------------------------------------------------------------------------------------------------------------- what the points do by default

def test_by_default_a_proxy_serves_every_connect_forwards_every_datagram_and_leaves_from_the_address_the_system_chooses():
    with running(px.Proxy, px.SOCKS5) as (proxy, _records):
        assert proxy.decide_connect("a.test", 443, None, 1) is px.SERVE_NOW and proxy.decide_connect(LOOP4, 80, 4, 9) is px.SERVE_NOW
        assert px.SERVE_NOW.delay_ms == 0 and px.SERVE_NOW.action == px.SERVE
        assert proxy.udp_forwards("a.test", 443, None) is True and proxy.udp_forwards(LOOP4, 1, 4) is True
        assert proxy.exit_source(4, LOOP4, 443) is None


def test_by_default_the_headers_of_a_request_of_the_absolute_form_are_the_clients_without_connection_and_proxy_lines():
    sent = [("Host", " a"), ("Connection", " keep-alive"), ("Keep-Alive", " 1"), ("Proxy-Connection", " x"), ("proxy-authorization", " y"), ("X-One", " 1")]
    with running(px.Proxy, px.HTTP) as (proxy, _records):
        assert proxy.request_headers("GET", "http://a.test/", sent) == [("Host", " a"), ("X-One", " 1")]


def test_by_default_the_socks5_greeting_answers_the_method_and_refuses_the_one_the_proxy_has_not():
    with running(px.Proxy, px.SOCKS5) as (proxy, records):
        client = socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)
        with contextlib.closing(client):
            client.sendall(b"\x05\x01\x02")      # username and password only: a proxy without credentials has no such method
            assert read_n(client, 2) == b"\x05\xff"
        assert [r["outcome"] for r in records] == [px.NO_METHOD]


@pytest.mark.parametrize("kind", [px.SOCKS5, px.HTTP])
def test_a_plain_proxy_tunnels_a_connect(kind):
    with listening() as site, running(px.Proxy, kind) as (proxy, records):
        client, answer = socks5_request(proxy, site.getsockname()[1]) if kind == px.SOCKS5 else http_connect(proxy, site.getsockname()[1])
        with contextlib.closing(client):
            assert (answer[1] == 0) if kind == px.SOCKS5 else answer.startswith(b"HTTP/1.1 200 Connection Established\r\n")
            peer, _ = site.accept()
            peer.close()
        assert [r["outcome"] for r in records if r["command"] == "CONNECT"] == [px.OK]


@pytest.mark.parametrize("kind", [px.SOCKS5, px.HTTP])
def test_a_class_that_answers_a_connect_with_a_code_sends_that_code_and_records_it_without_dialling(kind):
    code = 4 if kind == px.SOCKS5 else 522
    seen: List[Tuple[Any, ...]] = []
    with listening() as site, running(scripted(px.reply_after(code), seen), kind) as (proxy, records):
        port = site.getsockname()[1]
        client, answer = socks5_request(proxy, port) if kind == px.SOCKS5 else http_connect(proxy, port)
        with contextlib.closing(client):
            assert (answer[1] == code) if kind == px.SOCKS5 else answer.startswith(b"HTTP/1.1 522 Connection Timed Out\r\n")
        scripted_records = [r for r in records if r["outcome"] == px.SCRIPTED_REPLY]
        assert len(scripted_records) == 1 and scripted_records[0]["code"] == code and scripted_records[0]["order"] == 1 and scripted_records[0]["target"] == LOOP4
        assert [r for r in records if r["outcome"] == px.OK] == [], "the proxy answered with the code of the class and did not dial the site"
    assert seen == [(LOOP4, port, 4, 1)]


def test_the_order_a_class_is_given_counts_the_connects_that_reach_the_decision_on_the_proxy():
    seen: List[Tuple[Any, ...]] = []
    with listening() as site, running(scripted(px.SERVE_NOW, seen), px.SOCKS5) as (proxy, _records):
        port = site.getsockname()[1]
        for _ in range(2):
            client, answer = socks5_request(proxy, port)
            with contextlib.closing(client):
                assert answer[1] == 0
    assert [entry[3] for entry in seen] == [1, 2] and {entry[:3] for entry in seen} == {(LOOP4, port, 4)}


def test_a_connect_that_is_held_gets_no_answer_and_does_not_keep_the_proxy_from_stopping():
    reached = threading.Event()
    with running(scripted(px.hold_until_closed(), reached=reached), px.SOCKS5) as (proxy, records):
        client, _ = socks5_request(proxy, 9, wait_for_reply=False)
        assert reached.wait(DEAD_MAN), "the proxy never asked the class what to do with the CONNECT"
    with contextlib.closing(client):
        try:
            data = client.recv(16)
        except OSError:
            data = b""
    assert data == b"", "a held CONNECT is never answered"
    assert [r["outcome"] for r in records if r["command"] == "CONNECT"] == [px.HELD]


def test_an_answer_that_waits_for_a_time_does_not_keep_the_proxy_from_stopping_and_is_not_sent_when_the_proxy_closes():
    reached = threading.Event()
    an_hour = 3600 * 1000
    with running(scripted(px.reply_after(4, an_hour), reached=reached), px.SOCKS5) as (proxy, records):
        client, _ = socks5_request(proxy, 9, wait_for_reply=False)
        assert reached.wait(DEAD_MAN), "the proxy never asked the class what to do with the CONNECT"
    with contextlib.closing(client):
        try:
            data = client.recv(16)
        except OSError:
            data = b""
    assert data == b"" and [r for r in records if r["outcome"] == px.SCRIPTED_REPLY] == []


class _FromTheSecondLoopbackAddress(px.Proxy):
    def exit_source(self, family: int, address: str, port: int) -> Optional[str]:
        return "127.0.0.2"


@pytest.mark.parametrize("cls, source", [(px.Proxy, "127.0.0.1"), (_FromTheSecondLoopbackAddress, "127.0.0.2")], ids=["default", "class"])
def test_the_socket_towards_the_site_leaves_from_the_source_the_class_chooses(cls, source):
    with listening() as site, running(cls, px.SOCKS5) as (proxy, _records):
        client, answer = socks5_request(proxy, site.getsockname()[1])
        with contextlib.closing(client):
            assert answer[1] == 0
            peer, address = site.accept()
            peer.close()
    assert address[0] == source, "the site sees the connection of the proxy come from the address the class chose"


class _DropsEveryDatagram(px.Proxy):
    def udp_forwards(self, host: str, port: int, family: Optional[int]) -> bool:
        return False


class _UdpEcho:
    """A UDP site on the loopback that answers every datagram with ``echo:`` and it."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((LOOP4, 0))
        self.port = self.sock.getsockname()[1]
        self._stop_r, self._stop_w = socket.socketpair()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="udp-echo-of-the-test")
        self._thread.start()

    def _loop(self) -> None:
        while True:
            ready, _, _ = select.select([self.sock, self._stop_r], [], [])
            if self._stop_r in ready:
                return
            try:
                data, source = self.sock.recvfrom(65535)
                self.sock.sendto(b"echo:" + data, source)
            except OSError:
                continue

    def close(self) -> None:
        self._stop_w.send(b"x")
        self._thread.join(DEAD_MAN)
        for sock in (self.sock, self._stop_r, self._stop_w):
            sock.close()


@pytest.mark.parametrize("cls, forwarded", [(px.Proxy, True), (_DropsEveryDatagram, False)], ids=["default", "class"])
def test_the_udp_relay_forwards_a_datagram_unless_the_class_drops_it(cls, forwarded):
    dropped = threading.Event()
    echo = _UdpEcho()
    try:
        with running(cls, px.SOCKS5, on_record=lambda r: dropped.set() if r.get("outcome") == px.DROPPED_CLASS else None, udp=px.UDP_BOTH) as (proxy, records):
            control = socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)
            with contextlib.closing(control):
                control.sendall(b"\x05\x01\x00")
                assert read_n(control, 2) == b"\x05\x00"
                control.sendall(b"\x05\x03\x00\x01" + bytes(4) + bytes(2))
                reply = read_n(control, 10)
                assert reply[1] == 0
                relay = (socket.inet_ntoa(reply[4:8]), struct.unpack(">H", reply[8:10])[0])
                client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                with contextlib.closing(client):
                    client.bind((LOOP4, 0))
                    client.settimeout(DEAD_MAN)
                    client.sendto(b"\x00\x00\x00\x01" + socket.inet_aton(LOOP4) + struct.pack(">H", echo.port) + b"ping", relay)
                    if forwarded:
                        data, _ = client.recvfrom(65535)
                        assert data.endswith(b"echo:ping")
                    else:
                        assert dropped.wait(DEAD_MAN), "the proxy never dropped the datagram"
        outcomes = [r["outcome"] for r in records if r["command"] == "UDP"]
        assert (px.FORWARDED in outcomes and px.DROPPED_CLASS not in outcomes) if forwarded else (outcomes == [px.DROPPED_CLASS])
    finally:
        echo.close()


class _WritesTheRequestAndTheAnswerItself(px.Proxy):
    def request_headers(self, method: str, target: str, headers: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
        return list(reversed(super().request_headers(method, target, headers)))

    def relay_response(self, conn: socket.socket, upstream: socket.socket) -> None:
        conn.sendall(b"HTTP/1.1 204 No Content\r\nContent-Length: 0\r\n\r\n")


@pytest.mark.parametrize("cls", [px.Proxy, _WritesTheRequestAndTheAnswerItself], ids=["default", "class"])
def test_a_request_of_the_absolute_form_is_written_and_answered_through_the_two_points(cls):
    heads: List[bytes] = []
    with listening() as site, running(cls, px.HTTP) as (proxy, _records):
        def answer() -> None:
            conn, _ = site.accept()
            with contextlib.closing(conn):
                head = b""
                while b"\r\n\r\n" not in head:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    head += chunk
                heads.append(head)
                try:
                    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
                except OSError:
                    pass      # the class answered the client itself and the proxy has closed its side: the site has nobody to answer

        site_thread = threading.Thread(target=answer, daemon=True, name="site-of-the-test")
        site_thread.start()
        client = socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)
        with contextlib.closing(client):
            client.sendall(("GET http://%s:%d/p HTTP/1.1\r\nHost: a.test\r\nConnection: keep-alive\r\nProxy-Connection: x\r\nX-One: 1\r\nX-Two: 2\r\n\r\n" % (LOOP4, site.getsockname()[1])).encode("ascii"))
            received = read_all(client)
        site_thread.join(DEAD_MAN)
    lines = heads[0].decode("latin-1").split("\r\n")[1:-2]
    if cls is px.Proxy:
        assert lines == ["Host: a.test", "X-One: 1", "X-Two: 2", "Connection: close"] and received.startswith(b"HTTP/1.1 200 OK\r\n") and received.endswith(b"ok")
    else:
        assert lines == ["X-Two: 2", "X-One: 1", "Host: a.test", "Connection: close"] and received.startswith(b"HTTP/1.1 204 No Content\r\n")


# ---------------------------------------------------------------------------------------------------------------------------------------------- the state of a class is put back at the birth of a run

def decisions(proxy: Any, sequence: List[Tuple[str, int, Optional[int]]]) -> List[px.ConnectDecision]:
    """What ``decide_connect`` answers, one after the other, to the CONNECTs ``(host, port, family)`` of ``sequence`` on ``proxy`` (``order`` counts from 1 as the proxy would)."""
    return [proxy.decide_connect(host, port, family, order) for order, (host, port, family) in enumerate(sequence, 1)]


def greeting(proxy: Any) -> bool:
    """The answer of ``socks5_negotiate`` to one greeting (no authentication) on a pair of connected sockets: True when the request would follow, False when the connection is over (a greeting that is held ends when the client closes, and the client of the test has already closed its side)."""
    server, client = socket.socketpair()
    with contextlib.closing(server), contextlib.closing(client):
        server.settimeout(DEAD_MAN)
        client.sendall(b"\x05\x01\x00")
        client.shutdown(socket.SHUT_WR)
        return proxy.socks5_negotiate(server)


def test_a_class_that_makes_the_first_connect_to_each_form_wait_makes_it_wait_again_after_reset_state():
    import _doh_servers as doh
    klass = "accepts-connect-after-about-five-seconds"
    page = px.lab.NAMES["dual"]
    sequence = [(doh.DOH_HOST, 443, None), (doh.DOH_HOST, 443, None), (doh.DOH_BOOTSTRAP, 443, ipaddress.ip_address(doh.DOH_BOOTSTRAP).version), (page, 443, None), (page, 443, None),
                ("another.test", 443, None), ("another.test", 443, None), (LOOP4, 443, 4)]
    with running(pc.proxy_class(klass), px.HTTP, klass=klass) as (proxy, _records):
        first = decisions(proxy, sequence)
        assert first != [px.SERVE_NOW] * len(sequence), "the first CONNECT of some forms waits"
        assert decisions(proxy, sequence) != first, "without the reset the proxy remembers the forms that waited"
        proxy.reset_state()
        assert decisions(proxy, sequence) == first


def test_a_class_that_holds_the_first_connect_to_each_port_and_one_greeting_does_so_again_after_reset_state():
    klass = "socks-reply-unanswered-within-three-seconds"
    page_port = 43315
    sequence = [("a.test", 443, None), ("a.test", 443, None), ("b.test", 443, None), (LOOP4, 443, 4), (LOOP4, 443, 4), ("a.test", 80, None), ("::1", 80, 6),
                ("c.test", page_port, None), (LOOP4, page_port, 4), ("::1", page_port, 6), ("c.test", page_port, None)]
    with running(pc.proxy_class(klass), px.SOCKS5, klass=klass) as (proxy, _records):
        held, greetings = decisions(proxy, sequence), [greeting(proxy) for _ in range(3)]
        first_of_each_port = [px.hold_until_closed() if index in (0, 5, 7) else px.SERVE_NOW for index in range(len(sequence))]
        assert held == first_of_each_port, "only the first CONNECT to each port is held, whatever its form (a name, an IPv4 literal, an IPv6 literal)"
        assert greetings == [True, False, True], "the second greeting is held and the others are the plain proxy's"
        assert (decisions(proxy, sequence), [greeting(proxy) for _ in range(3)]) != (held, greetings), "without the reset the proxy remembers what it held"
        proxy.reset_state()
        assert (decisions(proxy, sequence), [greeting(proxy) for _ in range(3)]) == (held, greetings)


@pytest.mark.parametrize("klass", ["exit-changes-every-connection-without-session", "exit-changes-inside-session"])
def test_a_class_whose_exit_changes_with_the_count_of_its_connections_starts_the_count_again_after_reset_state(klass):
    sequence = [("198.51.100.7", 443)] * 3 + [("198.51.100.8", 443)] + [("198.51.100.7", 443)] * 4

    with running(pc.proxy_class(klass), px.HTTP, klass=klass) as (proxy, _records):
        def exits() -> List[Optional[str]]:
            return [proxy.exit_source(4, address, port) for address, port in sequence]

        first = exits()
        assert len(set(first)) > 1, "the exit changes along the sequence"
        assert exits() != first, "without the reset the proxy goes on from its count"
        proxy.reset_state()
        assert exits() == first


# ---------------------------------------------------------------------------------------------------------------------------------------------- the class of the CONNECT left unanswered, on the wire

def _held_events() -> Tuple[Dict[str, threading.Event], Callable[[Dict[str, Any]], None]]:
    """An event for each held record the proxy writes, ``connect`` for a CONNECT and ``greeting`` for a greeting, and the callback that sets them: the test waits for the record, never for a time."""
    events = {"connect": threading.Event(), "greeting": threading.Event()}

    def on_record(record: Dict[str, Any]) -> None:
        if record.get("outcome") == px.HELD:
            events["greeting" if record.get("command") == "AUTH" else "connect"].set()

    return events, on_record


@pytest.mark.parametrize("atyp, host", [(3, "a.test"), (1, LOOP4), (4, "::1")], ids=["name", "ipv4-literal", "ipv6-literal"])
def test_a_client_that_tries_once_gets_no_answer_from_the_class_of_the_connect_left_unanswered_whatever_the_form(atyp, host):
    klass = "socks-reply-unanswered-within-three-seconds"
    events, on_record = _held_events()
    with listening() as site, running(pc.proxy_class(klass), px.SOCKS5, on_record, klass=klass) as (proxy, records):
        port = site.getsockname()[1]
        client, _ = socks5_connect(proxy, atyp, host, port, wait_for_reply=False)
        assert events["connect"].wait(DEAD_MAN), "blocked: the proxy never held the first CONNECT to the port"
    with contextlib.closing(client):
        try:
            data = client.recv(16)
        except socket.timeout:
            pytest.fail("blocked: the proxy was stopped and the connection of the client stayed open for %s s, neither answered nor closed" % DEAD_MAN)
        except OSError:
            data = b""
    assert data == b"", "the only attempt of the client is never answered"
    connects = [r for r in records if r["command"] == "CONNECT"]
    assert [(r["outcome"], r["port"]) for r in connects] == [(px.HELD, port)]


def test_a_client_that_tries_again_to_the_same_port_in_another_form_is_served_on_the_third_connection_because_the_second_greeting_is_held():
    """The first CONNECT to the port (the IPv4 literal) is held; the second connection of the client is the one whose greeting the class holds (``GREETING_HELD_ORDER``); the third connection asks the same port by a
    NAME, a destination the proxy has not seen, and is served: the memory of the class is the port, not the destination."""
    klass = "socks-reply-unanswered-within-three-seconds"
    events, on_record = _held_events()
    with listening() as site, running(pc.proxy_class(klass), px.SOCKS5, on_record, klass=klass) as (proxy, records):
        port = site.getsockname()[1]
        first, _ = socks5_connect(proxy, 1, LOOP4, port, wait_for_reply=False)
        with contextlib.closing(first):
            assert events["connect"].wait(DEAD_MAN), "blocked: the proxy never held the first CONNECT to the port"
            second = socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)
            with contextlib.closing(second):
                second.sendall(b"\x05\x01\x00")
                assert events["greeting"].wait(DEAD_MAN), "blocked: the proxy never held the greeting of the second connection"
            third, answer = socks5_connect(proxy, 3, "a.test", port)
            with contextlib.closing(third):
                assert answer[1] == 0, "the CONNECT to the same port by another form is served"
                peer, _ = site.accept()
                peer.close()
    rows = [(r["command"], r["outcome"], r.get("target"), r.get("port")) for r in records if r["outcome"] in (px.HELD, px.OK)]
    assert rows == [("CONNECT", px.HELD, LOOP4, port), ("AUTH", px.HELD, None, None), ("CONNECT", px.OK, "a.test", port)]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the gateway whose name has several addresses

V4_NAME, V6_NAME, DUAL_NAME, NO_NAME, FAILING_NAME = "v4.test", "v6.test", "dual.test", "nowhere.test", "fails.test"
NORMANDY_NAME = "normandy.cdn.mozilla.net"      # a name Firefox asks for by itself and the lab's zone does not have


def _gateway_resolver(name: str) -> List[Tuple[int, str]]:
    """The lab's DNS as the gateway asks it: one name with IPv4, one with IPv6 only, one with both, one the zone has not, and one whose lookup fails."""
    if name == FAILING_NAME:
        raise OSError("the DNS server did not answer")
    return {V4_NAME: [(4, LOOP4)], V6_NAME: [(6, "::1")], DUAL_NAME: [(4, LOOP4), (6, "::1")]}.get(name, [])


@contextlib.contextmanager
def gateway(on_record: Optional[Callable[[Dict[str, Any]], None]] = None) -> Iterator[Tuple[Any, List[Dict[str, Any]]]]:
    """The double of the class started as the road makes it (SOCKS5, exit ``v4``, no UDP, names only), on the IPv4 loopback, with the resolver above; stopped when the block ends, with no thread left."""
    records: List[Dict[str, Any]] = []

    def log(record: Dict[str, Any]) -> None:
        records.append(record)
        if on_record is not None:
            on_record(record)

    config = px.ProxyConfig(name="unit-gateway", kind=px.SOCKS5, host=LOOP4, port=0, policy=px.V4, udp=px.UDP_NONE, names_only=True)
    proxy = several.PROXY(config, _gateway_resolver, log)
    proxy.start()
    try:
        yield proxy, records
    finally:
        survivors = proxy.stop()
    assert survivors == [], "threads of the proxy outlived its close: %s" % survivors


def socks5_connect(proxy: Any, atyp: int, host: str, port: int, wait_for_reply: bool = True) -> Tuple[socket.socket, bytes]:
    """The greeting and a CONNECT to ``host`` (ATYP 1, 3 or 4) through ``proxy``: the client socket and the 10 bytes of the reply (empty when ``wait_for_reply`` is False)."""
    client = socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)
    client.sendall(b"\x05\x01\x00")
    assert read_n(client, 2) == b"\x05\x00"
    address = {1: lambda: socket.inet_pton(socket.AF_INET, host), 4: lambda: socket.inet_pton(socket.AF_INET6, host), 3: lambda: bytes((len(host),)) + host.encode()}[atyp]()
    client.sendall(bytes((5, 1, 0, atyp)) + address + struct.pack(">H", port))
    return client, read_n(client, 10) if wait_for_reply else b""


def test_the_gateway_with_several_addresses_holds_what_its_exit_lacks_and_serves_the_rest():
    """IPv6 (an address of the family, a name the zone has with no A record) is held; IPv4 (an address, a name with an A record, a name of both families) is served at once; a lookup that fails is served (the plain path answers its
    own error); a name the zone does not have (``normandy.cdn.mozilla.net``, the names Firefox asks for by itself) is answered at once as the plain proxy answers it: the class holds what its name says and not the first startup of the browser
    (the red on the old code: run 50635586900, ours 39-40 s against retail 4-6 s on ``launch.deadline``, the double holding ``normandy.cdn.mozilla.net`` while the first startup waits for it up to 30 s)."""
    with gateway() as (proxy, _records):
        for family, host in ((6, "::1"), (None, V6_NAME)):
            assert proxy.decide_connect(host, 443, family, 1) == px.hold_until_closed(), host
        for family, host in ((4, LOOP4), (None, V4_NAME), (None, DUAL_NAME), (None, FAILING_NAME), (None, NO_NAME), (None, NORMANDY_NAME)):
            assert proxy.decide_connect(host, 443, family, 1) is px.SERVE_NOW, host
    assert several.PROXY.__mro__[1] is px.Proxy and [name for name in vars(several.PROXY) if not name.startswith("__")] == ["decide_connect"], "it overrides decide_connect and nothing else"


def test_the_double_of_the_gateway_answers_a_name_of_mozilla_as_the_plain_proxy_does_and_holds_none_that_the_zone_lacks():
    with gateway() as (proxy, _records):
        assert proxy.decide_connect(NORMANDY_NAME, 443, None, 1) is px.SERVE_NOW and proxy.decide_connect(NORMANDY_NAME, 443, None, 1) == px.Proxy.decide_connect(proxy, NORMANDY_NAME, 443, None, 1)
        assert proxy.decide_connect(V6_NAME, 443, None, 1) == px.hold_until_closed(), "an IPv6-only name of the zone is still held"


def test_a_connect_of_the_gateway_to_an_ipv6_name_is_held_without_an_answer_while_an_ipv4_one_is_served_and_an_ipv6_literal_is_refused_by_the_names_only_rule():
    reached = threading.Event()
    with listening() as site, gateway(lambda record: reached.set() if record.get("outcome") == px.HELD else None) as (proxy, records):
        client, answer = socks5_connect(proxy, 3, V4_NAME, site.getsockname()[1])
        with contextlib.closing(client):
            assert answer[1] == 0, "the CONNECT to a name with an A record is served"
            peer, _ = site.accept()
            peer.close()
        literal, refused = socks5_connect(proxy, 4, "::1", 9)
        with contextlib.closing(literal):
            assert refused[1] == 2, "the road takes names only: the literal is refused (reply 2) before the class is asked"
        held, _ = socks5_connect(proxy, 3, V6_NAME, 9, wait_for_reply=False)
        assert reached.wait(DEAD_MAN), "the proxy never held the CONNECT to the IPv6 name"
    with contextlib.closing(held):
        try:
            data = held.recv(16)
        except OSError:
            data = b""
    assert data == b"", "a held CONNECT is never answered"
    connects = sorted((r["outcome"], r["target"]) for r in records if r["command"] == "CONNECT")
    assert connects == sorted([(px.OK, V4_NAME), (px.LITERAL_REFUSED, "::1"), (px.HELD, V6_NAME)])


def test_the_cell_of_the_gateway_with_several_addresses_goes_through_a_road_given_by_name_with_the_options_of_its_catalogue_entry():
    assert several.ADDRESSES == len(lab.GATEWAY_ADDRESSES) == 10 and pc.CLASSES[several.KLASS].module == "_proxy_class_several_addresses" and not pc.CLASSES[several.KLASS].pending
    found = several.cells()
    assert [c.id for c in found] == [several.CELL_ID] and found[0].workload == "dual-only"
    road = found[0].road
    assert (road.kind, road.policy, road.udp, road.names_only, road.by_name, road.klass, road.where) == ("socks5", "v4", "none", True, True, several.KLASS, m.WHERE_PX)
    assert road.name == "socks5-none-v4-names-only-by-name-" + several.KLASS and found[0].ref_outcome == m.Reference("clipx", "dual-only", road=road, first_startup=True)
    assert pc.proxy_class(several.KLASS) is several.PROXY


def test_the_launch_of_the_cell_of_the_gateway_with_several_addresses_is_read_against_a_retail_that_starts_as_ours_does_on_a_new_profile_with_the_first_startup():
    """The red on the old code: the retail reference of a cell of ``DEADLINE_CELLS`` started with no ``-first-startup`` while the launch of ours waits for the first Nimbus update (run 50635586900: ``launch.deadline`` ours 39-40 s, retail 4-6 s)."""
    import _dualstack_deadlines as dl
    cell = next(c for c in m.cells_catalogue() if c.id == several.CELL_ID)
    assert cell.id in dl.DEADLINE_CELLS and cell.ref_outcome.first_startup is True, "the reference of the outcome, the run whose launch is the meter of the deadline"
    assert not cell.ref_outcome.id.endswith(m.FIRST_STARTUP_ID), "the flag is what the rule gives a run through a road, which never has a twin that comes back from a model: the id of the run is as it was (the rule: tests/test_the_retail_reference_starts_with_first_startup_whenever_ours_starts_on_a_new_profile.py)"
    case = m.build_reference_case(cell.ref_outcome, by_name_ports(), "ca.pem")
    assert case["first_startup"] is True, "the case of retail carries the flag"
    other = next(c for c in m.cells_catalogue() if c.id == "by-name-socks5-context")
    assert other.ref_outcome.first_startup is True, "the same rule for every other cell of the list: ours starts on a new profile there too"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the class of the refused CONNECT to a service of Mozilla

REFUSES = "socks-reply-4-after-three-seconds-to-a-service-of-mozilla"
REFUSES_CELL = "socks5-refused-service-of-mozilla"


def _mozilla_names() -> Tuple[str, ...]:
    import _dualstack_mozilla as mozilla
    return mozilla.hosts()


def test_the_class_of_the_refused_service_is_registered_with_its_module_and_no_cell_and_is_named_in_the_matrix():
    entry = pc.CLASSES[REFUSES]
    assert entry.module == "_proxy_class_refuses_service" and not entry.pending and not entry.reason and entry.sometimes.strip()
    assert "retail 159.0.1" in entry.sometimes and "nsHttpChannel.cpp" in entry.sometimes and "failover_direct" in entry.sometimes, "the entry carries the measure on retail and the lines of Mozilla it stands on"
    assert "_proxy_class_refuses_service" in m.CELL_MODULES and "_proxy_class_refuses_service" in pc.modules()
    assert pc.load_module("_proxy_class_refuses_service").cells() == [] and entry.cellless.strip(), "the matrix has no cell of the class and the registry says why"
    assert pc.check_cells("_proxy_class_refuses_service", []) == [] and not [c for c in m.cells_catalogue() if c.id == REFUSES_CELL or (c.road is not None and c.road.klass == REFUSES)]
    assert pc.load_module("_proxy_class_refuses_service").the_cell_out_of_the_matrix().id == REFUSES_CELL, "the cell is built for the unit tests of the check only"


def test_the_classes_with_no_cell_are_exactly_the_declared_ones_and_a_class_in_either_set_without_the_other_is_red():
    """RED before: ``cellless_problems`` and ``CLASSES_WITHOUT_A_CELL`` did not exist, so a class could leave the matrix without a cell and nothing said so. The two directions are proved on copies of the registry."""
    assert pc.CLASSES_WITHOUT_A_CELL == {REFUSES} and pc.cellless_problems() == [], "the classes with no cell today: the refused service, and the class given by name still has its cells"
    assert [k for k, e in pc.CLASSES.items() if e.cellless] == [REFUSES] and by_name.KLASS not in pc.CLASSES_WITHOUT_A_CELL
    assert "after the 77" in pc.CLASSES[REFUSES].cellless and not re.search(r"[A-Za-z]:\\|/|\.py|\brepo", pc.CLASSES[REFUSES].cellless), "the reason is a public text with no path and no repository"
    more = dict(pc.CLASSES, **{pc.CLASSES["udp-carries-every-port"].id: dataclasses.replace(pc.CLASSES["udp-carries-every-port"], cellless="x")})
    found = pc.cellless_problems(classes=more)
    assert len(found) == 1 and "udp-carries-every-port" in found[0] and "new debt" in found[0], "a class that says it has no cell and is not declared"
    no_reason = dict(pc.CLASSES, **{REFUSES: dataclasses.replace(pc.CLASSES[REFUSES], cellless="")})
    found = pc.cellless_problems(classes=no_reason)
    assert len(found) == 1 and REFUSES in found[0] and "no cellless" in found[0], "a declared class whose entry says nothing"
    again = list(m.cells_catalogue()) + [pc.load_module("_proxy_class_refuses_service").the_cell_out_of_the_matrix()]
    found = pc.cellless_problems(cells=again)
    assert len(found) == 1 and REFUSES in found[0] and "has one again" in found[0], "a declared class that has a cell again"


def test_the_classes_of_the_declared_list_are_exactly_the_declared_ones_and_each_names_an_entry_of_the_list_that_names_its_cells():
    """RED before: ``declared_list_problems``, ``CLASSES_OF_THE_DECLARED_LIST`` and ``ClassEntry.declared_list`` did not exist, so a class that is no class seen on a real proxy could enter the registry among the ones of the catalogue. The two directions, and the entry of the list, on copies."""
    variant = "socks-reply-4-to-every-name-but-the-document"
    assert pc.CLASSES_OF_THE_DECLARED_LIST == {variant} and pc.declared_list_problems() == []
    assert [k for k, e in pc.CLASSES.items() if e.declared_list] == [variant] and pc.CLASSES[variant].declared_list == "engine-doh-tunnel" and not pc.CLASSES[variant].sometimes and not pc.CLASSES[variant].path
    more = dict(pc.CLASSES, **{"http-522-after-three-seconds-to-connect-by-name": dataclasses.replace(pc.CLASSES["http-522-after-three-seconds-to-connect-by-name"], declared_list="engine-doh-tunnel")})
    found = pc.declared_list_problems(classes=more)
    assert len(found) == 1 and "http-522-after-three-seconds-to-connect-by-name" in found[0] and "is not one of the classes declared" in found[0], "a class that names an entry of the list and is not declared"
    plain = dict(pc.CLASSES, **{variant: dataclasses.replace(pc.CLASSES[variant], declared_list="")})
    found = pc.declared_list_problems(classes=plain)
    assert len(found) == 1 and variant in found[0] and "names no entry" in found[0], "a declared class whose entry names nothing"
    elsewhere = dict(pc.CLASSES, **{variant: dataclasses.replace(pc.CLASSES[variant], declared_list="no-such-entry")})
    found = pc.declared_list_problems(classes=elsewhere)
    assert len(found) == 1 and "no-such-entry" in found[0] and "does not have" in found[0], "an entry the list does not have"
    import _proxy_requests_beyond_stock as listed
    without = [dict(e, cells=[c for c in e["cells"] if c != "socks5-reply4-every-name-but-the-document-names-only"]) if "cells" in e else e for e in listed.load_declared()]
    found = pc.declared_list_problems(entries=without)
    assert len(found) == 1 and "engine-doh-tunnel" in found[0] and "does not name the cells" in found[0], "an entry of the list that does not name the cell of the class"
    no_cell = [c for c in m.cells_catalogue() if c.road is None or c.road.klass != variant]
    found = pc.declared_list_problems(cells=no_cell)
    assert len(found) == 1 and variant in found[0] and "no cell in the matrix" in found[0], "a declared class with no cell"
    with pytest.raises(ValueError, match="stands for an entry of the declared list"):
        pc.ClassEntry("a-class", module="_proxy_class_a", declared_list="engine-doh-tunnel", path="seen[]")


def test_the_double_of_the_refused_service_refuses_every_connect_by_name_to_the_two_hosts_of_mozilla_at_443_with_reply_4_and_serves_the_rest():
    import _proxy_class_refuses_service as refuses
    names = _mozilla_names()
    assert len(names) == 2 and refuses.REPLY_CODE == 4 and refuses.REPLY_AFTER_MS == 3000 and refuses.PORT == 443
    sequence = ([(name, 443, None) for name in names] * 2 + [(names[0].upper() + ".", 443, None)]
                + [(names[0], 80, None), (names[1], 8443, None), ("dual.test", 443, None), (LOOP4, 443, 4), ("::1", 443, 6)])
    with running(pc.proxy_class(REFUSES), px.SOCKS5, klass=REFUSES) as (proxy, _records):
        found = decisions(proxy, sequence)
    refused = px.reply_after(4, 3000)
    assert found == [refused] * 5 + [px.SERVE_NOW] * 5, "every CONNECT by name to a host of Mozilla at 443 is refused, whatever its order, case or final dot; the same name at another port, any other name and a literal are served"


def test_the_double_of_the_refused_service_is_a_socks5_proxy_and_an_http_proxy_of_its_class_serves_every_connect():
    names = _mozilla_names()
    with running(pc.proxy_class(REFUSES), px.HTTP, klass=REFUSES) as (proxy, _records):
        assert decisions(proxy, [(name, 443, None) for name in names]) == [px.SERVE_NOW] * 2, "the class is measured over SOCKS5 only: an HTTP road is not refused"


def test_the_rule_of_the_refused_service_fired_when_the_double_answered_reply_4_to_a_host_of_mozilla_and_says_what_was_missing_otherwise():
    import _proxy_class_refuses_service as refuses
    name = _mozilla_names()[0]
    cell = types.SimpleNamespace(id=REFUSES_CELL)

    def record(outcome: str = px.SCRIPTED_REPLY, **fields: Any) -> Dict[str, Any]:
        return {"command": "CONNECT", "target_kind": "name", "target": name, "port": 443, "outcome": outcome, "code": 4, "delay_ms": 3000, **fields}

    for leg in pc.LEGS:
        assert refuses.rule_fired(cell, leg, [record()]) is None
    for records, why in (([], "no record"), ([record(px.OK, code=None, delay_ms=None)], "served"), ([record(px.CLIENT_GONE, code=None, delay_ms=None)], "the client left during the wait: nothing was answered"),
                         ([record(target="dual.test")], "another name"), ([record(port=80)], "another port"), ([record(code=5)], "another code")):
        text = refuses.rule_fired(cell, "ours", records)
        assert text and REFUSES_CELL in text and "ours" in text, why


def test_the_retail_run_of_the_refused_service_closes_after_the_double_answered_the_refusal_to_the_server_of_remote_settings():
    import _proxy_class_refuses_service as refuses
    import _nimbus_record as nimbus
    assert refuses.retail_waits_for() == {"command": "CONNECT", "target_kind": px.KIND_NAME, "target": nimbus.settings_host(), "outcome": px.SCRIPTED_REPLY}
    ref = m.retail_through("dual-only", pc.load_module("_proxy_class_refuses_service").the_cell_out_of_the_matrix().road)
    assert m.retail_waits_for(ref) == dict(refuses.retail_waits_for(), proxy=ref.road.name)


def _refusal(name: str, outcome: str = px.SCRIPTED_REPLY, proxy: str = "road") -> Dict[str, Any]:
    return {"proxy": proxy, "command": "CONNECT", "target_kind": "name", "target": name, "port": 443, "outcome": outcome, "code": 4 if outcome == px.SCRIPTED_REPLY else None}


def _asked(name: str, kind: str = "A", client: str = lab.PROXY_CLIENT) -> Dict[str, Any]:
    return {"name": name, "type": kind, "client": client, "family": 4}


def _run(proxy_log: List[Dict[str, Any]], trap: Optional[List[Dict[str, Any]]], dns: Optional[List[Dict[str, Any]]] = None, unread: Tuple[str, ...] = (), record: Optional[Dict[str, Any]] = None) -> m.RunData:
    return m.RunData(record=record or {}, proxy_log=proxy_log, trap_log=trap, dns_log=dns or [], unread=unread)


#: The client of the browser on Windows in the lab of the cell of the refused service: the home it is built for (``Perimeter.lab_home``), never ``clipx`` (Windows has no trap).
WINDOWS_CLIENT = "cli4"


def _cell_of_the_refused_service() -> m.Cell:
    return pc.load_module("_proxy_class_refuses_service").the_cell_out_of_the_matrix()


def _judged(ours: m.RunData, retail: m.RunData) -> m.CellResult:
    cell = _cell_of_the_refused_service()
    ours.proxy_log, retail.proxy_log = [dict(r, proxy=cell.road.name) for r in ours.proxy_log], [dict(r, proxy=cell.road.name) for r in retail.proxy_log]
    result = m.CellResult(cell.id, [])
    m.verify_outcome_checks(cell, ours, retail, None, result)
    return result


def test_the_cell_of_the_refused_service_reads_direct_after_refusal_and_no_cell_of_the_matrix_does():
    cell = _cell_of_the_refused_service()
    assert m.DIRECT_AFTER_REFUSAL_CHECK in cell.checks and m.DIRECT_AFTER_REFUSAL_CHECK in m.OUTCOME_CHECKS
    assert [c.id for c in m.cells_catalogue() if m.DIRECT_AFTER_REFUSAL_CHECK in c.checks] == [], "the cell that read it is out of the matrix: the check is read by the unit tests only"
    other = m.cell_by_id("socks5-reply4-late-by-name")
    names = _mozilla_names()
    ours, retail = _run([_refusal(names[0])], [], []), _run([_refusal(names[0])], [_asked(names[0])])
    result = m.CellResult(other.id, [])
    m.verify_outcome_checks(other, ours, retail, None, result)
    assert m.DIRECT_AFTER_REFUSAL_COLUMN not in result.readings_ours and m.DIRECT_AFTER_REFUSAL_COLUMN not in result.readings_retail
    assert not [d for d in result.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN] and not result.reference_problems


def test_a_browser_that_asks_the_resolver_of_its_machine_for_none_of_the_names_the_double_refused_where_retail_asks_is_a_difference():
    names = _mozilla_names()
    ours = _run([_refusal(names[0]), _refusal(names[1])], [_asked("api.example.test")])
    retail = _run([_refusal(names[0]), _refusal(names[1])], [_asked(names[0]), _asked(names[0], "AAAA")])
    result = _judged(ours, retail)
    assert result.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "0 of 2" and result.readings_retail[m.DIRECT_AFTER_REFUSAL_COLUMN] == "1 of 2", "the names asked once, whatever the types and how many times"
    assert [(d.column, d.signature, d.unmeasured) for d in result.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN] == [(m.DIRECT_AFTER_REFUSAL_COLUMN, "direct.after_refusal ours=0 retail=at least 1", False)]
    assert not result.reference_problems


def test_a_browser_that_asks_for_a_refused_name_as_retail_does_agrees_whatever_the_count():
    names = _mozilla_names()
    result = _judged(_run([_refusal(names[0])], [_asked(names[0].upper() + ".")]), _run([_refusal(names[0]), _refusal(names[1])], [_asked(names[0]), _asked(names[1])]))
    assert result.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "1 of 1" and result.readings_retail[m.DIRECT_AFTER_REFUSAL_COLUMN] == "2 of 2"
    assert not [d for d in result.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN] and not result.reference_problems


def test_a_retail_run_that_asked_none_of_the_refused_names_is_a_problem_of_the_reference_and_never_a_finding_about_ours():
    names = _mozilla_names()
    result = _judged(_run([_refusal(names[0])], []), _run([_refusal(names[0])], [_asked("api.example.test")]))
    assert [p for p in result.reference_problems if m.DIRECT_AFTER_REFUSAL_COLUMN in p] and not [d for d in result.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN]


@pytest.mark.parametrize("leg", ["ours", "retail"])
def test_a_leg_whose_refusal_was_never_answered_is_left_to_the_rule_of_the_class_and_reads_nothing_here(leg):
    names = _mozilla_names()
    runs = {"ours": _run([_refusal(names[0])], []), "retail": _run([_refusal(names[0])], [_asked(names[0])])}
    runs[leg] = _run([_refusal(names[0], px.CLIENT_GONE)], [_asked(names[0])])
    result = _judged(runs["ours"], runs["retail"])
    assert not [d for d in result.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN] and not [p for p in result.reference_problems if m.DIRECT_AFTER_REFUSAL_COLUMN in p], "a refusal that was not answered says nothing of what the browser does after it"


def test_the_questions_read_are_those_of_the_resolver_of_the_machine_of_the_browser():
    """On Linux the browser's resolver is the trap (``trap_log``, one client: ``clipx``); where the lab has no trap (Windows) it is the lab's DNS (``dns_log``). A name asked by another client, or a name nobody refused, does not count."""
    names = _mozilla_names()
    on_linux = _judged(_run([_refusal(names[0])], [_asked(names[0], client="cli46")], dns=[_asked(names[0])]), _run([_refusal(names[0])], [_asked(names[0])]))
    assert on_linux.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "0 of 1", "the question of another client, and the lab's DNS where there is a trap, are not the browser's resolver"
    on_windows = _judged(_run([_refusal(names[0])], None, dns=[]), _run([_refusal(names[0])], None, dns=[_asked(names[0], client=WINDOWS_CLIENT)]))
    assert on_windows.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "0 of 1" and on_windows.readings_retail[m.DIRECT_AFTER_REFUSAL_COLUMN] == "1 of 1"
    other_name = _judged(_run([_refusal(names[0])], [_asked(names[1])]), _run([_refusal(names[0])], [_asked(names[0])]))
    assert other_name.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "0 of 1", "a name the double did not refuse is not counted"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the proxy given by name on the roads where the name decides something else

LOOP4_B = "127.0.0.2"
BY_NAME_PORTS = m.Ports(40001, 443, 40002, 40003, {}, 40004, 40005)


def by_name_ports() -> Any:
    return dataclasses.replace(BY_NAME_PORTS, proxies={r.name: (lab.PROXY_LAN4, 41000 + n) for n, r in enumerate(m.all_roads())})


def test_the_class_given_by_name_has_four_cells_on_the_roads_of_a_relay_a_context_an_http_proxy_and_a_context_behind_the_gateway_with_several_addresses_each_given_by_name_and_judged_on_the_outcome_against_retail_through_the_same_double():
    assert pc.CLASSES[by_name.KLASS].module == "_proxy_class_proxy_by_name" and not pc.CLASSES[by_name.KLASS].pending and not pc.CLASSES[by_name.KLASS].path
    found = {c.id: c for c in by_name.address_cells()}
    assert list(found) == [by_name.CELL_UDP, by_name.CELL_CONTEXT, by_name.CELL_HTTP, by_name.CELL_GATEWAY_CONTEXT] == ["by-name-socks5-udp", "by-name-socks5-context", "by-name-http", "gateway-several-addresses-context"]
    shape = {cell_id: (c.road.kind, c.road.policy, c.road.udp, c.road.names_only, c.road.by_name, c.road.first_dead, c.road.klass, c.road.where, c.workload) for cell_id, c in found.items()}
    assert shape == {"by-name-socks5-udp": ("socks5", "v4", "both", False, True, False, by_name.KLASS, m.WHERE_PX, "dual-only"),
                     "by-name-socks5-context": ("http", "v4", "none", False, True, False, by_name.KLASS, m.WHERE_PX, "dual-only"),
                     "by-name-http": ("http", "v4", "none", False, True, False, by_name.KLASS, m.WHERE_PX, "dual-only"),
                     "gateway-several-addresses-context": ("http", "v4", "none", False, True, False, by_name.KLASS, m.WHERE_PX, "dual-only")}
    for c in found.values():
        assert c.ref_outcome == m.Reference("clipx", "dual-only", road=c.road) and c.checks == ("exit-asked", m.NAME_ADDRESS_CHECK, m.CONNECT_FORM_CHECK) == by_name.CHECKS and c.unreachable == (), "every cell reads the addresses of the name and the form of the page beside the outcome"
    assert len({c.road.name for c in found.values()}) == 2 and found["by-name-http"].road.name == "http-v4-by-name-proxy-given-by-name", "the cell of the context is launched through the HTTP road of the cell of HTTP: the same double"
    assert found["by-name-socks5-context"].road == found["by-name-http"].road and by_name.context_road().name not in {c.road.name for c in found.values()}
    assert found["by-name-socks5-udp"].exit_stun_ports == (services.STUN_FIXED_PORTS[0],) and found["by-name-socks5-udp"].ref_udp is None, "the relay is coherent with the exit: the UDP is measured at the lab's STUN on both systems and no other reference reads it"
    second = by_name.context_road()
    assert (second.kind, second.policy, second.udp, second.names_only, second.by_name, second.klass, second.where) == ("socks5", "v4", "none", False, True, by_name.KLASS, m.WHERE_PX)
    assert found["by-name-socks5-context"].contexts == (m.Context(m.SECOND_CONTEXT, second, ("dual",)),) and second != found["by-name-socks5-context"].road, "the second context goes through ANOTHER proxy than the launch: the core asks the exit of a context only for an endpoint the browser does not hold"
    assert found["by-name-socks5-context"].ref_context_outcome == m.retail_through("dual-only", second) == m.Reference("clipx", "dual-only", road=second) and found["by-name-socks5-context"].ref_context_outcome in found["by-name-socks5-context"].references
    assert all(c.ref_context_outcome is None for c in (found["by-name-socks5-udp"], found["by-name-http"]))
    assert found["by-name-socks5-udp"].contexts == () and found["by-name-http"].contexts == () and found["by-name-http"].exit_stun_ports == ()
    in_the_field = found[by_name.CELL_GATEWAY_CONTEXT]
    assert in_the_field.road == found["by-name-http"].road and in_the_field.contexts == (m.Context(m.SECOND_CONTEXT, several.road(), ("dual",)),) and in_the_field.ref_context_outcome == m.retail_through("dual-only", several.road()), "the second context is on the gateway of the other class"
    assert pc.proxy_class(by_name.KLASS) is by_name.PROXY and pc.check_cells("_proxy_class_proxy_by_name", list(found.values())) == list(found.values())
    assert [c.id for c in m.cells_catalogue() if c.road is not None and c.road.klass == by_name.KLASS] == list(found) + [by_name.CELL_FLAT], "the four cells of the addresses and, last, the cell of the questions for the name"


def test_the_cells_given_by_name_give_ours_and_retail_the_name_of_the_gateway_and_never_an_address_and_their_proxies_listen_at_every_address_of_the_name():
    ports = by_name_ports()
    configs = {c["name"]: c for c in m.proxy_configs(m.WHERE_PX, lab.PROXY_LAN4, ("c", "k"), 40001)}
    for c in by_name.cells():
        ours, retail = m.build_case(c, ports, "ca.pem", "geoip.mmdb")["road"], m.build_reference_case(c.ref_outcome, ports, "lab-trust.pem")["road"]
        assert ours["host"] == retail["host"] == services.GATEWAY_HOST and ours["port"] == retail["port"] == ports.proxies[c.road.name][1] and ours["kind"] == retail["kind"] == c.road.kind, c.id
        assert cells.ours_proxy(ours)["server"] == "%s://%s:%d" % (c.road.kind, services.GATEWAY_HOST, ours["port"]), "the proxy of ours (and of its context) is given by name"
        parsed = px.ProxyConfig.from_dict(configs[c.road.name])
        assert (parsed.host,) + parsed.also_listen == lab.GATEWAY_ADDRESSES and parsed.klass == by_name.KLASS and not parsed.names_only and parsed.policy == px.V4, c.id
    http_prefs = cells.retail_road_prefs(m.build_reference_case(m.cell_by_id("by-name-http").ref_outcome, ports, "lab-trust.pem")["road"])
    assert http_prefs["network.proxy.http"] == http_prefs["network.proxy.ssl"] == services.GATEWAY_HOST, "retail is given the HTTP proxy by the name, as a user writes it in the settings"
    context = m.build_case(m.cell_by_id("by-name-socks5-context"), ports, "ca.pem", "geoip.mmdb")["contexts"]
    second = m.cell_by_id("by-name-socks5-context").contexts[0].road
    assert context == [{"name": m.SECOND_CONTEXT, "road": {"kind": "socks5", "host": services.GATEWAY_HOST, "port": ports.proxies[second.name][1]}, "destinations": ["dual"]}], "the proxy of the context is given by name, and it is not the proxy of the launch"
    retail_context = m.build_reference_case(m.cell_by_id("by-name-socks5-context").ref_context_outcome, ports, "lab-trust.pem")["road"]
    assert retail_context["host"] == services.GATEWAY_HOST and retail_context["port"] == ports.proxies[second.name][1] and retail_context["kind"] == "socks5", "retail is given the proxy of the context by name too"
    assert sorted(name for name, item in configs.items() if "also_listen" in item) == sorted(r.name for r in m.all_roads() if r.by_name) and len([r for r in m.all_roads() if r.by_name]) == 4


def test_a_road_whose_first_address_is_dead_is_given_no_listener_at_that_address_and_one_at_each_of_the_others_and_no_cell_has_that_road(monkeypatch):
    """No cell of the matrix has the road whose first address of the name has no listener (``Road.first_dead``: the cell left until after the 77), so nothing else proves the rule that makes it: the proxy of such a road listens at the nine
    other addresses of the name and never at the first, whose connection the namespace then refuses at once. Red where the rule is lost (a road with ``first_dead`` that listened at the first address too would make a cell that proves nothing)."""
    dead = m.road(px.SOCKS5, px.V4, px.UDP_NONE, by_name=True, first_dead=True, klass=by_name.KLASS)
    alive = m.road(px.SOCKS5, px.V4, px.UDP_NONE, by_name=True, klass=by_name.KLASS)
    assert "first-dead" in dead.name and dead.name != alive.name
    assert [r for r in m.all_roads() if r.first_dead] == [], "no cell has the road any more: the cell that had it left the matrix"
    monkeypatch.setattr(m, "all_roads", lambda: [dead, alive])
    configs = {c["name"]: c for c in m.proxy_configs(m.WHERE_PX, lab.PROXY_LAN4, ("c", "k"), 40001)}
    first = px.ProxyConfig.from_dict(configs[dead.name])
    assert lab.GATEWAY_ADDRESSES[0] not in (first.host,) + first.also_listen, "nothing listens at the first address of the name"
    assert (first.host,) + first.also_listen == lab.GATEWAY_ADDRESSES[1:] and len(lab.GATEWAY_ADDRESSES) == 10, "the proxy listens at each of the nine others"
    other = px.ProxyConfig.from_dict(configs[alive.name])
    assert (other.host,) + other.also_listen == lab.GATEWAY_ADDRESSES, "a road given by name that is not first_dead listens at all ten"


def test_the_double_of_the_class_given_by_name_is_the_plain_proxy_and_its_relay_answers_with_the_address_of_the_name_the_client_dialled():
    """The one point the class asks of the lab beyond the plain proxy: with a name that has several addresses the UDP ASSOCIATE is answered with the address the client connected to (BND.ADDR is the local address of the control connection), not with the first
    of the name, so the comparison of the core finds the address it dialled. A CONNECT to a name is served as by every plain proxy."""
    assert by_name.PROXY.__mro__[1] is px.Proxy and [name for name in vars(by_name.PROXY) if not name.startswith("__")] == [], "it overrides no point"
    records: List[Dict[str, Any]] = []
    config = px.ProxyConfig(name="unit-by-name", kind=px.SOCKS5, host=LOOP4, port=0, policy=px.V4, udp=px.UDP_BOTH, klass=by_name.KLASS, also_listen=(LOOP4_B,))
    proxy = by_name.PROXY(config, _gateway_resolver, records.append)
    proxy.start()
    try:
        for dialled in (LOOP4, LOOP4_B):
            with contextlib.closing(socket.create_connection((dialled, proxy.port), timeout=DEAD_MAN)) as client:
                client.sendall(b"\x05\x01\x00")
                assert read_n(client, 2) == b"\x05\x00"
                client.sendall(bytes((5, 3, 0, 1)) + socket.inet_aton("0.0.0.0") + struct.pack(">H", 0))
                reply = read_n(client, 10)
                assert reply[1] == 0 and reply[3] == 1 and socket.inet_ntoa(reply[4:8]) == dialled, "the relay answers with the address the client dialled: %s" % dialled
        with listening() as site:
            client, answer = socks5_connect(proxy, 3, DUAL_NAME, site.getsockname()[1])
            with contextlib.closing(client):
                assert answer[1] == 0
                peer, _ = site.accept()
                peer.close()
    finally:
        survivors = proxy.stop()
    assert survivors == []
    assert by_name.rule_fired(by_name.cells()[2], "ours", records) is None, "the records the double wrote for the CONNECT to the name of the page are what the rule reads"
    assert [r["outcome"] for r in records if r["command"] == "UDP_ASSOCIATE" and r["outcome"] != px.CLOSED] == [px.OK, px.OK] and [r["outcome"] for r in records if r["command"] == "CONNECT"] == [px.OK]


def _connect(outcome: str = "ok", target: str = lab.NAMES["dual"], kind: str = "name") -> Dict[str, Any]:
    return {"proxy": "p", "command": "CONNECT", "target_kind": kind, "target": target, "outcome": outcome}


UDP_ASSOCIATED = {"proxy": "p", "command": "UDP_ASSOCIATE", "target_kind": "lit4", "outcome": "ok"}
UDP_CARRIED = {"proxy": "p", "command": "UDP", "direction": "out", "outcome": "forwarded"}


def test_the_rule_of_the_class_given_by_name_fired_when_the_double_served_the_page_and_for_the_relay_when_it_accepted_the_association_and_carried_a_datagram():
    by_id = {c.id: c for c in by_name.cells()}
    for cell_id in (by_name.CELL_CONTEXT, by_name.CELL_HTTP):
        for leg in ("ours", "retail"):
            assert by_name.rule_fired(by_id[cell_id], leg, [_connect()]) is None
            for records in ([], [_connect("connect_failed")], [_connect(target="echo.test")], [_connect("connect_failed", target=lab.SITE4, kind="lit4")], [_connect(target=lab.SITE6, kind="lit6", outcome="no_address")], [UDP_ASSOCIATED, UDP_CARRIED]):
                assert "no CONNECT served" in by_name.rule_fired(by_id[cell_id], leg, records) and leg in by_name.rule_fired(by_id[cell_id], leg, records), (cell_id, records)
            by_address = [_connect(target=lab.SITE4, kind="lit4")]
            if leg == "ours":
                assert by_name.rule_fired(by_id[cell_id], leg, by_address) is None, "the road given by name was used for the page, which ours sent as the address of its site: the form is the column connect.form"
                assert by_name.rule_fired(by_id[cell_id], leg, [_connect(target=lab.SITE6, kind="lit6")]) is None
            else:
                assert "no CONNECT served" in by_name.rule_fired(by_id[cell_id], leg, by_address), "retail sends the page by its name: its leg keeps the strict rule"
            assert "or to an address of its site" in (by_name.rule_fired(by_id[cell_id], "ours", []) or "") and "or to an address" not in (by_name.rule_fired(by_id[cell_id], "retail", []) or "")
    relay = by_id[by_name.CELL_UDP]
    assert by_name.rule_fired(relay, "ours", [_connect(), UDP_ASSOCIATED, UDP_CARRIED]) is None
    assert "no UDP ASSOCIATE accepted" in by_name.rule_fired(relay, "ours", [_connect(), UDP_CARRIED]) and "no datagram carried" in by_name.rule_fired(relay, "ours", [_connect(), UDP_ASSOCIATED])
    assert "no datagram carried" in by_name.rule_fired(relay, "ours", [_connect(), UDP_ASSOCIATED, dict(UDP_CARRIED, outcome="dropped_class")])
    assert by_name.LEGS_WITHOUT_THE_REQUEST == {by_name.CELL_UDP: {"retail": by_name._RETAIL_SENDS_NO_DATAGRAM}}, "only the retail leg of the relay is without the request"
    assert by_name.rule_fired(relay, "retail", [_connect()]) is not None, "retail sends no datagram: its leg of the relay is the declared absence the matrix reads as a false declaration if the rule fired there"
    with pytest.raises(ValueError, match="a leg is ours or retail"):
        by_name.rule_fired(relay, "both", [])
    with pytest.raises(ValueError, match="rule_fired is the rule of the cells"):
        by_name.rule_fired(several.cells()[0], "ours", [])


def test_the_client_of_the_browser_on_each_system_is_the_one_whose_questions_are_read():
    cell = _cell_of_the_refused_service()
    assert m.machine_client(cell, "linux") == lab.PROXY_CLIENT and m.machine_client(cell, "windows") == WINDOWS_CLIENT == m.perimeter(cell, "windows").lab_home


def test_the_questions_of_the_client_of_a_run_are_those_whose_source_is_its_address_and_no_others():
    own, other_run, other_process = _asked("a.test", client=WINDOWS_CLIENT), _asked("b.test", client="cli46"), _asked("c.test", client="unknown")
    assert m.records_of_the_client([other_run, own, other_process, own], WINDOWS_CLIENT) == [own, own]
    assert m.records_of_the_client([other_run, other_process], WINDOWS_CLIENT) == [] and m.records_of_the_client([], WINDOWS_CLIENT) == []
    assert m.records_of_the_client([own, {"name": "d.test"}], WINDOWS_CLIENT) == [own], "a record with no client is no client's"
    assert lab.client_of_source(lab.client(WINDOWS_CLIENT).seen[0]) == WINDOWS_CLIENT, "the label of a record is the client of the source address of the question"


def test_on_windows_a_question_of_another_client_of_the_lab_dns_is_not_the_browsers():
    """RED before the filter: the DNS of the lab is the one resolver of the machine and is shared by every run, so a question of another run or process was counted as the browser's."""
    names = _mozilla_names()
    mixed = [_asked(names[0], client="cli46"), _asked(names[0], client="unknown")]
    result = _judged(_run([_refusal(names[0])], None, dns=mixed), _run([_refusal(names[0])], None, dns=mixed + [_asked(names[0], client=WINDOWS_CLIENT)]))
    assert result.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "0 of 1" and result.readings_retail[m.DIRECT_AFTER_REFUSAL_COLUMN] == "1 of 1"
    assert [d.signature for d in result.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN] == ["direct.after_refusal ours=0 retail=at least 1"]


@pytest.mark.parametrize("platform, unread", [("linux", ("trap",)), ("windows", ("dns",))])
def test_a_log_of_the_resolver_that_could_not_be_read_is_unmeasured_and_never_zero_questions(platform, unread):
    """RED before: a missing log was an empty list, ``0 of 1``, and ours read as a browser that did not go direct."""
    names = _mozilla_names()
    asked_where = {"linux": dict(trap=[_asked(names[0])]), "windows": dict(trap=None, dns=[_asked(names[0], client=WINDOWS_CLIENT)])}[platform]
    unread_run = _run([_refusal(names[0])], None, unread=unread)
    good_run = _run([_refusal(names[0])], **asked_where)
    ours_missing = _judged(unread_run, good_run)
    found = [d for d in ours_missing.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN]
    assert ours_missing.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == m.UNMEASURED and len(found) == 1 and found[0].unmeasured and "ours=unmeasured" in found[0].signature
    retail_missing = _judged(_run([_refusal(names[0])], **asked_where), _run([_refusal(names[0])], None, unread=unread))
    assert retail_missing.readings_retail[m.DIRECT_AFTER_REFUSAL_COLUMN] == m.UNMEASURED and [p for p in retail_missing.reference_problems if m.DIRECT_AFTER_REFUSAL_COLUMN in p and "no reading" in p]
    assert not [d for d in retail_missing.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN]


def test_a_wait_ended_by_its_guard_is_a_blocked_of_its_own_and_never_a_leg_that_did_not_ask():
    names = _mozilla_names()
    blocked = {"refusal_wait": {"ended_by": cells.ENDED_BLOCKED, "why": "the resolver of the machine was asked no question within the guard"}}
    result = _judged(_run([_refusal(names[0])], [], record=blocked), _run([_refusal(names[0])], [_asked(names[0])]))
    found = [d for d in result.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN]
    assert len(found) == 1 and found[0].unmeasured and "blocked:" in found[0].signature and "ours=0" not in found[0].signature
    assert cells.is_blocked(result.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN])
    result = _judged(_run([_refusal(names[0])], [_asked(names[0])]), _run([_refusal(names[0])], [], record=blocked))
    assert [p for p in result.reference_problems if "blocked:" in p] and not [d for d in result.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the wait after the refusal

def _write_record(path: Path, /, **fields: Any) -> None:
    import json
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(fields) + "\n")


class _QuitSession:
    """The ``RetailSession`` of the double, as ``close_retail`` uses it (``RetailTab.session``): ``quit`` ends the browser and answers its exit code."""

    def quit(self, seconds: float) -> int:
        return 0


class _Looks(cells.Tab):
    """A tab whose looks are the steps of the wait: ``at_look`` says what happens in the logs at each one; ``goto`` says that a page was loaded. It has a ``session`` as the real ``cells.RetailTab`` has, for ``run_side`` closes the retail browser."""

    def __init__(self, events: List[str], at_look: Dict[int, Callable[[], None]], load_problem: Optional[str] = None) -> None:
        self.events, self.at_look, self.looks, self.load_problem = events, at_look, 0, load_problem
        self.session = _QuitSession()

    def pause(self) -> None:
        self.looks += 1
        self.events.append("look")
        if self.looks in self.at_look:
            self.at_look[self.looks]()

    def goto(self, url: str) -> Optional[str]:
        self.events.append("goto " + url)
        return self.load_problem


def _watch_for_the_mark_is_over() -> None:
    """Until the thread that watches the logs for the mark has answered: what a test writes to the logs after this is after the window."""
    for thread in threading.enumerate():
        if thread.name == "mark-watch":
            thread.join(DEAD_MAN)


class _Loads(_Looks):
    """A tab whose load of the page of the mark does ``at_load``: what the lab's logs get while the browser loads it."""

    def __init__(self, events: List[str], at_look: Dict[int, Callable[[], None]], at_load: Callable[[], None], load_problem: Optional[str] = None) -> None:
        super().__init__(events, at_look, load_problem)
        self.at_load = at_load

    def goto(self, url: str) -> Optional[str]:
        problem = super().goto(url)
        self.at_load()
        return problem


def _wait_case(tmp_path: Path, side: str) -> Dict[str, Any]:
    """The wait of the case as the matrix builds it for the refused service, parsed as the executor reads it."""
    cell = _cell_of_the_refused_service()
    proxy_log, resolver_log, site_log = tmp_path / "proxies.jsonl", tmp_path / "resolver.jsonl", tmp_path / "sites.jsonl"
    resolver = m.MachineResolver(str(resolver_log), WINDOWS_CLIENT)
    if side == "retail":
        case = m.build_reference_case(cell.ref_outcome, PORTS, "ca.pem", site_log=str(site_log), proxy_logs=[str(proxy_log)], resolver=resolver)
    else:
        case = m.build_case(cell, PORTS, "ca.pem", "g.mmdb", site_log=str(site_log), proxy_logs=[str(proxy_log)], resolver=resolver)
    return cells.parse_case(case, side)["wait_for_refusal"]


def _before(wait: Dict[str, Any]) -> Tuple[int, int, int]:
    return tuple(cells.records_waited_for(wait[key]) for key in ("refused", "mark", "questions"))      # type: ignore[return-value]


def _refused_record(log: Path, cell: Any, **fields: Any) -> None:
    import _nimbus_record as nimbus
    _write_record(log, proxy=cell.road.name, command="CONNECT", target_kind=px.KIND_NAME, target=nimbus.settings_host(), outcome=px.SCRIPTED_REPLY, **fields)


def _mark_arrives(wait: Dict[str, Any], **other: Any) -> None:
    """The lab's server records a request: the one of the mark, or (with ``other``) the one of another visit."""
    _write_record(Path(wait["mark"]["logs"][0]), **dict(wait["mark"]["match"], host="dual.test", **other))


PORTS = m.Ports(40001, 443, 40002, 40003, {r.name: (lab.PROXY_LAN4, 41000 + n) for n, r in enumerate([*m.all_roads(), pc.load_module("_proxy_class_refuses_service").the_cell_out_of_the_matrix().road])}, 40004, 40005)      # the road of the cell out of the matrix too: its unit tests build the case


def test_the_two_sides_are_given_the_same_window_and_it_ends_on_a_request_the_lab_builds(tmp_path):
    """RED before: retail was given ``asked`` (the question to the resolver) and ours ``load`` (the end of a load), two events that close the run at two moments the lab does not build."""
    retail, ours = _wait_case(tmp_path, "retail"), _wait_case(tmp_path, "ours")
    assert retail == ours and sorted(ours) == ["mark", "questions", "refused"]
    mark = ours["mark"]
    assert mark["load"].startswith("https://") and "dual.test" in mark["load"] and mark["load"].endswith("?v=%d" % m.REFUSAL_MARK_VISIT)
    assert m.REFUSAL_MARK_VISIT not in (cells.WEBRTC_VISIT, m.FENCE_VISIT, m.REAL_VISIT) and m.REFUSAL_MARK_VISIT > 90, "a number that no visit of a workload and no other read of the cells uses"
    assert mark["logs"] == [str(tmp_path / "sites.jsonl")] and mark["match"]["query"] == "?v=%d" % m.REFUSAL_MARK_VISIT and mark["match"]["event"] == "request" and mark["match"]["path"] == services.FAMILY_PATH
    assert ours["questions"] == {"logs": [str(tmp_path / "resolver.jsonl")], "match": {"client": WINDOWS_CLIENT}}


@pytest.mark.parametrize("side", ["retail", "ours"])
def test_the_window_of_each_side_ends_when_the_lab_sees_the_request_of_the_mark_and_counts_the_questions_asked_until_then(side, tmp_path):
    """RED before: the retail side ended on the question to the resolver and ours on the end of its load, and neither counted what had been asked when the window ended."""
    import _nimbus_record as nimbus
    cell, wait = _cell_of_the_refused_service(), _wait_case(tmp_path, side)
    proxy_log, resolver_log = Path(wait["refused"]["logs"][0]), Path(wait["questions"]["logs"][0])
    _mark_arrives(wait)      # the mark of a run before this one: it does not count
    _write_record(resolver_log, name="before.test", client=WINDOWS_CLIENT)      # a question of a run before: it does not count
    before = _before(wait)

    def while_it_loads() -> None:
        _write_record(resolver_log, name="early.test", client=WINDOWS_CLIENT)      # before the mark: in the window
        _write_record(resolver_log, name="other.test", client="cli46")      # another client: not the browser's
        _mark_arrives(wait, query="?v=1")      # the request of a visit: not the mark
        _mark_arrives(wait)
        _watch_for_the_mark_is_over()
        _write_record(resolver_log, name=nimbus.settings_host(), client=WINDOWS_CLIENT)      # after the mark: out of the window

    events: List[str] = []
    tab = _Loads(events, {1: lambda: _refused_record(proxy_log, cell)}, while_it_loads)
    assert cells.wait_for_refusal(tab, wait, before) == {"ended_by": cells.ENDED_BY_MARK, "why": None, "questions": 1}
    assert events == ["look", "goto " + wait["mark"]["load"]], "the refusal was answered, and then the page of the mark was loaded"


@pytest.mark.parametrize("problem", [None, "net::ERR_CONNECTION_REFUSED", "Timeout 60000ms exceeded."])
def test_the_end_of_the_load_of_the_browser_is_not_the_event_the_window_ends_on_and_its_error_is_not_either(problem, tmp_path):
    """RED before: ours ended on the end of the load (``ENDED_BY_LOAD``) and a navigation that timed out was ``blocked``: what the browser says of its load decided the window."""
    cell, wait = _cell_of_the_refused_service(), _wait_case(tmp_path, "ours")
    _refused_record(Path(wait["refused"]["logs"][0]), cell)
    tab = _Loads([], {}, lambda: _mark_arrives(wait), load_problem=problem)
    assert cells.wait_for_refusal(tab, wait, (0, 0, 0)) == {"ended_by": cells.ENDED_BY_MARK, "why": None, "questions": 0}, "the mark arrived: whatever the load of the browser said, the window ended on it"


@pytest.mark.parametrize("side", ["retail", "ours"])
def test_a_mark_that_reached_no_server_is_a_blocked_with_its_name_whatever_the_browser_did(side, tmp_path):
    """RED before: ours read the end of a load as the end of the window (a load that ended, with the mark never at the lab's server, was ``ENDED_BY_LOAD``), and retail read the question to the resolver."""
    import _nimbus_record as nimbus
    cell, wait = _cell_of_the_refused_service(), _wait_case(tmp_path, side)
    _refused_record(Path(wait["refused"]["logs"][0]), cell)
    now = [0.0]

    def look() -> None:
        now[0] += cells.SETTLE_DEADLINE_S / 3

    tab = _Loads([], {}, lambda: _write_record(Path(wait["questions"]["logs"][0]), name=nimbus.settings_host(), client=WINDOWS_CLIENT))      # the browser went direct and its load ended; the mark never came
    answer = cells.wait_for_refusal(tab, wait, (0, 0, 0), lambda: now[0], look)
    assert answer["ended_by"] == cells.ENDED_BLOCKED and wait["mark"]["load"] in answer["why"] and "reached no server of the lab" in answer["why"] and "no error" in answer["why"], answer
    tab = _Loads([], {}, lambda: None, load_problem="Timeout 60000ms exceeded.")
    assert "Timeout 60000ms exceeded" in cells.wait_for_refusal(tab, wait, (0, 0, 0), lambda: now[0], look)["why"], "the error of the load is in the words of the guard"


def test_a_wait_whose_refusal_was_never_answered_says_blocked_and_loads_nothing(tmp_path):
    now = [0.0]

    def clock() -> float:
        return now[0]

    class Slow(_Looks):
        def pause(self) -> None:
            now[0] += cells.SETTLE_DEADLINE_S / 3
            super().pause()

    for side in ("retail", "ours"):
        events: List[str] = []
        nothing = cells.wait_for_refusal(Slow(events, {}), _wait_case(tmp_path, side), (0, 0, 0), clock)
        assert nothing["ended_by"] == cells.ENDED_BLOCKED and "no refusal" in nothing["why"], "no refusal was answered"
        assert not [e for e in events if e.startswith("goto")], "the page of the mark is loaded only once the refusal was answered"
        now[0] = 0.0


@pytest.mark.parametrize("side", ["retail", "ours"])
def test_the_run_of_a_side_writes_how_its_wait_ended_and_what_it_counted_in_its_record(side, monkeypatch, tmp_path):
    cell, wait = _cell_of_the_refused_service(), _wait_case(tmp_path, side)
    resolver_log = Path(wait["questions"]["logs"][0])
    events: List[str] = []

    def open_side(stack: Any, given: Dict[str, Any]) -> cells.Opened:
        stack.callback(events.append, "closed")
        return cells.Opened(_Loads(events, {1: lambda: _refused_record(Path(wait["refused"]["logs"][0]), cell)}, lambda: (_write_record(resolver_log, name="a.test", client=WINDOWS_CLIENT), _mark_arrives(wait))))

    monkeypatch.setitem(cells.OPENERS, side, open_side)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, given, record: events.append("read"))
    record = cells.new_record(side, "unit")
    cells.run_side(side, cells.parse_case({"name": "unit", "destinations": [], "wait_for_refusal": wait}, side), record)
    assert record["refusal_wait"] == {"ended_by": cells.ENDED_BY_MARK, "why": None, "questions": 1} and events[-2:] == ["goto " + wait["mark"]["load"], "closed"] and "read" in events


def test_the_run_of_a_side_whose_refusal_is_never_answered_writes_its_guard_and_closes(monkeypatch, tmp_path):
    wait = _wait_case(tmp_path, "retail")
    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 0.0)
    events: List[str] = []

    def open_retail(stack: Any, given: Dict[str, Any]) -> cells.Opened:
        stack.callback(events.append, "closed")
        return cells.Opened(_Looks(events, {}))

    monkeypatch.setitem(cells.OPENERS, "retail", open_retail)
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, given, record: events.append("read"))
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", cells.parse_case({"name": "unit", "destinations": [], "wait_for_refusal": wait}, "retail"), record)
    assert record["refusal_wait"]["ended_by"] == cells.ENDED_BLOCKED and "no refusal" in record["refusal_wait"]["why"] and events[-2:] == ["read", "closed"], "the run waited, read its guard and closed"


def test_the_case_parser_gives_the_same_wait_after_a_refusal_to_each_side_and_refuses_the_other_forms():
    refused = {"logs": ["p.jsonl"], "match": {"command": "CONNECT"}}
    mark = {"load": "https://dual.test/?v=97", "logs": ["s.jsonl"], "match": {"query": "?v=97"}}
    questions = {"logs": ["r.jsonl"], "match": {"client": "cli4"}}
    good = {"refused": refused, "mark": mark, "questions": questions}
    base = {"name": "unit", "destinations": []}
    for side in ("retail", "ours"):
        assert cells.parse_case(dict(base, wait_for_refusal=good), side)["wait_for_refusal"] == good
    for bad in ({"refused": refused, "mark": mark}, {"refused": refused, "questions": questions}, {"mark": mark, "questions": questions}, dict(good, asked={"logs": ["r"], "match": {"name": "a.test"}}), dict(good, load="https://dual.test/"),
                dict(good, seconds=3), dict(good, mark=dict(mark, load="")), dict(good, mark={key: mark[key] for key in ("logs", "match")}), dict(good, mark=dict(mark, logs=[])), dict(good, mark=dict(mark, match={})),
                dict(good, mark=dict(mark, wait=1)), dict(good, refused={"logs": [], "match": {"a": "b"}}), dict(good, questions={"logs": ["r"], "match": {}})):
        for side in ("retail", "ours"):
            with pytest.raises(cells.CaseError):
                cells.parse_case(dict(base, wait_for_refusal=bad), side)
    assert cells.parse_case(base, "ours")["wait_for_refusal"] is None


def test_only_the_cell_of_the_refused_service_waits_for_the_refusal_and_every_other_case_has_no_such_wait(tmp_path):
    only = _cell_of_the_refused_service()
    proxy_logs, resolver, site_log = [str(tmp_path / "p.jsonl")], m.MachineResolver(str(tmp_path / "r.jsonl"), WINDOWS_CLIENT), str(tmp_path / "s.jsonl")
    for cell in m.cells_catalogue():
        assert ("wait_for_refusal" in m.build_case(cell, PORTS, "ca.pem", "g.mmdb", site_log=site_log, proxy_logs=proxy_logs, resolver=resolver)) == (cell.id == only.id), cell.id
        assert "wait_for_refusal" not in m.build_case(cell, PORTS, "ca.pem", "g.mmdb"), "a case built with no logs waits for nothing"
    for cell in m.cells_catalogue():
        for ref in (cell.ref_family, cell.ref_udp, cell.ref_outcome):
            if ref is not None:
                assert ("wait_for_refusal" in m.build_reference_case(ref, PORTS, "ca.pem", site_log=site_log, proxy_logs=proxy_logs, resolver=resolver)) == (ref.id == only.ref_outcome.id), ref.id
    assert "wait_for_record" not in m.build_reference_case(only.ref_outcome, PORTS, "ca.pem", site_log=site_log, proxy_logs=proxy_logs, resolver=resolver), "its wait is the one after the refusal, not the record of the double"


def test_a_case_that_waits_for_a_refusal_with_no_log_of_the_sites_to_read_the_mark_in_is_refused_and_never_built_with_no_wait(tmp_path):
    """A window with no log to see its end in would be a run that waits for nothing and reads a zero: an absence that is not an agreement."""
    only = _cell_of_the_refused_service()
    proxy_logs, resolver = [str(tmp_path / "p.jsonl")], m.MachineResolver(str(tmp_path / "r.jsonl"), WINDOWS_CLIENT)
    with pytest.raises(ValueError, match="log of the lab's sites"):
        m.build_case(only, PORTS, "ca.pem", "g.mmdb", proxy_logs=proxy_logs, resolver=resolver)
    with pytest.raises(ValueError, match="log of the lab's sites"):
        m.build_reference_case(only.ref_outcome, PORTS, "ca.pem", proxy_logs=proxy_logs, resolver=resolver)


def _window(questions: int) -> Dict[str, Any]:
    return {"refusal_wait": {"ended_by": cells.ENDED_BY_MARK, "why": None, "questions": questions}}


def test_a_question_to_the_resolver_after_the_mark_arrived_is_not_read_in_either_leg_and_one_before_it_is():
    """RED before: the check read the whole log of the resolver, so a question that came after the window closed counted: for retail it made a reference that went direct late look like one that went direct in time."""
    name = _mozilla_names()[0]
    late_retail = _judged(_run([_refusal(name)], [_asked(name)], record=_window(1)), _run([_refusal(name)], [_asked("other.test"), _asked(name)], record=_window(1)))
    assert late_retail.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "1 of 1" and late_retail.readings_retail[m.DIRECT_AFTER_REFUSAL_COLUMN] == "0 of 1", "ours asked before the mark; retail asked after it"
    assert [p for p in late_retail.reference_problems if "asked the resolver of its machine for none" in p] and not [d for d in late_retail.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN]
    late_ours = _judged(_run([_refusal(name)], [_asked("other.test"), _asked(name)], record=_window(1)), _run([_refusal(name)], [_asked(name)], record=_window(1)))
    assert late_ours.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "0 of 1" and late_ours.readings_retail[m.DIRECT_AFTER_REFUSAL_COLUMN] == "1 of 1"
    assert [d.signature for d in late_ours.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN] == ["direct.after_refusal ours=0 retail=at least 1"]
    windows = _judged(_run([_refusal(name)], None, dns=[_asked(name, client=WINDOWS_CLIENT)], record=_window(0)), _run([_refusal(name)], None, dns=[_asked(name, client=WINDOWS_CLIENT)], record=_window(1)))
    assert windows.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "0 of 1" and windows.readings_retail[m.DIRECT_AFTER_REFUSAL_COLUMN] == "1 of 1", "the same window on Windows, where the resolver is the lab's DNS and only the client of the run counts"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the second context on ANOTHER proxy than the launch

CONTEXT_CELL = "by-name-socks5-context"


def test_a_second_context_on_another_road_is_valid_only_where_both_roads_are_given_by_name_and_retail_through_the_road_of_the_context_is_beside_it():
    """The core measures the exit of a context only when the endpoint of its proxy is not in the cache of the browser, and the proxy of the launch is: a second context on the road of the launch asks its proxy nothing. A cell whose second
    context is on another road is valid only with both roads given by name and ``ref_context_outcome`` = retail through the road of the context, with no prefs of its own."""
    cell = m.cell_by_id(CONTEXT_CELL)
    second = cell.contexts[0].road
    assert second != cell.road and cell.road.by_name and second.by_name and cell.ref_context_outcome == m.retail_through(cell.workload, second)
    assert dataclasses.replace(cell) == cell, "the cell of the catalogue is valid as it is"
    plain_http, plain_socks = m.road(px.HTTP, px.V4, where=m.WHERE_PX), m.road(px.SOCKS5, px.V4, px.UDP_NONE, where=m.WHERE_PX)
    other_context = lambda road: m.Context(m.SECOND_CONTEXT, road, tuple(m.reads_of(cell.workload)))    # noqa: E731
    cases = [
        ("the road of the cell is not given by name", dict(road=plain_http, ref_outcome=m.retail_through(cell.workload, plain_http)), "the road of the cell .* is not given by name"),
        ("the road of the context is not given by name", dict(contexts=(other_context(plain_socks),), ref_context_outcome=m.retail_through(cell.workload, plain_socks)), "the road of the second-context .* is not given by name"),
        ("no retail through the road of the context", dict(ref_context_outcome=None), "it has no ref_context_outcome"),
        ("retail through the road of the launch instead", dict(ref_context_outcome=m.retail_through(cell.workload, cell.road)), "its ref_context_outcome is not retail through the road of the second-context"),
        ("retail with prefs of its own", dict(ref_context_outcome=dataclasses.replace(cell.ref_context_outcome, prefs=(("a.pref", 1),))), "its ref_context_outcome is not retail through the road of the second-context"),
        ("retail of another workload", dict(ref_context_outcome=m.retail_through("standard", second)), "its ref_context_outcome is not retail through the road of the second-context"),
    ]
    for why, change, pattern in cases:
        with pytest.raises(ValueError, match="has a ref_outcome and contexts: .*" + pattern) as caught:
            dataclasses.replace(cell, **change)
        assert "the cell %s" % cell.id in str(caught.value), why


def test_a_retail_run_through_the_road_of_a_second_context_is_a_reference_only_of_a_cell_with_a_context_on_another_road():
    cell = m.cell_by_id(CONTEXT_CELL)
    with pytest.raises(ValueError, match="has a ref_outcome and contexts: its second-context is on the road of the cell"):
        dataclasses.replace(cell, contexts=(m.Context(m.SECOND_CONTEXT, cell.road, ("dual",)),))
    with pytest.raises(ValueError, match="has a ref_context_outcome and no context on another road"):
        dataclasses.replace(cell, contexts=())
    with pytest.raises(ValueError, match="has a ref_context_outcome and no ref_outcome"):
        dataclasses.replace(cell, ref_outcome=None)
    h3 = m.cell_by_id(m.NAMES_ONLY_H3_CELL)
    assert h3.contexts[0].road == h3.road and h3.ref_context_outcome is None and dataclasses.replace(h3) == h3, "the cell of the HTTPS record keeps its context on the road of the cell, with no second reference"
    with pytest.raises(ValueError, match="has a ref_outcome and contexts: its second-context is on the road of the cell"):
        dataclasses.replace(h3, ref_context_outcome=m.retail_through(h3.workload, cell.contexts[0].road))
    assert dataclasses.replace(cell, contexts=(m.Context(m.SECOND_CONTEXT, cell.road, ("dual",)),), ref_context_outcome=None).contexts[0].road == cell.road, "the same road with no second reference is the case of today"


def test_the_retail_run_through_the_road_of_the_second_context_is_one_of_the_references_of_the_cell_and_a_system_that_cannot_read_udp_still_makes_it():
    cell = m.cell_by_id(CONTEXT_CELL)
    assert cell.ref_context_outcome in cell.references and cell.ref_outcome in cell.references
    assert cell.ref_context_outcome in m.references_of([cell]), "the plan runs it"
    assert cell.ref_context_outcome in m.needed_references(cell, m.Perimeter(True, (m.UDP,), ())), "a system that cannot read the UDP slot judges the outcome all the same"
    assert cell.ref_context_outcome.id != cell.ref_outcome.id and cell.ref_context_outcome.road in m.all_roads()


# ---------------------------------------------------------------------------------------------------------------------------------------------- the addresses of the name each browser connected at

def _row(index: int, proxy: str = "road", command: str = "CONNECT", **fields: Any) -> Dict[str, Any]:
    """What the double of the road ``proxy`` records for a request that came by the connection to the address ``index`` of the name of its gateway."""
    return {"proxy": proxy, "command": command, "outcome": "ok", "dialled": lab.GATEWAY_ADDRESSES[index], **fields}


def test_the_double_records_the_address_of_the_name_the_client_dialled_when_it_listens_at_several_addresses_and_in_no_other_case():
    records: List[Dict[str, Any]] = []
    config = px.ProxyConfig(name="unit-by-name-record", kind=px.SOCKS5, host=LOOP4, port=0, policy=px.V4, udp=px.UDP_NONE, klass=by_name.KLASS, also_listen=(LOOP4_B,))
    proxy = by_name.PROXY(config, _gateway_resolver, records.append)
    proxy.start()
    try:
        with listening() as site:
            for dialled in (LOOP4_B, LOOP4, LOOP4_B):
                with contextlib.closing(socket.create_connection((dialled, proxy.port), timeout=DEAD_MAN)) as client:
                    client.sendall(b"\x05\x01\x00")
                    assert read_n(client, 2) == b"\x05\x00"
                    client.sendall(bytes((5, 1, 0, 3, len(DUAL_NAME))) + DUAL_NAME.encode() + struct.pack(">H", site.getsockname()[1]))
                    assert read_n(client, 10)[1] == 0
                    peer, _ = site.accept()
                    peer.close()
    finally:
        survivors = proxy.stop()
    assert survivors == []
    connects = [r for r in records if r["command"] == "CONNECT"]
    assert sorted(r["dialled"] for r in connects) == sorted([LOOP4_B, LOOP4, LOOP4_B]), "each request carries the address of the name the client connected to, a worker of the pool that served another connection before leaves nothing of it"
    with running(px.Proxy, px.SOCKS5) as (alone, plain):
        with listening() as site:
            client, answer = socks5_connect(alone, 3, DUAL_NAME, site.getsockname()[1])
            with contextlib.closing(client):
                assert answer[1] == 0
                peer, _ = site.accept()
                peer.close()
    assert [r for r in plain if r["command"] == "CONNECT"] and not [r for r in plain if "dialled" in r], "the record of a proxy that listens at one address has no such field"


def test_the_double_of_a_road_given_by_name_writes_down_each_connection_that_arrives_with_its_process_and_its_request_line_in_records_no_slice_of_a_run_holds():
    import _dualstack_machine_resolver as machine_resolver

    with running(by_name.PROXY, px.HTTP, klass=by_name.KLASS) as (proxy, records):
        with listening() as site:
            with contextlib.closing(socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN)) as client:
                client.sendall(("CONNECT %s:%d HTTP/1.1\r\nProxy-Authorization: Basic c2VjcmV0\r\n\r\n" % (DUAL_NAME, site.getsockname()[1])).encode())
                assert client.recv(12).startswith(b"HTTP/1.1 200")
                peer, _ = site.accept()
                peer.close()
                port = client.getsockname()[1]
            target = "CONNECT %s:%d HTTP/1.1" % (DUAL_NAME, site.getsockname()[1])
    arrived = machine_resolver.connections_of(records)
    assert [(entry["road"], entry["peer_port"], entry["pid"], entry["first"]) for entry in arrived] == [("unit-http", port, os.getpid(), target)]
    assert arrived[0]["time"] is not None
    assert "c2VjcmV0" not in json.dumps([r for r in records if r.get("service") in ("accept", "first-bytes")]), "the request line only, never a header"
    assert [r for r in m.slices_of([], [records], {"unit-http"})["proxy_log"] if r.get("service") in ("accept", "first-bytes")] == []


def test_the_indices_of_the_addresses_are_read_from_the_records_of_the_road_that_carry_an_address_of_the_name_and_from_no_other():
    rows = [_row(3), _row(0), _row(3), _row(7, proxy="another-road"), dict(_row(5), dialled="203.0.113.1"), {"proxy": "road", "command": "UDP", "outcome": "forwarded"}, dict(_row(2), dialled=None)]
    assert m.gateway_indices(rows, "road") == (0, 3), "sorted, distinct, only the road asked for, and an address that is not one of the name or no address is not counted"
    assert m.gateway_indices([], "road") == () and m.gateway_indices(rows, "no-such-road") == ()


def test_the_same_addresses_of_the_name_in_both_legs_are_no_difference_and_are_shown_for_both():
    found, problems, ours, retail = m.check_name_address([_row(0), _row(0), _row(3)], [_row(3), _row(0)], "road")
    assert found == [] and problems == []
    assert ours == retail == {m.NAME_ADDRESS_COLUMN: "0,3", m.NAME_ADDRESSES_COLUMN: "2"}


@pytest.mark.parametrize("ours, retail, signatures", [
    pytest.param([_row(0), _row(3)], [_row(0)], ["name.address ours=0,3 retail=0", "name.addresses ours=2 retail=1"], id="ours-reached-an-address-more"),
    pytest.param([_row(2)], [_row(0), _row(1)], ["name.address ours=2 retail=0,1", "name.addresses ours=1 retail=2"], id="retail-reached-two-and-ours-one"),
    pytest.param([_row(1)], [_row(0)], ["name.address ours=1 retail=0"], id="the-same-number-of-addresses-and-another-one"),
])
def test_other_addresses_of_the_name_in_ours_than_in_retail_are_a_difference_of_the_product_with_both_values(ours, retail, signatures):
    found, problems, _mine, _theirs = m.check_name_address(ours, retail, "road")
    assert [d.signature for d in found] == signatures and problems == [] and not any(d.unmeasured for d in found)


def test_a_leg_with_no_connection_at_an_address_of_the_name_is_not_measured_and_red_ours_as_unmeasured_and_retail_as_a_problem_of_the_reference():
    found, problems, ours, retail = m.check_name_address([], [_row(0)], "road")
    assert [(d.column, d.unmeasured, d.signature) for d in found] == [("name.address", True, "name.address ours=unmeasured expected=a connection of ours at an address of the name %s" % services.GATEWAY_HOST),
                                                                       ("name.addresses", True, "name.addresses ours=unmeasured expected=a connection of ours at an address of the name %s" % services.GATEWAY_HOST)]
    assert problems == [] and ours == {"name.address": m.UNMEASURED, "name.addresses": m.UNMEASURED} and retail == {"name.address": "0", "name.addresses": "1"}
    found, problems, ours, retail = m.check_name_address([_row(0)], [_row(0, proxy="another-road"), {"proxy": "road", "command": "CONNECT", "outcome": "ok"}], "road")
    assert found == [] and len(problems) == 1 and "no connection at an address of the name" in problems[0] and retail == {"name.address": m.UNMEASURED, "name.addresses": m.UNMEASURED}
    found, problems, _ours, _retail = m.check_name_address([], [], "road")
    assert len(found) == 2 and all(d.unmeasured for d in found) and len(problems) == 1


def test_the_columns_of_the_proxy_of_a_second_context_carry_the_suffix_of_the_context():
    found, problems, ours, retail = m.check_name_address([_row(2)], [_row(0)], "road", ".ctx:second-context")
    assert [d.signature for d in found] == ["name.address.ctx:second-context ours=2 retail=0"] and problems == []
    assert ours == {"name.address.ctx:second-context": "2", "name.addresses.ctx:second-context": "1"} and retail == {"name.address.ctx:second-context": "0", "name.addresses.ctx:second-context": "1"}


def _gateway_asked(kinds: Tuple[str, ...] = ("A", "AAAA"), client: str = lab.PROXY_CLIENT, field: bool = True) -> List[Dict[str, Any]]:
    """The questions of a browser for the name of the gateway as the trap of Linux records them (``lab.TRAP_GATEWAY_FIELD``), one for each of ``kinds``; ``field`` False and another ``client`` give the records of the lab's DNS of Windows (no mark)."""
    return [dict(_asked(services.GATEWAY_HOST, kind, client), **({lab.TRAP_GATEWAY_FIELD: True} if field else {})) for kind in kinds]


def test_every_cell_of_the_class_given_by_name_reads_the_addresses_of_the_name_and_no_other_cell_of_the_matrix_does():
    assert m.NAME_ADDRESS_CHECK in m.OUTCOME_CHECKS
    assert [c.id for c in m.cells_catalogue() if m.NAME_ADDRESS_CHECK in c.checks] == [c.id for c in by_name.address_cells()]
    by_id = {c.id: c for c in by_name.address_cells()}
    for cell in by_id.values():
        ours = _run([_row(0, proxy=cell.road.name)], _gateway_asked())
        retail = _run([_row(0, proxy=cell.road.name)], _gateway_asked())
        result = m.CellResult(cell.id, [])
        m.verify_outcome_checks(cell, ours, retail, by_name_ports(), result)
        assert [d for d in result.differences if d.column.startswith("name.")] == [] and result.readings_ours["name.address"] == result.readings_retail["name.address"] == "0", cell.id
        ours.proxy_log = [_row(1, proxy=cell.road.name), _row(4, proxy=cell.road.name)]
        result = m.CellResult(cell.id, [])
        m.verify_outcome_checks(cell, ours, retail, by_name_ports(), result)
        assert [d.signature for d in result.differences if d.column.startswith("name.")] == ["name.address ours=1,4 retail=0", "name.addresses ours=2 retail=1"], cell.id
    other = m.cell_by_id("gateway-several-addresses")
    result = m.CellResult(other.id, [])
    m.verify_outcome_checks(other, _run([_row(1, proxy=other.road.name)], _gateway_asked()), _run([_row(0, proxy=other.road.name)], _gateway_asked()), None, result)
    assert not [k for k in list(result.readings_ours) + list(result.readings_retail) if k.startswith("name.")] and not [d for d in result.differences if d.column.startswith("name.")]


def test_a_cell_that_reads_the_addresses_of_a_name_has_a_road_given_by_name_and_a_road_whose_first_address_is_dead_is_given_by_name():
    plain = m.road(px.HTTP, px.V4)
    good = m.cell_by_id("by-name-http")
    with pytest.raises(ValueError, match="has the check name-address and its road .* is not given by name"):
        dataclasses.replace(good, road=plain, ref_outcome=m.retail_through(good.workload, plain))
    with pytest.raises(ValueError, match="first address is dead is given by name"):
        m.road(px.HTTP, px.V4, first_dead=True)
    assert m.road(px.HTTP, px.V4, by_name=True, first_dead=True).name == "http-v4-by-name-first-dead" and m.road(px.HTTP, px.V4, by_name=True).name == "http-v4-by-name"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the proxy that takes addresses: what each CONNECT to a site names

TAKES_CELL = takes.CELL_ID
FORM_SITE_PORT = by_name_ports().site
NAME_DUAL, NAME_V4ONLY = lab.NAMES["dual"], lab.NAMES["v4only"]
#: What the column reads in each leg of the declared difference: ours sends an address for each site, retail the name of each name and the address of the literal.
FORM_OURS, FORM_RETAIL = "dual:address,lit4:address,v4only:address", "dual:name,lit4:address,v4only:name"
FORM_SIGNATURE = "connect.form ours=%s retail=%s" % (FORM_OURS, FORM_RETAIL)


def _form_cell() -> m.Cell:
    return takes.cells()[0]


def _form_connect(target: str, kind: str, outcome: str = "ok", port: int = FORM_SITE_PORT, proxy: Optional[str] = None) -> Dict[str, Any]:
    return {"proxy": proxy or _form_cell().road.name, "command": "CONNECT", "target_kind": kind, "target": target, "port": port, "outcome": outcome}


def _by_name(*names: str) -> List[Dict[str, Any]]:
    return [_form_connect(name, "name") for name in names]


def _by_address(*addresses: str) -> List[Dict[str, Any]]:
    return [_form_connect(address, "lit4" if "." in address else "lit6") for address in addresses]


#: The CONNECTs of each leg of the declared difference: ours sends the address of dual and of v4only and of the literal; retail sends the two names and the address of the literal.
OURS_FORM = _by_address(lab.SITE4, lab.SITE4, lab.SITE4)
RETAIL_FORM = _by_name(NAME_DUAL, NAME_V4ONLY) + _by_address(lab.SITE4)


def _form_judged(ours_log: List[Dict[str, Any]], retail_log: List[Dict[str, Any]]) -> m.CellResult:
    cell = _form_cell()
    result = m.CellResult(cell.id, [])
    ours = _run([_form_connect("echo.test", "name", port=443)] + list(ours_log), [])      # ours asked its exit through the proxy (``exit-asked``), which is not what these cases read
    ours.echo_log = [{"service": "echo"}]
    m.verify_outcome_checks(cell, ours, _run(list(retail_log), []), by_name_ports(), result)
    return result


def _form_differences(result: m.CellResult) -> List[Tuple[str, str, bool]]:
    return [(d.column, d.signature, d.unmeasured) for d in result.differences if d.column == m.CONNECT_FORM_COLUMN]


def _form_verdict(result: m.CellResult, declared: bool = False) -> m.Verdict:
    """The verdict of the cell with NO entry of the file (the judge before a run has declared the signature), or with the entries the file really holds for it."""
    known = [e for e in m.read_known()["differences"] if e["cell"] == TAKES_CELL] if declared else []
    return m.judge([result], known, {}, [TAKES_CELL], engine=77, system="linux")


def test_the_class_that_takes_addresses_is_registered_with_its_module_and_its_one_cell_and_is_named_in_the_matrix():
    entry = pc.CLASSES[takes.KLASS]
    assert takes.KLASS == "socks5-takes-addresses" and entry.module == "_proxy_class_takes_addresses" and not entry.pending and not entry.reason and not entry.path and not entry.covered_by
    assert "_proxy_class_takes_addresses" in m.CELL_MODULES and "_proxy_class_takes_addresses" in pc.modules() and takes.KLASS in EXPECTED_IDS
    found = takes.cells()
    assert [c.id for c in found] == [TAKES_CELL] == ["socks5-takes-addresses-form"] and pc.check_cells("_proxy_class_takes_addresses", list(found)) == list(found)
    cell = found[0]
    road = cell.road
    assert (road.kind, road.policy, road.udp, road.names_only, road.by_name, road.klass, road.where) == ("socks5", "v4", "none", False, False, takes.KLASS, m.WHERE_PX), "the road is the one by addresses: not names_only, not by_name"
    assert cell.workload == takes.WORKLOAD == "dual-v4only-lit4" and m.WORKLOADS[cell.workload] == {"destinations": ["dual", "v4only", "lit4"], "h3_visits": 0, "session": False, "webrtc": None}
    assert cell.ref_outcome == m.Reference("clipx", takes.WORKLOAD, road=road) and cell.checks == ("exit-asked", m.CONNECT_FORM_CHECK) and cell.unreachable == ()
    assert pc.proxy_class(takes.KLASS) is takes.PROXY and [c.id for c in m.cells_catalogue() if c.road is not None and c.road.klass == takes.KLASS] == [TAKES_CELL]


def test_the_double_of_the_class_that_takes_addresses_is_the_plain_proxy_and_serves_a_connect_by_name_and_by_address():
    assert takes.PROXY.__mro__[1] is px.Proxy and [name for name in vars(takes.PROXY) if not name.startswith("__")] == [], "it overrides no point"
    with running(pc.proxy_class(takes.KLASS), px.SOCKS5, klass=takes.KLASS) as (proxy, records):
        with listening() as site:
            port = site.getsockname()[1]
            for atyp, host in ((3, DUAL_NAME), (1, LOOP4)):
                client, answer = socks5_connect(proxy, atyp, host, port)
                with contextlib.closing(client):
                    assert answer[1] == 0, "the CONNECT with ATYP %d is served" % atyp
                    peer, _ = site.accept()
                    peer.close()
    connects = [r for r in records if r["command"] == "CONNECT"]
    assert [(r["target_kind"], r["outcome"]) for r in connects] == [("name", px.OK), ("lit4", px.OK)]


def test_the_rule_of_the_class_that_takes_addresses_fired_when_the_double_served_a_connect_to_a_site_by_name_or_by_address_and_says_what_was_missing_otherwise():
    cell = _form_cell()
    assert takes.LEGS_WITHOUT_THE_REQUEST == {}, "both legs send the request"
    for leg in pc.LEGS:
        for records in (OURS_FORM, RETAIL_FORM, _by_name(NAME_V4ONLY), _by_address("[%s]" % lab.SITE6)):
            assert takes.rule_fired(cell, leg, records) is None, (leg, records)
        for records, why in (([], "no record"), ([_form_connect(NAME_DUAL, "name", "connect_failed")], "not served"), (_by_name("echo.test"), "a name of another service"),
                             (_by_address("203.0.113.9"), "an address that is not the site's"), ([dict(_form_connect(NAME_DUAL, "name"), command="UDP_ASSOCIATE")], "not a CONNECT")):
            text = takes.rule_fired(cell, leg, records)
            assert text and leg in text and "no CONNECT served" in text, why
    with pytest.raises(ValueError, match="a leg is ours or retail"):
        takes.rule_fired(cell, "both", [])
    with pytest.raises(ValueError, match="rule_fired is the rule of the cell"):
        takes.rule_fired(by_name.cells()[0], "ours", [])


def test_the_column_reads_the_form_of_each_site_in_each_leg_and_the_expected_forms_give_the_one_signature_which_the_judge_takes_red_until_a_run_declares_it():
    result = _form_judged(OURS_FORM, RETAIL_FORM)
    assert result.readings_ours[m.CONNECT_FORM_COLUMN] == FORM_OURS and result.readings_retail[m.CONNECT_FORM_COLUMN] == FORM_RETAIL, "destinations in alphabetical order"
    assert _form_differences(result) == [(m.CONNECT_FORM_COLUMN, FORM_SIGNATURE, False)] and not result.reference_problems
    verdict = _form_verdict(result)
    assert [row["status"] for row in verdict.rows] == ["differs"] and len(verdict.red) == 1 and FORM_SIGNATURE in verdict.red[0], "no entry declares the signature: the cell is red until a run has read it"
    declared = [(e["signature"], e["closes"]) for e in m.read_known()["differences"] if e["cell"] == TAKES_CELL]
    assert all(signature == FORM_SIGNATURE and closes.startswith("77: intended difference") for signature, closes in declared), "an entry of the cell, once there is one, declares this signature and no other"
    entry = {"cell": TAKES_CELL, "signature": FORM_SIGNATURE, "why": "w", "closes": "77: intended difference (x)"}
    declared_verdict = m.judge([result], [entry], {}, [TAKES_CELL], engine=77, system="linux")
    assert declared_verdict.red == [] and [row["status"] for row in declared_verdict.rows] == ["declared"] and declared_verdict.known[0]["status"] == "seen", "the signature the check writes is the one an entry declares"


def test_the_column_reads_only_the_connects_of_the_road_of_the_cell_at_the_port_of_the_site_and_to_the_site():
    noise = [_form_connect(NAME_DUAL, "name", proxy="another-road"), _form_connect(NAME_V4ONLY, "name", port=443), _form_connect("echo.test", "name"), _form_connect("203.0.113.9", "lit4")]
    result = _form_judged(noise + OURS_FORM, noise + RETAIL_FORM)
    assert result.readings_ours[m.CONNECT_FORM_COLUMN] == FORM_OURS and result.readings_retail[m.CONNECT_FORM_COLUMN] == FORM_RETAIL, "a CONNECT of another road, of another port or to another host is not the site's"
    assert [d.signature for d in result.differences if d.column == m.CONNECT_FORM_COLUMN] == [FORM_SIGNATURE]
    assert m.connect_form_reading(_by_name(NAME_DUAL.upper() + ".") + _by_address("[%s]" % lab.SITE6), FORM_SITE_PORT, ["dual", "lit4", "v4only"]) == {"dual": "name", "lit4": "address", "v4only": "address"}, "case and the final dot of a name do not matter, nor the brackets of an IPv6 literal"


#: The CONNECT of the IPv4 literal as retail sends it (run 50550104384, ``socks5-takes-addresses-form``): a SOCKS5 domain name (ATYP 3) whose text is the address, which the double records as a ``name`` whose target is the address.
RETAIL_LITERAL_AS_DOMAIN = dict(_form_connect(lab.SITE4, "name"), atyp=3)


def test_the_literal_that_retail_sends_to_the_proxy_as_a_domain_name_with_the_text_of_the_address_is_read_as_an_address():
    """Red when the reading takes the kind of the record for the form: the literal read ``none`` in retail (``connect.form retail=unmeasured ... (none: lit4)``, Linux 1/8 and Windows 3/3 of the run), a leg with no CONNECT to the site."""
    retail = _by_name(NAME_DUAL, NAME_V4ONLY) + [RETAIL_LITERAL_AS_DOMAIN]
    assert m.connect_form_reading(retail, FORM_SITE_PORT, ["dual", "lit4", "v4only"]) == {"dual": "name", "lit4": "address", "v4only": "name"}
    result = _form_judged(OURS_FORM, retail)
    assert result.readings_retail[m.CONNECT_FORM_COLUMN] == FORM_RETAIL and not result.reference_problems
    assert _form_differences(result) == [(m.CONNECT_FORM_COLUMN, FORM_SIGNATURE, False)], "the one signature of the class, read in both legs"
    assert m.connect_form_reading([dict(RETAIL_LITERAL_AS_DOMAIN, port=443), _form_connect("203.0.113.9", "name")], FORM_SITE_PORT, ["dual", "lit4", "v4only"]) == {"dual": "none", "lit4": "none", "v4only": "none"}, "another port and an address that is not the site's are not read"


def test_a_browser_of_ours_that_sends_the_name_as_retail_does_agrees_and_is_green_and_an_entry_for_the_signature_is_no_longer_seen():
    result = _form_judged(RETAIL_FORM, RETAIL_FORM)
    assert result.readings_ours[m.CONNECT_FORM_COLUMN] == result.readings_retail[m.CONNECT_FORM_COLUMN] == FORM_RETAIL
    assert _form_differences(result) == [] and not result.reference_problems
    verdict = _form_verdict(result)
    assert verdict.red == [] and verdict.rows == [], "the two legs agree: nothing is red"
    entry = {"cell": TAKES_CELL, "signature": FORM_SIGNATURE, "why": "w", "closes": "77: intended difference (x)"}
    declared_verdict = m.judge([result], [entry], {}, [TAKES_CELL], engine=77, system="linux")
    assert declared_verdict.known[0]["status"] == "not seen" and len(declared_verdict.red) == 1 and "is no longer seen" in declared_verdict.red[0] and FORM_SIGNATURE in declared_verdict.red[0], declared_verdict.red


def test_the_entry_of_the_file_of_known_differences_declares_the_signature_of_the_records_of_the_run_and_the_cell_is_green_with_it_and_red_when_the_signature_changes_or_is_gone():
    """The entry of the file itself, not one written in the test: the records of the double of the run 50550104384 (retail: dual.test and v4only.test by name, the literal as a SOCKS5 domain whose text is the address; ours: an address each)."""
    declared = [e for e in m.read_known()["differences"] if e["cell"] == TAKES_CELL]
    assert [e["signature"] for e in declared] == [FORM_SIGNATURE] and "until_engine" not in declared[0] and declared[0]["closes"].startswith("77: intended difference")
    retail = _by_name(NAME_DUAL, NAME_V4ONLY) + [RETAIL_LITERAL_AS_DOMAIN]
    seen = _form_verdict(_form_judged(OURS_FORM, retail), declared=True)
    assert seen.red == [] and [row["status"] for row in seen.rows] == ["declared"] and seen.known[0]["status"] == "seen", "the cell is green with the entry"
    changed = _form_verdict(_form_judged(_by_name(NAME_DUAL) + _by_address(lab.SITE4, lab.SITE4), retail), declared=True)
    assert any("connect.form ours=dual:name,lit4:address,v4only:address" in red for red in changed.red) and any("is no longer seen" in red and FORM_SIGNATURE in red for red in changed.red), "a signature that changes is red, and the declared one is not seen"
    gone = _form_verdict(_form_judged(retail, retail), declared=True)
    assert gone.known[0]["status"] == "not seen" and any("is no longer seen" in red and FORM_SIGNATURE in red for red in gone.red), "a difference that is gone is red: the entry is no longer seen"


def test_a_difference_in_one_site_only_is_another_signature_than_the_declared_one_and_is_red():
    one_name = _by_name(NAME_DUAL) + _by_address(lab.SITE4, lab.SITE4)      # ours names dual and sends an address for v4only and for the literal
    result = _form_judged(one_name, RETAIL_FORM)
    assert result.readings_ours[m.CONNECT_FORM_COLUMN] == "dual:name,lit4:address,v4only:address"
    assert _form_differences(result) == [(m.CONNECT_FORM_COLUMN, "connect.form ours=dual:name,lit4:address,v4only:address retail=%s" % FORM_RETAIL, False)]
    verdict = _form_verdict(result)
    assert verdict.rows[0]["status"] == "differs" and any("connect.form ours=dual:name,lit4:address,v4only:address" in red for red in verdict.red), verdict.red
    entry = {"cell": TAKES_CELL, "signature": FORM_SIGNATURE, "why": "w", "closes": "77: intended difference (x)"}
    declared_verdict = m.judge([result], [entry], {}, [TAKES_CELL], engine=77, system="linux")
    assert any("is no longer seen" in red for red in declared_verdict.red), "and an entry for the expected signature is not seen"
    # the other way: retail sends an address for a name
    retail_address = _form_judged(OURS_FORM, _by_name(NAME_DUAL) + _by_address(lab.SITE4, lab.SITE4))
    assert [d.signature for d in retail_address.differences] == ["connect.form ours=%s retail=dual:name,lit4:address,v4only:address" % FORM_OURS]


@pytest.mark.parametrize("silent", ["ours", "retail"])
def test_a_leg_with_no_connect_to_the_site_is_unmeasured_and_never_an_agreement(silent):
    other_port = [_form_connect(NAME_DUAL, "name", port=443)]
    logs = {"ours": OURS_FORM, "retail": RETAIL_FORM}
    logs[silent] = other_port
    result = _form_judged(logs["ours"], logs["retail"])
    found = _form_differences(result)
    assert len(found) == 1 and found[0][2] is True and found[0][1].startswith("connect.form %s=unmeasured" % silent) and "dual,lit4,v4only" in found[0][1], found
    assert result.readings_ours[m.CONNECT_FORM_COLUMN] != result.readings_retail[m.CONNECT_FORM_COLUMN]
    verdict = _form_verdict(result)
    assert verdict.rows[0]["status"] == "unmeasured" and verdict.red, "an unmeasured leg is red"
    both = _form_judged(other_port, other_port)
    assert [d[2] for d in _form_differences(both)] == [True, True], "two legs with no CONNECT are not equal readings"


def test_a_leg_that_reached_only_some_sites_is_unmeasured():
    only_names = _form_judged(_by_name(NAME_DUAL, NAME_V4ONLY), RETAIL_FORM)
    assert [(d[1], d[2]) for d in _form_differences(only_names)] == [("connect.form ours=unmeasured expected=a CONNECT to each site of the workload (none: lit4)", True)], "the literal was never asked in ours"


def test_only_the_cell_that_takes_addresses_and_the_cells_given_by_name_carry_the_check_of_the_form_of_the_connect_and_the_column_is_read_by_no_other_check():
    assert m.CONNECT_FORM_CHECK == "connect-form" and m.CONNECT_FORM_COLUMN == "connect.form" and m.CONNECT_FORM_CHECK in m.OUTCOME_CHECKS
    assert sorted(c.id for c in m.cells_catalogue() if m.CONNECT_FORM_CHECK in c.checks) == sorted([TAKES_CELL] + [c.id for c in by_name.address_cells()])
    other = m.cell_by_id("gateway-several-addresses")
    result = m.CellResult(other.id, [])
    m.verify_outcome_checks(other, _run(list(OURS_FORM), []), _run(list(RETAIL_FORM), []), by_name_ports(), result)
    assert m.CONNECT_FORM_COLUMN not in result.readings_ours and m.CONNECT_FORM_COLUMN not in result.readings_retail and not [d for d in result.differences if d.column == m.CONNECT_FORM_COLUMN]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the questions of each browser for the name of the gateway (the cells of the proxy given by name)

def _windows_asked(cell: m.Cell, kinds: Tuple[str, ...] = ("A", "AAAA"), times: int = 1) -> List[Dict[str, Any]]:
    return [row for _ in range(times) for row in _gateway_asked(kinds, m.machine_client(cell, "windows"), field=False)]


def test_the_questions_for_the_name_of_the_gateway_are_read_from_the_trap_on_linux_and_from_the_dns_of_the_lab_cut_by_client_on_windows():
    cell = m.cell_by_id(by_name.CELL_HTTP)
    client = m.machine_client(cell, "windows")
    assert client != lab.PROXY_CLIENT
    trap = _gateway_asked(("A", "AAAA")) + [dict(_asked("connectivity.test"), **{lab.TRAP_CONNECTIVITY_FIELD: True}), _asked("leak.test"), dict(_asked(services.GATEWAY_HOST), **{lab.TRAP_GATEWAY_FIELD: True}, client="another")]
    assert [(r["type"], r["client"]) for r in m.gateway_questions(_run([], trap), client)] == [("A", lab.PROXY_CLIENT), ("AAAA", lab.PROXY_CLIENT)], "Linux: the questions marked as the gateway's, of the one client of the trap"
    dns = _windows_asked(cell) + [_asked(services.GATEWAY_HOST.upper() + ".", "HTTPS", client), _asked(services.GATEWAY_HOST, "A", "another"), _asked("other.test", "A", client), _asked(services.GATEWAY_HOST, "A", lab.PROXY_CLIENT)]
    assert [r["type"] for r in m.gateway_questions(_run([], None, dns), client)] == ["A", "AAAA", "HTTPS"], "Windows: the questions of the client of the machine whose name is the gateway's, however it is written, and no other client's or name"
    assert m.gateway_questions(_run([], None, []), client) == [] and m.gateway_questions(_run([], [], None), client) == [], "a log that was read and holds none is an empty list, not an unread one"
    assert m.gateway_questions(_run([], None, dns, unread=("dns",)), client) is None and m.gateway_questions(_run([], None, None, unread=("trap",)), client) is None, "a log that could not be read is None"


def test_the_questions_are_counted_by_type_in_alphabetical_order_and_none_is_not_measured():
    assert m.questions_reading(_gateway_asked(("HTTPS", "A", "AAAA", "A"))) == "A:2,AAAA:1,HTTPS:1"
    assert m.questions_reading([]) == m.UNMEASURED and m.questions_reading([{"name": "x"}]) == "?:1"


def test_the_same_questions_for_the_name_in_both_legs_are_no_difference_and_other_ones_are_a_difference_of_the_product_with_both_readings():
    found, problems, ours, retail = m.check_name_questions(_gateway_asked(("A", "AAAA")), _gateway_asked(("AAAA", "A")))
    assert found == [] and problems == [] and ours == retail == {"name.questions": "A:1,AAAA:1"}
    found, problems, ours, retail = m.check_name_questions(_gateway_asked(("A", "AAAA", "A")), _gateway_asked(("A", "AAAA")))
    assert [(d.column, d.signature, d.unmeasured) for d in found] == [("name.questions", "name.questions ours=A:2,AAAA:1 retail=A:1,AAAA:1", False)] and problems == []
    found, problems, _ours, _retail = m.check_name_questions(_gateway_asked(("A", "AAAA")), _gateway_asked(("A", "AAAA", "HTTPS")), ".ctx:second-context")
    assert [d.signature for d in found] == ["name.questions.ctx:second-context ours=A:1,AAAA:1 retail=A:1,AAAA:1,HTTPS:1"] and problems == []
    found, _problems, _ours, _retail = m.check_name_questions(_gateway_asked(("A",)), _gateway_asked(("AAAA",)))
    assert [d.signature for d in found] == ["name.questions ours=A:1 retail=AAAA:1"], "the same number of questions of another type"


def test_on_windows_the_questions_for_the_name_are_read_as_the_pairs_name_and_type_put_and_not_counted_because_the_resolver_of_the_machine_sends_them_again():
    """RED before: the reading was the exact count on both systems, and ``by-name-socks5-context`` read ``A:12`` in run 50582651340 and ``A:8`` in run 50583121783, both retail, through the same double: Dnscache sends a question again when its answer is late."""
    name = services.GATEWAY_HOST.lower()
    first_run, second_run = _gateway_asked(("A",) * 12 + ("AAAA",) * 2, field=False), _gateway_asked(("A",) * 8 + ("AAAA",) * 2, field=False)
    cell = m.cell_by_id(by_name.CELL_CONTEXT)
    result = m.CellResult(cell.id, [])
    m.record_name_questions(result, [_run([], None, first_run)], [_run([], None, second_run)], first_run[0]["client"])
    assert [d for d in result.differences if d.column == "name.questions"] == [] and result.readings_ours == result.readings_retail, "through the cell: two runs of the Windows lab that differ only in the counts read the same"
    found, problems, ours, retail = m.check_name_questions(first_run, second_run, counted=False)
    assert found == [] and problems == [] and ours == retail == {"name.questions": "%s/A,%s/AAAA" % (name, name)}, "two readings of retail that differ only in the counts are the same reading"
    found, _problems, ours, retail = m.check_name_questions(_gateway_asked(("A", "AAAA"), field=False), _gateway_asked(("A", "AAAA", "HTTPS"), field=False), counted=False)
    assert [d.signature for d in found] == ["name.questions ours=%s/A,%s/AAAA retail=%s/A,%s/AAAA,%s/HTTPS" % ((name,) * 5)], "a type more in retail is a difference"
    found, _problems, _ours, _retail = m.check_name_questions(_gateway_asked(("A", "AAAA", "HTTPS"), field=False), _gateway_asked(("A", "AAAA"), field=False), counted=False)
    assert [d.column for d in found] == ["name.questions"], "a type more in ours is a difference"
    other = [dict(r, name="other.test") for r in _gateway_asked(("A", "AAAA"), field=False)]
    found, _problems, _ours, _retail = m.check_name_questions(other, _gateway_asked(("A", "AAAA"), field=False), counted=False)
    assert [d.column for d in found] == ["name.questions"], "a question for another name is a pair that retail did not put"
    assert m.questions_presence_reading([]) == m.UNMEASURED
    found, problems, _ours, _retail = m.check_name_questions(None, [], counted=False)
    assert len(found) == 1 and found[0].unmeasured and len(problems) == 1, "no question is not measured, counted or not"
    assert m.check_name_questions(first_run, second_run)[0] != [], "the default is the exact count (Linux)"


def test_the_questions_are_counted_only_where_every_run_was_read_from_the_trap_of_linux():
    cell = m.cell_by_id(by_name.CELL_HTTP)
    linux, windows = _run([], _gateway_asked(("A",))), _run([], None, _windows_asked(cell))
    assert m.read_from_the_trap(linux) and m.read_from_the_trap(_run([], None, None, unread=("trap",))) and not m.read_from_the_trap(windows)
    result = m.CellResult(cell.id, [])
    m.record_name_questions(result, [windows], [windows, windows], m.machine_client(cell, "windows"))
    assert result.readings_ours["name.questions"].startswith(services.GATEWAY_HOST.lower() + "/"), "Windows: the pairs"
    result = m.CellResult(cell.id, [])
    m.record_name_questions(result, [linux], [linux], m.machine_client(cell, "windows"))
    assert result.readings_ours["name.questions"] == "A:1", "Linux: the count"


def _count_asked(a: int, aaaa: int) -> list:
    return _gateway_asked(("A",) * a + ("AAAA",) * aaaa)


def test_the_questions_of_ours_are_held_to_retail_plus_one_lookup_of_the_core_for_each_measure_of_the_exit():
    """The red on the old code: ``name.questions`` asked equal counts and counted the lookups of the core in ours (run 50635586900, ``gateway-several-addresses-context``: ours A:5,AAAA:5 against retail A:3,AAAA:3, with two measures of the exit, the launch and the context). The formula is the one of ``machine.questions``
    (A11, ``machine_resolver``): ``retail <= ours <= retail + one for each measure``, for A and AAAA apart."""
    found, problems, ours, retail = m.check_name_questions(_count_asked(5, 5), _count_asked(3, 3), measures=2)
    assert found == [] and problems == [] and ours == {"name.questions": "A:5,AAAA:5"} and retail == {"name.questions": "A:3,AAAA:3"}, "5 against 3 with two measures is within the formula"
    assert m.check_name_questions(_count_asked(5, 5), _count_asked(3, 3))[0] != [], "the old rule (no measures): the exact count, red"
    found, _problems, _ours, _retail = m.check_name_questions(_count_asked(6, 6), _count_asked(3, 3), measures=2)
    assert [d.signature for d in found] == ["name.questions ours=A:6,AAAA:6 retail=A:3,AAAA:3"], "6 against 3 with two measures is a measure that asks more than once: red, with the readings in the signature"
    assert [d.column for d in m.check_name_questions(_count_asked(5, 6), _count_asked(3, 3), measures=2)[0]] == ["name.questions"], "each type apart: AAAA 6 is over 3 + 2"
    assert m.check_name_questions(_count_asked(3, 3), _count_asked(3, 3), measures=2)[0] == [] and m.check_name_questions(_count_asked(4, 3), _count_asked(3, 3), measures=2)[0] == [], "a measure that was held by the cache asks fewer"
    assert [d.column for d in m.check_name_questions(_count_asked(2, 3), _count_asked(3, 3), measures=2)[0]] == ["name.questions"], "fewer than retail is still a difference: the browser asks what retail asks"
    other = _gateway_asked(("A", "AAAA", "HTTPS"))
    assert [d.column for d in m.check_name_questions(other, _count_asked(1, 1), measures=2)[0]] == ["name.questions"], "the core declares no lookup of another type"
    assert [d.column for d in m.check_name_questions(_count_asked(1, 1), other, measures=2)[0]] == ["name.questions"], "a type that retail puts and ours does not"
    found, _problems, _ours, _retail = m.check_name_questions(_count_asked(5, 5), _count_asked(3, 3), counted=False, measures=2)
    assert found == [], "where the count is not read (Windows) the pairs are compared, as before"


def test_the_measures_of_the_name_of_the_gateway_come_from_the_roads_of_the_cell_and_the_sister_cells_that_exceed_the_formula_stay_red():
    ports = by_name_ports()
    counts = {cell_id: m.gateway_measures(m.cell_by_id(cell_id), ports) for cell_id in ("gateway-several-addresses-context", "by-name-http", "by-name-socks5-udp", "by-name-socks5-context")}
    assert counts == {"gateway-several-addresses-context": 2, "by-name-http": 1, "by-name-socks5-udp": 1, "by-name-socks5-context": 2}, "one at the launch and one for each endpoint of a context that is new"
    for cell_id, mine, theirs in (("gateway-several-addresses-context", 5, 3), ("by-name-http", 7, 2), ("by-name-socks5-udp", 5, 1), ("by-name-socks5-context", 6, 3)):
        found = m.check_name_questions(_count_asked(mine, mine), _count_asked(theirs, theirs), measures=counts[cell_id])[0]
        assert [d.column for d in found] == ([] if cell_id == "gateway-several-addresses-context" else ["name.questions"]), (cell_id, mine, theirs)
    assert m.gateway_measures(m.cell_by_id("socks5-names-only"), ports) == 0, "a road given by an address has no name to ask"
    assert m.gateway_measures(m.cell_by_id("gateway-several-addresses"), ports) == 1, "the launch alone: one"


def test_a_leg_with_no_question_for_the_name_is_not_measured_and_red_ours_as_unmeasured_and_retail_as_a_problem_of_the_reference():
    for nothing in (None, []):
        found, problems, ours, retail = m.check_name_questions(nothing, _gateway_asked(("A",)))
        assert [(d.column, d.unmeasured) for d in found] == [("name.questions", True)] and "ours=unmeasured" in found[0].signature and problems == []
        assert ours == {"name.questions": m.UNMEASURED} and retail == {"name.questions": "A:1"}
        found, problems, ours, retail = m.check_name_questions(_gateway_asked(("A",)), nothing)
        assert found == [] and len(problems) == 1 and "no question for the name %s" % services.GATEWAY_HOST in problems[0] and retail == {"name.questions": m.UNMEASURED}
    found, problems, _ours, _retail = m.check_name_questions(None, None)
    assert len(found) == 1 and found[0].unmeasured and len(problems) == 1


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_every_cell_given_by_name_reads_the_questions_for_the_name_of_each_browser_on_each_system(system):
    for cell in by_name.address_cells():
        if m.other_road_context(cell) is not None:
            continue      # read in ``judge_outcome``, against the two retail runs: the verdict file has its test
        def made(kinds: Tuple[str, ...], times: int = 1, cell: m.Cell = cell) -> m.RunData:
            if system == "linux":
                return _run([_row(0, proxy=cell.road.name)], [row for _ in range(times) for row in _gateway_asked(kinds)])
            return _run([_row(0, proxy=cell.road.name)], None, _windows_asked(cell, kinds, times))
        result = m.CellResult(cell.id, [])
        m.verify_outcome_checks(cell, made(("A", "AAAA")), made(("AAAA", "A")), by_name_ports(), result)
        assert [d for d in result.differences if d.column == "name.questions"] == [] and result.readings_ours["name.questions"] == result.readings_retail["name.questions"] == ("A:1,AAAA:1" if system == "linux" else "%s/A,%s/AAAA" % ((services.GATEWAY_HOST.lower(),) * 2)), (system, cell.id)
        result = m.CellResult(cell.id, [])
        m.verify_outcome_checks(cell, made(("A", "AAAA"), 2), made(("A", "AAAA")), by_name_ports(), result)
        assert [d for d in result.differences if d.column == "name.questions"] == [], (system, cell.id, "one more lookup of A and AAAA than retail is the one of the measure of the exit of the launch (formula A11, ``retail + one for each measure``): within it on both systems")
        result = m.CellResult(cell.id, [])
        m.verify_outcome_checks(cell, made(("A", "AAAA"), 4), made(("A", "AAAA")), by_name_ports(), result)
        assert [d.signature for d in result.differences if d.column == "name.questions"] == (["name.questions ours=A:4,AAAA:4 retail=A:1,AAAA:1"] if system == "linux" else []), (system, cell.id, "Linux counts the questions and four is over the formula, Windows reads which were put")
        result = m.CellResult(cell.id, [])
        m.verify_outcome_checks(cell, made(("A", "AAAA", "HTTPS")), made(("A", "AAAA")), by_name_ports(), result)
        assert [d.column for d in result.differences if d.column == "name.questions"] == ["name.questions"], (system, cell.id, "a type more is a difference on both systems")
        result = m.CellResult(cell.id, [])
        m.verify_outcome_checks(cell, _run([_row(0, proxy=cell.road.name)], [] if system == "linux" else None, [] if system == "windows" else None), made(("A", "AAAA")), by_name_ports(), result)
        assert [(d.column, d.unmeasured) for d in result.differences if d.column == "name.questions"] == [("name.questions", True)] and result.readings_ours["name.questions"] == m.UNMEASURED, (system, cell.id)
        assert not result.reference_problems, (system, cell.id)


def test_a_run_whose_log_of_the_resolver_could_not_be_read_is_not_measured_for_ours_and_a_problem_of_the_reference_for_retail():
    cell = m.cell_by_id(by_name.CELL_HTTP)
    good = _run([_row(0, proxy=cell.road.name)], None, _windows_asked(cell))
    blind = _run([_row(0, proxy=cell.road.name)], None, _windows_asked(cell), unread=("dns",))
    result = m.CellResult(cell.id, [])
    m.verify_outcome_checks(cell, blind, good, by_name_ports(), result)
    assert [(d.column, d.unmeasured) for d in result.differences if d.column == "name.questions"] == [("name.questions", True)] and not result.reference_problems
    result = m.CellResult(cell.id, [])
    m.verify_outcome_checks(cell, good, blind, by_name_ports(), result)
    assert not [d for d in result.differences if d.column == "name.questions"] and len(result.reference_problems) == 1 and "no question for the name" in result.reference_problems[0]


def test_the_questions_for_the_name_are_read_by_the_cells_of_the_name_check_and_by_no_other_cell():
    other = m.cell_by_id("gateway-several-addresses")
    result = m.CellResult(other.id, [])
    m.verify_outcome_checks(other, _run([_row(1, proxy=other.road.name)], _gateway_asked(("A",))), _run([_row(0, proxy=other.road.name)], _gateway_asked(("AAAA",))), None, result)
    assert "name.questions" not in result.readings_ours and "name.questions" not in result.readings_retail and not [d for d in result.differences if d.column.startswith("name.")]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the form of the page in the cells given by name

@pytest.mark.parametrize("cell", [c for c in by_name.address_cells() if c.id != by_name.CELL_CONTEXT], ids=lambda c: c.id)
def test_a_page_that_ours_sent_by_an_address_of_its_site_where_retail_sent_its_name_is_a_difference_of_the_form_and_not_a_broken_control(cell):
    def sent(*rows: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [dict(r, proxy=cell.road.name) for r in rows]
    page_by_name, page_by_address = _form_connect(NAME_DUAL, "name"), _form_connect(lab.SITE4, "lit4")
    ours_rows = sent(page_by_address) + ([UDP_ASSOCIATED, UDP_CARRIED] if cell.id == by_name.CELL_UDP else [])
    assert by_name.rule_fired(cell, "ours", [dict(r, proxy="p") for r in ours_rows]) is None
    result = m.CellResult(cell.id, [])
    m.verify_outcome_checks(cell, _run(ours_rows, _gateway_asked()), _run(sent(page_by_name), _gateway_asked()), by_name_ports(), result)
    assert [d.signature for d in result.differences if d.column == m.CONNECT_FORM_COLUMN] == ["connect.form ours=dual:address retail=dual:name"]
    assert result.readings_ours[m.CONNECT_FORM_COLUMN] == "dual:address" and result.readings_retail[m.CONNECT_FORM_COLUMN] == "dual:name"
    same = m.CellResult(cell.id, [])
    m.verify_outcome_checks(cell, _run(sent(page_by_name), _gateway_asked()), _run(sent(page_by_name), _gateway_asked()), by_name_ports(), same)
    assert not [d for d in same.differences if d.column == m.CONNECT_FORM_COLUMN] and same.readings_ours[m.CONNECT_FORM_COLUMN] == same.readings_retail[m.CONNECT_FORM_COLUMN] == "dual:name"


@pytest.mark.parametrize("cell", list(by_name.address_cells()), ids=lambda c: c.id)
def test_the_file_of_known_differences_declares_the_form_of_the_page_of_each_cell_given_by_name_and_the_cell_is_green_with_it_and_red_without_it(cell):
    """The entries of the file itself: the signature the check writes when ours sends the address of the site where retail sends its name is declared for each cell given by name, and for the second context of ``by-name-socks5-context`` too."""
    page_by_name, page_by_address = _form_connect(NAME_DUAL, "name"), _form_connect(lab.SITE4, "lit4")
    declared = sorted(e["signature"] for e in m.read_known()["differences"] if e["cell"] == cell.id)
    column = "connect.form ours=dual:address retail=dual:name"
    assert declared == sorted([column] + (["connect.form.ctx:second-context ours=dual:address retail=dual:name"] if cell.id == by_name.CELL_CONTEXT else [])), declared
    if cell.id == by_name.CELL_CONTEXT:
        return      # the column of the second context is written by ``judge_outcome`` against the two runs of retail: its readings are in ``test_dualstack_matrix_verdict``
    def sent(*rows: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [dict(r, proxy=cell.road.name) for r in rows]
    result = m.CellResult(cell.id, [])
    ours_rows = sent(page_by_address) + ([UDP_ASSOCIATED, UDP_CARRIED] if cell.id == by_name.CELL_UDP else [])
    m.verify_outcome_checks(cell, _run(ours_rows, _gateway_asked()), _run(sent(page_by_name), _gateway_asked()), by_name_ports(), result)
    known = [e for e in m.read_known()["differences"] if e["cell"] == cell.id]
    with_entry = m.judge([result], known, {}, [cell.id], engine=77, system="linux")
    assert [d.signature for d in result.differences if d.column == m.CONNECT_FORM_COLUMN] == [column] and [row["status"] for row in with_entry.rows if row["column"] == m.CONNECT_FORM_COLUMN] == ["declared"] and with_entry.known[0]["status"] == "seen"
    assert not [red for red in with_entry.red if column in red], "declared: the signature is not red"
    without = m.judge([result], [], {}, [cell.id], engine=77, system="linux")
    assert any(column in red for red in without.red), "with no entry the same reading is red"


# ---------------------------------------------------------------------------------------------------------------------------------------------- a log of the resolver that has no file

def _lab_logs(platform: str, tmp_path: Path, trap: str, dns: str) -> Dict[str, Any]:
    """What ``execute`` gives a run of the logs of the resolver of its machine (``e2e.resolver_logs``) in a lab of ``platform`` whose files are as the lab leaves them: ``"missing"`` (no file: the server never wrote one) or ``"empty"`` (a file, no question)."""
    import test_dualstack_matrix_e2e as e2e
    paths = {}
    for name, state in (("trap", trap), ("dns", dns)):
        paths[name] = tmp_path / ("%s-log.jsonl" % name)
        if state == "empty":
            paths[name].write_text("", encoding="utf-8")
    services_log = tmp_path / "services.jsonl"
    services_log.write_text("", encoding="utf-8")
    world = e2e.World(platform=platform, work=tmp_path / "work", ports=m.Ports(site=1, hint=2, stun=3, echo=4, proxies={}), ca_bundle=tmp_path / "ca.pem", geoip=tmp_path / "geoip.mmdb", prefix=lambda net: [],
                      services_log=services_log, proxy_logs=[], trap_log=paths["trap"] if platform == "linux" else None, description={}, dns_log=paths["dns"])
    return e2e.resolver_logs(world, world.marks())


@pytest.mark.parametrize("platform, trap, dns", [("linux", "missing", "empty"), ("windows", "missing", "missing")])
def test_a_log_of_the_resolver_with_no_file_in_the_lab_as_it_is_built_is_unmeasured_and_never_zero_questions(platform, trap, dns, tmp_path):
    """RED before: on Linux ``execute`` gives the run an EMPTY list for a trap whose file is missing (a log with no file reads as no record), and ``names_asked_of_the_machine`` read it as ``0 of 1`` and never looked at ``unread``; the tests built the
    state by hand, with a trap that is None, which no Linux lab has."""
    names = _mozilla_names()
    logs = _lab_logs(platform, tmp_path, trap, dns)
    assert logs["unread"] == (("trap",) if platform == "linux" else ("dns",)) and (logs["trap_log"] == [] if platform == "linux" else logs["trap_log"] is None), "the state the lab leaves a run with"
    asked = {"linux": dict(trap=[_asked(names[0])]), "windows": dict(trap=None, dns=[_asked(names[0], client=WINDOWS_CLIENT)])}[platform]
    unread_run = _run([_refusal(names[0])], logs["trap_log"], dns=logs["dns_log"], unread=logs["unread"])
    ours_missing = _judged(unread_run, _run([_refusal(names[0])], **asked))
    found = [d for d in ours_missing.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN]
    assert ours_missing.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == m.UNMEASURED and len(found) == 1 and found[0].unmeasured and "ours=unmeasured" in found[0].signature
    retail_missing = _judged(_run([_refusal(names[0])], **asked), _run([_refusal(names[0])], logs["trap_log"], dns=logs["dns_log"], unread=logs["unread"]))
    assert retail_missing.readings_retail[m.DIRECT_AFTER_REFUSAL_COLUMN] == m.UNMEASURED and [p for p in retail_missing.reference_problems if m.DIRECT_AFTER_REFUSAL_COLUMN in p and "no reading" in p]


@pytest.mark.parametrize("platform", ["linux", "windows"])
def test_a_log_of_the_resolver_that_is_there_and_empty_is_zero_questions_and_not_unmeasured(platform, tmp_path):
    """The other side of the distinction: a file that exists with no question in it is a resolver that was asked nothing."""
    names = _mozilla_names()
    logs = _lab_logs(platform, tmp_path, "empty", "empty")
    assert logs["unread"] == ()
    asked = {"linux": dict(trap=[_asked(names[0])]), "windows": dict(trap=None, dns=[_asked(names[0], client=WINDOWS_CLIENT)])}[platform]
    result = _judged(_run([_refusal(names[0])], logs["trap_log"], dns=logs["dns_log"], unread=logs["unread"]), _run([_refusal(names[0])], **asked))
    assert result.readings_ours[m.DIRECT_AFTER_REFUSAL_COLUMN] == "0 of 1" and [d.signature for d in result.differences if d.column == m.DIRECT_AFTER_REFUSAL_COLUMN] == ["direct.after_refusal ours=0 retail=at least 1"]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the class of the SOCKS5 proxy that answers 0x04 (tf-crawl, 20/12)

UNREACH_ADDRESS_CELL, UNREACH_NAME_CELL = unreach.BY_ADDRESS_CELL, unreach.BY_NAME_CELL
NAME_U, NAME_N = lab.NAMES["v4only"], lab.NXDOMAIN_NAME
DNS_NOT_FOUND = "error:dnsNotFound"


def _unreach_cell(cell_id: str = UNREACH_ADDRESS_CELL) -> m.Cell:
    return next(c for c in unreach.cells() if c.id == cell_id)


def _answered_4(target: str, kind: str, proxy: str = "road") -> Dict[str, Any]:
    return {"proxy": proxy, "command": "CONNECT", "target_kind": kind, "target": target, "port": FORM_SITE_PORT, "outcome": px.SCRIPTED_REPLY, "code": 4, "delay_ms": 0}


def _visits(**outcomes: str) -> Dict[str, Any]:
    """The record of a run that visited each destination once (``dest=outcome``), as the executor writes it."""
    return {"visits": [{"context": cells.DEFAULT_CONTEXT, "dest": dest, "n": 1, "outcome": outcome} for dest, outcome in outcomes.items()]}


def _unreach_judged(ours: Dict[str, Any], retail: Dict[str, Any], cell_id: str = UNREACH_ADDRESS_CELL) -> m.CellResult:
    cell = _unreach_cell(cell_id)
    result = m.CellResult(cell.id, [])
    result.readings_ours, result.readings_retail = {}, {}
    m.check_navigation_error(cell, _run([], [], record=ours), _run([], [], record=retail), result)
    return result


def test_the_class_that_answers_0x04_is_registered_with_its_module_and_its_two_cells_on_the_road_by_addresses_and_the_road_by_names_and_declares_no_difference():
    entry = pc.CLASSES[unreach.KLASS]
    assert unreach.KLASS == "socks-reply-4-to-connect-by-name-and-by-address" and entry.module == "_proxy_class_socks5_unreachable" and not entry.pending and not entry.reason and not entry.covered_by and not entry.cellless
    assert "_proxy_class_socks5_unreachable" in m.CELL_MODULES and "_proxy_class_socks5_unreachable" in pc.modules() and unreach.KLASS in EXPECTED_IDS
    found = unreach.cells()
    assert [c.id for c in found] == [UNREACH_ADDRESS_CELL, UNREACH_NAME_CELL] == ["socks5-unreachable-by-address", "socks5-unreachable-by-name"] and pc.check_cells("_proxy_class_socks5_unreachable", list(found)) == list(found)
    by_address, by_name_cell = found
    for cell in found:
        road = cell.road
        assert (road.kind, road.policy, road.udp, road.by_name, road.klass, road.where) == ("socks5", "v4", "none", False, unreach.KLASS, m.WHERE_PX)
        assert cell.workload == unreach.WORKLOAD == "v4only-nxdomain" and m.WORKLOADS[cell.workload] == {"destinations": ["v4only", "nxdomain"], "h3_visits": 0, "session": False, "webrtc": None}
        assert cell.ref_outcome == m.Reference("clipx", unreach.WORKLOAD, road=road) and cell.checks == ("exit-asked", m.NAVIGATION_ERROR_CHECK) and cell.unreachable == unreach.UNREACHABLE == ("v4only", "nxdomain")
    assert not by_address.road.names_only and by_name_cell.road.names_only, "the road by addresses takes them (the core measures \"address accepted\"), the road by names refuses them with 0x02 (the core chooses names)"
    assert by_address.road != by_name_cell.road and pc.proxy_class(unreach.KLASS) is unreach.PROXY
    known = [e for e in m.read_known()["differences"] if e["cell"] in (UNREACH_ADDRESS_CELL, UNREACH_NAME_CELL)]
    assert known == [], "the cells declare no difference: ours reads what retail reads, and a cell where it does not is red"


def test_the_double_of_the_class_answers_0x04_at_once_to_the_two_names_by_name_and_to_the_address_of_the_site_and_serves_every_other_connect():
    assert unreach.PROXY.__mro__[1] is px.Proxy and [name for name in vars(unreach.PROXY) if not name.startswith("__")] == ["decide_connect"], "it overrides decide_connect and nothing else"
    assert unreach.unreachable_names() == (NAME_U, NAME_N) and unreach.unreachable_addresses() == (lab.SITE4,) and NAME_N not in lab.ZONE_RECORDS and lab.ZONE_RECORDS[NAME_U]["A"] == [lab.SITE4]
    with running(pc.proxy_class(unreach.KLASS), px.SOCKS5, klass=unreach.KLASS) as (proxy, records):
        with listening() as site:
            port = site.getsockname()[1]
            for atyp, host in ((3, NAME_U), (3, NAME_N.upper() + "."), (1, lab.SITE4)):
                client, answer = socks5_connect(proxy, atyp, host, port)
                with contextlib.closing(client):
                    assert answer[1] == 4, "the CONNECT to %s is answered 0x04" % host
            for atyp, host in ((3, lab.NAMES["dual"]), (1, LOOP4)):
                client, answer = socks5_connect(proxy, atyp, host, port)
                with contextlib.closing(client):
                    assert answer[1] == 0, "the CONNECT to %s is served" % host
                    peer, _ = site.accept()
                    peer.close()
    connects = [r for r in records if r["command"] == "CONNECT"]
    assert [(r["target_kind"], r["outcome"], r.get("code"), r.get("delay_ms")) for r in connects] == [("name", px.SCRIPTED_REPLY, 4, 0)] * 2 + [("lit4", px.SCRIPTED_REPLY, 4, 0), ("name", px.OK, None, None), ("lit4", px.OK, None, None)], "no wait: the double answers at once"
    with running(pc.proxy_class(unreach.KLASS), px.SOCKS5, klass=unreach.KLASS, names_only=True) as (proxy, records):
        for atyp, host, reply in ((1, lab.SITE4, 2), (3, NAME_U, 4)):
            client, answer = socks5_connect(proxy, atyp, host, 443)
            with contextlib.closing(client):
                assert answer[1] == reply, "on the road that takes names only the address is refused (0x02) before the class is asked, and the name is answered 0x04"


def test_the_rule_of_the_class_that_answers_0x04_fired_when_the_name_was_answered_and_for_ours_on_the_road_by_addresses_the_address_was_answered():
    by_address, by_name_cell = _unreach_cell(UNREACH_ADDRESS_CELL), _unreach_cell(UNREACH_NAME_CELL)
    assert unreach.LEGS_WITHOUT_THE_REQUEST == {}
    name_u, name_n, address = _answered_4(NAME_U, "name"), _answered_4(NAME_N, "name"), _answered_4(lab.SITE4, "lit4")
    for cell, leg, records in ((by_address, "retail", [name_u]), (by_address, "retail", [name_n]), (by_address, "ours", [address]), (by_name_cell, "retail", [name_u]), (by_name_cell, "ours", [name_n.copy()])):
        assert unreach.rule_fired(cell, leg, records) is None, (cell.id, leg)
    for cell, leg, records, why in ((by_address, "ours", [name_u, name_n], "ours on the road by addresses that sent only names: the cell would be green for nothing"), (by_address, "retail", [address], "retail sends names"),
                                    (by_name_cell, "ours", [address], "the road by names carries no address"), (by_address, "ours", [], "no record"),
                                    (by_address, "ours", [dict(address, outcome=px.OK)], "served, not answered"), (by_address, "ours", [dict(address, code=2)], "another reply"),
                                    (by_address, "ours", [dict(address, command="UDP_ASSOCIATE")], "not a CONNECT"), (by_name_cell, "retail", [_answered_4("echo.test", "name")], "a name of another service")):
        text = unreach.rule_fired(cell, leg, records)
        assert text and leg in text and cell.id in text and unreach.KLASS in text, why
    with pytest.raises(ValueError, match="a leg is ours or retail"):
        unreach.rule_fired(by_address, "both", [])
    with pytest.raises(ValueError, match="rule_fired is the rule of the cells"):
        unreach.rule_fired(takes.cells()[0], "ours", [])


def test_the_destination_of_the_name_the_zone_does_not_have_is_a_site_of_the_case_and_no_workload_of_the_matrix_visits_it_but_the_cell_of_the_class():
    assert lab.destination_host(lab.NXDOMAIN_KEY) == NAME_N and lab.NXDOMAIN_KEY not in lab.DESTINATIONS and lab.NXDOMAIN_KEY not in cells.DESTINATIONS and cells.NXDOMAIN_DESTINATION == lab.NXDOMAIN_KEY
    assert NAME_N.endswith(lab.ZONE_SUFFIX) and NAME_N not in lab.ZONE_RECORDS, "the zone answers NXDOMAIN for it, as for every name outside it"
    assert [name for name, spec in m.WORKLOADS.items() if lab.NXDOMAIN_KEY in spec["destinations"]] == [unreach.WORKLOAD]
    assert cells.parse_destinations("destinations", ["v4only", lab.NXDOMAIN_KEY]) == ["v4only", lab.NXDOMAIN_KEY]
    case = cells.parse_case({"name": "n", "destinations": [lab.NXDOMAIN_KEY], "site_port": 4443}, "ours")
    assert case["site_port"] == 4443 and cells.destination_netloc(case, lab.NXDOMAIN_KEY) == "%s:4443" % NAME_N and cells.visit_url(case, lab.NXDOMAIN_KEY, 1).startswith("https://%s:4443/" % NAME_N)
    assert m.NAVIGATION_ERROR_CHECK == "navigation-error" and m.NAVIGATION_ERROR_CHECK in m.OUTCOME_CHECKS and m.EXPECTED_NAVIGATION_ERROR == DNS_NOT_FOUND


@pytest.mark.parametrize("cell_id", [UNREACH_ADDRESS_CELL, UNREACH_NAME_CELL])
def test_the_cell_that_reads_dnsNotFound_in_both_legs_for_both_destinations_is_green_and_shows_the_two_readings(cell_id):
    both = _visits(v4only=DNS_NOT_FOUND, nxdomain=DNS_NOT_FOUND)
    result = _unreach_judged(both, both, cell_id)
    assert result.differences == [] and result.reference_problems == []
    for column in ("navigation.error.v4only", "navigation.error.nxdomain"):
        assert result.readings_ours[column] == result.readings_retail[column] == DNS_NOT_FOUND
    verdict = m.judge([result], [], {}, [cell_id], engine=77, system="linux")
    assert verdict.red == [] and verdict.rows == []


def test_a_browser_of_ours_that_reads_connectionFailure_where_retail_reads_dnsNotFound_is_a_difference_of_the_product_per_destination_and_red_with_no_entry_to_declare_it():
    """The defect the cell is there to show: tf-crawl, 20/12, ours behind the proxy of the road by addresses read ``connectionFailure`` for a destination that retail read ``dnsNotFound``."""
    result = _unreach_judged(_visits(v4only="error:connectionFailure", nxdomain=DNS_NOT_FOUND), _visits(v4only=DNS_NOT_FOUND, nxdomain=DNS_NOT_FOUND))
    assert [(d.column, d.signature, d.unmeasured) for d in result.differences] == [("navigation.error.v4only", "navigation.error.v4only ours=error:connectionFailure retail=error:dnsNotFound expected=error:dnsNotFound", False)] and not result.reference_problems
    verdict = m.judge([result], [], {}, [UNREACH_ADDRESS_CELL], engine=77, system="linux")
    assert [row["status"] for row in verdict.rows] == ["differs"] and len(verdict.red) == 1 and "navigation.error.v4only ours=error:connectionFailure" in verdict.red[0]
    both = _unreach_judged(_visits(v4only="error:connectionFailure", nxdomain="error:connectionFailure"), _visits(v4only=DNS_NOT_FOUND, nxdomain=DNS_NOT_FOUND))
    assert [d.column for d in both.differences] == ["navigation.error.v4only", "navigation.error.nxdomain"]


def test_a_retail_that_does_not_read_dnsNotFound_is_a_lab_error_and_a_leg_with_no_visit_is_unmeasured_and_never_an_agreement():
    wrong_retail = _unreach_judged(_visits(v4only=DNS_NOT_FOUND, nxdomain=DNS_NOT_FOUND), _visits(v4only="error:connectionFailure", nxdomain=DNS_NOT_FOUND))
    assert wrong_retail.differences == [] and len(wrong_retail.reference_problems) == 1 and "v4only" in wrong_retail.reference_problems[0] and "error:connectionFailure" in wrong_retail.reference_problems[0], "the double did not make what Mozilla's code gives a CONNECT answered 0x04"
    same_wrong = _unreach_judged(_visits(v4only="error:connectionFailure", nxdomain=DNS_NOT_FOUND), _visits(v4only="error:connectionFailure", nxdomain=DNS_NOT_FOUND))
    assert same_wrong.differences == [] and len(same_wrong.reference_problems) == 1, "two legs that agree on another error are not green: the cell expects dnsNotFound"
    missing = _unreach_judged(_visits(nxdomain=DNS_NOT_FOUND), _visits(v4only=DNS_NOT_FOUND, nxdomain=DNS_NOT_FOUND))
    assert [(d.column, d.unmeasured) for d in missing.differences] == [("navigation.error.v4only", True)] and "ours=unmeasured" in missing.differences[0].signature and missing.readings_ours["navigation.error.v4only"] == m.UNMEASURED
    no_retail = _unreach_judged(_visits(v4only=DNS_NOT_FOUND, nxdomain=DNS_NOT_FOUND), {})
    assert [d.unmeasured for d in no_retail.differences] == [True, True] and no_retail.reference_problems == []


def test_the_check_is_read_with_the_outcome_by_the_matrix_on_the_cell_of_the_class_and_the_lab_error_of_a_rule_that_did_not_fire_is_the_one_of_the_registry():
    cell = _unreach_cell(UNREACH_ADDRESS_CELL)
    ours = _run([dict(_form_connect("echo.test", "name", port=443), proxy=cell.road.name)], [], record=_visits(v4only="error:connectionFailure", nxdomain=DNS_NOT_FOUND))
    ours.echo_log = [{"service": "echo"}]
    result = m.CellResult(cell.id, [])
    result.readings_ours, result.readings_retail = {}, {}
    m.verify_outcome_checks(cell, ours, _run([], [], record=_visits(v4only=DNS_NOT_FOUND, nxdomain=DNS_NOT_FOUND)), by_name_ports(), result)
    assert [d.column for d in result.differences] == ["navigation.error.v4only"], "read by verify_outcome_checks, where exit-asked is read too"
    module = m.class_module(cell)
    assert module is not None and module[0] == "_proxy_class_socks5_unreachable" and module[1] is pc.load_module("_proxy_class_socks5_unreachable")



# ---------------------------------------------------------------------------------------------------------------------------------------------- the questions for the name of the proxy do not grow with the contexts and the sites

FLAT_CELL = "by-name-http-contexts-sites"
GATEWAY = services.GATEWAY_HOST


def _flat_cell() -> m.Cell:
    return m.cell_by_id(FLAT_CELL)


def _asked_at(*moments: float, kind: str = "A", name: str = GATEWAY, field: bool = True) -> List[Dict[str, Any]]:
    """The questions of a browser for ``name`` as the trap of Linux records them (the gateway's carry ``lab.TRAP_GATEWAY_FIELD``), one for each moment (``arrived_wall``)."""
    return [dict(_asked(name, kind), arrived_wall=at, **({lab.TRAP_GATEWAY_FIELD: True} if field and name == GATEWAY else {})) for at in moments]


def _ended(*moments: float) -> Dict[str, Any]:
    return {"visits_ended": [{"context": "default" if n < 2 else "second-context", "dest": "dual" if n % 2 == 0 else "v4only", "wall": at} for n, at in enumerate(moments)]}


def test_the_cell_of_the_questions_for_the_name_is_the_http_road_by_name_with_a_second_context_on_the_same_road_and_two_sites_and_carries_neither_the_addresses_nor_the_form():
    cell = _flat_cell()
    http = m.cell_by_id(by_name.CELL_HTTP)
    assert cell.id == by_name.CELL_FLAT and [c.id for c in by_name.cells()][-1] == FLAT_CELL and FLAT_CELL not in [c.id for c in by_name.address_cells()]
    assert cell.road == http.road and cell.workload == by_name.FLAT_WORKLOAD == "dual-v4only" and m.WORKLOADS["dual-v4only"]["destinations"] == ["dual", "v4only"]
    assert cell.contexts == (m.Context(m.SECOND_CONTEXT, http.road, ("dual", "v4only")),) and cell.ref_context_outcome is None, "the second context is on the road of the launch: no other road, no other double"
    assert cell.checks == ("exit-asked", m.NAME_QUESTIONS_FLAT_CHECK) and m.NAME_ADDRESS_CHECK not in cell.checks and m.CONNECT_FORM_CHECK not in cell.checks
    assert cell.ref_outcome == dataclasses.replace(m.retail_through("dual-v4only", http.road), reads=m.TELEMETRY_PREFS) and cell.ref_outcome.id == "clipx/http-v4-by-name-proxy-given-by-name/dual-v4only", "retail through the same road, reading the same prefs"
    assert [c.id for c in m.cells_catalogue() if m.NAME_QUESTIONS_FLAT_CHECK in c.checks] == [FLAT_CELL] and m.NAME_QUESTIONS_FLAT_CHECK in m.OUTCOME_CHECKS
    ports = by_name_ports()
    assert m.build_case(cell, ports, "ca.pem", "geoip.mmdb")["read_prefs"] == list(m.TELEMETRY_PREFS) == m.build_reference_case(cell.ref_outcome, ports, "lab-trust.pem")["read_prefs"], "ours and retail read the telemetry prefs from the browser"
    assert "read_prefs" not in m.build_case(m.cell_by_id(by_name.CELL_HTTP), ports, "ca.pem", "geoip.mmdb")


def test_the_check_of_the_questions_for_the_name_is_refused_for_a_cell_that_has_nothing_that_could_grow():
    cell = _flat_cell()
    with pytest.raises(ValueError, match="name-questions-flat"):
        dataclasses.replace(cell, contexts=())


def test_the_rule_of_the_class_is_read_in_the_cell_of_the_questions_for_the_name_as_in_the_cell_of_the_http_road():
    cell = _flat_cell()
    assert by_name.rule_fired(cell, "ours", [_connect()]) is None and by_name.rule_fired(cell, "retail", [_connect()]) is None
    assert "no CONNECT served" in by_name.rule_fired(cell, "retail", [])


def test_questions_that_are_the_same_before_the_first_visit_ended_and_before_the_last_are_no_difference():
    ends = [10.0, 11.0, 12.0, 13.0]
    found, shown = m.check_name_questions_flat(_asked_at(1.0, 2.0) + _asked_at(1.0, 2.0, kind="AAAA"), ends)
    assert found == [] and shown == {"name.questions.first": "A:2,AAAA:2", "name.questions.whole": "A:2,AAAA:2"}
    found, shown = m.check_name_questions_flat(_asked_at(1.0, 14.0), ends)
    assert found == [] and shown["name.questions.first"] == shown["name.questions.whole"] == "A:1", "a question after the end of the last visit is the close of the browser, in neither reading"


def test_questions_for_the_name_that_come_after_the_first_visit_are_a_difference_with_both_readings():
    """The finale 7: one lookup for each key of the cache of the host resolver, so each context and each site asked again (three for the first page, then two for the second site, two for the second context...)."""
    ends = [10.0, 11.0, 12.0, 13.0]
    found, shown = m.check_name_questions_flat(_asked_at(1.0, 2.0, 3.0, 10.5, 11.5, 12.5) + _asked_at(1.0, 2.0, 3.0, 10.5, 11.5, 12.5, kind="AAAA"), ends)
    assert [(d.column, d.signature, d.unmeasured) for d in found] == [("name.questions.flat", "name.questions.flat first visit=A:3,AAAA:3 whole workload=A:6,AAAA:6", False)]
    assert shown == {"name.questions.first": "A:3,AAAA:3", "name.questions.whole": "A:6,AAAA:6"}
    found, _shown = m.check_name_questions_flat(_asked_at(1.0) + _asked_at(1.0, 12.5, kind="AAAA"), ends)
    assert [d.signature for d in found] == ["name.questions.flat first visit=A:1,AAAA:1 whole workload=A:1,AAAA:2"], "each type apart"


def test_on_windows_the_questions_are_read_by_presence_and_a_count_that_grows_is_not_a_difference_but_a_new_type_is():
    ends = [10.0, 11.0]
    found, shown = m.check_name_questions_flat(_asked_at(1.0, 10.5, 10.7), ends, counted=False)
    assert found == [] and shown["name.questions.first"] == shown["name.questions.whole"] == "multi-gateway.test/A", "Dnscache sends a question again when its answer is late: a count is not a reading of the browser there"
    found, _shown = m.check_name_questions_flat(_asked_at(1.0) + _asked_at(10.5, kind="AAAA"), ends, counted=False)
    assert [d.signature for d in found] == ["name.questions.flat first visit=multi-gateway.test/A whole workload=multi-gateway.test/A,multi-gateway.test/AAAA"]


@pytest.mark.parametrize("questions, ends, what", [
    (None, [1.0, 2.0], "the log of the resolver of the machine of ours"),
    (_asked_at(0.5), [1.0], "the moments two visits ended (the record of ours has 1)"),
    (_asked_at(0.5), [], "the moments two visits ended (the record of ours has 0)"),
    ([{"name": GATEWAY, "type": "A"}], [1.0, 2.0], "the moment each question of the name arrived (arrived_wall)"),
    (_asked_at(1.5), [1.0, 2.0], "a question of ours for the name multi-gateway.test before the end of its first visit"),
    ([], [1.0, 2.0], "a question of ours for the name multi-gateway.test before the end of its first visit"),
])
def test_a_reading_of_the_questions_for_the_name_that_could_not_be_made_is_unmeasured_and_red_and_never_an_agreement(questions, ends, what):
    found, _shown = m.check_name_questions_flat(questions, ends)
    assert [(d.column, d.unmeasured, d.signature) for d in found] == [("name.questions.flat", True, "name.questions.flat ours=unmeasured expected=%s" % what)]


def test_the_visit_ends_of_a_record_are_its_numbers_in_order_and_nothing_else():
    assert m.visit_ends(_ended(3.0, 4.5)) == [3.0, 4.5] and m.visit_ends({}) == [] and m.visit_ends({"visits_ended": None}) == []
    assert m.visit_ends({"visits_ended": [{"wall": "x"}, {"wall": True}, {"context": "a"}, "no", {"wall": 7}]}) == [7.0]


def test_what_each_browser_asked_after_its_last_visit_ended_is_shown_for_every_name_and_never_compared():
    ends = [10.0, 11.0]
    asked = _asked_at(1.0, 12.0, 12.1, name="incoming.telemetry.mozilla.org", field=False) + _asked_at(12.2, 12.3) + _asked_at(12.4, kind="AAAA")
    assert m.closing_questions_reading(asked, ends) == "incoming.telemetry.mozilla.org/A:2,multi-gateway.test/A:2,multi-gateway.test/AAAA:1"
    assert m.closing_questions_reading(asked, ends, counted=False) == "incoming.telemetry.mozilla.org/A,multi-gateway.test/A,multi-gateway.test/AAAA"
    assert m.closing_questions_reading(_asked_at(1.0), ends) == "none" and m.closing_questions_reading(None, ends) == "unmeasured" and m.closing_questions_reading(asked, []) == "unmeasured"
    assert m.closing_questions_reading([{"name": "x.test", "type": "A"}], ends) == "unmeasured", "a question with no moment is not counted as a question of the close"


def test_the_telemetry_prefs_each_browser_reported_are_shown_in_the_order_of_the_list_and_a_pref_it_did_not_report_is_unmeasured():
    record = {"build_prefs": {name: {"branch": "effective", "value": n % 2 == 0} for n, name in enumerate(m.TELEMETRY_PREFS)}}
    assert m.telemetry_reading(record).split(";")[:2] == ["datareporting.healthreport.uploadEnabled=True", "datareporting.policy.dataSubmissionEnabled=False"]
    assert m.telemetry_reading({}) == ";".join("%s=unmeasured" % name for name in m.TELEMETRY_PREFS)
    assert "toolkit.telemetry.server=unmeasured" in m.telemetry_reading({"build_prefs": {"toolkit.telemetry.enabled": {"value": False}}})


def test_the_cell_reads_the_flat_check_on_ours_and_shows_the_close_and_the_telemetry_of_both_legs():
    cell = _flat_cell()
    ends = _ended(10.0, 11.0, 12.0, 13.0)
    prefs = {"build_prefs": {name: {"branch": "effective", "value": False} for name in m.TELEMETRY_PREFS}}
    ours = _run([], _asked_at(1.0, 2.0, 10.5, 14.0, 14.1) + _asked_at(14.2, name="incoming.telemetry.mozilla.org", field=False), record=dict(ends, **prefs))
    retail = _run([], _asked_at(1.0) + _asked_at(14.2, name="incoming.telemetry.mozilla.org", field=False), record=dict(_ended(10.0, 11.0), **prefs))
    result = m.CellResult(cell.id, [])
    result.readings_ours, result.readings_retail = {}, {}
    m.verify_outcome_checks(cell, ours, retail, by_name_ports(), result)
    assert [(d.column, d.signature) for d in result.differences if d.column.startswith("name.questions")] == [("name.questions.flat", "name.questions.flat first visit=A:2 whole workload=A:3")]
    assert result.readings_ours["name.questions.first"] == "A:2" and result.readings_ours["name.questions.whole"] == "A:3"
    assert result.readings_retail["name.questions.first"] == "A:1" and result.readings_retail["name.questions.whole"] == "A:1"
    assert result.readings_ours["name.questions.closing"] == "incoming.telemetry.mozilla.org/A:1,multi-gateway.test/A:2" and result.readings_retail["name.questions.closing"] == "incoming.telemetry.mozilla.org/A:1"
    assert result.readings_ours["name.questions.telemetry"] == result.readings_retail["name.questions.telemetry"] == ";".join("%s=False" % name for name in m.TELEMETRY_PREFS)
    assert not [d for d in result.differences if d.column in (m.NAME_QUESTIONS_COLUMN, m.CONNECT_FORM_COLUMN) or d.column.startswith("name.address")], "the cell reads neither the addresses, nor the form, nor the count against retail"
    assert m.NAME_QUESTIONS_COLUMN in m.SHOWN_WITH_THE_READINGS and all(column.startswith(m.NAME_QUESTIONS_COLUMN) for column in ("name.questions.first", "name.questions.whole", "name.questions.closing", "name.questions.telemetry", "name.questions.flat"))


def _judged_flat(ours_ended: Dict[str, Any], retail_ended: Dict[str, Any], retail_trap: Optional[List[Dict[str, Any]]], unread: Tuple[str, ...] = (), ours_trap: Optional[List[Dict[str, Any]]] = None) -> m.CellResult:
    cell = _flat_cell()
    ours = _run([], _asked_at(1.0, 14.0) if ours_trap is None else ours_trap, record=ours_ended)
    retail = _run([], retail_trap, unread=unread, record=retail_ended)
    result = m.CellResult(cell.id, [])
    result.readings_ours, result.readings_retail = {}, {}
    m.verify_outcome_checks(cell, ours, retail, by_name_ports(), result)
    return result


def test_the_cell_shows_the_questions_of_the_first_visit_and_of_the_whole_workload_of_retail_cut_at_its_own_visit_ends_and_does_not_judge_them():
    flat_ours = _ended(10.0, 11.0, 12.0, 13.0)
    result = _judged_flat(flat_ours, _ended(10.0, 11.0), _asked_at(1.0, 10.5))
    assert result.readings_retail["name.questions.first"] == "A:1" and result.readings_retail["name.questions.whole"] == "A:2", "retail's own two readings, cut at the moments ITS visits ended"
    assert result.readings_ours["name.questions.first"] == result.readings_ours["name.questions.whole"] == "A:1", "ours reads the same way, from its own record"
    assert not [d for d in result.differences if d.column.startswith("name.questions")], "retail asks more after its first visit than before it and ours is flat: the reading of retail is not in the verdict"
    grown = _judged_flat(_ended(10.0, 11.0, 12.0, 13.0), _ended(10.0, 11.0), _asked_at(1.0, 10.5, 10.9))
    assert grown.readings_retail["name.questions.whole"] == "A:3" and not [d for d in grown.differences if d.column.startswith("name.questions")]
    grown_ours = _judged_flat(_ended(10.0, 11.0), _ended(10.0, 11.0), _asked_at(1.0), ours_trap=_asked_at(1.0, 10.5))
    assert [d.column for d in grown_ours.differences if d.column.startswith("name.questions")] == ["name.questions.flat"], "ours still has the check: its difference is the only one"


def test_the_reading_of_retail_for_the_name_is_unmeasured_where_it_cannot_be_read_and_never_a_difference():
    ours_ended = _ended(10.0, 11.0, 12.0, 13.0)
    one_visit = _judged_flat(ours_ended, _ended(10.0), _asked_at(1.0))
    unread = _judged_flat(ours_ended, _ended(10.0, 11.0), None, unread=("trap",))
    no_moment = _judged_flat(ours_ended, _ended(10.0, 11.0), [dict(q, arrived_wall=None) for q in _asked_at(1.0)])
    for result in (one_visit, unread, no_moment):
        assert result.readings_retail["name.questions.first"] == result.readings_retail["name.questions.whole"] == m.UNMEASURED
        assert not [d for d in result.differences if d.column.startswith("name.questions")], "a gap in the reading of retail is shown, not judged"
