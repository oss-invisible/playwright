"""The retail control of the refusal behind SOCKS4 whose exit has only IPv6 (``proxy-socks4-v6``) says that the road loads nothing, and that is what the lab asks of it.

The core refuses the launch of ours there: SOCKS4 names IPv4 addresses only and the exit has none. Retail through the same road is run as the control, and what it reads is the same reason: every visit fails (run
50518071631, Windows, ``error:connectionFailure`` for the six destinations, with a resolver that answered; for a destination that is an IPv6 address Firefox tries SOCKS5, netwerk/socket/nsSOCKSIOLayer.cpp:459-462,
and the double of SOCKS4 answers ``bad_request``), so the WebRTC has no secure document to run on and its columns are not measured. The control used to be asked for those columns as measured (``the retail run ...: webrtc.host was
not measured``, run 50520556280, Linux and Windows). What is held:

* the control of that cell is sound when no destination loads and the WebRTC is not measured (``control_problems`` and ``judge_cell``), on both systems;
* it is red (``control broken``) when retail loads any destination through the road, when one of its visits was not made, and when its WebRTC is measured;
* only that reference is read this way (``refusal_control``, ``refusal_control_references``): every other reference, also one through the same road in another network, is still asked for the four WebRTC columns measured;
* the exception of the reference names this test.

No test sleeps, reads a clock or asserts a number of seconds.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import pytest

import _dualstack_cells as cells
import _dualstack_matrix as m
from test_dualstack_matrix_verdict import SOCKS4_REFUSAL, fake_ports, record, refused, run, visit, webrtc

pytestmark = pytest.mark.unit

CELL_ID = "proxy-socks4-v6"
WEBRTC_COLUMNS = ["webrtc.events", "webrtc.host", "webrtc.reflexive", "webrtc.relation.host", "webrtc.relation.srflx"]


def the_cell() -> m.Cell:
    return m.cell_by_id(CELL_ID)


def retail_through_the_road(loaded: Optional[List[str]] = None, rtc: Any = "not measured", skip: Optional[List[str]] = None) -> m.RunData:
    """The record of the retail run through the road: each destination fails (``error:connectionFailure``) unless it is in ``loaded``, and the WebRTC is the one of a gathering that did not start unless ``rtc`` says another."""
    visits = [visit(dest, outcome="error:connectionFailure") if dest not in (loaded or []) else visit(dest, 4) for dest in m.reads_of("standard") if dest not in (skip or [])]
    data = run(record(visits, webrtc(gathering="new") if rtc == "not measured" else rtc))
    data.record["tls"] = cells.TLS_RETAIL_CA
    return data


def judged(retail: m.RunData) -> m.CellResult:
    cell = the_cell()
    return m.judge_cell(cell, refused(SOCKS4_REFUSAL), {cell.ref_family.id: retail}, fake_ports(), lambda a: None)


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_the_control_of_the_refusal_is_sound_when_no_destination_loads_and_the_webrtc_is_not_measured(system):
    cell = the_cell()
    retail = retail_through_the_road()
    assert m.control_problems({cell.ref_family.id: retail}, [cell.ref_family], system=system) == [], "no more 'webrtc.host was not measured' for the control of the refusal"
    result = judged(retail)
    assert result.differences == [] and result.reference_problems == [], (result.differences, result.reference_problems)
    for gathering in ("gathering", cells.UNMEASURED):      # whatever state a gathering that never completed ended in
        assert judged(retail_through_the_road(rtc=webrtc(gathering=gathering))).reference_problems == [], gathering


def test_the_control_is_broken_when_retail_loads_a_destination_through_the_road():
    for dest in m.reads_of("standard"):
        result = judged(retail_through_the_road(loaded=[dest]))
        assert len(result.reference_problems) == 1 and "loaded %s through the road" % dest in result.reference_problems[0], (dest, result.reference_problems)
    result = judged(retail_through_the_road(loaded=["dual", "lit4"]))
    assert "loaded dual, lit4 through the road" in result.reference_problems[0]
    verdict = m.judge([result], [], {}, [CELL_ID], engine=75, system="linux")
    assert len(verdict.red) == 1 and "control broken" in verdict.red[0] and verdict.red[0].startswith("cell %s: the retail run %s loaded" % (CELL_ID, the_cell().ref_family.id)), verdict.red


def test_the_control_is_broken_when_its_webrtc_is_measured_and_when_a_visit_was_not_made():
    measured = judged(retail_through_the_road(rtc=webrtc()))
    assert len(measured.reference_problems) == 1 and "measured its WebRTC (%s)" % ", ".join(WEBRTC_COLUMNS) in measured.reference_problems[0], measured.reference_problems
    verdict = m.judge([measured], [], {}, [CELL_ID], engine=75, system="linux")
    assert len(verdict.red) == 1 and "control broken" in verdict.red[0], verdict.red
    missing = judged(retail_through_the_road(skip=["lit4"]))
    assert [p for p in missing.reference_problems] == ["the retail run %s: tcp.lit4 was not measured" % the_cell().ref_family.id], "a destination nobody visited is not one that failed"
    assert judged(retail_through_the_road()).reference_problems == []


def test_a_control_that_did_not_launch_or_does_not_trust_the_lab_is_still_a_broken_control():
    cell = the_cell()
    failed = retail_through_the_road()
    failed.record["launch"] = {"ok": False, "error": {"class": "RuntimeError", "message": "no browser"}}
    assert any("did not launch" in p for p in m.control_problems({cell.ref_family.id: failed}, [cell.ref_family]))
    assert judged(failed).reference_problems == [], "the launch is judged once, by the control, and the readings of a run that never started are not read"
    untrusted = retail_through_the_road()
    untrusted.record["tls"] = cells.TLS_RETAIL
    assert any("did not import the lab's authority" in p for p in m.control_problems({cell.ref_family.id: untrusted}, [cell.ref_family]))
    assert any("was not made" in p for p in m.control_problems({}, [cell.ref_family]))


def test_only_the_control_of_this_refusal_is_read_that_way_and_every_other_reference_is_asked_for_the_webrtc_measured():
    controls = [c.id for c in m.cells_catalogue() if m.refusal_control(c)]
    assert controls == [CELL_ID] and m.refusal_control_references() == (the_cell().ref_family,)
    assert [c.id for c in m.cells_catalogue() if c.refusal] == ["direct-cli6", CELL_ID], "the other refusal has a road-less control, which loads IPv6 and must measure its WebRTC"
    not_measured = lambda ref: ["the retail run %s: %s was not measured" % (ref.id, column) for column in WEBRTC_COLUMNS]      # noqa: E731
    others = [m.cell_by_id("direct-cli6").ref_family, m.cell_by_id("proxy-socks4-v6first").ref_family, m.cell_by_id("proxy-socks4-v4first").ref_outcome,
              m.Reference("clipx", "standard", road=the_cell().ref_family.road),      # the same road, in another network: no cell uses it
              m.Reference(the_cell().ref_family.net, "standard", road=the_cell().ref_family.road, prefs=(("network.proxy.socks_remote_dns", False),))]
    for ref in others:
        assert ref not in m.refusal_control_references(), ref.id
        data = retail_through_the_road()
        problems = m.control_problems({ref.id: data}, [ref], system="linux")
        assert [p for p in problems if "was not measured" in p and "webrtc." in p] == not_measured(ref), (ref.id, problems)
    other_cells = [c for c in m.cells_catalogue() if c.id != CELL_ID and any(r.road is not None and r.road.kind == "socks4" for r in c.references)]
    assert other_cells, "cells that go through a SOCKS4 road and are not this refusal"
    for cell in other_cells:
        for ref in cell.references:
            assert ref not in m.refusal_control_references(), (cell.id, ref.id)


def test_the_exception_of_the_reference_names_this_test_and_says_why_the_control_loads_nothing():
    exception = next(e for e in m.REFERENCE_EXCEPTIONS if e.slot == "ref_family" and e.applies(the_cell()))
    assert exception.measured_by == ("tests/%s::%s" % (__file__.replace("\\", "/").rsplit("/", 1)[-1], "test_the_control_of_the_refusal_is_sound_when_no_destination_loads_and_the_webrtc_is_not_measured"),)
    for word in ("loads no destination", "nsSOCKSIOLayer.cpp:459-462", "50518071631", "is not measured", "the core refuses the launch", "retail loads a destination or measures its WebRTC"):
        assert word in exception.why, word
